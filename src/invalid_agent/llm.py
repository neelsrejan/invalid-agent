"""Language-model backends.

``deterministic`` fills a template and does not open a socket. That is the
default and the CI path. A hosted draft that fails the fidelity guard is
also replaced by the template. The public demo's configured backend is Groq.

``ollama`` talks to a local Ollama server (``LLM_MODEL``, default ``llama3.1:8b``).
``llamacpp`` loads a GGUF through ``llama-cpp-python``. The suggested small
file, for a local or self-hosted run, is Llama 3.2 1B.
``groq`` calls Groq's free hosted API (``GROQ_MODEL``, default
``qwen/qwen3.8-27b``). That is the public-demo narrator. Streamlit
Community Cloud has no Ollama. Neither extra package is imported unless
that backend is selected. If the call fails or the fidelity
guard rejects the draft,
``narrate`` substitutes the template and records the rejection.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Protocol, runtime_checkable

from langchain_core.messages import HumanMessage, SystemMessage

from invalid_agent.config import Settings, groq_model_name, load_settings
from invalid_agent.guards.numeric_fidelity import check_narrative
from invalid_agent.narrative import SYSTEM_PROMPT, prompt_for, render


class LLM(Protocol):
    name: str

    def complete(self, *, system: str, user: str, temperature: float = 0.1) -> str: ...


@runtime_checkable
class ToolCaller(Protocol):
    def select_tools(self, message: str, tools: list[dict[str, Any]]) -> list[dict[str, Any]]: ...

    def phrase(self, message: str, results: list[dict[str, Any]]) -> str: ...


def _chat_payload(system: str, user: str) -> list[dict[str, str]]:
    """Build role/content pairs via LangChain messages so the prompt has one shape."""
    system_message = SystemMessage(content=system)
    human_message = HumanMessage(content=user)
    role = {"system": "system", "human": "user"}
    return [
        {"role": role[system_message.type], "content": str(system_message.content)},
        {"role": role[human_message.type], "content": str(human_message.content)},
    ]


class DeterministicLLM:
    name = "deterministic"

    def complete(self, *, system: str, user: str, temperature: float = 0.0) -> str:
        del system, user, temperature
        raise RuntimeError("DeterministicLLM does not generate free text. Use narrate().")


class OllamaLLM:
    name = "ollama"

    def __init__(self, host: str, model: str) -> None:
        self.host = host.rstrip("/")
        self.model = model

    def complete(self, *, system: str, user: str, temperature: float = 0.1) -> str:
        import httpx

        response = httpx.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model,
                "messages": _chat_payload(system, user),
                "stream": False,
                "options": {"temperature": temperature},
            },
            timeout=180.0,
        )
        response.raise_for_status()
        return str(response.json()["message"]["content"])


class GroqCallError(RuntimeError):
    """A Groq call failed. ``reason`` is safe to show: a class name or an HTTP status."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def safe_call_reason(exc: BaseException) -> str:
    """Exception class or HTTP status. Never the body and never a key."""
    if isinstance(exc, GroqCallError):
        return exc.reason
    status = getattr(getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    if name == "HTTPStatusError" and status:
        return f"HTTPStatusError {int(status)}"
    if "Timeout" in name:
        return "TimeoutException"
    return name


def failure_caption(reason: str) -> str:
    """The sentence shown when a hosted call does not answer.

    A 413 or 429 is a short busy line. Any other reason is the exception
    class or the HTTP status, never a response body and never a key.
    """
    cleaned = str(reason or "").strip()
    if not cleaned:
        return ""
    if cleaned == "busy":
        return "The hosted model is busy. This answer is from the page."
    return f"The hosted model did not return an answer ({cleaned})."


class GroqLLM:
    """Hosted free-tier narrator. The key stays in the Authorization header.

    Calls are spaced by two seconds across the process, so concurrent
    Streamlit sessions share one clock. An empty body, a 429, or a 5xx
    is tried once more. A timeout is not tried again, and a 413 is not
    tried again. A 413 or a 429
    is reported as busy. Any other error names the exception class or the
    HTTP status and does not include the response body or the key.
    reasoning_effort is none and the completion budget is 500 tokens.
    A retired model id is replaced before the request.
    """

    name = "groq"
    _pace_lock = threading.Lock()
    _next_ok = 0.0
    _min_interval = 2.0

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY is empty. Create a free key at https://console.groq.com/keys "
                "(no credit card on the free plan) and export GROQ_API_KEY. "
                "The public demo does not silently switch to the deterministic template "
                "when the hosted key is missing. CI sets LLM_BACKEND=deterministic and does not need the key."
            )
        self._api_key = api_key
        self.model = groq_model_name(model)
        self.last_failure = ""

    def _pace(self) -> None:
        import time

        with self._pace_lock:
            wait = GroqLLM._next_ok - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            GroqLLM._next_ok = time.monotonic() + self._min_interval

    def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.1,
        reasoning_effort: str = "none",
        timeout: float = 30.0,
    ) -> str:
        del reasoning_effort
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": _chat_payload(system, user),
            "temperature": temperature,
            "max_completion_tokens": 500,
            "reasoning_effort": "none",
        }
        return self._content(payload, timeout=timeout)

    def select_tools(self, message: str, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        import json

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Choose the tools that answer the question about this week's complaint data. "
                        "Do not invent numbers. If none of the tools fit, call none."
                    ),
                },
                {"role": "user", "content": message},
            ],
            "tools": [{"type": "function", "function": spec} for spec in tools],
            "tool_choice": "auto",
            "temperature": 0,
            "max_completion_tokens": 500,
            "reasoning_effort": "none",
        }
        message_obj = self._message(payload)
        picked: list[dict[str, Any]] = []
        for call in message_obj.get("tool_calls") or []:
            function = call.get("function") or {}
            raw = function.get("arguments") or "{}"
            if isinstance(raw, str):
                try:
                    arguments = json.loads(raw) if raw.strip() else {}
                except json.JSONDecodeError:
                    arguments = {}
            elif isinstance(raw, dict):
                arguments = raw
            else:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            name = str(function.get("name") or "")
            if name:
                picked.append({"name": name, "arguments": arguments})
        return picked

    def phrase(self, message: str, results: list[dict[str, Any]]) -> str:
        import json

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Write one or two short sentences a high school reader can follow. "
                        "Use only numbers that appear in the tool results. Do not add a count."
                    ),
                },
                {"role": "user", "content": json.dumps({"question": message, "results": results})},
            ],
            "temperature": 0,
            "max_completion_tokens": 500,
            "reasoning_effort": "none",
        }
        return str(self._message(payload).get("content") or "").strip()

    def _content(self, payload: dict[str, Any], *, timeout: float) -> str:
        message = self._message(payload, timeout=timeout)
        content = str(message.get("content") or "").strip()
        if content:
            return content
        self.last_failure = "empty content"
        raise GroqCallError("empty content")

    def _message(self, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
        import httpx

        from invalid_agent.config import GROQ_CHAT_URL

        last_reason = "empty content"
        response: Any = None
        for _attempt in range(2):
            self._pace()
            try:
                response = httpx.post(
                    GROQ_CHAT_URL,
                    headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=timeout,
                )
            except httpx.TimeoutException:
                self.last_failure = "TimeoutException"
                raise GroqCallError("TimeoutException") from None
            code = int(getattr(response, "status_code", 0) or 0)
            if code == 413:
                self.last_failure = "busy"
                raise GroqCallError("busy")
            if code == 429:
                last_reason = "busy"
                continue
            if code >= 500:
                last_reason = f"HTTPStatusError {code}"
                continue
            if code >= 400:
                self.last_failure = f"HTTPStatusError {code}"
                raise GroqCallError(self.last_failure)
            try:
                message = dict(response.json()["choices"][0]["message"])
            except Exception:
                last_reason = "empty content"
                continue
            if str(message.get("content") or "").strip() or message.get("tool_calls"):
                self.last_failure = ""
                return message
            last_reason = "empty content"
        self.last_failure = last_reason
        raise GroqCallError(last_reason)


class LlamaCppLLM:
    name = "llamacpp"

    def __init__(self, model_path: str) -> None:
        if not model_path:
            raise FileNotFoundError(
                "LLAMACPP_MODEL_PATH is empty. Point it at a Llama 3.2 1B GGUF, "
                "or leave LLM_BACKEND=deterministic."
            )
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise RuntimeError(
                "llama-cpp-python is not installed. The deterministic backend is the supported fallback."
            ) from exc
        self._llama = Llama(model_path=model_path, n_ctx=4096, n_threads=2, verbose=False)

    def complete(self, *, system: str, user: str, temperature: float = 0.1) -> str:
        result = self._llama.create_chat_completion(
            messages=_chat_payload(system, user),
            temperature=temperature,
        )
        return str(result["choices"][0]["message"]["content"])


_llm_override: ContextVar[LLM | None] = ContextVar("invalid_agent_llm_override", default=None)


@contextmanager
def using_llm(llm: LLM):
    """Use ``llm`` for ``get_llm()`` on this thread until the block ends."""
    token = _llm_override.set(llm)
    try:
        yield
    finally:
        _llm_override.reset(token)


def get_llm(settings: Settings | None = None) -> LLM:
    override = _llm_override.get()
    if override is not None:
        return override
    settings = settings or load_settings()
    if settings.llm_backend == "ollama":
        return OllamaLLM(settings.ollama_host, settings.llm_model)
    if settings.llm_backend == "llamacpp":
        return LlamaCppLLM(settings.llamacpp_model_path)
    if settings.llm_backend == "groq":
        return GroqLLM(settings.groq_api_key, settings.groq_model)
    return DeterministicLLM()


def narrate(task: str, facts: dict[str, Any], llm: LLM | None = None) -> tuple[str, dict[str, Any]]:
    """Return prose plus a fidelity record.

    The deterministic backend returns the template directly. Any other
    backend is checked. A failed check, an empty draft, or a transport
    error is replaced by the template. The caller shows the replacement,
    not the rejected draft.
    """
    llm = llm or get_llm()
    safe = render(task, facts)
    if llm.name == "deterministic":
        check = check_narrative(safe, facts)
        text = safe + "\n_Narrative source: deterministic template._\n"
        return text, {
            "ok": check.ok,
            "backend": llm.name,
            "unknown": check.unknown,
            "rewritten": False,
            "error": "",
        }
    error = ""
    draft = ""
    try:
        draft = llm.complete(system=SYSTEM_PROMPT, user=prompt_for(task, facts), temperature=0.1)
    except Exception as exc:  # network, missing model, or a refused status
        error = safe_call_reason(exc)
    check = check_narrative(draft, facts) if draft else None
    if check is not None and check.ok:
        text = draft.rstrip() + "\n\n_Narrative source: model draft accepted by the numeric-fidelity check._\n"
        return text, {
            "ok": True,
            "backend": llm.name,
            "unknown": [],
            "rewritten": False,
            "error": "",
        }
    text = safe + "\n_Narrative source: deterministic template. The model draft was rejected or unavailable._\n"
    return text, {
        "ok": False,
        "backend": llm.name,
        "unknown": [] if check is None else check.unknown,
        "rewritten": True,
        "error": error,
    }


_STATUS_AUDIENCES = (
    ("customer", "status_customer"),
    ("internal", "status_internal"),
    ("leadership", "status_leadership"),
)


def narrate_status(facts: dict[str, Any], llm: LLM | None = None) -> dict[str, tuple[str, dict[str, Any]]]:
    """Three audience notes.

    The deterministic backend still renders each template. A hosted model
    gets one call for all three, so a week-4 replay stays near six calls
    instead of sixteen.
    """
    llm = llm or get_llm()
    if llm.name == "deterministic":
        return {audience: narrate(task, facts, llm) for audience, task in _STATUS_AUDIENCES}
    draft = ""
    error = ""
    try:
        draft = llm.complete(
            system=(
                SYSTEM_PROMPT
                + " Do not say the rate exceeds or stays within the spec unless FACTS shows that comparison."
            ),
            user=(
                "Write three notes from the same FACTS: customer, internal, and leadership.\n"
                "Start each note with its marker on its own line, exactly:\n"
                "<<<customer>>>\n<<<internal>>>\n<<<leadership>>>\n"
                + prompt_for("status", facts)
            ),
            temperature=0.1,
        )
    except Exception as exc:
        error = safe_call_reason(exc)
    sections = _split_status(draft)
    rendered: dict[str, tuple[str, dict[str, Any]]] = {}
    for audience, task in _STATUS_AUDIENCES:
        section = sections.get(audience, "")
        check = check_narrative(section, facts) if section else None
        if check is not None and check.ok:
            text = section.rstrip() + "\n\n_Narrative source: model draft accepted by the numeric-fidelity check._\n"
            rendered[audience] = (
                text,
                {"ok": True, "backend": llm.name, "unknown": [], "rewritten": False, "error": ""},
            )
            continue
        safe = render(task, facts)
        text = safe + "\n_Narrative source: deterministic template. The model draft was rejected or unavailable._\n"
        rendered[audience] = (
            text,
            {
                "ok": False,
                "backend": llm.name,
                "unknown": [] if check is None else check.unknown,
                "rewritten": True,
                "error": error,
            },
        )
    return rendered


def _split_status(draft: str) -> dict[str, str]:
    import re

    matches = list(re.finditer(r"<<<(customer|internal|leadership)>>>", draft))
    parts: dict[str, str] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(draft)
        parts[match.group(1)] = draft[start:end].strip()
    return parts
