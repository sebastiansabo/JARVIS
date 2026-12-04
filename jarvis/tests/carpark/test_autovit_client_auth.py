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
    assert ac._AUTH_STATE[c._state_key()]["token"] == "new"

def test_non_403_http_error_does_not_set_block(monkeypatch):
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: _Resp(400, {"error": "invalid_client"}, text='{"error":"invalid_client"}'))
    c = _mk()
    with pytest.raises(requests.HTTPError):
        c._get_token()
    key = c._state_key()
    assert key not in ac._AUTH_STATE or \
           ac._AUTH_STATE[key].get("blocked_until", 0) == 0

def test_transport_error_propagates_and_does_not_set_block(monkeypatch):
    # A connection-level failure (DNS/timeout/refused) is not an HTTP
    # response at all — it must propagate as-is and must NOT trip the
    # 403 circuit-breaker (no block recorded for this client's key).
    monkeypatch.setattr("carpark.connectors.autovit.client.requests.post",
        lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("boom")))
    c = _mk()
    with pytest.raises(requests.ConnectionError):
        c._get_token()
    key = c._state_key()
    assert key not in ac._AUTH_STATE or \
           ac._AUTH_STATE[key].get("blocked_until", 0) == 0
