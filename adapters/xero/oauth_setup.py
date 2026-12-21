"""Local OAuth 2.0 helper for Xero Accounting API (zero external dependencies)."""

import base64
import http.server
import json
import os
import secrets
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ENV_PATH = Path(__file__).parent / ".env"
TOKENS_PATH = Path(__file__).parent / "xero_tokens.json"

SCOPES = (
    "offline_access "
    "accounting.settings accounting.contacts "
    "accounting.invoices accounting.payments "
    "accounting.banktransactions accounting.manualjournals "
    "accounting.reports.aged.read"
)


def load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str) -> dict:
    creds = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    data = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
    ).encode()
    req = urllib.request.Request(
        "https://identity.xero.com/connect/token",
        data=data,
        headers={
            "Authorization": f"Basic {creds}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def get_connections(access_token: str) -> list[dict]:
    req = urllib.request.Request(
        "https://api.xero.com/connections",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def get_organisation(access_token: str, tenant_id: str) -> dict:
    req = urllib.request.Request(
        "https://api.xero.com/api.xro/2.0/Organisation",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Xero-tenant-id": tenant_id,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def main() -> None:
    env = load_env(ENV_PATH)
    client_id = env.get("XERO_CLIENT_ID") or os.getenv("XERO_CLIENT_ID", "")
    client_secret = env.get("XERO_CLIENT_SECRET") or os.getenv("XERO_CLIENT_SECRET", "")
    redirect_uri = env.get("XERO_REDIRECT_URI", "http://localhost:3000/callback")

    if not client_id or not client_secret:
        print("Error: Please fill XERO_CLIENT_ID and XERO_CLIENT_SECRET in .env first.")
        return

    state = secrets.token_urlsafe(16)
    auth_params = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
    )
    auth_url = f"https://login.xero.com/identity/connect/authorize?{auth_params}"

    result: dict[str, str] = {}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            if "error" in qs:
                result["error"] = qs["error"][0]
                self.send_response(400)
                self.end_headers()
                self.wfile.write(f"OAuth error: {result['error']}".encode())
                return
            result["code"] = qs.get("code", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Xero connected! You can close this tab and return to the terminal.</h2>")

        def log_message(self, format: str, *args) -> None:
            pass

    parsed_redirect = urllib.parse.urlparse(redirect_uri)
    port = parsed_redirect.port or 3000
    server = http.server.HTTPServer(("localhost", port), CallbackHandler)

    print(f"Opening Xero login in your browser (listening on http://localhost:{port}/callback)...")
    webbrowser.open(auth_url)

    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()

    if "error" in result:
        print(f"Authorization failed: {result['error']}")
        return

    tokens = exchange_code(client_id, client_secret, redirect_uri, result["code"])
    connections = get_connections(tokens["access_token"])
    if not connections:
        print("No Xero organisations connected.")
        return

    tenant = connections[0]
    payload = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token"),
        "expires_in": tokens.get("expires_in"),
        "tenant_id": tenant["tenantId"],
        "tenant_name": tenant.get("tenantName"),
        "connections": connections,
    }
    TOKENS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved tokens to {TOKENS_PATH}")
    print(f"Connected tenant: {tenant.get('tenantName')} ({tenant['tenantId']})")

    org = get_organisation(tokens["access_token"], tenant["tenantId"])
    org_name = org.get("Organisations", [{}])[0].get("Name", "Unknown")
    print(f"Verified GET /Organisation -> {org_name}")


if __name__ == "__main__":
    main()
