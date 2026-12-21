# Testing & Evaluation Plan — Rasa CALM

> **Purpose:** Replace the reference project's NLU/Core evaluation (`DIETClassifier`, `TEDPolicy`, `test_stories.yml`) with equivalent automated testing and **Rasa CALM E2E evaluation**, while keeping the exact same `pytest` coverage across schemas, services, routes, custom actions, and Gradio UI.

---

## 1. Automated Test Layers (`pytest`)

| Test File | Scope | Dependencies |
| --- | --- | --- |
| `tests/test_schemas.py` | Pydantic v2 validation, normalization (`ORD-XXXX`, `RET-XXXX`, trimming, bounds). | Pure unit tests |
| `tests/test_services.py` | `OrderService`, `ReturnService`, `ChatService` business logic & error mapping. | Async SQLite / mocked repos & HTTP client |
| `tests/test_routes.py` | FastAPI endpoints (`/health`, `/orders/*`, `/returns/*`, `/chat`) and error envelope. | `httpx.AsyncClient` + FastAPI test app |
| `tests/test_actions.py` | CALM actions (`ValidateShoeModel`, `ValidateShoeSize`, `ValidateCustomerName`, `ActionCreateOrder`, `ValidateOrderCode`, `ValidateReturnReason`, `ActionCreateReturn`). | Mocked `BackendClient` |
| `tests/test_ui.py` | Gradio `format_bot_messages`, `ChatAPIClient`, `ChatSessionController`, layout smoke test. | Mocked `httpx.Client` / fake client |

Run locally:
```cmd
uv run pytest -v
uv run ruff check src rasa/actions tests
```

---

## 2. Rasa CALM Validation & E2E Evaluation

Unlike Rasa Open Source 3.6 (which reports intent/entity F1 and `TEDPolicy` accuracy), CALM uses an LLM Command Generator (`SearchReadyLLMCommandGenerator`) + deterministic `FlowPolicy`. Evaluation focuses on **data validation** and **end-to-end conversation pass rate**.

### 2.1 Static Validation
```cmd
cd rasa
uv run rasa data validate
```
Verifies flow YAML syntax, slot references, `utter_*` / `utter_ask_*` responses, custom action registrations, and domain completeness.

### 2.2 E2E Test Cases (`rasa/tests/e2e_test_cases/`)

| Scenario | Suite | What It Verifies |
| --- | --- | --- |
| Order happy path (multi-turn) | `ecommerce/order_shoe.yml` | Collects model → size → name → `confirm_order: true` → `ORD-XXXX` |
| Order happy path (single-shot) | `ecommerce/order_shoe.yml` | Inline extraction jumps directly to confirmation |
| Order invalid model | `ecommerce/order_shoe.yml` | Rejects unknown model and lists catalog models |
| Order out of stock (`size 43`) | `ecommerce/order_shoe.yml` | Rejects out-of-stock SKU and lists available sizes |
| Order cancelled (`confirm_order: false`) | `ecommerce/order_shoe.yml` | Cancels without calling `action_create_order` |
| Return happy path (`ORD-1001`) | `ecommerce/request_return.yml` | Collects order code → reason → `confirm_return: true` → `RET-XXXX` |
| Return invalid format (`12345`) | `ecommerce/request_return.yml` | Prompts for `ORD-XXXX` format |
| Return not found (`ORD-9999`) | `ecommerce/request_return.yml` | Reports order not found and re-asks |
| Return ineligible (`ORD-1003`) | `ecommerce/request_return.yml` | Reports ineligible reason and exits cleanly |
| Return cancelled (`confirm_return: false`) | `ecommerce/request_return.yml` | Cancels without calling `action_create_return` |
| Out-of-scope query | `general/patterns.yml` | Triggers `pattern_cannot_handle` with capability reminder |
| Greeting, help, goodbye | `general/*.yml` | Clean hygiene responses |

Run after training:
```cmd
cd rasa
uv run rasa train --out models
uv run rasa test e2e tests/e2e_test_cases/without_stub
```

### 2.3 Target Metrics (to record in `docs/evaluation_report.md` in Phase 6)
- **`pytest` unit & endpoint tests:** 100% passing.
- **`ruff check`:** 0 errors.
- **`rasa data validate`:** 0 errors.
- **`rasa test e2e` pass rate:** Track passed/total test cases, flow triggering accuracy, slot extraction accuracy, confirmation-gate adherence, and failure root causes (prompt/description tweaks vs action logic).
- **End-to-end live Docker smoke test:** Place an order via Gradio UI (`:7860`), verify stock decrement in PostgreSQL, then submit a return request for `ORD-1001` and verify `RET-2001` creation + duplicate-return rejection.
