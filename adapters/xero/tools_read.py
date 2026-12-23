"""Read-only Xero MCP tools following Xero_MCP_SPEC.md."""

from typing import Any
from xero_client import XeroClient

EXCLUDED_TOOLS = {
    "stock_find_documents",
    "stock_view_document",
    "stock_create_document",
    "stock_edit_document",
    "stock_cancel_document",
    "ledger_view_journal_entry_settlements",
    "einvoice_view_status",
    "einvoice_check_readiness",
    "einvoice_find_pending",
}


class UnsupportedError(Exception):
    """Raised when an operation is not supported by Xero's standard Accounting API."""


def _paginate(items: list[dict[str, Any]], args: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(args.get("page", 1)))
    limit = min(50, max(1, int(args.get("limit", 20))))
    start = (page - 1) * limit
    return {"data": items[start : start + limit], "total_count": len(items)}


def setup_view_company_profile(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Organisation")
    org = (res.get("Organisations") or [{}])[0]
    return {
        "company_name": org.get("Name"),
        "legal_name": org.get("LegalName"),
        "register_no": org.get("RegistrationNumber"),
        "tax_register_no": org.get("TaxNumber"),
        "home_currency": org.get("BaseCurrency"),
        "address": org.get("Addresses", []),
    }


def setup_find_lookup_data(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type")
    if kind in ("location", "sales_agent"):
        raise UnsupportedError(
            f"Xero standard Accounting API does not support '{kind}' master records."
        )
    if kind in ("area", "department"):
        res = client.request("GET", "/TrackingCategories")
        rows = []
        for cat in res.get("TrackingCategories", []):
            for opt in cat.get("Options", []):
                rows.append({"category": cat.get("Name"), "code": opt.get("TrackingOptionID"), "name": opt.get("Name"), "status": opt.get("Status")})
        return _paginate(rows, args)
    if kind == "payment_method":
        res = client.request("GET", "/Accounts", params={"where": 'Type=="BANK"'})
        rows = [{"code": a.get("Code"), "name": a.get("Name"), "bank_account": a.get("BankAccountNumber")} for a in res.get("Accounts", [])]
        return _paginate(rows, args)
    if kind == "doc_number_format":
        res = client.request("GET", "/Organisation")
        org = (res.get("Organisations") or [{}])[0]
        return _paginate([{"name": "Organisation", "short_code": org.get("ShortCode")}], args)
    raise ValueError(f"Unknown lookup type: {kind}")


def setup_find_accounts(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Accounts")
    search = (args.get("search_text") or "").lower()
    rows = []
    for a in res.get("Accounts", []):
        if search and search not in (a.get("Name") or "").lower() and search not in (a.get("Code") or "").lower():
            continue
        rows.append({
            "account_no": a.get("Code"),
            "description": a.get("Name"),
            "acc_type": a.get("Class"),
            "special_acc_type": a.get("Type"),
            "status": a.get("Status"),
        })
    return _paginate(rows, args)


def setup_find_tax_entities(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/TaxRates")
    rows = [
        {"tax_type": t.get("TaxType"), "name": t.get("Name"), "effective_rate": t.get("EffectiveRate"), "status": t.get("Status")}
        for t in res.get("TaxRates", [])
    ]
    return _paginate(rows, args)


def setup_view_tax_entity(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    tax_type = args["tax_type"]
    res = client.request("GET", "/TaxRates", params={"where": f'TaxType=="{tax_type}"'})
    t = (res.get("TaxRates") or [{}])[0]
    return {
        "tax_type": t.get("TaxType"),
        "name": t.get("Name"),
        "effective_rate": t.get("EffectiveRate"),
        "display_tax_rate": t.get("DisplayTaxRate"),
        "status": t.get("Status"),
        "can_apply_to_assets": t.get("CanApplyToAssets"),
        "can_apply_to_equity": t.get("CanApplyToEquity"),
        "can_apply_to_expenses": t.get("CanApplyToExpenses"),
        "can_apply_to_liabilities": t.get("CanApplyToLiabilities"),
        "can_apply_to_revenue": t.get("CanApplyToRevenue"),
    }


def contact_find_customers(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Contacts", params={"where": "IsCustomer==true"})
    search = (args.get("search_text") or "").lower()
    rows = []
    for c in res.get("Contacts", []):
        if search and search not in (c.get("Name") or "").lower():
            continue
        rows.append({
            "code": c.get("ContactNumber") or c.get("ContactID"),
            "company_name": c.get("Name"),
            "currency_code": c.get("DefaultCurrency"),
            "is_active": c.get("ContactStatus") == "ACTIVE",
        })
    return _paginate(rows, args)


def contact_view_customer(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    code = args["code"]
    res = client.request("GET", f"/Contacts/{code}")
    c = (res.get("Contacts") or [{}])[0]
    return {
        "code": c.get("ContactNumber") or c.get("ContactID"),
        "company_name": c.get("Name"),
        "currency_code": c.get("DefaultCurrency"),
        "email": c.get("EmailAddress"),
        "address": c.get("Addresses", []),
    }


def contact_find_suppliers(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Contacts", params={"where": "IsSupplier==true"})
    search = (args.get("search_text") or "").lower()
    rows = []
    for c in res.get("Contacts", []):
        if search and search not in (c.get("Name") or "").lower():
            continue
        rows.append({
            "code": c.get("ContactNumber") or c.get("ContactID"),
            "company_name": c.get("Name"),
            "currency_code": c.get("DefaultCurrency"),
            "is_active": c.get("ContactStatus") == "ACTIVE",
        })
    return _paginate(rows, args)


def contact_view_supplier(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    return contact_view_customer(client, args)


def stock_find_products(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Items")
    search = (args.get("search_text") or "").lower()
    rows = []
    for i in res.get("Items", []):
        if search and search not in (i.get("Name") or "").lower() and search not in (i.get("Code") or "").lower():
            continue
        rows.append({
            "product_code": i.get("Code"),
            "product_name": i.get("Name"),
            "product_type": "inventory_product" if i.get("IsTrackedAsInventory") else "non_inventory_product",
            "price": (i.get("SalesDetails") or {}).get("UnitPrice"),
            "is_tracked": i.get("IsTrackedAsInventory", False),
        })
    return _paginate(rows, args)


def stock_view_product(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    code = args["code"]
    res = client.request("GET", f"/Items/{code}")
    i = (res.get("Items") or [{}])[0]
    return {
        "product_code": i.get("Code"),
        "product_name": i.get("Name"),
        "description": i.get("Description"),
        "is_tracked": i.get("IsTrackedAsInventory", False),
        "qty_on_hand": i.get("QuantityOnHand"),
        "total_cost_pool": i.get("TotalCostPool"),
        "sales_details": i.get("SalesDetails"),
        "purchase_details": i.get("PurchaseDetails"),
    }


def stock_check_balance(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    if args.get("location"):
        raise UnsupportedError(
            "Xero Items.QuantityOnHand is company-wide only; warehouse/location split is not supported."
        )
    codes = set(args.get("codes") or [])
    res = client.request("GET", "/Items")
    rows = []
    for i in res.get("Items", []):
        if codes and i.get("Code") not in codes:
            continue
        rows.append({
            "stock_code": i.get("Code"),
            "qty": i.get("QuantityOnHand"),
            "total_cost_pool": i.get("TotalCostPool"),
        })
    return {"data": rows}


def sales_find_documents(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    if doc_type == "quotation":
        res = client.request("GET", "/Quotes")
        items = res.get("Quotes", [])
        rows = [{"doc_no": q.get("QuoteNumber"), "doc_date": q.get("DateString"), "customer_code": (q.get("Contact") or {}).get("Name"), "final_total": q.get("Total"), "document_status": q.get("Status")} for q in items]
    elif doc_type == "credit_note":
        res = client.request("GET", "/CreditNotes", params={"where": 'Type=="ACCRECCREDIT"'})
        items = res.get("CreditNotes", [])
        rows = [{"doc_no": c.get("CreditNoteNumber"), "doc_date": c.get("DateString"), "customer_code": (c.get("Contact") or {}).get("Name"), "final_total": c.get("Total"), "document_status": c.get("Status")} for c in items]
    else:
        res = client.request("GET", "/Invoices", params={"where": 'Type=="ACCREC"'})
        items = res.get("Invoices", [])
        rows = [{"doc_no": inv.get("InvoiceNumber"), "doc_date": inv.get("DateString"), "customer_code": (inv.get("Contact") or {}).get("Name"), "final_total": inv.get("Total"), "outstanding_amount": inv.get("AmountDue"), "due_date": inv.get("DueDateString"), "currency_code": inv.get("CurrencyCode"), "document_status": inv.get("Status")} for inv in items]
    return _paginate(rows, args)


def sales_view_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_id = args["doc_no"]
    if doc_type == "quotation":
        res = client.request("GET", f"/Quotes/{doc_id}")
        return (res.get("Quotes") or [{}])[0]
    if doc_type == "credit_note":
        res = client.request("GET", f"/CreditNotes/{doc_id}")
        return (res.get("CreditNotes") or [{}])[0]
    res = client.request("GET", f"/Invoices/{doc_id}")
    return (res.get("Invoices") or [{}])[0]


def sales_view_document_settlements(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_id = args["doc_no"]
    if doc_type == "credit_note":
        res = client.request("GET", f"/CreditNotes/{doc_id}")
        doc = (res.get("CreditNotes") or [{}])[0]
        return {"doc_no": doc.get("CreditNoteNumber"), "allocations": doc.get("Allocations", []), "payments": doc.get("Payments", [])}
    res = client.request("GET", f"/Invoices/{doc_id}")
    doc = (res.get("Invoices") or [{}])[0]
    return {"doc_no": doc.get("InvoiceNumber"), "payments": doc.get("Payments", []), "credit_notes": doc.get("CreditNotes", []), "prepayments": doc.get("Prepayments", []), "overpayments": doc.get("Overpayments", [])}


def purchase_find_documents(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    if doc_type == "order":
        res = client.request("GET", "/PurchaseOrders")
        items = res.get("PurchaseOrders", [])
        rows = [{"doc_no": p.get("PurchaseOrderNumber"), "doc_date": p.get("DateString"), "supplier_code": (p.get("Contact") or {}).get("Name"), "final_total": p.get("Total"), "document_status": p.get("Status")} for p in items]
    elif doc_type == "return":
        res = client.request("GET", "/CreditNotes", params={"where": 'Type=="ACCPAYCREDIT"'})
        items = res.get("CreditNotes", [])
        rows = [{"doc_no": c.get("CreditNoteNumber"), "doc_date": c.get("DateString"), "supplier_code": (c.get("Contact") or {}).get("Name"), "final_total": c.get("Total"), "document_status": c.get("Status")} for c in items]
    else:
        res = client.request("GET", "/Invoices", params={"where": 'Type=="ACCPAY"'})
        items = res.get("Invoices", [])
        rows = [{"doc_no": inv.get("InvoiceNumber"), "doc_date": inv.get("DateString"), "supplier_code": (inv.get("Contact") or {}).get("Name"), "final_total": inv.get("Total"), "due_date": inv.get("DueDateString"), "currency_code": inv.get("CurrencyCode"), "document_status": inv.get("Status")} for inv in items]
    return _paginate(rows, args)


def purchase_view_document(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_id = args["doc_no"]
    if doc_type == "order":
        res = client.request("GET", f"/PurchaseOrders/{doc_id}")
        return (res.get("PurchaseOrders") or [{}])[0]
    if doc_type == "return":
        res = client.request("GET", f"/CreditNotes/{doc_id}")
        return (res.get("CreditNotes") or [{}])[0]
    res = client.request("GET", f"/Invoices/{doc_id}")
    return (res.get("Invoices") or [{}])[0]


def purchase_view_document_settlements(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    doc_type = args.get("type", "invoice")
    doc_id = args["doc_no"]
    if doc_type == "return":
        res = client.request("GET", f"/CreditNotes/{doc_id}")
        doc = (res.get("CreditNotes") or [{}])[0]
        return {"doc_no": doc.get("CreditNoteNumber"), "allocations": doc.get("Allocations", []), "payments": doc.get("Payments", [])}
    res = client.request("GET", f"/Invoices/{doc_id}")
    doc = (res.get("Invoices") or [{}])[0]
    return {"doc_no": doc.get("InvoiceNumber"), "payments": doc.get("Payments", []), "credit_notes": doc.get("CreditNotes", [])}


def payment_find_vouchers(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "payment")
    if kind == "bank_transaction":
        res = client.request("GET", "/BankTransactions")
        rows = [
            {
                "voucher_no": b.get("BankTransactionID"),
                "date": b.get("DateString"),
                "type": b.get("Type"),
                "contact": (b.get("Contact") or {}).get("Name"),
                "total": b.get("Total"),
                "status": b.get("Status"),
            }
            for b in res.get("BankTransactions", [])
        ]
        return _paginate(rows, args)
    res = client.request("GET", "/Payments")
    rows = [
        {
            "voucher_no": p.get("PaymentID"),
            "date": p.get("Date"),
            "amount": p.get("Amount"),
            "payment_type": p.get("PaymentType"),
            "status": p.get("Status"),
            "invoice_no": (p.get("Invoice") or {}).get("InvoiceNumber"),
        }
        for p in res.get("Payments", [])
    ]
    return _paginate(rows, args)


def payment_view_voucher(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "payment")
    voucher_id = args["voucher_no"]
    if kind == "bank_transaction":
        res = client.request("GET", f"/BankTransactions/{voucher_id}")
        return (res.get("BankTransactions") or [{}])[0]
    res = client.request("GET", f"/Payments/{voucher_id}")
    return (res.get("Payments") or [{}])[0]


def payment_view_voucher_settlements(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    voucher_id = args["voucher_no"]
    res = client.request("GET", f"/Payments/{voucher_id}")
    p = (res.get("Payments") or [{}])[0]
    return {
        "voucher_no": p.get("PaymentID"),
        "amount": p.get("Amount"),
        "invoice": p.get("Invoice"),
        "credit_note": p.get("CreditNote"),
        "prepayment": p.get("Prepayment"),
        "overpayment": p.get("Overpayment"),
    }


def ledger_find_journal_entries(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/ManualJournals")
    rows = [
        {
            "doc_no": j.get("ManualJournalID"),
            "date": j.get("Date"),
            "narration": j.get("Narration"),
            "status": j.get("Status"),
        }
        for j in res.get("ManualJournals", [])
    ]
    return _paginate(rows, args)


def ledger_view_journal_entry(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    journal_id = args["doc_no"]
    res = client.request("GET", f"/ManualJournals/{journal_id}")
    return (res.get("ManualJournals") or [{}])[0]


def ledger_find_outstanding_items(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    party = args.get("party_type", "customer")
    inv_type = "ACCREC" if party == "customer" else "ACCPAY"
    res = client.request("GET", "/Invoices", params={"where": f'Type=="{inv_type}"&&Status=="AUTHORISED"&&AmountDue>0'})
    rows = [
        {
            "doc_no": inv.get("InvoiceNumber"),
            "doc_date": inv.get("DateString"),
            "due_date": inv.get("DueDateString"),
            "contact": (inv.get("Contact") or {}).get("Name"),
            "total": inv.get("Total"),
            "amount_due": inv.get("AmountDue"),
            "currency_code": inv.get("CurrencyCode"),
        }
        for inv in res.get("Invoices", [])
    ]
    return _paginate(rows, args)


def ledger_find_settlements(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    res = client.request("GET", "/Payments")
    rows = [
        {
            "settlement_id": p.get("PaymentID"),
            "date": p.get("Date"),
            "amount": p.get("Amount"),
            "status": p.get("Status"),
            "invoice_no": (p.get("Invoice") or {}).get("InvoiceNumber"),
        }
        for p in res.get("Payments", [])
    ]
    return _paginate(rows, args)


def ledger_view_settlement(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    settlement_id = args["settlement_id"]
    res = client.request("GET", f"/Payments/{settlement_id}")
    return (res.get("Payments") or [{}])[0]


def _compute_invoice_summary(client: XeroClient, inv_type: str) -> dict[str, Any]:
    res = client.request("GET", "/Invoices", params={"where": f'Type=="{inv_type}"'})
    invoices = res.get("Invoices", [])
    total = sum(float(i.get("Total") or 0) for i in invoices)
    outstanding = sum(float(i.get("AmountDue") or 0) for i in invoices)
    return {"document_count": len(invoices), "total_amount": round(total, 2), "outstanding_amount": round(outstanding, 2)}


def report_sales_summary(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    return _compute_invoice_summary(client, "ACCREC")


def report_purchase_summary(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    return _compute_invoice_summary(client, "ACCPAY")


def report_ageing(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    party = args.get("party_type", "customer")
    endpoint = "/Reports/AgedReceivablesByContact" if party == "customer" else "/Reports/AgedPayablesByContact"
    params = {"date": args.get("as_of")} if args.get("as_of") else None
    return client.request("GET", endpoint, params=params)


def report_profit_and_loss(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    params = {k: args[k] for k in ("fromDate", "toDate") if args.get(k)}
    return client.request("GET", "/Reports/ProfitAndLoss", params=params or None)


def report_balance_sheet(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    params = {"date": args["date"]} if args.get("date") else None
    return client.request("GET", "/Reports/BalanceSheet", params=params)


_ENTITY_TRANSITIONS: dict[str, dict[str, list[str]]] = {
    "invoice": {
        "DRAFT": ["SUBMITTED", "AUTHORISED", "DELETED"],
        "SUBMITTED": ["AUTHORISED", "DRAFT", "DELETED"],
        "AUTHORISED": ["PAID", "VOIDED"],
    },
    "bill": {
        "DRAFT": ["SUBMITTED", "AUTHORISED", "DELETED"],
        "SUBMITTED": ["AUTHORISED", "DRAFT", "DELETED"],
        "AUTHORISED": ["PAID", "VOIDED"],
    },
    "journal": {"DRAFT": ["POSTED"], "POSTED": []},
    "payment": {"AUTHORISED": ["DELETED"]},
}


def get_schema(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    """Return valid tax codes, chart of accounts, and allowed state transitions for an entity."""
    entity = str(args.get("entity", "invoice")).lower()
    tax_rates = client.request("GET", "/TaxRates").get("TaxRates", [])
    accounts = client.request("GET", "/Accounts").get("Accounts", [])
    return {
        "entity": entity,
        "tax_codes": [
            {"name": t.get("Name"), "tax_type": t.get("TaxType"), "rate": t.get("EffectiveRate")}
            for t in tax_rates
        ],
        "accounts": [
            {"code": a.get("Code"), "name": a.get("Name"), "type": a.get("Type")}
            for a in accounts
        ],
        "state_transitions": _ENTITY_TRANSITIONS.get(entity, {}),
    }


READ_TOOLS = {
    "setup_view_company_profile": setup_view_company_profile,
    "setup_find_lookup_data": setup_find_lookup_data,
    "setup_find_accounts": setup_find_accounts,
    "setup_find_tax_entities": setup_find_tax_entities,
    "setup_view_tax_entity": setup_view_tax_entity,
    "contact_find_customers": contact_find_customers,
    "contact_view_customer": contact_view_customer,
    "contact_find_suppliers": contact_find_suppliers,
    "contact_view_supplier": contact_view_supplier,
    "stock_find_products": stock_find_products,
    "stock_view_product": stock_view_product,
    "stock_check_balance": stock_check_balance,
    "sales_find_documents": sales_find_documents,
    "sales_view_document": sales_view_document,
    "sales_view_document_settlements": sales_view_document_settlements,
    "purchase_find_documents": purchase_find_documents,
    "purchase_view_document": purchase_view_document,
    "purchase_view_document_settlements": purchase_view_document_settlements,
    "payment_find_vouchers": payment_find_vouchers,
    "payment_view_voucher": payment_view_voucher,
    "payment_view_voucher_settlements": payment_view_voucher_settlements,
    "ledger_find_journal_entries": ledger_find_journal_entries,
    "ledger_view_journal_entry": ledger_view_journal_entry,
    "ledger_find_outstanding_items": ledger_find_outstanding_items,
    "ledger_find_settlements": ledger_find_settlements,
    "ledger_view_settlement": ledger_view_settlement,
    "report_sales_summary": report_sales_summary,
    "report_purchase_summary": report_purchase_summary,
    "report_ageing": report_ageing,
    "report_profit_and_loss": report_profit_and_loss,
    "report_balance_sheet": report_balance_sheet,
    "get_schema": get_schema,
}
