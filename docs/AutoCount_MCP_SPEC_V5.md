# AutoCount Cloud Accounting MCP Specification V5

**58 tools** across **9 sections**: 35 Read, 18 Write, 5 Destructive. V5 changes: `report_financial` dropped; `einvoice_submit` removed (human submits in AutoCount); `einvoice_check_readiness` and `einvoice_find_pending` added.
Built from the AutoCount Cloud Accounting Integration API (`autocountswagger.json`, 115 operations), plus 3 server-computed Reports and 3 e-Invoice tools.
For full field-level request/response schemas (Appendix B & C), see `AutoCount_MCP_Tool_Spec_V3.md`.

## 1. Endpoints

Proposed. Replace `<host>` with your deployment. Routes group tools by access; permissions are enforced per key.

| Purpose | Method | Endpoint |
|---|---|---|
| MCP Read (Streamable HTTP): enabled and authorised Read tools | `POST` | `https://<host>/mcp/read` |
| MCP Write (Streamable HTTP): all Write tools | `POST` | `https://<host>/mcp/write` |
| MCP Destructive (Admin Key): void/cancel tools, off by default | `POST` | `https://<host>/mcp/destructive` |
| Health Check | `GET` | `https://<host>/health` |

## 2. Headers (Client → MCP Server)

- `Content-Type: application/json` *(required)*
- `Accept: application/json, text/event-stream` *(required for Streamable HTTP)*
- `Authorization: Bearer <mcp_api_key>` *(required — your MCP key)*
- `x-company-id: <company_id>` *(required — selects the company)*

> **MCP Server → AutoCount Cloud API:** uses `Key-ID`, `API-Key`, and `accountBookId` stored on the server per company — never sent by the client or model.

```bash
curl -X POST https://<host>/mcp/read \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "x-company-id: <company_id>" \
  -H "Authorization: Bearer <mcp_api_key>" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"contact_view_customer","arguments":{"code":"300-A001"}}}'
```

## 3. What This MCP Can Do (Overview)

### Setup (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| Get company profile | `setup_view_company_profile` | Read |
| List areas, departments, locations, payment methods, sales agents & doc formats | `setup_find_lookup_data` | Read |
| Search chart of accounts | `setup_find_accounts` | Read |
| List tax entities | `setup_find_tax_entities` | Read |
| Get tax entity details | `setup_view_tax_entity` | Read |
| Create or edit tax entity | `setup_save_tax_entity` | Write |

### Contacts (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| List customers | `contact_find_customers` | Read |
| Get customer details | `contact_view_customer` | Read |
| Create or edit customer | `contact_save_customer` | Write |
| List suppliers | `contact_find_suppliers` | Read |
| Get supplier details | `contact_view_supplier` | Read |
| Create or edit supplier | `contact_save_supplier` | Write |

### Products and Stock (9 tools)

| Function | Tool Name | Access |
|---|---|---|
| List products | `stock_find_products` | Read |
| Get product details | `stock_view_product` | Read |
| Create or edit product | `stock_save_product` | Write |
| Get stock balance (one or many products) | `stock_check_balance` | Read |
| List stock adjustments or transfers | `stock_find_documents` | Read |
| Get stock adjustment or transfer details | `stock_view_document` | Read |
| Create stock adjustment or transfer | `stock_create_document` | Write |
| Edit stock adjustment or transfer | `stock_edit_document` | Write |
| Void stock adjustment or transfer | `stock_cancel_document` | Destructive |

### Sales (7 tools)

| Function | Tool Name | Access |
|---|---|---|
| List quotations, invoices or credit notes | `sales_find_documents` | Read |
| Get sales document details | `sales_view_document` | Read |
| Get sales invoice or credit note settlements | `sales_view_document_settlements` | Read |
| Create quotation, invoice or credit note | `sales_create_document` | Write |
| Edit quotation, invoice or credit note | `sales_edit_document` | Write |
| Update quotation status | `sales_set_quotation_status` | Write |
| Void quotation, invoice or credit note | `sales_cancel_document` | Destructive |

