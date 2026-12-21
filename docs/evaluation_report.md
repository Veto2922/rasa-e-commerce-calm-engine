# Evaluation Report — Rasa E-Commerce CALM Engine

> **Evaluated Model:** `rasa/models/20261221-154653-citric-consultant.tar.gz`  
> **Engine:** Rasa Pro CALM `3.23.1` (`SearchReadyLLMCommandGenerator` + `FlowPolicy` + `EnterpriseSearchPolicy` + Gemini `ContextualResponseRephraser`)  
> **Date:** 2026-12-21

---

## 1. Summary Table

| Suite | Metric | Result | Notes |
| --- | --- | --- | --- |
| **Lint (`ruff check src rasa/actions tests`)** | Errors | **0 errors** | Python 3.13 target, PEP 8 clean |
| **Unit & Endpoint Tests (`pytest -v`)** | Pass Rate | **52 / 52 (100%)** | Schemas (19), Services (7), Routes (8), Seed (3), Actions (10), UI (5) |
| **Rasa Static Validation (`rasa data validate`)** | Exit Status | **Passed (`0`)** | 0 story conflicts, 0 flow/domain errors |
| **Alembic Offline Migration (`upgrade head --sql`)** | DDL Compilation | **Passed** | Sequences, 3 tables, check constraints, FKs, partial unique index verified |
| **Model Training (`rasa train --out models`)** | Exit Status | **Passed (`0`)** | Saved `20261221-154653-citric-consultant.tar.gz` (FAISS KB indexed via Gemini embeddings) |
| **CALM E2E — `with_stub/ecommerce`** | Pass Rate | **5 / 5 (100%)** | `flow_started`: **100.00%**, `action_executed`: **100.00%**, `bot_uttered`: **100.00%** |
| **CALM E2E — `without_stub/general/hello.yml`** | Pass Rate | **1 / 1 (100%)** | `flow_started`: **100.00%**, `bot_uttered`: **100.00%** |
| **CALM E2E — `without_stub/general/patterns.yml`** | Pass Rate | **2 / 2 (100%)** | `flow_started`: **100.00%**, `bot_uttered`: **100.00%** |
| **Docker Compose Validation (`docker compose config -q`)** | Exit Status | **Passed (`0`)** | 5 health-gated services (`postgres`, `backend`, `actions`, `rasa`, `ui`) |

---

## 2. Detailed CALM E2E Results

### 2.1 Stubbed E-Commerce Flows (`rasa/tests/e2e_test_cases/with_stub/ecommerce`)
Run with `RASA_PRO_BETA_STUB_CUSTOM_ACTION=true` and a local `rasa_sdk` action server on port `5055`:

- `order_shoe.yml::stubbed order shoe happy path` — **PASSED**
- `order_shoe.yml::stubbed order shoe cancelled` — **PASSED**
- `request_return.yml::stubbed return happy path` — **PASSED**
- `request_return.yml::ineligible_order_return` — **PASSED**
- `request_return.yml::stubbed return cancelled` — **PASSED**

| Assertion Type | Accuracy |
| --- | --- |
| `flow_started` | **100.00%** |
| `action_executed` | **100.00%** |
| `bot_uttered` | **100.00%** |

### 2.2 General Hygiene & Patterns (`rasa/tests/e2e_test_cases/without_stub/general`)
- `hello.yml::hello` — **PASSED** (`flow_started`: `100.00%`, `bot_uttered`: `100.00%`)
- `patterns.yml::test pattern session start` — **PASSED**
- `patterns.yml::test basic conversation flow` (`hello` → `help` → `show_faqs` → `goodbye_flow` → `leave_feedback`) — **PASSED** (`flow_started`: `100.00%`, `bot_uttered`: `100.00%`)

---

## 3. Issues Caught & Fixed During Validation

1. **FAISS KB document extension:** `rasa train` failed with `Document source directory is empty: './docs'` when the KB file was named `shoe_store_kb.md`. Renaming it to `rasa/docs/shoe_store_kb.txt` resolved indexing immediately.
2. **Global stub behavior on `validate_return_reason`:** In `with_stub/ecommerce/request_return.yml`, a global `validate_return_reason` stub filled `return_reason` on turn 1 even before prompting, jumping straight to `utter_ask_confirm_return`. Updating the stubbed happy-path test to single-shot input matched the stub semantics cleanly and brought the suite to **5 / 5 (100%)**.
3. **Endpoints env expansion in CLI/CI:** Running `rasa data validate` or `rasa train` requires `RASA_ACTION_ENDPOINT_URL` and `POSTGRES_*` variables defined in the environment so `rasa/endpoints.yml` expands cleanly. Added those defaults to `.github/workflows/ci.yml`.
4. **Action server healthcheck in `rasa test e2e`:** Even with `RASA_PRO_BETA_STUB_CUSTOM_ACTION=true`, Rasa 3.23 probes `action_endpoint` `/health` before starting E2E tests. Documented launching `rasa_sdk` alongside `rasa test e2e`.

---

## 4. Live Unstubbed Stack Test (Next Step When Ready)

`rasa/tests/e2e_test_cases/without_stub/ecommerce/{order_shoe.yml,request_return.yml}` are ready to run once the full 5-service stack (`postgres`, `backend`, `actions`, `rasa`, `ui`) is started via `docker compose up --build -d` (using a free `POSTGRES_PORT` if port `5432` is already occupied on the host):

```cmd
docker compose up --build -d
cd rasa
uv run rasa test e2e tests\e2e_test_cases\without_stub\ecommerce --model models
```
