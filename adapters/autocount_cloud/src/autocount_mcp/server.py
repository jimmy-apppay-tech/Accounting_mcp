"""AutoCount Cloud Accounting MCP Server — Phase 1 (Read-Only)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
import hmac
from typing import Any, Literal

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .adapters.autocount_cloud import AutoCountAPIError, AutoCountCloudAdapter
from .adapters.base import AccountingAdapter
from .audit import AuditLogger
from .config import Settings
from .destructive_tools import create_destructive_mcp_server
from .lite_tools import create_lite_read_mcp_server, create_lite_write_mcp_server
from .pdf_invoice import render_invoice_pdf
from .safety import WriteGuard
from .write_tools import create_write_mcp_server, execute_draft


class MCPAuthMiddleware:
    """Pure ASGI middleware enforcing Bearer token on MCP, PDF, and draft routes."""

    def __init__(
        self,
        app: Any,
        *,
        api_key: str,
        destructive_api_key: str | None = None,
    ) -> None:
        self.app = app
        self._api_key = api_key
        self._destructive_key = destructive_api_key or api_key

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        # /messages/ requires a 128-bit session_id issued by authenticated /sse;
        # older n8n SSE clients omit auth headers on follow-up POST /messages/ calls.
        if not path.startswith(
            ("/mcp", "/sse", "/write/sse", "/destructive/sse", "/invoice/", "/drafts", "/quick/")
        ):
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in scope.get("headers", [])
        }
        auth = headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            print(
                f"[MCPAuth] 401 on {path}: authorization header "
                f"{'missing' if not auth else 'missing Bearer prefix'} "
                f"(header keys={sorted(headers.keys())})",
                flush=True,
            )
            resp = JSONResponse(
                {"error": "Missing or invalid Authorization header."},
                status_code=401,
            )
            await resp(scope, receive, send)
            return

        token = auth[len("Bearer ") :].strip()
        expected = (
            self._destructive_key
            if path.startswith(("/mcp/destructive", "/destructive/sse"))
            else self._api_key
        )
        if not hmac.compare_digest(token, expected):
            print(
                f"[MCPAuth] 401 on {path}: token mismatch "
                f"(got len={len(token)}, expected len={len(expected)})",
                flush=True,
            )
            resp = JSONResponse({"error": "Invalid API key."}, status_code=401)
            await resp(scope, receive, send)
            return

        await self.app(scope, receive, send)


class SSEProxyFlushMiddleware:
    """Send a 4 KB SSE comment on 200 /sse start so reverse proxies (e.g. Cloudflare) flush immediately."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("path") not in (
            "/sse",
            "/write/sse",
            "/destructive/sse",
        ):
            await self.app(scope, receive, send)
            return

        async def _send(message: dict[str, Any]) -> None:
            await send(message)
            if (
                message.get("type") == "http.response.start"
                and message.get("status") == 200
            ):
                await send(
                    {
                        "type": "http.response.body",
                        "body": b":" + (b" " * 4095) + b"\n\n",
                        "more_body": True,
                    }
                )

        await self.app(scope, receive, _send)


