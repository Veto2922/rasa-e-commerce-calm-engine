# Architecture & Rasa Open Source → CALM Parity Guide

> **Purpose:** Document how `rasa-e-commerce-calm-engine` preserves **100% functional and architectural parity** with the reference project (`rasa3-conversational-ops-engine`), while swapping the conversational engine from **Rasa Open Source 3.6** to **Rasa Pro CALM 3.23** and modernizing the Python runtime stack to match Python 3.13.

---

## 1. System Architecture

```mermaid
flowchart LR
    U["User"] --> UI["Gradio UI (:7860)"]
    UI -- "POST /api/v1/chat" --> API["FastAPI Backend (:8000)"]
    API -- "REST Webhook" --> RASA["Rasa Pro CALM Server (:5005)"]
    RASA -- "LLM Commands / Rephrasing" --> LLM["Gemini API (model_groups)"]
    RASA -- "Custom Actions" --> ACT["Rasa SDK Action Server (:5055)"]
    ACT -- "GET/POST /api/v1/orders & /returns" --> API
    API -- "Async SQLAlchemy 2.0 (asyncpg)" --> DB[("PostgreSQL 16 + pgvector")]
    RASA -- "SQLTrackerStore (psycopg2)" --> DB
```

### Architectural Principles (Identical to Reference Project)
1. **Single Source of Truth:** FastAPI + PostgreSQL owns catalog inventory, stock decrements, order eligibility, and code generation (`ORD-XXXX`, `RET-XXXX`).
2. **Decoupled Action Server:** Custom actions in `rasa/actions/` communicate with FastAPI exclusively over HTTP via `BackendClient` — never importing `src/database/`.
3. **Clean Architecture (Backend):** `routes/` → `services/` → `database/repositories/` → `database/models/` → PostgreSQL.
4. **CALM Separation of Concerns:** Conversation control flow (step order, branching, confirmation gates, error routing) lives in declarative YAML **flows**; Python custom actions perform raw I/O (API validation & mutations) and return `SlotSet` events.
5. **Observability & Safety:** Structured rotating Loguru logs in `logs/`, unified JSON error envelope, non-root `uv`-built Docker containers, and health-gated Docker Compose startup.

---

## 2. Reference vs CALM Comparison

| Dimension | Reference (`rasa3-conversational-ops-engine`) | This Project (`rasa-e-commerce-calm-engine`) |
| --- | --- | --- |
| **Use Case** | English E-Commerce Shoes Order & Return Assistant | **Identical** |
| **Database Schema** | 3 tables (`shoes`, `orders`, `return_requests`), 2 sequences (`order_code_seq`, `return_code_seq`) | **Identical** |
| **Seed Data** | 16 shoe SKUs (4 models × sizes 40–43) + `ORD-1001..1003` | **Identical** |
| **REST API Contracts** | `/api/v1/health`, `/orders/shoes`, `/orders`, `/orders/{code}`, `/returns`, `/returns/{code}`, `/chat` | **Identical** |
| **Logging & Errors** | Loguru rotating logs (`logs/`) + unified error envelope | **Identical** |
| **Gradio UI** | Minimal chat UI on `:7860` calling `POST /api/v1/chat` | **Identical** (updated for Gradio 5+ API on Python 3.13) |
| **Docker Compose Services** | `postgres`, `backend`, `actions`, `rasa`, `ui` | **Identical** (plus `RASA_PRO_LICENSE` & `GEMINI_API_KEY` for `rasa`) |
| **Conversational Engine** | Rasa Open Source `3.6.21` | **Rasa Pro CALM `3.23.1`** |
| **Command Understanding** | `DIETClassifier`, `RegexEntityExtractor`, `FallbackClassifier` | **`SearchReadyLLMCommandGenerator`** (LLM: `gemini-flash`) |
| **Policy Engine** | `RulePolicy`, `TEDPolicy`, `order_form`, `return_form` | **`FlowPolicy` + `EnterpriseSearchPolicy`** (declarative YAML flows + shoe store KB search) |
| **Training Data** | `rasa/data/nlu.yml`, `rules.yml`, `stories.yml` | **`rasa/data/ecommerce/*.yml`**, `general/*.yml`, `system/patterns/*.yml` |
| **Domain Organization** | Single `rasa/domain.yml` | Split YAML files under **`rasa/domain/`** (existing repo convention) |
| **Slot Validation** | `FormValidationAction` (`validate_order_form`, `validate_return_form`) | Individual CALM **`validate_{slot_name}`** `Action` classes + YAML `rejections` |
| **Confirmation Gates** | `pending_confirmation` categorical slot + `affirm`/`deny` rules | **`confirm_order` / `confirm_return`** `bool` slots with `ask_before_filling: true` + `next: if/then/else` |
| **Bot E2E Testing** | `rasa/tests/test_stories.yml` + `rasa test nlu/core` | **`rasa/tests/e2e_test_cases/*.yml`** + `rasa test e2e` |
| **Python Version** | `3.9.21` | **`3.13.1`** (`>=3.13`) |
| **Pydantic** | v1 (`1.10.9`) | **v2 (`2.14.4`) + `pydantic-settings` (`2.16.4`)** |
| **SQLAlchemy** | `1.4.54` (future mode) | **`2.0.59`** (`DeclarativeBase`, `Mapped`, `mapped_column`) |
| **FastAPI / Uvicorn / HTTPX** | `0.125.0` / `0.39.0` / `0.28.1` | **`0.162.7` / `0.58.0` / `0.29.0`** |
| **Rasa SDK** | `3.6.2` | **`3.23.0`** |
| **Postgres Driver** | `psycopg2-binary 2.9.12` + `asyncpg` | **`psycopg2-binary 2.9.13`** + `asyncpg` |

