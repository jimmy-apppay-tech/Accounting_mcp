"""Unit tests for the remaining 20 Read tools (reports, e-invoice) and PDF generation."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from autocount_mcp.adapters.autocount_cloud import AutoCountCloudAdapter
from autocount_mcp.config import Settings
from autocount_mcp.server import create_app


def _make_settings() -> Settings:
    return Settings(
        AUTOCOUNT_BASE_URL="https://accounting-api.autocountcloud.com",
        AUTOCOUNT_KEY_ID="test-key-id",
        AUTOCOUNT_API_KEY="test-api-key",
        AUTOCOUNT_ACCOUNT_BOOK_ID="76648",
        MCP_API_KEY="secret-mcp-token",
    )


def _mock_handler(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    if p.endswith("/companyprofile"):
        return httpx.Response(
            200,
            json={
                "companyName": "Oasis Cafe",
                "homeCurrency": "MYR",
                "registerNo": "202001012345",
                "address": "123 Jalan Kopi, KL",
            },
        )
    if p.endswith("/invoice"):
        return httpx.Response(
            200,
            json={
                "master": {
                    "docNo": "I-000001",
                    "docDate": "2026-12-16",
                    "debtorCode": "300-M001",
                    "debtorName": "Maju Jaya Sdn Bhd",
                    "currencyCode": "MYR",
                    "totalExTax": 90.0,
                    "tax": 0.0,
                    "finalTotal": 90.0,
                },
                "details": [
                    {
                        "itemCode": "COF-01",
                        "description": "Arabica Coffee Beans",
                        "qty": 2,
                        "unitPrice": 45.0,
                        "subTotal": 90.0,
                    }
                ],
            },
        )
    if p.endswith("/debtor"):
        return httpx.Response(
            200, json={"accNo": "300-M001", "companyName": "Maju Jaya Sdn Bhd"}
        )
    if p.endswith("/invoice/listing"):
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "docNo": "I-000001",
                        "docDate": "2026-12-01",
                        "dueDate": "2026-12-01",
                        "debtorCode": "300-M001",
                        "totalExTax": 100.0,
                        "tax": 0.0,
                        "finalTotal": 100.0,
                        "outstandingAmount": 100.0,
                        "cancelled": False,
                    },
                    {
                        "docNo": "I-000002",
                        "docDate": "2026-10-01",
                        "dueDate": "2026-10-15",
                        "debtorCode": "300-M001",
                        "totalExTax": 50.0,
                        "tax": 0.0,
                        "finalTotal": 50.0,
                        "outstandingAmount": 50.0,
                        "cancelled": False,
                    },
                ],
                "totalCount": 2,
            },
        )
    if p.endswith("/creditnote/listing"):
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "docNo": "CN-001",
                        "docDate": "2026-12-05",
                        "debtorCode": "300-M001",
                        "totalExTax": 20.0,
                        "tax": 0.0,
                        "finalTotal": 20.0,
                        "cancelled": False,
                    }
                ],
                "totalCount": 1,
            },
        )
    return httpx.Response(404)


def test_reports_and_einvoice_readiness() -> None:
    async def _run() -> None:
        adapter = AutoCountCloudAdapter(
            base_url="https://example.test",
            key_id="kid",
            api_key="akey",
            account_book_id="76648",
            transport=httpx.MockTransport(_mock_handler),
        )
        try:
            sales = await adapter.report_sales_summary("2026-10-01", "2026-12-31")
            assert sales["totals"]["final_total"] == 130.0  # 100 + 50 - 20

            ageing = await adapter.report_ageing("customer", "2026-12-16")
            assert ageing["buckets"]["30d"] == 100.0
            assert ageing["buckets"]["60d"] == 0.0
            assert ageing["buckets"]["90d_plus"] == 50.0
            assert ageing["total_outstanding"] == 150.0

            ready = await adapter.einvoice_check_readiness("invoice", "I-000001")
            assert ready["ready"] is True
            assert any(i["field"] == "customer.taxRegisterNo" for i in ready["issues"])

            pending = await adapter.einvoice_find_pending("invoice")
            assert pending["total_count"] == 2
        finally:
            await adapter.aclose()

    asyncio.run(_run())


def test_invoice_pdf_endpoint() -> None:
    cfg = _make_settings()
    adapter = AutoCountCloudAdapter(
        base_url=cfg.autocount_base_url,
        key_id=cfg.autocount_key_id,
        api_key=cfg.autocount_api_key,
        account_book_id=cfg.autocount_account_book_id,
        transport=httpx.MockTransport(_mock_handler),
    )
    app = create_app(settings=cfg, adapter=adapter)
    with TestClient(app) as client:
        assert client.get("/invoice/pdf?doc_no=I-000001").status_code == 401
        assert (
            client.get(
                "/invoice/pdf",
                headers={"Authorization": "Bearer secret-mcp-token"},
            ).status_code
            == 400
        )
        r_pdf = client.get(
            "/invoice/pdf?doc_no=I-000001",
            headers={"Authorization": "Bearer secret-mcp-token"},
        )
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF-")

        r_do = client.get(
            "/invoice/pdf?doc_no=I-000001&format=do",
            headers={"Authorization": "Bearer secret-mcp-token"},
        )
        assert r_do.status_code == 200
        assert r_do.headers["content-type"] == "application/pdf"
        assert r_do.content.startswith(b"%PDF-")
