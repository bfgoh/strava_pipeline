from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from common_tools.config.secrets import SecretManager

STRAVA_AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
DEFAULT_SECRET_ID = "79a7915b-611c-4042-9d88-b43a002761e2"
DEFAULT_SECRET_ID_ENV = "STRAVA_SECRET_ID"
DEFAULT_AUTH_CODE_ENV = "STRAVA_AUTHORIZATION_CODE"
DEFAULT_REFRESH_TOKEN_ENV = "STRAVA_REFRESH_TOKEN"
DEFAULT_SCOPES_ENV = "STRAVA_SCOPES"
DEFAULT_APPROVAL_PROMPT_ENV = "STRAVA_APPROVAL_PROMPT"
DEFAULT_CALLBACK_HOST_ENV = "STRAVA_CALLBACK_HOST"
DEFAULT_CALLBACK_PORT_ENV = "STRAVA_CALLBACK_PORT"
DEFAULT_CALLBACK_PATH_ENV = "STRAVA_CALLBACK_PATH"
DEFAULT_CALLBACK_TIMEOUT_ENV = "STRAVA_CALLBACK_TIMEOUT"
DEFAULT_SCOPES = ("read", "activity:read_all")
DEFAULT_APPROVAL_PROMPT = "force"
DEFAULT_CALLBACK_HOST = "127.0.0.1"
DEFAULT_CALLBACK_PORT = 0
DEFAULT_CALLBACK_PATH = "/strava/oauth/callback"
DEFAULT_CALLBACK_TIMEOUT_SECONDS = 300.0
SECRETS_FILE = Path(".dlt/secrets.toml")


class StravaAuthError(RuntimeError):
    pass


def _env_value(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _env_int(name: str, default: int) -> int:
    raw_value = _env_value(name)
    if raw_value is None:
        return default
    try:
        return int(raw_value)
    except ValueError as exc:
        raise StravaAuthError(f"{name} must be an integer.") from exc


def _env_float(name: str, default: float) -> float:
    raw_value = _env_value(name)
    if raw_value is None:
        return default
    try:
        return float(raw_value)
    except ValueError as exc:
        raise StravaAuthError(f"{name} must be a number.") from exc


def _normalize_scopes(scopes: str | list[str] | tuple[str, ...] | None) -> list[str]:
    if scopes is None:
        return list(DEFAULT_SCOPES)
    if isinstance(scopes, str):
        raw_scopes = scopes.replace(" ", ",").split(",")
        return [scope.strip() for scope in raw_scopes if scope.strip()]
    return [scope.strip() for scope in scopes if scope.strip()]


def _scope_string(scopes: str | list[str] | tuple[str, ...] | None) -> str:
    return ",".join(_normalize_scopes(scopes))


def load_bitwarden_strava_credentials(secret_id: str) -> dict[str, str]:
    with SecretManager() as secret_manager:
        raw_secret = secret_manager.get_secret_by_id(secret_id)

    try:
        payload = json.loads(raw_secret)
    except json.JSONDecodeError as exc:
        raise StravaAuthError(
            "The Bitwarden secret must contain JSON with client_id and client_secret."
        ) from exc

    if not isinstance(payload, dict):
        raise StravaAuthError("The Bitwarden secret JSON must decode to an object.")

    credentials: dict[str, str] = {}
    for key in ("client_id", "client_secret", "refresh_token", "authorization_code"):
        value = payload.get(key)
        if value is not None:
            credentials[key] = str(value)

    missing = [key for key in ("client_id", "client_secret") if key not in credentials]
    if missing:
        raise StravaAuthError(
            "The Bitwarden secret JSON must include client_id and client_secret."
        )

    return credentials


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    scopes: str | list[str] | tuple[str, ...] | None = None,
    approval_prompt: str = DEFAULT_APPROVAL_PROMPT,
    state: str | None = None,
) -> str:
    query_params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": _scope_string(scopes),
        "approval_prompt": approval_prompt,
    }
    if state:
        query_params["state"] = state

    return f"{STRAVA_AUTHORIZE_URL}?{urllib.parse.urlencode(query_params)}"


