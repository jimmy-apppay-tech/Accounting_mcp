# Xero Accounting MCP Specification

**49 tools** across **8 sections**: 29 Read, 16 Write, 4 Destructive (using the shared `section_verb_object` naming from `AutoCount_MCP_SPEC_V5.md`).
Built against `AutoCount_Cloud_vs_Xero_API_Comparison.md`. The **9 tools** with no equivalent in Xero's standard Accounting API (stock adjustments/transfers, journal settlements, and LHDN e-Invoice) are **excluded** from the Xero toolset; any unsupported sub-operation (such as warehouses/`location` or `sales_agent`) **must** return an explicit `UNSUPPORTED` error rather than substituting transactions.

## 1. Endpoints

Proposed. Replace `<host>` with your deployment. Routes group tools by access; permissions are enforced per key.

| Purpose | Method | Endpoint |
|---|---|---|
| MCP Read (Streamable HTTP): enabled and authorised Read tools | `POST` | `https://<host>/mcp/read` |
| MCP Write (Streamable HTTP): all Write tools | `POST` | `https://<host>/mcp/write` |
| MCP Destructive (Admin Key): void/delete tools, off by default | `POST` | `https://<host>/mcp/destructive` |
| Health Check | `GET` | `https://<host>/health` |

## 2. Headers & Authentication (OAuth 2.0)

### Client → MCP Server

- `Content-Type: application/json` *(required)*
- `Accept: application/json, text/event-stream` *(required for Streamable HTTP)*
- `Authorization: Bearer <mcp_api_key>` *(required — your MCP key)*
- `x-company-id: <company_id>` *(required — selects the client company; validated against server-side tenant binding)*

### MCP Server → Xero Accounting API (OAuth 2.0)

> **OAuth 2.0 Credential & Tenant Model:** Unlike AutoCount's static `Key-ID` / `API-Key` / `accountBookId`, the Xero adapter authenticates using **OAuth 2.0** (`Authorization: Bearer <xero_access_token>`) and **`Xero-tenant-id: <xero_tenant_id>`** stored encrypted on the server per company — never sent by the client or model.
> - **Token lifecycle:** Access tokens expire (~30 min); the server must manage encrypted refresh tokens, automatic refresh with locking, and reconnection prompts when revoked or expired.
> - **Authorised scopes:** Confirm required OAuth 2.0 scopes per deployment tier (e.g., `accounting.transactions`, `accounting.transactions.read`, `accounting.contacts`, `accounting.settings`, `accounting.reports.read`, `offline_access`).
> - **Tenant isolation:** Bind `xero_tenant_id` and OAuth connection ID server-side to the customer's MCP key; never trust `x-company-id` alone.

```bash
curl -X POST https://<host>/mcp/read \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "x-company-id: <company_id>" \
  -H "Authorization: Bearer <mcp_api_key>" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"contact_view_customer","arguments":{"code":"<contact_id_or_code>"}}}'
```

## 3. What This MCP Can Do (Overview)

Classifications follow `AutoCount_Cloud_vs_Xero_API_Comparison.md`: `Direct`, `Alternative`, `Limited`, and `Workaround`.

### Setup (6 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| Get company profile | `setup_view_company_profile` | Read | Direct |
| List areas, departments, payment methods & doc formats (`location` & `sales_agent` excluded) | `setup_find_lookup_data` | Read | Limited |
| Search chart of accounts | `setup_find_accounts` | Read | Direct |
| List tax rates (mapped from tax entities) | `setup_find_tax_entities` | Read | Limited |
| Get tax rate details | `setup_view_tax_entity` | Read | Limited |
| Create or edit tax rate | `setup_save_tax_entity` | Write | Limited |

### Contacts (6 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List customers | `contact_find_customers` | Read | Limited |
| Get customer details | `contact_view_customer` | Read | Alternative |
| Create or edit customer | `contact_save_customer` | Write | Limited |
| List suppliers | `contact_find_suppliers` | Read | Limited |
| Get supplier details | `contact_view_supplier` | Read | Alternative |
| Create or edit supplier | `contact_save_supplier` | Write | Limited |

