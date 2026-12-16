# AutoCount Cloud Accounting MCP: Tool Specification

Source: `autocountswagger.json` (AutoCount Cloud API) and `AutoCount_Cloud_vs_Xero_API_Comparison.md`.

## 1. Conventions

| Item | Rule |
|---|---|
| Tool naming | `section_verb_object`. Sections: `setup_`, `contact_`, `stock_`, `sales_`, `purchase_`, `payment_`, `ledger_` |
| Verbs | `find` (list/search), `view` (get one), `create`, `edit`, `delete`, `cancel` (API "void"), `set` (status), `check`, `save` (create/edit/delete by `action`) |
| Access levels | **Read** (auto-approve), **Write** (user confirmation), **Destructive** (delete/cancel, always confirm, show preview) |
| Tenant | `accountBookId` comes from server config / session. It is never a tool parameter. |
| Auth | AutoCount API key and key ID in server config. Never logged or returned. |
| Paging | `page` (integer, starts at 1). Listings return `{ data: [], totalCount }`. |
| Dates | `YYYY-MM-DD` |
| Document key | `doc_no` (maps to the API `docNo` query param). Contacts use `code` (maps to `accNo`). |
| Write safety | Writes support `dry_run: true` (validate and preview only, no API call). Retries must check whether the document no. already exists before re-creating. |
| Cancel vs delete | **Cancel** (void) keeps the record and needs `reason`. **Delete** removes it. Prefer cancel for posted documents. |
| Errors | Returns `{ error: { code, message, details } }`. Never substitute another transaction type if an operation is unsupported. |

Where a tool takes `type`, only that section's types are accepted.

---

## 2. Setup (`setup_`)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `setup_view_company_profile` | Read | Shows the company profile (name, address, tax and registration details). | `GET /companyprofile` | none | Company profile object |
| `setup_find_lookup_data` | Read | Lists reference data used when creating documents: areas, departments, locations, payment methods, sales agents, document number formats. | `GET /area/listing`<br>`GET /department/listing`<br>`GET /location/listing`<br>`GET /paymentmethod/listing`<br>`GET /salesagent/listing`<br>`GET /docnoformat/listing` | `type` (enum: area, department, location, payment_method, sales_agent, doc_number_format, required); `active_only` (bool, department/location); `leaf_only` (bool, area/department); `doc_type` (string, doc_number_format only); `page` | `{ data: [...], totalCount }` with code, name and status |
| `setup_find_accounts` | Read | Searches the chart of accounts. | `POST /account/listing` | `search_text`; `leaf_only` (bool); `fields` (array); `account_types` (array); `page` | Accounts: account no., name, type, special type |
| `setup_find_tax_codes` | Read | Lists tax entities. | `GET /taxentity/listing` | `page` | Tax entity list |
| `setup_view_tax_code` | Read | Gets one tax entity. | `GET /taxentity` | `key` (string, required) | Tax entity details (TIN, registration nos., address) |
| `setup_save_tax_code` | Write | Creates, edits or deletes a tax entity. | `POST /taxentity`<br>`PUT /taxentity`<br>`DELETE /taxentity` | `action` (create, edit, delete; required); `key` (edit, delete); `name` (required for create/edit); `tin`, `tax_branch_id`, `classification`, `identity_type`, `identity_no`, `business_registration_number`, `sst_registration_number`, `tourism_tax_registration_number`, `msic_code`, `business_activity_description`, `address`, `post_code`, `city`, `phone`, `email_address`, `country_code`, `state_code`, `tax_category`, `tax_classification`; `dry_run` | Saved entity or deletion confirmation |

---

