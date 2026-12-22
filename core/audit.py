"""Built-in JSONL audit trail for MCP tool calls."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_DEFAULT_AUDIT_PATH = Path(__file__).resolve().parents[1] / "audit_log.jsonl"
_SENSITIVE_KEYS = frozenset({
    "password",
    "token",
    "secret",
    "authorization",
    "approval_token",
    "api_key",
    "access_token",
    "refresh_token",
    "client_secret",
})


def get_audit_log_path() -> Path:
    """Return the configured JSONL audit log path."""
    env_path = os.getenv("AUDIT_LOG_PATH")
    return Path(env_path) if env_path else _DEFAULT_AUDIT_PATH


def redact_args(value: Any) -> Any:
    """Recursively redact sensitive keys from tool arguments."""
    if isinstance(value, dict):
        return {
            k: ("***REDACTED***" if k.lower() in _SENSITIVE_KEYS else redact_args(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_args(item) for item in value]
    return value


def log_tool_call(
    *,
    company_id: str | None,
    tool_name: str,
    args: dict[str, Any] | None,
    outcome: str,
    flagged: bool = False,
    error: str | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Append a structured audit record to the JSONL audit log."""
    entry: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "company_id": company_id or "",
        "tool_name": tool_name,
        "args": redact_args(args or {}),
        "outcome": outcome,
        "flagged": flagged,
    }
    if error is not None:
        entry["error"] = error

    target = log_path or get_audit_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")
    return entry


def read_audit_log(
    *,
    limit: int = 50,
    company_id: str | None = None,
    tool_name: str | None = None,
    flagged_only: bool = False,
    log_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Read recent audit entries, optionally filtered, newest first."""
    target = log_path or get_audit_log_path()
    if not target.exists():
        return []

    records: list[dict[str, Any]] = []
    with target.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if company_id and rec.get("company_id") != company_id:
                continue
            if tool_name and rec.get("tool_name") != tool_name:
                continue
            if flagged_only and not rec.get("flagged"):
                continue
            records.append(rec)

    records.reverse()
    return records[: max(1, min(limit, 500))]