### Products and Stock (4 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List products (items) | `stock_find_products` | Read | Direct |
| Get product details | `stock_view_product` | Read | Direct |
| Create or edit product | `stock_save_product` | Write | Direct |
| Get stock balance (company-wide tracked items; no warehouse split) | `stock_check_balance` | Read | Limited |

### Sales (7 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List quotations, invoices or credit notes | `sales_find_documents` | Read | Direct |
| Get sales document details | `sales_view_document` | Read | Direct |
| Get sales invoice or credit note settlements | `sales_view_document_settlements` | Read | Alternative |
| Create quotation, invoice or credit note | `sales_create_document` | Write | Direct |
| Edit quotation, invoice or credit note | `sales_edit_document` | Write | Direct |
| Update quotation status | `sales_set_quotation_status` | Write | Direct |
| Void/delete quotation, invoice or credit note | `sales_cancel_document` | Destructive | Limited |

### Purchasing (7 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List purchase orders, invoices or supplier credit notes | `purchase_find_documents` | Read | Direct / Limited |
| Get purchase document details | `purchase_view_document` | Read | Direct / Limited |
| Get purchase invoice or credit note settlements | `purchase_view_document_settlements` | Read | Alternative / Limited |
| Create purchase order, invoice or supplier credit note | `purchase_create_document` | Write | Direct / Limited |
| Edit purchase order, invoice or supplier credit note | `purchase_edit_document` | Write | Direct / Limited |
| Update purchase order status | `purchase_set_order_status` | Write | Direct |
| Void/delete purchase order, invoice or supplier credit note | `purchase_cancel_document` | Destructive | Limited |

### Payments (6 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List payments or bank transactions | `payment_find_vouchers` | Read | Workaround |
| Get payment or bank transaction details | `payment_view_voucher` | Read | Alternative |
| Get payment settlement details | `payment_view_voucher_settlements` | Read | Workaround |
| Create payment or bank transaction | `payment_create_voucher` | Write | Alternative |
| Edit bank transaction (payments require reverse & recreate) | `payment_edit_voucher` | Write | Workaround |
| Delete/void payment or bank transaction | `payment_cancel_voucher` | Destructive | Limited |

### Accounting (10 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| List manual journal entries | `ledger_find_journal_entries` | Read | Limited |
| Get manual journal entry details | `ledger_view_journal_entry` | Read | Limited |
| Create manual journal entry | `ledger_create_journal_entry` | Write | Limited |
| Edit manual journal entry | `ledger_edit_journal_entry` | Write | Limited |
| Void/delete manual journal entry | `ledger_cancel_journal_entry` | Destructive | Limited |
| List outstanding customer or supplier items | `ledger_find_outstanding_items` | Read | Alternative |
| List allocations / settlements across payments & credits | `ledger_find_settlements` | Read | Workaround |
| Get allocation / settlement details | `ledger_view_settlement` | Read | Workaround |
| Create allocation / settlement | `ledger_create_settlement` | Write | Workaround |
| Edit allocation (reverse & recreate) | `ledger_edit_settlement` | Write | Workaround |

### Reports (3 tools)

| Function | Tool Name | Access | Xero Support |
|---|---|---|---|
| Generate sales summary report (server-computed) | `report_sales_summary` | Read | Alternative |
| Generate purchase summary report (server-computed) | `report_purchase_summary` | Read | Alternative |
| Generate receivable/payable ageing report (native Xero Reports) | `report_ageing` | Read | Direct |

## 4. Tools Specification

`*` = required. `+ list params` = `page`, `limit` (default 20, max 50), `cursor`, `fields[]`. `+ write params` = `dry_run`, `operation_id*`, `confirmation_token`. `+ destructive params` = same as write + separate destructive permission.

