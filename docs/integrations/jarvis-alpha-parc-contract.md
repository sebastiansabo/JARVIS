# jarvis-alpha ↔ JARVIS Parc — integration contract

**For:** the agent implementing the jarvis-alpha side (repo `sebastiansabo/jarvis-alpha`).
**Counterpart:** JARVIS Parc (`sebastiansabo/JARVIS`, module `jarvis/logistics/`), built from `docs/superpowers/plans/2026-12-04-jarvis-parc-flux-01-masina-noua-client-direct.md`.
**Date:** 2026-12-04. Endpoints marked *existing* are live in JARVIS today; those marked *new* are built by that plan (Tasks 3, 5, 5c). JARVIS keeps this file in sync with the routes and replays every example below in a test.

## 1. Principles

1. **jarvis-alpha initiates every call.** JARVIS never calls jarvis-alpha. This matches the existing CarPark sync (`app/api/disponent-optimised/carpark-sync/route.ts`, `lib/jarvis-carpark.ts`, `lib/disponent-optimised/carpark-service.ts`); model the new code on those three files.
2. **jarvis-alpha is the only writer of the Dispo table.** Parc reports facts; jarvis-alpha decides how to write them, through the same registry revision path as any user edit.
3. **No status logic in jarvis-alpha.** It sends the raw Dispo status. Which status makes a car enter the Parc flow is configured in Parc (Setări → Statusuri Dispo).
4. **Everything is idempotent and safe to retry.**

## 2. Transport and auth

