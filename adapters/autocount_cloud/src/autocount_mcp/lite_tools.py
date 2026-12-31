"""Unified 5+5 Lite MCP servers for low-token AI Agent execution (~3.5k-5k tokens/turn)."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from .adapters.autocount_cloud import (
    PURCHASE_VIEW_ENDPOINTS,
    SALES_VIEW_ENDPOINTS,
    STOCK_ENDPOINTS,
)
from .adapters.base import AccountingAdapter
from .audit import AuditLogger
from .destructive_tools import _run_void_guard
from .safety import WriteGuard
from .write_tools import _execute_guarded_write


def create_lite_read_mcp_server(
    adapter: AccountingAdapter, audit_logger: AuditLogger | None = None
) -> MCPServer:
    """5 coarse-grained Read tools with short descriptions."""
    mcp = MCPServer("autocount-lite-read", instructions="Read-only AutoCount Cloud tools.")

    @mcp.tool()
    async def query_records(
        entity: Literal[
            "customer", "supplier", "product", "tax_code", "payment_method",
            "quotation", "sales_order", "delivery_order", "sales_invoice", "credit_note",
            "purchase_order", "purchase_invoice", "purchase_return",
            "payment", "receipt", "journal", "settlement",
        ],
        search: str | None = None,
        doc_no: str | None = None,
        account_no: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search customers, products, or accounting documents."""
        if entity == "customer":
            if account_no or doc_no:
                return await adapter.view_customer(account_no or doc_no)
            return await adapter.find_customers(page=page, limit=limit, search_text=search)
        if entity == "supplier":
            if account_no or doc_no:
                return await adapter.view_supplier(account_no or doc_no)
            return await adapter.find_suppliers(page=page, limit=limit, search_text=search)
        if entity == "product":
            if doc_no:
                return await adapter.view_product(doc_no)
            return await adapter.find_products(page=page, limit=limit, search_text=search)
        if entity in ("tax_code", "payment_method"):
            return await adapter.find_lookup_data(entity, page=page, limit=limit)
        sales_map = {"quotation": "quotation", "sales_order": "order", "delivery_order": "delivery_order", "sales_invoice": "invoice", "credit_note": "credit_note"}
        if entity in sales_map:
            return await adapter.find_sales_documents(sales_map[entity], page=page, limit=limit, date_from=date_from, date_to=date_to, doc_no=doc_no, customer_code=account_no)
        purch_map = {"purchase_order": "order", "purchase_invoice": "invoice", "purchase_return": "return"}
        if entity in purch_map:
            return await adapter.find_purchase_documents(purch_map[entity], page=page, limit=limit, date_from=date_from, date_to=date_to, doc_no=doc_no, supplier_code=account_no)
        if entity in ("payment", "receipt"):
            return await adapter.find_payment_vouchers(kind=entity, page=page, limit=limit, date_from=date_from, date_to=date_to, doc_no=doc_no)
        if entity == "journal":
            return await adapter.find_journal_entries(page=page, limit=limit, date_from=date_from, date_to=date_to, doc_no=doc_no)
        return await adapter.find_settlements(page=page, limit=limit, date_from=date_from, date_to=date_to, doc_no=doc_no, account_no=account_no)

    @mcp.tool()
    async def view_document(
        entity: Literal[
            "quotation", "sales_order", "delivery_order", "sales_invoice", "credit_note",
            "purchase_order", "purchase_invoice", "purchase_return",
            "payment", "receipt", "journal", "settlement",
        ],
        doc_no: str,
        include_settlements: bool = False,
    ) -> dict[str, Any]:
        """Get full details of one document."""
        sales_map = {"quotation": "quotation", "sales_order": "order", "delivery_order": "delivery_order", "sales_invoice": "invoice", "credit_note": "credit_note"}
        if entity in sales_map:
            st = sales_map[entity]
            if include_settlements and st in ("invoice", "credit_note"):
                return await adapter.view_sales_document_settlements(st, doc_no)
            return await adapter.view_sales_document(st, doc_no)
        purch_map = {"purchase_order": "order", "purchase_invoice": "invoice", "purchase_return": "return"}
        if entity in purch_map:
            pt = purch_map[entity]
            if include_settlements and pt in ("invoice", "return"):
                return await adapter.view_purchase_document_settlements(pt, doc_no)
            return await adapter.view_purchase_document(pt, doc_no)
        if entity in ("payment", "receipt"):
            if include_settlements:
                return await adapter.view_sales_document_settlements(entity, doc_no)
            return await adapter.view_payment_voucher(doc_no)
        if entity == "journal":
            return await adapter.view_journal_entry(doc_no)
        return await adapter.view_settlement(doc_no)

    @mcp.tool()
    async def get_report(
        report: Literal["ageing", "sales_summary", "einvoice_readiness", "stock_balance"],
        date_from: str | None = None,
        date_to: str | None = None,
        as_of: str | None = None,
        party_type: Literal["customer", "supplier"] = "customer",
        code: str | None = None,
    ) -> dict[str, Any]:
        """Run ageing, sales summary, stock, or e-invoice report."""
        from datetime import date as _d
        if report == "ageing":
            return await adapter.report_ageing(party_type, as_of or _d.today().isoformat(), code=code)
        if report == "sales_summary":
            return await adapter.report_sales_summary(date_from or f"{_d.today().year}-{_d.today().month:02d}-01", date_to or _d.today().isoformat())
        if report == "einvoice_readiness":
            if not code:
                return await adapter.einvoice_find_pending("invoice", page=1, limit=20)
            return await adapter.einvoice_check_readiness("invoice", code)
        return await adapter.check_stock_balance([code] if code else [], page=1)

    @mcp.tool()
    async def get_outstanding(acc_no: str, doc_date: str | None = None) -> dict[str, Any]:
        """List open invoices, receipts, and credits for knock-off."""
        from datetime import date as _d
        raw = await adapter._request(  # type: ignore[attr-defined]
            "GET",
            "/knockoffentry/outstandingtransactions",
            params={"accNo": acc_no, "docDate": doc_date or _d.today().isoformat()},
        )
        return {"accNo": acc_no, "transactions": raw if isinstance(raw, list) else []}

    @mcp.tool()
    async def get_audit_or_schema(
        kind: Literal["audit", "schema"],
        entity: Literal["sales", "purchase", "payment", "stock", "all"] = "all",
        limit: int = 20,
    ) -> dict[str, Any]:
        """Read recent audit logs or valid field schemas."""
        if kind == "audit":
            if audit_logger is None:
                return {"entries": [], "note": "Audit logger not configured."}
            return {"entries": audit_logger.query(limit=limit)}
        result: dict[str, Any] = {"entity": entity}
        if entity in ("sales", "purchase", "stock", "all"):
            result["locations"] = await adapter.find_lookup_data("location", page=1, limit=50)
        if entity in ("payment", "all"):
            result["payment_methods"] = await adapter.find_lookup_data("payment_method", page=1, limit=50)
        if entity in ("sales", "all"):
            result["sales_accounts"] = await adapter.find_accounts(page=1, limit=10, leaf_only=True, account_types=["sales"])
        if entity in ("purchase", "all"):
            result["purchase_accounts"] = await adapter.find_accounts(page=1, limit=10, leaf_only=True, account_types=["cost_of_goods_sold", "expenses"])
        if entity in ("payment", "all"):
            result["cash_bank_accounts"] = await adapter.find_accounts(page=1, limit=10, leaf_only=True, account_types=["cash", "bank"])
        return result

    return mcp


