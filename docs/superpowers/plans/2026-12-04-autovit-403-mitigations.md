# Autovit 403 Auth-Block Mitigations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make an Autovit OAuth token 403 fail cleanly (clear RO message, correct HTTP status) and cheaply (shared token, circuit-breaker so retries don't re-hit the quota), plus block over-long titles locally before spending an Autovit call.

**Architecture:** A module-level, lock-guarded token cache + 403 circuit-breaker in `AutovitClient` (state must be module-level because a client is built per request). A new `AutovitAuthBlockedError`. A status-aware error mapper in `routes.py` and an `auth_blocked` flag threaded out of `service.republish_vehicle`, which the publish route turns into `503 + Retry-After`. One new pre-flight rule in `taxonomy.validate_for_publish` for the 70-char title limit.

**Tech Stack:** Python, Flask, `requests`, pytest (run via the repo venv python, not bare `python3`).

**Spec:** `docs/superpowers/specs/2026-12-04-autovit-403-mitigations-design.md`

## Global Constraints

- Mock-only tests: no DB, no network, no live Autovit. Mock `requests.post` via `monkeypatch.setattr('carpark.connectors.autovit.client.requests.post', fake_post)` (mirrors `test_shopify_client.py`). Mock service/route seams by patching the `carpark.connectors.autovit.routes` module attributes (mirrors `test_autovit_service.py`).
- Run tests with the repo venv python (circular-import trap with bare `python3`).
- The 401 one-shot retry stays **401-only**; 403 is never retried in-client.
- Exact RO copy (verbatim):
  - Auth block: `Autovit a blocat temporar autentificarea (403) — reîncearcă mai târziu.`
  - 5xx: `Autovit indisponibil temporar (eroare {code}) — reîncearcă mai târziu.`
  - Title: `Titlu prea lung ({n}/70 caractere) — scurtează-l înainte de publicare.`
- Cooldown config: `AUTOVIT_AUTH_COOLDOWN_SECONDS`, default `300`. Malformed/absent → fall back to 300, never crash.
- Branch off `origin/staging` (dev is stale). Code review before commit. No DB migration.

## Review Focus

- **403 on a non-token call** (e.g. `create_advert` returns 403 with an HTML body, not the token endpoint): must still map to the auth-block message, not "răspuns neinterpretabil". → Task 3 test `test_error_message_maps_403_html_body`.
- **401 mid-flight with a shared cache**: the one-shot refetch must invalidate the *shared* entry, or it re-returns the dead token. → Task 2 test `test_401_invalidates_shared_cache_and_refetches`.
- **Title boundary** exactly 70 vs 71: 70 publishes, 71 blocks. → Task 1 test `test_validate_title_boundary_70_ok_71_blocked`.
- **Malformed `AUTOVIT_AUTH_COOLDOWN_SECONDS`** (e.g. `"abc"`): must not crash the token path; default 300. → Task 2 test `test_cooldown_env_malformed_defaults_300`.
- **5xx from Autovit** (502/503 HTML gateway page from their side, distinct from our 403): maps to the "indisponibil temporar" message. → Task 3 test `test_error_message_maps_5xx`.

---

### Task 1: Pre-flight title-length block (`validate_for_publish`)

**Files:**
- Modify: `jarvis/carpark/connectors/autovit/taxonomy.py` (`validate_for_publish`, ~line 529)
- Test: `jarvis/tests/carpark/test_autovit_taxonomy.py` (mirror `test_validate_flags_engine_capacity_over_9000`, uses `_publishable_advert`)

**Interfaces:**
- Consumes: nothing new.
- Produces: `validate_for_publish(advert)` still returns `List[str]`; a title > 70 chars adds the entry `f"title (Titlu prea lung ({n}/70 caractere) — scurtează-l înainte de publicare.)"` where `n = len(title)`. Behaviour mirrors the existing engine_capacity entry (descriptive string folded into the `missing` list → route returns 400).

- [ ] **Step 1: Write the failing tests**

```python
def test_validate_blocks_title_over_70():
    adv = _publishable_advert()
    adv["title"] = "A" * 84                         # the real car-49 case
    missing = tx.validate_for_publish(adv)
    assert any("Titlu prea lung" in m and "84/70" in m for m in missing), missing

def test_validate_title_boundary_70_ok_71_blocked():
    adv = _publishable_advert()
    adv["title"] = "A" * 70
    assert not any("Titlu prea lung" in m for m in tx.validate_for_publish(adv))
    adv["title"] = "A" * 71
    assert any("Titlu prea lung" in m for m in tx.validate_for_publish(adv))
```

