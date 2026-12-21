# Conversational Flows Specification — Rasa CALM

> **Scope:** English (`language: en`) E-Commerce Shoes Assistant using **Rasa Pro CALM `3.23.x`** (`SearchReadyLLMCommandGenerator` + `FlowPolicy` + `EnterpriseSearchPolicy`), implementing the **exact same two core workflows** as `rasa3-conversational-ops-engine` (**Place a Shoe Order** and **Request a Return**), **adapted starter general flows** (`hello`, `help`, `goodbye`, `show_faqs`, `leave_feedback`, `human_handoff`), **Gemini response rephrasing** (`nlg: type: rephrase`, `rephrase_all: False`), and **CALM system patterns** (`pattern_cannot_handle`, `pattern_session_start`, `pattern_correction`, `pattern_completed`, `pattern_search`).
>
> **Status:** Draft specification — feeds directly into `rasa/data/ecommerce/`, `rasa/domain/ecommerce/`, `rasa/actions/`, and `rasa/tests/e2e_test_cases/`.

---

## 1. Design Principles (CALM Adaptation)

1. **Two-flow focus:** Only support placing shoe orders (`order_shoe`) and requesting returns (`request_return`), plus basic greeting/help/goodbye hygiene. Out-of-scope questions fall through to `pattern_cannot_handle`.
2. **Backend as source of truth:** Catalog lookup, stock checks, order eligibility, and code generation (`ORD-XXXX`, `RET-XXXX`) live strictly in the FastAPI backend—never hardcoded in Rasa actions.
3. **Explicit confirmation before writes:** Both flows collect a dedicated `bool` confirmation slot (`confirm_order`, `confirm_return`) with `ask_before_filling: true` before invoking `POST` mutation actions.
4. **Flow-owned business logic:** Unlike Rasa Open Source (where `FormValidationAction` / `ActionCreate*` uttered messages and controlled `pending_confirmation` slots), in CALM the **YAML flow owns branching and user messaging**, while **custom actions do raw HTTP I/O and return `SlotSet` events**.
5. **Single-shot & correction support out of the box:** `from_llm` slot mappings let users supply multiple details in one message (*"Order Air Runner Pro size 42 for Alice Smith"*) or correct a value mid-flow via `pattern_correction`.
6. **Clean slot lifecycle:** User-input slots reset automatically when a flow ends. Only output codes (`last_order_code`, `last_return_code`) persist across flows (custom-action-set slots persist by default).

---

## 2. Core Flows Inventory

| Flow ID | File | Purpose | Replaces (Rasa 3 OS) |
| --- | --- | --- | --- |
| `order_shoe` | `rasa/data/ecommerce/order_shoe.yml` | Collect model, size, customer name; validate via backend; confirm; create order (`ORD-XXXX`). | `order_shoe` intent + `order_form` + `pending_confirmation: order` rules |
| `request_return` | `rasa/data/ecommerce/request_return.yml` | Collect order code & verify eligibility; collect reason; confirm; create return (`RET-XXXX`). | `request_return` intent + `return_form` + `pending_confirmation: return` rules |
| `hello` | `rasa/data/general/hello.yml` | Greet user and summarize the 2 supported capabilities. | `greet` intent + `utter_greet` rule |
| `help` | `rasa/data/general/help.yml` | Explain how to place an order or request a return. | (implicit in `utter_greet` / `utter_default`) |
| `goodbye` | `rasa/data/general/goodbye.yml` | Polite shoe-store farewell linking to `leave_feedback`. | `goodbye` intent + `utter_goodbye` rule |
| `show_faqs` | `rasa/data/general/show_faqs.yml` | Display top shoe store FAQs (ordering, sizing, returns, eligibility). | (adapted starter flow) |
| `leave_feedback` | `rasa/data/general/feedback.yml` | Collect thumbs up/down feedback after a conversation (`if: False`). | (adapted starter flow) |
| `human_handoff` | `rasa/data/general/human_handoff.yml` | Confirm and hand off complex order/return issues to a live support agent. | (adapted starter flow) |
| `pattern_session_start` | `rasa/data/system/patterns/pattern_session_start.yml` | Shoe-store welcome message on session start. | `greet` |
| `pattern_search` | `rasa/data/system/patterns/pattern_search.yml` | Answer shoe store policy/catalog/FAQ questions from `rasa/docs/` via `EnterpriseSearchPolicy`. | (adapted starter pattern) |
| `pattern_cannot_handle` | `rasa/data/system/patterns/pattern_cannot_handle.yml` | Out-of-scope / unhandleable input reminder. | `nlu_fallback` + `utter_default` rule |
| `pattern_correction` | `rasa/data/system/patterns/pattern_correction.yml` | Handle mid-flow slot corrections naturally. | (manual re-entry) |
| `pattern_completed` | `rasa/data/system/patterns/pattern_completed.yml` | Graceful end-of-flow completion. | Form deactivation rule |

