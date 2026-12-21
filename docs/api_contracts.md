# REST API Contracts Specification

> **Base URL:** `/api/v1` (FastAPI backend in `src/routes/`, **Pydantic v2** schemas in `src/schemas/`)
>
> **Content-Type:** `application/json`
>
> **Parity:** **100% identical** request/response contracts, status codes, and error envelope as `rasa3-conversational-ops-engine`.

---

## 1. Common Conventions

- **Identifier formats:**
  - Order code: `ORD-XXXX` (`^ORD-\d{4,}$`, trimmed & uppercased by backend).
  - Return code: `RET-XXXX` (`^RET-\d{4,}$`, trimmed & uppercased by backend).
- **Monetary values:** JSON numbers serialized to 2 decimals (e.g., `120.0`), implicit USD.
- **Timestamps:** ISO-8601 UTC strings (e.g., `"2026-12-21T14:00:00Z"`).
- **Standard Error Envelope:** All non-2xx application errors handled by `src/core/exceptions.py` return:

```json
{
  "error": {
    "code": "ORDER_NOT_FOUND",
    "message": "Order ORD-9999 was not found.",
    "details": null
  }
}
```

### Standard Error Code Mapping

| Domain Exception | HTTP Status | `error.code` |
| --- | --- | --- |
| Request validation error (Pydantic v2) | `422 Unprocessable Entity` | `VALIDATION_ERROR` |
| `ShoeNotFoundError` | `404 Not Found` | `SHOE_NOT_FOUND` |
| `OrderNotFoundError` | `404 Not Found` | `ORDER_NOT_FOUND` |
| `ReturnNotFoundError` | `404 Not Found` | `RETURN_NOT_FOUND` |
| `OutOfStockError` | `409 Conflict` | `OUT_OF_STOCK` |
| `OrderNotEligibleForReturnError` | `409 Conflict` | `ORDER_NOT_ELIGIBLE` |
| `DuplicateReturnRequestError` | `409 Conflict` | `DUPLICATE_RETURN` |
| `ChatServiceUnavailableError` | `503 Service Unavailable` | `RASA_UNAVAILABLE` |
| Unexpected internal error | `500 Internal Server Error` | `INTERNAL_ERROR` |

> **Pydantic v2 note:** In `validation_exception_handler`, ensure `exc.errors()` is JSON-safe (avoid non-serializable `ctx` exception objects) when embedding into `details.errors`.

---

## 2. Health Endpoint (`src/routes/health.py`)

### `GET /api/v1/health`

**Response — `200 OK`**
```json
{
  "status": "ok",
  "database": "connected",
  "rasa": "connected",
  "version": "0.1.0"
}
```

**Response — `503 Service Unavailable`** *(when PostgreSQL is unreachable)*
```json
{
  "status": "degraded",
  "database": "disconnected",
  "rasa": "unknown",
  "version": "0.1.0"
}
```

---

## 3. Orders Endpoints (`src/routes/orders.py`)

### 3.1 `GET /api/v1/orders/shoes`

**Query Parameters (all optional):**

| Param | Type | Description |
| --- | --- | --- |
| `name` | `string` | Case-insensitive partial or exact match on shoe model name |
| `size` | `number` | Exact shoe size filter (e.g., `42` or `42.5`) |
| `in_stock` | `boolean` | When `true`, returns only SKUs with `stock_quantity > 0` |

**Response — `200 OK`**
```json
{
  "items": [
    { "id": 1, "name": "Air Runner Pro", "size": 42.0, "price": 120.0, "stock_quantity": 5 },
    { "id": 2, "name": "Air Runner Pro", "size": 43.0, "price": 120.0, "stock_quantity": 0 }
  ],
  "total": 2
}
```

---

### 3.2 `POST /api/v1/orders`