### Purchasing (7 tools)

| Function | Tool Name | Access |
|---|---|---|
| List purchase orders, invoices or returns | `purchase_find_documents` | Read |
| Get purchase document details | `purchase_view_document` | Read |
| Get purchase invoice or return settlements | `purchase_view_document_settlements` | Read |
| Create purchase order, invoice or return | `purchase_create_document` | Write |
| Edit purchase order, invoice or return | `purchase_edit_document` | Write |
| Update purchase order status | `purchase_set_order_status` | Write |
| Void purchase order, invoice or return | `purchase_cancel_document` | Destructive |

### Payments (6 tools)

| Function | Tool Name | Access |
|---|---|---|
| List payment or receipt vouchers | `payment_find_vouchers` | Read |
| Get payment or receipt voucher details | `payment_view_voucher` | Read |
| Get voucher settlements | `payment_view_voucher_settlements` | Read |
| Create payment or receipt voucher | `payment_create_voucher` | Write |
| Edit payment or receipt voucher | `payment_edit_voucher` | Write |
| Void payment or receipt voucher | `payment_cancel_voucher` | Destructive |

### Accounting (11 tools)

| Function | Tool Name | Access |
|---|---|---|
| List journal entries | `ledger_find_journal_entries` | Read |
| Get journal entry details | `ledger_view_journal_entry` | Read |
| Get journal entry settlements | `ledger_view_journal_entry_settlements` | Read |
| Create journal entry | `ledger_create_journal_entry` | Write |
| Edit journal entry | `ledger_edit_journal_entry` | Write |
| Void journal entry | `ledger_cancel_journal_entry` | Destructive |
| List outstanding customer or supplier items | `ledger_find_outstanding_items` | Read |
| List knock-off (settlement) entries | `ledger_find_settlements` | Read |
| Get knock-off entry details | `ledger_view_settlement` | Read |
| Create knock-off entry | `ledger_create_settlement` | Write |
| Edit knock-off entry | `ledger_edit_settlement` | Write |

### Reports (3 tools)

| Function | Tool Name | Access |
|---|---|---|
| Generate sales summary report (custom) | `report_sales_summary` | Read |
| Generate purchase summary report (custom) | `report_purchase_summary` | Read |
| Generate receivable/payable ageing report (custom) | `report_ageing` | Read |

### e-Invoice (3 tools)

| Function | Tool Name | Access |
|---|---|---|
| Check LHDN e-Invoice status & UUID | `einvoice_view_status` | Read |
| Check if a document is ready for e-Invoice submission | `einvoice_check_readiness` | Read |
| List invoices/credit notes not yet submitted | `einvoice_find_pending` | Read |

## 4. Tools Specification

`*` = required. `+ list params` = `page`, `limit` (default 20, max 50), `cursor`, `fields[]`. `+ write params` = `dry_run`, `operation_id*`, `confirmation_token`. `+ destructive params` = same as write + separate destructive permission.

