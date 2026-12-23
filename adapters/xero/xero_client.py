"""Xero Accounting API client with thread-safe OAuth 2.0 token refresh."""

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).parent
ENV_PATH = BASE_DIR / ".env"
TOKENS_PATH = BASE_DIR / "xero_tokens.json"
API_BASE = "https://api.xero.com/api.xro/2.0"


def _load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if not ENV_PATH.exists():
        return env
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


class XeroClient:
    """Thread-safe Xero API client with automatic OAuth 2.0 token refresh."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        env = _load_env()
        self.client_id = env.get("XERO_CLIENT_ID") or os.getenv("XERO_CLIENT_ID", "")
        self.client_secret = env.get("XERO_CLIENT_SECRET") or os.getenv("XERO_CLIENT_SECRET", "")
        if TOKENS_PATH.exists():
            self._tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
        elif os.getenv("XERO_REFRESH_TOKEN"):
            self._tokens = {
                "refresh_token": os.environ["XERO_REFRESH_TOKEN"],
                "tenant_id": os.getenv("XERO_TENANT_ID", "629c7d71-1ee4-4566-b0bf-56db65f90f30"),
                "access_token": "",
                "expires_at": 0,
            }
        else:
            raise RuntimeError("xero_tokens.json not found and XERO_REFRESH_TOKEN is not set.")

    @property
    def tenant_id(self) -> str:
        return self._tokens["tenant_id"]

    def _refresh_tokens(self) -> None:
        refresh_token = self._tokens.get("refresh_token")
        if not refresh_token:
            raise RuntimeError("No refresh_token available. Re-run oauth_setup.py.")
        creds = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        data = urllib.parse.urlencode(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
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
        with urllib.request.urlopen(req, timeout=20) as resp:
            new_tokens = json.loads(resp.read().decode())
        self._tokens["access_token"] = new_tokens["access_token"]
        if "refresh_token" in new_tokens:
            self._tokens["refresh_token"] = new_tokens["refresh_token"]
        self._tokens["expires_in"] = new_tokens.get("expires_in", 1800)
        self._tokens["refreshed_at"] = int(time.time())
        TOKENS_PATH.write_text(json.dumps(self._tokens, indent=2), encoding="utf-8")

    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{API_BASE}{path}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url = f"{url}?{urllib.parse.urlencode(clean)}"

        for attempt in range(2):
            with self._lock:
                token = self._tokens["access_token"]
                tenant_id = self._tokens["tenant_id"]

            headers = {
                "Authorization": f"Bearer {token}",
                "Xero-tenant-id": tenant_id,
                "Accept": "application/json",
            }
            data = None
            if body is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps(body).encode("utf-8")

            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 0:
                    with self._lock:
                        self._refresh_tokens()
                    continue
                raise

    def request_pdf(self, path: str) -> bytes:
        url = f"{API_BASE}{path}"
        for attempt in range(2):
            with self._lock:
                token = self._tokens["access_token"]
                tenant_id = self._tokens["tenant_id"]
            headers = {
                "Authorization": f"Bearer {token}",
                "Xero-tenant-id": tenant_id,
                "Accept": "application/pdf",
            }
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    return resp.read()
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 0:
                    with self._lock:
                        self._refresh_tokens()
                    continue
                raise
        raise RuntimeError("Failed to fetch PDF from Xero")
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 0:
                    with self._lock:
                        self._refresh_tokens()
                    continue
                err_body = e.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"Xero API {e.code}: {err_body}") from e

        raise RuntimeError("Xero API request failed after token refresh.")
