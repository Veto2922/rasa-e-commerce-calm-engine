# Project Roadmap & To-Do List — E-Commerce Shoes Order & Return Assistant (Rasa CALM)

> **Goal:** Replicate the exact same **English E-Commerce Shoes Order & Return Assistant** use case, Clean Architecture, PostgreSQL + Alembic data layer, FastAPI backend, Gradio UI, Loguru logging, Docker Compose stack, and CI pipeline from `rasa3-conversational-ops-engine`, replacing **Rasa Open Source 3.6** (NLU/stories/rules/forms) with **Rasa Pro CALM 3.23** (`SearchReadyLLMCommandGenerator`, `FlowPolicy`, YAML flows, `from_llm`/`controlled` slots, and CALM custom actions).
>
> **Status:** Phases 1–8 implemented, verified, and pushed to `origin/dev` (live 5-service `docker compose up --build -d` check ready whenever a free `POSTGRES_PORT` is assigned).

---

## Companion Specifications

- [Architecture & Rasa 3 → CALM Parity Guide](architecture.md)
- [Conversational Flows Specification (CALM)](conversational_flows.md)
- [Database Schema Specification](database_schema.md)
- [REST API Contracts](api_contracts.md)
- [Testing & Evaluation Plan](evaluation_plan.md)

---

