"""Write Xero MCP tools with dry_run preview, confirmation_token, and UpdatedDateUTC concurrency."""

import hashlib
import hmac
import json
import os
from typing import Any

from xero_client import XeroClient

_CONFIRM_SECRET = os.getenv("MCP_CONFIRM_SECRET", "xero-mcp-dev-secret").encode("utf-8")


def _make_confirmation_token(tool: str, args: dict[str, Any]) -> str:
    clean_args = {k: v for k, v in args.items() if k not in ("dry_run", "confirmation_token")}
    payload = json.dumps({"tool": tool, "args": clean_args}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(_CONFIRM_SECRET, payload, hashlib.sha256).hexdigest()[:24]


def _verify_or_preview(tool: str, args: dict[str, Any], summary: str) -> dict[str, Any] | None:
    """Return a dry_run preview dict if dry_run=True or confirmation_token is missing/invalid; None if approved."""
    expected = _make_confirmation_token(tool, args)
    if args.get("dry_run") or args.get("confirmation_token") != expected:
        return {
            "dry_run": True,
            "tool": tool,
            "summary": summary,
            "confirmation_token": expected,
            "message": "Preview only. Re-run with dry_run=false and this confirmation_token to execute.",
        }
    return None


def _check_concurrency(existing: dict[str, Any], args: dict[str, Any]) -> None:
    expected_utc = args.get("updated_date_utc")
    actual_utc = existing.get("UpdatedDateUTC")
    if expected_utc and actual_utc and expected_utc != actual_utc:
        raise ValueError(f"Concurrency conflict: expected UpdatedDateUTC={expected_utc}, got {actual_utc}")


def setup_save_tax_entity(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if preview := _verify_or_preview("setup_save_tax_entity", args, f"Save tax rate {args.get('name')}"):
        return preview
    payload = {"TaxRates": [{"Name": args["name"], "TaxType": args.get("tax_type"), "TaxComponents": args.get("components", [])}]}
    return client.request("POST", "/TaxRates", json_body=payload)


def _save_contact(client: XeroClient, tool: str, args: dict[str, Any], is_customer: bool) -> dict[str, Any]:
    if preview := _verify_or_preview(tool, args, f"Save contact {args.get('company_name')}"):
        return preview
    body: dict[str, Any] = {
        "Name": args["company_name"],
        "ContactNumber": args.get("code"),
        "EmailAddress": args.get("email"),
        "DefaultCurrency": args.get("currency_code"),
        "IsCustomer": is_customer,
        "IsSupplier": not is_customer,
    }
    if args.get("contact_id"):
        body["ContactID"] = args["contact_id"]
    return client.request("POST", "/Contacts", json_body={"Contacts": [body]})


def contact_save_customer(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    return _save_contact(client, "contact_save_customer", args, is_customer=True)


def contact_save_supplier(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    return _save_contact(client, "contact_save_supplier", args, is_customer=False)


def stock_save_product(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if preview := _verify_or_preview("stock_save_product", args, f"Save item {args.get('product_code')}"):
        return preview
    item = {
        "Code": args["product_code"],
        "Name": args["product_name"],
        "Description": args.get("description"),
        "IsTrackedAsInventory": args.get("is_tracked", False),
    }
    if args.get("price") is not None:
        item["SalesDetails"] = {"UnitPrice": args["price"]}
    return client.request("POST", "/Items", json_body={"Items": [item]})


def _sales_endpoint(doc_type: str) -> tuple[str, str]:
    if doc_type == "quotation":
        return "/Quotes", "Quotes"
    if doc_type == "credit_note":
        return "/CreditNotes", "CreditNotes"
    return "/Invoices", "Invoices"


def sales_create_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    if preview := _verify_or_preview("sales_create_document", args, f"Create sales {doc_type} for {args.get('customer_code')}"):
        return preview
    endpoint, root = _sales_endpoint(doc_type)
    doc: dict[str, Any] = {
        "Contact": {"Name": args["customer_code"]},
        "LineItems": args.get("lines", []),
        "Date": args.get("doc_date"),
        "DueDate": args.get("due_date"),
    }
    if doc_type == "invoice":
        doc["Type"] = "ACCREC"
    elif doc_type == "credit_note":
        doc["Type"] = "ACCRECCREDIT"
    return client.request("POST", endpoint, json_body={root: [doc]})


def sales_edit_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("sales_edit_document", args, f"Edit sales {doc_type} {doc_no}"):
        return preview
    endpoint, root = _sales_endpoint(doc_type)
    existing = (client.request("GET", f"{endpoint}/{doc_no}").get(root) or [{}])[0]
    _check_concurrency(existing, args)
    doc = {"LineItems": args.get("lines", existing.get("LineItems", []))}
    if doc_type == "quotation":
        doc["QuoteID"] = existing.get("QuoteID", doc_no)
    elif doc_type == "credit_note":
        doc["CreditNoteID"] = existing.get("CreditNoteID", doc_no)
    else:
        doc["InvoiceID"] = existing.get("InvoiceID", doc_no)
    return client.request("POST", f"{endpoint}/{doc_no}", json_body={root: [doc]})


def sales_set_quotation_status(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_no = args["doc_no"]
    status = args["status"]
    if preview := _verify_or_preview("sales_set_quotation_status", args, f"Set quotation {doc_no} status to {status}"):
        return preview
    return client.request("POST", f"/Quotes/{doc_no}", json_body={"Quotes": [{"QuoteID": doc_no, "Status": status}]})


def _purchase_endpoint(doc_type: str) -> tuple[str, str]:
    if doc_type == "order":
        return "/PurchaseOrders", "PurchaseOrders"
    if doc_type == "return":
        return "/CreditNotes", "CreditNotes"
    return "/Invoices", "Invoices"


def purchase_create_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    if preview := _verify_or_preview("purchase_create_document", args, f"Create purchase {doc_type} for {args.get('supplier_code')}"):
        return preview
    endpoint, root = _purchase_endpoint(doc_type)
    doc: dict[str, Any] = {
        "Contact": {"Name": args["supplier_code"]},
        "LineItems": args.get("lines", []),
        "Date": args.get("doc_date"),
        "DueDate": args.get("due_date"),
    }
    if doc_type == "invoice":
        doc["Type"] = "ACCPAY"
    elif doc_type == "return":
        doc["Type"] = "ACCPAYCREDIT"
    return client.request("POST", endpoint, json_body={root: [doc]})


def purchase_edit_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("purchase_edit_document", args, f"Edit purchase {doc_type} {doc_no}"):
        return preview
    endpoint, root = _purchase_endpoint(doc_type)
    existing = (client.request("GET", f"{endpoint}/{doc_no}").get(root) or [{}])[0]
    _check_concurrency(existing, args)
    doc = {"LineItems": args.get("lines", existing.get("LineItems", []))}
    if doc_type == "order":
        doc["PurchaseOrderID"] = existing.get("PurchaseOrderID", doc_no)
    elif doc_type == "return":
        doc["CreditNoteID"] = existing.get("CreditNoteID", doc_no)
    else:
        doc["InvoiceID"] = existing.get("InvoiceID", doc_no)
    return client.request("POST", f"{endpoint}/{doc_no}", json_body={root: [doc]})


def purchase_set_order_status(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_no = args["doc_no"]
    status = args["status"]
    if preview := _verify_or_preview("purchase_set_order_status", args, f"Set purchase order {doc_no} status to {status}"):
        return preview
    return client.request("POST", f"/PurchaseOrders/{doc_no}", json_body={"PurchaseOrders": [{"PurchaseOrderID": doc_no, "Status": status}]})


def payment_create_voucher(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "payment")
    if preview := _verify_or_preview("payment_create_voucher", args, f"Create {kind} voucher"):
        return preview
    if kind == "bank_transaction":
        tx = {
            "Type": args.get("tx_type", "SPEND"),
            "Contact": {"Name": args["contact_name"]},
            "BankAccount": {"Code": args["bank_account_code"]},
            "LineItems": args.get("lines", []),
        }
        return client.request("POST", "/BankTransactions", json_body={"BankTransactions": [tx]})
    payment = {
        "Invoice": {"InvoiceNumber": args["invoice_no"]},
        "Account": {"Code": args["bank_account_code"]},
        "Date": args.get("date"),
        "Amount": args["amount"],
    }
    return client.request("POST", "/Payments", json_body={"Payments": [payment]})


def payment_edit_voucher(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "bank_transaction")
    voucher_no = args["voucher_no"]
    if preview := _verify_or_preview("payment_edit_voucher", args, f"Edit {kind} {voucher_no}"):
        return preview
    if kind != "bank_transaction":
        raise ValueError("Xero Payments cannot be edited directly; reverse (DELETE/DELETED) and recreate instead.")
    existing = (client.request("GET", f"/BankTransactions/{voucher_no}").get("BankTransactions") or [{}])[0]
    _check_concurrency(existing, args)
    tx = {"BankTransactionID": existing.get("BankTransactionID", voucher_no), "LineItems": args.get("lines", existing.get("LineItems", []))}
    return client.request("POST", f"/BankTransactions/{voucher_no}", json_body={"BankTransactions": [tx]})


def ledger_create_journal_entry(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if preview := _verify_or_preview("ledger_create_journal_entry", args, f"Create manual journal: {args.get('narration')}"):
        return preview
    journal = {"Narration": args["narration"], "Date": args.get("date"), "JournalLines": args.get("lines", [])}
    return client.request("POST", "/ManualJournals", json_body={"ManualJournals": [journal]})


def ledger_edit_journal_entry(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("ledger_edit_journal_entry", args, f"Edit manual journal {doc_no}"):
        return preview
    existing = (client.request("GET", f"/ManualJournals/{doc_no}").get("ManualJournals") or [{}])[0]
    _check_concurrency(existing, args)
    journal = {"ManualJournalID": existing.get("ManualJournalID", doc_no), "Narration": args.get("narration", existing.get("Narration")), "JournalLines": args.get("lines", existing.get("JournalLines", []))}
    return client.request("POST", f"/ManualJournals/{doc_no}", json_body={"ManualJournals": [journal]})


def ledger_create_settlement(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if preview := _verify_or_preview("ledger_create_settlement", args, f"Allocate credit note {args.get('credit_note_id')} to invoice {args.get('invoice_id')}"):
        return preview
    alloc = {"Invoice": {"InvoiceID": args["invoice_id"]}, "Amount": args["amount"]}
    return client.request("PUT", f"/CreditNotes/{args['credit_note_id']}/Allocations", json_body={"Allocations": [alloc]})


def ledger_edit_settlement(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if preview := _verify_or_preview("ledger_edit_settlement", args, f"Edit allocation {args.get('allocation_id')} on credit note {args.get('credit_note_id')}"):
        return preview
    client.request("DELETE", f"/CreditNotes/{args['credit_note_id']}/Allocations/{args['allocation_id']}")
    alloc = {"Invoice": {"InvoiceID": args["invoice_id"]}, "Amount": args["amount"]}
    return client.request("PUT", f"/CreditNotes/{args['credit_note_id']}/Allocations", json_body={"Allocations": [alloc]})


WRITE_TOOLS = {
    "setup_save_tax_entity": setup_save_tax_entity,
    "contact_save_customer": contact_save_customer,
    "contact_save_supplier": contact_save_supplier,
    "stock_save_product": stock_save_product,
    "sales_create_document": sales_create_document,
    "sales_edit_document": sales_edit_document,
    "sales_set_quotation_status": sales_set_quotation_status,
    "purchase_create_document": purchase_create_document,
    "purchase_edit_document": purchase_edit_document,
    "purchase_set_order_status": purchase_set_order_status,
    "payment_create_voucher": payment_create_voucher,
    "payment_edit_voucher": payment_edit_voucher,
    "ledger_create_journal_entry": ledger_create_journal_entry,
    "ledger_edit_journal_entry": ledger_edit_journal_entry,
    "ledger_create_settlement": ledger_create_settlement,
    "ledger_edit_settlement": ledger_edit_settlement,
}