## 3. Contacts (`contact_`)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `contact_find_customers` | Read | Lists customers (debtors). | `GET /debtor/listing` | `active_only` (bool); `fields` (array of fields to return); `page` | Customer list |
| `contact_view_customer` | Read | Gets one customer. | `GET /debtor` | `code` (required) | Customer: name, address, contact, credit term, credit limit, currency, sales agent, tax info, status |
| `contact_save_customer` | Write | Creates, edits or deletes a customer. | `POST /debtor`<br>`PUT /debtor`<br>`DELETE /debtor` | `action` (required); `code` (edit, delete); `company_name`, `credit_term`, `currency_code` (required for create); `parent_code`, `register_no`, `is_active`, `address`, `post_code`, `phone1`, `phone2`, `fax1`, `fax2`, `deliver_address`, `deliver_post_code`, `area_code`, `email_address`, `web_url`, `attention`, `nature_of_business`, `sales_agent`, `tax_code`, `tax_register_no`, `tax_entity`, `tax_exemption_no`, `tax_exemption_expiry_date`, `credit_control_type`, `credit_limit`, `suspend_reason`, `note`, `skip_submit_einvoice`; `dry_run` | Saved customer or deletion confirmation |
| `contact_find_suppliers` | Read | Lists suppliers (creditors). | `GET /creditor/listing` | `active_only`; `fields`; `page` | Supplier list |
| `contact_view_supplier` | Read | Gets one supplier. | `GET /creditor` | `code` (required) | Supplier details |
| `contact_save_supplier` | Write | Creates, edits or deletes a supplier. | `POST /creditor`<br>`PUT /creditor`<br>`DELETE /creditor` | Same shape as `contact_save_customer`, using the creditor fields from the Swagger (`CreditorModel`) | Saved supplier or deletion confirmation |

---

## 4. Products and stock (`stock_`)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `stock_find_products` | Read | Lists products, optionally by category, type or status. | `POST /product/listing` | `page` (required); `categories` (array); `product_types` (array); `statuses` (array) | Product list |
| `stock_view_product` | Read | Gets one product with variants, multi-packs and bundle items. | `GET /product` | `code` (required) | Product details |
| `stock_save_product` | Write | Creates, edits or deletes a product. | `POST /product`<br>`PUT /product`<br>`DELETE /product` | `action` (required); `code` (edit, delete); `product_code`, `product_name`, `product_type`, `status` (required for create); `product_name2`, `unit`, `price`, `min_price`, `cost`, `category_name`, `posting_group`, `supply_tax_code`, `purchase_tax_code`, `tariff_code`, `bar_code`, `supplier`, `note`, `classification_code`, `unit_type`, `variants`, `multi_packs`, `bundle_items`; `dry_run` | Saved product or deletion confirmation |
| `stock_check_balance` | Read | Gets the stock quantity for one or many products. | `GET /product/balancequantity`<br>`POST /product/balancequantity` | `codes` (array of product codes, required); `page` | Balance per product, by location where AutoCount returns it |
| `stock_find_documents` | Read | Lists stock adjustments or stock transfers. | `POST /stockadjustment/listing`<br>`POST /stocktransfer/listing` | `type` (adjustment, transfer; required); `page` (required); `date_from`, `date_to`; `doc_no` (from, to or list); `created_date_from/to`; `modified_date_from/to`; transfer only: `from_location`, `to_location` (each from, to or list) | Document list |
| `stock_view_document` | Read | Gets one stock document with lines. | `GET /stockadjustment`<br>`GET /stocktransfer` | `type`, `doc_no` (required) | Header and lines |
| `stock_create_document` | Write | Creates a stock adjustment or transfer. | `POST /stockadjustment`<br>`POST /stocktransfer` | `type` (required); `doc_date`, `doc_no`, `doc_no_format_name`, `ref`, `description`, `note`; transfer: `from_location`, `to_location` (required), `reason`, `authorised_by`; `lines[]`: adjustment `{ stock_code, location, qty, unit_cost, description, dept_no }`, transfer `{ stock_code, qty, unit_cost, description, dept_no }`; `dry_run` | Created document no. |
| `stock_edit_document` | Write | Edits an existing stock document. | `PUT /stockadjustment`<br>`PUT /stocktransfer` | `type`, `doc_no` plus the same fields as create | Updated document |
| `stock_delete_document` | Destructive | Deletes a stock document. | `DELETE /stockadjustment`<br>`DELETE /stocktransfer` | `type`, `doc_no` | Deletion confirmation |
| `stock_cancel_document` | Destructive | Voids a stock document. | `POST /stockadjustment/void`<br>`POST /stocktransfer/void` | `type`, `doc_no`, `reason` (required) | New status |