## Phase 1: Domain, Flow & Schema Design
- [x] Study reference project (`D:\GAN_AI\agent_framwork\rasa\rasa3-conversational-ops-engine`) end-to-end.
- [x] Compare installed Python / package versions (`Python 3.13.1`, `rasa-pro 3.23.1`, `rasa-sdk 3.23.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `sqlalchemy 2.0.59`, `fastapi 0.162.7`, `uvicorn 0.58.0`, `httpx 0.29.0`, `psycopg2-binary 2.9.13`).
- [x] Create `docs/` specifications before writing any code:
  - [x] `docs/TODO.md`
  - [x] `docs/architecture.md`
  - [x] `docs/conversational_flows.md`
  - [x] `docs/database_schema.md`
  - [x] `docs/api_contracts.md`
  - [x] `docs/evaluation_plan.md`
- [x] Finalize design decisions (see [architecture.md §5](architecture.md#5-finalized-decisions)):
  - [x] Keep `EnterpriseSearchPolicy` & starter flows (`feedback`, `show_faqs`, `human_handoff`) and adapt them + `rasa/docs/` to the Shoes Order & Return e-commerce use case.
  - [x] Keep `nlg: type: rephrase` (Gemini response rephraser) enabled (`rephrase_all: False`).
  - [x] Install **Gradio 5+** and use its current `gr.Chatbot` messages API.
  - [x] Use official **`rasa/rasa-pro:3.23.1`** Docker base image (verify `psycopg2-binary`, pass `RASA_LICENSE` & `GEMINI_API_KEY` at runtime).

---

## Phase 2: Modular Project Structure, Dependencies & Configuration
- [x] Add required dependencies using `uv add` (and dev group with `uv add --dev`):
  - Runtime: `alembic`, `asyncpg`, `loguru`, `python-dotenv`, `gradio>=5` (`gradio==6.34.0` installed with `tomlkit` uv override; explicitly declared `fastapi`, `uvicorn[standard]`, `httpx`, `pydantic-settings`, `sqlalchemy`, `psycopg2-binary` in `pyproject.toml`).
  - Dev: `pytest`, `pytest-asyncio`, `ruff`.
- [x] Configure `[tool.ruff]` in `pyproject.toml` (`target-version = "py313"`, `line-length = 88`, exclude `src/database/alembic/versions`).
- [x] Create the modular directory layout:
  - `src/` (`core/`, `database/models/`, `database/repositories/`, `database/alembic/`, `schemas/`, `services/`, `routes/`, `ui/`)
  - `tests/`
  - `docker/`
  - `logs/` (with `.gitkeep`)
  - `.github/workflows/`
- [x] Add `.env.example`, `.dockerignore`, and update `.gitignore` (ignore `.env`, `logs/*.log`, `rasa/models/`, `.rasa/`, etc.).
- [x] Preserve Rasa Pro / Gemini env vars (`RASA_LICENSE`, `GEMINI_API_KEY`) alongside all app/DB/service vars in `.env.example` (do not commit secrets).
- [x] Implement `src/core/config.py` using **Pydantic v2 `pydantic_settings.BaseSettings`** (`SettingsConfigDict`, `@field_validator`).
- [x] Implement `src/core/logging.py` with **Loguru** (console/JSON stdout + rotating `<service>.log` and `<service>_error.log` in `logs/` + stdlib logging interception).
- [x] Implement `src/core/exceptions.py` with custom `AppException` hierarchy and FastAPI exception handlers returning the standard JSON error envelope.

---

## Phase 3: PostgreSQL + SQLAlchemy 2.0 + Alembic + Seed Data (`src/database/`)
- [x] Implement `src/database/base.py` using SQLAlchemy 2.0 `DeclarativeBase` with naming conventions.
- [x] Implement `src/database/session.py` (`to_async_database_url`, `to_sync_database_url`, `create_db_engine`, `create_session_factory`, `get_db`).
- [x] Create 3 SQLAlchemy 2.0 ORM models in `src/database/models/`:
  - [x] `Shoe` (`shoes` table — `id`, `name`, `size`, `price`, `stock_quantity`, `uq_shoes_name_size`, `ix_shoes_name_lower`, check constraints).
  - [x] `Order` (`orders` table — `id`, `order_code`, `customer_name`, `shoe_id`, `status`, `total_price`, `created_at`, `ON DELETE RESTRICT`, regex/status/length checks).
  - [x] `ReturnRequest` (`return_requests` table — `id`, `return_code`, `order_id`, `reason`, `status`, `created_at`, partial unique index `uq_return_requests_active_order`, `ON DELETE RESTRICT`, checks).
- [x] Implement async repositories in `src/database/repositories/`:
  - [x] `ShoeRepository`
  - [x] `OrderRepository` (with `order_code_seq` sequence generator & `SELECT ... FOR UPDATE` / atomic stock decrement)
  - [x] `ReturnRepository` (with `return_code_seq` sequence generator & active return duplicate check)
- [x] Configure Alembic in `src/database/alembic.ini` and `src/database/alembic/env.py` (sync URL conversion + `%` escaping).
- [x] Create initial migration `0001_initial_schema.py` (sequences `order_code_seq` starting at `1001`, `return_code_seq` starting at `2001`, tables, indexes, check constraints, partial unique index).
- [x] Implement idempotent `src/database/seed.py` seeding the exact **16 shoe SKUs** and **3 demo orders** (`ORD-1001`, `ORD-1002`, `ORD-1003`) plus `sync_order_code_sequence`.
- [x] Configure `SQLTrackerStore` (PostgreSQL via env vars) in `rasa/endpoints.yml`.

---

## Phase 4: FastAPI Backend (`src/schemas/`, `src/services/`, `src/routes/`, `src/main.py`)
- [x] Define Pydantic v2 request/response schemas in `src/schemas/`:
  - [x] `order.py` (`ShoeResponse`, `ShoeListResponse`, `OrderCreateRequest`, `OrderResponse`)
  - [x] `return_request.py` (`ReturnCreateRequest`, `ReturnResponse`)
  - [x] `chat.py` (`ChatRequest`, `ChatButton`, `ChatMessage`, `ChatResponse`)
- [x] Implement DI services in `src/services/`:
  - [x] `OrderService` (catalog listing, atomic order placement, order lookup with computed return eligibility)
  - [x] `ReturnService` (eligibility verification, atomic return creation, duplicate-return `409` translation, lookup)
  - [x] `ChatService` (async proxy to Rasa REST webhook `{RASA_URL}/webhooks/rest/webhook`)
- [x] Implement `src/routes/dependencies.py` and split FastAPI routers:
  - [x] `health.py` (`GET /api/v1/health`)
  - [x] `orders.py` (`GET /api/v1/orders/shoes`, `POST /api/v1/orders`, `GET /api/v1/orders/{order_code}`)
  - [x] `returns.py` (`POST /api/v1/returns`, `GET /api/v1/returns/{return_code}`)
  - [x] `chat.py` (`POST /api/v1/chat`)
- [x] Wire app factory, lifespan (Loguru + shared `httpx.AsyncClient` + engine disposal), exception handlers, and routers in `src/main.py`.
- [x] Add `pytest` unit & endpoint tests (`tests/conftest.py`, `tests/test_schemas.py`, `tests/test_services.py`, `tests/test_routes.py`).

---

## Phase 5: Rasa CALM Shoes Assistant (`rasa/`)
- [x] Keep `rasa/config.yml` with `SearchReadyLLMCommandGenerator`, `FlowPolicy`, and `EnterpriseSearchPolicy` (FAISS over `./docs` with `gemini-flash` and `gemini-embeddings`).
- [x] Update `rasa/endpoints.yml` with env-expanded `action_endpoint.url` (`${RASA_ACTION_ENDPOINT_URL}`), PostgreSQL `tracker_store`, `nlg: type: rephrase` (kept enabled via `gemini-flash`), and `model_groups` (`gemini-flash`, `gemini-embeddings`).
- [x] Verify `rasa/credentials.yml` keeps the `rest:` channel enabled.
- [x] Adapt starter general flows (`rasa/data/general/`, `rasa/domain/general/`), `rasa/prompts/rephraser_demo_personality_prompt.jinja2`, and `rasa/docs/` KB documents to the Shoes Order & Return assistant:
  - [x] Update `hello`, `help`, `goodbye`, `pattern_session_start`, and `pattern_cannot_handle` messaging for the shoe store.
  - [x] Update `show_faqs` to list real shoe ordering, sizing, shipping, and return FAQs (instead of Rasa/CALM FAQs).
  - [x] Keep & tailor `leave_feedback` (post-conversation feedback) and `human_handoff` (escalating order/return issues to a live support agent).
  - [x] Populate `rasa/docs/` with concise shoe store policy/catalog/sizing/return KB markdown for `EnterpriseSearchPolicy`.
- [x] Create CALM domain files under `rasa/domain/ecommerce/`:
  - [x] `shared.yml` (shared status/error slots & responses such as `utter_backend_unavailable`)
  - [x] `order_shoe.yml` (order slots, validation/execution actions, order responses)
  - [x] `request_return.yml` (return slots, validation/execution actions, return responses)
- [x] Create CALM flow files under `rasa/data/ecommerce/`:
  - [x] `order_shoe.yml` (`collect` `shoe_model`, `shoe_size`, `customer_name`, `confirm_order` with `ask_before_filling: true`, branch on `confirm_order` and `backend_unavailable` / `action_error_code`)
  - [x] `request_return.yml` (`collect` `order_code`, branch on eligibility, `collect` `return_reason`, `confirm_return` with `ask_before_filling: true`, branch on `confirm_return` and `backend_unavailable` / `action_error_code`)
- [x] Implement modular custom actions in `rasa/actions/`:
  - [x] `backend_client.py` (async `httpx` client mirroring reference contract & error normalization)
  - [x] `order_actions.py` (`ValidateShoeModel`, `ValidateShoeSize`, `ValidateCustomerName`, `ActionCreateOrder`)
  - [x] `return_actions.py` (`ValidateOrderCode`, `ValidateReturnReason`, `ActionCreateReturn`)
  - [x] `__init__.py` (exposes all action classes cleanly)
- [x] Add `pytest` unit tests for the CALM custom actions in `tests/test_actions.py` (with mocked `BackendClient`).

---

## Phase 6: Training, Validation & E2E Evaluation
- [x] Validate Rasa project (`rasa data validate` inside `rasa/`).
- [x] Author CALM E2E test cases under `rasa/tests/e2e_test_cases/` (with stubbed actions and live backend suites):
  - [x] Order happy path (step-by-step & inline multi-slot extraction)
  - [x] Order cancellation (`confirm_order: false`)
  - [x] Return happy path (`ORD-1001`) and ineligible (`ORD-1003`)
  - [x] Return cancellation (`confirm_return: false`)
  - [x] Greeting, help, FAQs, goodbye, and feedback hygiene (`without_stub/general/`)
- [x] Train model (`rasa train --out models`) inside `rasa/` (`models/20261221-154653-citric-consultant.tar.gz`).
- [x] Run `rasa test e2e` and record results in `docs/evaluation_report.md` (5/5 stubbed ecommerce, 1/1 `hello.yml`, 2/2 `patterns.yml` — all 100%).

---

## Phase 7: Gradio Chat UI (`src/ui/gradio_app.py`)
- [x] Implement `src/ui/gradio_app.py` connected strictly to FastAPI `POST /api/v1/chat`:
  - [x] `ChatAPIClient` + `ChatClientProtocol` + `ChatSessionController`
  - [x] Gradio 6 (`6.34.0`) compatible `gr.Chatbot` messages format (`{"role": ..., "content": ...}`)
  - [x] Example order, return & FAQ prompts (`Air Runner Pro`, `Classic Street`, `ORD-1001`, `ORD-1002`)
  - [x] Session reset button (rotates `sender_id`)
  - [x] Loguru logging to `logs/ui.log` / `logs/ui_error.log`
- [x] Add `pytest` unit tests in `tests/test_ui.py`.

---

## Phase 8: Dockerization, Docker Compose, CI/CD & README
- [x] Create Dockerfiles under `docker/`:
  - [x] `Dockerfile.backend` (Python 3.13-slim + `uv`, non-root `appuser`, healthcheck)
  - [x] `Dockerfile.actions` (Python 3.13-slim + `uv`, `rasa-sdk`, `httpx`, `litellm`, non-root `appuser`, healthcheck)
  - [x] `Dockerfile.rasa` (`FROM rasa/rasa-pro:3.23.1`, verifies/installs `psycopg2-binary`, copies config/domain/data/docs/prompts, creates `/app/models`, passes `RASA_LICENSE` & `GEMINI_API_KEY` at runtime)
  - [x] `Dockerfile.ui` (Python 3.13-slim + `uv`, `gradio==6.34.0`, non-root `appuser`, healthcheck)
- [x] Create `docker-compose.yml` linking `postgres`, `backend`, `actions`, `rasa`, and `ui` with health-gated startup order and shared `shoes_ops_net` network.
- [x] Add `.github/workflows/ci.yml` (`ruff check`, `pytest`, and conditional `rasa data validate` — using GitHub secret `RASA_LICENSE` + endpoint env defaults).
- [x] Replace root `README.md` with complete setup guide, architecture diagram, API summary, sample dialogues, and evaluation results.
- [x] Verify offline & automated checks: `ruff check` (0 errors), `pytest -v` (52/52 passed), `alembic upgrade head --sql` (DDL verified), `rasa data validate` (0 errors), `rasa train` (model saved), `rasa test e2e` (`with_stub/ecommerce` 5/5, `hello.yml` 1/1, `patterns.yml` 2/2 — all 100%), `docker compose config -q` (exit 0).
- [ ] Run full live 5-service stack check (`docker compose up --build -d` + live `without_stub/ecommerce` E2E test — ready to run after assigning a free `POSTGRES_PORT` in `.env` if port `5432` is already in use).
