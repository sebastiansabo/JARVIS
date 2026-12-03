# Fișa phase 2 — document expiry + proactive alert + register next-task/expiry

**Date:** 2026-12-03
**Module:** `jarvis/logistics/` (JARVIS Parc)
**Status:** Design — awaiting approval

## Intent & why

Answers the user's question — *"where do I see if a document expires, or next task
planned and date?"* Adds an **expiry date** to logistics documents, surfaces
**expiring/expired** on the Fișă and the **Parc register**, adds a
**"Următorul task"** column to the register, and a **daily email alert** for
documents about to expire.

## Goals

- **Document expiry.** `logistics_vehicle_documents` gains an optional
  `expires_on` DATE (set at upload/link). The Fișă Documente card shows the date
  and a badge: **expiră curând** (≤ `_EXPIRY_WARN_DAYS`, default 30) or
  **expirat**.
- **Register next-task + doc-status.** Each Parc register row gains:
  - `next_task` — the soonest non-finalized task that has a `due_at`
    (`{action, due_at}` or null) → a "Următorul task" column.
  - `doc_alert` — the worst expiry status across the car's documents
    (`none` | `expiring` | `expired`) → a badge column.
- **Proactive alert.** A daily scheduler job finds logistics documents expiring
  within the window (and already-expired) per company and emails a digest to the
  logistics recipients.

## Non-goals

- No expiry on CarPark documents (logistics-own only).
- No per-document-type expiry rules (one generic `expires_on`).
- Email only (no SMS/push this phase).
- No change to the Fișă v2 layout beyond the Documente badge.

## Anti-goals

- A document with no `expires_on` must never alert or badge.
- The register additions must stay **company-scoped** (reuse
  `company_scope_clause`) — a next-task/doc-status subquery can't leak another
  tenant's tasks/documents.
- The daily job must be idempotent + locked (reuse the scheduler's lock), gated
  by `ENABLE_SCHEDULER` (staging keeps it false), and must not crash the
  scheduler on a mail failure.

## Constraints

- `ALTER TABLE logistics_vehicle_documents ADD COLUMN IF NOT EXISTS expires_on DATE`
  (idempotent, init-on-import).
- Scheduler in `tasks/cleanup.py` (APScheduler) — add a daily cron job; mirror
  the existing `_scheduler_enabled()` / lock pattern. Email via
  `core/services/notification_service.send_email`.
- `dict_from_row` returns ISO-string dates — `expires_on`/`due_at` are strings at
  the JSON boundary; expiry comparison in SQL (`expires_on <= CURRENT_DATE + N`)
  or in Python on parsed dates, not on the ISO string lexically beyond
  YYYY-MM-DD (which is safe).
- Writes (setting expires_on) stay own-company (via the existing upload guard).

## The how (decided)

**Schema/repo:** add `expires_on` to `logistics_vehicle_documents` + `DOCUMENT_FIELDS`;
`list_by_vehicle` already `SELECT *`.

**Upload route:** accept `expires_on` (YYYY-MM-DD) in both link and multipart modes.

**Register (`list_vehicles`):** add two correlated subqueries to the SELECT,
scoped to the same `v.id`:
- `next_task` via `(SELECT json_build_object('action', action, 'due_at', due_at)
  FROM logistics_tasks t WHERE t.vehicle_id = v.id AND t.status <> 'Finalizat'
  AND t.due_at IS NOT NULL ORDER BY t.due_at ASC LIMIT 1)`.
- `doc_alert` via a CASE over
  `MIN(expires_on)`/`bool_or(expires_on < CURRENT_DATE)` from
  `logistics_vehicle_documents d WHERE d.vehicle_id = v.id`.

**Scheduler alert (`tasks/logistics_alerts.py`):** daily job → query documents
with `expires_on` within `[today, today+WARN]` or `< today`, grouped by company →
`send_email` a per-company digest. Registered in `tasks/cleanup.py::start_scheduler`
as a cron job (e.g. 08:00). Pure query + formatting extracted for unit tests;
the send is best-effort (logged, never raises into the scheduler).

**Frontend:**
- Fișă Documente card: show `expires_on` + a badge (expiră curând / expirat); the
  upload dialog gets an optional "Expiră la" date field.
- Parc register: a "Următorul task" column (action + date) + a document-expiry
  badge column, both from the new row fields. `Parc.helpers` gains pure
  formatting/derivation for the badge + next-task label.

## What's left to the builder

- `_EXPIRY_WARN_DAYS` (default 30) and the alert recipients (reuse the digest /
  notification recipient config; a logistics-specific list if one exists, else
  the existing logistics/team recipients).
- Exact register SQL (subquery vs LATERAL join) and the `doc_alert` CASE.
- Badge thresholds + colors on the Fișă/register.
- Whether the alert digest is one email per company or one combined — builder's
  call; per-company matches the tenant model.

## Order of work

1. **Expiry field + Fișă surfacing** (schema/repo/upload + Documente badge + date field).
2. **Register next-task + doc-status** (list_vehicles subqueries + two columns).
3. **Daily email alert** (query+format unit-tested, scheduler cron job, send best-effort).
