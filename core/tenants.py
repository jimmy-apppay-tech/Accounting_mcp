"""Per-chat/user OAuth token and x-company-id tenant mapping store."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_DEFAULT_STORE_PATH = Path(__file__).resolve().parents[1] / "tenants.json"


def get_tenant_store_path() -> Path:
    env_path = os.getenv("TENANT_STORE_PATH")
    return Path(env_path) if env_path else _DEFAULT_STORE_PATH


def load_tenants(store_path: Path | None = None) -> dict[str, dict[str, Any]]:
    target = store_path or get_tenant_store_path()
    if not target.exists():
        return {}
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_tenant_mapping(
    chat_id: str,
    *,
    provider: str,
    company_id: str,
    tokens: dict[str, Any],
    store_path: Path | None = None,
) -> dict[str, Any]:
    target = store_path or get_tenant_store_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = load_tenants(target)
    record = {
        "chat_id": chat_id,
        "provider": provider,
        "company_id": company_id,
        "tokens": tokens,
    }
    data[chat_id] = record
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return record


def get_tenant_mapping(chat_id: str, store_path: Path | None = None) -> dict[str, Any] | None:
    return load_tenants(store_path).get(chat_id)
