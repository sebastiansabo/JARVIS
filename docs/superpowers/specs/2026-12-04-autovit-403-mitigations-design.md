# Autovit publish — 403 auth-block mitigations & local pre-flight

**Date:** 2026-12-04
**Status:** approved 2026-12-04

## Intent / why

On 2026-12-04 a dealer tried to publish car 49 (Audi Q3 Sportback, account 21) and
got a browser **504**. Investigation showed the real cause: Autovit's OAuth token
endpoint `https://www.autovit.ro/api/open/oauth/token/` returned **HTTP 403** with an
HTML block page (WAF/rate-limit shape). Because every Autovit call fetches a token
first, all calls failed; the outer handler couldn't JSON-parse the HTML body and
recorded the opaque `"Autovit a respins cererea (răspuns neinterpretabil)"`. The block
was account-wide and persistent (last good sync 04:22; still blocked at 07:35), and the
user re-clicked Publică 8+ times — each attempt re-hitting the token endpoint and
compounding the quota/rate-limit.

We want the integration to fail **cleanly** (a clear Romanian message, correct HTTP
status) and **cheaply** (never hammer the token endpoint, never spend an Autovit call on
a payload we already know will be rejected).

## Goals

1. On a token **403**, surface a clear RO message, not the opaque parse-failure.
2. **Stop hammering** the token endpoint: once blocked, fail fast locally for a cooldown
   window without calling Autovit (protects the quota against retries/sweeps/re-clicks).
3. **Share the token** across requests within a worker, so back-to-back publishes and the
   hourly status sweep don't each re-authenticate.
4. **Restructure** Autovit error messages to be status-aware (403 / 5xx / JSON field
   errors), replacing the generic "răspuns neinterpretabil".
5. **Pre-flight locally** before spending an Autovit call — concretely, block a title
   longer than Autovit's hard 70-char limit.

## Non-goals / anti-goals

- Not fixing the Autovit-side block itself (that's their WAF/quota; out of our control).
- Not sharing token state across *workers* (DB/redis-backed) — per-process is enough.
- Not reworking the equipment taxonomy mapping (22/29 map; 7 drop) — tracked separately.
- Anti-goal: silently swallowing a real auth failure, or auto-"fixing" data in a way that
  changes what the dealer sees without telling them.

## Constraints

- `AutovitClient` is **built per request** (`_build_client(account)`), so any shared state
  (token, block timer) must live at **module level**, keyed by account identity, and be
  thread-safe (gunicorn may use threaded workers) → a `threading.Lock`.
- The 401 one-shot retry ([client.py:100](../../../jarvis/carpark/connectors/autovit/client.py#L100))
  must stay 401-only; 403 must NOT be retried in-client.
- `validate_for_publish` runs *before* the slow photo/create chain
  ([service.py:125](../../../jarvis/carpark/connectors/autovit/service.py#L125)) — the
  right place to add a local block, so no Autovit call is spent.

## Approach (one sensible shape)

A small module-level auth cache + circuit-breaker in the client, a status-aware error
mapper, a fail-fast route status, and one new pre-flight rule. Rejected alternatives:
*DB/redis-shared token* (operational complexity for no real gain per-process);
*auto-truncate the title* (dealer chose explicit block so the title they see is the title
that ships).

### 1. Shared token cache + 403 circuit-breaker (client.py)
Module-level store keyed by `(client_id, username)`:
`{ token, expires, blocked_until }`, guarded by a `Lock`.
`_get_token()` becomes:
1. If `blocked_until > now` → raise `AutovitAuthBlockedError` immediately (no network).
2. If cached token still valid → return it.
3. POST to `/oauth/token/` (lock held to prevent a stampede).
   - success → store `token`/`expires`, clear `blocked_until`, return.
   - **403** → set `blocked_until = now + cooldown`, raise `AutovitAuthBlockedError`.
   - other HTTPError → raise as today (no block set).
A 401 mid-flight still invalidates the (now shared) token and refetches once.

### 2. Typed exception + RO message
New `AutovitAuthBlockedError(AutovitAuthError)` carrying status 403. Canonical message:
**"Autovit a blocat temporar autentificarea (403) — reîncearcă mai târziu."**

### 3. Status-aware error restructuring (routes `_autovit_error_message`)
Take the exception (not just the body string) so status is known:
- `AutovitAuthBlockedError` / 403 → the auth-block message above.
- 5xx → **"Autovit indisponibil temporar (eroare {code}) — reîncearcă mai târziu."**
- JSON `error.details` → per-field messages (as today).
- JSON `error.message`/`type` → that message (as today).
- else → generic fallback.

### 4. Fail-fast HTTP status (routes.publish)
When the failure is an auth-block, return **503** with a `Retry-After` header (= remaining
cooldown) instead of 502, and let it short-circuit before the photo/create chain so the
browser never waits out DO's ~60s gateway (→ no more 504 for this case).

### 5. Pre-flight title length (taxonomy.validate_for_publish)
Autovit hard-rejects `title` ≥ 70 chars. Add a blocking validation error when
`len(title) > 70`, surfaced as **400** with:
**"Titlu prea lung ({n}/70 caractere) — scurtează-l înainte de publicare."**
(`validate_for_publish` gains a notion of an *invalid* problem distinct from a *missing*
field; the route phrases it.)

## Config

- `AUTOVIT_AUTH_COOLDOWN_SECONDS` — circuit-breaker cooldown, **default 300** (5 min).

## What's left to the builder

- Exact shape of the module-level store (dict vs small class) and lock granularity
  (one global lock is fine).
- Whether `validate_for_publish` returns a richer structure or a tagged list to carry the
  "invalid vs missing" distinction — builder's call, as long as the title case yields a
  400 with the message above.
- Test coverage: token 403 → block set + fast-fail on next call within cooldown; cooldown
  expiry re-probes; shared token reused across two clients; title >70 → 400 pre-Autovit;
  503+Retry-After on auth-block; 5xx message mapping. TDD, RED first.

## Rollout

Branch off `origin/staging` (dev is stale), TDD, code review before commit, FF-promote
staging→main per the standard workflow. No DB migration. Mock-only (no SMS/live Autovit in
tests).