### Setup (6 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `setup_view_company_profile` | Read | Shows the company profile (name, address, tax and registration details). | `GET /companyprofile` | none | `company_name`, `register_no`, `tax_register_no`, `sales_tax_register_no`, `service_tax_register_no`, `home_currency`, `address` (base64 logos stripped) |
| `setup_find_lookup_data` | Read | Lists reference data needed to build documents: areas, departments, locations, payment methods, sales agents, document number formats. | `GET /area/listing`, `GET /department/listing`, `GET /location/listing`, `GET /paymentmethod/listing`, `GET /salesagent/listing`, `GET /docnoformat/listing` | `type`* (area, department, location, payment_method, sales_agent, doc_number_format); `active_only` (department, location, payment_method, sales_agent); `leaf_only` (area, department); `doc_type` (unverified) (doc_number_format only) + list params | `data[]` (varies by `type`: `code`, `name`; `payment_method` adds `journal_type`, `bank_account`; `doc_number_format` has `name`, `doc_type`, `next_number`, `format`, `is_default`), `total_count` |
| `setup_find_accounts` | Read | Searches the chart of accounts. | `POST /account/listing` | `search_text`; `leaf_only`; `account_types[]` (balance_sheet_type, profit_loss_type, capital, retained_earning, fixed_assets, other_assets, current_assets, current_liabilities, long_term_liabilities, other_liabilities, sales, sales_adjustments, cost_of_goods_sold, other_incomes, extra_ordinary_income, expenses, taxation, appropriation_account); `special_account_types[]` (none, bank, cash, deposit, other_payment, open_stock, close_stock, balance_stock, debtor, creditor, debtor_control, creditor_control, retained_earning) + list params | `data[]` (`account_no`, `description`, `acc_type`, `special_acc_type`), `total_count` |
| `setup_find_tax_entities` | Read | Lists tax entities (e-invoice tax identity records, not tax codes). | `GET /taxentity/listing` | + list params | `data[]` (`tax_entity_id`, `name`, `tin`), `total_count` |
| `setup_view_tax_entity` | Read | Gets one tax entity. | `GET /taxentity` | `tax_entity_id`* (int) | `tax_entity_id`, `name`, `tin`, `address`, `email_address` |
| `setup_save_tax_entity` | Write | Creates or edits a tax entity (edits use server-side read-modify-write). No delete. | `POST /taxentity`, `PUT /taxentity` | `action`* (create, edit); `tax_entity_id` (edit only); payload: see B.17 + write params | `status`, `tax_entity_id` (when verified) |

### Contacts (6 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `contact_find_customers` | Read | Lists customers (AutoCount debtors). | `GET /debtor/listing` | `active_only`; `search_text` (local indexed cache) + list params | `data[]` (`code`, `company_name`, `currency_code`, `is_active`), `total_count` |
| `contact_view_customer` | Read | Gets one customer by code. | `GET /debtor` | `code`* | `code`, `company_name`, `credit_term`, `credit_limit`, `currency_code`, `address` |
| `contact_save_customer` | Write | Creates or edits a customer (edits use server-side read-modify-write). No delete. | `POST /debtor`, `PUT /debtor` | `action`* (create, edit); `code` (edit only); payload: see B.14 + write params | `status`, `code` (when verified) |
| `contact_find_suppliers` | Read | Lists suppliers (AutoCount creditors). | `GET /creditor/listing` | `active_only`; `search_text` (local indexed cache) + list params | `data[]` (`code`, `company_name`, `currency_code`, `is_active`), `total_count` |
| `contact_view_supplier` | Read | Gets one supplier by code. | `GET /creditor` | `code`* | `code`, `company_name`, `credit_term`, `currency_code`, `address` |
| `contact_save_supplier` | Write | Creates or edits a supplier (edits use server-side read-modify-write; uses CreditorModel). No delete. | `POST /creditor`, `PUT /creditor` | `action`* (create, edit); `code` (edit only); payload: see B.15 + write params | `status`, `code` (when verified) |