---

## 3. Slots & Mappings Inventory

### 3.1 Order Workflow Slots (`rasa/domain/ecommerce/order_shoe.yml`)

| Slot | Type | Mapping | Filled By | Validation / Notes |
| --- | --- | --- | --- | --- |
| `shoe_model` | `text` | `from_llm` | `collect: shoe_model` | Custom action `validate_shoe_model` checks `GET /api/v1/orders/shoes`; sets canonical name or clears + populates `available_models`. |
| `shoe_size` | `text` | `from_llm` | `collect: shoe_size` | Custom action `validate_shoe_size` parses numeric size (`1–50`), checks stock for `(shoe_model, shoe_size)`, sets `matched_shoe_id` & `matched_shoe_price`, or clears + populates `available_sizes`. |
| `customer_name` | `text` | `from_llm` | `collect: customer_name` | Custom action `validate_customer_name` checks length `2–80` and alphabetic characters (`^[A-Za-z][A-Za-z\s'\-.]{1,79}$`). |
| `confirm_order` | `bool` | `from_llm` | `collect: confirm_order` (`ask_before_filling: true`) | Explicit yes/no gate before calling `action_create_order`. |
| `matched_shoe_id` | `any` | `controlled` | `validate_shoe_size` | Internal SKU ID matched in catalog. |
| `matched_shoe_price` | `float` | `controlled` | `validate_shoe_size` | Unit price displayed in `utter_ask_confirm_order`. |
| `available_models` | `text` | `controlled` | `validate_shoe_model` | Comma-separated canonical catalog names for invalid-model feedback. |
| `available_sizes` | `text` | `controlled` | `validate_shoe_size` | Comma-separated in-stock sizes for out-of-stock feedback. |
| `last_order_code` | `text` | `controlled` | `action_create_order` | Generated `ORD-XXXX` code returned by backend (persists across flows). |

### 3.2 Return Workflow Slots (`rasa/domain/ecommerce/request_return.yml`)

| Slot | Type | Mapping | Filled By | Validation / Notes |
| --- | --- | --- | --- | --- |
| `order_code` | `text` | `from_llm` | `collect: order_code` | Custom action `validate_order_code` normalizes `ORD-XXXX`, calls `GET /api/v1/orders/{order_code}`, sets `is_order_eligible` & `ineligibility_reason`, or rejects format/404. |
| `return_reason` | `text` | `from_llm` | `collect: return_reason` | Domain/flow `rejections` or `validate_return_reason`: trimmed length `3–300`. |
| `confirm_return` | `bool` | `from_llm` | `collect: confirm_return` (`ask_before_filling: true`) | Explicit yes/no gate before calling `action_create_return`. |
| `is_order_eligible` | `bool` | `controlled` | `validate_order_code` | Drives immediate exit branch if order is ineligible. |
| `ineligibility_reason` | `text` | `controlled` | `validate_order_code` | Human-readable reason surfaced in `utter_order_not_eligible`. |
| `last_return_code` | `text` | `controlled` | `action_create_return` | Generated `RET-XXXX` code returned by backend (persists across flows). |

### 3.3 Shared Status / Error Slots (`rasa/domain/ecommerce/shared.yml`)

