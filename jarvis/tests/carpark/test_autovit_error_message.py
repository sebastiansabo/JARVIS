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
