# Orders API

A multi-organisation order-tracking REST API built with **Django**, **Django REST Framework** and
**PostgreSQL 16**. Two organisations can use the same deployment while seeing only their own
customers and orders. Every user belongs to one organisation and has either an `admin` (read/write)
or `viewer` (read-only) role.

This project was built as the River Learning take-home exercise. AI tooling was used during
development; see [AI_USAGE.md](AI_USAGE.md) for an honest account of how.

---

## Contents

- [Overview and features](#overview-and-features)
- [Technology stack](#technology-stack)
- [Architecture and project layout](#architecture-and-project-layout)
- [Data model](#data-model)
- [Running the project](#running-the-project)
- [Environment variables](#environment-variables)
- [Migrations and demo data](#migrations-and-demo-data)
- [Demo accounts](#demo-accounts)
- [API reference](#api-reference)
- [Order workflow](#order-workflow)
- [Roles and permissions](#roles-and-permissions)
- [Organisation isolation](#organisation-isolation)
- [Testing and continuous integration](#testing-and-continuous-integration)
- [Assumptions, trade-offs and scope](#assumptions-trade-offs-and-scope)
- [Verification notes](#verification-notes)

---

## Overview and features

- **Two organisations, one API**: every query is scoped to the authenticated user's organisation.
  A foreign ID behaves exactly like a non-existent one (`404` with the same body), so the API never
  reveals that another organisation's record exists.
- **JWT authentication**: email/password login, short-lived access tokens (30 minutes),
  refresh tokens (1 day) and server-side logout via refresh-token blacklisting.
- **Roles**: `admin` users manage customers, create/edit orders and move them through the
  workflow. `viewer` users have strictly read-only access and receive `403` on every write.
- **Customers**: create, read, update and delete, scoped per organisation. Deleting a customer that
  has orders is rejected with `409 customer_has_orders` (customer history is never silently
  removed). Email, when provided, is normalised to lowercase and unique within an organisation.
- **Orders with line items**: each order has a customer and 1–100 line items
  (`product_name`, `quantity`, `unit_price`). Totals are **always calculated on the server** using
  `Decimal` arithmetic; client-supplied totals, statuses and organisation IDs are ignored.
- **Locked workflow**: `pending → confirmed → shipped → delivered`, with cancellation allowed from
  `pending` and `confirmed`. `delivered` and `cancelled` are terminal. Only `pending` orders can be
  edited; once confirmed an order is locked for editing (`409 order_locked`).
- **Listing**: all list endpoints are paginated (`page`, `page_size`, default 20, max 100) and
  newest-first (`-created_at, -id`). Orders can be filtered with `?status=`.
- **Idempotent demo seed**: `python manage.py seed_demo` creates two organisations, four users,
  six customers and ten orders across every status. Running it again changes nothing.
- **Production-style packaging**: slim Docker image running as a non-root user,
  Docker Compose stack with PostgreSQL health checks, an entrypoint that migrates and optionally
  seeds before starting gunicorn, and a GitHub Actions pipeline that runs the test suite against
  PostgreSQL 16 and smoke-tests the real Compose stack.

---

## Technology stack

| Concern | Choice |
| --- | --- |
| Language | Python 3.11 |
| Framework | Django 5.2, Django REST Framework 3.16 |
| Authentication | `djangorestframework-simplejwt` 5.5 (with token blacklist app) |
| Database | PostgreSQL 16 (via `psycopg` 3) |
| Production server | gunicorn 23 |
| Container | Docker, Docker Compose |
| Lint | ruff |
| Tests | Django's built-in test runner + DRF `APIClient` |
| CI | GitHub Actions (PostgreSQL service + Docker Compose smoke job) |

Exact pinned versions are in [`requirements.txt`](requirements.txt) and
[`requirements-dev.txt`](requirements-dev.txt).

---

## Architecture and project layout

```
.
├── config/                 # Django project: settings, root URLs, WSGI/ASGI
├── common/                 # Shared utilities
│   ├── exceptions.py       # Conflict (HTTP 409) with machine-readable code
│   ├── mixins.py           # OrganisationScopedQuerysetMixin
│   ├── pagination.py       # Page-number pagination (20 default, 100 max)
│   ├── testing.py          # Test helpers and factory functions
│   ├── views.py            # /api/health/
│   ├── management/commands/seed_demo.py
│   └── tests/
├── accounts/               # Organisation and custom User models, JWT auth
├── customers/              # Customer CRUD, organisation-scoped
├── orders/                 # Order and OrderItem models
│   ├── workflow.py         # Single source of truth for allowed transitions
│   ├── services.py         # Transactional create / edit / transition logic
│   ├── serializers.py      # Input validation and response shapes
│   └── views.py            # OrderViewSet incl. transition action
├── Dockerfile
├── docker-compose.yml
├── entrypoint.sh
├── .github/workflows/ci.yml
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── AI_USAGE.md
└── README.md
```

Key design decisions:

- **The organisation is never read from the request body.** It always comes from
  `request.user.organisation` in views/services (or the user's own object when logged in).
- **Querysets are scoped centrally** through `OrganisationScopedQuerysetMixin`, so list, detail,
  update, delete and transition all share the same isolation guarantee.
- **Workflow rules live in one table** (`orders/workflow.py:TRANSITIONS`). The transition service,
  the error response's `allowed_transitions` list and the tests all use it, so they cannot drift
  apart.
- **Writes go through services** (`orders/services.py`) inside `@transaction.atomic`, using
  `select_for_update()` to lock the order row while editing or transitioning. Totals are
  re-computed from the persisted line items, never accumulated from client input.
- **The API is JSON-only** and API-only: no Django admin, sessions, templates or static files.

---

## Data model

```
Organisation 1───* User          (role: admin | viewer; email unique, USERNAME_FIELD)
Organisation 1───* Customer      (email unique per organisation when non-empty)
Organisation 1───* Order         (status, total_amount calculated by the server)
Customer     1───* Order         (PROTECTed: customers with orders cannot be deleted)
Order        1───* OrderItem     (product_name, quantity, unit_price; CASCADE)
```

- **`Organisation`** — `name` (unique).
- **`User`** — custom user model with `email` (unique, lowercased), `organisation` (FK, PROTECT),
  `role` (`admin`/`viewer`, enforced by a database check constraint). Passwords are hashed by
  Django. Login uses email + password.
- **`Customer`** — `organisation`, `name` (required), `email`, `phone`, `address` (optional).
  A partial unique constraint enforces `(organisation, email)` uniqueness only for non-empty emails,
  so many customers without an email can coexist. Indexed on
  `(organisation, -created_at, -id)` for the default listing order.
- **`Order`** — `organisation`, `customer`, `status` (default `pending`, check-constrained to the
  five statuses), `total_amount` (`DecimalField(max_digits=20, decimal_places=2)`,
  check-constrained to be non-negative). Indexed on `(organisation, status)` for filtering and on
  `(organisation, -created_at, -id)` for the default listing order.
- **`OrderItem`** — `order` (CASCADE, `related_name="items"`), `product_name` (max 255),
  `quantity` (check `>= 1`), `unit_price` (`DecimalField(max_digits=12, decimal_places=2)`,
  check `> 0`). `line_total` is `unit_price × quantity`. Line items are returned ordered by `id`.

**Why `max_digits=20` for `total_amount`?** Validation limits are: at most 100 items per order,
quantity `1..100,000`, unit price `0.01..9,999,999,999.99`. The largest possible total is therefore
`100 × 100,000 × 9,999,999,999.99 = 99,999,999,999,900,000.00`, which has 17 integer digits plus
two decimal places = 19 digits. Twenty digits leaves safe headroom so a valid order can never fail
to persist. This is covered by a test that submits that exact maximum order.

---

## Running the project

### Option A — Docker Compose (recommended)

Prerequisites: Docker with the Compose plugin. Nothing else is needed.

```bash
cp .env.example .env        # optional: edit secrets/ports; defaults work out of the box
docker compose up --build
```

What happens:

1. `db` starts `postgres:16-alpine` with a named volume and a `pg_isready` health check.
2. `api` waits for `db` to be healthy, applies migrations, runs `seed_demo` (when
   `SEED_DEMO_DATA=true`) and starts gunicorn on port 8000.
3. Both services have health checks; `api` is reachable at `http://localhost:8000`.

Quick check:

```bash
curl http://localhost:8000/api/health/
# {"status": "ok", "database": "ok"}
```

To start clean (delete the database volume as well):

```bash
docker compose down -v
```

Notes:

- Without a `.env` file, Compose falls back to the development-only defaults shown in
  `docker-compose.yml` (including a clearly non-production `DJANGO_SECRET_KEY`). Never reuse those
  values in a real deployment.
- To disable demo seeding, set `SEED_DEMO_DATA=false`.
- `API_PORT` changes the host port, e.g. `API_PORT=9000 docker compose up`.

### Option B — local Python environment

Prerequisites: Python 3.11+, and a PostgreSQL 16 database reachable from your machine.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env
# Export variables from .env into your shell, or set them manually.
# DJANGO_SECRET_KEY and POSTGRES_PASSWORD are required.
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export POSTGRES_PASSWORD="your-db-password"

python manage.py migrate
python manage.py seed_demo           # optional demo data
python manage.py runserver
```

`DB_ENGINE=sqlite` is also accepted as a **local convenience** for machines without PostgreSQL
(it creates `db.sqlite3` in the project root). It exists only so the codebase can be exercised
without a database server; PostgreSQL is the supported and CI-tested engine.

---

## Environment variables

All configuration is read from environment variables. See [`.env.example`](.env.example).

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | Yes | — | Django secret key. Generate a long random string per environment. |
| `DJANGO_DEBUG` | No | `false` | `true`/`false`. Keep `false` outside local debugging. |
| `DJANGO_ALLOWED_HOSTS` | No | `localhost,127.0.0.1` | Comma-separated host names accepted by Django. |
| `DB_ENGINE` | No | `postgres` | `postgres` (supported) or `sqlite` (local convenience only). |
| `POSTGRES_DB` | No | `orders_api` | Database name. |
| `POSTGRES_USER` | No | `orders_api` | Database user. |
| `POSTGRES_PASSWORD` | Yes (postgres) | — | Database password. Required when `DB_ENGINE=postgres`. |
| `DB_HOST` | No | `localhost` | Database host (`db` in Compose). |
| `DB_PORT` | No | `5432` | Database port. |
| `API_PORT` | No | `8000` | Compose only: host port published for the API. |
| `SEED_DEMO_DATA` | No | `true` in Compose, `false` outside | Whether the container entrypoint runs `seed_demo`. |
| `DEMO_ADMIN_PASSWORD` | No | `Admin@12345` | Password used for seeded admin users (development only). |
| `DEMO_VIEWER_PASSWORD` | No | `Viewer@12345` | Password used for seeded viewer users (development only). |

The application refuses to start with a clear `ImproperlyConfigured` message if
`DJANGO_SECRET_KEY` is missing, or if `POSTGRES_PASSWORD` is missing for `DB_ENGINE=postgres`.

---

## Migrations and demo data

```bash
python manage.py migrate             # apply schema migrations
python manage.py makemigrations --check --dry-run   # verify models and migrations match
python manage.py seed_demo           # create/refresh development demo data (idempotent)
```

`seed_demo` details:

- Creates (or finds) the organisations **Acme Retail** and **Globex Traders**.
- Creates/updates four users by email: `admin@acme.test`, `viewer@acme.test`,
  `admin@globex.test`, `viewer@globex.test`, with passwords from `DEMO_ADMIN_PASSWORD` /
  `DEMO_VIEWER_PASSWORD` (falling back to the development defaults).
- Creates/updates three customers per organisation.
- If an organisation has **no orders yet**, creates five orders for it through the same service
  layer the API uses and moves them through the workflow so that `pending`, `confirmed`,
  `shipped`, `delivered` and `cancelled` are all represented. If the organisation already has any
  orders, its orders are left untouched.
- Safe to run repeatedly; counts stay at 2 organisations, 4 users, 6 customers and 10 orders.

The container entrypoint automatically runs `migrate` and, when `SEED_DEMO_DATA=true`, `seed_demo`
before starting gunicorn.

---

## Demo accounts

Development/demo credentials only — **never reuse these in production**. Override the passwords with
`DEMO_ADMIN_PASSWORD` / `DEMO_VIEWER_PASSWORD` when seeding.

| Organisation | Role | Email | Default password |
| --- | --- | --- | --- |
| Acme Retail | admin | `admin@acme.test` | `Admin@12345` |
| Acme Retail | viewer | `viewer@acme.test` | `Viewer@12345` |
| Globex Traders | admin | `admin@globex.test` | `Admin@12345` |
| Globex Traders | viewer | `viewer@globex.test` | `Viewer@12345` |

Each seeded organisation has 3 customers and 5 orders. Acme's orders have IDs 1–5 and Globex's have
IDs 6–10 in a freshly seeded database; the exact IDs are not part of the contract (use the list
endpoints), but the ordering is deterministic because the seed runs in a single transaction.

---

## API reference

Base URL: `http://localhost:8000`. All request and response bodies are JSON.

- **Authentication**: send `Authorization: Bearer <access_token>` on every endpoint except
  `POST /api/auth/login/`, `POST /api/auth/refresh/` and `GET /api/health/`.
- **Pagination envelope** for list endpoints:

  ```json
  {
    "count": 25,
    "next": "http://localhost:8000/api/orders/?page=2",
    "previous": null,
    "results": [ ... ]
  }
  ```

  Query parameters: `page` (default 1) and `page_size` (default 20, capped at 100). Invalid page
  numbers return `404`; `page_size` above 100 is capped to 100.

- **Error bodies**: field validation errors are keyed by field name (e.g. `{"customer": ["..."]}`)
  with status `400`. Conflict responses include a machine-readable `code`:

  ```json
  {
    "detail": "Cannot transition order from 'shipped' to 'confirmed'.",
    "code": "invalid_transition",
    "current_status": "shipped",
    "requested_status": "confirmed",
    "allowed_transitions": ["delivered"]
  }
  ```

### Summary of endpoints

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health/` | Public | Liveness/readiness probe; checks the database. `200` or `503`. |
| `POST` | `/api/auth/login/` | Public | Email + password login; returns access/refresh tokens and user profile. |
| `POST` | `/api/auth/refresh/` | Public | Exchange a valid refresh token for a new access token. |
| `POST` | `/api/auth/logout/` | Any authenticated | Blacklist a refresh token. Returns `205`. |
| `GET` | `/api/auth/me/` | Any authenticated | Current user's profile. |
| `GET` | `/api/customers/` | Any authenticated | Paginated list of own organisation's customers, newest first. |
| `POST` | `/api/customers/` | Admin | Create a customer. `201`. |
| `GET` | `/api/customers/{id}/` | Any authenticated | Retrieve a customer (own organisation only). |
| `PUT` / `PATCH` | `/api/customers/{id}/` | Admin | Replace / partially update a customer. |
| `DELETE` | `/api/customers/{id}/` | Admin | Delete a customer without orders. `204`, or `409 customer_has_orders`. |
| `GET` | `/api/orders/` | Any authenticated | Paginated list of own organisation's orders, newest first; supports `?status=`. |
| `POST` | `/api/orders/` | Admin | Create a pending order with line items. `201`. |
| `GET` | `/api/orders/{id}/` | Any authenticated | Retrieve an order with customer summary and line items. |
| `PATCH` | `/api/orders/{id}/` | Admin | Edit `customer` and/or `items` while `pending`; locked otherwise (`409 order_locked`). |
| `POST` | `/api/orders/{id}/transition/` | Admin | Move an order to a new status (see [workflow](#order-workflow)). |
| `PUT` / `DELETE` | `/api/orders/{id}/` | — | Not exposed; returns `405 Method Not Allowed`. |

### Authentication examples

**Login** — `POST /api/auth/login/`

```json
{ "email": "admin@acme.test", "password": "Admin@12345" }
```

Response `200`:

```json
{
  "access": "<jwt access token>",
  "refresh": "<jwt refresh token>",
  "user": {
    "id": 1,
    "email": "admin@acme.test",
    "role": "admin",
    "organisation": { "id": 1, "name": "Acme Retail" }
  }
}
```

Email matching is case-insensitive (the input is trimmed and lowercased). Invalid credentials
return `401`.

**Refresh** — `POST /api/auth/refresh/` with `{"refresh": "<token>"}` returns a new `access`
token (or `401` if the token is invalid, expired or blacklisted).

**Logout** — `POST /api/auth/logout/` with `{"refresh": "<token>"}` and a valid access token
returns `205 Reset Content`; the refresh token is then blacklisted and can no longer be refreshed.

**Me** — `GET /api/auth/me/` returns the user profile object shown above.

### Customers

Customer response shape:

```json
{
  "id": 1,
  "name": "Riya Sharma",
  "email": "riya.sharma@acme-customers.test",
  "phone": "+91 98450 10001",
  "address": "12 MG Road, Bengaluru 560001",
  "created_at": "2026-12-18T13:00:00.000000Z",
  "updated_at": "2026-12-18T13:00:00.000000Z"
}
```

- **Create** — `POST /api/customers/` (admin). Only `name` is required. `email`, `phone` and
  `address` are optional and default to `""`.
  - `name` is trimmed; blank or whitespace-only names are rejected (`400`).
  - `email` is validated, trimmed and lowercased. It must be unique within the caller's
    organisation, compared case-insensitively (`400` on duplicates). The same email may exist in
    another organisation. Customers with empty emails are never considered duplicates.
  - Any `organisation` value in the request body is ignored; the organisation always comes from
    the authenticated admin.
- **Update** — `PUT /api/customers/{id}/` replaces the customer, so omitted optional fields are
  cleared to `""`. `PATCH` changes only the supplied fields. Both validate uniqueness for the
  customer's own organisation (excluding the customer itself) and accept keeping the same email.
- **Delete** — `DELETE /api/customers/{id}/` returns `204` with no body when the customer has no
  orders. If any order references the customer, the request returns `409`:

  ```json
  { "detail": "This customer has orders and cannot be deleted.", "code": "customer_has_orders" }
  ```

### Orders

**Create** — `POST /api/orders/` (admin)

```json
{
  "customer": 1,
  "items": [
    { "product_name": "Notebook", "quantity": 3, "unit_price": "19.99" },
    { "product_name": "Pen Set", "quantity": 2, "unit_price": "5.50" }
  ]
}
```

Validation rules:

- `customer` is required and must belong to the caller's organisation. A customer ID from another
  organisation is rejected as a validation error (`400`) in the same way as a non-existent ID.
- `items` is required, non-empty, and may contain at most **100** entries.
- `product_name` is required (max 255 characters), trimmed, and blanks are rejected.
- `quantity` is an integer from **1 to 100,000** inclusive.
- `unit_price` is a decimal `>= 0.01` and `<= 9,999,999,999.99`, with at most 2 decimal places
  (extra decimal places such as `"19.999"` are rejected, never rounded).
- `status`, `total_amount` and `organisation` are not accepted from clients. New orders are always
  `pending`, belong to the authenticated admin's organisation, and have their total calculated by
  the server.

Response `201`:

```json
{
  "id": 11,
  "customer": { "id": 1, "name": "Riya Sharma", "email": "riya.sharma@acme-customers.test" },
  "status": "pending",
  "total_amount": "70.97",
  "items": [
    {
      "id": 21,
      "product_name": "Notebook",
      "quantity": 3,
      "unit_price": "19.99",
      "line_total": "59.97"
    },
    {
      "id": 22,
      "product_name": "Pen Set",
      "quantity": 2,
      "unit_price": "5.50",
      "line_total": "11.00"
    }
  ],
  "created_at": "2026-12-18T13:10:00.000000Z",
  "updated_at": "2026-12-18T13:10:00.000000Z"
}
```

**Edit while pending** — `PATCH /api/orders/{id}/` (admin). Accepts `customer` and/or `items`:

```json
{
  "items": [
    { "product_name": "Sketchbook", "quantity": 3, "unit_price": "12.50" }
  ]
}
```

- Supplying `items` **replaces** the full line-item list (same validation as creation) and
  recalculates `total_amount` from the persisted items.
- Supplying `customer` reassigns the order to another customer in the same organisation.
- A request with no updatable field (for example `{}` or `{"status": "confirmed"}`) returns
  `400`: `{"non_field_errors": ["Provide at least one of 'customer' or 'items'."]}`. `status` and
  `total_amount` can never be changed through `PATCH`.
- If the order is not `pending` (i.e. `confirmed`, `shipped`, `delivered` or `cancelled`), the
  request returns `409`:

  ```json
  {
    "detail": "Order in status 'confirmed' can no longer be modified. Only pending orders can be edited.",
    "code": "order_locked",
    "current_status": "confirmed"
  }
  ```

- `PUT` and `DELETE` on `/api/orders/{id}/` return `405 Method Not Allowed`. Orders are never
  deleted through the API so that order history is preserved; cancelled orders remain visible.

**List** — `GET /api/orders/` (any authenticated user)

- Returns only the caller's organisation's orders, ordered newest first
  (`-created_at, -id`; ties broken deterministically by `-id`).
- Supports `?status=pending|confirmed|shipped|delivered|cancelled` combined with pagination.
  Any other value returns `400` with a message listing the valid values.
- List rows include a customer summary and `item_count` instead of the full item list:

```json
{
  "id": 5,
  "customer": { "id": 2, "name": "Arjun Mehta", "email": "arjun.mehta@acme-customers.test" },
  "status": "delivered",
  "total_amount": "15597.00",
  "item_count": 2,
  "created_at": "2026-12-18T13:00:00.000000Z",
  "updated_at": "2026-12-18T13:00:00.000000Z"
}
```

**Retrieve** — `GET /api/orders/{id}/` returns the full order shape shown above (customer summary
plus line items with `line_total`).

**Transition** — `POST /api/orders/{id}/transition/` (admin)

```json
{ "status": "confirmed" }
```

- On success returns `200` with the full updated order.
- `status` must be one of the five known statuses; a missing or unknown value returns `400`.
- A transition the workflow forbids returns `409` with `code: "invalid_transition"`,
  `current_status`, `requested_status` and `allowed_transitions` (see
  [Order workflow](#order-workflow)).
- Unknown or malformed order IDs return `404`.

---

## Order workflow

```
            ┌──────────────► cancelled ◄──────────────┐
            │                   (terminal)             │
            │                                          │
        pending ──► confirmed ──► shipped ──► delivered (terminal)
```

| Current status | Allowed next statuses | Who may transition |
| --- | --- | --- |
| `pending` | `confirmed`, `cancelled` | admin |
| `confirmed` | `shipped`, `cancelled` | admin |
| `shipped` | `delivered` | admin |
| `delivered` | none (terminal) | — |
| `cancelled` | none (terminal) | — |

- Every other `(current, requested)` pair — all 20 of them, including self-transitions like
  `pending → pending` and anything out of a terminal state — is rejected with `409` and the
  `invalid_transition` body shown above.
- Viewers receive `403` when attempting any transition (the admin check runs before the workflow
  check).
- Invalid transitions change nothing in the database; the stored status is preserved.
- Editing (`PATCH`) is allowed only while `pending`. Confirming an order therefore locks its
  customer and items permanently.

---

## Roles and permissions

| Action | Unauthenticated | Viewer | Admin |
| --- | --- | --- | --- |
| Health check | `200` | `200` | `200` |
| Login / refresh | allowed | allowed | allowed |
| Logout / me | `401` | allowed | allowed |
| List / retrieve own organisation's customers | `401` | `200` | `200` |
| Create / update / delete customers | `401` | `403` | allowed |
| List / retrieve own organisation's orders | `401` | `200` | `200` |
| Create orders, edit pending orders, transition orders | `401` | `403` | allowed |
| Read or affect another organisation's records | `401` | `404` | `404` |

- Viewer write attempts return `403` with
  `{"detail": "Admin role is required for this action."}`.
- Unauthenticated requests to protected endpoints return `401`.

---

## Organisation isolation

- Every user belongs to exactly one organisation. The organisation used for reads and writes is
  always derived from `request.user.organisation`.
- All customer and order querysets are filtered by the caller's organisation before the object is
  looked up. Therefore a record belonging to another organisation produces the **same `404`
  status and body** as a genuinely missing ID, for retrieve, update, delete and transition alike.
  This prevents both data access and existence leaks.
- Cross-organisation references are also blocked on write: creating or editing an order with a
  customer ID from another organisation returns `400` under `customer` and reveals nothing about
  that customer.
- Client-supplied `organisation` fields are ignored on create and update for both customers and
  orders.
- The seed data makes this easy to test: log in as `admin@acme.test` and request an order ID
  belonging to Globex (for example `/api/orders/6/`); you get `404`.

---

## Testing and continuous integration

The project uses Django's built-in test runner with DRF's `APIClient` (no pytest). Tests live next
to each app:

- `accounts/tests/test_auth.py` — user model rules (email normalisation, password hashing,
  organisation requirement, role constraint), login (token pair + profile, case-insensitive
  email, wrong password, unknown email, inactive user, missing fields), token handling
  (`/me` without/malformed/expired token, refresh, logout blacklisting and invalid refresh
  tokens).
- `customers/tests/test_customers.py` — admin CRUD, minimal vs full payloads, email
  normalisation and per-organisation case-insensitive uniqueness, empty-email duplicates, PUT
  replacement semantics, viewer read-only, 404 isolation, pagination, deletion blocked when orders
  exist.
- `orders/tests/test_totals.py` — server-computed totals using `Decimal`, ignored client totals /
  status / organisation, item validation limits, 100-item cap, maximum-size order fits
  `total_amount`.
- `orders/tests/test_workflow.py` — all 5 valid and all 20 invalid transition pairs (including
  terminal states and self-transitions), `409` bodies, unknown status `400`, viewer `403`,
  transition ID handling, status cannot be changed via `PATCH`.
- `orders/tests/test_edit.py` — pending-order edits, replacement of items, customer reassignment,
  no-op/invalid `PATCH` bodies, lock on every non-pending status, `405` for `PUT`/`DELETE`.
- `orders/tests/test_permissions.py` — viewer read-only behaviour and `401` for unauthenticated
  requests.
- `orders/tests/test_listing.py` — default page size and newest-first ordering, second page,
  `page_size` cap, invalid pages, status filter, filter + pagination combination, invalid filter,
  list response shape with `item_count`.
- `orders/tests/test_isolation.py` — list/detail/edit/transition isolation, foreign customer on
  create/update, ignored injected organisation, status filter isolation.
- `common/tests/test_health.py` — health `200` and `503` when the database is down.
- `common/tests/test_seed.py` — demo data contents, login with documented credentials,
  idempotency, existing-organisation orders untouched, environment password overrides.

### Running the tests locally

```bash
# Against PostgreSQL (same as CI): export the variables from .env first
python manage.py test

# Without a PostgreSQL server (SQLite local convenience)
DB_ENGINE=sqlite DJANGO_SECRET_KEY="local-test-only-key-with-at-least-32-chars" python manage.py test

# Lint
ruff check .
```

> **Local verification disclosure:** the development machine used to build this project had no
> Docker and no PostgreSQL server, and installing system software was intentionally avoided. The
> full test suite (94 tests) and the migration/seed smoke checks were therefore executed locally
> against **SQLite** only. PostgreSQL-specific behaviour and the Docker Compose stack are verified
> by the GitHub Actions workflow on every push/PR. See [Verification notes](#verification-notes).

### CI pipeline (`.github/workflows/ci.yml`)

Two jobs run on every push to `main` and every pull request:

1. **Lint, migrations check and tests (PostgreSQL 16)** — installs dependencies on Python 3.11,
   runs `ruff check .`, `python manage.py makemigrations --check --dry-run`,
   `python manage.py check` and the full test suite against a `postgres:16-alpine` service
   container with a `pg_isready` health check.
2. **Docker Compose build and API smoke test** — builds the image, starts the real stack with
   `docker compose up -d --build --wait`, then exercises it over HTTP with a Python script:
   - `/api/health/` is `200` with database `ok`;
   - seeded admin login works and returns 5 Acme orders and 3 Acme customers;
   - creating an order with tampered `total_amount` and `status` returns `201`, `pending`, and the
     server-calculated total;
   - confirming works, re-confirming is `409 invalid_transition`, editing a confirmed order is
     `409 order_locked`;
   - a viewer can read but receives `403` for create and transition;
   - cross-organisation access to Globex's order 6 from Acme returns `404` identical to a missing
     order, and Globex's viewer sees only Globex's 5 orders;
   - deleting a customer with orders is `409 customer_has_orders`;
   - logging out blacklists the refresh token.
   
   It then re-runs `seed_demo` twice inside the container and asserts `0 orders created`, prints
   container logs on failure, and always tears the stack down with `docker compose down -v`.

---

## Assumptions, trade-offs and scope

**Assumptions**

- Each user belongs to exactly one organisation and has exactly one role (`admin` or `viewer`).
  There are no cross-organisation users and no role changes through the API (users are provisioned
  via the seed command or shell).
- Organisations are provisioned outside the API (seed command / admin tooling); the brief does not
  expose organisation management endpoints.
- An order captures line items as sold at that time (product name and unit price are snapshots on
  the order); there is no separate product catalogue or stock tracking.
- There is no currency field; all monetary values use the same unspecified currency and two
  decimal places.
- Cancellation is allowed only from `pending` and `confirmed`, not from `shipped`; `delivered` and
  `cancelled` are terminal.
- Orders are never deleted through the API, and customers with orders cannot be deleted, preserving
  financial history and referential integrity (FKs use `PROTECT`).
- A `PATCH` that supplies `items` replaces the complete item list; this is documented and validated
  as a whole so partial item updates cannot leave an inconsistent total.
- `unit_price` rejects more than two decimal places rather than silently rounding client input.
- Email addresses on customers are optional; uniqueness applies per organisation only when an email
  is present, compared case-insensitively after lowercasing.

**Trade-offs**

- **No OpenAPI/Swagger document**: the API surface is documented in this README and covered by
  tests; adding drf-spectacular was outside the requested scope.
- **JWT without refresh rotation**: access tokens live 30 minutes and refresh tokens 1 day;
  logout blacklists the refresh token. A stolen access token remains valid until it expires —
  acceptable for this exercise, refresh-token rotation could be enabled via SimpleJWT settings.
- **Total stored denormalised on `Order`**: `total_amount` is persisted and recalculated only
  through order services, so list queries need no item aggregation beyond `item_count`. The
  trade-off is that any future direct ORM writes to items must call the recalculation logic.
- **`page_size` is capped rather than rejected**: values above 100 return 100 items per page;
  invalid page numbers return `404` (DRF default).
- **SQLite convenience switch**: kept for local machines without PostgreSQL; it is not the
  supported production engine and CI only tests PostgreSQL.

**Deliberately out of scope**

- No audit log / order status history table (not requested).
- No failed-login rate limiting / account lockout (not requested).
- No frontend, admin dashboard or Django admin site (explicitly not requested).
- No organisation/user management endpoints, registration or password reset.
- No product catalogue, inventory, payments, taxes, shipping or currency conversion.
- No soft deletes or order deletion.

---

## Verification notes

To keep the disclosure in one place:

- **Verified locally** (Windows, Python 3.11.16, SQLite via `DB_ENGINE=sqlite`):
  - `ruff check .` — clean.
  - `python manage.py check` — no issues.
  - Full test suite — **94 tests passed**.
  - `migrate` and `seed_demo` against a scratch SQLite database — first run created 10 orders;
    second run reported `0 orders created` and unchanged counts.
  - An end-to-end HTTP smoke script against seeded data on SQLite covering login, list/detail,
    create with tampered fields, confirm, invalid re-confirm (`409`), locked edit (`409`), delete
    order (`405`), viewer `403`, cross-organisation `404`, and bad login `401`.
- **Verified in CI (not possible on the local machine)**: PostgreSQL 16 test run, Compose build,
  Compose startup with migrations + seed, container health checks, and the full Docker smoke test.
  These are configured in `.github/workflows/ci.yml` and should be confirmed green on the first
  pull request. The local build machine had neither Docker nor PostgreSQL and no system installs
  were performed.

---

## AI usage

See [AI_USAGE.md](AI_USAGE.md) for the tools used, how they were used, and the mistakes and
corrections that happened along the way.