def _post_token_exchange(form_fields: dict[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode(form_fields).encode("utf-8")
    request = urllib.request.Request(
        STRAVA_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise StravaAuthError(
            f"Strava token exchange failed with HTTP {exc.code}: {error_body}"
        ) from exc
    except urllib.error.URLError as exc:
        raise StravaAuthError(f"Unable to reach Strava token endpoint: {exc}") from exc

    try:
        payload = json.loads(response_body)
    except json.JSONDecodeError as exc:
        raise StravaAuthError("Strava token endpoint returned invalid JSON.") from exc

    if not isinstance(payload, dict):
        raise StravaAuthError("Strava token endpoint response must be a JSON object.")

    return payload


def exchange_initial_token(
    client_id: str,
    client_secret: str,
    authorization_code: str,
) -> dict[str, Any]:
    return _post_token_exchange(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": authorization_code,
            "grant_type": "authorization_code",
        }
    )


def refresh_access_token(
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> dict[str, Any]:
    return _post_token_exchange(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    )


def write_dlt_secrets(token_payload: dict[str, Any]) -> None:
    access_token = token_payload.get("access_token")
    refresh_token = token_payload.get("refresh_token")

    if not access_token:
        raise StravaAuthError("Strava token payload did not include an access_token.")

    SECRETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    lines = ["[sources.strava_source]", f'access_token = {json.dumps(str(access_token))}']

    if refresh_token:
        lines.append(f'refresh_token = {json.dumps(str(refresh_token))}')

    lines.append("")
    content = "\n".join(lines)

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=SECRETS_FILE.parent,
        delete=False,
    ) as handle:
        handle.write(content)
        temp_path = Path(handle.name)

    os.replace(temp_path, SECRETS_FILE)
    try:
        os.chmod(SECRETS_FILE, 0o600)
    except OSError:
        pass


class _OAuthCallbackServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], RequestHandlerClass: type[BaseHTTPRequestHandler]):
        super().__init__(server_address, RequestHandlerClass)
        self.expected_path = DEFAULT_CALLBACK_PATH
        self.expected_state: str | None = None
        self.callback_event = threading.Event()
        self.callback_payload: dict[str, str] | None = None
        self.callback_error: str | None = None


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != self.server.expected_path:
            self.send_error(404, "Not Found")
            return

        query_params = urllib.parse.parse_qs(parsed.query)
        payload = {key: values[0] for key, values in query_params.items() if values}
        code = payload.get("code")
        error = payload.get("error")
        state = payload.get("state")

        if self.server.expected_state and state != self.server.expected_state:
            self.server.callback_error = "OAuth state mismatch."
        elif error:
            self.server.callback_error = error
        elif not code:
            self.server.callback_error = "Missing authorization code in callback."
        else:
            self.server.callback_payload = payload

        self.server.callback_event.set()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        message = (
            "<html><body><h1>Strava authorization complete</h1>"
            "<p>You can close this window and return to the terminal.</p></body></html>"
        )
        self.wfile.write(message.encode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


def obtain_authorization_code_via_browser(
    client_id: str,
    scopes: str | list[str] | tuple[str, ...] | None = None,
    approval_prompt: str = DEFAULT_APPROVAL_PROMPT,
    callback_host: str = DEFAULT_CALLBACK_HOST,
    callback_port: int = DEFAULT_CALLBACK_PORT,
    callback_path: str = DEFAULT_CALLBACK_PATH,
    timeout_seconds: float = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
    browser_open: Callable[[str], bool] = webbrowser.open,
) -> str:
    state = secrets.token_urlsafe(16)
    server = _OAuthCallbackServer((callback_host, callback_port), _OAuthCallbackHandler)
    server.expected_path = callback_path
    server.expected_state = state
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    thread.start()

    host, port = server.server_address[:2]
    redirect_uri = f"http://{host}:{port}{callback_path}"
    authorization_url = build_authorization_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        scopes=scopes,
        approval_prompt=approval_prompt,
        state=state,
    )

    print(f"Local Strava OAuth callback: {redirect_uri}")
    print("Opening Strava authorization URL in your browser:")
    print(authorization_url)

    opened = browser_open(authorization_url)
    if not opened:
        print("Browser launch was not confirmed. Open the URL above manually.")

    try:
        if not server.callback_event.wait(timeout_seconds):
            raise StravaAuthError(
                f"Timed out waiting {timeout_seconds} seconds for the Strava callback."
            )

        if server.callback_error:
            raise StravaAuthError(f"Strava authorization failed: {server.callback_error}")

        if not server.callback_payload or "code" not in server.callback_payload:
            raise StravaAuthError("Strava callback did not include an authorization code.")

        return server.callback_payload["code"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def refresh_strava_secrets() -> dict[str, Any]:
    secret_id = _env_value(DEFAULT_SECRET_ID_ENV) or DEFAULT_SECRET_ID

    credentials = load_bitwarden_strava_credentials(secret_id)

    refresh_token = _env_value(DEFAULT_REFRESH_TOKEN_ENV) or credentials.get("refresh_token")
    authorization_code = _env_value(DEFAULT_AUTH_CODE_ENV) or credentials.get(
        "authorization_code"
    )

    if refresh_token:
        token_payload = refresh_access_token(
            credentials["client_id"],
            credentials["client_secret"],
            refresh_token,
        )
    else:
        if not authorization_code:
            approval_prompt = _env_value(DEFAULT_APPROVAL_PROMPT_ENV) or DEFAULT_APPROVAL_PROMPT
            callback_host = _env_value(DEFAULT_CALLBACK_HOST_ENV) or DEFAULT_CALLBACK_HOST
            callback_port = _env_int(DEFAULT_CALLBACK_PORT_ENV, DEFAULT_CALLBACK_PORT)
            callback_path = _env_value(DEFAULT_CALLBACK_PATH_ENV) or DEFAULT_CALLBACK_PATH
            timeout_seconds = _env_float(
                DEFAULT_CALLBACK_TIMEOUT_ENV, DEFAULT_CALLBACK_TIMEOUT_SECONDS
            )
            scopes = _env_value(DEFAULT_SCOPES_ENV)
            authorization_code = obtain_authorization_code_via_browser(
                client_id=credentials["client_id"],
                scopes=scopes,
                approval_prompt=approval_prompt,
                callback_host=callback_host,
                callback_port=callback_port,
                callback_path=callback_path,
                timeout_seconds=timeout_seconds,
            )

        token_payload = exchange_initial_token(
            credentials["client_id"],
            credentials["client_secret"],
            authorization_code,
        )

    write_dlt_secrets(token_payload)
    return token_payload