---

## 3. Target Repository Structure

```text
rasa-e-commerce-calm-engine/
├── .github/workflows/ci.yml              # Ruff, pytest, and rasa data validate
├── .dockerignore
├── .env                                  # Local secrets & config (gitignored)
├── .env.example                          # Committed env template (incl. Rasa Pro & Gemini keys)
├── .gitignore
├── .python-version
├── docker/
│   ├── Dockerfile.backend                # FastAPI backend (Python 3.13, uv, non-root)
│   ├── Dockerfile.actions                # Rasa SDK 3.23 action server (Python 3.13, uv, non-root)
│   ├── Dockerfile.rasa                   # Rasa Pro CALM server + SQLTrackerStore driver
│   └── Dockerfile.ui                     # Gradio chat UI (Python 3.13, uv, non-root)
├── docker-compose.yml                    # postgres, backend, actions, rasa, ui
├── docs/
│   ├── TODO.md                           # Phased roadmap & checklist
│   ├── architecture.md                   # This file
│   ├── conversational_flows.md           # CALM flows, slots, actions & sample dialogues
│   ├── database_schema.md                # 3-table schema, constraints, sequences & seed plan
│   ├── api_contracts.md                  # REST API endpoints & error envelope
│   ├── evaluation_plan.md                # Testing & CALM E2E evaluation plan
│   └── evaluation_report.md              # (Phase 6) Measured results after training
├── logs/                                 # Rotating Loguru log files (.gitkeep committed)
├── rasa/
│   ├── config.yml                        # CALM pipeline & policies
│   ├── credentials.yml                   # REST webhook channel
│   ├── endpoints.yml                     # Action endpoint, SQLTrackerStore, model_groups, NLG
│   ├── actions/
│   │   ├── __init__.py                   # Exports all custom actions cleanly
│   │   ├── backend_client.py             # Async httpx client for FastAPI backend
│   │   ├── order_actions.py              # ValidateShoeModel/Size/Name + ActionCreateOrder
│   │   ├── return_actions.py             # ValidateOrderCode/Reason + ActionCreateReturn
│   │   └── action_human_handoff.py       # (Existing starter — keep or prune per decision)
│   ├── data/
│   │   ├── ecommerce/
│   │   │   ├── order_shoe.yml            # Primary Order flow
│   │   │   └── request_return.yml        # Primary Return flow
│   │   ├── general/                      # Hygiene flows (hello, help, goodbye, ...)
│   │   └── system/patterns/              # CALM system patterns (session_start, cannot_handle, correction, completed, search)
│   ├── domain/
│   │   ├── ecommerce/
│   │   │   ├── shared.yml                # Shared status/error slots & utter_backend_unavailable
│   │   │   ├── order_shoe.yml            # Order slots, actions & responses
│   │   │   └── request_return.yml        # Return slots, actions & responses
│   │   ├── general/                      # Hygiene responses
│   │   └── system/patterns/              # Pattern responses
│   ├── docs/                             # Optional KB docs if EnterpriseSearchPolicy is kept
│   ├── models/                           # Trained Rasa CALM model (.tar.gz, gitignored)
│   ├── prompts/                          # Optional rephraser prompt template
│   └── tests/
│       └── e2e_test_cases/               # CALM E2E test suites (without_stub / with_stub)
├── src/
│   ├── __init__.py
│   ├── main.py                           # FastAPI app factory & lifespan
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py                     # Pydantic v2 BaseSettings
│   │   ├── logging.py                    # Loguru setup & stdlib interception
│   │   └── exceptions.py                 # Custom AppException hierarchy & handlers
│   ├── database/
│   │   ├── __init__.py
│   │   ├── base.py                       # SQLAlchemy 2.0 DeclarativeBase
│   │   ├── session.py                    # Async engine, sessionmaker, get_db, URL converters
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── shoe.py
│   │   │   ├── order.py
│   │   │   └── return_request.py
│   │   ├── repositories/
│   │   │   ├── __init__.py
│   │   │   ├── shoe_repository.py
│   │   │   ├── order_repository.py
│   │   │   └── return_repository.py
│   │   ├── alembic/
│   │   │   ├── env.py
│   │   │   ├── script.py.mako
│   │   │   └── versions/
│   │   │       └── 0001_initial_schema.py
│   │   ├── alembic.ini
│   │   └── seed.py                       # Idempotent seed script (16 SKUs + 3 demo orders)
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── order.py
│   │   ├── return_request.py
│   │   └── chat.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── order_service.py
│   │   ├── return_service.py
│   │   └── chat_service.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── dependencies.py
│   │   ├── health.py
│   │   ├── orders.py
│   │   ├── returns.py
│   │   └── chat.py
│   └── ui/
│       ├── __init__.py
│       └── gradio_app.py                 # Gradio chat UI connected to POST /api/v1/chat
├── tests/
│   ├── conftest.py
│   ├── test_schemas.py
│   ├── test_services.py
│   ├── test_routes.py
│   ├── test_actions.py
│   └── test_ui.py
├── pyproject.toml
├── uv.lock
└── README.md
```