| Slot | Type | Mapping | Purpose |
| --- | --- | --- | --- |
| `backend_unavailable` | `bool` | `controlled` | Set `true` on HTTP timeout / connection failure / 5xx; reset `false` on success. Flow branches to `utter_backend_unavailable` and exits cleanly. |
| `action_error_code` | `text` | `controlled` | Backend envelope `error.code` (e.g., `OUT_OF_STOCK`, `ORDER_NOT_ELIGIBLE`, `DUPLICATE_RETURN`). |
| `action_error_message` | `text` | `controlled` | Backend envelope `error.message` for contextual user feedback. |

> **Why `controlled`?** External state, prices, eligibility flags, and error codes must **never** be hallucinated or overwritten by the LLM.

---

## 4. Flow 1 — Place a Shoe Order (`order_shoe`)

### 4.1 Flow Diagram

```mermaid
flowchart TD
    A["Flow: order_shoe<br/>(triggered by Command Generator)"] --> B["collect: shoe_model<br/>-> validate_shoe_model"]
    B -- "backend_unavailable" --> ERR["utter_backend_unavailable -> END"]
    B -- "invalid (cleared)" --> B
    B -- "valid" --> C["collect: shoe_size<br/>-> validate_shoe_size"]
    C -- "backend_unavailable" --> ERR
    C -- "invalid / out of stock (cleared)" --> C
    C -- "valid (sets matched_shoe_id, matched_shoe_price)" --> D["collect: customer_name<br/>-> validate_customer_name"]
    D -- "invalid (cleared)" --> D
    D -- "valid" --> E["collect: confirm_order (ask_before_filling: true)<br/>utter_ask_confirm_order"]
    E -- "confirm_order = false" --> F["utter_order_cancelled -> END"]
    E -- "confirm_order = true" --> G["action_create_order<br/>POST /api/v1/orders"]
    G -- "backend_unavailable" --> ERR
    G -- "action_error_code = OUT_OF_STOCK" --> H["utter_order_out_of_stock -> END"]
    G -- "other action_error_code" --> I["utter_order_failed -> END"]
    G -- "success (sets last_order_code)" --> J["utter_order_created (ORD-XXXX) -> END"]
```

### 4.2 Collect Step Descriptions (Guidance for LLM Command Generator)

| Step | `description` |
| --- | --- |
| Flow `order_shoe` | Help the user place a new shoe order by collecting the shoe model, shoe size, and customer name, confirming the order summary, and submitting it. |
| `collect: shoe_model` | Name of the shoe model to order from the catalog (e.g., Air Runner Pro, Classic Street, Trail Blazer X, Urban Glide). |
| `collect: shoe_size` | Numeric EU shoe size to order, whole or half size (e.g., 40, 41, 42, 42.5, 43). |
| `collect: customer_name` | Customer's full or first name for the order (2 to 80 letters, spaces, hyphens, or apostrophes; e.g., Alice Smith). |
| `collect: confirm_order` | Whether the user confirms placing the shoe order with the summarized model, size, customer name, and total price. |

### 4.3 Note on Validation Loop & Inline Entities

- In Rasa CALM, if the user provides `shoe_model`, `shoe_size`, and `customer_name` in their first message, `SearchReadyLLMCommandGenerator` fills all three slots immediately.
- When `validate_shoe_size` runs on a turn where `shoe_model` is not yet validated, it validates numeric format first and defers catalog stock check (or `validate_shoe_model` runs first in flow order because `collect: shoe_model` precedes `collect: shoe_size`).
- If `validate_shoe_size` returns `SlotSet("shoe_size", None)` after uttering `utter_shoe_out_of_stock` with `{available_sizes}`, CALM automatically re-asks `shoe_size` while keeping `shoe_model` intact.
- If `backend_unavailable` becomes `true`, the step's `next:` branch immediately transitions to `utter_backend_unavailable` and ends the flow cleanly (no infinite re-ask loop!).

---

## 5. Flow 2 — Request a Return (`request_return`)

### 5.1 Eligibility Rules (Authoritative in FastAPI Backend)