### Setup (6 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `setup_view_company_profile` | Read | Direct | Shows the organisation profile (name, legal name, tax/registration numbers, base currency, address). | `GET /Organisation` | none | `company_name`, `legal_name`, `register_no`, `tax_register_no`, `home_currency`, `address` |
| `setup_find_lookup_data` | Read | Limited | Lists reference data: `area` & `department` (TrackingCategories), `payment_method` (Bank Accounts / PaymentServices), `doc_number_format` (Organisation invoice settings). Returns `UNSUPPORTED` if `location` or `sales_agent` is requested. | `GET /TrackingCategories`, `GET /Accounts`, `GET /PaymentServices`, `GET /Organisation` | `type`* (`area`, `department`, `payment_method`, `doc_number_format`); `active_only` + list params | `data[]` (`code`, `name`), `total_count`. Rejects `location` and `sales_agent` with `UNSUPPORTED`. |
| `setup_find_accounts` | Read | Direct | Searches the chart of accounts. | `GET /Accounts` | `search_text`; `active_only`; `account_types[]` (mapped to Xero `Class`/`Type`); `special_account_types[]` (e.g. `BANK`) + list params | `data[]` (`account_no`, `description`, `acc_type`, `special_acc_type`), `total_count` |
| `setup_find_tax_entities` | Read | Limited | Lists Xero tax rates (not AutoCount e-invoice tax entities with TIN/BRN). | `GET /TaxRates` | + list params | `data[]` (`tax_type`, `name`, `effective_rate`, `status`), `total_count` |
| `setup_view_tax_entity` | Read | Limited | Gets one Xero tax rate by name or `TaxType`. | `GET /TaxRates` | `tax_entity_id`* (or `tax_type`) | `name`, `tax_type`, `effective_rate`, `tax_components[]` |
| `setup_save_tax_entity` | Write | Limited | Creates or edits a Xero tax rate (tax rates only; not an e-invoice tax entity). | `POST /TaxRates`, `PUT /TaxRates` | `action`* (`create`, `edit`); `tax_entity_id` (edit only); tax rate payload + write params | `status`, `tax_type` |

### Contacts (6 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `contact_find_customers` | Read | Limited | Lists contacts with `IsCustomer == true`. New contacts without transactions may not yet have this flag set. | `GET /Contacts` (`where=IsCustomer==true`) | `active_only`; `search_text` + list params | `data[]` (`code`, `company_name`, `currency_code`, `is_active`), `total_count` |
| `contact_view_customer` | Read | Alternative | Gets one contact by `ContactNumber` or `ContactID` (shared contact record may serve both customer & supplier roles). | `GET /Contacts/{ContactID}` | `code`* | `code`, `company_name`, `credit_term`, `credit_limit`, `currency_code`, `address` |
| `contact_save_customer` | Write | Limited | Creates or edits a contact in Xero `Contacts` (read-modify-write for edits). Archive only; no hard delete. | `POST /Contacts`, `PUT /Contacts/{ContactID}` | `action`* (`create`, `edit`); `code` (edit only); contact payload + write params | `status`, `code` |
| `contact_find_suppliers` | Read | Limited | Lists contacts with `IsSupplier == true`. New contacts without bills may not yet have this flag set. | `GET /Contacts` (`where=IsSupplier==true`) | `active_only`; `search_text` + list params | `data[]` (`code`, `company_name`, `currency_code`, `is_active`), `total_count` |
| `contact_view_supplier` | Read | Alternative | Gets one contact by `ContactNumber` or `ContactID` (shared contact record). | `GET /Contacts/{ContactID}` | `code`* | `code`, `company_name`, `credit_term`, `currency_code`, `address` |
| `contact_save_supplier` | Write | Limited | Creates or edits a supplier contact in Xero `Contacts` (read-modify-write for edits). Archive only; no hard delete. | `POST /Contacts`, `PUT /Contacts/{ContactID}` | `action`* (`create`, `edit`); `code` (edit only); contact payload + write params | `status`, `code` |

### Products and Stock (4 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `stock_find_products` | Read | Direct | Lists Xero items, optionally filtered by tracked status or search text. | `GET /Items` | `product_types[]` (tracked vs untracked); `statuses[]`; `search_text` + list params | `data[]` (`product_code`, `product_name`, `product_type`, `price`, `status`), `total_count` |
| `stock_view_product` | Read | Direct | Gets one Xero item by `Code` or `ItemID` (no native variants/multi-packs/bundles). | `GET /Items/{ItemID}` | `code`* | `product_code`, `product_name`, `unit`, `price`, `cost`, `is_tracked` |
| `stock_save_product` | Write | Direct | Creates or edits a Xero item (read-modify-write for edits). | `POST /Items`, `PUT /Items/{ItemID}` | `action`* (`create`, `edit`); `code` (edit only); item payload + write params | `status`, `product_code` |
| `stock_check_balance` | Read | Limited | Gets `QuantityOnHand` for tracked Xero items. **Company-wide only — no warehouse/location split.** | `GET /Items/{ItemID}`, `GET /Items` | `codes[]`* (max 50 per call) | `data[]` (`stock_code`, `qty`, `total_cost_pool`). Returns `UNSUPPORTED` if a `location` filter is requested. |

