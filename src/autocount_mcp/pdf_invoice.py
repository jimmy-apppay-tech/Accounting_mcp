"""Generate AutoCount-style PDF documents from AutoCount company profile and document data."""

from __future__ import annotations

from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).encode("latin-1", "replace").decode("latin-1")


def _num(val: Any) -> float:
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def _fmt_date(val: Any) -> str:
    raw = _safe_str(val)[:10]
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        return f"{raw[8:10]}/{raw[5:7]}/{raw[0:4]}"
    return raw


def _draw_corner_brackets(pdf: FPDF, x: float, y: float, w: float, h: float, arm: float = 5.0) -> None:
    """Draw AutoCount-style open corner brackets around the customer box."""
    pdf.set_draw_color(40, 40, 40)
    pdf.set_line_width(0.35)
    # Top-left
    pdf.line(x, y, x + arm, y)
    pdf.line(x, y, x, y + arm)
    # Top-right
    pdf.line(x + w - arm, y, x + w, y)
    pdf.line(x + w, y, x + w, y + arm)
    # Bottom-left
    pdf.line(x, y + h, x + arm, y + h)
    pdf.line(x, y + h - arm, x, y + h)
    # Bottom-right
    pdf.line(x + w - arm, y + h, x + w, y + h)
    pdf.line(x + w, y + h - arm, x + w, y + h)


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
    curr_label = "RM" if currency == "MYR" else currency
    upper_title = title.upper()
    is_quote = upper_title == "QUOTATION"
    is_do = upper_title == "DELIVERY ORDER"

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_draw_color(40, 40, 40)

    # Company Header
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 6, _safe_str(company.get("companyName") or "Company"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(70, 70, 70)
    meta_parts = [
        f"Reg No: {company['registerNo']}" if company.get("registerNo") else None,
        f"Tax No: {company['taxRegisterNo']}" if company.get("taxRegisterNo") else None,
        company.get("phone1"),
        company.get("emailAddress"),
    ]
    meta_line = "  |  ".join(_safe_str(p) for p in meta_parts if p)
    if company.get("address"):
        pdf.cell(0, 4, _safe_str(company.get("address")), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if meta_line:
        pdf.cell(0, 4, meta_line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)
    y_rule = pdf.get_y()
    pdf.set_line_width(0.4)
    pdf.line(10, y_rule, 200, y_rule)
    pdf.ln(3)

    # Title + Document No
    doc_no = _safe_str(master.get("docNo"))
    y_title = pdf.get_y()
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(60, 60, 60)
    pdf.cell(0, 8, title.upper(), align="C")
    pdf.set_xy(130, y_title + 1)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(70, 6, f"No. :  {doc_no}", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    # Two-Column Header: Customer Corner Box (left) & Document Meta (right)
    y_box = pdf.get_y()
    box_h = 28.0
    _draw_corner_brackets(pdf, 10, y_box, 98, box_h)

    debtor_name = _safe_str(
        master.get("debtorName")
        or master.get("creditorName")
        or master.get("companyName")
        or master.get("debtorCode")
        or master.get("creditorCode")
    )
    debtor_code = _safe_str(master.get("debtorCode") or master.get("creditorCode"))
    cust_label = f"{debtor_name} ({debtor_code})" if debtor_code else debtor_name

    pdf.set_xy(13, y_box + 2.5)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(92, 5, cust_label[:48], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if master.get("address"):
        pdf.set_xy(13, y_box + 8)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.multi_cell(92, 4, _safe_str(master.get("address"))[:110])

    tel = _safe_str(master.get("phone1") or master.get("tel"))
    fax = _safe_str(master.get("fax1") or master.get("fax"))
    pdf.set_xy(13, y_box + box_h - 6)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(46, 4.5, f"Tel  : {tel}")
    pdf.cell(46, 4.5, f"Fax : {fax}")

    # Right Meta Block
    doc_date = _fmt_date(master.get("docDate"))
    due_date = _fmt_date(master.get("dueDate"))
    your_ref = _safe_str(master.get("ref") or master.get("yourRef"))
    sales_agent = _safe_str(master.get("salesAgent"))

    credit_term = _safe_str(master.get("creditTerm"))
    if is_do:
        meta_rows = [
            ("Terms", credit_term),
            ("Date", doc_date),
            ("Page", "1 of 1"),
        ]
    else:
        meta_rows = [
            ("Your Ref.", your_ref),
            ("From", sales_agent),
            ("Date", doc_date),
        ]
        if due_date and not is_quote:
            meta_rows.append(("Due Date", due_date))
        meta_rows.append(("Page", "1 of 1"))

    pdf.set_font("Helvetica", "", 9)
    for idx, (lbl, val) in enumerate(meta_rows):
        ry = y_box + 1 + idx * 5.2
        pdf.set_xy(122, ry)
        pdf.cell(22, 5, lbl)
        pdf.cell(5, 5, ":")
        pdf.cell(51, 5, val[:30])

    pdf.set_y(y_box + box_h + 3)

    if is_quote:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(
            0,
            5,
            "Thank you for your inquiry. We are pleased to submit our quote as follows:",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.ln(1)

    # Line-Items Table (AutoCount horizontal rules, clean columns)
    y_tbl = pdf.get_y()
    pdf.set_line_width(0.35)
    pdf.line(10, y_tbl, 200, y_tbl)

    pdf.set_font("Helvetica", "B", 8.5)
    if is_do:
        pdf.cell(16, 6, "Product")
        pdf.cell(132, 6, "Description")
        pdf.cell(20, 6, "Unit", align="C")
        pdf.cell(22, 6, "Qty", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.cell(12, 6, "Item")
        pdf.cell(82, 6, "Description")
        pdf.cell(18, 6, "Qty", align="R")
        pdf.cell(16, 6, "Unit", align="C")
        pdf.cell(22, 6, f"Unit Price ({curr_label})", align="R")
        pdf.cell(16, 6, "Disc.", align="R")
        pdf.cell(24, 6, f"Total ({curr_label})", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    y_hdr_bot = pdf.get_y()
    pdf.line(10, y_hdr_bot, 200, y_hdr_bot)
    pdf.ln(1.5)

    pdf.set_font("Helvetica", "", 9)
    total_qty = 0.0
    for idx, line in enumerate(details, start=1):
        desc = _safe_str(line.get("description") or line.get("itemCode") or line.get("accNo"))
        qty = _num(line.get("qty"))
        total_qty += qty
        unit = _safe_str(line.get("unit") or "")

        if is_do:
            pdf.cell(16, 6, f"{idx}.")
            pdf.cell(132, 6, desc[:72])
            pdf.cell(20, 6, unit[:8], align="C")
            pdf.cell(22, 6, f"{qty:g}", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        else:
            unit_price = _num(line.get("unitPrice"))
            disc_val = _safe_str(line.get("discount") or "")
            if disc_val in ("0", "0.0", "0.00"):
                disc_val = ""
            subtotal = _num(line.get("subTotal") or line.get("amount") or (qty * unit_price))

            pdf.cell(12, 6, f"{idx}.")
            pdf.cell(82, 6, desc[:46])
            pdf.cell(18, 6, f"{qty:g}", align="R")
            pdf.cell(16, 6, unit[:8], align="C")
            pdf.cell(22, 6, f"{unit_price:,.2f}", align="R")
            pdf.cell(16, 6, disc_val[:8], align="R")
            pdf.cell(24, 6, f"{subtotal:,.2f}", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    footer_y = 225.0 if is_do else (218.0 if is_quote else 235.0)
    if pdf.get_y() < footer_y:
        pdf.set_y(footer_y)
    else:
        pdf.ln(4)
    y_foot_rule = pdf.get_y()
    pdf.line(10, y_foot_rule, 200, y_foot_rule)
    pdf.ln(2.5)

    # Footer: Terms/Notes (left) & Boxed Total (right)
    y_foot = pdf.get_y()
    total_ex = _num(master.get("totalExTax") or master.get("netTotal"))
    tax = _num(master.get("tax"))
    final_total = _num(master.get("finalTotal") or master.get("total"))

    if is_do:
        comp_name = _safe_str(company.get("companyName") or "Company")
        pdf.set_xy(10, y_foot)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(90, 4.5, "Notes :")
        pdf.set_xy(10, y_foot + 4.5)
        pdf.multi_cell(
            115,
            4,
            f"1. All cheques should be crossed and made payable to {comp_name}\n"
            "2. Goods sold are neither returnable nor refundable. Otherwise a cancellation fee of 20% on purchase price will be imposed.",
        )
        pdf.set_xy(135, y_foot)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(28, 6.5, "Total", align="R")
        pdf.set_xy(165, y_foot)
        pdf.cell(35, 6.5, f"{total_qty:g}  ", border=1, align="R")

        pdf.set_y(max(pdf.get_y() + 18, y_foot + 34))
        y_sig = pdf.get_y()
        pdf.line(10, y_sig, 70, y_sig)
        pdf.line(130, y_sig, 195, y_sig)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_xy(10, y_sig + 1)
        pdf.cell(60, 5, "Authorised Signature", align="C")
        pdf.set_xy(130, y_sig + 1)
        pdf.cell(65, 5, "Recipient's Chop & Signature", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        return bytes(pdf.output())

    pdf.set_font("Helvetica", "B", 8.5)
    if is_quote:
        pdf.set_xy(10, y_foot)
        pdf.cell(28, 5, "Validity")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(60, 5, ":")
        pdf.set_xy(10, y_foot + 5)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(28, 5, "Delivery Term")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(60, 5, ":")
        pdf.set_xy(10, y_foot + 10)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(28, 5, "Payment Term")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(60, 5, f":  {credit_term}")
    else:
        pdf.set_xy(10, y_foot)
        pdf.cell(28, 5, "Payment Term")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.cell(60, 5, f":  {credit_term}")

    # Totals on right
    ry = y_foot
    if tax:
        pdf.set_xy(135, ry)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(30, 5, "Subtotal :", align="R")
        pdf.cell(35, 5, f"{total_ex:,.2f}", align="R")
        ry += 5.5
        pdf.set_xy(135, ry)
        pdf.cell(30, 5, "Tax :", align="R")
        pdf.cell(35, 5, f"{tax:,.2f}", align="R")
        ry += 6

    pdf.set_xy(135, ry)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(28, 6.5, "Total  :", align="R")
    pdf.set_xy(165, ry)
    pdf.cell(35, 6.5, f"{final_total:,.2f}  ", border=1, align="R")

    pdf.set_y(max(y_foot + 18, ry + 12))

    if is_quote:
        pdf.set_font("Helvetica", "", 8.5)
        pdf.multi_cell(
            190,
            4.2,
            "Note : Prices are subjected to change without prior notice. We hope that our quotation is "
            "favourable to you and looking forward to receive your valued orders in due course. Thank and regards.",
        )
        pdf.ln(5)

    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, "Yours faithfully,", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(12)
    y_sig = pdf.get_y()
    pdf.line(10, y_sig, 65, y_sig)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(55, 5, "Authorized Signature", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    return bytes(pdf.output())
