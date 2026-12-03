# Fișa phase 3 — Poze & Daune (logistics-own photos + damage records)

**Date:** 2026-12-03
**Module:** `jarvis/logistics/` (JARVIS Parc) — extends the Fișa v2
**Status:** Design — awaiting approval

## Intent & why

Complete the car profile: a car's **photos** and structured **damage records**
(daune), as logistics-own uploads, in a new **"Poze & Daune"** Fișă tab. The user
chose logistics-own (not CarPark reuse) for this.

## Goals

- **Poze** — upload photos to Spaces (reusing the document upload: own-company,
  15 MB cap, orphan-safe), shown as a grid gallery with an optional caption;
  delete. Image `src` presigned + scheme-allowlisted.
- **Daune** — add a structured damage: **zonă** (ex. Bara față), **descriere**,
  **gravitate** (ușoară / medie / mare), + an **optional photo**. List + delete.
- One new tab **"Poze & Daune"** (gallery + damages list). Add/delete affordances
  only when `can_write` (own-company); cross-company views are read-only.

## Non-goals

- No CarPark reuse (logistics-own tables only).
- No thumbnail generation / image resizing this phase (display the uploaded image).
- No reorder / cover-photo / primary-photo (a flat gallery).
- No edit-in-place (add + delete only).

## Anti-goals

- Cross-tenant write (own-company guard on every photo/damage route).
- Orphaned Spaces object (upload → insert in one flow; delete the object on
  insert failure) — same guard as documents.
- A non-http(s) image `src` (presign + `safeHref`/scheme allowlist on both the
  gallery `<img>` and a damage photo).
- An oversized upload (reuse the 15 MB cap / 413).

## Constraints

- New tables in `schema_logistics.py` (idempotent, FK `vehicle_id ON DELETE
  CASCADE`, own `company_id`, indexed on `vehicle_id`).
- Spaces via `core.services.spaces_service` (`upload`/`delete`/presign). Keys
  under `logistics/vehicles/<id>/…`; presign only http(s)/`logistics/`-prefix
  (same safety as documents). **Extract the document route's Spaces-upload +
  size-cap + orphan-cleanup into a shared `logistics/routes/_uploads.py` helper**
  so photos/damages don't duplicate it (and the IDOR/size/orphan guards stay in
  one place).
- `dict_from_row` types; `venv` pytest; writes own-company.

## The how (decided)

**Schema:**
- `logistics_vehicle_photos(id, vehicle_id FK CASCADE, company_id, url TEXT,
  caption, file_size, created_at)`.
- `logistics_vehicle_damages(id, vehicle_id FK CASCADE, company_id, zone VARCHAR(120),
  description TEXT, severity VARCHAR(16), photo_url TEXT, created_at)`.

**Repos:** `PhotoRepository`, `DamageRepository` (`list_by_vehicle`, `create`,
`get_by_id`, `delete`).

**Shared upload helper** (`logistics/routes/_uploads.py`): `store_upload(file,
vehicle_id) -> (key, size)` (Spaces enabled check, 15 MB cap → 413, key under
`logistics/vehicles/<id>/<uuid>-<name>`); `cleanup_key(key)` (best-effort delete).
Refactor `routes/documents.py` to use it (no behavior change — its tests stay green).

**Routes** (own-company guarded, `company_id` stamped):
- `POST /api/logistics/vehicles/<id>/photos` (multipart `file` → Spaces, optional
  `caption`); `DELETE /api/logistics/photos/<id>`.
- `POST /api/logistics/vehicles/<id>/damages` (`zone, description, severity` +
  optional `file` photo → Spaces, or none); `DELETE /api/logistics/damages/<id>`.

**Aggregate:** `build_vehicle_detail` gains `logistics_photos` (presigned `url`) +
`logistics_damages` (presigned `photo_url`).

**Frontend:** a "Poze & Daune" tab — a responsive photo grid (`<img>` with
`safeHref`-guarded src + delete) with an "Adaugă poză" uploader, and a damages
list with an "Adaugă daună" dialog (zone / description / severity select / optional
photo). `api/logistics.ts`: `uploadPhoto`, `deletePhoto`, `addDamage`,
`deleteDamage` + `LogisticsPhoto`/`LogisticsDamage` types.

## What's left to the builder

- Severity enum copy (ușoară / medie / mare) + badge colors.
- Gallery grid columns + lightbox (a plain link to the full image is fine this phase).
- Whether the damage photo is upload-only or also accepts a link (upload-only is simplest).

## Order of work

1. **Shared upload helper** + refactor documents onto it (green-to-green).
2. **Poze** — table/repo/route/aggregate + gallery tab.
3. **Daune** — table/repo/route/aggregate + damages list (same tab).