- [ ] **Step 2: Run tests, verify they FAIL** — `pytest jarvis/tests/carpark/test_autovit_taxonomy.py -k title -v` → FAIL (no such message in list).

- [ ] **Step 3: Implement** — in `validate_for_publish`, after the engine_capacity guard, add: if `advert.get("title")` and `len(title) > 70`, append `f"title (Titlu prea lung ({len(title)}/70 caractere) — scurtează-l înainte de publicare.)"` to `missing`.

- [ ] **Step 4: Run tests, verify PASS** — same command → PASS. Also run the full file to confirm no regression: `pytest jarvis/tests/carpark/test_autovit_taxonomy.py -v`.

- [ ] **Step 5: Commit** — `git add` the two files; `git commit -m "feat(autovit): block titles over 70 chars before publish (fail fast, pre-quota)"`.

---

### Task 2: Shared token cache + 403 circuit-breaker (`AutovitClient`)

**Files:**
- Modify: `jarvis/carpark/connectors/autovit/client.py` (`_get_token` ~48, `_request` 401 branch ~100, exceptions tail ~298)
- Test: `jarvis/tests/carpark/test_autovit_client_auth.py` (new; mirror `test_shopify_client.py` `_Resp`/`fake_post` idiom)

**Interfaces:**
- Produces, importable from `carpark.connectors.autovit.client`:
  - `AUTH_BLOCK_MSG: str = "Autovit a blocat temporar autentificarea (403) — reîncearcă mai târziu."`
  - `class AutovitAuthBlockedError(AutovitAuthError)` — constructed `AutovitAuthBlockedError(AUTH_BLOCK_MSG, retry_after=<int seconds>)`; `str(e) == AUTH_BLOCK_MSG`; `e.retry_after` is the remaining cooldown (int seconds).
  - Module-level `_AUTH_STATE: dict[tuple[str, str], dict]` keyed by `(client_id, username)` with keys `token`, `expires`, `blocked_until`; guarded by a module `threading.Lock`. Tests reset it via `client._AUTH_STATE.clear()` in a fixture.
  - `_auth_cooldown_seconds() -> int` reading `AUTOVIT_AUTH_COOLDOWN_SECONDS` (default 300; malformed → 300).
- Consumes: nothing new.

- [ ] **Step 1: Write the failing tests** (new file; `autouse` fixture clears `_AUTH_STATE`):

```python
import pytest, requests
from carpark.connectors.autovit import client as ac

class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status; self._p = payload or {}; self.text = text
    def json(self): return self._p
    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

@pytest.fixture(autouse=True)
def _clear_state():
    ac._AUTH_STATE.clear(); yield; ac._AUTH_STATE.clear()

def _mk(**kw):
    return ac.AutovitClient("https://x/api/open", "cid", "sec", "dealer@x.ro", "pw", **kw)

def test_token_shared_across_client_instances(monkeypatch):
    calls = []
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: (calls.append(1), _Resp(200, {"access_token": "t1", "expires_in": 3600}))[1])
    assert _mk()._get_token() == "t1"
    assert _mk()._get_token() == "t1"          # 2nd instance, same creds → cached
    assert len(calls) == 1

def test_403_sets_block_and_fast_fails_without_network(monkeypatch):
    calls = []
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: (calls.append(1), _Resp(403, text="<html>blocked</html>"))[1])
    c = _mk()
    with pytest.raises(ac.AutovitAuthBlockedError) as e1:
        c._get_token()
    assert str(e1.value) == ac.AUTH_BLOCK_MSG and e1.value.retry_after > 0
    with pytest.raises(ac.AutovitAuthBlockedError):   # within cooldown
        _mk()._get_token()
    assert len(calls) == 1                            # no 2nd network call

def test_cooldown_expiry_reprobes(monkeypatch):
    monkeypatch.setenv("AUTOVIT_AUTH_COOLDOWN_SECONDS", "0")
    seq = [_Resp(403, text="<html/>"), _Resp(200, {"access_token": "t2", "expires_in": 3600})]
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: seq.pop(0))
    with pytest.raises(ac.AutovitAuthBlockedError):
        _mk()._get_token()
    assert _mk()._get_token() == "t2"                # cooldown 0 → re-probe succeeds

def test_cooldown_env_malformed_defaults_300(monkeypatch):
    monkeypatch.setenv("AUTOVIT_AUTH_COOLDOWN_SECONDS", "abc")
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: _Resp(403, text="<html/>"))
    with pytest.raises(ac.AutovitAuthBlockedError) as e:
        _mk()._get_token()
    assert 299 <= e.value.retry_after <= 300

def test_401_invalidates_shared_cache_and_refetches(monkeypatch):
    posts = [ _Resp(200, {"access_token": "old", "expires_in": 3600}),
              _Resp(200, {"access_token": "new", "expires_in": 3600}) ]
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: posts.pop(0))
    reqs = [ _Resp(401), _Resp(200, {"ok": True}) ]
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.request",
        lambda *a, **k: reqs.pop(0))
    c = _mk()
    c._request("GET", "/adverts/")
    assert ac._AUTH_STATE[("cid", "dealer@x.ro")]["token"] == "new"

def test_non_403_http_error_does_not_set_block(monkeypatch):
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: _Resp(400, {"error": "invalid_client"}, text='{"error":"invalid_client"}'))
    with pytest.raises(requests.HTTPError):
        _mk()._get_token()
    assert ("cid", "dealer@x.ro") not in ac._AUTH_STATE or \
           ac._AUTH_STATE[("cid", "dealer@x.ro")].get("blocked_until", 0) == 0
```

