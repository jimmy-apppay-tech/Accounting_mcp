# SQL Accounting MCP Specification

**70 tools** across **10 sections**: 41 Read, 21 Write, 8 Destructive.
Built from the SQL Accounting Open API Postman collection (`APICollection-20261208.json`, API `v1.0`, **631 operations** across **165 folders**).
Follows the shared Accounting MCP Server template (`AutoCount_MCP_SPEC_V5.md`): `section_verb_object` naming, `Read` / `Write` / `Destructive` access tiers with **Void only and no Delete** (all 68 `DELETE` endpoints in the SQL API are excluded).

> **Deployment Note (Tool Packs):** Ship a core ~20-tool Read/essential pack first. Niche/optional modules (`job_*`, `asset_*`, `sales_*_points`, `assembly`/`disassembly`, `bankadjustment`) should be enabled per tenant license.

## 1. Endpoints

Proposed. Replace `<host>` with your deployment. Routes group tools by access; permissions are enforced per key.

| Purpose | Method | Endpoint |
|---|---|---|
| MCP Read (Streamable HTTP): enabled and authorised Read tools | `POST` | `https://<host>/mcp/read` |
| MCP Write (Streamable HTTP): all Write tools | `POST` | `https://<host>/mcp/write` |
| MCP Destructive (Admin Key): void/cancel tools, off by default | `POST` | `https://<host>/mcp/destructive` |
| Health Check (distinguishes `ok`, `on_prem_unreachable`, `auth_failed`) | `GET` | `https://<host>/health` |

## 2. Headers (Client → MCP Server)

- `Content-Type: application/json` *(required)*
- `Accept: application/json, text/event-stream` *(required for Streamable HTTP)*
- `Authorization: Bearer <mcp_api_key>` *(required — your MCP key)*
- `x-company-id: <company_id>` *(required — selects the company)*

> **MCP Server → SQL Accounting RESTful API (`https://api.sql.my`):** uses **AWS Signature Version 4 (`AWSv4`)** with `accessKey`, `secretKey`, `region` (`ap-southeast-5` per `APICollection-20261208.json`; verify against `ap-southeast-1` / `execute-api` from older wiki docs in sandbox), and `service` (`sqlaccount`). Stored encrypted on the server per company — never sent by the client or model. Use separate SQL API users for Read, Write, and Destructive tiers.

```bash
curl -X POST https://<host>/mcp/read \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "x-company-id: <company_id>" \
  -H "Authorization: Bearer <mcp_api_key>" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"contact_view_customer","arguments":{"code":"300-A001"}}}'
```

## 3. What This MCP Can Do (Overview)

### Setup (8 tools)

| Function | Tool Name | Access |
|---|---|---|
| Get company profile & API version | `setup_view_company_profile` | Read |
| List agents, areas, categories, currencies, payment methods, projects, terms, shippers, tariffs, taxes, Withholding Tax & locations | `setup_find_lookup_data` | Read |
| Get one lookup record | `setup_view_lookup_item` | Read |
| Create or edit a non-tax/non-currency lookup record | `setup_save_lookup_item` | Write |
| Search chart of accounts | `setup_find_accounts` | Read |
| Get account details | `setup_view_account` | Read |
| Create or edit an account (admin/Phase 2) | `setup_save_account` | Write |
| Get attachment metadata (no binary content) | `setup_view_attachment` | Read |

### Contacts (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| List customers | `contact_find_customers` | Read |
| Get customer details | `contact_view_customer` | Read |
| Create or edit customer | `contact_save_customer` | Write |
| List suppliers | `contact_find_suppliers` | Read |
| Get supplier details | `contact_view_supplier` | Read |
| Create or edit supplier | `contact_save_supplier` | Write |

### Products and Stock (11 tools)

| Function | Tool Name | Access |
|---|---|---|
| List stock items | `stock_find_products` | Read |
| Get stock item details | `stock_view_product` | Read |
| Create or edit stock item | `stock_save_product` | Write |
| List stock groups, categories, price tags, item templates & batches | `stock_find_master_data` | Read |
| Create or edit stock group, category, price tag, template or batch | `stock_save_master_data` | Write |
| Get stock balance inquiry & month-end balance | `stock_check_balance` | Read |
| List stock received, issue, transfer, adjustment, assembly or disassembly | `stock_find_documents` | Read |
| Get stock document details | `stock_view_document` | Read |
| Create stock document | `stock_create_document` | Write |
| Edit stock document | `stock_edit_document` | Write |
| Void stock document (`cancelled: true`) | `stock_cancel_document` | Destructive |

### Sales (7 tools)

| Function | Tool Name | Access |
|---|---|---|
| List stock-based sales docs (quotations, orders, Delivery Orders, invoices, cash sales, extra Delivery Orders, Debit Note / Credit Note/cancelled) | `sales_find_documents` | Read |
| Get sales document details | `sales_view_document` | Read |
| Create sales document | `sales_create_document` | Write |
| Edit sales document | `sales_edit_document` | Write |
| Void sales document (`cancelled: true`) | `sales_cancel_document` | Destructive |
| List member sales points (optional pack) | `sales_find_points` | Read |
| Create or edit member sales points (optional pack) | `sales_save_points` | Write |

### Purchasing (5 tools)

| Function | Tool Name | Access |
|---|---|---|
| List stock-based purchase docs (requests, orders, Goods Received, invoices, cash purchases, extra Goods Received, Debit Note/returned/cancelled) | `purchase_find_documents` | Read |
| Get purchase document details | `purchase_view_document` | Read |
| Create purchase document | `purchase_create_document` | Write |
| Edit purchase document | `purchase_edit_document` | Write |
| Void purchase document (`cancelled: true`) | `purchase_cancel_document` | Destructive |

