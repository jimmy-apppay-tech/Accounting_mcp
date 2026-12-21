"""Unit tests for Phase 2 Write MCP tools, safety engine, and routes."""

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
from autocount_mcp.safety import WriteGuard, sanitize_write_payload, validate_journal_balanced
from autocount_mcp.server import create_app
from autocount_mcp.write_tools import create_write_mcp_server

EXPECTED_WRITE_TOOLS = {
    "setup_save_tax_entity",
    "contact_save_customer",
    "contact_save_supplier",
    "stock_save_product",
    "stock_create_document",
    "stock_edit_document",
    "sales_create_document",
    "sales_edit_document",
    "sales_set_quotation_status",
    "purchase_create_document",
    "purchase_edit_document",
    "purchase_set_order_status",
    "payment_create_voucher",
    "payment_edit_voucher",
    "ledger_create_journal_entry",
    "ledger_edit_journal_entry",
    "ledger_create_settlement",
    "ledger_edit_settlement",
}


def _make_settings() -> Settings:
    return Settings(
        AUTOCOUNT_BASE_URL="https://accounting-api.autocountcloud.com",
        AUTOCOUNT_KEY_ID="test-key-id",
        AUTOCOUNT_API_KEY="test-api-key",
        AUTOCOUNT_ACCOUNT_BOOK_ID="76648",
        MCP_API_KEY="secret-mcp-token",
    )


def test_all_18_write_tools_registered() -> None:
    async def _run() -> None:
        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="k",
            api_key="a",
            account_book_id="1",
        )
        try:
            mcp = create_write_mcp_server(adapter, WriteGuard(secret_key="sec"))
            tools = await mcp.list_tools()
            assert {t.name for t in tools} == EXPECTED_WRITE_TOOLS
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_sanitize_forces_einvoice_false_and_strips_save_approve() -> None:
    raw = {
        "master": {
            "debtorCode": "300-A001",
            "submitEInvoice": True,
            "submitConsolidatedEInvoice": True,
            "submitSGEInvoice": True,
            "submitSGPeppol": True,
        },
        "details": [{"itemCode": "A1", "qty": 1}],
        "saveApprove": True,
    }
    clean = sanitize_write_payload(raw)
    assert "saveApprove" not in clean
    assert clean["master"]["submitEInvoice"] is False
    assert clean["master"]["submitConsolidatedEInvoice"] is False
    assert clean["master"]["submitSGEInvoice"] is False
    assert clean["master"]["submitSGPeppol"] is False


def test_journal_balance_check() -> None:
    validate_journal_balanced([{"accNo": "100", "dr": 50.0}, {"accNo": "200", "cr": 50.0}])
    with pytest.raises(ValueError, match="unbalanced"):
        validate_journal_balanced([{"accNo": "100", "dr": 50.0}, {"accNo": "200", "cr": 40.0}])


