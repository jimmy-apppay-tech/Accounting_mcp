"""Destructive Xero MCP tools (void/delete) with dry_run preview and confirmation_token."""

from typing import Any

from tools_write import _verify_or_preview
from xero_client import XeroClient


def sales_cancel_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("sales_cancel_document", args, f"Void/cancel sales {doc_type} {doc_no}"):
        return preview
    if doc_type == "quotation":
        return client.request("POST", f"/Quotes/{doc_no}", body={"Quotes": [{"QuoteID": doc_no, "Status": "DELETED"}]})
    if doc_type == "credit_note":
        return client.request("POST", f"/CreditNotes/{doc_no}", body={"CreditNotes": [{"CreditNoteID": doc_no, "Status": "VOIDED"}]})
    return client.request("POST", f"/Invoices/{doc_no}", body={"Invoices": [{"InvoiceID": doc_no, "Status": "VOIDED"}]})


def purchase_cancel_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("purchase_cancel_document", args, f"Void/cancel purchase {doc_type} {doc_no}"):
        return preview
    if doc_type == "order":
        return client.request("POST", f"/PurchaseOrders/{doc_no}", body={"PurchaseOrders": [{"PurchaseOrderID": doc_no, "Status": "DELETED"}]})
    if doc_type == "return":
        return client.request("POST", f"/CreditNotes/{doc_no}", body={"CreditNotes": [{"CreditNoteID": doc_no, "Status": "VOIDED"}]})
    return client.request("POST", f"/Invoices/{doc_no}", body={"Invoices": [{"InvoiceID": doc_no, "Status": "VOIDED"}]})


def payment_cancel_voucher(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "payment")
    voucher_no = args["voucher_no"]
    if preview := _verify_or_preview("payment_cancel_voucher", args, f"Delete/void {kind} {voucher_no}"):
        return preview
    if kind == "bank_transaction":
        return client.request("POST", f"/BankTransactions/{voucher_no}", body={"BankTransactions": [{"BankTransactionID": voucher_no, "Status": "DELETED"}]})
    return client.request("POST", f"/Payments/{voucher_no}", body={"Payments": [{"PaymentID": voucher_no, "Status": "DELETED"}]})


def ledger_cancel_journal_entry(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_no = args["doc_no"]
    if preview := _verify_or_preview("ledger_cancel_journal_entry", args, f"Void manual journal {doc_no}"):
        return preview
    return client.request("POST", f"/ManualJournals/{doc_no}", body={"ManualJournals": [{"ManualJournalID": doc_no, "Status": "VOIDED"}]})


DESTRUCTIVE_TOOLS = {
    "sales_cancel_document": sales_cancel_document,
    "purchase_cancel_document": purchase_cancel_document,
    "payment_cancel_voucher": payment_cancel_voucher,
    "ledger_cancel_journal_entry": ledger_cancel_journal_entry,
}
