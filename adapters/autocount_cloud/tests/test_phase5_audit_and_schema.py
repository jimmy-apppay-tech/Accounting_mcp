"""Tests for AuditLogger, audit_get_log, and setup_get_schema."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from autocount_mcp.audit import AuditLogger
from autocount_mcp.server import create_mcp_server
from autocount_mcp.swagger_validator import SwaggerValidator


class _StubSchemaAdapter:
    async def find_lookup_data(self, lookup_type: str, **_: Any) -> dict[str, Any]:
        return {"data": [{"type": lookup_type, "value": "HQ" if lookup_type == "location" else "CASH"}]}

    async def find_accounts(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": [{"accNo": "500-0000", "types": kwargs.get("account_types")}]}


def test_audit_logger_redacts_and_queries(tmp_path: Path) -> None:
    log_file = tmp_path / "audit.jsonl"
    logger = AuditLogger(log_file)
    logger.record(
        tool_name="sales_create_document",
        mode="write",
        outcome="success",
        doc_no="I-000001",
        draft_id="abc123",
        details={"api_key": "secret-123", "amount": 100.0},
    )
    logger.record(
        tool_name="cancel_draft",
        mode="write",
        outcome="cancelled",
        draft_id="def456",
    )

    all_rows = logger.query(limit=10)
    assert len(all_rows) == 2
    assert all_rows[0]["tool_name"] == "cancel_draft"
    assert all_rows[1]["details"]["api_key"] == "[REDACTED]"
    assert all_rows[1]["details"]["amount"] == 100.0

    filtered = logger.query(tool_name="sales_create_document")
    assert len(filtered) == 1
    assert filtered[0]["doc_no"] == "I-000001"


def test_read_mcp_registers_audit_and_schema_tools(tmp_path: Path) -> None:
    logger = AuditLogger(tmp_path / "audit.jsonl")
    logger.record(tool_name="payment_create_voucher", mode="write", outcome="success", doc_no="OR-000001")
    mcp = create_mcp_server(_StubSchemaAdapter(), audit_logger=logger)  # type: ignore[arg-type]

    async def _run() -> None:
        tools = await mcp.list_tools()
        names = {t.name for t in tools}
        assert "setup_get_schema" in names
        assert "audit_get_log" in names

        schema_res = await mcp.call_tool("setup_get_schema", {"entity": "sales"})
        assert schema_res is not None

        audit_res = await mcp.call_tool("audit_get_log", {"limit": 5})
        assert audit_res is not None

    asyncio.run(_run())


def test_swagger_validator_checks_nested_and_flat_schemas() -> None:
    sv = SwaggerValidator()
    sv.load_from_dict({
        "paths": {
            "/{accountBookId}/creditor": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Creditor"}}}}
                }
            },
            "/{accountBookId}/stockadjustment": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/StockAdj"}}}}
                }
            },
        },
        "components": {
            "schemas": {
                "Creditor": {"required": ["companyName", "creditTerm"]},
                "StockAdj": {
                    "properties": {
                        "master": {"$ref": "#/components/schemas/StockAdjMaster"},
                        "details": {"type": "array", "items": {"$ref": "#/components/schemas/StockAdjDetail"}},
                    }
                },
                "StockAdjMaster": {"required": ["docDate"]},
                "StockAdjDetail": {"required": ["stockCode", "location"]},
            }
        },
    })

    assert sv.validate_post("/creditor", {"companyName": "ABC"}) == ["creditTerm"]
    assert sv.validate_post("/creditor", {"companyName": "ABC", "creditTerm": "C.O.D."}) == []
    assert sv.validate_post("/stockadjustment", {"header": {}, "lines": [{"stockCode": "C0F-01"}]}) == [
        "master.docDate",
        "line 1 location",
    ]