### Sales (7 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `sales_find_documents` | Read | Direct | Searches quotes, sales invoices (`ACCREC`), or credit notes (`ACCRECCREDIT`). | `GET /Quotes`, `GET /Invoices`, `GET /CreditNotes` | `type`* (`quotation`, `invoice`, `credit_note`); `date`, `modified_date`; `doc_no`; `customer_code` + list params | `data[]` (`doc_no`, `doc_date`, `customer_code`, `final_total`, `outstanding_amount`, `due_date`, `currency_code`, `document_status`), `total_count` |
| `sales_view_document` | Read | Direct | Gets one sales quote, invoice, or credit note with line items. | `GET /Quotes/{QuoteID}`, `GET /Invoices/{InvoiceID}`, `GET /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`* | `header`, `lines[]`, `tax`, `total_ex_tax`, `final_total` |
| `sales_view_document_settlements` | Read | Alternative | Reads payments and credit/prepayment/overpayment allocations attached to an invoice or credit note. | `GET /Invoices/{InvoiceID}`, `GET /CreditNotes/{CreditNoteID}` | `type`* (`invoice`, `credit_note`), `doc_no`* | `settlements[]` (`doc_no`, `date`, `amount`, `source_type`) |
| `sales_create_document` | Write | Direct | Creates a quote, sales invoice (`ACCREC`), or credit note (`ACCRECCREDIT`). | `POST /Quotes`, `POST /Invoices`, `POST /CreditNotes` | `type`*; `header`*; `lines`*; `auto_fill` + write params | `status`, `doc_no` |
| `sales_edit_document` | Write | Direct | Edits a quote, invoice, or credit note by read-modify-write (`POST` by ID; restricted when `PAID` or locked). | `POST /Quotes/{QuoteID}`, `POST /Invoices/{InvoiceID}`, `POST /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`*; `header_changes`; `lines` + write params | `status`, `header`, `lines[]` |
| `sales_set_quotation_status` | Write | Direct | Updates a quote's status using Xero allowed transitions (`DRAFT`, `SENT`, `ACCEPTED`, `DECLINED`, `INVOICED`, `DELETED`). | `POST /Quotes/{QuoteID}` | `doc_no`*; `document_status`* + write params | `status` |
| `sales_cancel_document` | Destructive | Limited | Voids or deletes a sales document (`DELETED` for quotes; `VOIDED` or `DELETED` for invoices/credit notes; paid documents require removing allocations first). | `POST /Quotes/{QuoteID}`, `POST /Invoices/{InvoiceID}`, `POST /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`*, `reason`* + destructive params | `status` |

