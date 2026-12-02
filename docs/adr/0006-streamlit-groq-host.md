# ADR 0006: Streamlit Community Cloud and Groq's free tier

## Status

Accepted.

## Context

The public demo has to run without a paid host and without Ollama, because Community Cloud does not run Ollama. Local development already uses Ollama with `llama3.1:8b`. CI must not need a network.

## Decision

The page is `app/streamlit_app.py` on Streamlit Community Cloud. The configured narrator is Groq's free tier. `DEFAULT_GROQ_MODEL` in `src/invalid_agent/config.py` is `qwen/qwen3.8-27b`. `llama-3.1-8b-instant` is rewritten to that id before the request. The week judges use the same model. A week judge times out after 15 seconds. An empty body, a 429, or a 5xx is tried once more. A timeout is not tried again. The failure note is the exception class or the HTTP status. Local `ollama` stays available through `LLM_MODEL`. `deterministic` is the default and the CI path. It fills a template and does not open a socket. The public MAUDE table is still the Neon read path from ADR 0001. This demo does not add a paid database or a paid model.

## Consequences

- A missing `GROQ_API_KEY` leaves the page on the template. The key is not committed.
- The hosted model can change when Groq retires a free model. The constant is the place that change is recorded. The comment in `config.py` already notes one such retirement.
- Latency and accuracy numbers in `evals/reports/2026-10-20.md` are the deterministic run. They are not a Groq score.

## Alternatives

- Run Ollama on the host. Community Cloud cannot. A paid VM could, and this project refuses a paid host.
- Call a paid chat API. Rejected. The PRD keeps the demo at no paid model spend.
