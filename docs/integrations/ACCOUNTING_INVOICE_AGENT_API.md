# Accounting Invoice Agent API — Integration Guide

A machine-to-machine surface that lets an **external agent** (e.g. an
invoice-processing automation) check whether a supplier-invoice number already
exists in JARVIS accounting, and insert a new supplier invoice. It operates on
the same `invoices` table as the `/app/accounting` UI.

> **Auth model** — unlike the `business-control` endpoints (which bridge
> jarvis-alpha's per-user JWT), these two routes authenticate with a single
> **service API key** sent as the `X-API-Key` header. There is no user session
> and no `business_control.access` permission involved.

---

## Authentication

Every request must carry:

```
X-API-Key: <ACCOUNTING_AGENT_API_KEY>
```

- The key is read from the `ACCOUNTING_AGENT_API_KEY` environment variable and
  compared in constant time.
- **Key not configured on the server → `403 Forbidden`** (`{"error": "Accounting
  agent API is not configured"}`) — the feature is disabled until ops sets the
  env var. (Not `503`: DigitalOcean App Platform rewrites any origin-`503` into
  its own "failed to forward" outage page, which would mask the real cause.)
- **Missing or wrong key → `401 Unauthorized`.**

Both endpoints are rate-limited to **120 requests / 60 s** per client address
(`429 Too many requests` with a `Retry-After` header when exceeded).

---

## 1. Check whether an invoice number exists

```
GET /api/integrations/accounting/invoices/exists?invoice_number=<str>
X-API-Key: <key>
```

**Responses**

`200 OK`

```json
{
  "success": true,
  "exists": true,
  "invoice": {
    "id": 5,
    "supplier": "ACME SRL",
    "invoice_number": "INV-001",
    "invoice_date": "2026-12-09",
    "invoice_value": 1234.50,
    "currency": "RON"
  }
}
```

When the number is not found, `exists` is `false` and `invoice` is `null`.

`400` — `invoice_number` query parameter missing.
`401` / `403` — see Authentication.

---

## 2. Insert a supplier invoice

```
POST /api/integrations/accounting/invoices
X-API-Key: <key>
Content-Type: application/json
```

**Body**

| Field | Required | Notes |
|-------|----------|-------|
| `supplier` | ✅ | Supplier name (string). |
| `invoice_number` | ✅ | Unique across the `invoices` table. |
| `invoice_date` | ✅ | `YYYY-MM-DD`. |
| `invoice_value` | ✅ | Number, `> 0`. |
| `currency` | — | Defaults to `RON`. |
| `distributions` | — | Cost allocations (see below). Omit → invoice lands **unallocated** (`status = new`) for a person to budget later in Procesare. |
| `value_ron`, `value_eur`, `exchange_rate` | — | FX fields. |
| `subtract_vat`, `vat_rate`, `net_value` | — | VAT handling. |
| `comment`, `drive_link`, `payment_status`, `invoice_template` | — | Pass-through. |

Each `distributions` entry:

```json
{ "company": "Autoworld", "brand": "Mazda", "department": "Service", "allocation": 0.5 }
```

`company`, `department`, and `allocation` (a fraction in `(0, 1]`) are required
per entry; `brand`/`subdepartment` optional.

**Example**

```json
{
  "supplier": "ACME SRL",
  "invoice_number": "INV-001",
  "invoice_date": "2026-12-09",
  "invoice_value": 1234.50,
  "currency": "RON"
}
```

**Responses**

`201 Created`

```json
{
  "success": true,
  "invoice_id": 777,
  "invoice": {
    "id": 777,
    "supplier": "ACME SRL",
    "invoice_number": "INV-001",
    "invoice_date": "2026-12-09",
    "invoice_value": 1234.50,
    "currency": "RON"
  }
}
```

`400` — validation failed (missing/invalid field); body carries `error`.
`409 Conflict` — `invoice_number` already exists. The pre-check returns the
existing record under `existing`:

```json
{ "success": false, "error": "invoice_number already exists",
  "existing": { "id": 3, "supplier": "ACME SRL", "invoice_number": "INV-001", "...": "..." } }
```

(A concurrent insert that slips past the pre-check is caught by the DB UNIQUE
constraint and also returns `409`.)

`401` / `403` — see Authentication.

> **Note:** inserts go straight to storage and do **not** fire the allocation
> notifications the web UI sends. An agent-ingested invoice is reviewed by a
> person in Procesare.

---

## Operations

- Set `ACCOUNTING_AGENT_API_KEY` as an environment variable on **both**
  DigitalOcean app services (the web and worker processes share the same
  branch build). Until it is set, both endpoints return `403`.
- The key is a secret: it lives only in the DO app environment and is **never**
  committed to the repository (the repo is public).
- Rotate the key by updating the env var; there is no key store to migrate.
- Every call is audited to `user_events` (`accounting.invoice_exists` /
  `accounting.invoice_insert`).