---

## 4. Environment Variables (`.env.example`)

All variables from the reference project are preserved, plus the Rasa Pro / Gemini variables required by CALM:

| Group | Variables |
| --- | --- |
| **App & Logging** | `APP_NAME`, `APP_ENV`, `APP_VERSION`, `DEBUG`, `LOG_LEVEL`, `LOG_FORMAT`, `LOG_DIR`, `LOG_ROTATION`, `LOG_RETENTION` |
| **FastAPI Backend** | `API_V1_PREFIX`, `BACKEND_HOST`, `BACKEND_PORT`, `BACKEND_BASE_URL`, `BACKEND_API_TIMEOUT_SECONDS` |
| **PostgreSQL** | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`, `DATABASE_URL` |
| **Rasa Pro & Actions** | `RASA_HOST`, `RASA_PORT`, `RASA_URL`, `RASA_TIMEOUT_SECONDS`, `RASA_ACTION_ENDPOINT_URL`, `RASA_TRACKER_DB_URL`, `ACTIONS_PORT` |
| **Rasa CALM / LLM** | `RASA_LICENSE`, `RASA_PRO_LICENSE` *(optional legacy alias if used by tooling)*, `GEMINI_API_KEY` |
| **Gradio UI** | `UI_HOST`, `UI_PORT`, `UI_API_URL` |

> **Security:** Never commit `.env`. Keep placeholder values in `.env.example` and supply real `RASA_LICENSE` / `GEMINI_API_KEY` via local `.env` or CI secrets.

---

## 5. Finalized Decisions

| # | Area | Final Decision | Rationale / Implementation Notes |
| --- | --- | --- | --- |
| **1** | **`EnterpriseSearchPolicy` & starter flows** | **Keep & adapt to Shoes E-Commerce** | Keep `EnterpriseSearchPolicy` (FAISS over `rasa/docs/`) and starter flows (`feedback`, `show_faqs`, `human_handoff`, `hello`, `help`, `goodbye`). Replace all generic/Rasa-demo text and `rasa/docs/` knowledge base content with Shoes Order & Return policies, catalog overview, return eligibility, sizing guide, and support handoff messaging. |
| **2** | **Response rephraser (`nlg: type: rephrase`)** | **Keep enabled (Gemini)** | Keep `nlg: type: rephrase` using `gemini-flash` and `rasa/prompts/rephraser_demo_personality_prompt.jinja2` (tuned for a friendly shoe-store assistant). Only set `rephrase: true` on conversational/non-critical utterances; keep order/return codes (`ORD-XXXX`, `RET-XXXX`) and validation error details accurate (`rephrase_all: False`). |
| **3** | **Gradio version** | **Install `gradio>=5` (`gradio==6.34.0` installed)** | Uses the current `gr.Chatbot` messages API (`[{"role": "user"|"assistant", "content": "..."}]`) instead of legacy Gradio 3 tuple pairs. Because `rasa-pro 3.23.1` pins `tomlkit>=0.15.0,<0.16.0` while `gradio` pins `<0.15.0`, `pyproject.toml` sets `[tool.uv] override-dependencies = ["tomlkit>=0.15.0,<0.16.0"]` for local dev parity; `docker/Dockerfile.ui` runs Gradio in its own isolated container without `rasa-pro`. |
| **4** | **Rasa Pro Docker base image** | **Official `rasa/rasa-pro:3.23.1` image** | Matches our local `rasa-pro 3.23.1` exactly, mirrors the reference project's `FROM rasa/rasa:3.6.21` pattern, ships pre-built with non-root user `1001`, and avoids slow source builds of native wheels (`faiss-cpu`, etc.) on `python:3.13-slim`. Verify `psycopg2-binary` inside the image and install via `uv pip install` only if missing. Pass `RASA_LICENSE` and `GEMINI_API_KEY` at runtime. |
