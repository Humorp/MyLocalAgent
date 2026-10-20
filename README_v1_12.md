# MyLocalAgent v1.12 — Runtime Engineering

v1.12 is the engineering close-out release for the v1.x Agent Runtime line.

It does **not** replace the features from v1.11. It adds a shared runtime layer around them:

- unified runtime configuration (`config/runtime.json`)
- environment-variable overrides
- structured JSONL logging
- Trace IDs
- runtime metrics
- Health Check
- shared Ollama/model configuration across Chat / Agent / Workflow / Multi-Agent / RAG
- a Streamlit diagnostics panel

## Important upgrade rule

This ZIP is an **overlay upgrade**. Copy it into your existing:

`F:\AI\projects\MyLocalAgent`

and choose **Replace / Merge**. Do **not** delete the old project directory first, because your earlier foundational files (`database.py`, `agent_client.py`, `backend/tools/...`, etc.) remain part of the project and are not recreated by this upgrade.

## New files

- `config/runtime.json`
- `backend/runtime_config.py`
- `backend/observability.py`
- `backend/health_check.py`
- `tests/runtime_smoke_test.py`
- `scripts/runtime_health.ps1`

## Modified files

- `backend/local_agent.py`
- `backend/workflow_engine.py`
- `backend/multi_agent_engine.py`
- `backend/rag_manager.py`
- `frontend/app.py`

## Architecture

```text
                     config/runtime.json
                            │
                            ▼
                    Runtime Config Layer
                            │
       ┌────────────────────┼─────────────────────┐
       ▼                    ▼                     ▼
     Chat               Agent Runtime          RAG/MCP
       │                    │                     │
       └────────────────────┼─────────────────────┘
                            ▼
                         Ollama

Every important run also emits structured events:

Agent / Workflow / Multi-Agent
             │
             ▼
          Trace ID
             │
             ▼
      data/logs/runtime.jsonl
             │
             ▼
 Runtime Diagnostics / Metrics
```

## 1. Smoke test

```powershell
cd "F:\AI\projects\MyLocalAgent"
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.runtime_smoke_test
```

Expected ending:

```text
=== PASS: v1.12 Runtime Engineering is ready ===
```

This test does not require Ollama to generate text. It validates config loading, endpoint derivation, environment overrides, Trace IDs and JSONL logging.

## 2. Real health check

With Ollama / MCP available, run:

```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\runtime_health.ps1"
```

It checks:

- runtime config
- Ollama reachability
- chat model / embedding model visibility
- RAG database state
- MCP SDK / server connection state

A failed optional MCP server can make the overall report show attention required; inspect the JSON for the exact component.

## 3. Start Streamlit

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

Open the left sidebar:

`🩺 Runtime 诊断 / Observability`

You can see:

- active provider / base URL / model names
- Agent iteration / parallel limits
- config validation errors
- environment overrides
- runtime health report
- JSONL log location
- recent structured events

## 4. runtime.json vs environment variables

`runtime.json` stores normal configuration, for example:

```json
{
  "model": {
    "provider": "ollama",
    "base_url": "http://127.0.0.1:11434",
    "chat_model": "qwen38-agent:latest"
  }
}
```

Environment variables can temporarily override selected settings:

```powershell
$env:MYLOCALAGENT_CHAT_MODEL="another-model:latest"
$env:MYLOCALAGENT_AGENT_MAX_ITERATIONS="7"
```

Secrets still do **not** belong in `runtime.json`; MCP credentials continue to come from environment variables.

## Why v1.12 matters for v2.0

Before v1.12, several modules hard-coded Ollama URLs and model names independently.

v1.12 first centralizes those settings behind a runtime configuration layer. This is deliberate preparation for v2.0:

```text
v1.12
Unified Model Configuration
        ↓
v2.0
ModelProvider abstraction
        ↓
 ┌──────────────┬───────────────────┐
 ▼              ▼                   ▼
OllamaProvider  LlamaCppProvider    OpenAICompatibleProvider
```

So v1.12 is the final consolidation step before we begin removing the Agent Runtime's direct dependency on Ollama.
