"""Per-tool JSON Schemas for MCP tools/list."""

from __future__ import annotations

from typing import Any

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "get_audit_log": {
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
            "company_id": {"type": "string", "description": "Filter by x-company-id"},
            "tool_name": {"type": "string", "description": "Filter by tool name"},
            "flagged_only": {"type": "boolean", "default": False},
        },
        "additionalProperties": False,
    },
    "get_schema": {
        "type": "object",
        "properties": {
            "entity": {
                "type": "string",
                "enum": ["invoice", "bill", "journal", "payment", "contact", "tax", "account"],
                "description": "Entity type to inspect valid tax codes, accounts, and state transitions.",
            }
        },
        "required": ["entity"],
        "additionalProperties": False,
    },
    "sales_create_document": {
        "type": "object",
        "properties": {
            "doc_type": {"type": "string", "enum": ["invoice", "quote", "credit_note"]},
            "contact_id": {"type": "string"},
            "contact_name": {"type": "string"},
            "date": {"type": "string", "description": "YYYY-MM-DD"},
            "due_date": {"type": "string", "description": "YYYY-MM-DD"},
            "status": {"type": "string", "enum": ["DRAFT", "SUBMITTED", "AUTHORISED"]},
            "line_items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "description": {"type": "string"},
                        "quantity": {"type": "number"},
                        "unit_amount": {"type": "number"},
                        "account_code": {"type": "string"},
                        "tax_type": {"type": "string"},
                    },
                    "required": ["description", "quantity", "unit_amount"],
                },
            },
            "confirmed": {"type": "boolean"},
            "approval_token": {"type": "string"},
        },
        "required": ["line_items"],
    },
    "purchase_create_document": {
        "type": "object",
        "properties": {
            "doc_type": {"type": "string", "enum": ["bill", "purchase_order", "credit_note"]},
            "contact_id": {"type": "string"},
            "contact_name": {"type": "string"},
            "date": {"type": "string"},
            "due_date": {"type": "string"},
            "status": {"type": "string", "enum": ["DRAFT", "SUBMITTED", "AUTHORISED"]},
            "line_items": {"type": "array", "items": {"type": "object"}},
            "confirmed": {"type": "boolean"},
            "approval_token": {"type": "string"},
        },
        "required": ["line_items"],
    },
    "ledger_create_journal_entry": {
        "type": "object",
        "properties": {
            "date": {"type": "string"},
            "narration": {"type": "string"},
            "status": {"type": "string", "enum": ["DRAFT", "POSTED"]},
            "journal_lines": {"type": "array", "items": {"type": "object"}},
            "confirmed": {"type": "boolean"},
            "approval_token": {"type": "string"},
        },
        "required": ["journal_lines"],
    },
}
