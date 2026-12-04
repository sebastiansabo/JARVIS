"""Autovit.ro API Client — OAuth2 password-grant integration.

Uses the OLX Group / Autovit dealer API:
  Production: https://ssl.autovit.ro/api/open
  Sandbox:    https://autovit.fixeads.com/api/open

Auth flow:
  POST {base}/oauth/token/
  Basic auth header (client_id:client_secret)
  Body: username={email}&password={pwd}&grant_type=password
  → access_token (Bearer, 3600s TTL)
"""
import hashlib
import logging
import os
import threading
import time
from typing import Dict, Any, Optional, Tuple

import requests

from carpark.connectors.base_connector import BaseConnector

logger = logging.getLogger('jarvis.carpark.autovit')

PRODUCTION_URL = 'https://www.autovit.ro/api/open'
SANDBOX_URL = 'https://autovit.fixeads.com/api/open'

TOKEN_TTL_BUFFER = 300  # refresh 5 min before expiry

# Cars category id — mirrors `taxonomy.CARS_CATEGORY_ID`. Kept as a private
# literal here (not imported) to avoid this low-level HTTP client depending
# on the higher-level taxonomy/mapping module.
_CARS_CATEGORY_ID = 29

# ── Shared (per-process) OAuth token cache + 403 circuit-breaker ──
#
# AutovitClient is built fresh for every request (no long-lived singleton),
# so a per-instance token cache never helps across requests — every
# publish/sweep re-hits Autovit's /oauth/token/. This module-level state
# shares the token across client instances within a worker process, keyed by
# (base_url, client_id, hash(secret, username, password)) — see `_state_key` —
# so distinct dealer accounts, hosts (sandbox vs prod) or rotated secrets don't
# collide (a block or token minted for one must never leak to another), and no
# plaintext secret is ever stored as a dict key.
#
# When Autovit's token endpoint returns 403 (WAF/rate-limit block), repeated
# attempts only make it worse. _get_token trips a cooldown on 403 and
# fast-fails (no network call) until it expires.
_AUTH_STATE: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
_AUTH_LOCK = threading.Lock()

AUTH_BLOCK_MSG = "Autovit a blocat temporar autentificarea (403) — reîncearcă mai târziu."


def _auth_cooldown_seconds() -> int:
    """Cooldown (seconds) applied after a 403 from the token endpoint.

    Reads `AUTOVIT_AUTH_COOLDOWN_SECONDS`; defaults to 300 and never raises
    (a malformed/missing env value silently falls back to the default so a
    typo'd deploy config can't crash the publish/sweep path). A valid but
    negative value is clamped to 0 (a negative cooldown would land
    `blocked_until` in the past and silently defeat the breaker); 0 itself
    stays valid (disables the cooldown — one re-probe per call).
    """
    raw = os.environ.get('AUTOVIT_AUTH_COOLDOWN_SECONDS')
    if raw is None:
        return 300
    try:
        return max(0, int(raw))
    except ValueError:
        return 300