---

## 5. Sales (`sales_`)

Types: `quotation`, `invoice`, `credit_note`.

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `sales_find_documents` | Read | Searches quotations, invoices or credit notes. | `POST /quotation/listing`<br>`POST /invoice/listing`<br>`POST /creditnote/listing` | `type` (required); `page` (required); `date_from`, `date_to`; `doc_no` (from, to or list); `customer_code` (from, to or list); `sales_agent` (from, to or list); `created_date_from/to`; `modified_date_from/to` | List of documents (doc no., date, customer, amount, status) and `totalCount` |
| `sales_view_document` | Read | Gets one sales document with lines. | `GET /quotation`<br>`GET /invoice`<br>`GET /creditnote` | `type`, `doc_no` (required) | Header, lines, tax, totals |
| `sales_view_document_settlements` | Read | Shows what has been paid or knocked off against an invoice or credit note. | `GET /invoice/knockoffdetails`<br>`GET /creditnote/knockoffdetails` | `type` (invoice, credit_note); `doc_no` | List of `{ knock_off_doc_no, date, amount, local_amount, debit_details, credit_details }` |
| `sales_create_document` | Write | Creates a quotation, invoice or credit note. | `POST /quotation`<br>`POST /invoice`<br>`POST /creditnote` | `type` (required); header: `customer_code`, `customer_name`, `credit_term`, `sales_location` (required), `doc_date`, `tax_date`, `doc_no`, `doc_no_format_name`, `tax_entity`, `email`, `address`, `attention`, `phone1`, `deliver_address`, `ref`, `description`, `note`, `sales_agent`, `currency_rate`, `inclusive_tax`, `is_round_adj`, `payment_method`, `payment_amt`, `payment_ref`; e-invoice: `submit_einvoice`, `submit_consolidated_einvoice`; `lines[]` (required): `{ account_no` (required), `product_code`, `product_variant`, `description`, `qty`, `unit`, `unit_price`, `discount`, `tax_code`, `tax_adjustment`, `tariff_code`, `dept_no`, `classification_code }`; `auto_fill` (account_no, tax_code, tariff_code, local_total_cost); `save_and_approve` (bool, default false); `dry_run` | Created document no. and totals |
| `sales_edit_document` | Write | Edits an existing sales document. | `PUT /quotation`<br>`PUT /invoice`<br>`PUT /creditnote` | `type`, `doc_no` plus the same fields as create | Updated document |
| `sales_set_quotation_status` | Write | Changes a quotation's status (for example to lost, with a reason). | `PUT /quotation/updatestatus` | `doc_no` (required); `document_status` (integer code); `lost_reason` | New status |
| `sales_delete_document` | Destructive | Deletes a sales document. | `DELETE /quotation`<br>`DELETE /invoice`<br>`DELETE /creditnote` | `type`, `doc_no` | Deletion confirmation |
| `sales_cancel_document` | Destructive | Voids a sales document. | `POST /quotation/void`<br>`POST /invoice/void`<br>`POST /creditnote/void` | `type`, `doc_no`, `reason` (required) | New status |

---

## 6. Purchasing (`purchase_`)

