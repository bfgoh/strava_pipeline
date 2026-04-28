from __future__ import annotations

import json
import urllib.parse
import urllib.request

import pytest

import strava_auth


class _FakeSecretManager:
    def __init__(self, payload: dict[str, str]):
        self._payload = payload

    def __enter__(self) -> "_FakeSecretManager":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def get_secret_by_id(self, secret_id: str) -> str:
        assert secret_id == "secret-123"
        return json.dumps(self._payload)


def test_build_authorization_url_includes_expected_params() -> None:
    url = strava_auth.build_authorization_url(
        client_id="12345",
        redirect_uri="http://127.0.0.1:8765/strava/oauth/callback",
        scopes=["read", "activity:read_all"],
        approval_prompt="force",
        state="state-token",
    )

    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "www.strava.com"
    assert parsed.path == "/oauth/authorize"
    assert query["client_id"] == ["12345"]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8765/strava/oauth/callback"]
    assert query["scope"] == ["read,activity:read_all"]
    assert query["approval_prompt"] == ["force"]
    assert query["state"] == ["state-token"]


def test_obtain_authorization_code_via_browser_captures_callback() -> None:
    def browser_open(url: str) -> bool:
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        redirect_uri = query["redirect_uri"][0]
        state = query["state"][0]
        callback_url = f"{redirect_uri}?code=auth-code-123&state={state}"
        with urllib.request.urlopen(callback_url, timeout=5) as response:
            assert response.status == 200
        return True

    code = strava_auth.obtain_authorization_code_via_browser(
        client_id="12345",
        scopes="read activity:read_all",
        callback_host="127.0.0.1",
        callback_port=0,
        callback_path="/strava/oauth/callback",
        timeout_seconds=5,
        browser_open=browser_open,
    )

    assert code == "auth-code-123"


def test_refresh_strava_secrets_uses_refresh_token_and_writes_secrets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STRAVA_SECRET_ID", "secret-123")
    monkeypatch.setenv("STRAVA_REFRESH_TOKEN", "refresh-from-env")
    monkeypatch.delenv("STRAVA_AUTHORIZATION_CODE", raising=False)

    monkeypatch.setattr(
        strava_auth,
        "SecretManager",
        lambda: _FakeSecretManager(
            {
                "client_id": "client-id-1",
                "client_secret": "client-secret-1",
            }
        ),
    )

    called = {}

    def fake_refresh_access_token(client_id: str, client_secret: str, refresh_token: str):
        called["refresh"] = (client_id, client_secret, refresh_token)
        return {"access_token": "access-token-1", "refresh_token": "refresh-token-2"}

    def fail_browser(*args, **kwargs):
        raise AssertionError("browser flow should not be used when refresh token is available")

    monkeypatch.setattr(strava_auth, "refresh_access_token", fake_refresh_access_token)
    monkeypatch.setattr(strava_auth, "obtain_authorization_code_via_browser", fail_browser)

    payload = strava_auth.refresh_strava_secrets()

    assert payload["access_token"] == "access-token-1"
    assert called["refresh"] == ("client-id-1", "client-secret-1", "refresh-from-env")
    assert (tmp_path / ".dlt" / "secrets.toml").read_text() == (
        '[sources.strava_source]\naccess_token = "access-token-1"\n'
        'refresh_token = "refresh-token-2"\n'
    )


def test_refresh_strava_secrets_uses_browser_flow_when_no_refresh_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STRAVA_SECRET_ID", "secret-123")
    monkeypatch.delenv("STRAVA_REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("STRAVA_AUTHORIZATION_CODE", raising=False)

    monkeypatch.setattr(
        strava_auth,
        "SecretManager",
        lambda: _FakeSecretManager(
            {
                "client_id": "client-id-1",
                "client_secret": "client-secret-1",
            }
        ),
    )

    called = {}

    def fake_browser_flow(
        client_id: str,
        scopes=None,
        approval_prompt="force",
        callback_host="127.0.0.1",
        callback_port=0,
        callback_path="/strava/oauth/callback",
        timeout_seconds=300.0,
        browser_open=None,
    ):
        called["browser"] = {
            "client_id": client_id,
            "scopes": scopes,
            "approval_prompt": approval_prompt,
            "callback_host": callback_host,
            "callback_port": callback_port,
            "callback_path": callback_path,
            "timeout_seconds": timeout_seconds,
        }
        return "auth-code-123"

    def fake_exchange_initial_token(client_id: str, client_secret: str, authorization_code: str):
        called["exchange"] = (client_id, client_secret, authorization_code)
        return {"access_token": "access-token-1", "refresh_token": "refresh-token-2"}

    monkeypatch.setattr(strava_auth, "obtain_authorization_code_via_browser", fake_browser_flow)
    monkeypatch.setattr(strava_auth, "exchange_initial_token", fake_exchange_initial_token)

    payload = strava_auth.refresh_strava_secrets()

    assert payload["access_token"] == "access-token-1"
    assert called["browser"]["client_id"] == "client-id-1"
    assert called["exchange"] == ("client-id-1", "client-secret-1", "auth-code-123")
    assert (tmp_path / ".dlt" / "secrets.toml").read_text() == (
        '[sources.strava_source]\naccess_token = "access-token-1"\n'
        'refresh_token = "refresh-token-2"\n'
    )
