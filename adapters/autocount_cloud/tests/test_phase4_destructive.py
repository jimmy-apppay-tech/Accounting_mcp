"""Unit tests for Phase 3 Destructive (Void) tools and accounting guards."""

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
from autocount_mcp.destructive_tools import create_destructive_mcp_server
from autocount_mcp.safety import WriteGuard
from autocount_mcp.server import create_app

EXPECTED_DESTRUCTIVE_TOOLS = {
    "stock_cancel_document",
    "sales_cancel_document",
    "purchase_cancel_document",
    "payment_cancel_voucher",
    "ledger_cancel_journal_entry",
}


def _make_settings(*, destructive_key: str | None = None) -> Settings:
    return Settings(
        AUTOCOUNT_BASE_URL="https://accounting-api.autocountcloud.com",
        AUTOCOUNT_KEY_ID="test-key-id",
        AUTOCOUNT_API_KEY="test-api-key",
        AUTOCOUNT_ACCOUNT_BOOK_ID="76648",
        MCP_API_KEY="secret-mcp-token",
        MCP_DESTRUCTIVE_API_KEY=destructive_key,
    )


def test_all_5_destructive_tools_registered() -> None:
    async def _run() -> None:
        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="k",
            api_key="a",
            account_book_id="1",
        )
        try:
            mcp = create_destructive_mcp_server(adapter, WriteGuard(secret_key="s"))
            tools = await mcp.list_tools()
            assert {t.name for t in tools} == EXPECTED_DESTRUCTIVE_TOOLS
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_void_guards_block_einvoiced_settled_and_empty_reason() -> None:
    async def _run() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            doc_no = request.url.params.get("docNo")
            if request.url.path.endswith("/invoice"):
                if doc_no == "IV-EINV":
                    return httpx.Response(
                        200,
                        json={"master": {"docNo": "IV-EINV", "eInvoiceStatus": "Valid"}},
                    )
                return httpx.Response(
                    200, json={"master": {"docNo": doc_no, "cancelled": False}}
                )
            if request.url.path.endswith("/invoice/knockoffdetails"):
                if doc_no == "IV-PAID":
                    return httpx.Response(
                        200,
                        json={"data": [{"knockOffDocNo": "OR-001", "knockOffAmount": 50}]},
                    )
                return httpx.Response(200, json={"data": []})
            return httpx.Response(404)

        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="k",
            api_key="a",
            account_book_id="76648",
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(ValueError, match="mandatory"):
                await adapter.cancel_sales_document("invoice", "IV-OK", "   ")
            with pytest.raises(ValueError, match="e-Invoice"):
                await adapter.cancel_sales_document("invoice", "IV-EINV", "Duplicate")
            with pytest.raises(ValueError, match="settlements"):
                await adapter.cancel_sales_document("invoice", "IV-PAID", "Duplicate")
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_http_destructive_route_auth_and_approve_void() -> None:
    cfg = _make_settings(destructive_key="admin-void-secret")
    void_calls: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/invoice"):
            return httpx.Response(
                200, json={"master": {"docNo": "I-000002", "cancelled": False}}
            )
        if request.method == "GET" and request.url.path.endswith("/invoice/knockoffdetails"):
            return httpx.Response(200, json={"data": []})
        if request.method == "POST" and request.url.path.endswith("/invoice/void"):
            void_calls.append((str(request.url), json.loads(request.content)))
            return httpx.Response(200)
        return httpx.Response(404)

    adapter = AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=cfg, adapter=adapter)
    read_hdrs = {
        "Authorization": "Bearer secret-mcp-token",
        "Accept": "application/json, text/event-stream",
    }
    admin_hdrs = {
        "Authorization": "Bearer admin-void-secret",
        "Accept": "application/json, text/event-stream",
    }
    with TestClient(app) as client:
        # Read/write key cannot access /mcp/destructive when separate key is set
        assert (
            client.post(
                "/mcp/destructive",
                headers=read_hdrs,
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            ).status_code
            == 401
        )
        assert client.get("/destructive/sse", headers=read_hdrs).status_code == 401

        r_list = client.post(
            "/mcp/destructive",
            headers=admin_hdrs,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert r_list.status_code == 200
        assert {t["name"] for t in r_list.json()["result"]["tools"]} == EXPECTED_DESTRUCTIVE_TOOLS

        r_dry = client.post(
            "/mcp/destructive",
            headers=admin_hdrs,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "sales_cancel_document",
                    "arguments": {
                        "type": "invoice",
                        "doc_no": "I-000002",
                        "reason": "Zero qty test mistake",
                        "operation_id": "op-void-1",
                        "dry_run": True,
                    },
                },
            },
        )
        assert r_dry.status_code == 200
        draft_id = json.loads(r_dry.json()["result"]["content"][0]["text"])["draft_id"]
        assert len(void_calls) == 0

        r_app = client.post(f"/drafts/{draft_id}/approve", headers=read_hdrs)
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "SUCCEEDED"
        assert void_calls[-1][1] == {"voidReason": "Zero qty test mistake"}
