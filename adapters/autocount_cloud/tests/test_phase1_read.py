"""Unit tests for Phase 1 Read-Only AutoCount MCP server and adapter."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from autocount_mcp.adapters.autocount_cloud import AutoCountCloudAdapter
from autocount_mcp.config import Settings
from autocount_mcp.server import create_app, create_mcp_server

EXPECTED_TOOLS = {
    "setup_get_schema",
    "audit_get_log",
    "setup_view_company_profile",
    "setup_find_lookup_data",
    "setup_find_accounts",
    "contact_find_customers",
    "contact_view_customer",
    "contact_find_suppliers",
    "contact_view_supplier",
    "stock_find_products",
    "stock_view_product",
    "stock_check_balance",
    "sales_find_documents",
    "sales_view_document",
    "purchase_find_documents",
    "purchase_view_document",
    "ledger_find_outstanding_items",
    "setup_find_tax_entities",
    "setup_view_tax_entity",
    "stock_find_documents",
    "stock_view_document",
    "sales_view_document_settlements",
    "purchase_view_document_settlements",
    "payment_find_vouchers",
    "payment_view_voucher",
    "payment_view_voucher_settlements",
    "ledger_find_journal_entries",
    "ledger_view_journal_entry",
    "ledger_view_journal_entry_settlements",
    "ledger_find_settlements",
    "ledger_view_settlement",
    "report_sales_summary",
    "report_purchase_summary",
    "report_ageing",
    "einvoice_view_status",
    "einvoice_check_readiness",
    "einvoice_find_pending",
}


def _make_settings() -> Settings:
    return Settings(
        AUTOCOUNT_BASE_URL="https://accounting-api.autocountcloud.com/76648",
        AUTOCOUNT_KEY_ID="test-key-id",
        AUTOCOUNT_API_KEY="test-api-key",
        AUTOCOUNT_ACCOUNT_BOOK_ID="76648",
        MCP_API_KEY="secret-mcp-token",
    )


def test_settings_strips_trailing_book_id() -> None:
    cfg = _make_settings()
    assert cfg.autocount_base_url == "https://accounting-api.autocountcloud.com"
    assert cfg.autocount_account_book_id == "76648"


def test_all_15_tools_registered() -> None:
    async def _run() -> None:
        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="k",
            api_key="a",
            account_book_id="1",
        )
        try:
            mcp = create_mcp_server(adapter)
            tools = await mcp.list_tools()
            names = {t.name for t in tools}
            assert names == EXPECTED_TOOLS
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_adapter_strips_base64_and_lines_and_projects_fields() -> None:
    async def _run() -> None:
        calls: list[tuple[str, str, dict[str, str]]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, str(request.url), dict(request.headers)))
            if request.url.path.endswith("/companyprofile"):
                return httpx.Response(
                    200,
                    json={
                        "companyName": "Oasis Cafe",
                        "homeCurrency": "MYR",
                        "logo": "data:image/png;base64,AAAA",
                        "logoSmall": "BBBB",
                    },
                )
            if request.url.path.endswith("/invoice/listing"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "docNo": "IV-001",
                                "docDate": "2026-12-01",
                                "debtorCode": "300-A001",
                                "finalTotal": 120.0,
                                "lines": [{"itemCode": "ITEM-1", "qty": 1}],
                            },
                            {
                                "docNo": "IV-002",
                                "docDate": "2026-12-02",
                                "debtorCode": "300-A002",
                                "finalTotal": 250.0,
                                "lines": [{"itemCode": "ITEM-2", "qty": 2}],
                            },
                        ],
                        "totalCount": 2,
                    },
                )
            if request.url.path.endswith("/product/balancequantity"):
                if request.method == "GET":
                    return httpx.Response(
                        200,
                        json={"data": [{"stockCode": "A1", "qty": 5}], "totalCount": 1},
                    )
                body = json.loads(request.content)
                return httpx.Response(
                    200,
                    json={
                        "data": [{"stockCode": c, "qty": 1} for c in body["codes"]],
                        "totalCount": len(body["codes"]),
                    },
                )
            if request.url.path.endswith("/product/listing"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "product": {
                                    "productCode": "C0F-01",
                                    "productName": "Arabica Coffee Beans",
                                    "price": 45.0,
                                }
                            }
                        ],
                        "totalCount": 1,
                    },
                )
            return httpx.Response(404, json={"message": "not found"})

        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="kid",
            api_key="akey",
            account_book_id="76648",
            transport=httpx.MockTransport(handler),
        )
        try:
            profile = await adapter.view_company_profile()
            assert profile == {"companyName": "Oasis Cafe", "homeCurrency": "MYR"}

            sales = await adapter.find_sales_documents(
                "invoice", limit=100, fields=["docNo", "finalTotal", "lines"]
            )
            assert sales["total_count"] == 2
            assert sales["data"] == [
                {"docNo": "IV-001", "finalTotal": 120.0},
                {"docNo": "IV-002", "finalTotal": 250.0},
            ]

            bal1 = await adapter.check_stock_balance(["A1"])
            assert bal1["data"] == [{"stockCode": "A1", "qty": 5}]
            assert calls[-1][0] == "GET"

            bal2 = await adapter.check_stock_balance(["A1", "A2"])
            assert len(bal2["data"]) == 2
            assert calls[-1][0] == "POST"

            with pytest.raises(ValueError):
                await adapter.check_stock_balance([f"C{i}" for i in range(51)])

            prods_exact = await adapter.find_products(search_text="Arabica Coffee Beans")
            assert len(prods_exact["data"]) == 1
            prods_typo = await adapter.find_products(search_text="Arabican Coffee Beans")
            assert len(prods_typo["data"]) == 1
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_http_health_and_auth_middleware() -> None:
    cfg = _make_settings()
    adapter = AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"companyName": "Oasis Cafe"})
        ),
    )
    app = create_app(settings=cfg, adapter=adapter)
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {
            "status": "ok",
            "phase": 3,
            "read_tools": 35,
            "write_tools": 18,
            "destructive_tools": 5,
        }

        r_no_auth = client.post("/mcp/read", json={})
        assert r_no_auth.status_code == 401

        r_bad_auth = client.post(
            "/mcp/read",
            headers={"Authorization": "Bearer wrong", "x-company-id": "oasis"},
            json={},
        )
        assert r_bad_auth.status_code == 401

        r_sse_no_auth = client.get("/sse")
        assert r_sse_no_auth.status_code == 401

        r_ok = client.post(
            "/mcp/read",
            headers={
                "Authorization": "Bearer secret-mcp-token",
                "Accept": "application/json, text/event-stream",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        tool_names = {t["name"] for t in body["result"]["tools"]}
        assert tool_names == EXPECTED_TOOLS