### Purchasing (7 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `purchase_find_documents` | Read | Direct / Limited | Searches purchase orders, bills (`ACCPAY`), or supplier credit notes (`ACCPAYCREDIT` — financial credit only, no physical return workflow). | `GET /PurchaseOrders`, `GET /Invoices`, `GET /CreditNotes` | `type`* (`order`, `invoice`, `return`); `date`, `modified_date`; `doc_no`; `supplier_code` + list params | `data[]` (`doc_no`, `doc_date`, `supplier_code`, `final_total`, `due_date`, `currency_code`, `document_status`), `total_count` |
| `purchase_view_document` | Read | Direct / Limited | Gets one purchase order, bill, or supplier credit note with lines. | `GET /PurchaseOrders/{PurchaseOrderID}`, `GET /Invoices/{InvoiceID}`, `GET /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`* | `header`, `lines[]`, `tax`, `total_ex_tax`, `final_total` |
| `purchase_view_document_settlements` | Read | Alternative / Limited | Reads payments and credit allocations attached to a bill or supplier credit note. | `GET /Invoices/{InvoiceID}`, `GET /CreditNotes/{CreditNoteID}` | `type`* (`invoice`, `return`), `doc_no`* | `settlements[]` (`doc_no`, `date`, `amount`, `source_type`) |
| `purchase_create_document` | Write | Direct / Limited | Creates a purchase order, bill (`ACCPAY`), or supplier credit note (`ACCPAYCREDIT` — financial credit only). | `POST /PurchaseOrders`, `POST /Invoices`, `POST /CreditNotes` | `type`*; `header`*; `lines`*; `auto_fill` + write params | `status`, `doc_no` |
| `purchase_edit_document` | Write | Direct / Limited | Edits a purchase order, bill, or supplier credit note by read-modify-write. | `POST /PurchaseOrders/{PurchaseOrderID}`, `POST /Invoices/{InvoiceID}`, `POST /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`*; `header_changes`; `lines` + write params | `status`, `header`, `lines[]` |
| `purchase_set_order_status` | Write | Direct | Updates a purchase order's status (`DRAFT`, `SUBMITTED`, `AUTHORISED`, `BILLED`, `DELETED`). | `POST /PurchaseOrders/{PurchaseOrderID}` | `doc_no`*; `document_status`* + write params | `status` |
| `purchase_cancel_document` | Destructive | Limited | Voids or deletes a purchase document (`DELETED` for POs; `VOIDED`/`DELETED` for bills and supplier credit notes; paid docs require special handling). | `POST /PurchaseOrders/{PurchaseOrderID}`, `POST /Invoices/{InvoiceID}`, `POST /CreditNotes/{CreditNoteID}` | `type`*, `doc_no`*, `reason`* + destructive params | `status` |

### Payments (6 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `payment_find_vouchers` | Read | Workaround | Lists invoice payments (`Payments`) and standalone spend/receive money (`BankTransactions`) normalised into one list. | `GET /Payments`, `GET /BankTransactions` | `kind` (`payment`, `receipt`); `date`, `modified_date`; `doc_no` + list params | `data[]` (`doc_no`, `doc_date`, `doc_type`, `deal_with`, `total`, `is_reconciled`), `total_count` |
| `payment_view_voucher` | Read | Alternative | Gets one invoice `Payment` or standalone `BankTransaction`. | `GET /Payments/{PaymentID}`, `GET /BankTransactions/{BankTransactionID}` | `doc_no`* | `header`, `lines[]`, `payment_details[]`, `is_reconciled` |
| `payment_view_voucher_settlements` | Read | Workaround | Shows which invoice(s) a `Payment` settled (`BankTransactions` have no invoice settlements). | `GET /Payments/{PaymentID}`, `GET /BankTransactions/{BankTransactionID}` | `doc_no`* | `settlements[]` (`invoice_no`, `date`, `amount`) |
| `payment_create_voucher` | Write | Alternative | Creates an invoice `Payment` (when settling an invoice) or a `BankTransaction` (`SPEND`/`RECEIVE` for standalone). | `PUT /Payments`, `PUT /BankTransactions` | `kind`*; `header`*; `lines`*; `payment_details`* + write params | `status`, `doc_no` |
| `payment_edit_voucher` | Write | Workaround | Edits an unreconciled `BankTransaction`. Invoice `Payments` cannot be edited in Xero — requires delete/reverse and recreate. | `POST /BankTransactions/{BankTransactionID}` (or delete+recreate `Payments`) | `doc_no`*; `header_changes`; `lines` + write params | `status`, `header`, `lines[]` |
| `payment_cancel_voucher` | Destructive | Limited | Deletes/voids a `Payment` or `BankTransaction`. Blocked if already bank-reconciled in Xero. | `POST /Payments/{PaymentID}`, `POST /BankTransactions/{BankTransactionID}` | `doc_no`*, `reason`* + destructive params | `status` |