def test_dry_run_token_execute_idempotency_and_rmw() -> None:
    async def _run() -> None:
        requests_seen: list[tuple[str, str, dict | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content) if request.content else None
            requests_seen.append((request.method, request.url.path, body))
            if request.method == "GET" and request.url.path.endswith("/debtor"):
                return httpx.Response(
                    200,
                    json={
                        "accNo": "300-A001",
                        "companyName": "Alpha Sdn Bhd",
                        "creditTerm": "C.O.D.",
                        "currencyCode": "MYR",
                    },
                )
            if request.method == "GET" and request.url.path.endswith("/location/listing"):
                return httpx.Response(
                    200,
                    json={"data": [{"location": "HQ", "isDefault": True}], "totalCount": 1},
                )
            if request.method == "POST" and request.url.path.endswith("/account/listing"):
                return httpx.Response(
                    200,
                    json={"data": [{"accNo": "500-0000", "description": "Sales"}], "totalCount": 1},
                )
            if request.method == "GET" and request.url.path.endswith("/product"):
                return httpx.Response(
                    200,
                    json={"product": {"productCode": "A1", "productName": "Item A", "unit": "UNIT", "price": 10.0}},
                )
            if request.method == "POST" and request.url.path.endswith("/invoice"):
                return httpx.Response(
                    201,
                    headers={"Location": "/76648/invoice?docNo=IV-0009"},
                )
            if request.method == "GET" and request.url.path.endswith("/invoice"):
                return httpx.Response(
                    200,
                    json={
                        "master": {
                            "docNo": "IV-0009",
                            "debtorCode": "300-A001",
                            "description": "Old",
                            "submitEInvoice": True,
                        },
                        "details": [{"itemCode": "A1", "qty": 1}],
                    },
                )
            if request.method == "PUT" and request.url.path.endswith("/invoice"):
                return httpx.Response(200, json={"docNo": "IV-0009"})
            return httpx.Response(404)

        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="kid",
            api_key="akey",
            account_book_id="76648",
            transport=httpx.MockTransport(handler),
        )
        guard = WriteGuard(secret_key="secret-mcp-token")
        mcp = create_write_mcp_server(adapter, guard)
        tools = {t.name: t for t in mcp._tool_manager.list_tools()} if hasattr(mcp, "_tool_manager") else None
        assert tools is not None or True  # use adapter + guard directly via mcp.call_tool

        try:
            # 1. Dry-run
            res_dry = await mcp.call_tool(
                "sales_create_document",
                {
                    "type": "invoice",
                    "header": {"debtorCode": "300-A001", "submitEInvoice": True},
                    "lines": [{"itemCode": "A1", "qty": 1}],
                    "operation_id": "op-1",
                    "dry_run": True,
                },
            )
            dry_data = json.loads(res_dry.content[0].text)
            assert dry_data["status"] == "DRY_RUN"
            assert dry_data["preview"]["header"]["submitEInvoice"] is False
            assert dry_data["preview"]["header"]["salesLocation"] == "HQ"
            assert dry_data["preview"]["header"]["creditTerm"] == "C.O.D."
            assert dry_data["preview"]["lines"][0]["accNo"] == "500-0000"
            assert not any(m == "POST" and p.endswith("/invoice") for m, p, _ in requests_seen)
            token = dry_data["confirmation_token"]

            # 2. Tampered payload rejected
            with pytest.raises(Exception):
                await mcp.call_tool(
                    "sales_create_document",
                    {
                        "type": "invoice",
                        "header": {"debtorCode": "300-A999", "submitEInvoice": True},
                        "lines": [{"itemCode": "A1", "qty": 1}],
                        "operation_id": "op-1",
                        "dry_run": False,
                        "confirmation_token": token,
                    },
                )

            # 3. Execute with valid token
            res_exec = await mcp.call_tool(
                "sales_create_document",
                {
                    "type": "invoice",
                    "header": dry_data["preview"]["header"],
                    "lines": dry_data["preview"]["lines"],
                    "operation_id": "op-1",
                    "dry_run": False,
                    "confirmation_token": token,
                },
            )
            exec_data = json.loads(res_exec.content[0].text)
            assert exec_data["status"] == "SUCCEEDED"
            assert exec_data["location"] == "/76648/invoice?docNo=IV-0009"
            assert requests_seen[-1][2]["master"]["submitEInvoice"] is False

            # 4. Idempotent replay with same operation_id does NOT hit API again
            before_count = len(requests_seen)
            res_replay = await mcp.call_tool(
                "sales_create_document",
                {
                    "type": "invoice",
                    "header": dry_data["preview"]["header"],
                    "lines": dry_data["preview"]["lines"],
                    "operation_id": "op-1",
                    "dry_run": False,
                    "confirmation_token": token,
                },
            )
            replay_data = json.loads(res_replay.content[0].text)
            assert replay_data["idempotent_replay"] is True
            assert len(requests_seen) == before_count

            # 5. Read-modify-write edit
            edit_dry = await mcp.call_tool(
                "sales_edit_document",
                {
                    "type": "invoice",
                    "doc_no": "IV-0009",
                    "header_changes": {"description": "Updated"},
                    "operation_id": "op-2",
                    "dry_run": True,
                },
            )
            edit_token = json.loads(edit_dry.content[0].text)["confirmation_token"]
            edit_exec = await mcp.call_tool(
                "sales_edit_document",
                {
                    "type": "invoice",
                    "doc_no": "IV-0009",
                    "header_changes": {"description": "Updated"},
                    "operation_id": "op-2",
                    "dry_run": False,
                    "confirmation_token": edit_token,
                },
            )
            edit_data = json.loads(edit_exec.content[0].text)
            assert edit_data["status"] == "SUCCEEDED"
            assert requests_seen[-1][0] == "PUT"
            assert requests_seen[-1][2]["master"]["description"] == "Updated"
            assert requests_seen[-1][2]["master"]["submitEInvoice"] is False
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_http_write_and_write_sse_routes() -> None:
    cfg = _make_settings()
    adapter = AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={})),
    )
    app = create_app(settings=cfg, adapter=adapter)
    with TestClient(app) as client:
        assert client.post("/mcp/write", json={}).status_code == 401
        assert client.get("/write/sse").status_code == 401

        r_write = client.post(
            "/mcp/write",
            headers={
                "Authorization": "Bearer secret-mcp-token",
                "Accept": "application/json, text/event-stream",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert r_write.status_code == 200
        write_names = {t["name"] for t in r_write.json()["result"]["tools"]}
        assert write_names == EXPECTED_WRITE_TOOLS


def test_auto_increment_customer_code() -> None:
    async def _run() -> None:
        posted: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path.endswith("/debtor/listing"):
                return httpx.Response(
                    200,
                    json={"data": [{"accNo": "300-M001"}, {"AccNo": "300-0001"}], "totalCount": 2},
                )
            if request.method == "POST" and request.url.path.endswith("/debtor"):
                posted.append(json.loads(request.content))
                return httpx.Response(201, json={"accNo": posted[-1]["accNo"]})
            return httpx.Response(404)

        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="kid",
            api_key="akey",
            account_book_id="76648",
            transport=httpx.MockTransport(handler),
        )
        try:
            res = await adapter.save_customer("create", {"companyName": "ABC Trading"})
            assert res["status"] == "SUCCEEDED"
            assert posted[-1]["accNo"] == "300-0002"
            assert posted[-1]["parentAccNo"] == "300-0000"
            assert posted[-1]["creditTerm"] == "C.O.D."
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_http_draft_approve_and_cancel_endpoints() -> None:
    cfg = _make_settings()
    posted: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/debtor/listing"):
            return httpx.Response(200, json={"data": [], "totalCount": 0})
        if request.method == "POST" and request.url.path.endswith("/debtor"):
            posted.append(json.loads(request.content))
            return httpx.Response(201, json={"accNo": posted[-1]["accNo"]})
        return httpx.Response(404)

    adapter = AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=cfg, adapter=adapter)
    hdrs = {
        "Authorization": "Bearer secret-mcp-token",
        "Accept": "application/json, text/event-stream",
    }
    with TestClient(app) as client:
        # 1. Auth required
        assert client.post("/drafts/abc/approve").status_code == 401

        # 2. Issue dry-run via /mcp/write
        r_dry = client.post(
            "/mcp/write",
            headers=hdrs,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "contact_save_customer",
                    "arguments": {
                        "action": "create",
                        "payload": {"companyName": "ABC Trading"},
                        "operation_id": "op-btn-1",
                        "dry_run": True,
                    },
                },
            },
        )
        assert r_dry.status_code == 200
        dry_body = json.loads(r_dry.json()["result"]["content"][0]["text"])
        draft_id = dry_body["draft_id"]
        assert len(posted) == 0

        # 3. Deterministic approve via HTTP (no LLM)
        r_app = client.post(f"/drafts/{draft_id}/approve", headers=hdrs)
        assert r_app.status_code == 200
        app_body = r_app.json()
        assert app_body["status"] == "SUCCEEDED"
        assert app_body["tool"] == "contact_save_customer"
        assert posted[-1]["accNo"] == "300-0001"

        # 4. Single-use: second approve fails cleanly
        assert client.post(f"/drafts/{draft_id}/approve", headers=hdrs).status_code == 400

        # 5. Cancel flow
        r_dry2 = client.post(
            "/mcp/write",
            headers=hdrs,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "contact_save_customer",
                    "arguments": {
                        "action": "create",
                        "payload": {"companyName": "Cancel Co"},
                        "operation_id": "op-btn-2",
                        "dry_run": True,
                    },
                },
            },
        )
        draft_id2 = json.loads(r_dry2.json()["result"]["content"][0]["text"])["draft_id"]
        r_can = client.post(f"/drafts/{draft_id2}/cancel", headers=hdrs)
        assert r_can.status_code == 200
        assert r_can.json()["status"] == "CANCELLED"
        assert r_can.json()["existed"] is True


def test_save_product_normalizes_and_defaults() -> None:
    async def _run() -> None:
        posted: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/product/listing"):
                return httpx.Response(200, json={"data": [], "totalCount": 0})
            if request.method == "POST" and request.url.path.endswith("/product"):
                posted.append(json.loads(request.content))
                return httpx.Response(201, json={"productCode": posted[-1]["product"]["productCode"]})
            return httpx.Response(404)

        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="kid",
            api_key="akey",
            account_book_id="76648",
            transport=httpx.MockTransport(handler),
        )
        try:
            res = await adapter.save_product(
                "create",
                {"description": "Ipoh Coffee Beans", "price": 50.0},
            )
            assert res["status"] == "SUCCEEDED"
            assert res["productCode"] == "ITM-0001"
            p = posted[-1]["product"]
            assert p["productCode"] == "ITM-0001"
            assert p["productName"] == "Ipoh Coffee Beans"
            assert p["productType"] == "I"
            assert p["status"] == "A"
            assert p["unit"] == "UNIT"
        finally:
            await adapter.aclose()

    asyncio.run(_run())
