# Rasa E-Commerce CALM Engine

A modular, containerized **English E-Commerce Shoes Order & Return Assistant** built with **Rasa Pro CALM `3.23`**, **Rasa SDK `3.23`**, **FastAPI**, **async SQLAlchemy 2.0**, **PostgreSQL (`pgvector`)**, **Alembic**, **Pydantic v2**, **Gradio 6**, and **Docker Compose**.

This project replicates the exact architecture, database schema, REST API contracts, seed data, logging, and containerization of `rasa3-conversational-ops-engine`, replacing Rasa Open Source (`DIETClassifier` / `TEDPolicy` / forms) with **Rasa CALM** (`SearchReadyLLMCommandGenerator`, `FlowPolicy`, `EnterpriseSearchPolicy`, Gemini response rephrasing, and declarative YAML flows).

---

## Key Features

- **Two transactional CALM workflows** with explicit confirmation gates (`ask_before_filling: true`) before any write:
  - **Place a Shoe Order (`order_shoe`):** collects `shoe_model`, `shoe_size`, and `customer_name`; verifies catalog & live stock via FastAPI; confirms summary; atomically decrements inventory; returns `ORD-XXXX`.
  - **Request a Return (`request_return`):** collects `order_code` (`ORD-XXXX`) and checks backend return eligibility; collects `return_reason`; confirms summary; prevents duplicate active returns; returns `RET-XXXX`.
- **Adapted CALM support & knowledge features:**
  - **`EnterpriseSearchPolicy`** (FAISS over `rasa/docs/shoe_store_kb.txt`) answering catalog, sizing, ordering, and return-policy questions.
  - **Gemini response rephrasing** (`nlg: type: rephrase`, `rephrase_all: False` so codes like `ORD-XXXX` / `RET-XXXX` stay exact).
  - **Tailored starter flows:** `hello`, `help`, `show_faqs`, `goodbye`, `leave_feedback`, and `human_handoff` (with LLM summarization and safe fallback).
- **Clean Architecture:** strict separation across FastAPI routers (`src/routes/`), DI services (`src/services/`), async repositories (`src/database/repositories/`), SQLAlchemy 2.0 ORM models (`src/database/models/`), Pydantic v2 schemas (`src/schemas/`), and a decoupled Rasa SDK action server (`rasa/actions/`) calling FastAPI strictly over HTTP.
- **Database Integrity:** PostgreSQL check constraints, `ON DELETE RESTRICT` foreign keys, functional case-insensitive index (`LOWER(name)`), partial unique index preventing duplicate active returns, and race-free sequence-backed code generation (`order_code_seq`, `return_code_seq`).
- **Observability & Safety:** rotating Loguru logs (`logs/`), standardized JSON error envelope, non-root `uv`-built Docker images, health-gated Compose startup, and GitHub Actions CI (`ruff`, `pytest`, conditional `rasa data validate`).

---

## Architecture

```mermaid
flowchart LR
    U["User"] --> UI["Gradio 6 UI (:7860)"]
    UI -- "POST /api/v1/chat" --> API["FastAPI Backend (:8000)"]
    API -- "REST Webhook" --> RASA["Rasa Pro CALM Server (:5005)"]
    RASA -- "LLM Commands / Search / Rephrasing" --> LLM["Gemini API (model_groups)"]
    RASA -- "Custom Actions" --> ACT["Rasa SDK Action Server (:5055)"]
    ACT -- "GET/POST /api/v1/orders & /returns" --> API
    API -- "Async SQLAlchemy 2.0 (asyncpg)" --> DB[("PostgreSQL 16 + pgvector")]
    RASA -- "SQLTrackerStore (psycopg2)" --> DB
```

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Conversational AI** | Rasa Pro CALM `3.23.1`, Rasa SDK `3.23.0` (`SearchReadyLLMCommandGenerator`, `FlowPolicy`, `EnterpriseSearchPolicy`, Gemini rephraser) |
| **Backend API** | FastAPI `0.162.7`, Uvicorn `0.58.0`, Pydantic v2 (`2.14.4`), `pydantic-settings` `2.16.4`, HTTPX `0.29.0` |
| **Data & Migrations** | PostgreSQL `16` (`pgvector/pgvector:pg16`), SQLAlchemy `2.0.59` (async), `asyncpg` `0.32.0`, `psycopg2-binary` `2.9.13`, Alembic `1.20.1` |
| **UI** | Gradio `6.34.0` (`src/ui/gradio_app.py`, messages API) |
| **Tooling & Logging** | Python `3.13.1`, `uv`, Loguru `0.8.0`, `pytest` `9.2.0`, `pytest-asyncio` `1.5.0`, `ruff` `0.17.8` |
| **Infra & CI** | Docker, Docker Compose (5 health-gated services), GitHub Actions |

