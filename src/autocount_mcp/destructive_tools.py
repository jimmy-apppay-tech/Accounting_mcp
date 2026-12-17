"""Phase 3 Destructive (Void) MCPServer with 5 guarded cancel tools."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .adapters.autocount_cloud import (
    PURCHASE_VIEW_ENDPOINTS,
    SALES_VIEW_ENDPOINTS,
    STOCK_ENDPOINTS,
)
from .adapters.base import AccountingAdapter
from .safety import WriteGuard
from .write_tools import _execute_guarded_write


async def _run_void_guard(
    adapter: AccountingAdapter,
    *,
    base_path: str,
    doc_no: str,
    reason: str,
    check_knockoff: bool,
) -> str:
    clean = (reason or "").strip()
    if not clean:
        raise ValueError("A void reason is mandatory.")
    if len(clean) > 300:
        raise ValueError("Void reason cannot exceed 300 characters.")
    if hasattr(adapter, "check_void_allowed"):
        ko_path = f"{base_path}/knockoffdetails" if check_knockoff else None
        await adapter.check_void_allowed(base_path, doc_no, knockoff_path=ko_path)
    return clean


def create_destructive_mcp_server(
    adapter: AccountingAdapter, guard: WriteGuard
) -> MCPServer:
    """Create and register the 5 Phase 3 Destructive (Void) tools on MCPServer."""
    mcp = MCPServer(
        "autocount-destructive",
        instructions=(
            "AutoCount Cloud Accounting Destructive (Void) MCP Server (Phase 3). "
            "All void tools require a reason (max 300 chars), default to dry_run=True, "
            "and block voiding already-cancelled, e-invoiced, or settled documents."
        ),
    )

    @mcp.tool()
    async def stock_cancel_document(
        type: Literal["adjustment", "transfer"],
        doc_no: str,
        reason: str,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Void a stock adjustment or transfer (record kept; reason required)."""
        base_path = STOCK_ENDPOINTS.get(type)
        if not base_path:
            raise ValueError(f"Unsupported stock type '{type}'.")
        clean_reason = reason
        if dry_run:
            clean_reason = await _run_void_guard(
                adapter,
                base_path=base_path,
                doc_no=doc_no,
                reason=reason,
                check_knockoff=False,
            )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="stock_cancel_document",
            payload={"type": type, "doc_no": doc_no, "reason": clean_reason},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.cancel_stock_document(type, doc_no, clean_reason),
        )

    @mcp.tool()
    async def sales_cancel_document(
        type: Literal["quotation", "invoice", "credit_note"],
        doc_no: str,
        reason: str,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Void a quotation, invoice, or credit note (blocked if paid or e-invoiced)."""
        base_path = SALES_VIEW_ENDPOINTS.get(type)
        if not base_path:
            raise ValueError(f"Unsupported sales type '{type}'.")
        clean_reason = reason
        if dry_run:
            clean_reason = await _run_void_guard(
                adapter,
                base_path=base_path,
                doc_no=doc_no,
                reason=reason,
                check_knockoff=(type != "quotation"),
            )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="sales_cancel_document",
            payload={"type": type, "doc_no": doc_no, "reason": clean_reason},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.cancel_sales_document(type, doc_no, clean_reason),
        )

    @mcp.tool()
    async def purchase_cancel_document(
        type: Literal["order", "invoice", "return"],
        doc_no: str,
        reason: str,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Void a purchase order, invoice, or return (blocked if settled)."""
        base_path = PURCHASE_VIEW_ENDPOINTS.get(type)
        if not base_path:
            raise ValueError(f"Unsupported purchase type '{type}'.")
        clean_reason = reason
        if dry_run:
            clean_reason = await _run_void_guard(
                adapter,
                base_path=base_path,
                doc_no=doc_no,
                reason=reason,
                check_knockoff=(type != "order"),
            )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="purchase_cancel_document",
            payload={"type": type, "doc_no": doc_no, "reason": clean_reason},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.cancel_purchase_document(type, doc_no, clean_reason),
        )

    @mcp.tool()
    async def payment_cancel_voucher(
        doc_no: str,
        reason: str,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Void a payment or receipt voucher (blocked if knocked off)."""
        clean_reason = reason
        if dry_run:
            clean_reason = await _run_void_guard(
                adapter,
                base_path="/payment",
                doc_no=doc_no,
                reason=reason,
                check_knockoff=True,
            )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="payment_cancel_voucher",
            payload={"doc_no": doc_no, "reason": clean_reason},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.cancel_payment_voucher(doc_no, clean_reason),
        )

    @mcp.tool()
    async def ledger_cancel_journal_entry(
        doc_no: str,
        reason: str,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Void a journal entry (blocked if knocked off)."""
        clean_reason = reason
        if dry_run:
            clean_reason = await _run_void_guard(
                adapter,
                base_path="/journalentry",
                doc_no=doc_no,
                reason=reason,
                check_knockoff=True,
            )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="ledger_cancel_journal_entry",
            payload={"doc_no": doc_no, "reason": clean_reason},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.cancel_journal_entry(doc_no, clean_reason),
        )

    return mcp