def create_mcp_server(
    adapter: AccountingAdapter,
    audit_logger: AuditLogger | None = None,
) -> MCPServer:
    """Create and register the 15 Phase 1 read-only tools on MCPServer."""
    mcp = MCPServer(
        "autocount-read",
        instructions=(
            "Read-only AutoCount Cloud Accounting MCP Server (Phase 1). "
            "Use these tools to look up company profile, reference data, "
            "accounts, customers, suppliers, products, stock balances, "
            "sales/purchase documents, and outstanding items."
        ),
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "phase": 3,
                "read_tools": 35,
                "write_tools": 18,
                "destructive_tools": 5,
            }
        )

    _DOC_META: dict[str, tuple[str, str, str]] = {
        "quotation": ("sales", "quotation", "QUOTATION"),
        "invoice": ("sales", "invoice", "INVOICE"),
        "credit_note": ("sales", "credit_note", "CREDIT NOTE"),
        "purchase_order": ("purchase", "order", "PURCHASE ORDER"),
        "purchase_invoice": ("purchase", "invoice", "PURCHASE INVOICE"),
        "purchase_return": ("purchase", "return", "PURCHASE RETURN"),
    }

    def _infer_doc_type(doc_no: str, explicit_type: str | None) -> str:
        if explicit_type:
            return explicit_type
        upper = doc_no.upper()
        if upper.startswith("QT"):
            return "quotation"
        if upper.startswith("CN"):
            return "credit_note"
        if upper.startswith("PO"):
            return "purchase_order"
        if upper.startswith("PI"):
            return "purchase_invoice"
        if upper.startswith("PR"):
            return "purchase_return"
        return "invoice"

    async def _fetch_doc_with_fallback(
        doc_no: str, explicit_type: str | None
    ) -> tuple[str, dict[str, Any]]:
        primary = _infer_doc_type(doc_no, explicit_type)
        candidates = (
            [primary]
            if explicit_type
            else [primary, *[t for t in _DOC_META if t != primary]]
        )
        last_exc: AutoCountAPIError | None = None
        for candidate in candidates:
            kind, sub_type, _ = _DOC_META[candidate]
            try:
                if kind == "sales":
                    doc = await adapter.view_sales_document(sub_type, doc_no)
                else:
                    doc = await adapter.view_purchase_document(sub_type, doc_no)
                return candidate, doc
            except AutoCountAPIError as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    @mcp.custom_route("/invoice/pdf", methods=["GET"])
    async def invoice_pdf(request: Request) -> Response:
        doc_no = request.query_params.get("doc_no", "").strip()
        explicit_type = request.query_params.get("type", "").strip() or None
        doc_format = request.query_params.get("format", "standard").strip().lower()
        if not doc_no:
            return JSONResponse(
                {"error": "Missing required query parameter: doc_no"}, status_code=400
            )
        if explicit_type and explicit_type not in _DOC_META:
            return JSONResponse(
                {"error": f"type must be one of: {', '.join(_DOC_META)}"},
                status_code=400,
            )
        if doc_format not in ("standard", "do"):
            return JSONResponse(
                {"error": "format must be standard or do"},
                status_code=400,
            )
        company = await adapter.view_company_profile()
        try:
            doc_type, doc = await _fetch_doc_with_fallback(doc_no, explicit_type)
        except AutoCountAPIError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status_code)
        pdf_title = "DELIVERY ORDER" if doc_format == "do" else _DOC_META[doc_type][2]
        filename = f"{doc_no}-DO.pdf" if doc_format == "do" else f"{doc_no}.pdf"
        pdf_bytes = render_invoice_pdf(company, doc, title=pdf_title)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @mcp.custom_route("/invoice/email-info", methods=["GET"])
    async def invoice_email_info(request: Request) -> JSONResponse:
        doc_no = request.query_params.get("doc_no", "").strip()
        explicit_type = request.query_params.get("type", "").strip() or None
        if not doc_no:
            return JSONResponse(
                {"error": "Missing required query parameter: doc_no"}, status_code=400
            )
        if explicit_type and explicit_type not in _DOC_META:
            return JSONResponse(
                {"error": f"type must be one of: {', '.join(_DOC_META)}"},
                status_code=400,
            )
        company = await adapter.view_company_profile()
        try:
            doc_type, doc = await _fetch_doc_with_fallback(doc_no, explicit_type)
        except AutoCountAPIError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status_code)
        master = doc.get("master") if isinstance(doc.get("master"), dict) else doc
        if master.get("cancelled"):
            return JSONResponse(
                {"error": f"Document {doc_no} is cancelled and cannot be emailed."},
                status_code=400,
            )
        to_email = (master.get("email") or "").strip()
        if not to_email and master.get("debtorCode"):
            cust = await adapter.view_customer(str(master["debtorCode"]))
            to_email = (cust.get("emailAddress") or "").strip()
        if not to_email and master.get("creditorCode"):
            supp = await adapter.view_supplier(str(master["creditorCode"]))
            to_email = (supp.get("emailAddress") or "").strip()
        party_name = (
            master.get("debtorName")
            or master.get("creditorName")
            or master.get("debtorCode")
            or master.get("creditorCode")
            or "Partner"
        )
        if not to_email:
            return JSONResponse(
                {"error": f"No email address found for {party_name}."},
                status_code=400,
            )
        doc_label = _DOC_META[doc_type][2].title()
        company_name = company.get("companyName") or "Our Company"
        currency = master.get("currencyCode") or company.get("homeCurrency") or "MYR"
        total = master.get("finalTotal") or master.get("total") or 0
        return JSONResponse(
            {
                "doc_no": doc_no,
                "doc_type": doc_type,
                "to_email": to_email,
                "company_name": company_name,
                "debtor_name": party_name,
                "subject": f"{doc_label} {doc_no} from {company_name}",
                "html_body": (
                    f"<p>Dear {party_name},</p>"
                    f"<p>Please find attached {doc_label.lower()} <b>{doc_no}</b> for <b>{currency} {float(total):,.2f}</b>.</p>"
                    f"<p>Thank you for your business.<br><b>{company_name}</b></p>"
                ),
            }
        )

    @mcp.tool()
    async def setup_view_company_profile() -> dict[str, Any]:
        """Get the company profile (name, address, tax/registration details, home currency)."""
        return await adapter.view_company_profile()

    @mcp.tool()
    async def setup_find_lookup_data(
        type: Literal[
            "area",
            "department",
            "location",
            "payment_method",
            "sales_agent",
            "doc_number_format",
        ],
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        leaf_only: bool | None = None,
        doc_type: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List reference data: areas, departments, locations, payment methods, sales agents, or doc number formats."""
        return await adapter.find_lookup_data(
            type,
            page=page,
            limit=limit,
            active_only=active_only,
            leaf_only=leaf_only,
            doc_type=doc_type,
            fields=fields,
        )

    @mcp.tool()
    async def setup_find_accounts(
        page: int = 1,
        limit: int = 20,
        search_text: str | None = None,
        leaf_only: bool | None = None,
        account_types: list[str] | None = None,
        special_account_types: list[str] | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search the chart of accounts."""
        return await adapter.find_accounts(
            page=page,
            limit=limit,
            search_text=search_text,
            leaf_only=leaf_only,
            account_types=account_types,
            special_account_types=special_account_types,
            fields=fields,
        )

    @mcp.tool()
    async def contact_find_customers(
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List customers (AutoCount debtors)."""
        return await adapter.find_customers(
            page=page,
            limit=limit,
            active_only=active_only,
            search_text=search_text,
            fields=fields,
        )

    @mcp.tool()
    async def contact_view_customer(code: str) -> dict[str, Any]:
        """Get one customer by code."""
        return await adapter.view_customer(code)

    @mcp.tool()
    async def contact_find_suppliers(
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List suppliers (AutoCount creditors)."""
        return await adapter.find_suppliers(
            page=page,
            limit=limit,
            active_only=active_only,
            search_text=search_text,
            fields=fields,
        )

    @mcp.tool()
    async def contact_view_supplier(code: str) -> dict[str, Any]:
        """Get one supplier by code."""
        return await adapter.view_supplier(code)

    @mcp.tool()
    async def stock_find_products(
        page: int = 1,
        limit: int = 20,
        categories: list[str] | None = None,
        product_types: list[str] | None = None,
        statuses: list[str] | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List products, optionally filtered by category, type, status, or search text."""
        return await adapter.find_products(
            page=page,
            limit=limit,
            categories=categories,
            product_types=product_types,
            statuses=statuses,
            search_text=search_text,
            fields=fields,
        )

    @mcp.tool()
    async def stock_view_product(code: str) -> dict[str, Any]:
        """Get one product with variants, multi-packs, and bundle items."""
        return await adapter.view_product(code)

    @mcp.tool()
    async def stock_check_balance(
        codes: list[str],
        page: int = 1,
    ) -> dict[str, Any]:
        """Get stock balance for one or many product codes (max 50 per call)."""
        return await adapter.check_stock_balance(codes, page=page)

    @mcp.tool()
    async def sales_find_documents(
        type: Literal["quotation", "invoice", "credit_note"],
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        customer_code: str | None = None,
        sales_agent: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search quotations, invoices, or credit notes (header summaries)."""
        return await adapter.find_sales_documents(
            type,
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            customer_code=customer_code,
            sales_agent=sales_agent,
            fields=fields,
        )

    @mcp.tool()
    async def sales_view_document(
        type: Literal["quotation", "invoice", "credit_note"],
        doc_no: str,
    ) -> dict[str, Any]:
        """Get one sales document with lines."""
        return await adapter.view_sales_document(type, doc_no)

    @mcp.tool()
    async def purchase_find_documents(
        type: Literal["order", "invoice", "return"],
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        supplier_code: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search purchase orders, invoices, or returns (header summaries)."""
        return await adapter.find_purchase_documents(
            type,
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            supplier_code=supplier_code,
            fields=fields,
        )

    @mcp.tool()
    async def purchase_view_document(
        type: Literal["order", "invoice", "return"],
        doc_no: str,
    ) -> dict[str, Any]:
        """Get one purchase document with lines."""
        return await adapter.view_purchase_document(type, doc_no)

    @mcp.tool()
    async def ledger_find_outstanding_items(
        account_no: str,
        doc_date: str,
        limit: int = 20,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List open/outstanding items for one customer or supplier account as of doc_date."""
        return await adapter.find_outstanding_items(
            account_no,
            doc_date,
            limit=limit,
            fields=fields,
        )

    # --- Remaining 20 Read tools ---

    @mcp.tool()
    async def setup_find_tax_entities(
        page: int = 1,
        limit: int = 20,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List e-Invoice tax entities."""
        return await adapter.find_tax_entities(page=page, limit=limit, fields=fields)

    @mcp.tool()
    async def setup_view_tax_entity(tax_entity_id: int) -> dict[str, Any]:
        """Get one e-Invoice tax entity by ID."""
        return await adapter.view_tax_entity(tax_entity_id)

    @mcp.tool()
    async def stock_find_documents(
        type: Literal["adjustment", "transfer"],
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        from_location: str | None = None,
        to_location: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List stock adjustments or stock transfers."""
        return await adapter.find_stock_documents(
            type,
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            from_location=from_location,
            to_location=to_location,
            fields=fields,
        )

    @mcp.tool()
    async def stock_view_document(
        type: Literal["adjustment", "transfer"], doc_no: str
    ) -> dict[str, Any]:
        """Get one stock adjustment or transfer with lines."""
        return await adapter.view_stock_document(type, doc_no)

    @mcp.tool()
    async def sales_view_document_settlements(
        type: Literal["invoice", "credit_note"], doc_no: str
    ) -> dict[str, Any]:
        """Show what was settled against a sales invoice or credit note."""
        return await adapter.view_sales_document_settlements(type, doc_no)

    @mcp.tool()
    async def purchase_view_document_settlements(
        type: Literal["invoice", "return"], doc_no: str
    ) -> dict[str, Any]:
        """Show what was settled against a purchase invoice or return."""
        return await adapter.view_purchase_document_settlements(type, doc_no)

    @mcp.tool()
    async def payment_find_vouchers(
        kind: Literal["payment", "receipt"] | None = None,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List payment (PV) or receipt (OR) vouchers."""
        return await adapter.find_payment_vouchers(
            kind=kind,
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            fields=fields,
        )

    @mcp.tool()
    async def payment_view_voucher(doc_no: str) -> dict[str, Any]:
        """Get one payment or receipt voucher with GL and payment lines."""
        return await adapter.view_payment_voucher(doc_no)

    @mcp.tool()
    async def payment_view_voucher_settlements(doc_no: str) -> dict[str, Any]:
        """Show which documents a payment/receipt voucher settled."""
        return await adapter.view_payment_voucher_settlements(doc_no)

    @mcp.tool()
    async def ledger_find_journal_entries(
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search journal entries."""
        return await adapter.find_journal_entries(
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            fields=fields,
        )

    @mcp.tool()
    async def ledger_view_journal_entry(doc_no: str) -> dict[str, Any]:
        """Get one journal entry with lines."""
        return await adapter.view_journal_entry(doc_no)

    @mcp.tool()
    async def ledger_view_journal_entry_settlements(doc_no: str) -> dict[str, Any]:
        """Get knock-off details for a journal entry."""
        return await adapter.view_journal_entry_settlements(doc_no)

    @mcp.tool()
    async def ledger_find_settlements(
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        account_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List knock-off (settlement) entries."""
        return await adapter.find_settlements(
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            doc_no=doc_no,
            account_no=account_no,
            fields=fields,
        )

    @mcp.tool()
    async def ledger_view_settlement(doc_no: str) -> dict[str, Any]:
        """Get one knock-off settlement entry."""
        return await adapter.view_settlement(doc_no)

    @mcp.tool()
    async def report_sales_summary(
        date_from: str,
        date_to: str,
        group_by: Literal["period", "customer"] = "customer",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed sales summary (invoices minus credit notes)."""
        return await adapter.report_sales_summary(
            date_from, date_to, group_by=group_by, currency_code=currency_code
        )

    @mcp.tool()
    async def report_purchase_summary(
        date_from: str,
        date_to: str,
        group_by: Literal["period", "supplier"] = "supplier",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed purchase summary (purchase invoices minus returns)."""
        return await adapter.report_purchase_summary(
            date_from, date_to, group_by=group_by, currency_code=currency_code
        )

    @mcp.tool()
    async def report_ageing(
        party_type: Literal["customer", "supplier"],
        as_of: str,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed receivable or payable ageing by overdue buckets."""
        return await adapter.report_ageing(party_type, as_of, code=code)

    @mcp.tool()
    async def einvoice_view_status(
        type: Literal["invoice", "credit_note"], doc_no: str
    ) -> dict[str, Any]:
        """Check LHDN e-Invoice submission status, UUID, and errors."""
        return await adapter.einvoice_view_status(type, doc_no)

    @mcp.tool()
    async def einvoice_check_readiness(
        type: Literal["invoice", "credit_note"], doc_no: str
    ) -> dict[str, Any]:
        """Read-only check listing issues to fix before a human submits an e-Invoice."""
        return await adapter.einvoice_check_readiness(type, doc_no)

    @mcp.tool()
    async def einvoice_find_pending(
        type: Literal["invoice", "credit_note"],
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        customer_code: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List invoices or credit notes not yet submitted to LHDN, oldest first."""
        return await adapter.einvoice_find_pending(
            type,
            page=page,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
            customer_code=customer_code,
            fields=fields,
        )

    @mcp.tool()
    async def setup_get_schema(
        entity: Literal["sales", "purchase", "payment", "stock", "all"] = "all",
    ) -> dict[str, Any]:
        """Get live valid AutoCount lookup values (locations, payment methods, accounts) in one call."""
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

    @mcp.tool()
    async def audit_get_log(
        limit: int = 20,
        since: str | None = None,
        tool_name: str | None = None,
    ) -> dict[str, Any]:
        """Inspect recent MCP write, void, and approval audit log entries."""
        if not audit_logger:
            return {"entries": [], "count": 0}
        entries = audit_logger.query(limit=limit, since=since, tool_name=tool_name)
        return {"entries": entries, "count": len(entries)}

    return mcp


def create_app(
    settings: Settings | None = None,
    adapter: AccountingAdapter | None = None,
) -> Any:
    """Build the Starlette ASGI app serving /mcp/read, /mcp/write, SSE, and /health."""
    cfg = settings or Settings()  # type: ignore[call-arg]
    resolved_adapter = adapter or AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
    )
    audit_logger = AuditLogger()
    read_mcp = create_mcp_server(resolved_adapter, audit_logger=audit_logger)
    write_guard = WriteGuard(secret_key=cfg.mcp_api_key, force_draft_only=True)
    write_mcp = create_write_mcp_server(resolved_adapter, write_guard)
    destructive_mcp = create_destructive_mcp_server(resolved_adapter, write_guard)
    lite_read_mcp = create_lite_read_mcp_server(resolved_adapter, audit_logger=audit_logger)
    lite_write_mcp = create_lite_write_mcp_server(resolved_adapter, write_guard)

    transport_security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if cfg.mcp_host == "0.0.0.0"
        else None
    )
    read_http = read_mcp.streamable_http_app(
        streamable_http_path="/mcp/read",
        json_response=True,
        stateless_http=True,
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    read_sse = read_mcp.sse_app(
        sse_path="/sse",
        message_path="/messages/",
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    lite_read_sse = lite_read_mcp.sse_app(
        sse_path="/lite/sse",
        message_path="/lite/messages/",
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    lite_write_sse = lite_write_mcp.sse_app(
        sse_path="/lite/write/sse",
        message_path="/lite/write/messages/",
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    write_http = write_mcp.streamable_http_app(
        streamable_http_path="/mcp/write",
        json_response=True,
        stateless_http=True,
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    write_sse = write_mcp.sse_app(
        sse_path="/write/sse",
        message_path="/write/messages/",
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    destructive_http = destructive_mcp.streamable_http_app(
        streamable_http_path="/mcp/destructive",
        json_response=True,
        stateless_http=True,
        host=cfg.mcp_host,
        transport_security=transport_security,
    )
    destructive_sse = destructive_mcp.sse_app(
        sse_path="/destructive/sse",
        message_path="/destructive/messages/",
        host=cfg.mcp_host,
        transport_security=transport_security,
    )

    @asynccontextmanager
    async def _lifespan(_app: Starlette):
        async with (
            read_mcp.session_manager.run(),
            write_mcp.session_manager.run(),
            destructive_mcp.session_manager.run(),
        ):
            yield

    async def approve_draft(request: Request) -> JSONResponse:
        draft_id = request.path_params["draft_id"]
        try:
            res = await execute_draft(resolved_adapter, write_guard, draft_id)
            if _last_po_state.get("draft_id") == draft_id:
                _last_po_state.clear()
            audit_logger.record(
                tool_name=str(res.get("tool") or "approve_draft"),
                mode="write",
                outcome="success",
                doc_no=res.get("docNo"),
                draft_id=draft_id,
                details={"status": res.get("status")},
            )
            return JSONResponse(res)
        except ValueError as exc:
            audit_logger.record(tool_name="approve_draft", mode="write", outcome="error", draft_id=draft_id, details={"error": str(exc)})
            return JSONResponse({"status": "ERROR", "error": str(exc)}, status_code=400)
        except AutoCountAPIError as exc:
            audit_logger.record(tool_name="approve_draft", mode="write", outcome="error", draft_id=draft_id, details={"error": str(exc)})
            return JSONResponse(
                {"status": "ERROR", "error": str(exc)}, status_code=exc.status_code
            )
        except RuntimeError as exc:
            audit_logger.record(tool_name="approve_draft", mode="write", outcome="error", draft_id=draft_id, details={"error": str(exc)})
            return JSONResponse({"status": "ERROR", "error": str(exc)}, status_code=409)

    async def cancel_draft(request: Request) -> JSONResponse:
        draft_id = request.path_params["draft_id"]
        cancelled = write_guard.cancel_draft(draft_id)
        audit_logger.record(
            tool_name="cancel_draft",
            mode="write",
            outcome="cancelled",
            draft_id=draft_id,
            details={"existed": cancelled},
        )
        return JSONResponse({"status": "CANCELLED", "draft_id": draft_id, "existed": cancelled})

    async def quick_action(request: Request) -> JSONResponse:
        action = request.path_params["action"].strip().lower()
        today = date.today().isoformat()
        if action == "ageing":
            res = await resolved_adapter.report_ageing("customer", today)
            b = res["buckets"]
            tot = res["total_outstanding"]
            text = (
                f"Customer Ageing (as of {today})\n\n"
                f"• Current: RM{b['current']:,.2f}\n"
                f"• 1–30 days: RM{b['30d']:,.2f}\n"
                f"• 31–60 days: RM{b['60d']:,.2f}\n"
                f"• 90+ days: RM{b['90d_plus']:,.2f}\n\n"
                f"Total Outstanding: RM{tot:,.2f}"
            )
            return JSONResponse({
                "text": text,
                "button_text": "See Open Invoices" if tot > 0 else "",
                "button_callback": "ask:Who owes us and which invoices are open?" if tot > 0 else "",
            })
        if action == "products":
            res = await resolved_adapter.find_products(page=1, limit=20)
            rows = res.get("data") or []
            lines = []
            for idx, r in enumerate(rows, start=1):
                p = r.get("product") if isinstance(r.get("product"), dict) else r
                code = p.get("productCode") or ""
                name = p.get("productName") or ""
                price = float(p.get("price") or 0)
                unit = p.get("unit") or "UNIT"
                lines.append(f"{idx}. {code} — {name} (RM{price:,.2f} / {unit})")
            body = "\n".join(lines) if lines else "No products found."
            text = f"Products & Prices ({len(lines)} items)\n\n{body}"
            return JSONResponse({
                "text": text,
                "button_text": "Check Stock Balances" if lines else "",
                "button_callback": "ask:Check stock balances for our products" if lines else "",
            })
        if action == "sales_summary":
            month_start = today[:7] + "-01"
            sales = await resolved_adapter.report_sales_summary(month_start, today)
            purch = await resolved_adapter.report_purchase_summary(month_start, today)
            s_tot = float(sales["totals"]["final_total"])
            p_tot = float(purch["totals"]["final_total"])
            net = s_tot - p_tot
            text = (
                f"Monthly Summary ({today[:7]})\n\n"
                f"• Sales: RM{s_tot:,.2f}\n"
                f"• Purchases: RM{p_tot:,.2f}\n"
                f"• Net: RM{net:,.2f}"
            )
            return JSONResponse({
                "text": text,
                "button_text": "Break Down Sales by Customer",
                "button_callback": f"ask:Break down sales by customer for {today[:7]}",
            })
        if action == "audit":
            entries = audit_logger.query(limit=10)
            if not entries:
                return JSONResponse({"text": "📋 Recent Audit Log\n\nNo entries recorded yet since the last server restart."})
            lines = [
                f"• {e['timestamp'][:16].replace('T', ' ')} | {e['tool_name']} | {e['outcome']}"
                + (f" ({e['doc_no']})" if e.get("doc_no") else "")
                for e in entries
            ]
            return JSONResponse({"text": "📋 Recent Audit Log\n\n" + "\n".join(lines)})
        return JSONResponse({"text": f"Unknown quick action: {action}"}, status_code=400)

    _last_po_state: dict[str, Any] = {}

    async def po_prepare(request: Request) -> JSONResponse:
        import re
        import uuid
        body = await request.json()
        cust_name = str(body.get("customer_name") or "").strip()
        cust_email = str(body.get("customer_email") or "").strip()
        po_no = str(body.get("po_no") or "").strip()
        raw_items = body.get("items") or []
        warnings: list[str] = []

        # 1. Match customer (fuzzy)
        cust_rows = []
        for q in (cust_name, cust_email):
            if q:
                res = await resolved_adapter.find_customers(search_text=q, page=1, limit=5)
                cust_rows = res.get("data") or []
                if cust_rows:
                    break
        if not cust_rows:
            if not cust_name:
                return JSONResponse({"needs_approval": False, "telegram_text": "⚠️ Could not identify customer from the PO email."})
            new_cust, c_missing = await resolved_adapter.prepare_party("customer", "create", {"companyName": cust_name, "emailAddress": cust_email or None})
            if c_missing:
                return JSONResponse({"needs_approval": False, "telegram_text": "⚠️ Missing customer details: " + ", ".join(c_missing)})
            draft = write_guard.issue_dry_run(
                operation_id=f"po-cust-{uuid.uuid4().hex[:10]}",
                tool_name="contact_save_customer",
                payload={"action": "create", "code": None, "payload": new_cust},
            )
            return JSONResponse({
                "needs_approval": True,
                "draft_id": draft["draft_id"],
                "telegram_text": f"New customer from PO {po_no or ''}:\n{cust_name}" + (f" ({cust_email})" if cust_email else "") + "\n\nTap Approve to create this customer first.",
            })

        c0 = cust_rows[0].get("debtor") if isinstance(cust_rows[0].get("debtor"), dict) else cust_rows[0]
        debtor_code = str(c0.get("accNo") or c0.get("AccNo") or "")
        debtor_name = str(c0.get("companyName") or cust_name)
        if cust_name and debtor_name.lower() != cust_name.lower():
            warnings.append(f"Fuzzy customer match: '{cust_name}' -> {debtor_name} ({debtor_code})")

        # 2. Match items using word-overlap scoring across catalog
        cat_res = await resolved_adapter.find_products(page=1, limit=50)
        cat_rows = [
            (r.get("product") if isinstance(r.get("product"), dict) else r)
            for r in (cat_res.get("data") or [])
            if isinstance(r, dict)
        ]

        def _best_product(query_name: str, target_price: float | None) -> dict[str, Any] | None:
            q_tokens = set(re.findall(r"[a-z0-9]+", query_name.lower()))
            best_row, best_score = None, -1.0
            for p in cat_rows:
                pname = str(p.get("productName") or p.get("description") or "")
                pcode = str(p.get("productCode") or "")
                if q_tokens and pcode.lower() in q_tokens:
                    return p
                p_tokens = set(re.findall(r"[a-z0-9]+", pname.lower()))
                overlap = len(q_tokens & p_tokens)
                if overlap == 0:
                    continue
                score = float(overlap) * 10.0 - float(len(p_tokens - q_tokens)) * 0.1
                if target_price is not None and p.get("price") is not None:
                    try:
                        if abs(float(p["price"]) - float(target_price)) < 0.01:
                            score += 2.0
                    except (TypeError, ValueError):
                        pass
                if score > best_score:
                    best_score = score
                    best_row = p
            return best_row

        mapped_lines: list[dict[str, Any]] = []
        unmatched: list[str] = []
        for it in raw_items:
            iname = str(it.get("name") or "").strip()
            tprice = float(it["unit_price"]) if it.get("unit_price") is not None else None
            p0 = _best_product(iname, tprice) if iname else None
            if not p0:
                p_res = await resolved_adapter.find_products(search_text=iname, page=1, limit=5) if iname else {"data": []}
                p_rows = p_res.get("data") or []
                p0 = (p_rows[0].get("product") if isinstance(p_rows[0].get("product"), dict) else p_rows[0]) if p_rows else None
            if not p0:
                unmatched.append(iname or "(blank item)")
                continue
            pcode = str(p0.get("productCode") or "")
            pname = str(p0.get("productName") or iname)
            if iname and pname.lower() != iname.lower():
                warnings.append(f"Fuzzy item match: '{iname}' -> {pname} ({pcode})")
            line_dict: dict[str, Any] = {"productCode": pcode, "description": pname, "qty": float(it.get("qty") or 1)}
            if it.get("unit"):
                line_dict["unit"] = str(it["unit"])
            if it.get("unit_price") is not None:
                line_dict["unitPrice"] = float(it["unit_price"])
            mapped_lines.append(line_dict)

        if unmatched or not mapped_lines:
            _last_po_state.clear()
            _last_po_state.update({
                "active": True,
                "po_no": po_no,
                "customer_name": debtor_name,
                "customer_code": debtor_code,
                "items": raw_items,
                "unmatched": unmatched,
            })
            first_u = unmatched[0] if unmatched else "that item"
            return JSONResponse({
                "needs_approval": False,
                "telegram_text": (
                    f"Received PO {po_no or '(no ref)'} from {debtor_name}, but I couldn't find item(s): {', '.join(unmatched) or 'none listed'}.\n\n"
                    f"Reply with which existing item to use (e.g. 'Use Arabica Coffee Beans'), or say 'Create new product {first_u} at RM...'."
                ),
            })

        # 3. Prepare Quotation (AutoCount Cloud API has /quotation, /invoice, /creditnote; no /salesorder)
        h, enriched, missing = await resolved_adapter.prepare_sales_document(
            "quotation", {"debtorCode": debtor_code, **({"ref": po_no} if po_no else {})}, mapped_lines
        )
        srv_warnings = h.pop("_warnings", []) or []
        warnings.extend(srv_warnings)
        if missing:
            return JSONResponse({"needs_approval": False, "telegram_text": "⚠️ Missing fields for PO: " + ", ".join(missing)})

        draft = write_guard.issue_dry_run(
            operation_id=f"po-qt-{uuid.uuid4().hex[:10]}",
            tool_name="sales_create_document",
            payload={"action": "create", "type": "quotation", "header": h, "lines": enriched},
        )
        _last_po_state.clear()
        _last_po_state.update({
            "active": True,
            "po_no": po_no,
            "customer_name": debtor_name,
            "customer_code": debtor_code,
            "items": raw_items,
            "draft_id": draft["draft_id"],
        })
        total = sum(float(ln.get("qty") or 0) * float(ln.get("unitPrice") or 0) for ln in enriched)
        line_txt = "\n".join(
            f"{i}. {ln.get('description') or ln.get('productCode')} — {ln.get('qty'):g} {ln.get('unit') or ''} × RM{float(ln.get('unitPrice') or 0):,.2f} = RM{float(ln.get('qty') or 0) * float(ln.get('unitPrice') or 0):,.2f}"
            for i, ln in enumerate(enriched, 1)
        )
        warn_txt = ("\n\n" + "\n".join(f"⚠️ {w}" for w in warnings)) if warnings else ""
        msg = (
            f"Incoming PO {po_no or '(no ref)'} -> Quotation ready to save:\n\n"
            f"{debtor_name} ({debtor_code})\n"
            f"Date: {h.get('docDate')} | Terms: {h.get('creditTerm', 'C.O.D.')}\n\n"
            f"{line_txt}\n\nTotal: RM{total:,.2f}{warn_txt}\n\nTap Approve to save."
        )
        return JSONResponse({"needs_approval": True, "draft_id": draft["draft_id"], "telegram_text": msg})

    async def po_latest(request: Request) -> JSONResponse:
        return JSONResponse(_last_po_state or {"active": False})

    routes = [
        *read_http.routes,
        *read_sse.routes,
        *write_http.routes,
        *write_sse.routes,
        *destructive_http.routes,
        *destructive_sse.routes,
        *lite_read_sse.routes,
        *lite_write_sse.routes,
        Route("/drafts/{draft_id}/approve", approve_draft, methods=["POST"]),
        Route("/drafts/{draft_id}/cancel", cancel_draft, methods=["POST"]),
        Route("/quick/{action}", quick_action, methods=["GET"]),
        Route("/po/prepare", po_prepare, methods=["POST"]),
        Route("/po/latest", po_latest, methods=["GET"]),
    ]
    app = Starlette(routes=routes, lifespan=_lifespan)
    try:
        import sys
        from pathlib import Path
        _p = Path(__file__).resolve()
        _root = next((p for p in _p.parents if (p / "core" / "gateway.py").exists()), None)
        if _root and str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from core.gateway import XeroGatewayMiddleware
        app.add_middleware(XeroGatewayMiddleware)
    except Exception as exc:
        print(f"XERO_GATEWAY_LOAD_ERROR: {type(exc).__name__}: {exc}", flush=True)
    app.add_middleware(SSEProxyFlushMiddleware)
    app.add_middleware(
        MCPAuthMiddleware,
        api_key=cfg.mcp_api_key,
        destructive_api_key=cfg.mcp_destructive_api_key,
    )

    class AccloudPrefixMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] in ("http", "websocket"):
                path = scope.get("path", "")
                if path == "/accloud" or path.startswith("/accloud/"):
                    new_path = path[len("/accloud"):] or "/"
                    scope = {**scope, "path": new_path}
                    if "raw_path" in scope and isinstance(scope["raw_path"], (bytes, bytearray)):
                        raw = scope["raw_path"]
                        if raw.startswith(b"/accloud"):
                            scope["raw_path"] = raw[len(b"/accloud"):] or b"/"
            await self.app(scope, receive, send)

    app.add_middleware(AccloudPrefixMiddleware)
    return app


def main() -> None:
    cfg = Settings()  # type: ignore[call-arg]
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.mcp_host, port=cfg.mcp_port)


if __name__ == "__main__":
    main()