---

## Quick Start (Docker Compose)

1. **Create `.env` from the template** and set your DB credentials, **`RASA_LICENSE`**, and **`GEMINI_API_KEY`**:
   ```cmd
   copy .env.example .env
   ```
   *(On macOS/Linux: `cp .env.example .env`.)*

2. **Train the Rasa CALM model locally** (into `rasa/models/`):
   ```cmd
   cd rasa
   uv run rasa train --out models
   cd ..
   ```

3. **Build and start all 5 services:**
   ```cmd
   docker compose up --build -d
   ```
   Startup order is health-gated: `postgres` → `backend` (auto-runs Alembic migrations + idempotent seeding) → `actions` → `rasa` (waits until model is loaded) → `ui`.

4. **Check service health:**
   ```cmd
   docker compose ps
   curl http://localhost:8000/api/v1/health
   ```

### Service Endpoints

| Service | Default URL | Notes |
| --- | --- | --- |
| **Gradio 6 Chat UI** | `http://localhost:7860` | Interactive chat with example prompts & session reset |
| **FastAPI Backend** | `http://localhost:8000/docs` | OpenAPI / Swagger UI (`/api/v1/...`) |
| **Rasa Pro CALM Server** | `http://localhost:5005` | REST webhook & `/status` |
| **Rasa Action Server** | `http://localhost:5055` | Custom actions webhook & `/health` |
| **PostgreSQL** | `localhost:${POSTGRES_PORT}` | Domain tables + Rasa `events` tracker table |

---

## Local Development Setup

```cmd
# 1. Install dependencies with uv
uv sync

# 2. Configure environment (add RASA_LICENSE & GEMINI_API_KEY)
copy .env.example .env

# 3. Apply Alembic migrations & seed sample data
uv run alembic -c src/database/alembic.ini upgrade head
uv run python -m src.database.seed

# 4. Run each service in separate terminals
uv run uvicorn src.main:app --reload
cd rasa && uv run rasa run actions --port 5055
cd rasa && uv run rasa run --enable-api --endpoints endpoints.yml --credentials credentials.yml --model models
uv run python -m src.ui.gradio_app
```

> **Note on `tomlkit` override:** `rasa-pro 3.23.1` pins `tomlkit>=0.15.0,<0.16.0` while `gradio 6.34.0` pins `<0.15.0`. `pyproject.toml` configures `[tool.uv] override-dependencies = ["tomlkit>=0.15.0,<0.16.0"]` for local dev parity. In Docker, `docker/Dockerfile.ui` runs Gradio in its own isolated container without `rasa-pro`.

### Linting, Unit Tests & CALM Validation

```cmd
# Ruff lint & pytest unit/endpoint/action/UI tests
uv run ruff check src rasa/actions tests
uv run pytest -v

# Validate Rasa CALM config, domain, flows, and docs
cd rasa
uv run rasa data validate

# Train & evaluate CALM E2E tests (requires RASA_LICENSE & GEMINI_API_KEY)
uv run rasa train --out models
set RASA_PRO_BETA_STUB_CUSTOM_ACTION=true
uv run rasa test e2e tests\e2e_test_cases\with_stub
```

---

## REST API Summary