An order is eligible for return when:
1. `order_code` matches `^ORD-\d{4,}$` (trimmed and uppercased).
2. The order exists (`GET /api/v1/orders/{order_code}` returns `200`).
3. `orders.status` is `'confirmed'` or `'delivered'` (not `'returned'` or `'cancelled'`).
4. No active/completed return request (`pending`, `approved`, `completed`) exists for that order.

### 5.2 Flow Diagram

```mermaid
flowchart TD
    A["Flow: request_return<br/>(triggered by Command Generator)"] --> B["collect: order_code<br/>-> validate_order_code"]
    B -- "backend_unavailable" --> ERR["utter_backend_unavailable -> END"]
    B -- "bad format / 404 (cleared)" --> B
    B -- "is_order_eligible = false" --> C["utter_order_not_eligible (ineligibility_reason) -> END"]
    B -- "is_order_eligible = true" --> D["collect: return_reason<br/>-> validate_return_reason"]
    D -- "too short / empty (cleared)" --> D
    D -- "valid" --> E["collect: confirm_return (ask_before_filling: true)<br/>utter_ask_confirm_return"]
    E -- "confirm_return = false" --> F["utter_return_cancelled -> END"]
    E -- "confirm_return = true" --> G["action_create_return<br/>POST /api/v1/returns"]
    G -- "backend_unavailable" --> ERR
    G -- "ORDER_NOT_ELIGIBLE / DUPLICATE_RETURN" --> H["utter_order_not_eligible -> END"]
    G -- "other action_error_code" --> I["utter_return_failed -> END"]
    G -- "success (sets last_return_code)" --> J["utter_return_created (RET-XXXX) -> END"]
```

### 5.3 Collect Step Descriptions (Guidance for LLM Command Generator)

| Step | `description` |
| --- | --- |
| Flow `request_return` | Help the user submit a return request for an existing shoe order by collecting the order code and return reason, confirming the summary, and submitting it. |
| `collect: order_code` | Public order identifier starting with ORD- followed by at least 4 digits (e.g., ORD-1001, ORD-1002). |
| `collect: return_reason` | Brief explanation of why the customer is returning the order (3 to 300 characters; e.g., The size is too small, damaged on arrival). |
| `collect: confirm_return` | Whether the user confirms submitting the return request for the specified order code and reason. |

---

## 6. Custom Actions Inventory (`rasa/actions/`)

All custom actions are plain `rasa_sdk.Action` subclasses (no `FormValidationAction` in CALM) and accept an injectable `BackendClient` for unit testing.

| Action Name | Class / Module | Responsibility |
| --- | --- | --- |
| `validate_shoe_model` | `ValidateShoeModel` (`order_actions.py`) | Checks `GET /api/v1/orders/shoes`; sets canonical `shoe_model` or clears it and sets `available_models` (or `backend_unavailable`). |
| `validate_shoe_size` | `ValidateShoeSize` (`order_actions.py`) | Parses size (`1–50`), checks stock via `GET /api/v1/orders/shoes?name=...`; sets `shoe_size`, `matched_shoe_id`, `matched_shoe_price`, or clears `shoe_size` and sets `available_sizes` (or `backend_unavailable`). |
| `validate_customer_name` | `ValidateCustomerName` (`order_actions.py`) | Regex + alpha check (`2–80` chars); sets trimmed `customer_name` or clears it. |
| `action_create_order` | `ActionCreateOrder` (`order_actions.py`) | Calls `POST /api/v1/orders`; sets `last_order_code` or sets `backend_unavailable` / `action_error_code` / `action_error_message`. |
| `validate_order_code` | `ValidateOrderCode` (`return_actions.py`) | Extracts/uppercases `ORD-\d{4,}`, calls `GET /api/v1/orders/{order_code}`; sets `order_code`, `is_order_eligible`, `ineligibility_reason`, or clears `order_code` on bad format / 404 (or sets `backend_unavailable`). |
| `validate_return_reason` | `ValidateReturnReason` (`return_actions.py`) | Trims and verifies length `3–300`; sets `return_reason` or clears it. |
| `action_create_return` | `ActionCreateReturn` (`return_actions.py`) | Calls `POST /api/v1/returns`; sets `last_return_code` or sets `backend_unavailable` / `action_error_code` / `action_error_message`. |

