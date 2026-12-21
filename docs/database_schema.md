# Relational Database Schema Specification

> **Database:** PostgreSQL 16 (`pgvector/pgvector:pg16`), managed via **SQLAlchemy 2.0** (`2.0.59`, async `asyncpg` at runtime + sync `psycopg2` for Alembic) and **Alembic** migrations in `src/database/`.
>
> **Scope:** **Identical** 3-table normalized schema as `rasa3-conversational-ops-engine` — `shoes`, `orders`, and `return_requests` — supporting both core workflows in [conversational_flows.md](conversational_flows.md).

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    SHOES ||--o{ ORDERS : "ordered in"
    ORDERS ||--o{ RETURN_REQUESTS : "may have"

    SHOES {
        int id PK
        varchar(120) name "NOT NULL"
        numeric(4_1) size "NOT NULL"
        numeric(10_2) price "NOT NULL, > 0"
        int stock_quantity "NOT NULL, >= 0"
    }

    ORDERS {
        int id PK
        varchar(16) order_code UK "NOT NULL, ORD-XXXX"
        varchar(80) customer_name "NOT NULL"
        int shoe_id FK "NOT NULL -> shoes.id"
        varchar(20) status "NOT NULL, default 'confirmed'"
        numeric(10_2) total_price "NOT NULL, > 0"
        timestamptz created_at "NOT NULL, default now()"
    }

    RETURN_REQUESTS {
        int id PK
        varchar(16) return_code UK "NOT NULL, RET-XXXX"
        int order_id FK "NOT NULL -> orders.id"
        varchar(300) reason "NOT NULL"
        varchar(20) status "NOT NULL, default 'pending'"
        timestamptz created_at "NOT NULL, default now()"
    }
```

> **Note:** Rasa Pro's `SQLTrackerStore` manages its own `events` table in PostgreSQL (configured in `rasa/endpoints.yml` via env vars), kept separate from the 3 domain tables above.

---

## 2. Table Definitions

### 2.1 `shoes`

Stores one row per `(name, size)` SKU variant in the catalog.

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `name` | `VARCHAR(120)` | `NOT NULL` | Display model name (e.g., `Air Runner Pro`) |
| `size` | `NUMERIC(4, 1)` | `NOT NULL`, `CHECK (size > 0)` | Whole & half sizes (e.g., `42.0`, `42.5`) |
| `price` | `NUMERIC(10, 2)` | `NOT NULL`, `CHECK (price > 0)` | Unit price (`Decimal`, avoids rounding drift) |
| `stock_quantity` | `INTEGER` | `NOT NULL`, `DEFAULT 0`, `CHECK (stock_quantity >= 0)` | Current available inventory |

**Constraints & Indexes:**
- `uq_shoes_name_size`: `UNIQUE (name, size)`
- `ix_shoes_name_lower`: functional index on `LOWER(name)` for fast case-insensitive catalog lookup.

---

### 2.2 `orders`

Stores placed customer shoe orders (quantity = 1 SKU per order).

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `order_code` | `VARCHAR(16)` | `NOT NULL`, `UNIQUE`, `CHECK (order_code ~ '^ORD-[0-9]{4,}$')` | Public code (e.g., `ORD-1001`) |
| `customer_name` | `VARCHAR(80)` | `NOT NULL`, `CHECK (char_length(trim(customer_name)) >= 2)` | Customer full or first name |
| `shoe_id` | `INTEGER` | `NOT NULL`, `REFERENCES shoes(id) ON DELETE RESTRICT` | Ordered SKU variant |
| `status` | `VARCHAR(20)` | `NOT NULL`, `DEFAULT 'confirmed'`, `CHECK (status IN ('confirmed', 'delivered', 'returned', 'cancelled'))` | Lifecycle status |
| `total_price` | `NUMERIC(10, 2)` | `NOT NULL`, `CHECK (total_price > 0)` | Snapshot of `shoes.price` at order time |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | UTC creation timestamp |

**Constraints & Indexes:**
- `uq_orders_order_code`: unique index on `order_code`
- `ix_orders_shoe_id`: index on `shoe_id`

**Return eligibility rules:**
- Eligible statuses: `confirmed`, `delivered`.
- Ineligible statuses: `returned`, `cancelled`.
- Also ineligible if any `return_requests` row for `order_id` has status in `('pending', 'approved', 'completed')`.

---

### 2.3 `return_requests`

Stores customer return requests linked to an existing order.

| Column | PostgreSQL Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | `PRIMARY KEY`, identity/autoincrement | Surrogate key |
| `return_code` | `VARCHAR(16)` | `NOT NULL`, `UNIQUE`, `CHECK (return_code ~ '^RET-[0-9]{4,}$')` | Public code (e.g., `RET-2001`) |
| `order_id` | `INTEGER` | `NOT NULL`, `REFERENCES orders(id) ON DELETE RESTRICT` | Target order |
| `reason` | `VARCHAR(300)` | `NOT NULL`, `CHECK (char_length(trim(reason)) >= 3)` | User-provided return reason |
| `status` | `VARCHAR(20)` | `NOT NULL`, `DEFAULT 'pending'`, `CHECK (status IN ('pending', 'approved', 'rejected', 'completed'))` | Lifecycle status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT NOW()` | UTC creation timestamp |

**Constraints & Indexes:**
- `uq_return_requests_return_code`: unique index on `return_code`
- `ix_return_requests_order_id`: index on `order_id`
- `uq_return_requests_active_order`: partial unique index on `(order_id) WHERE status IN ('pending', 'approved', 'completed')` (and matching `sqlite_where` for unit tests).

---

## 3. Code Generation & Transaction Invariants

1. **PostgreSQL Sequences:**
   - `order_code_seq` starting at `1001` → generates `ORD-1001`, `ORD-1002`, ... (4+ digits).
   - `return_code_seq` starting at `2001` → generates `RET-2001`, `RET-2002`, ... (4+ digits).
2. **Atomic order creation & stock decrement:**
   - Lock `shoes` row (`SELECT ... FOR UPDATE`) or conditional decrement `UPDATE shoes SET stock_quantity = stock_quantity - 1 WHERE id = :shoe_id AND stock_quantity > 0`.
   - Snapshot `shoes.price` into `orders.total_price`.
   - Commit both operations in a single transaction; roll back on error.
3. **Atomic return request creation:**
   - Lock target `orders` row (`SELECT ... FOR UPDATE`).
   - Re-check status in `('confirmed', 'delivered')` and absence of active return request.
   - Insert `return_requests` row; translate unique-index violations into HTTP `409 Conflict` (`DUPLICATE_RETURN`).
4. **Audit preservation:** `ON DELETE RESTRICT` prevents cascading deletes of referenced shoes or orders.
5. **SQLAlchemy 2.0 implementation note:** Use `DeclarativeBase` (with explicit constraint naming conventions matching `0001_initial_schema.py`), `Mapped[...]` / `mapped_column(...)`, and `async_sessionmaker(expire_on_commit=False)`.

---

## 4. Seed Data (`src/database/seed.py`)

Idempotent seed data matching the reference project verbatim:

- **16 Shoe SKUs** (4 models × sizes `40.0`–`43.0`, including out-of-stock SKUs for testing):
  - `Air Runner Pro` (`$120.00`): `40.0` (6), `41.0` (4), `42.0` (5), `43.0` (**0**)
  - `Classic Street` (`$95.00`): `40.0` (8), `41.0` (7), `42.0` (5), `43.0` (3)
  - `Trail Blazer X` (`$135.00`): `40.0` (4), `41.0` (5), `42.0` (3), `43.0` (2)
  - `Urban Glide` (`$110.00`): `40.0` (6), `41.0` (4), `42.0` (6), `43.0` (**0**)
- **3 Demo Orders** (with `sync_order_code_sequence` advancing `order_code_seq` past `1003`):

| Order Code | Customer | Shoe | Status | Return Eligible? |
| --- | --- | --- | --- | --- |
| `ORD-1001` | Bob Jones | Air Runner Pro (`42.0`) | `delivered` | Yes |
| `ORD-1002` | David Park | Trail Blazer X (`41.0`) | `confirmed` | Yes |
| `ORD-1003` | Cara Lee | Classic Street (`40.0`) | `returned` | No |

- **No demo returns seeded** so testers can immediately create `RET-2001` against `ORD-1001`.

---

## 5. Module Mapping

| Table | ORM Model | Repository |
| --- | --- | --- |
| `shoes` | `src/database/models/shoe.py` (`Shoe`) | `src/database/repositories/shoe_repository.py` (`ShoeRepository`) |
| `orders` | `src/database/models/order.py` (`Order`) | `src/database/repositories/order_repository.py` (`OrderRepository`) |
| `return_requests` | `src/database/models/return_request.py` (`ReturnRequest`) | `src/database/repositories/return_repository.py` (`ReturnRepository`) |