**Request Body** (`OrderCreateRequest`)
```json
{
  "shoe_model": "Air Runner Pro",
  "size": 42.0,
  "customer_name": "Alice Smith"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `shoe_model` | `string` | Required, trimmed, length 1–120 (case-insensitive match) |
| `size` | `number` | Required, `> 0` and `<= 50` |
| `customer_name` | `string` | Required, trimmed, length 2–80 |

**Response — `201 Created`** (`OrderResponse`)
```json
{
  "order_code": "ORD-1004",
  "customer_name": "Alice Smith",
  "shoe_id": 1,
  "shoe_model": "Air Runner Pro",
  "size": 42.0,
  "status": "confirmed",
  "total_price": 120.0,
  "eligible_for_return": true,
  "ineligibility_reason": null,
  "created_at": "2026-12-21T14:00:00Z"
}
```

**Errors:** `404 SHOE_NOT_FOUND`, `409 OUT_OF_STOCK`, `422 VALIDATION_ERROR`.

---

### 3.3 `GET /api/v1/orders/{order_code}`

**Path Param:** `order_code` (`^ORD-\d{4,}$`, trimmed & uppercased).

**Response — `200 OK`** (`OrderResponse`) — includes `eligible_for_return` and `ineligibility_reason`.

**Errors:** `404 ORDER_NOT_FOUND`, `422 VALIDATION_ERROR`.

---

## 4. Returns Endpoints (`src/routes/returns.py`)

### 4.1 `POST /api/v1/returns`

**Request Body** (`ReturnCreateRequest`)
```json
{
  "order_code": "ORD-1001",
  "reason": "The size is too small"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `order_code` | `string` | Required, trimmed & uppercased, matches `^ORD-\d{4,}$` |
| `reason` | `string` | Required, trimmed, length 3–300 |

**Response — `201 Created`** (`ReturnResponse`)
```json
{
  "return_code": "RET-2001",
  "order_code": "ORD-1001",
  "reason": "The size is too small",
  "status": "pending",
  "created_at": "2026-12-21T14:05:00Z"
}
```

**Errors:** `404 ORDER_NOT_FOUND`, `409 ORDER_NOT_ELIGIBLE`, `409 DUPLICATE_RETURN`, `422 VALIDATION_ERROR`.

---

### 4.2 `GET /api/v1/returns/{return_code}`

**Path Param:** `return_code` (`^RET-\d{4,}$`, trimmed & uppercased).

**Response — `200 OK`** (`ReturnResponse`).

**Errors:** `404 RETURN_NOT_FOUND`, `422 VALIDATION_ERROR`.

---

## 5. Chat Endpoint (`src/routes/chat.py`)

### `POST /api/v1/chat`

Proxies the user message to Rasa Pro CALM's REST webhook (`POST {RASA_URL}/webhooks/rest/webhook`) and returns normalized messages.

**Request Body** (`ChatRequest`)
```json
{
  "sender_id": "gradio-a1b2c3d4e5f6",
  "message": "I want to order Air Runner Pro in size 42"
}
```

| Field | Type | Validation |
| --- | --- | --- |
| `sender_id` | `string` | Required, trimmed, length 1–100 |
| `message` | `string` | Required, trimmed, length 1–1000 |

**Response — `200 OK`** (`ChatResponse`)
```json
{
  "sender_id": "gradio-a1b2c3d4e5f6",
  "messages": [
    {
      "text": "May I have your full name for the order?",
      "buttons": []
    }
  ]
}
```

**Errors:** `422 VALIDATION_ERROR`, `503 RASA_UNAVAILABLE`.

---

## 6. Traceability Matrix (CALM Flows → Backend Endpoints)

| Caller | CALM Action / Component | Endpoint Called |
| --- | --- | --- |
| Rasa Action Server | `validate_shoe_model` | `GET /api/v1/orders/shoes` |
| Rasa Action Server | `validate_shoe_size` | `GET /api/v1/orders/shoes?name=...` |
| Rasa Action Server | `action_create_order` | `POST /api/v1/orders` |
| Rasa Action Server | `validate_order_code` | `GET /api/v1/orders/{order_code}` |
| Rasa Action Server | `action_create_return` | `POST /api/v1/returns` |
| Gradio UI | `src/ui/gradio_app.py` | `POST /api/v1/chat` |
| Docker / CI / Ops | Health checks | `GET /api/v1/health` |
| Lookup / QA | Inspection | `GET /api/v1/orders/{order_code}`, `GET /api/v1/returns/{return_code}` |
