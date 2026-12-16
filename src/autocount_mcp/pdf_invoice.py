"""Generate clean PDF invoices from AutoCount company profile and document data."""

from __future__ import annotations

from typing import Any

from fpdf import FPDF


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).encode("latin-1", "replace").decode("latin-1")


def _num(val: Any) -> float:
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def render_invoice_pdf(
    company: dict[str, Any],
    doc: dict[str, Any],
    *,
    title: str = "INVOICE",
) -> bytes:
    """Render an AutoCount sales document (invoice/quotation/credit note) to PDF bytes."""
    master = doc.get("master") if isinstance(doc.get("master"), dict) else doc
    details = doc.get("details") or doc.get("lines") or []
    currency = _safe_str(
        master.get("currencyCode") or company.get("homeCurrency") or "MYR"
    )

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header: Company Info
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, _safe_str(company.get("companyName") or "Company"), ln=True)
    pdf.set_font("Helvetica", "", 9)
    for line in [
        company.get("address"),
        f"Reg No: {company['registerNo']}" if company.get("registerNo") else None,
        f"Tax No: {company['taxRegisterNo']}" if company.get("taxRegisterNo") else None,
        company.get("phone1"),
        company.get("emailAddress"),
    ]:
        if line:
            pdf.cell(0, 4.5, _safe_str(line), ln=True)

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, title, ln=True)

    # Bill To & Document Meta
    pdf.set_font("Helvetica", "", 10)
    doc_no = _safe_str(master.get("docNo"))
    doc_date = _safe_str(master.get("docDate"))[:10]
    due_date = _safe_str(master.get("dueDate"))[:10]
    debtor_name = _safe_str(
        master.get("debtorName") or master.get("companyName") or master.get("debtorCode")
    )
    debtor_code = _safe_str(master.get("debtorCode"))

    pdf.cell(110, 6, f"Bill To: {debtor_name} ({debtor_code})")
    pdf.cell(0, 6, f"Doc No: {doc_no}", ln=True)
    if master.get("address"):
        pdf.cell(110, 5, _safe_str(master.get("address"))[:55])
    else:
        pdf.cell(110, 5, "")
    pdf.cell(0, 5, f"Date: {doc_date}", ln=True)
    if due_date:
        pdf.cell(110, 5, "")
        pdf.cell(0, 5, f"Due Date: {due_date}", ln=True)

    pdf.ln(5)

    # Table Header
    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(10, 7, "#", border=1, fill=True)
    pdf.cell(95, 7, "Item / Description", border=1, fill=True)
    pdf.cell(20, 7, "Qty", border=1, align="R", fill=True)
    pdf.cell(30, 7, "Unit Price", border=1, align="R", fill=True)
    pdf.cell(35, 7, f"Amount ({currency})", border=1, align="R", fill=True, ln=True)

    # Table Rows
    pdf.set_font("Helvetica", "", 9)
    for idx, line in enumerate(details, start=1):
        code = _safe_str(line.get("itemCode") or line.get("accNo"))
        desc = _safe_str(line.get("description"))
        label = f"{code} - {desc}".strip(" -") if code else desc
        qty = _num(line.get("qty"))
        unit_price = _num(line.get("unitPrice"))
        subtotal = _num(line.get("subTotal") or line.get("amount") or (qty * unit_price))

        pdf.cell(10, 6.5, str(idx), border=1)
        pdf.cell(95, 6.5, label[:52], border=1)
        pdf.cell(20, 6.5, f"{qty:g}", border=1, align="R")
        pdf.cell(30, 6.5, f"{unit_price:,.2f}", border=1, align="R")
        pdf.cell(35, 6.5, f"{subtotal:,.2f}", border=1, align="R", ln=True)

    pdf.ln(3)

    # Totals
    total_ex = _num(master.get("totalExTax") or master.get("netTotal"))
    tax = _num(master.get("tax"))
    final_total = _num(master.get("finalTotal") or master.get("total"))

    pdf.set_font("Helvetica", "", 10)
    if total_ex:
        pdf.cell(155, 6, "Subtotal:", align="R")
        pdf.cell(35, 6, f"{currency} {total_ex:,.2f}", align="R", ln=True)
    if tax:
        pdf.cell(155, 6, "Tax:", align="R")
        pdf.cell(35, 6, f"{currency} {tax:,.2f}", align="R", ln=True)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(155, 7, "Total:", align="R")
    pdf.cell(35, 7, f"{currency} {final_total:,.2f}", align="R", ln=True)

    return bytes(pdf.output())
