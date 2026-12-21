"""Lightweight append-only JSONL audit logger with secret redaction."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SENSITIVE_KEYS = ("token", "key", "secret", "password", "authorization")


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if any(s in str(k).lower() for s in _SENSITIVE_KEYS) else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


class AuditLogger:
    """Append-only JSONL audit trail for MCP write, void, and approval actions."""

    def __init__(self, path: str | Path = "audit_log.jsonl") -> None:
        self._path = Path(path)

    def record(
        self,
        *,
        tool_name: str,
        mode: str,
        outcome: str,
        doc_no: str | None = None,
        draft_id: str | None = None,
        actor: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool_name": tool_name,
            "mode": mode,
            "outcome": outcome,
        }
        if doc_no:
            entry["doc_no"] = doc_no
        if draft_id:
            entry["draft_id"] = draft_id
        if actor:
            entry["actor"] = actor
        if details:
            entry["details"] = _redact(details)

        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
        return entry

    def query(
        self,
        *,
        limit: int = 20,
        since: str | None = None,
        tool_name: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        clamped = max(1, min(limit, 100))
        rows: list[dict[str, Any]] = []
        with self._path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if since and str(item.get("timestamp", "")) < since:
                    continue
                if tool_name and item.get("tool_name") != tool_name:
                    continue
                rows.append(item)
        return list(reversed(rows[-clamped:]))