Types: `order`, `invoice`, `return`.

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `purchase_find_documents` | Read | Searches purchase orders, invoices or returns. | `POST /purchaseorder/listing`<br>`POST /purchaseinvoice/listing`<br>`POST /purchasereturn/listing` | `type` (required); `page` (required); `date_from`, `date_to`; `doc_no` (from, to or list); `supplier_code` (from, to or list; maps to `creditorCode`); `created_date_from/to`; `modified_date_from/to` | Document list and `totalCount` |
| `purchase_view_document` | Read | Gets one purchase document with lines. | `GET /purchaseorder`<br>`GET /purchaseinvoice`<br>`GET /purchasereturn` | `type`, `doc_no` | Header, lines, tax, totals |
| `purchase_view_document_settlements` | Read | Shows payments knocked off against a purchase invoice or return. | `GET /purchaseinvoice/knockoffdetails`<br>`GET /purchasereturn/knockoffdetails` | `type` (invoice, return); `doc_no` | List of knock-off records |
| `purchase_create_document` | Write | Creates a purchase order, invoice or return. | `POST /purchaseorder`<br>`POST /purchaseinvoice`<br>`POST /purchasereturn` | `type` (required); header and `lines[]` as in `sales_create_document`, using `supplier_code` / `supplier_name`; `auto_fill`; `save_and_approve`; `dry_run` | Created document no. and totals |
| `purchase_edit_document` | Write | Edits a purchase document. | `PUT /purchaseorder`<br>`PUT /purchaseinvoice`<br>`PUT /purchasereturn` | `type`, `doc_no` plus create fields | Updated document |
| `purchase_set_order_status` | Write | Changes a purchase order's status. | `PUT /purchaseorder/updatestatus` | `doc_no`; `document_status` (integer code) | New status |
| `purchase_delete_document` | Destructive | Deletes a purchase document. | `DELETE /purchaseorder`<br>`DELETE /purchaseinvoice`<br>`DELETE /purchasereturn` | `type`, `doc_no` | Deletion confirmation |
| `purchase_cancel_document` | Destructive | Voids a purchase document. | `POST /purchaseorder/void`<br>`POST /purchaseinvoice/void`<br>`POST /purchasereturn/void` | `type`, `doc_no`, `reason` (required) | New status |

---

## 7. Payments (`payment_`)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `payment_find_vouchers` | Read | Lists payment or receipt vouchers. | `POST /payment/listing` | `page` (required); `kind` (payment, receipt; maps to top-level `docType`); `date_from`, `date_to`; `doc_no`; `created_date_from/to`; `modified_date_from/to` | Voucher list |
| `payment_view_voucher` | Read | Gets one voucher with payment details. | `GET /payment` | `doc_no` | Header, payment lines |
| `payment_view_voucher_settlements` | Read | Shows which documents a voucher settled. | `GET /payment/knockoffdetails` | `doc_no` | Knock-off list |
| `payment_create_voucher` | Write | Creates a payment or receipt voucher. | `POST /payment` | `kind` (payment, receipt; required, maps to `docType`); `currency_code`, `journal_type` (required); `doc_date`, `tax_date`, `doc_no`, `doc_no2`, `doc_no_format_name`, `currency_rate`, `deal_with`, `description`, `tax_entity`, `note`; `payments[]`: `{ payment_method` (required), `payment_by`, `cheque_no`, `float_day`, `bank_charge`, `to_bank_rate`, `payment_amt`, `bank_charge_tax_code` }; `dry_run` | Created voucher no. |
| `payment_edit_voucher` | Write | Edits a voucher. | `PUT /payment` | `doc_no` plus create fields | Updated voucher |
| `payment_delete_voucher` | Destructive | Deletes a voucher. | `DELETE /payment` | `doc_no` | Deletion confirmation |
| `payment_cancel_voucher` | Destructive | Voids a voucher. | `POST /payment/void` | `doc_no`, `reason` (required) | New status |

---

## 8. Accounting (`ledger_`)