- [ ] **Step 2: Run tests, verify they FAIL** — `pytest jarvis/tests/carpark/test_autovit_client_auth.py -v` → FAIL (`_AUTH_STATE`/`AutovitAuthBlockedError` undefined).

- [ ] **Step 3: Implement in `client.py`:**
  - Add `import os, threading`; module-level `_AUTH_STATE = {}`, `_AUTH_LOCK = threading.Lock()`, `AUTH_BLOCK_MSG = "..."`, and `_auth_cooldown_seconds()` (int(env) or 300 on ValueError/None).
  - Add `class AutovitAuthBlockedError(AutovitAuthError)` taking `message` + `retry_after=0`, storing `self.retry_after`.
  - Rewrite `_get_token` to use the shared state under `_AUTH_LOCK` (lock held across the POST to avoid a stampede): fast-fail if `blocked_until > now` (raise `AutovitAuthBlockedError(AUTH_BLOCK_MSG, retry_after=int(blocked_until-now))`); return cached token if `now < expires`; else POST; on `requests.HTTPError` with `response.status_code == 403` set `blocked_until = now + _auth_cooldown_seconds()` and raise the blocked error; other HTTPError re-raises (no block); on success store `{token, expires, blocked_until: 0}` and mirror onto `self._token`/`self._token_expires`. Key = `(self.client_id, self.username)`.
  - In `_request`'s 401 branch, before refetch: `with _AUTH_LOCK: _AUTH_STATE.pop((self.client_id, self.username), None)`; set `self._token = None`; then `self._get_token()`.

- [ ] **Step 4: Run tests, verify PASS** — `pytest jarvis/tests/carpark/test_autovit_client_auth.py -v` → PASS.

- [ ] **Step 5: Commit** — `git commit -m "feat(autovit): shared per-process token cache + 403 circuit-breaker"`.

---

### Task 3: Status-aware error mapper + auth-block propagation

**Files:**
- Modify: `jarvis/carpark/connectors/autovit/routes.py` (`_autovit_error_message`, ~729)
- Modify: `jarvis/carpark/connectors/autovit/service.py` (the `except Exception as e` block, ~248)
- Test: `jarvis/tests/carpark/test_autovit_error_message.py` (new) + extend `test_autovit_service.py`

**Interfaces:**
- Consumes: `AutovitAuthBlockedError`, `AUTH_BLOCK_MSG` from Task 2.
- Produces:
  - `_autovit_error_message(exc: Exception) -> str` (signature CHANGED from `(body: str)`). Branches: `AutovitAuthBlockedError` → `str(exc)`; else derive `resp = getattr(exc,'response',None)`, `status = getattr(resp,'status_code',None)`, `body = getattr(resp,'text','') or ''`; `403` → `AUTH_BLOCK_MSG`; `500 <= status < 600` → `"Autovit indisponibil temporar (eroare {status}) — reîncearcă mai târziu."`; else JSON parse of `body` → `error.details` per-field / `error.message|type` (as today); non-JSON/empty → generic `"Autovit a respins cererea."`.
  - `service.republish_vehicle` failure dict GAINS `auth_blocked: bool` and `retry_after: int | None` (from `getattr(e, 'retry_after', None)`), alongside the existing `success: False, error: msg`.

- [ ] **Step 1: Write the failing tests:**