> **Backend Client:** `rasa/actions/backend_client.py` mirrors the reference project's `BackendClient`, `BackendClientError`, `BackendUnavailableError`, and `BackendAPIError` exactly.

---

## 7. Responses Inventory (`utter_*`)

### Order Responses (`rasa/domain/ecommerce/order_shoe.yml`)
- `utter_ask_shoe_model` — Ask which shoe model the user wants to order.
- `utter_ask_shoe_size` — Ask for desired shoe size.
- `utter_ask_customer_name` — Ask for customer's full name.
- `utter_invalid_shoe_model` — Model not found; list `{available_models}`.
- `utter_invalid_shoe_size` — Unrecognized shoe size format.
- `utter_shoe_out_of_stock` — Selected size out of stock; list `{available_sizes}`.
- `utter_invalid_customer_name` — Invalid customer name input.
- `utter_ask_confirm_order` — Summarize `{shoe_model}`, size `{shoe_size}`, `{customer_name}`, Total `${matched_shoe_price}` and ask yes/no.
- `utter_order_created` — Order placed! Code: `{last_order_code}`.
- `utter_order_cancelled` — Order cancelled.
- `utter_order_out_of_stock` — SKU went out of stock before submission.
- `utter_order_failed` — Could not place order (`{action_error_message}`).

### Return Responses (`rasa/domain/ecommerce/request_return.yml`)
- `utter_ask_order_code` — Ask for order code (`ORD-XXXX`).
- `utter_ask_return_reason` — Ask reason for returning `{order_code}`.
- `utter_invalid_order_code_format` — Expected `ORD-XXXX` format.
- `utter_order_not_found` — No order exists with that code.
- `utter_order_not_eligible` — Order cannot be returned (`{ineligibility_reason}`).
- `utter_invalid_return_reason` — Reason missing or too short (3–300 chars).
- `utter_ask_confirm_return` — Summarize `{order_code}` and `{return_reason}` and ask yes/no.
- `utter_return_created` — Return submitted! Code: `{last_return_code}`.
- `utter_return_cancelled` — Return request cancelled.
- `utter_return_failed` — Could not submit return (`{action_error_message}`).

### Shared & Hygiene Responses
- `utter_backend_unavailable` — Temporary backend/service connectivity error.
- `utter_welcome` / `utter_hello` — Greeting stating the 2 supported actions (place a shoe order / request a return).
- `utter_what_can_you_do` — Help response listing the 2 supported workflows and example prompts.
- `utter_goodbye` — Polite farewell.
- `utter_no_relevant_answer_found` — Fallback message reminding user of the 2 supported workflows.

---

## 8. Sample Dialogues

### 8.1 Place a Shoe Order (Step-by-step)
> **User:** I want to order shoes  
> **Bot:** Which shoe model would you like to order?  
> **User:** Air Runner Pro  
> **Bot:** What shoe size would you like?  
> **User:** 42  
> **Bot:** May I have your full name for the order?  
> **User:** Alice Smith  
> **Bot:** Please confirm your order: Air Runner Pro, size 42, for Alice Smith - Total: $120.0. Shall I place this order?  
> **User:** Yes  
> **Bot:** Your order has been placed! Order code: ORD-1004.

### 8.2 Request a Return (Inline Entity)
> **User:** I need to return order ORD-1001  
> **Bot:** What is the reason for returning order ORD-1001?  
> **User:** The size is too small  
> **Bot:** Please confirm your return request for ORD-1001 (reason: The size is too small). Shall I submit it?  
> **User:** Yes, go ahead  
> **Bot:** Your return request has been submitted! Return code: RET-2001.

### 8.3 Invalid Order Code & Out-of-Scope
> **User:** Return 12345  
> **Bot:** That doesn't look like a valid order code. Please provide it in the format ORD-XXXX (e.g., ORD-1001).  
> **User:** What's the weather in Cairo?  
> **Bot:** Sorry, I can't help with that. I can help you place a shoe order or request a return.