Full contracts and error envelopes are in [docs/api_contracts.md](docs/api_contracts.md).

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | DB connectivity (`200` / `503`) and Rasa reachability |
| `GET` | `/api/v1/orders/shoes` | List/filter catalog SKUs (`name`, `size`, `in_stock`) |
| `POST` | `/api/v1/orders` | Create an order and atomically decrement stock |
| `GET` | `/api/v1/orders/{order_code}` | Fetch order details & computed return eligibility |
| `POST` | `/api/v1/returns` | Create a return request for an eligible order |
| `GET` | `/api/v1/returns/{return_code}` | Fetch return request details |
| `POST` | `/api/v1/chat` | Proxy user message to Rasa REST webhook |

---

## Seeded Demo Data

`src/database/seed.py` is idempotent and seeds **16 shoe SKUs** across 4 models (`Air Runner Pro`, `Classic Street`, `Trail Blazer X`, `Urban Glide`; EU sizes `40.0`–`43.0`, including out-of-stock SKUs `Air Runner Pro 43` and `Urban Glide 43`) plus **3 demo orders**:

| Order Code | Customer | Shoe | Status | Return Eligible? |
| --- | --- | --- | --- | --- |
| `ORD-1001` | Bob Jones | Air Runner Pro (`42.0`) | `delivered` | Yes |
| `ORD-1002` | David Park | Trail Blazer X (`41.0`) | `confirmed` | Yes |
| `ORD-1003` | Cara Lee | Classic Street (`40.0`) | `returned` | No |

---

## Sample Dialogues

### Place a Shoe Order
> **User:** I want to order shoes  
> **Bot:** Which shoe model would you like to order?  
> **User:** Air Runner Pro  
> **Bot:** What shoe size would you like?  
> **User:** 42  
> **Bot:** May I have your full name for the order?  
> **User:** Alice Smith  
> **Bot:** Please confirm your order: Air Runner Pro, size 42, for Alice Smith - Total: $120.0. Shall I place this order?  
> **User:** Yes, place order  
> **Bot:** Your order has been placed! Order code: ORD-1004.

### Request a Return
> **User:** I need to return order ORD-1001  
> **Bot:** What is the reason for returning order ORD-1001?  
> **User:** The size is too small  
> **Bot:** Please confirm your return request for ORD-1001 (reason: The size is too small). Shall I submit it?  
> **User:** Yes, submit return  
> **Bot:** Your return request has been submitted! Return code: RET-2001.

---

## Evaluation Results

Full metrics and findings are in [docs/evaluation_report.md](docs/evaluation_report.md).

| Evaluation Suite | Metric | Result |
| --- | --- | --- |
| **Lint (`ruff check`)** | Errors | **0 errors** |
| **Unit & Endpoint Tests (`pytest`)** | Pass Rate | **52 / 52 (100%)** |
| **Rasa Static Validation (`rasa data validate`)** | Exit Status | **Passed (`0`)** |
| **Rasa CALM Training (`rasa train`)** | Model Artifact | **`20261221-154653-citric-consultant.tar.gz`** |
| **CALM E2E (`with_stub/ecommerce`)** | Pass Rate | **5 / 5 (100%)** (`flow_started`/`action_executed`/`bot_uttered` 100%) |
| **CALM E2E (`without_stub/general/hello.yml`)** | Pass Rate | **1 / 1 (100%)** |
| **CALM E2E (`without_stub/general/patterns.yml`)** | Pass Rate | **2 / 2 (100%)** |
| **Docker Compose (`docker compose config -q`)** | Exit Status | **Passed (`0`)** |

---

## Documentation

- [Project Roadmap & TODO](docs/TODO.md)
- [Architecture & Rasa 3 → CALM Parity Guide](docs/architecture.md)
- [Conversational Flows Specification (CALM)](docs/conversational_flows.md)
- [Database Schema Specification](docs/database_schema.md)
- [REST API Contracts](docs/api_contracts.md)
- [Testing & Evaluation Plan](docs/evaluation_plan.md)
- [Evaluation Report](docs/evaluation_report.md)