```python
# test_autovit_error_message.py
import requests
from types import SimpleNamespace
from carpark.connectors.autovit import routes as r
from carpark.connectors.autovit.client import AutovitAuthBlockedError, AUTH_BLOCK_MSG

def _http(status, text):
    return requests.HTTPError(response=SimpleNamespace(status_code=status, text=text))

def test_error_message_auth_blocked_exception():
    assert r._autovit_error_message(AutovitAuthBlockedError(AUTH_BLOCK_MSG, retry_after=120)) == AUTH_BLOCK_MSG

def test_error_message_maps_403_html_body():
    assert r._autovit_error_message(_http(403, "<html>Forbidden</html>")) == AUTH_BLOCK_MSG

def test_error_message_maps_5xx():
    assert "indisponibil temporar" in r._autovit_error_message(_http(502, "<html>Bad Gateway</html>"))
    assert "502" in r._autovit_error_message(_http(502, "<html/>"))

def test_error_message_json_field_details_unchanged():
    body = '{"error":{"details":{"params.title":"Must be shorter than 70 characters"}}}'
    msg = r._autovit_error_message(_http(400, body))
    assert "title" in msg and "invalid" in msg
```

Extend `test_autovit_service.py`: a `republish_vehicle` run where the patched client raises `AutovitAuthBlockedError` → result has `success is False`, `auth_blocked is True`, `retry_after` set, `error == AUTH_BLOCK_MSG`.

- [ ] **Step 2: Run tests, verify FAIL** — `pytest jarvis/tests/carpark/test_autovit_error_message.py jarvis/tests/carpark/test_autovit_service.py -k "error_message or auth_blocked" -v`.

- [ ] **Step 3: Implement** — rewrite `_autovit_error_message` to the signature above; in `service.py` except block, replace body pre-extraction with `msg = r._autovit_error_message(e)` and return `{'success': False, 'error': msg, 'auth_blocked': isinstance(e, AutovitAuthBlockedError), 'retry_after': getattr(e, 'retry_after', None)}`. Import `AutovitAuthBlockedError` in service.py (top-level import from `.client`).

- [ ] **Step 4: Run tests, verify PASS**; then full suite for both files.

- [ ] **Step 5: Commit** — `git commit -m "feat(autovit): status-aware error messages; propagate auth_blocked from service"`.

---

### Task 4: Route fail-fast 503 + Retry-After

**Files:**
- Modify: `jarvis/carpark/connectors/autovit/routes.py` (`publish`, after the `if not result['success']` branch, ~829)
- Test: `jarvis/tests/carpark/test_autovit_routes_auth.py` (extend) — patch `routes.republish_vehicle`

**Interfaces:**
- Consumes: `service.republish_vehicle` result's `auth_blocked` / `retry_after` (Task 3).
- Produces: `POST /api/accounts/<id>/publish` returns **503** with header `Retry-After: <retry_after or 300>` and body `{'success': False, 'error': <msg>, 'auth_blocked': True}` when `result.get('auth_blocked')`; otherwise unchanged (502 on other failures).

- [ ] **Step 1: Write the failing test** — patch `routes.republish_vehicle` to return `{'success': False, 'auth_blocked': True, 'retry_after': 240, 'error': AUTH_BLOCK_MSG}` (and patch the account/vehicle/photo/taxonomy seams the route needs, per existing tests in the file). Assert `resp.status_code == 503`, `resp.headers['Retry-After'] == '240'`, and `AUTH_BLOCK_MSG` in the JSON. Add a second assertion that a normal `{'success': False, 'error': 'x'}` still yields 502 (guard against regressing the existing path).

- [ ] **Step 2: Run test, verify FAIL** — `pytest jarvis/tests/carpark/test_autovit_routes_auth.py -k auth_block -v` (currently 502, no Retry-After).

- [ ] **Step 3: Implement** — in `publish`, before the existing `if not result['success']: return ... 502`, add: `if result.get('auth_blocked'): return jsonify({'success': False, 'error': result.get('error'), 'auth_blocked': True}), 503, {'Retry-After': str(int(result.get('retry_after') or 300))}`.

- [ ] **Step 4: Run test, verify PASS**; then the whole autovit test suite: `pytest jarvis/tests/carpark/ -k autovit -v`.

- [ ] **Step 5: Commit** — `git commit -m "feat(autovit): publish returns 503+Retry-After on auth-block (no more browser 504)"`.

---

## Notes for the executor

- After all four tasks: run the full carpark suite (`pytest jarvis/tests/carpark/ -v`) to confirm no regression, then request whole-branch code review before FF-promotion staging→main.
- The per-process caveat (token cache + breaker are per gunicorn worker) is accepted in the design — do not add DB/redis-shared state.