### Payments & Accounts Receivable / Accounts Payable Sub-ledger (10 tools)

| Function | Tool Name | Access |
|---|---|---|
| List General Ledger cash-book payment vouchers, receipt vouchers & bank adjustments (non-Accounts Receivable / Accounts Payable) | `payment_find_vouchers` | Read |
| Get General Ledger payment/receipt voucher or bank adjustment details | `payment_view_voucher` | Read |
| Create General Ledger payment/receipt voucher or bank adjustment | `payment_create_voucher` | Write |
| Edit General Ledger payment/receipt voucher or bank adjustment | `payment_edit_voucher` | Write |
| Void General Ledger payment/receipt voucher or bank adjustment (`cancelled: true`) | `payment_cancel_voucher` | Destructive |
| List Accounts Receivable / Accounts Payable sub-ledger docs (non-stock customer/supplier invoice, deposit, payment/knockoff, Debit Note, Credit Note, refund, contra) | `payment_find_party_documents` | Read |
| Get Accounts Receivable / Accounts Payable sub-ledger document details | `payment_view_party_document` | Read |
| Create Accounts Receivable / Accounts Payable sub-ledger document (use `doc_type: payment` with `knockoff` lines for invoice settlement) | `payment_create_party_document` | Write |
| Edit Accounts Receivable / Accounts Payable sub-ledger document | `payment_edit_party_document` | Write |
| Void Accounts Receivable / Accounts Payable sub-ledger document (`cancelled: true`) | `payment_cancel_party_document` | Destructive |

### Accounting (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| List journal entries & General Ledger transaction listings | `ledger_find_journal_entries` | Read |
| Get journal entry details | `ledger_view_journal_entry` | Read |
| Create journal entry | `ledger_create_journal_entry` | Write |
| Edit journal entry | `ledger_edit_journal_entry` | Write |
| Void journal entry (`cancelled: true`) | `ledger_cancel_journal_entry` | Destructive |
| List bank reconciliation entries | `ledger_find_bank_reconciliation` | Read |

### Reports (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| Run native General Ledger financial reports (P&L, Balance Sheet, Trial Balance, Cash Flow, Ledger, Receipt & Payment) | `report_financial` | Read |
| Run native Accounts Receivable / Accounts Payable ageing, due documents, balance, statement & Post-Dated Cheque reports | `report_ageing` | Read |
| Run native sales analysis, yearly sales, P&L by doc, price history & picking list | `report_sales_summary` | Read |
| Run native purchase analysis, yearly purchase & price history | `report_purchase_summary` | Read |
| Run native stock card, ageing, analysis, batch expiry, reorder, physical worksheet & serial reports | `report_stock` | Read |
| Export any document or report as an expiring PDF link/resource | `report_view_pdf` | Read |

### e-Invoice (3 tools)

| Function | Tool Name | Access |
|---|---|---|
| Check LHDN MyInvois e-Invoice status, UUID & long ID | `einvoice_view_status` | Read |
| Check if a document is ready for e-Invoice submission | `einvoice_check_readiness` | Read |
| List invoices/notes not yet submitted to MyInvois | `einvoice_find_pending` | Read |

### Operations & Fixed Assets (8 tools)

| Function | Tool Name | Access |
|---|---|---|
| List job orders (optional pack) | `job_find_orders` | Read |
| Get job order details | `job_view_order` | Read |
| Create or edit job order | `job_save_order` | Write |
| Void job order (`cancelled: true`) | `job_cancel_order` | Destructive |
| List asset groups, asset items & asset disposals/write-offs (optional pack) | `asset_find_records` | Read |
| Get asset group, item or disposal details | `asset_view_record` | Read |
| Create or edit asset group, item or disposal | `asset_save_record` | Write |
| Void asset disposal/write-off (`cancelled: true`) | `asset_cancel_disposal` | Destructive |

## 4. Tools Specification