| Tool Name | Access | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|
| `ledger_find_journal_entries` | Read | Searches journal entries. | `POST /journalentry/listing` | `page` (required); `date_from`, `date_to`; `doc_no`; created/modified date ranges | Journal list |
| `ledger_view_journal_entry` | Read | Gets one journal entry with lines. | `GET /journalentry` | `doc_no` | Header, debit/credit lines |
| `ledger_view_journal_entry_settlements` | Read | Gets knock-off details for a journal entry. | `GET /journalentry/knockoffdetails` | `doc_no` | Knock-off list |
| `ledger_create_journal_entry` | Write | Creates a journal entry. Debits must equal credits. | `POST /journalentry` | `currency_code`, `journal_type` (required); `doc_date`, `tax_date`, `doc_no`, `doc_no2`, `currency_rate`, `description`, `note`; `lines[]` (required): `{ account_no` (required), `dr`, `cr`, `ref`, `description`, `tax_code`, `tax_entity`, `sales_agent`, `dept_no }`; `dry_run` | Created entry no. |
| `ledger_edit_journal_entry` | Write | Edits a journal entry. | `PUT /journalentry` | `doc_no` plus create fields | Updated entry |
| `ledger_delete_journal_entry` | Destructive | Deletes a journal entry. | `DELETE /journalentry` | `doc_no` | Deletion confirmation |
| `ledger_cancel_journal_entry` | Destructive | Voids a journal entry. | `POST /journalentry/void` | `doc_no`, `reason` (required) | New status |
| `ledger_find_outstanding_items` | Read | Lists unpaid invoices, credit notes and other open items for a customer or supplier account. | `GET /knockoffentry/outstandingtransactions` | `account_no` (required); `doc_date` (required) | Open items: doc no., date, amount, already knocked off, currency |
| `ledger_find_settlements` | Read | Lists knock-off (settlement) entries. | `POST /knockoffentry/listing` | `page` (required); `date_from`, `date_to`; `doc_no`; `account_no` (from, to or list); `created_date_from/to`; `modified_date_from/to` | Settlement list |
| `ledger_view_settlement` | Read | Gets one knock-off entry. | `GET /knockoffentry` | `doc_no` | Header and knocked-off documents |
| `ledger_create_settlement` | Write | Knocks off documents against each other for one account. | `POST /knockoffentry` | `account_no` (required); `doc_date`, `doc_no`, `doc_no_format_name`, `dept_no`; `items[]` (required): `{ doc_no, doc_type, knock_off_amount }`; `dry_run` | Created entry no. |
| `ledger_edit_settlement` | Write | Edits a knock-off entry. | `PUT /knockoffentry` | `doc_no` plus create fields | Updated entry |
| `ledger_delete_settlement` | Destructive | Deletes a knock-off entry. | `DELETE /knockoffentry` | `doc_no` | Deletion confirmation |

---

## 9. Summary

| Section | Tools | Read | Write | Destructive |
|---|---|---|---|---|
| `setup_` | 6 | 5 | 1 | 0 |
| `contact_` | 6 | 4 | 2 | 0 |
| `stock_` | 10 | 5 | 3 | 2 |
| `sales_` | 8 | 3 | 3 | 2 |
| `purchase_` | 8 | 3 | 3 | 2 |
| `payment_` | 7 | 3 | 2 | 2 |
| `ledger_` | 13 | 6 | 4 | 3 |
| **Total** | **58** | 29 | 19 | 11 |

Note: 58 tools replace the 118 raw API operations.

## 10. Verified against the Swagger

- All listing filters follow one pattern: `date`, `createdDate`, `lastModifiedDate` (each `{from, to}`), `docNo` (`{from, to, multiSelect[]}`). Extra filters: quotation, invoice and credit note add `debtorCode` and `salesAgent`; purchase documents add `creditorCode`; knock-off adds `accNo`; stock transfer adds `fromLocation` and `toLocation`. Payment, journal and stock adjustment have no extra filters.
- Payment listing takes `docType` at the top level, not inside `filter`. It is a string of at most 2 characters.
- `GET` listings (date filter only) are not exposed; every `find` tool uses the `POST` listing.
- Product listing status options: `active`, `inactive`, `discontinued`. Product type options: `inventory`, `non_inventory`, `service`.
- Create calls (`POST`) return `201 Created` with no body. The tool should therefore re-fetch by the submitted `doc_no` when one is supplied; otherwise it can't confirm the generated number without a follow-up `find` (sorted by created date).
- Outstanding items require both `account_no` and `doc_date`.
- Payment voucher creation needs `docType` (max 2 characters), `journalType` and `currencyCode`.

## 11. Still unknown (needs a test call or AutoCount confirmation)

- Integer codes for `document_status` on quotations and purchase orders (the Swagger shows only `integer`).
- Allowed values of `docType` and `journalType` for payment vouchers and journal entries.
- How to recover the auto-generated document number after a create with no `doc_no`.
- The `ledger_` section is the largest; the settlement tools could move to their own `settle_` section if you prefer.

