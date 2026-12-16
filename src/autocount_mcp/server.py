"""AutoCount Cloud Accounting MCP Server — Phase 1 (Read-Only)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import hmac
from typing import Any, Literal

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from .adapters.autocount_cloud import AutoCountCloudAdapter
from .adapters.base import AccountingAdapter
from .config import Settings
from .safety import WriteGuard
from .write_tools import create_write_mcp_server


class MCPAuthMiddleware:
    """Pure ASGI middleware enforcing Bearer token on /mcp/*, /sse, /messages/*."""

    def __init__(self, app: Any, *, api_key: str) -> None:
        self.app = app
        self._api_key = api_key

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        # /messages/ requires a 128-bit session_id issued by authenticated /sse;
        # older n8n SSE clients omit auth headers on follow-up POST /messages/ calls.
        if not path.startswith(("/mcp", "/sse", "/write/sse")):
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
        if not hmac.compare_digest(token, self._api_key):
            print(
                f"[MCPAuth] 401 on {path}: token mismatch "
                f"(got len={len(token)}, expected len={len(self._api_key)})",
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
        if scope["type"] != "http" or scope.get("path") not in ("/sse", "/write/sse"):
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


def create_mcp_server(adapter: AccountingAdapter) -> MCPServer:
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
        return JSONResponse({"status": "ok", "phase": 1, "tools": 15})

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
    read_mcp = create_mcp_server(resolved_adapter)
    write_guard = WriteGuard(secret_key=cfg.mcp_api_key)
    write_mcp = create_write_mcp_server(resolved_adapter, write_guard)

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

    @asynccontextmanager
    async def _lifespan(_app: Starlette):
        async with (
            read_mcp.session_manager.run(),
            write_mcp.session_manager.run(),
        ):
            yield

    routes = [
        *read_http.routes,
        *read_sse.routes,
        *write_http.routes,
        *write_sse.routes,
    ]
    app = Starlette(routes=routes, lifespan=_lifespan)
    app.add_middleware(SSEProxyFlushMiddleware)
    app.add_middleware(MCPAuthMiddleware, api_key=cfg.mcp_api_key)
    return app


def main() -> None:
    cfg = Settings()  # type: ignore[call-arg]
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.mcp_host, port=cfg.mcp_port)


if __name__ == "__main__":
    main()