### Accounting (10 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `ledger_find_journal_entries` | Read | Limited | Searches Xero `ManualJournals` (manual journals only; system journals are separate). | `GET /ManualJournals` | `date`, `modified_date`; `doc_no` + list params | `data[]` (`doc_no`, `doc_date`, `description`, `total_dr`, `total_cr`, `status`), `total_count` |
| `ledger_view_journal_entry` | Read | Limited | Gets one `ManualJournal` with journal lines. | `GET /ManualJournals/{ManualJournalID}` | `doc_no`* | `header`, `lines[]` (`account_no`, `dr`, `cr`) |
| `ledger_create_journal_entry` | Write | Limited | Creates a `ManualJournal`. Debits must equal credits; reserved system accounts (AR, AP, Bank) are restricted by Xero. | `POST /ManualJournals` | `header`*; `lines`* + write params | `status`, `doc_no` |
| `ledger_edit_journal_entry` | Write | Limited | Edits a `ManualJournal` by read-modify-write (restricted in locked periods or on reserved accounts). | `POST /ManualJournals/{ManualJournalID}` | `doc_no`*; `header_changes`; `lines` + write params | `status`, `header`, `lines[]` |
| `ledger_cancel_journal_entry` | Destructive | Limited | Voids or deletes a `ManualJournal` (`VOIDED` or `DELETED` per Xero status transitions). | `POST /ManualJournals/{ManualJournalID}` | `doc_no`*, `reason`* + destructive params | `status` |
| `ledger_find_outstanding_items` | Read | Alternative | Lists unpaid invoices, unallocated credit notes, prepayments, and overpayments for one contact. | `GET /Invoices`, `GET /CreditNotes`, `GET /Prepayments`, `GET /Overpayments` | `account_no`*; `doc_date`*; `fields`, `limit` | `data[]` (`doc_no`, `doc_type`, `doc_date`, `currency_code`, `amount`, `outstanding`) |
| `ledger_find_settlements` | Read | Workaround | Aggregates allocations across `Payments`, `CreditNotes`, `Prepayments`, and `Overpayments` into a unified settlement list. | `GET /Payments`, `GET /CreditNotes`, `GET /Prepayments`, `GET /Overpayments` | `date`, `modified_date`; `doc_no`; `account_no` + list params | `data[]` (`doc_no`, `doc_date`, `account_no`, `currency_code`, `amount`), `total_count` |
| `ledger_view_settlement` | Read | Workaround | Resolves parent transaction (`Payment`, `CreditNote`, `Prepayment`, `Overpayment`) and returns its allocations. | `GET /Payments/{ID}`, `GET /CreditNotes/{ID}/Allocations`, `GET /Prepayments/{ID}/Allocations`, `GET /Overpayments/{ID}/Allocations` | `doc_no`* | `header`, `lines[]` (`doc_no`, `doc_type`, `knock_off_amount`) |
| `ledger_create_settlement` | Write | Workaround | Creates a `Payment` or `Allocation` against an invoice/bill from a credit note, prepayment, or overpayment. | `PUT /Payments`, `PUT /CreditNotes/{ID}/Allocations`, `PUT /Prepayments/{ID}/Allocations`, `PUT /Overpayments/{ID}/Allocations` | `header`*; `lines`* + write params | `status`, `doc_no` |
| `ledger_edit_settlement` | Write | Workaround | Reverses/deletes the existing allocation and recreates it (Xero allocations are immutable in place). | `DELETE .../Allocations/{AllocationID}` + `PUT .../Allocations` | `doc_no`*; `header_changes`; `lines` + write params | `status`, `header`, `lines[]` |

### Reports (3 tools)

| Tool Name | Access | Xero Support | What It Does | Xero Accounting API | Parameters | Output / Notes |
|---|---|---|---|---|---|---|
| `report_sales_summary` | Read | Alternative | Server-computed sales summary from Xero `ACCREC` invoices and `ACCRECCREDIT` credit notes. | *Server-computed* (`GET /Invoices`, `GET /CreditNotes`) | `date_from`*, `date_to`*; `group_by` (`period`, `customer`, `product`); `currency_code` | `totals` (`total_ex_tax`, `tax`, `final_total`), `rows[]`, `as_of` |
| `report_purchase_summary` | Read | Alternative | Server-computed purchase summary from Xero `ACCPAY` bills and `ACCPAYCREDIT` credit notes. | *Server-computed* (`GET /Invoices`, `GET /CreditNotes`) | `date_from`*, `date_to`*; `group_by` (`period`, `supplier`, `product`); `currency_code` | `totals` (`total_ex_tax`, `tax`, `final_total`), `rows[]`, `as_of` |
| `report_ageing` | Read | Direct | Native Xero Aged Receivables or Aged Payables report by contact. | `GET /Reports/AgedReceivablesByContact`, `GET /Reports/AgedPayablesByContact` | `party_type`* (`customer`, `supplier`); `as_of`*; `code` (optional contact filter) | `buckets[]` (`current`, `30d`, `60d`, `90d_plus`), `total_outstanding`, `as_of` |