### Products and Stock (9 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `stock_find_products` | Read | Lists products, optionally filtered by category, type or status. | `POST /product/listing` | `categories[]`; `product_types[]` (inventory_product, non_inventory_product, service_product); `statuses[]` (active, inactive, discontinued); `search_text` (local indexed cache) + list params | `data[]` (`product_code`, `product_name`, `product_type`, `price`, `status`), `total_count` |
| `stock_view_product` | Read | Gets one product with variants, multi-packs and bundle items. | `GET /product` | `code`* | `product_code`, `product_name`, `unit`, `price`, `cost`, `variants[]`, `bundle_items[]` |
| `stock_save_product` | Write | Creates or edits a product (edits use server-side read-modify-write). No delete. | `POST /product`, `PUT /product` | `action`* (create, edit); `code` (edit only); payload: see B.16 + write params | `status`, `product_code` (when verified) |
| `stock_check_balance` | Read | Gets stock balance for one or many products (one code uses the single endpoint, several use the batch endpoint). | `GET /product/balancequantity`, `POST /product/balancequantity` | `codes[]`* (proposed max 50 per call, lower if provider requires); `page` | `data[]` (`stock_code`, `location`, `qty`, `variant1_name`, `variant1_option`, `variant2_name`, `variant2_option`) |
| `stock_find_documents` | Read | Lists stock adjustments or stock transfers. | `POST /stockadjustment/listing`, `POST /stocktransfer/listing` | `type`* (adjustment, transfer); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); transfer only: `from_location`, `to_location` (code filters) + list params | `data[]` (`doc_no`, `doc_date`, `description`, `total`), `total_count` |
| `stock_view_document` | Read | Gets one stock document with lines. | `GET /stockadjustment`, `GET /stocktransfer` | `type`*, `doc_no`* | `header`, `lines[]` (`stock_code`, `qty`, `unit_cost`) |
| `stock_create_document` | Write | Creates a stock adjustment or transfer. | `POST /stockadjustment`, `POST /stocktransfer` | `type`*; `header`*; `lines`*; `auto_fill` (`unit_cost` for adjustment & transfer); payload: see B.12, B.13 + write params | `status`, `doc_no` (when verified) |
| `stock_edit_document` | Write | Edits a stock document by read-modify-write. | `PUT /stockadjustment`, `PUT /stocktransfer` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |
| `stock_cancel_document` | Destructive | Voids a stock document (record kept). | `POST /stockadjustment/void`, `POST /stocktransfer/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | `status` |

### Sales (7 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `sales_find_documents` | Read | Searches quotations, invoices or credit notes. | `POST /quotation/listing`, `POST /invoice/listing`, `POST /creditnote/listing` | `type`* (quotation, invoice, credit_note); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `customer_code`, `sales_agent` (code filters) + list params | `data[]` (`doc_no`, `doc_date`, `customer_code`, `final_total`, `outstanding_amount`, `due_date`, `currency_code`, `approval_status`, `document_status`, `cancelled`), `total_count` |
| `sales_view_document` | Read | Gets one sales document with lines. | `GET /quotation`, `GET /invoice`, `GET /creditnote` | `type`*, `doc_no`* | `header`, `lines[]`, `tax`, `total_ex_tax`, `final_total` |
| `sales_view_document_settlements` | Read | Shows what was settled against an invoice or credit note. | `GET /invoice/knockoffdetails`, `GET /creditnote/knockoffdetails` | `type`* (invoice, credit_note), `doc_no`* | `knock_off_doc_no`, `knock_off_date`, `knock_off_amount`, `debit_details[]`, `credit_details[]` |
| `sales_create_document` | Write | Creates a quotation, invoice, or credit note. | `POST /quotation`, `POST /invoice`, `POST /creditnote` | `type`*; `header`*; `lines`*; `auto_fill` (flags per type); payload: see B.1 to B.3 + write params | `status`, `doc_no` (when verified) |
| `sales_edit_document` | Write | Edits a sales document by read-modify-write. | `PUT /quotation`, `PUT /invoice`, `PUT /creditnote` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |
| `sales_set_quotation_status` | Write | Changes a quotation's status (for example to lost). | `PUT /quotation/updatestatus` | `doc_no`*; `document_status` (int; unverified); `lost_reason` (max 100) + write params | `status` |
| `sales_cancel_document` | Destructive | Voids a sales document (record kept). | `POST /quotation/void`, `POST /invoice/void`, `POST /creditnote/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | `status` |