class AutovitClient:
    """Low-level HTTP client for a single Autovit dealer account."""

    def __init__(self, base_url: str, client_id: str, client_secret: str,
                 username: str, password: str, timeout: int = 15):
        self.base_url = base_url.rstrip('/')
        self.client_id = client_id
        self.client_secret = client_secret
        self.username = username
        self.password = password
        self.timeout = timeout
        self._token: Optional[str] = None
        self._token_expires: float = 0

    def _state_key(self) -> Tuple[str, str, str]:
        """Key into the shared `_AUTH_STATE` for THIS client's credentials.

        Includes `base_url` so the same dealer account pointed at the sandbox
        (autovit.fixeads.com) vs production (www.autovit.ro) host can't share a
        token or a 403 block. The secret, username and password are folded into
        a SHA-256 digest (not stored in plaintext) so a rotated secret or a
        different account gets a distinct key.
        """
        cred_digest = hashlib.sha256(
            f"{self.client_secret}\0{self.username}\0{self.password}".encode()
        ).hexdigest()
        return (self.base_url, self.client_id, cred_digest)

    def _get_token(self) -> str:
        """Fetch or return the shared (per-process) cached OAuth2 access token.

        Shared across AutovitClient instances for the same credentials
        (see `_state_key`) via module-level `_AUTH_STATE`, since a fresh client
        is built per request/sweep tick and a per-instance cache never helps.

        A prior 403 from the token endpoint trips a cooldown (`blocked_until`)
        — while it's active, this fast-fails with `AutovitAuthBlockedError`
        WITHOUT making a network call, so a WAF/rate-limit block isn't hammered
        further by every subsequent request.
        """
        key = self._state_key()

        with _AUTH_LOCK:
            state = _AUTH_STATE.get(key)
            now = time.time()

            if state:
                blocked_until = state.get('blocked_until', 0)
                if blocked_until > now:
                    raise AutovitAuthBlockedError(AUTH_BLOCK_MSG, retry_after=int(blocked_until - now))
                if state.get('token') and now < state.get('expires', 0):
                    self._token = state['token']
                    self._token_expires = state['expires']
                    return self._token

            # Lock is held across the POST (not released/reacquired) to avoid
            # a thundering-herd stampede of concurrent token fetches for the
            # same credentials.
            url = f'{self.base_url}/oauth/token/'
            try:
                resp = requests.post(
                    url,
                    auth=(self.client_id, self.client_secret),
                    data={
                        'username': self.username,
                        'password': self.password,
                        'grant_type': 'password',
                    },
                    headers={
                        'Accept': 'application/json',
                        'Content-Type': 'application/x-www-form-urlencoded',
                    },
                    timeout=self.timeout,
                )
                resp.raise_for_status()
            except requests.HTTPError as exc:
                response = getattr(exc, 'response', None)
                if response is not None and response.status_code == 403:
                    # Compute the cooldown ONCE so the stored window and the
                    # reported/logged retry_after can't diverge.
                    cooldown = _auth_cooldown_seconds()
                    blocked_until = time.time() + cooldown
                    _AUTH_STATE[key] = {
                        'token': None,
                        'expires': 0,
                        'blocked_until': blocked_until,
                    }
                    logger.warning('Autovit token endpoint returned 403 for %s — '
                                    'cooling down for %ds', self.username, cooldown)
                    raise AutovitAuthBlockedError(
                        AUTH_BLOCK_MSG, retry_after=cooldown
                    ) from exc
                raise

            data = resp.json()

            if 'error' in data:
                raise AutovitAuthError(data.get('error_description', data['error']))

            token = data['access_token']
            expires_in = data.get('expires_in', 3600)
            expires = time.time() + expires_in - TOKEN_TTL_BUFFER
            _AUTH_STATE[key] = {'token': token, 'expires': expires, 'blocked_until': 0}

            self._token = token
            self._token_expires = expires
            logger.info('Autovit token acquired for %s (expires in %ds)', self.username, expires_in)
            return self._token

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        """Authenticated request with auto token refresh."""
        token = self._get_token()
        url = f'{self.base_url}{path}'
        headers = kwargs.pop('headers', {})
        headers['Authorization'] = f'Bearer {token}'
        headers.setdefault('Accept', 'application/json')
        # Autovit's account (password-grant) write endpoints require the dealer
        # account email in the User-Agent header.
        headers.setdefault('User-Agent', self.username)
        if method.upper() in ('POST', 'PUT'):
            headers.setdefault('Content-Type', 'application/json')

        # Per-call timeout override (e.g. a short bound for the non-essential
        # post-publish verify read-back, so it can't push the whole publish past
        # the gateway's ~60s limit → 504). Defaults to the client timeout.
        req_timeout = kwargs.pop('timeout', self.timeout)
        resp = requests.request(method, url, headers=headers, timeout=req_timeout, **kwargs)

        # Token expired mid-flight — retry once (401-ONLY; 403 is never
        # retried in-client, see the circuit-breaker in _get_token).
        # Invalidate the SHARED cache entry too, otherwise the stale token
        # would just be handed back out to every other client instance.
        # Scope the lock to ONLY the pop — _AUTH_LOCK is not reentrant, so it
        # must be released before calling _get_token (which re-acquires it).
        if resp.status_code == 401:
            with _AUTH_LOCK:
                _AUTH_STATE.pop(self._state_key(), None)
            self._token = None
            token = self._get_token()
            headers['Authorization'] = f'Bearer {token}'
            resp = requests.request(method, url, headers=headers, timeout=req_timeout, **kwargs)

        resp.raise_for_status()
        return resp

    # ── Public API methods ──

    def health_check(self) -> Dict[str, Any]:
        """Test authentication — returns user/account info or raises."""
        self._get_token()
        # Fetch first page to get total count
        resp = self._request('GET', '/adverts/', params={'page': 1})
        data = resp.json()
        return {
            'success': True,
            'username': self.username,
            'total_adverts': data.get('total_elements', 0),
        }

    def get_adverts(self, page: int = 1, status: str = None,
                    timeout: int = None) -> Dict[str, Any]:
        """List adverts for this dealer account.

        Args:
            page: Page number (1-based).
            status: Filter by status (e.g. 'active', 'disabled', 'removed_by_user').
            timeout: Per-call timeout override (e.g. a short bound when this read
                is a best-effort step inside the publish flow). Defaults to the
                client timeout.

        Returns: {results, total_elements, total_pages, current_page, ...}
        """
        params: Dict[str, Any] = {'page': page}
        if status:
            params['status'] = status
        kw = {'timeout': timeout} if timeout else {}
        resp = self._request('GET', '/adverts/', params=params, **kw)
        return resp.json()

    def get_advert(self, advert_id: str, timeout: int = None) -> Dict[str, Any]:
        """Get single advert details. `timeout` optionally bounds the read."""
        kw = {'timeout': timeout} if timeout else {}
        resp = self._request('GET', f'/adverts/{advert_id}', **kw)
        return resp.json()

    # ── Push (write) methods — Autovit "account" API (password grant) ──
    #
    # IMPORTANT: password-grant (dealer) clients MUST use the /account/adverts
    # endpoints. The bare /adverts endpoints need the partner-only
    # `advertsWrite` permission and return 403 "You are not allowed to post
    # adverts here" for dealer keys. Verified live 2026-09-09: POST
    # /account/adverts -> 201 (status "unpaid" draft); DELETE
    # /account/adverts/{id} -> 204. All write calls carry User-Agent=email
    # (set in _request).

    def create_advert(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new advert (dealer/account endpoint). Returns {id, url, status, ...}.

        Created adverts start in `unpaid` status (a private draft, not visible
        on the marketplace) until paid/activated — safe to create without
        immediately publishing.
        """
        return self._request('POST', '/account/adverts', json=payload).json()

    def update_advert(self, advert_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Update an existing advert in place."""
        return self._request('PUT', f'/account/adverts/{advert_id}', json=payload).json()

    def deactivate_advert(self, advert_id: str) -> Dict[str, Any]:
        """Deactivate (unpublish without deleting) an active advert."""
        return self._request('POST', f'/account/adverts/{advert_id}/deactivate', json={}).json()

    def delete_advert(self, advert_id: str) -> Dict[str, Any]:
        """Permanently delete an advert (account endpoint; 204 No Content)."""
        self._request('DELETE', f'/account/adverts/{advert_id}')
        return {'success': True}

    def get_category(self, category_id: int, timeout: int = 10) -> Dict[str, Any]:
        """Fetch a category's live schema (its parameters, value dictionaries and
        formats) — the authoritative taxonomy for mapping/validation."""
        return self._request('GET', f'/categories/{category_id}', timeout=timeout).json()

    def get_makes(self, timeout: int = 10) -> Dict[str, Any]:
        """Fetch every make (brand) Autovit recognises for the Cars category
        (id 29, see `taxonomy.CARS_CATEGORY_ID` — duplicated as a literal here
        rather than imported, so this low-level HTTP client doesn't depend on
        the higher-level taxonomy/mapping module).

        Returns `{slug: {ro, en}}` — the response's `options` dict unwrapped,
        e.g. `{"audi": {"en": "Audi", "ro": "Audi"}, ...}`.
        """
        resp = self._request('GET', f'/categories/{_CARS_CATEGORY_ID}/makes', timeout=timeout)
        return (resp.json() or {}).get('options', {})

    def get_models(self, make: str, timeout: int = 10) -> Dict[str, Any]:
        """Fetch every model under `make` for the Cars category — `{slug:
        {ro, en}}` (the response's `options` dict unwrapped), e.g.
        `/categories/29/models/audi` -> {"a6": {...}, "a6-avant-e-tron": {...}, ...}`.
        """
        resp = self._request('GET', f'/categories/{_CARS_CATEGORY_ID}/models/{make}', timeout=timeout)
        return (resp.json() or {}).get('options', {})

    def get_account_advert(self, advert_id: str, timeout: int = None) -> Dict[str, Any]:
        """Get one of THIS account's adverts — works for unpaid/draft adverts too,
        unlike the public GET /adverts/{id} (which 404s for drafts). `timeout`
        allows a short bound for the non-critical post-publish verify read-back."""
        kw = {'timeout': timeout} if timeout else {}
        return self._request('GET', f'/account/adverts/{advert_id}', **kw).json()

    def create_image_collection(self, image_urls: list,
                                timeout: int = 20) -> Optional[str]:
        """Create an Autovit image collection from public image URLs; returns its
        id for use as `image_collection_id` on an advert (or None if no URLs).

        Photos are optional for advert creation, so callers should treat a
        failure here as non-fatal. Autovit's imageCollections body is a FLAT,
        1-indexed map of position -> URL string — NOT wrapped in "images" and NOT
        nested as ``{"source": url}``. Any non-numeric key (e.g. "images" or
        "source") is rejected with 400 "All keys must be numbers".
        ``{"1": url1, "2": url2, ...}``

        Autovit FETCHES each URL server-side during this POST, so a slow origin
        (our presigned Spaces links) makes it slow — hence a longer `timeout`
        than the rest of the publish flow. `X-Bulk-Error: per_item` tells Autovit
        to skip a single bad/slow image instead of failing the whole batch.
        """
        if not image_urls:
            return None
        images = {str(i + 1): u for i, u in enumerate(image_urls) if u}
        if not images:
            return None
        resp = self._request('POST', '/imageCollections', json=images,
                              timeout=timeout, headers={'X-Bulk-Error': 'per_item'})
        return str(resp.json().get('id')) if resp.ok else None


class AutovitConnector(BaseConnector):
    """High-level connector wrapping AutovitClient for marketplace operations."""

    def __init__(self, client: AutovitClient):
        self.client = client

    def publish(self, vehicle_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            resp = self.client._request('POST', '/adverts', json=vehicle_data)
            data = resp.json()
            return {
                'external_id': data.get('id'),
                'external_url': data.get('url'),
                'success': True,
            }
        except Exception as e:
            logger.exception('Autovit publish failed')
            return {'external_id': None, 'external_url': None, 'success': False, 'error': str(e)}

    def update(self, external_id: str, vehicle_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            self.client._request('PUT', f'/adverts/{external_id}', json=vehicle_data)
            return {'success': True}
        except Exception as e:
            logger.exception('Autovit update failed')
            return {'success': False, 'error': str(e)}

    def deactivate(self, external_id: str) -> Dict[str, Any]:
        try:
            self.client._request('POST', f'/adverts/{external_id}/deactivate')
            return {'success': True}
        except Exception as e:
            logger.exception('Autovit deactivate failed')
            return {'success': False, 'error': str(e)}

    def delete(self, external_id: str) -> Dict[str, Any]:
        try:
            self.client._request('DELETE', f'/adverts/{external_id}')
            return {'success': True}
        except Exception as e:
            logger.exception('Autovit delete failed')
            return {'success': False, 'error': str(e)}

    def get_stats(self, external_id: str) -> Dict[str, Any]:
        try:
            resp = self.client._request('GET', f'/adverts/{external_id}/stats')
            data = resp.json()
            return {'views': data.get('views', 0), 'inquiries': data.get('inquiries', 0)}
        except Exception:
            return {'views': 0, 'inquiries': 0}

    def health_check(self) -> bool:
        try:
            self.client.health_check()
            return True
        except Exception:
            return False


class AutovitAuthError(Exception):
    """Raised when OAuth2 token acquisition fails."""
    pass


class AutovitAuthBlockedError(AutovitAuthError):
    """Raised when the token endpoint's 403 circuit-breaker is tripped.

    `retry_after` is the remaining cooldown in seconds — callers (e.g. the
    publish/sweep scheduler) can surface it without probing the network again.
    """

    def __init__(self, message: str = AUTH_BLOCK_MSG, retry_after: int = 0):
        super().__init__(message)
        self.retry_after = retry_after