`*` = required.
- `+ list params` = `offset` (SQL native, 50 records max per GET), `limit` (default `50` to match SQL's 50-row GET and avoid refetching; rely on `fields[]` to keep responses small), `include_cancelled` (bool, default `false`), `include_details` (routes to `GET /<resource>/*` — **only valid with indexed filters** `code`, `docdate`, `docno`, `postdate`, `eiv_utc`), `fields[]` (allowlisted projection).
- `+ write params` = `dry_run`, `operation_id*` (idempotency token), `confirmation_token` (bound to `dockey`/key, `updatecount`, and payload hash).
- `+ destructive params` = same as write + separate destructive permission.
- **Document identifiers**: View, edit, and cancel tools accept either `dockey` or `docno` (resolved via `GET /<doc>/*?docno=<docno>`).

### Setup (8 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `setup_view_company_profile` | Read | Shows allowlisted company profile fields (registration, SST/TIN, MyInvois start date, address) and API version. All credentials/keys/logos redacted. | `GET /profile`, `GET /profile/*`, `GET /profile/:AUTOKEY`, `GET /version` | `autokey` (optional); `include_version` (bool) | Allowlisted: `companyname`, `brn`, `brn2`, `tin`, `salestaxno`, `servicetaxno`, `myinvois_startdate`, `peppolid`, `address1..4`, `version` (`*cred*`, `*key*`, `logo` excluded) |
| `setup_find_lookup_data` | Read | Lists reference/master data needed to build documents and validate codes in `dry_run`. | `GET /agent`, `/area`, `/companycategory`, `/currency`, `/pmmethod`, `/project`, `/terms`, `/shipper`, `/tariff`, `/tax`, `/whtax`, `/location` | `type`* (`agent`, `area`, `company_category`, `currency`, `payment_method`, `project`, `terms`, `shipper`, `tariff`, `tax`, `withholding_tax`, `location`); `search_text` (local cache) + list params | `data[]` (`code` or `autokey`, `description`, `isactive`, type-specific fields e.g. `taxrate`, `currencyrate`), `total_count` |
| `setup_view_lookup_item` | Read | Gets one lookup record by `code` or `autokey`. | `GET /<lookup>/:CODE` or `GET /<lookup>/:AUTOKEY` | `type`*; `key`* (`code` or `autokey`) | Allowlisted lookup object |
| `setup_save_lookup_item` | Write | Creates or edits a non-global lookup record (excludes `tax`, `withholding_tax`, `currency`, `terms` which affect global calculations). No delete. | `POST /<lookup>`, `PUT /<lookup>/:CODE` or `/:AUTOKEY` | `type`* (`agent`, `area`, `company_category`, `payment_method`, `project`, `shipper`, `tariff`, `location`); `action`* (`create`, `edit`); `key` (edit only); `payload` + write params | `outcome` (`created_verified`, `created_unverified`, `updated`, `failed`, `unknown`), `key` (when verified) |
| `setup_find_accounts` | Read | Searches the chart of accounts. | `GET /account`, `GET /account/*` | `search_text` (local cache); `account_type` (Chart of Accounts category, e.g. `Fixed Assets`, `Current Assets`, `Current Liabilities`, `Capital`, `Sales`, `Cost of Goods Sold`, `Expenses`, `Other Income`, `Taxation` — confirm exact codes in sandbox); `is_active` + list params | `data[]` (`code`, `description`, `accounttype`, `specialacctype`, `currencycode`), `total_count` |
| `setup_view_account` | Read | Gets one General Ledger account by code. | `GET /account/:CODE` | `code`* | `code`, `description`, `accounttype`, `specialacctype`, `currencycode`, `parent`, `isactive` |
| `setup_save_account` | Write | Creates or edits a General Ledger account (admin/Phase 2; read-modify-write with `updatecount`). No delete. | `POST /account`, `PUT /account/:CODE` | `action`* (`create`, `edit`); `code` (edit only); `payload` + write params | `outcome`, `code` (when verified) |
| `setup_view_attachment` | Read | Lists attachment metadata only (no binary/content passed to model for PII/size safety). | `GET /attachment` | `offset` (0-based) | `data[]` (`autokey`, `filename`, `doctype`, `dockey`, `lastmodified`) |

### Contacts (6 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `contact_find_customers` | Read | Lists customers. | `GET /customer`, `GET /customer/*` | `code`, `companyname`, `agent`, `area`, `isactive`, `search_text` (local indexed cache) + list params | `data[]` (`code`, `companyname`, `currencycode`, `agent`, `terms`, `status`), `total_count` |
| `contact_view_customer` | Read | Gets one customer by `code` (`idno` masked by default for PDPA). | `GET /customer/:CODE` | `code`*; `unmask_id` (bool, requires elevated permission) | `code`, `companyname`, `brn`, `tin`, `idtype`, `idno` (masked), `terms`, `creditlimit`, `currencycode`, `address1..4`, `branches[]` |
| `contact_save_customer` | Write | Creates or edits a customer (read-modify-write with `updatecount`). No delete. | `POST /customer`, `PUT /customer/:CODE` | `action`* (`create`, `edit`); `code` (edit only); `payload` + write params | `outcome`, `code` (when verified) |
| `contact_find_suppliers` | Read | Lists suppliers. | `GET /supplier`, `GET /supplier/*` | `code`, `companyname`, `agent`, `area`, `isactive`, `search_text` (local indexed cache) + list params | `data[]` (`code`, `companyname`, `currencycode`, `terms`, `status`), `total_count` |
| `contact_view_supplier` | Read | Gets one supplier by `code` (`idno` masked by default for PDPA). | `GET /supplier/:CODE` | `code`*; `unmask_id` (bool, requires elevated permission) | `code`, `companyname`, `brn`, `tin`, `idtype`, `idno` (masked), `terms`, `currencycode`, `address1..4` |
| `contact_save_supplier` | Write | Creates or edits a supplier (read-modify-write with `updatecount`). No delete. | `POST /supplier`, `PUT /supplier/:CODE` | `action`* (`create`, `edit`); `code` (edit only); `payload` + write params | `outcome`, `code` (when verified) |

### Products and Stock (11 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `stock_find_products` | Read | Lists stock items. | `GET /stockitem`, `GET /stockitem/*` | `code`, `description`, `stockgroup`, `isactive`, `search_text` (local indexed cache) + list params | `data[]` (`dockey`, `code`, `description`, `stockgroup`, `suom`, `balsqty`, `isactive`), `total_count` |
| `stock_view_product` | Read | Gets one stock item by `dockey` or `code`. | `GET /stockitem/:DOCKEY`, `GET /stockitem/*?code=` | `dockey` or `code`* | `dockey`, `code`, `description`, `stockgroup`, `costingmethod`, `suom`, `sltax`, `phtax`, `irbm_classification`, `uom[]` |
| `stock_save_product` | Write | Creates or edits a stock item (read-modify-write with `updatecount`). No delete. | `POST /stockitem`, `PUT /stockitem/:DOCKEY` | `action`* (`create`, `edit`); `dockey` or `code` (edit only); `payload` + write params | `outcome`, `dockey` (when verified), `code` |
| `stock_find_master_data` | Read | Lists stock groups, categories, price tags, item templates or batches. | `GET /stockgroup`, `/stockcategory`, `/pricetag`, `/itemtemplate`, `/batch` | `type`* (`stock_group`, `stock_category`, `price_tag`, `item_template`, `batch`) + list params | `data[]` (`code` or `autokey`, `description`), `total_count` |
| `stock_save_master_data` | Write | Creates or edits a stock group, category, price tag, template or batch. No delete. | `POST` / `PUT` on `/stockgroup`, `/stockcategory`, `/pricetag`, `/itemtemplate`, `/batch` | `type`*; `action`* (`create`, `edit`); `key` (edit only); `payload` + write params | `outcome`, `key` (when verified) |
| `stock_check_balance` | Read | Gets real-time stock balance or month-end stock balance. | `GET /stockbalanceinquiry`, `GET /stockmonthendbalance` | `itemcode`; `month_end` (bool); `location` + list params | `data[]` (`itemcode`, `location`, `qty`, `uom`, `cost`) |
| `stock_find_documents` | Read | Lists stock received, issue, transfer, adjustment, assembly or disassembly documents. | `GET /stockreceived`, `/stockissue`, `/stocktransfer`, `/stockadjustment`, `/assembly`, `/disassembly` | `type`* (`received`, `issue`, `transfer`, `adjustment`, `assembly`, `disassembly`); `docno`, `docdate` + list params | `data[]` (`dockey`, `docno`, `docdate`, `description`, `docamt`, `cancelled`), `total_count` |
| `stock_view_document` | Read | Gets one stock document with lines by `dockey` or `docno`. | `GET /<stock_doc>/:DOCKEY`, `GET /<stock_doc>/*?docno=` | `type`*, `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, `itemcode`, `location`, `qty`, `uom`, `unitcost`), `updatecount` |
| `stock_create_document` | Write | Creates a stock document. | `POST /<stock_doc>` | `type`*; `header`*; `lines`* + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `stock_edit_document` | Write | Edits a stock document by read-modify-write (`updatecount = fetched + 1`, `dtlkey` validated). | `PUT /<stock_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*; `header_changes`; `line_ops[]` (`update` by `dtlkey`, `insert`, `remove`) + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `stock_cancel_document` | Destructive | Voids a stock document (`cancelled: true` via `PUT` with `updatecount`, record kept, reason appended to `note`). No delete. | `PUT /<stock_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |

### Sales (7 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `sales_find_documents` | Read | Searches stock-based sales documents (quotations, orders, Delivery Orders, invoices, cash sales, extra Delivery Orders, Debit Note / Credit Note/cancelled notes). For non-stock Accounts Receivable docs, use `payment_find_party_documents`. | `GET /salesquotation`, `/salesorder`, `/deliveryorder`, `/salesinvoice`, `/cashsales`, `/extradeliveryorder`, `/salesdebitnote`, `/salescreditnote`, `/salescancellednote` (+ `*listing`, `salesoutstanding*`) | `type`* (`quotation`, `order`, `delivery_order`, `invoice`, `cash_sales`, `extra_do`, `debit_note`, `credit_note`, `cancelled_note`); `outstanding_only` (bool); `docno`, `code` (customer), `docdate`, `postdate`, `agent` + list params | `data[]` (`dockey`, `docno`, `docdate`, `code`, `companyname`, `docamt`, `currencycode`, `cancelled`, `ta_status`), `total_count` |
| `sales_view_document` | Read | Gets one sales document with lines by `dockey` or `docno`. | `GET /<sales_doc>/:DOCKEY`, `GET /<sales_doc>/*?docno=` | `type`*, `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, ...), `docamt`, `localdocamt`, `ta_status`, `ta_uuid`, `eiv_validated_utc`, `updatecount` |
| `sales_create_document` | Write | Creates a stock-based sales document (quotation, order, delivery order, invoice, cash sales, extra DO, debit note, credit note, or cancelled note; defaults explicit; e-Invoice auto-submit flags blocked). | `POST /<sales_doc>` | `type`* (`quotation`, `order`, `delivery_order`, `invoice`, `cash_sales`, `extra_do`, `debit_note`, `credit_note`, `cancelled_note`); `header`*; `lines`* + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `sales_edit_document` | Write | Edits a sales document by read-modify-write (`updatecount = fetched + 1`, `dtlkey` validated). | `PUT /<sales_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*; `header_changes`; `line_ops[]` (`update` by `dtlkey`, `insert`, `remove`) + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `sales_cancel_document` | Destructive | Voids a sales document (`cancelled: true` via `PUT` with `updatecount`; blocked if submitted to MyInvois; reason appended to `note`). No delete. | `PUT /<sales_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |
| `sales_find_points` | Read | Lists member sales points transactions (optional membership pack). | `GET /memberpoint`, `GET /memberpoint/*`, `GET /salespointslisting` | `code`, `docno`, `docdate` + list params | `data[]` (`dockey`, `docno`, `docdate`, `code`, `points`, `cancelled`), `total_count` |
| `sales_save_points` | Write | Creates or edits a member sales points record (read-modify-write with `updatecount`). No delete. | `POST /memberpoint`, `PUT /memberpoint/:DOCKEY` | `action`* (`create`, `edit`); `dockey` or `docno` (edit only); `payload` + write params | `outcome`, `dockey` (when verified) |

### Purchasing (5 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `purchase_find_documents` | Read | Searches stock-based purchase documents (requests, orders, Goods Received, invoices, cash purchases, extra Goods Received, Debit Note/returned/cancelled notes). For non-stock Accounts Payable docs, use `payment_find_party_documents`. | `GET /purchaserequest`, `/purchaseorder`, `/goodsreceived`, `/purchaseinvoice`, `/cashpurchase`, `/extragoodsreceived`, `/purchasedebitnote`, `/purchasereturned`, `/purchasecancellednote` (+ `*listing`, `purchaseoutstanding*`) | `type`* (`request`, `order`, `goods_received`, `invoice`, `cash_purchase`, `extra_gr`, `debit_note`, `returned`, `cancelled_note`); `outstanding_only` (bool); `docno`, `code` (supplier), `docdate`, `postdate` + list params | `data[]` (`dockey`, `docno`, `docdate`, `code`, `companyname`, `docamt`, `currencycode`, `cancelled`), `total_count` |
| `purchase_view_document` | Read | Gets one purchase document with lines by `dockey` or `docno`. | `GET /<purchase_doc>/:DOCKEY`, `GET /<purchase_doc>/*?docno=` | `type`*, `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, ...), `docamt`, `localdocamt`, `updatecount` |
| `purchase_create_document` | Write | Creates a stock-based purchase document (request, order, goods received, invoice, cash purchase, extra goods received, debit note, returned/credit note, or cancelled note). | `POST /<purchase_doc>` | `type`* (`request`, `order`, `goods_received`, `invoice`, `cash_purchase`, `extra_gr`, `debit_note`, `returned`, `cancelled_note`); `header`*; `lines`* + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `purchase_edit_document` | Write | Edits a purchase document by read-modify-write (`updatecount = fetched + 1`, `dtlkey` validated). | `PUT /<purchase_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*; `header_changes`; `line_ops[]` (`update` by `dtlkey`, `insert`, `remove`) + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `purchase_cancel_document` | Destructive | Voids a purchase document (`cancelled: true` via `PUT` with `updatecount`; reason appended to `note`). No delete. | `PUT /<purchase_doc>/:DOCKEY` | `type`*, `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |

### Payments & Accounts Receivable / Accounts Payable Sub-ledger (10 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `payment_find_vouchers` | Read | Lists General Ledger cash-book vouchers (non-Accounts Receivable / Accounts Payable receipts, payments, bank adjustments). For customer/supplier payments, use `payment_find_party_documents`. | `GET /paymentvoucher`, `GET /receiptvoucher`, `GET /bankadjustment` (+ `gldocumentpv`, `gldocumentor`, `gldocumentba`) | `type`* (`payment_voucher`, `receipt_voucher`, `bank_adjustment`); `docno`, `docdate`, `paymentmethod` + list params | `data[]` (`dockey`, `docno`, `docdate`, `companyname`, `paymentmethod`, `docamt`, `cancelled`), `total_count` |
| `payment_view_voucher` | Read | Gets one General Ledger voucher or bank adjustment by `dockey` or `docno`. | `GET /paymentvoucher/:DOCKEY`, `GET /receiptvoucher/:DOCKEY`, `GET /bankadjustment/:DOCKEY` | `type`*, `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, ...), `chequenumber`, `docamt`, `updatecount` |
| `payment_create_voucher` | Write | Creates a General Ledger payment voucher, receipt voucher or bank adjustment. | `POST /paymentvoucher`, `POST /receiptvoucher`, `POST /bankadjustment` | `type`*; `header`*; `lines`* + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `payment_edit_voucher` | Write | Edits a General Ledger voucher or bank adjustment by read-modify-write (`updatecount`, `dtlkey` validated). | `PUT /paymentvoucher/:DOCKEY`, `PUT /receiptvoucher/:DOCKEY`, `PUT /bankadjustment/:DOCKEY` | `type`*, `dockey` or `docno`*; `header_changes`; `line_ops[]` + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `payment_cancel_voucher` | Destructive | Voids a General Ledger voucher or bank adjustment (`cancelled: true` via `PUT` with `updatecount`; reason appended to `note`). No delete. | `PUT /<voucher>/:DOCKEY` | `type`*, `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |
| `payment_find_party_documents` | Read | Lists Accounts Receivable / Accounts Payable sub-ledger (non-stock) docs: customer/supplier invoice, deposit, payment (with knockoffs), debit note, credit note, refund, contra. | `GET /customer{invoice,deposit,payment,debitnote,creditnote,refund,contra}`, `GET /supplier{...}` (+ `*listing`) | `party_type`* (`customer`, `supplier`); `doc_type`* (`invoice`, `deposit`, `payment`, `debit_note`, `credit_note`, `refund`, `contra`); `code`, `docno`, `docdate` + list params | `data[]` (`dockey`, `docno`, `docdate`, `code`, `docamt`, `unappliedamt`, `cancelled`), `total_count` |
| `payment_view_party_document` | Read | Gets one Accounts Receivable / Accounts Payable sub-ledger document (with knock-off lines) by `dockey` or `docno`. | `GET /<party_doc>/:DOCKEY`, `GET /<party_doc>/*?docno=` | `party_type`*, `doc_type`*, `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, ...), `knockoff[]`, `unappliedamt`, `updatecount` |
| `payment_create_party_document` | Write | Creates an Accounts Receivable / Accounts Payable sub-ledger document (use `doc_type: payment` + `knockoff` lines to settle invoices). | `POST /<party_doc>` | `party_type`*, `doc_type`*; `header`*; `lines`, `knockoff` + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `payment_edit_party_document` | Write | Edits an Accounts Receivable / Accounts Payable sub-ledger document by read-modify-write (`updatecount`, `dtlkey` validated). | `PUT /<party_doc>/:DOCKEY` | `party_type`*, `doc_type`*, `dockey` or `docno`*; `header_changes`; `line_ops[]`, `knockoff` + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `payment_cancel_party_document` | Destructive | Voids an Accounts Receivable / Accounts Payable sub-ledger document (`cancelled: true` via `PUT` with `updatecount`; blocked if e-Invoice submitted). No delete. | `PUT /<party_doc>/:DOCKEY` | `party_type`*, `doc_type`*, `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |

### Accounting (6 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `ledger_find_journal_entries` | Read | Lists journal entries. | `GET /journalentry`, `GET /journalentry/*`, `GET /gldocumentje` | `docno`, `docdate`, `postdate` + list params | `data[]` (`dockey`, `docno`, `docdate`, `description`, `docamt`, `cancelled`), `total_count` |
| `ledger_view_journal_entry` | Read | Gets one journal entry with debit/credit lines by `dockey` or `docno`. | `GET /journalentry/:DOCKEY`, `GET /journalentry/*?docno=` | `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, `account`, `dr`, `cr`, `project`), `updatecount` |
| `ledger_create_journal_entry` | Write | Creates a journal entry (debits must equal credits, checked before dispatch). | `POST /journalentry` | `header`*; `lines`* + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `ledger_edit_journal_entry` | Write | Edits a journal entry by read-modify-write (`updatecount`, `dtlkey` validated). | `PUT /journalentry/:DOCKEY` | `dockey` or `docno`*; `header_changes`; `line_ops[]` + write params | `outcome`, `header`, `lines[]`, `updatecount` |
| `ledger_cancel_journal_entry` | Destructive | Voids a journal entry (`cancelled: true` via `PUT` with `updatecount`; reason appended to `note`). No delete. | `PUT /journalentry/:DOCKEY` | `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |
| `ledger_find_bank_reconciliation` | Read | Lists bank reconciliation records. | `GET /glbankreconlisting` | `account`, `date_from`, `date_to` + list params | `data[]` (`docno`, `docdate`, `description`, `amount`, `reconciled`) |

### Reports (6 tools)

All report parameters use `snake_case` in the MCP layer and are mapped server-side to SQL's PascalCase query parameters. Inapplicable parameters for a given `report_type` are rejected with an error listing valid parameters (never ignored silently). Reports return the top `50` rows with `totals` and `has_more`; full results export via `report_view_pdf`. *(Verify 50-record GET cap and totals behavior on multi-page reports in sandbox.)*

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `report_financial` | Read | Runs native SQL Account General Ledger financial reports (not server-computed). | `GET /glprofitloss`, `/glbalancesheet`, `/gltrialbalance`, `/glcashflowstatement`, `/glprofitlosscashflow`, `/glledger`, `/glreceiptpayment`, `/gljournaloftransaction`, `/gltransactionsummary`, `/gldocumentcb` | `report_type`* (`profit_loss`, `balance_sheet`, `trial_balance`, `cash_flow`, `project_pl_cash_flow`, `ledger`, `receipt_payment`, `journal_of_transaction`, `transaction_summary`, `cash_book`); `date_from`, `date_to` (`YYYY-MM-DD`); `acc_level` (int); `include_zero_balance` (bool); `all_projects` (bool); `project_codes[]`; `consolidate` (bool) | `report_type`, `as_of`, `rows[]` (`account`, `description`, `amount`, `sub_rows[]`), `totals` |
| `report_ageing` | Read | Runs native Accounts Receivable / Accounts Payable ageing, due documents, balance, statement & Post-Dated Cheque reports. | `GET /customeraging`, `/supplieraging`, `/customerdue`, `/supplierdue`, `/customerbalance`, `/supplierbalance`, `/customerstatement`, `/supplierstatement`, `/customerpostdatedchequelisting`, `/supplierpostdatedchequelisting` | `party_type`* (`customer`, `supplier`); `report_type`* (`aging`, `due`, `balance`, `statement`, `pdc`); `aging_date` (`YYYY-MM-DD`); `date_to`; `aging_on` (`doc_date`, `due_date`); `group_by`; `include_pdc` (bool); `include_zero_balance` (bool); `company_codes[]` | `party_type`, `as_of`, `rows[]` (`code`, `companyname`, `current`, `d30`, `d60`, `d90_plus`, `total`), `totals` |
| `report_sales_summary` | Read | Runs native sales analysis, yearly sales, P&L by doc, price history & picking list. | `GET /salesanalysisbydocument`, `/salesyearlyanalysis`, `/salesprofitloss`, `/salesprofitlossserialno`, `/salespricehistory`, `/salespickinglist`, `/customeranalysisbydocument`, `/customersalescollectionanalysis` | `report_type`* (`analysis_by_doc`, `yearly`, `profit_loss`, `profit_loss_serial`, `price_history`, `picking_list`, `customer_analysis`, `bills_collection`); `date_from`, `date_to`; `customer_code`; `agent` | `report_type`, `rows[]`, `totals` (`docamt`, `cost`, `profit`), `as_of` |
| `report_purchase_summary` | Read | Runs native purchase analysis, yearly purchase & price history reports. | `GET /purchaseanalysisbydocument`, `/purchaseyearlyanalysis`, `/purchasepricehistory`, `/supplieranalysisbydocument`, `/supplierpurchasepaymentanalysis` | `report_type`* (`analysis_by_doc`, `yearly`, `price_history`, `supplier_analysis`, `bills_payment`); `date_from`, `date_to`; `supplier_code` | `report_type`, `rows[]`, `totals`, `as_of` |
| `report_stock` | Read | Runs native stock card, ageing, analysis, batch expiry, reorder, physical worksheet & serial reports. | `GET /stockcard`, `/stockcardqty`, `/stockaging`, `/stockanalysis`, `/stockbatchexpiry`, `/stockreorderadvice`, `/stockphysicalworksheet`, `/stockserialnumberconflict`, `/stockserialnumberoutstanding` | `report_type`* (`card`, `card_qty`, `aging`, `analysis`, `batch_expiry`, `reorder_advice`, `physical_worksheet`, `serial_conflict`, `serial_outstanding`); `item_code`; `location`; `date_from`, `date_to` | `report_type`, `rows[]`, `as_of` |
| `report_view_pdf` | Read | Exports any supported SQL document or report as an expiring download link or MCP resource (never raw base64 in model context; size-capped & audited). | `GET /<endpoint>/:DOCKEY` or `GET /<report_endpoint>/` with header `Content-Type: application/pdf;template=` | `endpoint_type`*; `dockey` or `docno` (for documents); `template` (allowlisted); `report_params` | `resource_uri`, `expires_at`, `size_bytes`, `filename` |

### e-Invoice (3 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `einvoice_view_status` | Read | Checks LHDN MyInvois status, UUID, long ID, and validation timestamps (converted to `UTC+8` for display). | `GET /salesinvoice/:DOCKEY`, `/salescreditnote/:DOCKEY`, `/salesdebitnote/:DOCKEY`, `/cashsales/:DOCKEY`, `/customerinvoice/:DOCKEY`, `/customercreditnote/:DOCKEY`, `/customerdebitnote/:DOCKEY` | `type`* (`sales_invoice`, `sales_credit_note`, `sales_debit_note`, `cash_sales`, `customer_invoice`, `customer_credit_note`, `customer_debit_note`); `dockey` or `docno`* | `docno`, `ta_status`, `ta_uuid`, `irbm_internalid`, `irbm_longid`, `irbm_typeversion`, `eiv_utc` (`UTC+8`), `eiv_validated_utc` (`UTC+8`), `peppol_status` |
| `einvoice_check_readiness` | Read | Read-only check listing issues to fix before a human submits in SQL Account. | `GET /<doc>/:DOCKEY`, `GET /customer/:CODE`, `GET /profile`, `GET /stockitem/:DOCKEY` | `type`*; `dockey` or `docno`* | `ready`, `issues[]` (`field`, `severity`, `message`), `checked_at` |
| `einvoice_find_pending` | Read | Lists invoices/notes not yet submitted to MyInvois (filtered via indexed `eiv_utc` / `docdate`, sorted locally). | `GET /salesinvoice`, `/salescreditnote`, `/salesdebitnote`, `/cashsales`, `/customerinvoice` | `type`*; `docdate` range; `code` (customer) + list params | `data[]` (`dockey`, `docno`, `docdate`, `code`, `docamt`, `ta_status`, `eiv_validated_utc`), `total_count` |

### Operations & Fixed Assets (8 tools)

| Tool Name | Access | What It Does | SQL Account API | Parameters | Output |
|---|---|---|---|---|---|
| `job_find_orders` | Read | Lists job orders (optional pack). | `GET /joborder`, `GET /joborder/*` | `docno`, `docdate`, `code` + list params | `data[]` (`dockey`, `docno`, `docdate`, `description`, `cancelled`), `total_count` |
| `job_view_order` | Read | Gets one job order by `dockey` or `docno`. | `GET /joborder/:DOCKEY`, `GET /joborder/*?docno=` | `dockey` or `docno`* | `header`, `lines[]` (`dtlkey`, ...), `updatecount` |
| `job_save_order` | Write | Creates or edits a job order (read-modify-write with `updatecount`). No delete. | `POST /joborder`, `PUT /joborder/:DOCKEY` | `action`* (`create`, `edit`); `dockey` or `docno` (edit only); `payload` + write params | `outcome`, `dockey` (when verified), `docno` (when verified) |
| `job_cancel_order` | Destructive | Voids a job order (`cancelled: true` via `PUT` with `updatecount`). No delete. | `PUT /joborder/:DOCKEY` | `dockey` or `docno`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |
| `asset_find_records` | Read | Lists asset groups, asset items or asset disposals/write-offs (optional pack). | `GET /assetgroup`, `GET /assetitem`, `GET /assetdisposal` (+ `/*`) | `type`* (`group`, `item`, `disposal`) + list params | `data[]` (`autokey`, `code`, `description`, `cancelled`), `total_count` |
| `asset_view_record` | Read | Gets one asset group, item or disposal by `autokey`. | `GET /assetgroup/:AUTOKEY`, `GET /assetitem/:AUTOKEY`, `GET /assetdisposal/:AUTOKEY` | `type`*, `autokey`* | Allowlisted asset record, `updatecount` |
| `asset_save_record` | Write | Creates or edits an asset group, item or disposal (read-modify-write with `updatecount`). No delete. | `POST` / `PUT` on `/assetgroup`, `/assetitem`, `/assetdisposal` | `type`*; `action`* (`create`, `edit`); `autokey` (edit only); `payload` + write params | `outcome`, `autokey` (when verified) |
| `asset_cancel_disposal` | Destructive | Voids an asset disposal/write-off (`cancelled: true` via `PUT` with `updatecount`). No delete. | `PUT /assetdisposal/:AUTOKEY` | `autokey`*, `reason`* (max 200) + destructive params | `outcome`, `cancelled: true` |

## 5. SQL Accounting Design Rules

### 5.1 Authentication, On-Premise & Least Privilege
- **AWSv4 on `https://api.sql.my`**: `APICollection-20261208.json` specifies `region: ap-southeast-5`, `service: sqlaccount` (verify against `ap-southeast-1` / `execute-api` from older wiki snapshots in sandbox).
- **Separate SQL API users**: Generating an API secret key locks a SQL user out of interactive login. Use dedicated SQL API users for `/mcp/read`, `/mcp/write`, and `/mcp/destructive`.
- **On-premise availability**: SQL on-premise API runs on the customer's Windows machine (port 443). `/health` must distinguish `on_prem_unreachable` from `auth_failed`, and the MCP server must throttle well below 50 req/s and avoid heavy cache refreshes during working hours.

### 5.2 Optimistic Locking (`updatecount`), Line Safety (`dtlkey`) & Void Only
- **Optimistic locking**: SQL rejects `PUT` with `"Record has been changed by another user"` unless `updatecount === fetched.updatecount + 1`. Every edit and void (`PUT`) must fetch first, increment `updatecount`, and abort/re-preview on conflict (never blind-retry). `confirmation_token` is bound to `dockey`/key, `updatecount`, and payload hash.
- **Line keys (`dtlkey`)**: On `PUT`, a missing, `-1`, or invalid `dtlkey` silently inserts a new line. Every edit must validate each `dtlkey` against the freshly fetched document and use explicit `line_ops[]` (`update`, `insert`, `remove`).
- **Void only, no Delete**: All 68 `DELETE` endpoints are excluded. `*_cancel_*` tools void documents via `PUT` setting `cancelled: true` and appending `[VOID: <reason>]` to `note` (preserving existing text).

### 5.3 Data Safety, PDPA & Idempotency
- **Allowlisted outputs**: Never return raw provider objects. Redact all `*cred*`, `*secret*`, `*password*`, `*key*` fields (e.g., `myinvois_productioncred`, `myinvois_sandboxcred`, `peppolapikey`) and `logo` fields. Mask `idno` by default.
- **Idempotency**: Use `docno: "<<New>>"` for auto-numbering and embed `operation_id` in a reference field (`docref4`) for timeout recovery. Never blind-retry `POST` creates.
- **Indexed vs master filters**: `GET /<resource>/*` only supports indexed filters (`code`, `docdate`, `docno`, `postdate`, `eiv_utc`). Disallow `include_details: true` with non-indexed filters.

### 5.4 e-Invoice: Human Submits
- No `einvoice_submit` tool. `ta_status`, `ta_uuid`, `irbm_internalid`, `irbm_longid`, `eiv_utc`, `eiv_validated_utc`, and `peppol_status` are read-only.
- Edit and void previews must display `ta_status`, `ta_uuid`, and `eiv_validated_utc` (`UTC+8`). `*_cancel_*` is blocked if already submitted to MyInvois.

### 5.5 Performance, Caching & Throttling
- **Master-data cache (`search_text`)**: Refresh incrementally via `lastmodified` if filterable; otherwise refresh on a TTL outside working hours with stale-while-revalidate. Invalidate a cache entry immediately after a write to that record, and never refresh all caches at once.
- **Per-tenant throttling (starting values)**: Concurrency cap of `4`, `~10 req/s`, and max `1` heavy report at a time per tenant.
- **Resilience**: Exponential backoff on 5xx/timeouts, plus a circuit breaker that marks the tenant `on_prem_unreachable` after repeated failures. Record per-tenant latency for tuning.

### 5.6 Tool Pack Manifest (70 tools)
The server filters `tools/list` per tenant, route, and enabled pack (unlicensed `type` enum values such as `assembly`/`disassembly` or `bank_adjustment` are also stripped):

```yaml
packs:
  core_read:            # 22 tools, enabled by default, route /mcp/read
    default: true
    tools: [setup_view_company_profile, setup_find_lookup_data, setup_view_lookup_item, setup_find_accounts, setup_view_account, contact_find_customers, contact_view_customer, contact_find_suppliers, contact_view_supplier, stock_find_products, stock_view_product, stock_check_balance, sales_find_documents, sales_view_document, purchase_find_documents, purchase_view_document, payment_find_party_documents, payment_view_party_document, report_financial, report_ageing, report_sales_summary, einvoice_view_status]
  extended_read:        # 14 tools, enabled by default, route /mcp/read
    default: true
    tools: [stock_find_documents, stock_view_document, stock_find_master_data, payment_find_vouchers, payment_view_voucher, ledger_find_journal_entries, ledger_view_journal_entry, ledger_find_bank_reconciliation, report_purchase_summary, report_stock, report_view_pdf, einvoice_check_readiness, einvoice_find_pending, setup_view_attachment]
  doc_write:            # 8 tools, route /mcp/write
    default: false
    tools: [sales_create_document, sales_edit_document, purchase_create_document, purchase_edit_document, stock_create_document, stock_edit_document, ledger_create_journal_entry, ledger_edit_journal_entry]
  payment_write:        # 4 tools, route /mcp/write
    default: false
    tools: [payment_create_voucher, payment_edit_voucher, payment_create_party_document, payment_edit_party_document]
  master_write:         # 5 tools, route /mcp/write
    default: false
    tools: [contact_save_customer, contact_save_supplier, stock_save_product, stock_save_master_data, setup_save_lookup_item]
  void:                 # 6 tools, route /mcp/destructive
    default: false
    tools: [sales_cancel_document, purchase_cancel_document, stock_cancel_document, payment_cancel_voucher, payment_cancel_party_document, ledger_cancel_journal_entry]
  admin_setup:          # 1 tool, route /mcp/write (admin tier, phase 2)
    default: false
    tools: [setup_save_account]
  optional_membership:  # 2 tools (member points module)
    default: false
    tools: [sales_find_points, sales_save_points]
  optional_job:         # 4 tools (job order module)
    default: false
    tools: [job_find_orders, job_view_order, job_save_order, job_cancel_order]
  optional_asset:       # 4 tools (fixed asset module)
    default: false
    tools: [asset_find_records, asset_view_record, asset_save_record, asset_cancel_disposal]
```