### Purchasing (7 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `purchase_find_documents` | Read | Searches purchase orders, invoices or returns. | `POST /purchaseorder/listing`, `POST /purchaseinvoice/listing`, `POST /purchasereturn/listing` | `type`* (order, invoice, return); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `supplier_code` (code filter) + list params | `data[]` (`doc_no`, `doc_date`, `supplier_code`, `final_total`, `due_date`, `currency_code`, `approval_status`, `document_status`, `cancelled`), `total_count` |
| `purchase_view_document` | Read | Gets one purchase document with lines. | `GET /purchaseorder`, `GET /purchaseinvoice`, `GET /purchasereturn` | `type`*, `doc_no`* | `header`, `lines[]`, `tax`, `total_ex_tax`, `final_total` |
| `purchase_view_document_settlements` | Read | Shows what was settled against a purchase invoice or return. | `GET /purchaseinvoice/knockoffdetails`, `GET /purchasereturn/knockoffdetails` | `type`* (invoice, return), `doc_no`* | `knock_off_doc_no`, `knock_off_date`, `knock_off_amount`, `debit_details[]`, `credit_details[]` |
| `purchase_create_document` | Write | Creates a purchase order, invoice, or return. | `POST /purchaseorder`, `POST /purchaseinvoice`, `POST /purchasereturn` | `type`*; `header`*; `lines`*; `auto_fill` (flags per type); payload: see B.4 to B.6 + write params | `status`, `doc_no` (when verified) |
| `purchase_edit_document` | Write | Edits a purchase document by read-modify-write. | `PUT /purchaseorder`, `PUT /purchaseinvoice`, `PUT /purchasereturn` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |
| `purchase_set_order_status` | Write | Changes a purchase order's status. | `PUT /purchaseorder/updatestatus` | `doc_no`*; `document_status` (int; unverified) + write params | `status` |
| `purchase_cancel_document` | Destructive | Voids a purchase document (record kept). | `POST /purchaseorder/void`, `POST /purchaseinvoice/void`, `POST /purchasereturn/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | `status` |

### Payments (6 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `payment_find_vouchers` | Read | Lists payment or receipt vouchers. | `POST /payment/listing` | `kind` (payment, receipt; unverified); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter) + list params | `data[]` (`doc_no`, `doc_date`, `doc_type`, `deal_with`, `total`), `total_count` |
| `payment_view_voucher` | Read | Gets one voucher with GL and payment lines. | `GET /payment` | `doc_no`* | `header`, `lines[]`, `payment_details[]` |
| `payment_view_voucher_settlements` | Read | Shows which documents a voucher settled. | `GET /payment/knockoffdetails` | `doc_no`* | `knock_off_doc_no`, `knock_off_date`, `knock_off_amount` |
| `payment_create_voucher` | Write | Creates a payment or receipt voucher. | `POST /payment` | `kind`*; `header`*; `lines`* (GL lines); `payment_details`*; `auto_fill`; payload: see B.7 + write params | `status`, `doc_no` (when verified) |
| `payment_edit_voucher` | Write | Edits a voucher by read-modify-write. | `PUT /payment` | `doc_no`*; `header_changes`; `lines`, `payment_details` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |
| `payment_cancel_voucher` | Destructive | Voids a voucher (record kept). | `POST /payment/void` | `doc_no`*, `reason`* (max 300) + destructive params | `status` |

### Accounting (11 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `ledger_find_journal_entries` | Read | Searches journal entries. | `POST /journalentry/listing` | `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter) + list params | `data[]` (`doc_no`, `doc_date`, `description`, `total_dr`, `total_cr`), `total_count` |
| `ledger_view_journal_entry` | Read | Gets one journal entry with lines. | `GET /journalentry` | `doc_no`* | `header`, `lines[]` (`account_no`, `dr`, `cr`) |
| `ledger_view_journal_entry_settlements` | Read | Gets knock-off details for a journal entry. | `GET /journalentry/knockoffdetails` | `doc_no`* | `knock_off_doc_no`, `knock_off_date`, `knock_off_amount` |
| `ledger_create_journal_entry` | Write | Creates a journal entry. Debits must equal credits (checked before dispatch). | `POST /journalentry` | `header`*; `lines`*; `auto_fill`; payload: see B.8 + write params | `status`, `doc_no` (when verified) |
| `ledger_edit_journal_entry` | Write | Edits a journal entry by read-modify-write. | `PUT /journalentry` | `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |
| `ledger_cancel_journal_entry` | Destructive | Voids a journal entry (record kept). | `POST /journalentry/void` | `doc_no`*, `reason`* (max 300) + destructive params | `status` |
| `ledger_find_outstanding_items` | Read | Lists open items for one customer or supplier account. | `GET /knockoffentry/outstandingtransactions` | `account_no`*; `doc_date`* (as-of date); `fields`, `limit` (applied locally) | `data[]` (`doc_no`, `doc_type`, `source_key`, `ko_trans_key`, `doc_date`, `currency_code`, `amount`, `knock_off_amount`, `outstanding`) |
| `ledger_find_settlements` | Read | Lists knock-off (settlement) entries. | `POST /knockoffentry/listing` | `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `account_no` (code filter) + list params | `data[]` (`doc_no`, `doc_date`, `account_no`, `company_name`, `currency_code`, `total_dr`, `total_cr`, `gain_loss`), `total_count` |
| `ledger_view_settlement` | Read | Gets one knock-off entry. | `GET /knockoffentry` | `doc_no`* | `header`, `lines[]` (`doc_no`, `doc_type`, `knock_off_amount`) |
| `ledger_create_settlement` | Write | Knocks off documents against each other for one account. | `POST /knockoffentry` | `header`*; `lines`*; payload: see B.9 + write params | `status`, `doc_no` (when verified) |
| `ledger_edit_settlement` | Write | Edits a knock-off entry by read-modify-write. | `PUT /knockoffentry` | `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | `status`, `header`, `lines[]` |

### Reports (3 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `report_sales_summary` | Read | Server-computed sales summary (invoices, credit notes, top customers/products). Not a native AutoCount endpoint. | *Server-computed* (uses `POST /invoice/listing`, `POST /creditnote/listing`) | `date_from`*, `date_to`*; `group_by` (period, customer, product); `currency_code` | `totals` (`total_ex_tax`, `tax`, `final_total`), `rows[]`, `as_of` |
| `report_purchase_summary` | Read | Server-computed purchase summary (orders, invoices, returns). Not a native AutoCount endpoint. | *Server-computed* (uses `POST /purchaseinvoice/listing`, `POST /purchasereturn/listing`) | `date_from`*, `date_to`*; `group_by` (period, supplier, product); `currency_code` | `totals` (`total_ex_tax`, `tax`, `final_total`), `rows[]`, `as_of` |
| `report_ageing` | Read | Server-computed receivable or payable ageing by overdue buckets. Not a native AutoCount endpoint. | *Server-computed* (uses `GET /knockoffentry/outstandingtransactions`, listings) | `party_type`* (customer, supplier); `as_of`*; `code` (optional filter) | `buckets[]` (`current`, `30d`, `60d`, `90d_plus`), `total_outstanding`, `as_of` |

### e-Invoice (3 tools)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `einvoice_view_status` | Read | Checks LHDN e-Invoice submission status, UUID, and errors on an invoice or credit note. | `GET /invoice`, `GET /creditnote` | `type`* (invoice, credit_note); `doc_no`* | `doc_no`, `e_invoice_status`, `e_invoice_uuid`, `e_invoice_error` |
| `einvoice_check_readiness` | Read | Read-only check listing issues to fix before a human submits. Changes nothing. | `GET /invoice`, `GET /creditnote`, `GET /debtor`, `GET /taxentity` | `type`* (invoice, credit_note); `doc_no`* | `ready`, `issues[]` (`field`, `severity`, `message`), `checked_at` |
| `einvoice_find_pending` | Read | Lists invoices/credit notes not yet submitted, oldest first. | `POST /invoice/listing`, `POST /creditnote/listing` | `type`*; `date` (range); `customer_code` + list params | `data[]` (`doc_no`, `doc_date`, `customer_code`, `final_total`, `days_since_doc_date`, `e_invoice_status`), `total_count` |
