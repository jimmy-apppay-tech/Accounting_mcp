"""JSON Schema definitions for Xero MCP Read & Write tools."""

from typing import Any


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


_PAGINATION = {
    "page": {"type": "integer", "description": "Page number (default 1)"},
    "limit": {"type": "integer", "description": "Items per page (max 50, default 20)"},
}
_SEARCH = {"search_text": {"type": "string", "description": "Optional search filter"}}
_WRITE_SAFETY = {
    "dry_run": {"type": "boolean", "description": "Set true to preview without saving"},
    "confirmation_token": {"type": "string", "description": "Token returned by dry_run preview"},
}

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    # Read tools (29)
    "setup_view_company_profile": {"description": "Get Xero organisation profile", "inputSchema": _obj({})},
    "setup_find_lookup_data": {
        "description": "List tracking categories, bank payment methods, or doc formats (location & sales_agent unsupported)",
        "inputSchema": _obj({"type": {"type": "string", "enum": ["area", "department", "payment_method", "doc_number_format"]}, **_PAGINATION}, ["type"]),
    },
    "setup_find_accounts": {"description": "Search Xero chart of accounts", "inputSchema": _obj({**_SEARCH, **_PAGINATION})},
    "setup_find_tax_entities": {"description": "List Xero tax rates", "inputSchema": _obj({**_PAGINATION})},
    "setup_view_tax_entity": {"description": "Get details of a Xero tax rate", "inputSchema": _obj({"tax_type": {"type": "string"}}, ["tax_type"])},
    "contact_find_customers": {"description": "List Xero customers", "inputSchema": _obj({**_SEARCH, **_PAGINATION})},
    "contact_view_customer": {"description": "Get Xero customer details by ContactID or code", "inputSchema": _obj({"code": {"type": "string"}}, ["code"])},
    "contact_find_suppliers": {"description": "List Xero suppliers", "inputSchema": _obj({**_SEARCH, **_PAGINATION})},
    "contact_view_supplier": {"description": "Get Xero supplier details by ContactID or code", "inputSchema": _obj({"code": {"type": "string"}}, ["code"])},
    "stock_find_products": {"description": "List Xero items/products", "inputSchema": _obj({**_SEARCH, **_PAGINATION})},
    "stock_view_product": {"description": "Get Xero item/product details", "inputSchema": _obj({"code": {"type": "string"}}, ["code"])},
    "stock_check_balance": {"description": "Check company-wide stock balance for tracked items (location unsupported)", "inputSchema": _obj({"codes": {"type": "array", "items": {"type": "string"}}})},
    "sales_find_documents": {"description": "List sales quotations, invoices, or credit notes", "inputSchema": _obj({"type": {"type": "string", "enum": ["invoice", "quotation", "credit_note"]}, **_PAGINATION})},
    "sales_view_document": {"description": "Get sales document details", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "quotation", "credit_note"]}}, ["doc_no"])},
    "sales_view_document_settlements": {"description": "Get payments and credit note allocations for a sales document", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "credit_note"]}}, ["doc_no"])},
    "purchase_find_documents": {"description": "List purchase orders, bills/invoices, or supplier credit notes", "inputSchema": _obj({"type": {"type": "string", "enum": ["invoice", "order", "return"]}, **_PAGINATION})},
    "purchase_view_document": {"description": "Get purchase document details", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "order", "return"]}}, ["doc_no"])},
    "purchase_view_document_settlements": {"description": "Get payments and allocations for a purchase document", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "return"]}}, ["doc_no"])},
    "payment_find_vouchers": {"description": "List payments or bank transactions", "inputSchema": _obj({"type": {"type": "string", "enum": ["payment", "bank_transaction"]}, **_PAGINATION})},
    "payment_view_voucher": {"description": "Get payment or bank transaction details", "inputSchema": _obj({"voucher_no": {"type": "string"}, "type": {"type": "string", "enum": ["payment", "bank_transaction"]}}, ["voucher_no"])},
    "payment_view_voucher_settlements": {"description": "Get settlement links for a payment", "inputSchema": _obj({"voucher_no": {"type": "string"}}, ["voucher_no"])},
    "ledger_find_journal_entries": {"description": "List manual journal entries", "inputSchema": _obj({**_PAGINATION})},
    "ledger_view_journal_entry": {"description": "Get manual journal entry details", "inputSchema": _obj({"doc_no": {"type": "string"}}, ["doc_no"])},
    "ledger_find_outstanding_items": {"description": "List unpaid authorised customer or supplier invoices", "inputSchema": _obj({"party_type": {"type": "string", "enum": ["customer", "supplier"]}, **_PAGINATION})},
    "ledger_find_settlements": {"description": "List payment settlements", "inputSchema": _obj({**_PAGINATION})},
    "ledger_view_settlement": {"description": "Get payment settlement details", "inputSchema": _obj({"settlement_id": {"type": "string"}}, ["settlement_id"])},
    "report_sales_summary": {"description": "Generate server-computed sales summary report", "inputSchema": _obj({})},
    "report_purchase_summary": {"description": "Generate server-computed purchase summary report", "inputSchema": _obj({})},
    "report_ageing": {"description": "Generate Aged Receivables or Aged Payables report", "inputSchema": _obj({"party_type": {"type": "string", "enum": ["customer", "supplier"]}, "as_of": {"type": "string", "description": "YYYY-MM-DD"}})},
    "report_profit_and_loss": {"description": "Generate Xero Profit & Loss report", "inputSchema": _obj({"fromDate": {"type": "string", "description": "YYYY-MM-DD"}, "toDate": {"type": "string", "description": "YYYY-MM-DD"}})},
    "report_balance_sheet": {"description": "Generate Xero Balance Sheet report", "inputSchema": _obj({"date": {"type": "string", "description": "YYYY-MM-DD"}})},
    # Write tools (16)
    "setup_save_tax_entity": {"description": "Create or update a Xero tax rate", "inputSchema": _obj({"name": {"type": "string"}, "tax_type": {"type": "string"}, "components": {"type": "array"}, **_WRITE_SAFETY}, ["name"])},
    "contact_save_customer": {"description": "Create or update a Xero customer", "inputSchema": _obj({"company_name": {"type": "string"}, "code": {"type": "string"}, "email": {"type": "string"}, "currency_code": {"type": "string"}, "contact_id": {"type": "string"}, **_WRITE_SAFETY}, ["company_name"])},
    "contact_save_supplier": {"description": "Create or update a Xero supplier", "inputSchema": _obj({"company_name": {"type": "string"}, "code": {"type": "string"}, "email": {"type": "string"}, "currency_code": {"type": "string"}, "contact_id": {"type": "string"}, **_WRITE_SAFETY}, ["company_name"])},
    "stock_save_product": {"description": "Create or update a Xero item/product", "inputSchema": _obj({"product_code": {"type": "string"}, "product_name": {"type": "string"}, "description": {"type": "string"}, "price": {"type": "number"}, "is_tracked": {"type": "boolean"}, **_WRITE_SAFETY}, ["product_code", "product_name"])},
    "sales_create_document": {"description": "Create a sales invoice, quotation, or credit note", "inputSchema": _obj({"customer_code": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "quotation", "credit_note"]}, "doc_date": {"type": "string"}, "due_date": {"type": "string"}, "lines": {"type": "array"}, **_WRITE_SAFETY}, ["customer_code", "lines"])},
    "sales_edit_document": {"description": "Edit an existing sales document", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "quotation", "credit_note"]}, "lines": {"type": "array"}, "updated_date_utc": {"type": "string"}, **_WRITE_SAFETY}, ["doc_no"])},
    "sales_set_quotation_status": {"description": "Update a Xero quote status", "inputSchema": _obj({"doc_no": {"type": "string"}, "status": {"type": "string", "enum": ["DRAFT", "SENT", "ACCEPTED", "DECLINED"]}, **_WRITE_SAFETY}, ["doc_no", "status"])},
    "purchase_create_document": {"description": "Create a purchase order, bill, or supplier credit note", "inputSchema": _obj({"supplier_code": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "order", "return"]}, "doc_date": {"type": "string"}, "due_date": {"type": "string"}, "lines": {"type": "array"}, **_WRITE_SAFETY}, ["supplier_code", "lines"])},
    "purchase_edit_document": {"description": "Edit an existing purchase document", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "order", "return"]}, "lines": {"type": "array"}, "updated_date_utc": {"type": "string"}, **_WRITE_SAFETY}, ["doc_no"])},
    "purchase_set_order_status": {"description": "Update a Xero purchase order status", "inputSchema": _obj({"doc_no": {"type": "string"}, "status": {"type": "string", "enum": ["DRAFT", "SUBMITTED", "AUTHORISED", "BILLED"]}, **_WRITE_SAFETY}, ["doc_no", "status"])},
    "payment_create_voucher": {"description": "Create a payment or bank transaction", "inputSchema": _obj({"type": {"type": "string", "enum": ["payment", "bank_transaction"]}, "bank_account_code": {"type": "string"}, "invoice_no": {"type": "string"}, "amount": {"type": "number"}, "date": {"type": "string"}, "contact_name": {"type": "string"}, "lines": {"type": "array"}, **_WRITE_SAFETY}, ["bank_account_code"])},
    "payment_edit_voucher": {"description": "Edit a bank transaction", "inputSchema": _obj({"voucher_no": {"type": "string"}, "type": {"type": "string"}, "lines": {"type": "array"}, "updated_date_utc": {"type": "string"}, **_WRITE_SAFETY}, ["voucher_no"])},
    "ledger_create_journal_entry": {"description": "Create a manual journal entry", "inputSchema": _obj({"narration": {"type": "string"}, "date": {"type": "string"}, "lines": {"type": "array"}, **_WRITE_SAFETY}, ["narration", "lines"])},
    "ledger_edit_journal_entry": {"description": "Edit a manual journal entry", "inputSchema": _obj({"doc_no": {"type": "string"}, "narration": {"type": "string"}, "lines": {"type": "array"}, "updated_date_utc": {"type": "string"}, **_WRITE_SAFETY}, ["doc_no"])},
    "ledger_create_settlement": {"description": "Allocate a credit note to an invoice", "inputSchema": _obj({"credit_note_id": {"type": "string"}, "invoice_id": {"type": "string"}, "amount": {"type": "number"}, **_WRITE_SAFETY}, ["credit_note_id", "invoice_id", "amount"])},
    "ledger_edit_settlement": {"description": "Reverse and recreate a credit note allocation", "inputSchema": _obj({"credit_note_id": {"type": "string"}, "allocation_id": {"type": "string"}, "invoice_id": {"type": "string"}, "amount": {"type": "number"}, **_WRITE_SAFETY}, ["credit_note_id", "allocation_id", "invoice_id", "amount"])},
    # Destructive tools (4)
    "sales_cancel_document": {"description": "Void/delete a sales invoice, quotation, or credit note", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "quotation", "credit_note"]}, **_WRITE_SAFETY}, ["doc_no"])},
    "purchase_cancel_document": {"description": "Void/delete a purchase order, bill, or supplier credit note", "inputSchema": _obj({"doc_no": {"type": "string"}, "type": {"type": "string", "enum": ["invoice", "order", "return"]}, **_WRITE_SAFETY}, ["doc_no"])},
    "payment_cancel_voucher": {"description": "Delete/void a payment or bank transaction", "inputSchema": _obj({"voucher_no": {"type": "string"}, "type": {"type": "string", "enum": ["payment", "bank_transaction"]}, **_WRITE_SAFETY}, ["voucher_no"])},
    "ledger_cancel_journal_entry": {"description": "Void a manual journal entry", "inputSchema": _obj({"doc_no": {"type": "string"}, **_WRITE_SAFETY}, ["doc_no"])},
}