## 5. Xero Adapter Design Rules

### 5.1 Excluded Tools & `UNSUPPORTED` Contract (Never Substitute Transactions)
The following AutoCount V5 tools are **omitted from the Xero MCP toolset** because Xero's standard Accounting API has no equivalent native operation. If a shared multi-provider router invokes any of them (or an unsupported sub-operation) against a Xero tenant, the adapter **must** return `UNSUPPORTED` rather than substituting another transaction:
- **Excluded tools (9):**
  - Stock adjustments & transfers (5): `stock_find_documents`, `stock_view_document`, `stock_create_document`, `stock_edit_document`, `stock_cancel_document`
  - Manual-journal settlements (1): `ledger_view_journal_entry_settlements`
  - LHDN e-Invoice (3): `einvoice_view_status`, `einvoice_check_readiness`, `einvoice_find_pending`
- **Excluded sub-operations on supported tools:**
  - `setup_find_lookup_data` with `type="location"` (warehouses) or `type="sales_agent"`
  - `stock_check_balance` with a `location`/warehouse filter (Xero `Items.QuantityOnHand` is company-wide only)
- **Never fabricate transactions:** Changing stock quantity by creating fake sales invoices, purchase bills, or manual journals is strictly forbidden because it corrupts accounting balances.
- **Standard `UNSUPPORTED` error payload:**
  ```json
  {
    "error": {
      "code": "UNSUPPORTED",
      "provider": "xero",
      "tool": "stock_create_document",
      "message": "Xero standard Accounting API does not support native stock adjustments or warehouse transfers. No substitute transaction was created."
    }
  }
  ```

### 5.2 OAuth 2.0 & Multi-Tenant Isolation
- Store Xero OAuth 2.0 `access_token`, `refresh_token`, `expires_at`, and `xero_tenant_id` encrypted per tenant.
- One MCP API key per client company, bound server-side to that company's `xero_tenant_id`. Do not trust `x-company-id` alone.
- Handle OAuth token refresh with concurrency locking so parallel tool calls do not invalidate rotating refresh tokens.
- Respect Xero API rate limits (per-minute and daily limits per tenant) and surface `429` / `Retry-After` cleanly.

### 5.3 Human Approval of Every Write
- Every Write and Destructive call runs as `dry_run` first and returns a preview (including line diff for edits) and a `confirmation_token`.
- Approval happens in an out-of-band / client approval UI that the model cannot control.
- Tokens expire quickly and are bound to the exact payload, company, and key.
- Reconciled bank transactions, `PAID` invoices, and transactions in Xero locked periods cannot be modified or voided; surface Xero validation errors clearly.

### 5.4 Xero-Specific Behavioral Notes
- **Contacts:** `Contacts` are shared between customers and suppliers; `IsCustomer` and `IsSupplier` flags are derived by Xero from transactions, so newly created contacts may not appear in role-filtered listings until a transaction exists.
- **Updates via `POST`:** Xero updates existing Quotes, Invoices, CreditNotes, PurchaseOrders, and ManualJournals via `POST /{Resource}/{ID}` (using server-side read-modify-write and `UpdatedDateUTC` optimistic concurrency checks).
- **Allocations & Payments:** Xero `Payments` and `CreditNote`/`Prepayment`/`Overpayment` allocations cannot be edited in place; `payment_edit_voucher` (for Payments) and `ledger_edit_settlement` must reverse/delete and recreate when not reconciled.
- **Purchase Returns:** Mapped to supplier `CreditNotes` (`ACCPAYCREDIT`), which represent financial credit only with no physical return/warehouse workflow.
- **Additional Xero Capabilities (future scope):** Xero natively exposes `Reports` (P&L, Balance Sheet, Trial Balance), `BankTransfers`, `RepeatingInvoices`, document PDFs (`Accept: application/pdf`), `Attachments`, and `Journals` (full GL journals, subject to developer tier). These are outside the shared baseline and can be added as Xero-specific extensions if needed.