def create_lite_write_mcp_server(
    adapter: AccountingAdapter, guard: WriteGuard
) -> MCPServer:
    """5 coarse-grained Write/Void tools (always draft-only when force_draft_only=True)."""
    mcp = MCPServer("autocount-lite-write", instructions="Draft-only AutoCount Cloud write tools.")

    @mcp.tool()
    async def save_party_or_product(
        kind: Literal["customer", "supplier", "product"],
        action: Literal["create", "edit"],
        payload: dict[str, Any],
        operation_id: str,
        code: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Draft a new or updated customer, supplier, or product."""
        tool_map = {"customer": "contact_save_customer", "supplier": "contact_save_supplier", "product": "product_save_item"}
        tname = tool_map[kind]
        if kind in ("customer", "supplier") and hasattr(adapter, "prepare_party"):
            clean_payload, missing = await adapter.prepare_party(kind, action, payload, code=code)
        elif kind == "product" and hasattr(adapter, "prepare_product"):
            clean_payload, missing = await adapter.prepare_product(action, payload, code=code)
        else:
            clean_payload, missing = payload, []
        if missing:
            return {"status": "MISSING_FIELDS", "tool": tname, "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
        full_payload = {"action": action, "code": code, "payload": clean_payload}
        fn = (lambda: adapter.save_customer(action, clean_payload, code=code)) if kind == "customer" else (
            (lambda: adapter.save_supplier(action, clean_payload, code=code)) if kind == "supplier" else (lambda: adapter.save_product(action, clean_payload, code=code))
        )
        return await _execute_guarded_write(guard, operation_id=operation_id, tool_name=tname, payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=fn)

    @mcp.tool()
    async def save_sales_doc(
        doc_type: Literal["quotation", "order", "delivery_order", "invoice", "credit_note"],
        action: Literal["create", "edit"],
        operation_id: str,
        header: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        doc_no: str | None = None,
        source_quotation_no: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Draft a sales document or convert a quotation to invoice."""
        if source_quotation_no and doc_type == "invoice":
            if hasattr(adapter, "prepare_quotation_to_invoice"):
                h, enriched, missing = await adapter.prepare_quotation_to_invoice(source_quotation_no, header_overrides=header)
                if missing:
                    return {"status": "MISSING_FIELDS", "tool": "sales_create_document", "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
            else:
                h, enriched = header or {}, lines or []
            full_payload = {"action": "create", "type": "invoice", "header": h, "lines": enriched}
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="sales_create_document", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.create_sales_document("invoice", h, enriched))
        if action == "create":
            h, enriched, missing = await adapter.prepare_sales_document(doc_type, header or {}, lines or [])
            if missing:
                return {"status": "MISSING_FIELDS", "tool": "sales_create_document", "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
            warnings = h.pop("_warnings", None)
            full_payload = {"action": "create", "type": doc_type, "header": h, "lines": enriched}
            res = await _execute_guarded_write(guard, operation_id=operation_id, tool_name="sales_create_document", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.create_sales_document(doc_type, h, enriched))
            if warnings and isinstance(res, dict):
                res["warnings"] = warnings
            return res
        full_payload = {"action": "edit", "type": doc_type, "doc_no": doc_no, "header_changes": header, "lines": lines}
        return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="sales_edit_document", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.edit_sales_document(doc_type, str(doc_no), header_changes=header, lines=lines))

    @mcp.tool()
    async def save_purchase_doc(
        doc_type: Literal["order", "invoice", "return"],
        action: Literal["create", "edit"],
        operation_id: str,
        header: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        doc_no: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Draft a purchase order, purchase invoice, or return."""
        if action == "create":
            h, enriched, missing = await adapter.prepare_purchase_document(doc_type, header or {}, lines or [])
            if missing:
                return {"status": "MISSING_FIELDS", "tool": "purchase_create_document", "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
            full_payload = {"action": "create", "type": doc_type, "header": h, "lines": enriched}
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="purchase_create_document", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.create_purchase_document(doc_type, h, enriched))
        full_payload = {"action": "edit", "type": doc_type, "doc_no": doc_no, "header_changes": header, "lines": lines}
        return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="purchase_edit_document", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.edit_purchase_document(doc_type, str(doc_no), header_changes=header, lines=lines))

    @mcp.tool()
    async def save_payment_or_settlement(
        kind: Literal["receipt", "payment", "settlement"],
        action: Literal["create", "edit"],
        operation_id: str,
        header: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
        doc_no: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Draft an official receipt, payment voucher, or knock-off."""
        if kind == "settlement":
            if action == "create":
                h, enriched, missing = await adapter.prepare_settlement(header or {}, lines or [])
                if missing:
                    return {"status": "MISSING_FIELDS", "tool": "ledger_create_settlement", "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
                full_payload = {"action": "create", "header": h, "lines": enriched}
                return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="ledger_create_settlement", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.create_settlement(h, enriched))
            full_payload = {"action": "edit", "doc_no": doc_no, "header_changes": header, "lines": lines}
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="ledger_edit_settlement", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.edit_settlement(str(doc_no), header_changes=header, lines=lines))
        if action == "create":
            h_in = dict(header or {})
            h_in.setdefault("docType", "OR" if kind == "receipt" else "PV")
            h, enriched, pd, missing = await adapter.prepare_payment_voucher(h_in, lines or [], payment_details)
            if missing:
                return {"status": "MISSING_FIELDS", "tool": "payment_create_voucher", "missing_fields": missing, "message": "Ask user for: " + ", ".join(missing)}
            full_payload = {"action": "create", "header": h, "lines": enriched, "payment_details": pd}
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="payment_create_voucher", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.create_payment_voucher(h, enriched, pd))
        full_payload = {"action": "edit", "doc_no": doc_no, "header_changes": header, "lines": lines, "payment_details": payment_details}
        return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="payment_edit_voucher", payload=full_payload, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.edit_payment_voucher(str(doc_no), header_changes=header, lines=lines, payment_details=payment_details))

    @mcp.tool()
    async def void_document(
        kind: Literal["sales", "purchase", "payment", "stock", "journal"],
        doc_no: str,
        reason: str,
        operation_id: str,
        doc_type: str | None = None,
        dry_run: bool = True,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Draft a document void (mandatory reason required)."""
        if kind == "sales":
            dt = doc_type or "invoice"
            clean = await _run_void_guard(adapter, base_path=SALES_VIEW_ENDPOINTS[dt], doc_no=doc_no, reason=reason, check_knockoff=True)
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="sales_cancel_document", payload={"type": dt, "doc_no": doc_no, "reason": clean}, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.cancel_sales_document(dt, doc_no, clean))
        if kind == "purchase":
            dt = doc_type or "invoice"
            clean = await _run_void_guard(adapter, base_path=PURCHASE_VIEW_ENDPOINTS[dt], doc_no=doc_no, reason=reason, check_knockoff=True)
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="purchase_cancel_document", payload={"type": dt, "doc_no": doc_no, "reason": clean}, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.cancel_purchase_document(dt, doc_no, clean))
        if kind == "payment":
            clean = await _run_void_guard(adapter, base_path="/payment", doc_no=doc_no, reason=reason, check_knockoff=True)
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="payment_cancel_voucher", payload={"doc_no": doc_no, "reason": clean}, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.cancel_payment_voucher(doc_no, clean))
        if kind == "stock":
            dt = doc_type or "adjustment"
            clean = await _run_void_guard(adapter, base_path=STOCK_ENDPOINTS[dt], doc_no=doc_no, reason=reason, check_knockoff=False)
            return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="stock_cancel_document", payload={"type": dt, "doc_no": doc_no, "reason": clean}, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.cancel_stock_document(dt, doc_no, clean))
        clean = await _run_void_guard(adapter, base_path="/journalentry", doc_no=doc_no, reason=reason, check_knockoff=False)
        return await _execute_guarded_write(guard, operation_id=operation_id, tool_name="ledger_cancel_journal_entry", payload={"doc_no": doc_no, "reason": clean}, dry_run=dry_run, confirmation_token=confirmation_token, fn=lambda: adapter.cancel_journal_entry(doc_no, clean))

    return mcp
