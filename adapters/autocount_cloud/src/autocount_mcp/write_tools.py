"""Phase 2 Write-only MCPServer with 18 guarded write tools."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer

from .adapters.autocount_cloud import AutoCountAPIError
from .adapters.base import AccountingAdapter
from .safety import WriteGuard
from .swagger_validator import SwaggerValidator

_SWAGGER = SwaggerValidator()

_DOC_PATH_MAP: dict[tuple[str, str], str] = {
    ("sales_create_document", "quotation"): "/quotation",
    ("sales_create_document", "invoice"): "/invoice",
    ("sales_create_document", "credit_note"): "/creditnote",
    ("purchase_create_document", "order"): "/purchaseorder",
    ("purchase_create_document", "invoice"): "/purchaseinvoice",
    ("purchase_create_document", "return"): "/purchasereturn",
    ("stock_create_document", "adjustment"): "/stockadjustment",
    ("stock_create_document", "transfer"): "/stocktransfer",
}
_SIMPLE_PATH_MAP: dict[str, str] = {
    "contact_save_customer": "/debtor",
    "contact_save_supplier": "/creditor",
    "payment_create_voucher": "/payment",
    "ledger_create_journal_entry": "/journalentry",
    "ledger_create_settlement": "/knockoffentry",
}


async def _execute_guarded_write(
    guard: WriteGuard,
    *,
    operation_id: str,
    tool_name: str,
    payload: dict[str, Any],
    dry_run: bool,
    confirmation_token: str | None,
    fn: Callable[[], Awaitable[dict[str, Any]]],
    from_approve_endpoint: bool = False,
) -> dict[str, Any]:
    if getattr(guard, "force_draft_only", False) and not from_approve_endpoint:
        dry_run = True
    if dry_run:
        if payload.get("action", "create") == "create":
            sw_path = _DOC_PATH_MAP.get((tool_name, str(payload.get("type") or ""))) or _SIMPLE_PATH_MAP.get(tool_name)
            if sw_path:
                await _SWAGGER.ensure_loaded()
                sw_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
                sw_missing = _SWAGGER.validate_post(sw_path, sw_payload)
                if sw_missing:
                    return {
                        "status": "MISSING_FIELDS",
                        "tool": tool_name,
                        "missing_fields": sw_missing,
                        "message": "Ask the user for the missing required fields: " + ", ".join(sw_missing),
                    }
        return guard.issue_dry_run(
            operation_id=operation_id, tool_name=tool_name, payload=payload
        )

    cached = guard.check_and_begin(
        operation_id=operation_id,
        tool_name=tool_name,
        payload=payload,
        confirmation_token=confirmation_token,
    )
    if cached is not None:
        return cached

    try:
        result = await fn()
    except (AutoCountAPIError, ValueError) as exc:
        guard.record_failure(operation_id)
        raise exc
    except (httpx.TimeoutException, httpx.NetworkError) as exc:
        guard.record_unknown(operation_id, str(exc))
        return {
            "status": "UNKNOWN",
            "operation_id": operation_id,
            "error": str(exc),
            "message": "Network/timeout error during write. Reconcile in AutoCount before retrying.",
        }
    except Exception as exc:
        guard.record_unknown(operation_id, str(exc))
        raise

    guard.record_success(operation_id, result)
    return {**result, "operation_id": operation_id}


def create_write_mcp_server(
    adapter: AccountingAdapter, guard: WriteGuard
) -> MCPServer:
    """Create and register the 18 Phase 2 write tools on MCPServer."""
    mcp = MCPServer(
        "autocount-write",
        instructions=(
            "AutoCount Cloud Accounting Write MCP Server (Phase 2). "
            "Every write tool defaults to dry_run=True to return a preview and "
            "payload-bound confirmation_token. Only execute with dry_run=False "
            "after explicit human approval. e-Invoice submission is disabled."
        ),
    )

    @mcp.tool()
    async def setup_save_tax_entity(
        action: Literal["create", "edit"],
        payload: dict[str, Any],
        operation_id: str,
        tax_entity_id: int | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a tax entity (dry_run=True first for confirmation_token)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="setup_save_tax_entity",
            payload={"action": action, "tax_entity_id": tax_entity_id, "payload": payload},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.save_tax_entity(
                action, payload, tax_entity_id=tax_entity_id
            ),
        )

    @mcp.tool()
    async def contact_save_customer(
        action: Literal["create", "edit"],
        payload: dict[str, Any],
        operation_id: str,
        code: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a customer (AutoCount debtor). Required payload keys: companyName, creditTerm (valid AutoCount term like 'C.O.D.'), currencyCode ('MYR'). On create, omit accNo so the server auto-generates the next unused code."""
        resolved_payload = (
            adapter._normalize_party_payload(payload)
            if hasattr(adapter, "_normalize_party_payload")
            else dict(payload)
        )
        if action == "create" and dry_run and not resolved_payload.get("companyName"):
            return {
                "status": "MISSING_FIELDS",
                "tool": "contact_save_customer",
                "missing_fields": ["companyName"],
                "message": "Ask the user for the missing required fields before creating the customer: companyName",
            }
        if action == "create" and dry_run and hasattr(adapter, "_resolve_new_party_code"):
            resolved_payload["accNo"] = await adapter._resolve_new_party_code(
                "/debtor/listing", "300", resolved_payload.get("accNo")
            )
            resolved_payload.setdefault("parentAccNo", "300-0000")
            resolved_payload.setdefault("currencyCode", "MYR")
            resolved_payload.setdefault("creditTerm", "C.O.D.")
            resolved_payload.setdefault("isActive", True)
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="contact_save_customer",
            payload={"action": action, "code": code, "payload": resolved_payload},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.save_customer(action, resolved_payload, code=code),
        )

    @mcp.tool()
    async def contact_save_supplier(
        action: Literal["create", "edit"],
        payload: dict[str, Any],
        operation_id: str,
        code: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a supplier (AutoCount creditor). Required payload keys: companyName, creditTerm, currencyCode. Optional: accNo, isActive, address, phone1, emailAddress."""
        resolved_payload = (
            adapter._normalize_party_payload(payload)
            if hasattr(adapter, "_normalize_party_payload")
            else dict(payload)
        )
        if action == "create" and dry_run and not resolved_payload.get("companyName"):
            return {
                "status": "MISSING_FIELDS",
                "tool": "contact_save_supplier",
                "missing_fields": ["companyName"],
                "message": "Ask the user for the missing required fields before creating the supplier: companyName",
            }
        if action == "create" and dry_run and hasattr(adapter, "_resolve_new_party_code"):
            resolved_payload["accNo"] = await adapter._resolve_new_party_code(
                "/creditor/listing", "400", resolved_payload.get("accNo")
            )
            resolved_payload.setdefault("parentAccNo", "400-0000")
            resolved_payload.setdefault("currencyCode", "MYR")
            resolved_payload.setdefault("creditTerm", "C.O.D.")
            resolved_payload.setdefault("isActive", True)
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="contact_save_supplier",
            payload={"action": action, "code": code, "payload": resolved_payload},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.save_supplier(action, resolved_payload, code=code),
        )

    @mcp.tool()
    async def stock_save_product(
        action: Literal["create", "edit"],
        payload: dict[str, Any],
        operation_id: str,
        code: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a product. Payload format: {'product': {'productCode': '...' (omit to auto-generate), 'productName': '...', 'productType': 'I' (or 'S'/'N'), 'status': 'A', 'unit': 'UNIT', 'price': 50.0, 'productCategoryName': optional}}."""
        resolved_payload = dict(payload)
        if action == "create" and dry_run and hasattr(adapter, "_normalize_product_payload"):
            resolved_payload = adapter._normalize_product_payload(resolved_payload)
            if hasattr(adapter, "_resolve_new_product_code"):
                resolved_payload["product"]["productCode"] = (
                    await adapter._resolve_new_product_code(
                        resolved_payload["product"].get("productCode")
                    )
                )
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="stock_save_product",
            payload={"action": action, "code": code, "payload": resolved_payload},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.save_product(action, resolved_payload, code=code),
        )

    @mcp.tool()
    async def stock_create_document(
        type: Literal["adjustment", "transfer"],
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        operation_id: str,
        auto_fill: dict[str, Any] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a stock adjustment or transfer. Auto-fills stockCode, location, and docDate."""
        resolved_header = header
        resolved_lines = lines
        if dry_run and hasattr(adapter, "prepare_stock_document"):
            resolved_header, resolved_lines, missing = await adapter.prepare_stock_document(
                type, header, lines
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "tool": "stock_create_document",
                    "missing_fields": missing,
                    "partial_header": resolved_header,
                    "partial_lines": resolved_lines,
                    "message": (
                        "Ask the user for the missing required fields before creating the stock document: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="stock_create_document",
            payload={
                "type": type,
                "header": resolved_header,
                "lines": resolved_lines,
                "auto_fill": auto_fill,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_stock_document(
                type, resolved_header, resolved_lines, auto_fill=auto_fill
            ),
        )

    @mcp.tool()
    async def stock_edit_document(
        type: Literal["adjustment", "transfer"],
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a stock adjustment or transfer (read-modify-write)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="stock_edit_document",
            payload={
                "type": type,
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_stock_document(
                type, doc_no, header_changes=header_changes, lines=lines
            ),
        )

    @mcp.tool()
    async def sales_create_document(
        type: Literal["quotation", "invoice", "credit_note"],
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        operation_id: str,
        auto_fill: dict[str, Any] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a quotation, invoice, or credit note (e-Invoice submit flags forced False). Auto-fills customer, default location, and sales account."""
        resolved_header = dict(header)
        resolved_lines = list(lines)
        if dry_run and hasattr(adapter, "prepare_sales_document"):
            resolved_header, resolved_lines, missing = await adapter.prepare_sales_document(
                type, resolved_header, resolved_lines
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "missing_fields": missing,
                    "message": (
                        "Cannot prepare draft yet. Please ask the user for: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="sales_create_document",
            payload={
                "type": type,
                "header": resolved_header,
                "lines": resolved_lines,
                "auto_fill": auto_fill,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_sales_document(
                type, resolved_header, resolved_lines, auto_fill=auto_fill
            ),
        )

    @mcp.tool()
    async def sales_edit_document(
        type: Literal["quotation", "invoice", "credit_note"],
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a quotation, invoice, or credit note (read-modify-write)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="sales_edit_document",
            payload={
                "type": type,
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_sales_document(
                type, doc_no, header_changes=header_changes, lines=lines
            ),
        )

    @mcp.tool()
    async def sales_set_quotation_status(
        doc_no: str,
        document_status: int,
        operation_id: str,
        lost_reason: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Update a quotation's status."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="sales_set_quotation_status",
            payload={
                "doc_no": doc_no,
                "document_status": document_status,
                "lost_reason": lost_reason,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.set_quotation_status(
                doc_no, document_status, lost_reason=lost_reason
            ),
        )

    @mcp.tool()
    async def purchase_create_document(
        type: Literal["order", "invoice", "return"],
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        operation_id: str,
        auto_fill: dict[str, Any] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a purchase order, invoice, or return. Auto-fills creditorName, creditTerm, purchaseLocation, and line defaults from AutoCount."""
        resolved_header = header
        resolved_lines = lines
        if dry_run and hasattr(adapter, "prepare_purchase_document"):
            resolved_header, resolved_lines, missing = await adapter.prepare_purchase_document(
                type, header, lines
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "tool": "purchase_create_document",
                    "missing_fields": missing,
                    "partial_header": resolved_header,
                    "partial_lines": resolved_lines,
                    "message": (
                        "Ask the user for the missing required fields before creating the document: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="purchase_create_document",
            payload={
                "type": type,
                "header": resolved_header,
                "lines": resolved_lines,
                "auto_fill": auto_fill,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_purchase_document(
                type, resolved_header, resolved_lines, auto_fill=auto_fill
            ),
        )

    @mcp.tool()
    async def purchase_edit_document(
        type: Literal["order", "invoice", "return"],
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a purchase order, invoice, or return (read-modify-write)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="purchase_edit_document",
            payload={
                "type": type,
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_purchase_document(
                type, doc_no, header_changes=header_changes, lines=lines
            ),
        )

    @mcp.tool()
    async def purchase_set_order_status(
        doc_no: str,
        document_status: int,
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Update a purchase order's status."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="purchase_set_order_status",
            payload={"doc_no": doc_no, "document_status": document_status},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.set_purchase_order_status(doc_no, document_status),
        )

    @mcp.tool()
    async def payment_create_voucher(
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        payment_details: list[dict[str, Any]],
        operation_id: str,
        auto_fill: dict[str, Any] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a payment or receipt voucher. Auto-fills docType ('OR'/'PV'), journalType ('CASH'/'BANK'), currencyCode ('MYR'), and paymentMethod."""
        resolved_header = header
        resolved_lines = lines
        resolved_pds = payment_details
        if dry_run and hasattr(adapter, "prepare_payment_voucher"):
            resolved_header, resolved_lines, resolved_pds, missing = (
                await adapter.prepare_payment_voucher(header, lines, payment_details)
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "tool": "payment_create_voucher",
                    "missing_fields": missing,
                    "partial_header": resolved_header,
                    "partial_lines": resolved_lines,
                    "partial_payment_details": resolved_pds,
                    "message": (
                        "Ask the user for the missing required fields before creating the voucher: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="payment_create_voucher",
            payload={
                "header": resolved_header,
                "lines": resolved_lines,
                "payment_details": resolved_pds,
                "auto_fill": auto_fill,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_payment_voucher(
                resolved_header, resolved_lines, resolved_pds, auto_fill=auto_fill
            ),
        )

    @mcp.tool()
    async def payment_edit_voucher(
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a payment or receipt voucher (read-modify-write)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="payment_edit_voucher",
            payload={
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
                "payment_details": payment_details,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_payment_voucher(
                doc_no,
                header_changes=header_changes,
                lines=lines,
                payment_details=payment_details,
            ),
        )

    @mcp.tool()
    async def ledger_create_journal_entry(
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        operation_id: str,
        auto_fill: dict[str, Any] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a journal entry (debits must equal credits). Auto-fills journalType, currencyCode, and docDate."""
        resolved_header = header
        resolved_lines = lines
        if dry_run and hasattr(adapter, "prepare_journal_entry"):
            resolved_header, resolved_lines, missing = await adapter.prepare_journal_entry(
                header, lines
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "tool": "ledger_create_journal_entry",
                    "missing_fields": missing,
                    "partial_header": resolved_header,
                    "partial_lines": resolved_lines,
                    "message": (
                        "Ask the user for the missing required fields before creating the journal entry: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="ledger_create_journal_entry",
            payload={"header": resolved_header, "lines": resolved_lines, "auto_fill": auto_fill},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_journal_entry(
                resolved_header, resolved_lines, auto_fill=auto_fill
            ),
        )

    @mcp.tool()
    async def ledger_edit_journal_entry(
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a journal entry (read-modify-write; debits must equal credits)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="ledger_edit_journal_entry",
            payload={
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_journal_entry(
                doc_no, header_changes=header_changes, lines=lines
            ),
        )

    @mcp.tool()
    async def ledger_create_settlement(
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        operation_id: str,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create a knock-off settlement entry. Auto-fills accNo, docType, and docDate."""
        resolved_header = header
        resolved_lines = lines
        if dry_run and hasattr(adapter, "prepare_settlement"):
            resolved_header, resolved_lines, missing = await adapter.prepare_settlement(
                header, lines
            )
            if missing:
                return {
                    "status": "MISSING_FIELDS",
                    "tool": "ledger_create_settlement",
                    "missing_fields": missing,
                    "partial_header": resolved_header,
                    "partial_lines": resolved_lines,
                    "message": (
                        "Ask the user for the missing required fields before creating the settlement: "
                        + ", ".join(missing)
                    ),
                }
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="ledger_create_settlement",
            payload={"header": resolved_header, "lines": resolved_lines},
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.create_settlement(resolved_header, resolved_lines),
        )

    @mcp.tool()
    async def ledger_edit_settlement(
        doc_no: str,
        operation_id: str,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Edit a knock-off settlement entry (read-modify-write)."""
        return await _execute_guarded_write(
            guard,
            operation_id=operation_id,
            tool_name="ledger_edit_settlement",
            payload={
                "doc_no": doc_no,
                "header_changes": header_changes,
                "lines": lines,
            },
            dry_run=dry_run,
            confirmation_token=confirmation_token,
            fn=lambda: adapter.edit_settlement(
                doc_no, header_changes=header_changes, lines=lines
            ),
        )

    return mcp


async def execute_draft(
    adapter: AccountingAdapter, guard: WriteGuard, draft_id: str
) -> dict[str, Any]:
    """Deterministically execute a stored dry-run draft without LLM involvement."""
    draft = guard.pop_draft(draft_id)
    tool_name = draft["tool_name"]
    p = draft["payload"]
    op_id = draft["operation_id"]
    token = draft["confirmation_token"]

    dispatch: dict[str, Callable[[], Awaitable[dict[str, Any]]]] = {
        "setup_save_tax_entity": lambda: adapter.save_tax_entity(
            p["action"], p["payload"], tax_entity_id=p.get("tax_entity_id")
        ),
        "contact_save_customer": lambda: adapter.save_customer(
            p["action"], p["payload"], code=p.get("code")
        ),
        "contact_save_supplier": lambda: adapter.save_supplier(
            p["action"], p["payload"], code=p.get("code")
        ),
        "stock_save_product": lambda: adapter.save_product(
            p["action"], p["payload"], code=p.get("code")
        ),
        "stock_create_document": lambda: adapter.create_stock_document(
            p["type"], p["header"], p["lines"], auto_fill=p.get("auto_fill")
        ),
        "stock_edit_document": lambda: adapter.edit_stock_document(
            p["type"],
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
        ),
        "sales_create_document": lambda: adapter.create_sales_document(
            p["type"], p["header"], p["lines"], auto_fill=p.get("auto_fill")
        ),
        "sales_edit_document": lambda: adapter.edit_sales_document(
            p["type"],
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
        ),
        "sales_set_quotation_status": lambda: adapter.set_quotation_status(
            p["doc_no"], p["document_status"], lost_reason=p.get("lost_reason")
        ),
        "purchase_create_document": lambda: adapter.create_purchase_document(
            p["type"], p["header"], p["lines"], auto_fill=p.get("auto_fill")
        ),
        "purchase_edit_document": lambda: adapter.edit_purchase_document(
            p["type"],
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
        ),
        "purchase_set_order_status": lambda: adapter.set_purchase_order_status(
            p["doc_no"], p["document_status"]
        ),
        "payment_create_voucher": lambda: adapter.create_payment_voucher(
            p["header"],
            p["lines"],
            p["payment_details"],
            auto_fill=p.get("auto_fill"),
        ),
        "payment_edit_voucher": lambda: adapter.edit_payment_voucher(
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
            payment_details=p.get("payment_details"),
        ),
        "ledger_create_journal_entry": lambda: adapter.create_journal_entry(
            p["header"], p["lines"], auto_fill=p.get("auto_fill")
        ),
        "ledger_edit_journal_entry": lambda: adapter.edit_journal_entry(
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
        ),
        "ledger_create_settlement": lambda: adapter.create_settlement(
            p["header"], p["lines"]
        ),
        "ledger_edit_settlement": lambda: adapter.edit_settlement(
            p["doc_no"],
            header_changes=p.get("header_changes"),
            lines=p.get("lines"),
        ),
        "stock_cancel_document": lambda: adapter.cancel_stock_document(
            p["type"], p["doc_no"], p["reason"]
        ),
        "sales_cancel_document": lambda: adapter.cancel_sales_document(
            p["type"], p["doc_no"], p["reason"]
        ),
        "purchase_cancel_document": lambda: adapter.cancel_purchase_document(
            p["type"], p["doc_no"], p["reason"]
        ),
        "payment_cancel_voucher": lambda: adapter.cancel_payment_voucher(
            p["doc_no"], p["reason"]
        ),
        "ledger_cancel_journal_entry": lambda: adapter.cancel_journal_entry(
            p["doc_no"], p["reason"]
        ),
    }

    fn = dispatch.get(tool_name)
    if fn is None:
        raise ValueError(f"Unsupported draft tool '{tool_name}'.")

    result = await _execute_guarded_write(
        guard,
        operation_id=op_id,
        tool_name=tool_name,
        payload=p,
        dry_run=False,
        confirmation_token=token,
        fn=fn,
        from_approve_endpoint=True,
    )
    return {"tool": tool_name, **result}
