"""Runtime settings.

Secrets are read from the environment only. ``Settings.__repr__`` never
prints a Jira token or an openFDA key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Promised validity ≥ 98% is an invalid-rate spec of ≤ 2%.
PROMISED_VALIDITY = 0.98
SPEC_INVALID_RATE = round(1.0 - PROMISED_VALIDITY, 2)

_LLM_BACKENDS = {"deterministic", "ollama", "llamacpp", "groq"}

# Local Ollama default is Meta Llama 3.1 8B.
# llama3.2:1b is the suggested small tag for a laptop that cannot run 8B.
# The public demo narrates with Groq's free tier. llama-3.1-8b-instant
# returns 404 model_not_found, so a saved id for that model is rewritten
# to the current default before the call.
DEFAULT_LLM_MODEL = "llama3.1:8b"
HOSTED_LLM_MODEL = "llama3.2:1b"
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
DEFAULT_WEEK1_GROQ_MODEL = "qwen/qwen3.8-27b"
WEEK1_GROQ_FALLBACK = "qwen/qwen3.8-27b"
RETIRED_GROQ_MODELS = frozenset({"llama-3.1-8b-instant", "llama-3.3-70b-versatile"})
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


def groq_model_name(value: str) -> str:
    """The hosted model id. A retired id uses the current default."""
    chosen = str(value or "").strip() or DEFAULT_GROQ_MODEL
    if chosen in RETIRED_GROQ_MODELS:
        return DEFAULT_GROQ_MODEL
    return chosen


def find_repo_root() -> Path:
    """Locate the repo whether the process was started from it or from site-packages."""
    here = Path(__file__).resolve()
    candidates = [Path.cwd(), *here.parents]
    for candidate in candidates:
        if (candidate / "pyproject.toml").is_file() and (candidate / "scenarios").is_dir():
            return candidate
        if (candidate / "pyproject.toml").is_file() and (candidate / "src" / "invalid_agent").is_dir():
            return candidate
    return here.parents[2]


def _display_mode(value: str) -> str:
    mode = value.strip().lower()
    if mode in {"real", "anonymized"}:
        return mode
    return "real"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            found[key] = value
    return found


def load_dotenv() -> None:
    """Read gitignored ``.env`` and ``.env.local`` without overriding the process environment.

    ``.env.local`` wins over ``.env``. That is the file ``neon deploy`` writes.
    CLI and Streamlit entry points call this. ``load_settings`` does not.
    Pytest sets ``INVALID_AGENT_SKIP_DOTENV`` so a local file cannot leak in.
    """
    if os.environ.get("INVALID_AGENT_SKIP_DOTENV") == "1":
        return
    root = find_repo_root()
    merged: dict[str, str] = {}
    merged.update(_parse_env_file(root / ".env"))
    merged.update(_parse_env_file(root / ".env.local"))
    for key, value in merged.items():
        if key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Settings:
    llm_backend: str
    ollama_host: str
    llm_model: str
    llamacpp_model_path: str
    jira_base_url: str
    jira_email: str
    jira_api_token: str
    jira_project_key: str
    jira_owner_passcode: str
    openfda_api_key: str
    database_url: str
    database_url_readonly: str
    demo_readonly_password: str
    groq_api_key: str
    groq_model: str
    week1_groq_model: str
    data_backend: str
    manufacturer_display: str
    spec_invalid_rate: float
    promised_validity: float
    repo_root: Path
    out_dir: Path

    @property
    def jira_enabled(self) -> bool:
        """True only when a site, an email, and a token are all present."""
        return bool(self.jira_base_url and self.jira_email and self.jira_api_token)

    @property
    def rules_only(self) -> bool:
        return self.llm_backend == "deterministic"

    def redacted(self) -> dict[str, object]:
        """Safe-to-log view. Tokens are masked, not omitted, so a missing key is obvious."""
        return {
            "llm_backend": self.llm_backend,
            "ollama_host": self.ollama_host,
            "llm_model": self.llm_model,
            "llamacpp_model_path": self.llamacpp_model_path,
            "jira_base_url": self.jira_base_url,
            "jira_email": self.jira_email,
            "jira_api_token": "***" if self.jira_api_token else "",
            "jira_project_key": self.jira_project_key,
            "jira_owner_passcode": "***" if self.jira_owner_passcode else "",
            "jira_enabled": self.jira_enabled,
            "openfda_api_key": "***" if self.openfda_api_key else "",
            "database_url": "***" if self.database_url else "",
            "database_url_readonly": "***" if self.database_url_readonly else "",
            "demo_readonly_password": "***" if self.demo_readonly_password else "",
            "groq_api_key": "***" if self.groq_api_key else "",
            "groq_model": self.groq_model,
            "week1_groq_model": self.week1_groq_model,
            "data_backend": self.data_backend,
            "manufacturer_display": self.manufacturer_display,
            "spec_invalid_rate": self.spec_invalid_rate,
            "promised_validity": self.promised_validity,
            "repo_root": str(self.repo_root),
            "out_dir": str(self.out_dir),
        }

    def __repr__(self) -> str:
        view = self.redacted()
        return (
            "Settings("
            f"llm_backend={view['llm_backend']!r}, "
            f"jira_enabled={view['jira_enabled']!r}, "
            f"spec_invalid_rate={view['spec_invalid_rate']!r})"
        )


def load_settings() -> Settings:
    """Build settings from the environment.

    Jira aliases from the build plan (``JIRA_SITE``, ``JIRA_URL``,
    ``JIRA_TOKEN``) are accepted. The names ``JIRA_BASE_URL`` and
    ``JIRA_API_TOKEN`` win when both are set.
    """
    backend = _env("LLM_BACKEND", "deterministic").lower()
    if backend in {"rules", "rules-only", "mock"}:
        backend = "deterministic"
    if backend not in _LLM_BACKENDS:
        backend = "deterministic"

    root = find_repo_root()
    out = Path(_env("INVALID_AGENT_OUT", str(root / "out")))
    return Settings(
        llm_backend=backend,
        ollama_host=_env("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/"),
        llm_model=_env("LLM_MODEL", DEFAULT_LLM_MODEL),
        llamacpp_model_path=_env("LLAMACPP_MODEL_PATH"),
        jira_base_url=(_env("JIRA_BASE_URL") or _env("JIRA_SITE") or _env("JIRA_URL")).rstrip("/"),
        jira_email=_env("JIRA_EMAIL"),
        jira_api_token=_env("JIRA_API_TOKEN") or _env("JIRA_TOKEN"),
        jira_project_key=_env("JIRA_PROJECT_KEY", "INV"),
        jira_owner_passcode=_env("JIRA_OWNER_PASSCODE"),
        openfda_api_key=_env("OPENFDA_API_KEY"),
        database_url=_env("DATABASE_URL"),
        database_url_readonly=_env("DATABASE_URL_READONLY"),
        demo_readonly_password=_env("DEMO_READONLY_PASSWORD"),
        groq_api_key=_env("GROQ_API_KEY"),
        groq_model=groq_model_name(_env("GROQ_MODEL", DEFAULT_GROQ_MODEL)),
        week1_groq_model=groq_model_name(
            _env("WEEK1_GROQ_MODEL", DEFAULT_WEEK1_GROQ_MODEL) or DEFAULT_WEEK1_GROQ_MODEL
        ),
        data_backend=_env("DATA_BACKEND", "synthetic").lower() or "synthetic",
        manufacturer_display=_display_mode(_env("MANUFACTURER_DISPLAY", "real")),
        spec_invalid_rate=SPEC_INVALID_RATE,
        promised_validity=PROMISED_VALIDITY,
        repo_root=root,
        out_dir=out,
    )