- Base URL: `JARVIS_BASE_URL` (already in jarvis-alpha's env).
- Header on every call in this contract: `X-Intake-Secret: <LOGISTICS_INTAKE_SECRET>`. Add `LOGISTICS_INTAKE_SECRET` to `.env.example` and `compose.yaml`. Server-side only; never expose it to the browser.
- Responses: `401 {"error": "Unauthorized"}` on a wrong secret; `503 {"error": "Intake auth not configured"}` when JARVIS has no secret set. Treat both as configuration errors, do not retry in a loop.
- JSON bodies, UTF-8. Romanian strings are sent exactly as stored, diacritics included.
- `company_id` is the JARVIS company id (the same legal-company id the CarPark sync already sends).

## 3. Calls jarvis-alpha makes

### 3.1 Publish the Dispo status catalog — *new*

`PUT /api/logistics/intake/statuses`

```json
{
  "company_id": 16,
  "statuses": ["Solicitată", "Comandă confirmată", "În producție", "Producție finalizată",
               "În tranzit către dealer", "Intrare Curtici", "În stoc", "Livrat dealer",
               "Livrat client", "Livrare externă raportată", "Anulată"]
}
```

- Source: the `Status` column options (`lib/disponent-optimised/common-columns.ts`), plus any distinct status value actually present in rows.
- Order is preserved and shown as-is in Parc settings.
- Send on every sync run and whenever the option list changes. Response `200 {"statuses": ["Solicitată", …]}` — the saved catalog echoed back in order (cleaned of blanks/duplicates).

### 3.2 Read which statuses Parc cares about — *existing, extended*

`GET /api/logistics/intake/mapping?company_id=16`

```json
{
  "rules": [ ... ],
  "status_map": {
    "intrare_flux": ["În tranzit către dealer"],
    "stoc_curtici": ["Intrare Curtici"],
    "livrat_dealer": ["Livrat dealer"],
    "livrat_client": ["Livrat client"]
  }
}
```

- `intrare_flux`: rows in these statuses enter Parc. `stoc_curtici`: rows mirrored for the yard's VIN lookup. `livrat_dealer`: the status Parc asks jarvis-alpha to set after reception. `livrat_client`: the status Parc asks jarvis-alpha to set after the car is handed to the client (Phase 2 "Predat" terminus).
- `status_map` always carries all four role keys (each an array, empty when unconfigured). Any may be empty.
- Any list may be empty (not configured yet). With `intrare_flux` empty, push nothing for entry and surface "Parc: statusul de intrare nu este configurat" in the sync result.
- Use it to push only rows whose status is in `intrare_flux` or `stoc_curtici`. Read it at the start of every sync run; never cache across runs.

### 3.3 Push a Dispo row — *existing endpoint, new event code*

`POST /api/logistics/intake/events`

```json
{
  "order_ref": "AW-2291",
  "code": "Status Dispo",
  "event_ts": 1796386800,
  "payload": {
    "company_id": 16,
    "status": "În tranzit către dealer",
    "vin": "WAUZZZF27RN012345",
    "model": "Audi Q5 Sportback 45 TFSI",
    "eta": "2026-12-09",
    "destinatie": "Intern",
    "tip_stoc": "Comandă",
    "destinatie_client": "Intern",
    "sales_user_id": 42,
    "sales_advisor_name": "Popescu Andrei",
    "client_name": "SC Exemplu SRL"
  }
}
```

Field rules:

| Field | Rule |
|---|---|
| `order_ref` | The Dispo order number. If the row has none, send `"VIN:<vin>"`. Non-empty string, max 50 chars. Rows with neither order number nor VIN are skipped. |
| `code` | Always `"Status Dispo"`. |
| `event_ts` | Integer Unix seconds of the row's last modification. Must never go backwards for the same row; Parc ignores an event older than the last one it applied. |
| `payload.status` | The raw Dispo status string. |
| `payload.vin` | 17 characters, uppercase. Optional only when unknown. |
| `payload.eta` | The `Livrare dealer` date as `YYYY-MM-DD` when filled, else omit. |
| `payload.destinatie` | Parc destination derived by jarvis-alpha: `Tip stoc = Comandă` and `Destinație client = Intern` → `"Intern"`; `Destinație client = Extern` → `"Export"`; otherwise omit. Also send the raw `tip_stoc` and `destinatie_client`. |
| `payload.sales_user_id` | The JARVIS user id from jarvis-alpha's existing advisor mapping. Omit when the advisor is unmapped; still send `sales_advisor_name`. |

Responses (always `200` for a well-formed, authenticated call):

| `result` | Meaning |
|---|---|
| `created` | Vehicle and reception task created in Parc. Body has `vehicle_id`, `task_id`. |
| `updated` | Existing vehicle updated (for example a new ETA). |
| `duplicate` | Already applied; nothing changed. |
| `ignored` | Status has no role in Parc settings, the event is stale, or the body was malformed. Not an error; do not retry. |

A byte-identical resend of an already-applied `intrare_flux` row reports `updated`, not `duplicate`: the resend is handled as an ETA refresh that re-stamps the open reception card's due date to the same day (the stored timestamp differs from the `YYYY-MM-DD` payload string). It still creates no second vehicle and no second card — idempotent in effect, so treat a repeat `updated` with an unchanged `eta` as a no-op in sync counts.

When to send: on each sync run, for every row whose status is in `intrare_flux` or `stoc_curtici` and whose last modification is newer than the last successful push of that row. A changed `Livrare dealer` date on a row already pushed is sent again as the same event with the new `eta`. `4xx/5xx` other than auth: retry with backoff, at most 3 times per run, then report the row as failed.

### 3.4 Pull what happened in the yard — *new*

`GET /api/logistics/outbound/events?company_id=16&after=<last_acked_id>&limit=100`

```json
{
  "events": [
    {
      "id": 381,
      "code": "Livrat dealer",
      "order_ref": "AW-2291",
      "vin": "WAUZZZF27RN012345",
      "created_at": "2026-12-09T10:42:11Z",
      "payload": {
        "arrived_at": "2026-12-09T10:40:00Z",
        "has_damage": false,
        "dispo_status": "Livrat dealer"
      }
    }
  ],
  "has_more": false
}
```

For each `Livrat dealer` event, find the Dispo row by `vin` (fall back to `order_ref`), then:

- set `Status` to `payload.dispo_status` (skip the status change when it is `null`);
- set `Livrare dealer` to the date of `payload.arrived_at`;
- write through the normal registry revision path so history shows the change, attributed to "JARVIS Parc";
- if the row was edited by a user after `created_at`, do not overwrite: skip it and list it in the sync result;
- if no row matches, list it in the sync result and still acknowledge it.

Parc also emits `code: "Livrat client"` (Phase 2, the "Predat" terminus) on the same endpoint when Logistics marks a car handed to the client. Its payload is `{"delivered_at": "<ISO>", "dispo_status": "<status mapped to livrat_client, or null>"}`. Handle it like `Livrat dealer` but write the client-delivery side: set `Status` to `payload.dispo_status` (skip when `null`) and set `Livrare client` to the date of `payload.delivered_at`.

Unknown `code` values must be acknowledged and ignored, so new event types can be added later.

### 3.5 Acknowledge — *new*

`POST /api/logistics/outbound/events/ack`

```json
{ "company_id": 16, "up_to_id": 381 }
```

Response `200 {"acked": 1}`. Acknowledge only after the Dispo write for those events has been committed. Events are delivered at least once: handling must be idempotent (setting the same status and date twice is a no-op). Persist `last_acked_id` per tenant.

## 4. What jarvis-alpha must build

1. `lib/jarvis-parc.ts`: typed client for 3.1 to 3.5 (timeouts, the retry rule above, auth error mapping like `JarvisAuthError`).
2. `lib/disponent-optimised/parc-service.ts`: one `syncParcCompany(tenant, legalCompanyId)` that runs, in order: publish catalog (3.1), read mapping (3.2), push rows (3.3), pull and apply events (3.4), acknowledge (3.5). Returns `{pushed, created, updated, ignored, failed, pulled, applied, skipped: [{vin, reason}]}`.
3. `app/api/disponent-optimised/parc-sync/route.ts`: `POST`, same guards as `carpark-sync` (`allowedOrigin`, tenant from `companyId(request)`, `REVISION_CONFLICT` → 409).
4. UI: a "Sincronizează Parc" action next to the existing CarPark sync, showing the result counts and the skipped list.
5. Scheduling: run the same service from the existing jobs mechanism (`app/api/jobs`) if it supports periodic runs; otherwise leave it manual and say so.
6. Tests in `tests/parc-sync.mjs`, in the style of `tests/facturare-sync.mjs`: event body shape per row, `order_ref` fallback, `event_ts` monotonicity, mapping with an empty `intrare_flux`, pull applied once when delivered twice, user-edited row not overwritten.

## 5. Acceptance

- A row set to the status configured as `intrare_flux` appears in Parc's register as `În tranzit` after one sync, with the reception task on the board.
- Changing `Livrare dealer` on that row moves the task's due date after the next sync; no second vehicle, no second task.
- After Logistics confirms reception in Parc, the next sync sets the row to the configured `livrat_dealer` status and writes the actual date in `Livrare dealer`.
- A VIN received in the yard before its row was pushed ("în clarificare") is matched by VIN on the next push; Parc reports `updated`, not `created`.
- Running the sync twice in a row changes nothing the second time.
