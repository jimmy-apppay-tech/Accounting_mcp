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


def report_ageing(client: XeroClient, args: dict[str, Any]) -> dict[str, Any]:
    party = args.get("party_type", "customer")
    endpoint = "/Reports/AgedReceivablesByContact" if party == "customer" else "/Reports/AgedPayablesByContact"
    params = {"date": args.get("as_of")} if args.get("as_of") else None
    return client.request("GET", endpoint, params=params)


READ_TOOLS = {
    "setup_view_company_profile": setup_view_company_profile,
    "setup_find_lookup_data": setup_find_lookup_data,
    "setup_find_accounts": setup_find_accounts,
    "setup_find_tax_entities": setup_find_tax_entities,
    "contact_find_customers": contact_find_customers,
    "contact_view_customer": contact_view_customer,
    "contact_find_suppliers": contact_find_suppliers,
    "stock_find_products": stock_find_products,
    "stock_check_balance": stock_check_balance,
    "sales_find_documents": sales_find_documents,
    "purchase_find_documents": purchase_find_documents,
    "report_ageing": report_ageing,
}
