# Fișa phase 3 — Poze & Daune — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use `- [ ]`.

**Goal:** A "Poze & Daune" Fișă tab — logistics-own photo gallery + structured damage records (zone/description/severity/photo), reusing the Spaces upload via a shared helper.

**Spec:** `docs/superpowers/specs/2026-12-03-jarvis-parc-photos-damages-design.md`

## Global Constraints

- `DATABASE_URL=postgresql://localhost/defaultdb ../venv/bin/python -m pytest` + `npx vitest run`; `npm run build` clean.
- Writes own-company (`vehicle.company_id == current_user.company_id`), `company_id` stamped. New tables FK `ON DELETE CASCADE`, indexed on vehicle_id.
- Spaces keys under `logistics/vehicles/<id>/`; presign only http(s)/`logistics/`-prefix; 15 MB cap (413); orphan-safe (delete key on insert failure).
- `safeHref` scheme allowlist on every image `src`.

## Review Focus

- **Shared helper refactor is behavior-preserving** — documents' existing tests (size cap, orphan cleanup, IDOR, own-company) stay green. *(Task 1)*
- **Photo/damage upload** reuses the cap + orphan cleanup (no size/orphan regression on the new routes). *(Tasks 2, 3)*
- **Own-company** on photo/damage POST+DELETE → 403 otherwise. *(Tasks 2, 3)*
- **Presign safety** — aggregate presigns photo `url` / damage `photo_url` only for http(s)/`logistics/` keys. *(Tasks 2, 3)*
- **Image src** never a non-http(s) scheme (safeHref). *(Task 4)*

---

### Task 1: shared Spaces-upload helper + refactor documents

**Files:** Create `logistics/routes/_uploads.py`; Modify `logistics/routes/documents.py`; Test `tests/logistics/test_vehicle_documents.py` (must stay green) + a small `test_uploads_helper.py`.

- [ ] Write a failing unit test for `_uploads.store_upload`: a file over a monkeypatched cap → raises `UploadTooLarge` (or returns a sentinel the route maps to 413); the key is `logistics/vehicles/<id>/…<name>`.
- [ ] Run → fail. Implement `_uploads.py`: `store_upload(file, vehicle_id) -> (key, size)` (Spaces `is_enabled` check, `_MAX_UPLOAD_BYTES` cap raising `UploadTooLarge`, key build, `spaces_service.upload`), `cleanup_key(key)`. Refactor `documents.py` upload mode to call it (catch `UploadTooLarge`→413; on DB fail `cleanup_key`).
- [ ] Run → the helper test + the FULL `test_vehicle_documents.py` green (no behavior change). Commit `refactor(logistics): shared Spaces-upload helper (documents onto it)`.

### Task 2: logistics_vehicle_photos — table/repo/routes/aggregate

**Files:** Modify `schema_logistics.py`, `logistics/services/vehicle_detail.py`, `logistics/__init__.py`; Create `logistics/repositories/photo_repository.py`, `logistics/routes/photos.py`; Test `tests/logistics/test_vehicle_photos.py`.

- [ ] Write failing test: repo create/list/delete; `POST /api/logistics/vehicles/<id>/photos` multipart (monkeypatched Spaces) → 201, aggregate `logistics_photos[0].url` presigned; own-company 403; `DELETE /api/logistics/photos/<id>` own→gone, other-company→403.
- [ ] Run → fail. Implement table (`logistics_vehicle_photos`), `PhotoRepository`, routes (use `_uploads.store_upload`, own-company guard), register, aggregate `logistics_photos` (presigned url).
- [ ] Run → pass + full logistics suite. Commit `feat(logistics): logistics_vehicle_photos (gallery upload/delete + aggregate)`.

### Task 3: logistics_vehicle_damages — table/repo/routes/aggregate

**Files:** Modify `schema_logistics.py`, `vehicle_detail.py`, `logistics/__init__.py`; Create `logistics/repositories/damage_repository.py`, `logistics/routes/damages.py`; Test `tests/logistics/test_vehicle_damages.py`.

- [ ] Write failing test: repo create/list/delete; `POST /api/logistics/vehicles/<id>/damages` `{zone, description, severity}` + optional multipart `file` → 201 (photo_url set when a file is sent); aggregate `logistics_damages`; own-company 403; delete guards.
- [ ] Run → fail. Implement table (`logistics_vehicle_damages`), `DamageRepository`, routes (optional photo via `_uploads`, own-company), register, aggregate `logistics_damages` (presigned photo_url).
- [ ] Run → pass + full logistics suite. Commit `feat(logistics): logistics_vehicle_damages (structured damage records + aggregate)`.

### Task 4: "Poze & Daune" Fișă tab (frontend)

**Files:** Modify `frontend/src/api/logistics.ts`, `frontend/src/pages/Logistics/VehicleDetail.tsx`; Test `VehicleDetail.test.tsx`.

- [ ] Write failing vitest: a new "Poze & Daune" tab; with a photo in `logistics_photos`, switching to it shows an `<img>` with the presigned src; with `can_write`, "Adaugă poză" + "Adaugă daună" affordances show; a damage renders zone + severity.
- [ ] Run → fail. Implement: types (`LogisticsPhoto`/`LogisticsDamage` + detail fields); the tab (photo grid with safeHref-guarded `<img>` + delete; damages list + add dialog zone/description/severity/photo); `uploadPhoto`/`deletePhoto`/`addDamage`/`deleteDamage`.
- [ ] Run vitest `src/pages/Logistics/` + `npm run build`. Commit `feat(logistics): Fișă "Poze & Daune" tab (gallery + structured damages)`.
