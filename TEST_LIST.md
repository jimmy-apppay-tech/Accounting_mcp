# AutoCount Cloud Accounting MCP — Full Test List

Live Server: `https://accounting-mcp-p07d.onrender.com`
- **Health:** `GET /health` → `{"status":"ok","phase":2,"read_tools":35,"write_tools":18}`
- **Read MCP (SSE):** `/sse` | **Streamable HTTP:** `/mcp/read`
- **Write MCP (SSE):** `/write/sse` | **Streamable HTTP:** `/mcp/write`
- **PDF Invoice:** `GET /invoice/pdf?doc_no=I-000001&type=invoice` *(requires `Authorization: Bearer <MCP_API_KEY>`)*

---

## 1. Automated Unit Tests (Local)

```powershell
python -m pytest tests/test_phase1_read.py tests/test_phase2_write.py tests/test_phase3_read_and_pdf.py -v
```
Expected: **11 passed** (35 Read tools, 18 Write tools, e-Invoice flag forcing, journal balance guard, dry-run/token/idempotency, `/health`, auth, reports, and `/invoice/pdf`).

---

## 2. Endpoint & PDF Checks (PowerShell)

```powershell
# 1. Health check
curl.exe "https://accounting-mcp-p07d.onrender.com/health"

# 2. Download Invoice PDF
curl.exe -H "Authorization: Bearer <your-MCP_API_KEY>" "https://accounting-mcp-p07d.onrender.com/invoice/pdf?doc_no=I-000001" -o I-000001.pdf
```

---

## 3. Read Tools Test Prompts (Telegram — 35 Tools)

### Setup (5 Read)
- *"What is our company profile and home currency?"* (`setup_view_company_profile`)
- *"Show our document number formats and payment methods"* (`setup_find_lookup_data`)
- *"List our chart of accounts"* / *"Show all bank and cash accounts"* (`setup_find_accounts`)
- *"List our tax entities"* (`setup_find_tax_entities`)
- *"Show tax entity 1"* (`setup_view_tax_entity`)

### Contacts (4 Read)
- *"List our customers"* (`contact_find_customers`)
- *"Show customer `300-M001`"* (`contact_view_customer`)
- *"List our suppliers"* (`contact_find_suppliers`)
- *"Show supplier `400-S001`"* (`contact_view_supplier`)

### Products & Stock (5 Read)
- *"List our products"* (`stock_find_products`)
- *"Show product `COF-01`"* (`stock_view_product`)
- *"Check stock balance for `COF-01`"* (`stock_check_balance`)
- *"List stock adjustments"* (`stock_find_documents`)
- *"Show stock adjustment `<DOC_NO>`"* (`stock_view_document`)

### Sales (3 Read)
- *"List our sales invoices"* / *"List our quotations"* (`sales_find_documents`)
- *"Show invoice `I-000001` with line items"* (`sales_view_document`)
- *"Show settlements for invoice `I-000001`"* (`sales_view_document_settlements`)

### Purchasing (3 Read)
- *"List our purchase orders"* / *"List purchase invoices"* (`purchase_find_documents`)
- *"Show purchase order `<DOC_NO>`"* (`purchase_view_document`)
- *"Show settlements for purchase invoice `<DOC_NO>`"* (`purchase_view_document_settlements`)

### Payments (3 Read)
- *"List our payment and receipt vouchers"* (`payment_find_vouchers`)
- *"Show payment voucher `<DOC_NO>`"* (`payment_view_voucher`)
- *"Show settlements for voucher `<DOC_NO>`"* (`payment_view_voucher_settlements`)

### Accounting (6 Read)
- *"List journal entries"* (`ledger_find_journal_entries`)
- *"Show journal entry `<DOC_NO>`"* (`ledger_view_journal_entry`)
- *"Show settlements for journal entry `<DOC_NO>`"* (`ledger_view_journal_entry_settlements`)
- *"What are the outstanding items for `300-M001` as of today?"* (`ledger_find_outstanding_items`)
- *"List knock-off settlements"* (`ledger_find_settlements`)
- *"Show settlement `<DOC_NO>`"* (`ledger_view_settlement`)

### Reports (3 Server-Computed)
- *"Give me a sales summary from 2026-12-01 to 2026-12-31"* (`report_sales_summary`)
- *"Give me a purchase summary from 2026-12-01 to 2026-12-31"* (`report_purchase_summary`)
- *"Show customer ageing as of today"* (`report_ageing`)

### e-Invoice (3 Read)
- *"Check e-Invoice status for invoice `I-000001`"* (`einvoice_view_status`)
- *"Check if invoice `I-000001` is ready for e-Invoice"* (`einvoice_check_readiness`)
- *"List invoices not yet submitted to LHDN"* (`einvoice_find_pending`)

---

## 4. Write Tools Test Prompts (Telegram — 18 Tools)

Every write tool previews first (`dry_run=true`) and executes only after you reply **"yes"** / **"ok"**.

### Master Data
- **Customer:** *"Add customer `300-S001`, company name `Sinar Trading Sdn Bhd`"* → reply *"yes"* (`contact_save_customer`)
- **Supplier:** *"Add supplier `400-S001`, company name `Kopi Supply Sdn Bhd`"* → reply *"yes"* (`contact_save_supplier`)
- **Product:** *"Add service product `SVC-02`, name `Delivery Fee`, price `25`"* → reply *"yes"* (`stock_save_product`)
- **Tax Entity:** *"Create a tax entity for `Sinar Trading Sdn Bhd`"* → reply *"yes"* (`setup_save_tax_entity`)

### Documents & Status
- **Sales Document:** *"Create a quotation for `300-M001` for 2 `COF-01` at `45`"* → reply *"yes"* (`sales_create_document`)
- **Edit Sales Document:** *"Update the description on quotation `<DOC_NO>` to `Urgent order`"* → reply *"yes"* (`sales_edit_document`)
- **Quotation Status:** *"Update quotation `<DOC_NO>` status"* → reply *"yes"* (`sales_set_quotation_status`)
- **Purchase Document:** *"Create a purchase order for `400-S001`"* → reply *"yes"* (`purchase_create_document`, `purchase_edit_document`, `purchase_set_order_status`)
- **Stock Document:** *"Create a stock adjustment for `COF-01`"* → reply *"yes"* (`stock_create_document`, `stock_edit_document`)
- **Payment Voucher:** *"Create a receipt voucher for `300-M001`"* → reply *"yes"* (`payment_create_voucher`, `payment_edit_voucher`)
- **Journal Entry:** *"Create a balanced journal entry debiting `100` and crediting `100`"* → reply *"yes"* (`ledger_create_journal_entry`, `ledger_edit_journal_entry`)
- **Settlement:** *"Create a knock-off settlement for `300-M001`"* → reply *"yes"* (`ledger_create_settlement`, `ledger_edit_settlement`)

### Safety Guard Checks (Should Reject)
- **Unbalanced Journal:** *"Create a journal entry debiting `100` and crediting `90`"* → should be rejected before hitting AutoCount.
- **e-Invoice Submit Prevention:** Created invoices always keep `submitEInvoice = false`.

---

## 5. End-to-End Order → Invoice → Email Flow (Telegram)

1. **Email existing invoice:**
   *"Email invoice `I-000001` to `jwong0853@gmail.com`"*
2. **Full Order → Invoice → Email:**
   *"`Maju Jaya Sdn Bhd` bought 2 `COF-01`, create an invoice and email it to them"* → reply *"yes"*
