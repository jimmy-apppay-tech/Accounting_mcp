"""Phase 2 write safety engine: e-Invoice guard, dry-run tokens, idempotency."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from typing import Any

EINVOICE_SUBMIT_FLAGS = frozenset(
    {
        "submitEInvoice",
        "submitConsolidatedEInvoice",
        "submitSGEInvoice",
        "submitSGPeppol",
    }
)
HIDDEN_WRITE_FIELDS = frozenset({"saveApprove"})
DEFAULT_TOKEN_TTL_SECONDS = 900


def sanitize_write_payload(obj: Any) -> Any:
    """Force e-invoice submit flags to False and strip hidden fields like saveApprove."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if k in HIDDEN_WRITE_FIELDS:
                continue
            if k in EINVOICE_SUBMIT_FLAGS:
                cleaned[k] = False
            else:
                cleaned[k] = sanitize_write_payload(v)
        return cleaned
    if isinstance(obj, list):
        return [sanitize_write_payload(item) for item in obj]
    return obj


def validate_journal_balanced(lines: list[dict[str, Any]]) -> None:
    """Ensure journal entry debits equal credits before dispatch."""
    total_dr = 0.0
    total_cr = 0.0
    for line in lines:
        dr = line.get("dr", line.get("debit", 0)) or 0
        cr = line.get("cr", line.get("credit", 0)) or 0
        total_dr += float(dr)
        total_cr += float(cr)
    if round(total_dr, 2) != round(total_cr, 2):
        raise ValueError(
            f"Journal entry is unbalanced: total DR ({total_dr:.2f}) != total CR ({total_cr:.2f})."
        )


def _canonical_hash(tool_name: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(
        {"tool": tool_name, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class WriteGuard:
    """Manages payload-bound confirmation tokens and operation_id idempotency."""

    def __init__(
        self,
        *,
        secret_key: str,
        ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
        force_draft_only: bool = False,
    ) -> None:
        self._secret = secret_key.encode("utf-8")
        self._ttl = ttl_seconds
        self.force_draft_only = force_draft_only
        self._operations: dict[str, dict[str, Any]] = {}
        self._consumed_tokens: set[str] = set()
        self._drafts: dict[str, dict[str, Any]] = {}

    def _sign(self, operation_id: str, payload_hash: str, expires_at: int) -> str:
        msg = f"{operation_id}:{payload_hash}:{expires_at}".encode("utf-8")
        sig = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        return f"v1.{expires_at}.{sig}"

    def issue_dry_run(
        self,
        *,
        operation_id: str,
        tool_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        clean = sanitize_write_payload(payload)
        payload_hash = _canonical_hash(tool_name, clean)
        expires_at = int(time.time()) + self._ttl
        token = self._sign(operation_id, payload_hash, expires_at)
        draft_id = secrets.token_hex(6)
        self._drafts[draft_id] = {
            "draft_id": draft_id,
            "operation_id": operation_id,
            "tool_name": tool_name,
            "payload": clean,
            "confirmation_token": token,
            "expires_at": expires_at,
        }
        return {
            "status": "DRY_RUN",
            "draft_id": draft_id,
            "operation_id": operation_id,
            "tool": tool_name,
            "preview": clean,
            "confirmation_token": token,
            "expires_in_seconds": self._ttl,
            "message": (
                "Dry-run preview generated. Present the summary to the user "
                "with Approve/Cancel buttons using draft_id."
            ),
        }

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self._drafts.get(draft_id)
        if not draft:
            raise ValueError(f"Draft '{draft_id}' not found or already processed.")
        if int(time.time()) > draft["expires_at"]:
            self._drafts.pop(draft_id, None)
            raise ValueError(f"Draft '{draft_id}' has expired.")
        return draft

    def pop_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        self._drafts.pop(draft_id, None)
        return draft

    def cancel_draft(self, draft_id: str) -> bool:
        return self._drafts.pop(draft_id, None) is not None

    def check_and_begin(
        self,
        *,
        operation_id: str,
        tool_name: str,
        payload: dict[str, Any],
        confirmation_token: str | None,
    ) -> dict[str, Any] | None:
        """Validate token & idempotency. Returns cached result if already succeeded, else None."""
        if not operation_id or not operation_id.strip():
            raise ValueError("operation_id is required for all write operations.")

        existing = self._operations.get(operation_id)
        if existing:
            state = existing["state"]
            if state == "SUCCEEDED":
                return {**existing["result"], "idempotent_replay": True}
            if state == "IN_FLIGHT":
                raise RuntimeError(
                    f"Operation '{operation_id}' is currently IN_FLIGHT."
                )
            if state == "UNKNOWN":
                raise RuntimeError(
                    f"Operation '{operation_id}' has UNKNOWN outcome; reconcile before retrying."
                )

        if not confirmation_token:
            raise ValueError(
                "confirmation_token is required when dry_run=False. "
                "Call with dry_run=True first to obtain a preview and confirmation_token."
            )

        if confirmation_token in self._consumed_tokens:
            raise ValueError("confirmation_token has already been used (single-use).")

        parts = confirmation_token.split(".")
        if len(parts) != 3 or parts[0] != "v1":
            raise ValueError("Invalid confirmation_token format.")

        try:
            expires_at = int(parts[1])
        except ValueError as exc:
            raise ValueError("Invalid confirmation_token expiry.") from exc

        if int(time.time()) > expires_at:
            raise ValueError("confirmation_token has expired. Run dry_run=True again.")

        clean = sanitize_write_payload(payload)
        payload_hash = _canonical_hash(tool_name, clean)
        expected = self._sign(operation_id, payload_hash, expires_at)
        if not hmac.compare_digest(confirmation_token, expected):
            raise ValueError(
                "confirmation_token does not match this operation_id/payload."
            )

        self._consumed_tokens.add(confirmation_token)
        self._operations[operation_id] = {"state": "IN_FLIGHT"}
        return None

    def record_success(self, operation_id: str, result: dict[str, Any]) -> None:
        self._operations[operation_id] = {"state": "SUCCEEDED", "result": result}

    def record_unknown(self, operation_id: str, reason: str) -> None:
        self._operations[operation_id] = {"state": "UNKNOWN", "reason": reason}

    def record_failure(self, operation_id: str) -> None:
        self._operations.pop(operation_id, None)
