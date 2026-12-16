# AutoCount Cloud Accounting MCP: Tool Specification V3

**Date:** 10 December 2026 | **Status:** implementation contract, verified against the supplied Swagger, pending live sandbox verification
**Supersedes:** V1 (workspace draft) and V2 (review draft)
**Inputs reconciled:** `autocountswagger.json` (the supplied OpenAPI file), `AutoCount_Cloud_vs_Xero_API_Comparison.md`, `AutoCount_MCP_Tool_Spec_V2.md` (review input from Claude and ChatGPT)

## 1. Document control

### 1.1 What this document is

A tool-by-tool contract for an MCP server over the AutoCount Cloud Accounting Integration API: tool names, access levels, endpoint mapping, parameters, outputs, safety rules and release phases. Field-level payload definitions are in Appendix B and were extracted from the Swagger, not written by hand.

It is not an OpenAPI file and not a production certification. Where the Swagger is silent, this document says so (section 19).

### 1.2 What was verified against the Swagger

| Claim in V2 or earlier drafts | Result |
|---|---|
| The API has 115 operations (V1 said 118) | **Confirmed: 115.** V1's 118 was a miscount. |
| Tax entity is addressed by integer `taxEntityId` | **Confirmed.** V1 used a string key, which was wrong. |
| `POST` returns `201` with no body | **Confirmed.** |
| `PUT`, `DELETE` and every `void` return `204` with no body | **Confirmed.** V2 only mentioned `POST`. |
| Payment vouchers require both `details` (GL lines) and `paymentDetails` | **Confirmed.** |
| Supplier model differs from customer model | **Confirmed** (`CreditorModel` vs `DebtorModel`). |
| Quotation lines have no account number, tariff code or classification code | **Confirmed.** `debtorCode` is optional on quotations. |
| Purchase invoice and purchase return lines require an account number | **Confirmed.** |
| `voidReason` is required, max 300 | **Confirmed.** |
| The API has no report, export or bank reconciliation endpoint | **Confirmed** from the full operation list (section 20). |
| The Swagger defines no enums | **Confirmed.** It contains no `enum` keyword, so status codes, `docType` and `journalType` values are unknown. |
| The Swagger has no page-size parameter | **Confirmed.** Only `page` (1 to 1,000,000, default 1) exists. |

Not re-checked by me: the rate limit (100 requests/minute), default "All Permissions" key behaviour and the official documentation URL. They come from V2, which cites the vendor documentation.

### 1.3 Counts

- **58 tools** (29 Read, 18 Write, 11 Destructive).
- **100 of 115** operations are reachable through a tool. 15 are intentionally not exposed: 11 `GET` listing variants (each has a more capable `POST` listing) and 4 master-data deletes (tax entity, customer, supplier, product).
- **15** tools form the Phase 1 read-only MVP.

## 2. Verified API facts

| Topic | Fact (from the Swagger) |
|---|---|
| API | "AutoCount Cloud Accounting Integration API", version `v1` |
| Authentication | Two header API keys: `Key-ID` and `API-Key` |
| Tenant | `accountBookId` is a path parameter on every operation (type string) |
| Paging | `page` query or body field, minimum 1, maximum 1,000,000, default 1. No page-size parameter. |
| List response | `{ data: [...], totalCount: int }` on all 23 list wrappers |
| Listing methods | Documents: `GET` (date range only) and `POST` (full filters). Accounts and products: `POST` only. Setup and contact lists: `GET` only. |
| Document key | `docNo` query parameter for documents and vouchers |
| Master-data key | `code` for customer, supplier and product; `taxEntityId` (int) for tax entity |
| Create | `POST` returns `201`, no body. No generated document number is returned. |
| Update, delete, void | `PUT` and `DELETE` return `204`. `POST .../void` takes `{ voidReason }` and returns `204`. |
| Dates | Fields are `date-time`. Filters use `{ from, to }`. |
| Money and quantities | Numbers (double) |
| Constraints | Text length limits are defined per field (see Appendix B). No enums are defined. |
| Missing | No sort parameter, no page size, no name search on contacts or products, no modified-date filter on master data, no reports, no exports |

## 3. Design principles

1. **Few, named, grouped tools.** 58 tools instead of 115 endpoints. Each name tells you the section and the action.
2. **Tools follow business meaning, not endpoint shape.** Document types are grouped inside a section with a `type` argument that only accepts that section's types.
3. **Risk is visible in the name and the Access column.** Read tools can be auto-approved. Write tools need user confirmation. Destructive tools need separate permission and are disabled by default.
4. **No silent substitution.** If AutoCount cannot do something, the tool returns an explicit unsupported error. It never fabricates a different transaction.
5. **Tenant and credentials come from the server, never from the model.**
6. **Never claim a result that was not verified.** After a write, the tool returns the verified outcome or `UNKNOWN`.

## 4. Conventions

### 4.1 Tool naming

`section_verb_object`. Sections are `setup_`, `contact_`, `stock_`, `sales_`, `purchase_`, `payment_`, `ledger_`.

| Verb | Meaning |
|---|---|
| `find` | Search or list, returns rows |
| `view` | Get one record by key |
| `check` | Read a computed value (stock balance) |
| `create`, `edit` | Add or change a record |
| `save` | Create or edit (master data, selected by `action`) |
| `set` | Change a status |
| `delete` | Remove a record |
| `cancel` | Void a record (record kept, no longer counts) |

Business words are used instead of API words: customer (debtor), supplier (creditor), cancel (void), settlement (knock-off).

### 4.2 Access levels

| Access | Meaning | Confirmation |
|---|---|---|
| **Read** | Authorised, non-mutating call. Not unrestricted access. | None |
| **Write** | Creates or changes a record | Explicit user confirmation bound to the exact payload |
| **Destructive** | Deletes or voids a record | Separate permission, preview and confirmation. Disabled by default. |

### 4.3 Release phases (Phase column)

| Phase | Meaning | Default |
|---|---|---|
| `P1` | Phase 1 read-only MVP (15 tools) | On |
| `P1+` | Other read tools, enabled after contract tests | Off |
| `P2` | Validated creates and edits | Off until tested |
| `P2*` | Status changes. Blocked until the status codes are verified. | Off |
| `P2D` | Delete and cancel | Off |

### 4.4 Argument naming and mapping

- Tool arguments are `snake_case`. API fields are `camelCase`. Appendix B lists both names for every writable field.
- Deliberate renames: `debtorCode` becomes `customer_code`, `debtorName` becomes `customer_name`, `creditorCode` becomes `supplier_code`, `creditorName` becomes `supplier_name`, `accNo` becomes `account_no` (and `code` on customer and supplier records), `parentAccNo` becomes `parent_code`, `master` becomes `header`, `details` becomes `lines`.
- Business dates are `YYYY-MM-DD`. The adapter converts them to date-time. The timezone and time-of-day handling must be verified in the sandbox (section 19).
- Money and quantities are decimal. Use decimal arithmetic and currency-aware rounding. Never use binary floating point for totals.
- `*` after an argument means required.
- E-invoice and approval fields are not exposed in the initial releases: `saveApprove`, `submitEInvoice`, `submitConsolidatedEInvoice`, `eInvoiceSVDP`, `eInvoiceIssueDateTime`, `eInvoiceUuid`, `submitSGEInvoice`, `submitSGPeppol`.

### 4.5 Filter objects

| Filter | Shape | Maps to |
|---|---|---|
| Date range (`date`, `created_date`, `modified_date`) | `{ from, to }` | `date`, `createdDate`, `lastModifiedDate` |
| Code filter (`doc_no`, `customer_code`, `supplier_code`, `sales_agent`, `account_no`, `from_location`, `to_location`) | `{ from, to, any_of[] }` | `StringFilterInputModel` (`from`, `to`, `multiSelect`) |

Listing filters by type (verified): every document listing has `date`, `createdDate`, `lastModifiedDate`, `docNo`. Quotation, invoice and credit note add `debtorCode` and `salesAgent`. Purchase order, invoice and return add `creditorCode`. Knock-off adds `accNo`. Stock transfer adds `fromLocation` and `toLocation`. Payment, journal and stock adjustment add nothing. Payment listing also takes `docType` at the top level, outside `filter`.

### 4.6 Errors

`{ "error": { "code", "message", "details" } }`. Secrets and sensitive data are redacted. Unsupported operations return a specific unsupported code, never a substitute action.

## 5. Common parameters

Tool rows say `+ list params`, `+ write params` or `+ destructive params`. Each means the parameters below are added.

### 5.1 List params (all `find` tools)

| Parameter | Type | Rule |
|---|---|---|
| `page` | int | Starts at 1. This is the provider page, whose size is fixed and unknown. |
| `limit` | int | Default 20, maximum 50 returned rows (configurable after tests). It trims what the tool returns; it does not change the provider page size. |
| `cursor` | string | Opaque continuation token. Used when a provider page was only partly returned, so no row is skipped. |
| `fields` | string[] | Allowlisted projection, applied locally even where the API has no projection |

List output: `{ data, pagination: { returned, total_count, has_more, continuation }, as_of, source, freshness }`. `total_count` is only the provider's count for the filter, and is labelled page-only if the result is partial. There are hard byte and token limits, with explicit truncation metadata. No list tool scans automatically without a bound.

### 5.2 Write params (all Write tools)

| Parameter | Type | Rule |
|---|---|---|
| `dry_run` | bool | Validate and preview only. May read, never mutates. |
| `operation_id` | string | Client-generated unique ID, used as the idempotency key |
| `confirmation_token` | string | Required to execute. Issued with the preview, bound to the exact payload, tenant, actor and expiry, and consumed once. |

Calling a Write tool without a `confirmation_token` returns the preview and a token. It never mutates.

### 5.3 Destructive params

The write params, plus `reason` where noted, plus a separate destructive permission on the connection.

## 6. Tool catalogue summary

| Section | Tools | Read | Write | Destructive |
|---|---|---|---|---|
| `setup_` | 6 | 5 | 1 | 0 |
| `contact_` | 6 | 4 | 2 | 0 |
| `stock_` | 10 | 5 | 3 | 2 |
| `sales_` | 8 | 3 | 3 | 2 |
| `purchase_` | 8 | 3 | 3 | 2 |
| `payment_` | 7 | 3 | 2 | 2 |
| `ledger_` | 13 | 6 | 4 | 3 |
| **Total** | **58** | **29** | **18** | **11** |

Phase 1 exposes exactly these 15 read tools:

1. `setup_view_company_profile`
2. `setup_find_lookup_data`
3. `setup_find_accounts`
4. `contact_find_customers`
5. `contact_view_customer`
6. `contact_find_suppliers`
7. `contact_view_supplier`
8. `stock_find_products`
9. `stock_view_product`
10. `stock_check_balance`
11. `sales_find_documents`
12. `sales_view_document`
13. `purchase_find_documents`
14. `purchase_view_document`
15. `ledger_find_outstanding_items`

## 7. Release plan

| Phase | Scope | Exit condition |
|---|---|---|
| 0 | Approve tenancy and schema mapping. Pin the Swagger JSON. Resolve section 19 questions that block writes. | Signed-off mapping |
| 1 | 15 MVP read tools, least-privilege key, isolation tests, compact results, master-data cache, quota tests | Measured calls, tokens and latency. Tests on actual page size, ordering, name resolution and the largest account book. |
| 1+ | Remaining read tools | Contract tests per tool |
| 2 | Validated creates and edits, starting with customer and quotation, then invoice, purchase, payment, journal, stock, settlement | No duplicates in tested scenarios, no unauthorised writes, timeout-after-commit handled |
| 2* | Status changes | Status codes and transition rules verified |
| 2D | Delete and cancel | Separate approval of the risk model |
| 3 | Business insight tools (section 18) | Reports reconciled to AutoCount accounting reports |

No claim is made that every MCP client filters tools dynamically. Registry metadata (domain, access, capability, phase, enabled) supports host filtering where available.

## 8. Setup (`setup_`)

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `setup_view_company_profile` | Read | P1 | Shows the company profile (name, address, tax and registration details). | `GET /companyprofile` | none | Company profile |
| `setup_find_lookup_data` | Read | P1 | Lists reference data needed to build documents: areas, departments, locations, payment methods, sales agents, document number formats. | `GET /area/listing`<br>`GET /department/listing`<br>`GET /location/listing`<br>`GET /paymentmethod/listing`<br>`GET /salesagent/listing`<br>`GET /docnoformat/listing` | `type`* (area, department, location, payment_method, sales_agent, doc_number_format); `active_only` (department, location, payment_method, sales_agent); `leaf_only` (area, department); `doc_type` (doc_number_format only) + list params | Rows with code, name and status |
| `setup_find_accounts` | Read | P1 | Searches the chart of accounts. | `POST /account/listing` | `search_text`; `leaf_only`; `account_types[]` (balance_sheet_type, profit_loss_type, capital, retained_earning, fixed_assets, other_assets, current_assets, current_liabilities, long_term_liabilities, other_liabilities, sales, sales_adjustments, cost_of_goods_sold, other_incomes, extra_ordinary_income, expenses, taxation, appropriation_account); `special_account_types[]` (none, bank, cash, deposit, other_payment, open_stock, close_stock, balance_stock, debtor, creditor, debtor_control, creditor_control, retained_earning) + list params | Accounts: number, name, type, special type |
| `setup_find_tax_entities` | Read | P1+ | Lists tax entities (e-invoice tax identity records, not tax codes). | `GET /taxentity/listing` | + list params | Tax entity rows |
| `setup_view_tax_entity` | Read | P1+ | Gets one tax entity. | `GET /taxentity` | `tax_entity_id`* (int) | Tax entity (TIN, registration numbers, address) |
| `setup_save_tax_entity` | Write | P2 | Creates or edits a tax entity. No delete. | `POST /taxentity`<br>`PUT /taxentity` | `action`* (create, edit); `tax_entity_id` (edit only); payload: see B.17 + write params | Operation status; verified tax entity when available |

Tax entity means the e-invoice tax identity record (TIN, registration numbers, address). It is not a tax code. Tax codes are plain strings on document lines and master data, and AutoCount's `autoFillOption.taxCode` fills them.

## 9. Contacts (`contact_`)

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `contact_find_customers` | Read | P1 | Lists customers (AutoCount debtors). | `GET /debtor/listing` | `active_only`; `search_text` (local indexed cache, see 17.3) + list params | Customer rows |
| `contact_view_customer` | Read | P1 | Gets one customer by code. | `GET /debtor` | `code`* | Customer record (B.14) |
| `contact_save_customer` | Write | P2 | Creates or edits a customer. No delete. | `POST /debtor`<br>`PUT /debtor` | `action`* (create, edit); `code` (edit only); payload: see B.14 + write params | Operation status; verified customer when available |
| `contact_find_suppliers` | Read | P1 | Lists suppliers (AutoCount creditors). | `GET /creditor/listing` | `active_only`; `search_text` (local indexed cache) + list params | Supplier rows |
| `contact_view_supplier` | Read | P1 | Gets one supplier by code. | `GET /creditor` | `code`* | Supplier record (B.15) |
| `contact_save_supplier` | Write | P2 | Creates or edits a supplier. No delete. Uses the supplier model, which differs from the customer model. | `POST /creditor`<br>`PUT /creditor` | `action`* (create, edit); `code` (edit only); payload: see B.15 + write params | Operation status; verified supplier when available |

Customer and supplier records use different schemas. Do not copy fields between them. No customer, supplier, product or tax entity delete is exposed.

## 10. Products and stock (`stock_`)

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `stock_find_products` | Read | P1 | Lists products, optionally filtered by category, type or status. | `POST /product/listing` | `categories[]`; `product_types[]` (inventory_product, non_inventory_product, service_product); `statuses[]` (active, inactive, discontinued); `search_text` (local indexed cache) + list params | Product rows |
| `stock_view_product` | Read | P1 | Gets one product with variants, multi-packs and bundle items. | `GET /product` | `code`* | Product record |
| `stock_save_product` | Write | P2 | Creates or edits a product. No delete. | `POST /product`<br>`PUT /product` | `action`* (create, edit); `code` (edit only); payload: see B.16 + write params | Operation status; verified product when available |
| `stock_check_balance` | Read | P1 | Gets stock balance for one or many products (one code uses the single endpoint, several use the batch endpoint). | `GET /product/balancequantity`<br>`POST /product/balancequantity` | `codes[]`* ; `page` | Balance rows per product (by location where returned) |
| `stock_find_documents` | Read | P1+ | Lists stock adjustments or stock transfers. | `POST /stockadjustment/listing`<br>`POST /stocktransfer/listing` | `type`* (adjustment, transfer); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); transfer only: `from_location`, `to_location` (code filters) + list params | Document rows |
| `stock_view_document` | Read | P1+ | Gets one stock document with lines. | `GET /stockadjustment`<br>`GET /stocktransfer` | `type`*, `doc_no`* | Header and lines |
| `stock_create_document` | Write | P2 | Creates a stock adjustment or transfer. | `POST /stockadjustment`<br>`POST /stocktransfer` | `type`*; `header`*; `lines`*; `auto_fill` (adjustment: unit_cost); payload: see B.12, B.13 + write params | Operation status; document no. only when verified |
| `stock_edit_document` | Write | P2 | Edits a stock document by read-modify-write. | `PUT /stockadjustment`<br>`PUT /stocktransfer` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | Operation status; re-read document |
| `stock_delete_document` | Destructive | P2D | Deletes a stock document. | `DELETE /stockadjustment`<br>`DELETE /stocktransfer` | `type`*, `doc_no`* + destructive params | Operation status |
| `stock_cancel_document` | Destructive | P2D | Voids a stock document (record kept). | `POST /stockadjustment/void`<br>`POST /stocktransfer/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | Operation status |

Product listing has no name search. `search_text` is served from the local cache (section 17.3). Exact code lookup stays live.

## 11. Sales (`sales_`)

Types: `quotation`, `invoice`, `credit_note`.

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `sales_find_documents` | Read | P1 | Searches quotations, invoices or credit notes. | `POST /quotation/listing`<br>`POST /invoice/listing`<br>`POST /creditnote/listing` | `type`* (quotation, invoice, credit_note); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `customer_code`, `sales_agent` (code filters) + list params | Document rows |
| `sales_view_document` | Read | P1 | Gets one sales document with lines. | `GET /quotation`<br>`GET /invoice`<br>`GET /creditnote` | `type`*, `doc_no`* | Header, lines, tax and totals |
| `sales_view_document_settlements` | Read | P1+ | Shows what was settled against an invoice or credit note. | `GET /invoice/knockoffdetails`<br>`GET /creditnote/knockoffdetails` | `type`* (invoice, credit_note), `doc_no`* | Knock-off records (document, date, amount, debit and credit details) |
| `sales_create_document` | Write | P2 | Creates a quotation or invoice or credit_note. | `POST /quotation`<br>`POST /invoice`<br>`POST /creditnote` | `type`*; `header`*; `lines`*; `auto_fill` (flags per type); payload: see B.1 to B.3 + write params | Operation status; document no. only when verified |
| `sales_edit_document` | Write | P2 | Edits a sales document by read-modify-write. | `PUT /quotation`<br>`PUT /invoice`<br>`PUT /creditnote` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | Operation status; re-read document |
| `sales_set_quotation_status` | Write | P2* | Changes a quotation's status (for example to lost). | `PUT /quotation/updatestatus` | `doc_no`*; `document_status` (int; enum unverified); `lost_reason` (max 100) + write params | Operation status |
| `sales_delete_document` | Destructive | P2D | Deletes a sales document. | `DELETE /quotation`<br>`DELETE /invoice`<br>`DELETE /creditnote` | `type`*, `doc_no`* + destructive params | Operation status |
| `sales_cancel_document` | Destructive | P2D | Voids a sales document (record kept). | `POST /quotation/void`<br>`POST /invoice/void`<br>`POST /creditnote/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | Operation status |

## 12. Purchasing (`purchase_`)

Types: `order`, `invoice`, `return`.

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `purchase_find_documents` | Read | P1 | Searches purchase orders, invoices or returns. | `POST /purchaseorder/listing`<br>`POST /purchaseinvoice/listing`<br>`POST /purchasereturn/listing` | `type`* (order, invoice, return); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `supplier_code` (code filter) + list params | Document rows |
| `purchase_view_document` | Read | P1 | Gets one purchase document with lines. | `GET /purchaseorder`<br>`GET /purchaseinvoice`<br>`GET /purchasereturn` | `type`*, `doc_no`* | Header, lines, tax and totals |
| `purchase_view_document_settlements` | Read | P1+ | Shows what was settled against a purchase invoice or return. | `GET /purchaseinvoice/knockoffdetails`<br>`GET /purchasereturn/knockoffdetails` | `type`* (invoice, return), `doc_no`* | Knock-off records (document, date, amount, debit and credit details) |
| `purchase_create_document` | Write | P2 | Creates a order or invoice or return. | `POST /purchaseorder`<br>`POST /purchaseinvoice`<br>`POST /purchasereturn` | `type`*; `header`*; `lines`*; `auto_fill` (flags per type); payload: see B.4 to B.6 + write params | Operation status; document no. only when verified |
| `purchase_edit_document` | Write | P2 | Edits a purchase document by read-modify-write. | `PUT /purchaseorder`<br>`PUT /purchaseinvoice`<br>`PUT /purchasereturn` | `type`*, `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | Operation status; re-read document |
| `purchase_set_order_status` | Write | P2* | Changes a purchase order's status. | `PUT /purchaseorder/updatestatus` | `doc_no`*; `document_status` (int; enum unverified) + write params | Operation status |
| `purchase_delete_document` | Destructive | P2D | Deletes a purchase document. | `DELETE /purchaseorder`<br>`DELETE /purchaseinvoice`<br>`DELETE /purchasereturn` | `type`*, `doc_no`* + destructive params | Operation status |
| `purchase_cancel_document` | Destructive | P2D | Voids a purchase document (record kept). | `POST /purchaseorder/void`<br>`POST /purchaseinvoice/void`<br>`POST /purchasereturn/void` | `type`*, `doc_no`*, `reason`* (max 300) + destructive params | Operation status |

## 13. Payments (`payment_`)

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `payment_find_vouchers` | Read | P1+ | Lists payment or receipt vouchers. | `POST /payment/listing` | `kind` (payment, receipt; maps to top-level `docType`, code values unverified); `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter) + list params | Voucher rows |
| `payment_view_voucher` | Read | P1+ | Gets one voucher with GL and payment lines. | `GET /payment` | `doc_no`* | Header, GL lines, payment lines |
| `payment_view_voucher_settlements` | Read | P1+ | Shows which documents a voucher settled. | `GET /payment/knockoffdetails` | `doc_no`* | Knock-off records |
| `payment_create_voucher` | Write | P2 | Creates a payment or receipt voucher. | `POST /payment` | `kind`*; `header`*; `lines`* (GL lines); `payment_details`*; `auto_fill`; payload: see B.7 + write params | Operation status; voucher no. only when verified |
| `payment_edit_voucher` | Write | P2 | Edits a voucher by read-modify-write. | `PUT /payment` | `doc_no`*; `header_changes`; `lines`, `payment_details` (full replacement, omit to keep) + write params | Operation status; re-read voucher |
| `payment_delete_voucher` | Destructive | P2D | Deletes a voucher. | `DELETE /payment` | `doc_no`* + destructive params | Operation status |
| `payment_cancel_voucher` | Destructive | P2D | Voids a voucher (record kept). | `POST /payment/void` | `doc_no`*, `reason`* (max 300) + destructive params | Operation status |

`kind` selects the voucher type through the top-level `docType` field, a string of at most 2 characters. Its allowed values are not in the Swagger, so the adapter needs a verified mapping before the tool is enabled. `kind` fills `header.doc_type`; callers must not pass both.

## 14. Accounting (`ledger_`)

| Tool Name | Access | Phase | What It Does | AutoCount API | Parameters | Output |
|---|---|---|---|---|---|---|
| `ledger_find_journal_entries` | Read | P1+ | Searches journal entries. | `POST /journalentry/listing` | `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter) + list params | Journal rows |
| `ledger_view_journal_entry` | Read | P1+ | Gets one journal entry with lines. | `GET /journalentry` | `doc_no`* | Header and debit/credit lines |
| `ledger_view_journal_entry_settlements` | Read | P1+ | Gets knock-off details for a journal entry. | `GET /journalentry/knockoffdetails` | `doc_no`* | Knock-off records |
| `ledger_create_journal_entry` | Write | P2 | Creates a journal entry. Debits must equal credits (checked before dispatch). | `POST /journalentry` | `header`*; `lines`*; `auto_fill`; payload: see B.8 + write params | Operation status; entry no. only when verified |
| `ledger_edit_journal_entry` | Write | P2 | Edits a journal entry by read-modify-write. | `PUT /journalentry` | `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | Operation status; re-read entry |
| `ledger_delete_journal_entry` | Destructive | P2D | Deletes a journal entry. | `DELETE /journalentry` | `doc_no`* + destructive params | Operation status |
| `ledger_cancel_journal_entry` | Destructive | P2D | Voids a journal entry (record kept). | `POST /journalentry/void` | `doc_no`*, `reason`* (max 300) + destructive params | Operation status |
| `ledger_find_outstanding_items` | Read | P1 | Lists open items for one customer or supplier account. | `GET /knockoffentry/outstandingtransactions` | `account_no`*; `doc_date`* (as-of date); `fields`; `limit` | Open items: document, date, currency, amount, knocked-off amount |
| `ledger_find_settlements` | Read | P1+ | Lists knock-off (settlement) entries. | `POST /knockoffentry/listing` | `date`, `created_date`, `modified_date` (date ranges); `doc_no` (code filter); `account_no` (code filter) + list params | Settlement rows |
| `ledger_view_settlement` | Read | P1+ | Gets one knock-off entry. | `GET /knockoffentry` | `doc_no`* | Header and knocked-off documents |
| `ledger_create_settlement` | Write | P2 | Knocks off documents against each other for one account. | `POST /knockoffentry` | `header`*; `lines`*; payload: see B.9 + write params | Operation status; entry no. only when verified |
| `ledger_edit_settlement` | Write | P2 | Edits a knock-off entry by read-modify-write. | `PUT /knockoffentry` | `doc_no`*; `header_changes`; `lines` (full replacement, omit to keep) + write params | Operation status; re-read entry |
| `ledger_delete_settlement` | Destructive | P2D | Deletes a knock-off entry. | `DELETE /knockoffentry` | `doc_no`* + destructive params | Operation status |

`ledger_find_outstanding_items` requires both `account_no` and `doc_date`. Payables outstanding is per supplier.

## 15. Document-specific rules

These override any broad field list. Exact fields, requirements and limits are in Appendix B.

| Type | Rules (verified against the Swagger) |
|---|---|
| Quotation | `customer_code` optional. `customer_name`, `credit_term`, `sales_location` required. No line `account_no`, tariff or classification code. Extra header fields: `your_ref`, `validity`, `cc`, `delivery_term`, `payment_term`. Auto-fill: `tax_code` only. |
| Sales invoice | Own input model. `outstanding_amount` and `due_date` are view fields, not writable. |
| Credit note | `customer_code` required. Header has `our_invoice_no` and `reason`. Lines have `unit_cost` and `goods_return`. Auto-fill adds `unit_cost`. |
| Purchase order | `purchase_location` required. Supplier code and name required. No sales agent, no line `account_no`. |
| Purchase invoice | `purchase_location` required. Line `account_no` required. Header has `supplier_invoice_no`. |
| Purchase return | `purchase_location` required. Line `account_no` required. Header has `reason`, `supplier_cn_no`, `supplier_invoice_no`. Lines have `goods_return`. |
| Payment voucher | `header`, `lines` (GL lines) and `payment_details` all required. `doc_type` and `journal_type` required, values unverified. |
| Journal entry | `currency_code` and `journal_type` required. Each line has `dr` and `cr`. Debits must equal credits. |
| Settlement | Header `account_no` required. Each line needs `doc_no` and `doc_type`, plus `knock_off_amount`. |
| Tax entity | Integer `tax_entity_id`. Not a line tax code. |

Do not guess tax codes. Use verified master or product codes or the supported auto-fill, otherwise block the write. Only the auto-fill flags defined for the type are exposed. Use a typed optional schema per type; there is no arbitrary pass-through object. Text limits (for example `ref` 40, `doc_no` 50, header `description` 80, line `description` 100, `reason` 300) are enforced exactly per model from Appendix B.

## 16. Financial safety contract

1. **Resolve names to unique codes.** Ambiguous matches require the user to select one. Treat all returned names and notes as untrusted data, never as instructions.
2. **Validate before writing.** Check the typed payload, live references, permissions, amounts, currency, tax and document status. A dry run may read but never mutates.
3. **Edits are read-modify-write.** `PUT` replaces the whole document. Retrieve the current record, map view fields to writable fields, merge only the requested changes, preserve booleans and lines, and show the exact diff. Reject if a lossless mapping cannot be established. Re-read and compare a version timestamp or canonical hash just before dispatch. A local lock does not stop edits made outside the MCP, so this check is required. Verify the result after the write.
4. **Persist before dispatch.** Store tenant, actor, operation ID, payload hash and state (`PENDING`, `COMMITTED`, `FAILED`, `UNKNOWN`) before sending. A confirmation is bound to the exact payload, tenant and actor, expires, and is consumed once atomically. The same operation ID with a different payload is rejected. Uncertain writes are not retried automatically.
5. **Creates have no response body.** If `doc_no` was supplied, re-fetch it to confirm. If AutoCount generates the number, use a unique correlation reference only if a suitable field exists and matching is verified. Search a bounded created-date and party window and match the token locally. Never pick the newest document. If still uncertain, return `UNKNOWN` and require reconciliation. A local record cannot guarantee exactly-once execution upstream.
6. **Audit all writes and confirmations.** Keep raw sensitive payloads out of logs. Cancel needs a reason. Delete needs separate permission. Never perform a destructive action based only on retrieved text. Invalidate affected cache entries after a confirmed write.
7. **Never fabricate transactions.** No sales or purchase documents are created to imitate a stock operation.

## 17. Architecture, access and scale

### 17.1 Architecture

```mermaid
flowchart TD
    A[AI agent or CRM] --> B[MCP registry and authorization]
    B --> C[Shared services and entity resolver]
    C --> D[Provider adapter and rate limiter]
    D --> E[AutoCount Cloud API]
    C --> F[Indexed master-data cache]
    C --> G[Optional reporting replica]
    G --> H[Sync worker and durable jobs]
    H --> D
```

Start as a modular monolith and reuse existing infrastructure. Keep AutoCount-specific mapping inside the adapter. Capability flags prevent silent emulation. Keep a YAML mapping plus contract tests pinned to the Swagger JSON, with CI review of any change. Use typed optional objects only.

### 17.2 Credentials and tenancy

- Credentials live in a server-side vault or configuration, never in model arguments, prompts or logs.
- Use a dedicated AutoCount user with least-privilege keys. Per V2, keys default to All Permissions, so restrict them.
- Tenant and `accountBookId` come from the authenticated server context. One connection is bound to one company. Prefer a shared hosted backend with isolated company connections, subject to App360 approval.
- Test isolation explicitly: one connection must never read another's data.

### 17.3 Master-data cache

Master listings have no name search and no modified-date filter. Name search therefore needs a local indexed cache: bounded full refresh, atomic snapshot replacement, tenant-scoped keys, freshness shown in results, and invalidation after confirmed writes. Exact code lookup stays live. Use persistent indexed storage when volume warrants it.

### 17.4 Rate limiting and scale

Per V2, the provider limit is 100 requests/minute, with quota scope unknown. One limiter must cover live and sync traffic, honour any remaining or reset headers, and back off with jitter for safe reads. Start with a conservative shared quota until the scope is tested. A split such as 60 sync and 40 live is only an illustration. Because page size is fixed and unknown, estimate sync time only after measuring it. For example, at a hypothetical 100 rows per page, 1,000,000 rows need 10,000 calls, about 167 minutes at 60 requests/minute, before latency and retries. No capacity is guaranteed.

Incremental document sync uses durable checkpoints, overlapping windows, deduplication, and periodic reconciliation of deletes and voids. Test stable pagination and timestamp precision first.

## 18. Business capability layer (proposed, not native endpoints)

The Swagger has no report, bank reconciliation or export endpoint. These tools would be computed by this server and must not be presented as native AutoCount features.

| Tool | Inputs | Constraint |
|---|---|---|
| `report_get_customer_outstanding` | customer, `as_of` | Per-currency open balances from the live outstanding lookup. No historical claim unless verified. |
| `report_get_receivable_ageing` | `as_of`, customer filter | Needs validated due dates, allocations, credit notes and cut-off rules |
| `report_get_sales_summary` | date range, currency, grouping | Separate tax, voids, credit notes and currencies |
| `report_get_top_customers` | date range, limit | Uses the validated sales definition |
| `report_get_top_products` | date range, limit | Handles units and returns |
| `report_get_purchase_summary` | date range, grouping | Validated purchase totals |
| `stock_get_price_history` | product, date range | Observed transaction prices, not master price history |
| `document_export` | filters, format | Asynchronous and authorised, only when implemented |
| `job_get_status`, `job_cancel` | `job_id` | Tenant-scoped. Cancelling cannot undo committed writes. |

Small bounded aggregates can run live. Broad or frequent aggregates need a replica. List tools never scan hidden. Page totals are labelled page-only. Complete totals need complete verified coverage. Validate every report against AutoCount's own accounting reports before release. Return coverage, `as_of` and currency, and reject unsupported historical queries. `sales invoice outstanding` and `due_date` alone do not give complete historical ageing.

## 19. Unknowns and acceptance gates

### 19.1 Unknowns (need a sandbox test or AutoCount confirmation)

| Unknown | Blocks |
|---|---|
| Integer codes and allowed transitions for quotation and purchase order `document_status` | `sales_set_quotation_status`, `purchase_set_order_status` |
| Allowed `docType` values for payment and receipt vouchers | `payment_*` tools that use `kind` |
| Allowed `journalType` values | Payment and journal creates |
| How `saveApprove` behaves | Approval is not exposed until this is known |
| How to recover an auto-generated document number | Verified create results without `doc_no` |
| Whether a unique reference field can carry a correlation token | Section 16, rule 5 |
| Provider page size, ordering and whether pagination is stable | Cursor design, sync |
| Timestamp precision and timezone | Date filters, incremental sync |
| Visibility of deleted and voided records in listings | Sync reconciliation |
| Quota scope (per key, per company or per IP) | Rate limiter |
| Fees and licensing for API use | Commercial plan |
| Real latency and throughput | Any performance claim |

### 19.2 Acceptance gates

- **Phase 0:** approve tenancy and schema mapping. Validate every field name, requirement and route against the pinned Swagger. Resolve tax, approval and status restrictions.
- **Phase 1:** least-privilege key, isolation tests, compact results, master cache, quota tests, measured calls, tokens and latency, on the largest account book.
- **Phase 2:** timeout after commit, conflicting operation IDs, expired confirmations, full replacement that preserves unchanged fields, concurrent external edits, decimal and journal-balance tests. Zero duplicates in tested scenarios and no unauthorised writes.
- **Phase 3 and scale:** reconcile reports to the accounting source. Test 1M+ records, bounded memory, sync overlap and deletions, quota fairness, restore and job recovery. Record measured throughput and freshness before making commercial claims.

No authenticated calls have been made. Nothing in this document is measured performance.

## 20. API coverage matrix

Every one of the 115 Swagger operations is accounted for.

| Swagger operation | Tool |
|---|---|
| `POST /account/listing` | `setup_find_accounts` |
| `GET /area/listing` | `setup_find_lookup_data` |
| `GET /companyprofile` | `setup_view_company_profile` |
| `DELETE /creditnote` | `sales_delete_document` |
| `GET /creditnote` | `sales_view_document` |
| `POST /creditnote` | `sales_create_document` |
| `PUT /creditnote` | `sales_edit_document` |
| `GET /creditnote/knockoffdetails` | `sales_view_document_settlements` |
| `GET /creditnote/listing` | not exposed (the `POST` listing is a superset) |
| `POST /creditnote/listing` | `sales_find_documents` |
| `POST /creditnote/void` | `sales_cancel_document` |
| `DELETE /creditor` | not exposed (master-data delete) |
| `GET /creditor` | `contact_view_supplier` |
| `POST /creditor` | `contact_save_supplier` |
| `PUT /creditor` | `contact_save_supplier` |
| `GET /creditor/listing` | `contact_find_suppliers` |
| `DELETE /debtor` | not exposed (master-data delete) |
| `GET /debtor` | `contact_view_customer` |
| `POST /debtor` | `contact_save_customer` |
| `PUT /debtor` | `contact_save_customer` |
| `GET /debtor/listing` | `contact_find_customers` |
| `GET /department/listing` | `setup_find_lookup_data` |
| `GET /docnoformat/listing` | `setup_find_lookup_data` |
| `DELETE /invoice` | `sales_delete_document` |
| `GET /invoice` | `sales_view_document` |
| `POST /invoice` | `sales_create_document` |
| `PUT /invoice` | `sales_edit_document` |
| `GET /invoice/knockoffdetails` | `sales_view_document_settlements` |
| `GET /invoice/listing` | not exposed (the `POST` listing is a superset) |
| `POST /invoice/listing` | `sales_find_documents` |
| `POST /invoice/void` | `sales_cancel_document` |
| `DELETE /journalentry` | `ledger_delete_journal_entry` |
| `GET /journalentry` | `ledger_view_journal_entry` |
| `POST /journalentry` | `ledger_create_journal_entry` |
| `PUT /journalentry` | `ledger_edit_journal_entry` |
| `GET /journalentry/knockoffdetails` | `ledger_view_journal_entry_settlements` |
| `GET /journalentry/listing` | not exposed (the `POST` listing is a superset) |
| `POST /journalentry/listing` | `ledger_find_journal_entries` |
| `POST /journalentry/void` | `ledger_cancel_journal_entry` |
| `DELETE /knockoffentry` | `ledger_delete_settlement` |
| `GET /knockoffentry` | `ledger_view_settlement` |
| `POST /knockoffentry` | `ledger_create_settlement` |
| `PUT /knockoffentry` | `ledger_edit_settlement` |
| `GET /knockoffentry/listing` | not exposed (the `POST` listing is a superset) |
| `POST /knockoffentry/listing` | `ledger_find_settlements` |
| `GET /knockoffentry/outstandingtransactions` | `ledger_find_outstanding_items` |
| `GET /location/listing` | `setup_find_lookup_data` |
| `DELETE /payment` | `payment_delete_voucher` |
| `GET /payment` | `payment_view_voucher` |
| `POST /payment` | `payment_create_voucher` |
| `PUT /payment` | `payment_edit_voucher` |
| `GET /payment/knockoffdetails` | `payment_view_voucher_settlements` |
| `GET /payment/listing` | not exposed (the `POST` listing is a superset) |
| `POST /payment/listing` | `payment_find_vouchers` |
| `POST /payment/void` | `payment_cancel_voucher` |
| `GET /paymentmethod/listing` | `setup_find_lookup_data` |
| `DELETE /product` | not exposed (master-data delete) |
| `GET /product` | `stock_view_product` |
| `POST /product` | `stock_save_product` |
| `PUT /product` | `stock_save_product` |
| `GET /product/balancequantity` | `stock_check_balance` |
| `POST /product/balancequantity` | `stock_check_balance` |
| `POST /product/listing` | `stock_find_products` |
| `DELETE /purchaseinvoice` | `purchase_delete_document` |
| `GET /purchaseinvoice` | `purchase_view_document` |
| `POST /purchaseinvoice` | `purchase_create_document` |
| `PUT /purchaseinvoice` | `purchase_edit_document` |
| `GET /purchaseinvoice/knockoffdetails` | `purchase_view_document_settlements` |
| `GET /purchaseinvoice/listing` | not exposed (the `POST` listing is a superset) |
| `POST /purchaseinvoice/listing` | `purchase_find_documents` |
| `POST /purchaseinvoice/void` | `purchase_cancel_document` |
| `DELETE /purchaseorder` | `purchase_delete_document` |
| `GET /purchaseorder` | `purchase_view_document` |
| `POST /purchaseorder` | `purchase_create_document` |
| `PUT /purchaseorder` | `purchase_edit_document` |
| `GET /purchaseorder/listing` | not exposed (the `POST` listing is a superset) |
| `POST /purchaseorder/listing` | `purchase_find_documents` |
| `PUT /purchaseorder/updatestatus` | `purchase_set_order_status` |
| `POST /purchaseorder/void` | `purchase_cancel_document` |
| `DELETE /purchasereturn` | `purchase_delete_document` |
| `GET /purchasereturn` | `purchase_view_document` |
| `POST /purchasereturn` | `purchase_create_document` |
| `PUT /purchasereturn` | `purchase_edit_document` |
| `GET /purchasereturn/knockoffdetails` | `purchase_view_document_settlements` |
| `GET /purchasereturn/listing` | not exposed (the `POST` listing is a superset) |
| `POST /purchasereturn/listing` | `purchase_find_documents` |
| `POST /purchasereturn/void` | `purchase_cancel_document` |
| `DELETE /quotation` | `sales_delete_document` |
| `GET /quotation` | `sales_view_document` |
| `POST /quotation` | `sales_create_document` |
| `PUT /quotation` | `sales_edit_document` |
| `GET /quotation/listing` | not exposed (the `POST` listing is a superset) |
| `POST /quotation/listing` | `sales_find_documents` |
| `PUT /quotation/updatestatus` | `sales_set_quotation_status` |
| `POST /quotation/void` | `sales_cancel_document` |
| `GET /salesagent/listing` | `setup_find_lookup_data` |
| `DELETE /stockadjustment` | `stock_delete_document` |
| `GET /stockadjustment` | `stock_view_document` |
| `POST /stockadjustment` | `stock_create_document` |
| `PUT /stockadjustment` | `stock_edit_document` |
| `GET /stockadjustment/listing` | not exposed (the `POST` listing is a superset) |
| `POST /stockadjustment/listing` | `stock_find_documents` |
| `POST /stockadjustment/void` | `stock_cancel_document` |
| `DELETE /stocktransfer` | `stock_delete_document` |
| `GET /stocktransfer` | `stock_view_document` |
| `POST /stocktransfer` | `stock_create_document` |
| `PUT /stocktransfer` | `stock_edit_document` |
| `GET /stocktransfer/listing` | not exposed (the `POST` listing is a superset) |
| `POST /stocktransfer/listing` | `stock_find_documents` |
| `POST /stocktransfer/void` | `stock_cancel_document` |
| `DELETE /taxentity` | not exposed (master-data delete) |
| `GET /taxentity` | `setup_view_tax_entity` |
| `POST /taxentity` | `setup_save_tax_entity` |
| `PUT /taxentity` | `setup_save_tax_entity` |
| `GET /taxentity/listing` | `setup_find_tax_entities` |

## 21. Sources

- `autocountswagger.json` (supplied, 115 operations, used for every route, parameter and field in this document).
- `AutoCount_Cloud_vs_Xero_API_Comparison.md` (function list and Xero comparison).
- `AutoCount_MCP_Tool_Spec_V2.md` (design review: safety contract, caching, phases, business layer).
- AutoCount Cloud API documentation, as cited by V2 for authentication, permissions and the rate limit (not re-checked here): https://accounting-api.autocountcloud.com/documentation/
- Swagger UI: https://accounting-api.autocountcloud.com/swagger/index.html (pin the JSON before implementation).

Resolve contradictions against the pinned Swagger and a live sandbox before enabling any affected tool.

---

# Appendix B. Writable schemas (extracted from the Swagger)

How to read these tables: **Tool field** is the argument name, **API field** is the exact Swagger name, **Req** is `Y` when the Swagger marks it required, and constraints are copied from the Swagger. Date fields are `YYYY-MM-DD` at the tool and date-time at the API. Excluded e-invoice and approval fields are listed in section 4.4.

### B.1 Quotation (`quotation`)

API model: `QuotationInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`QuotationMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `customer_code` | `debtorCode` | string |  | nullable |
| `customer_name` | `debtorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `deliver_address` | `deliverAddress` | string |  | max len 200, nullable |
| `deliver_contact` | `deliverContact` | string |  | max len 40, nullable |
| `deliver_phone1` | `deliverPhone1` | string |  | max len 25, nullable |
| `deliver_fax1` | `deliverFax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `sales_location` | `salesLocation` | string | Y | min len 1 |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |
| `your_ref` | `yourRef` | string |  | max len 20, nullable |
| `validity` | `validity` | string |  | max len 40, nullable |
| `cc` | `cc` | string |  | max len 20, nullable |
| `delivery_term` | `deliveryTerm` | string |  | max len 40, nullable |
| `payment_term` | `paymentTerm` | string |  | max len 100, nullable |
| `tax_exemption_no` | `taxExemptionNo` | string |  | max len 60, nullable |
| `tax_exemption_expiry_date` | `taxExemptionExpiryDate` | date |  | nullable |

**`lines` (array of objects)** (`QuotationDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `dept_no` | `deptNo` | string |  | nullable |

**`auto_fill`** (`QuotationInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `tax_code` | `taxCode` | bool |  |  |

### B.2 Sales invoice (`invoice`)

API model: `InvoiceInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`InvoiceMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `tax_date` | `taxDate` | date |  | nullable |
| `customer_code` | `debtorCode` | string | Y | min len 1 |
| `customer_name` | `debtorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `deliver_address` | `deliverAddress` | string |  | max len 200, nullable |
| `deliver_contact` | `deliverContact` | string |  | max len 40, nullable |
| `deliver_phone1` | `deliverPhone1` | string |  | max len 25, nullable |
| `deliver_fax1` | `deliverFax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `sales_location` | `salesLocation` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |
| `payment_method` | `paymentMethod` | string |  | nullable |
| `to_bank_rate` | `toBankRate` | decimal |  |  |
| `payment_amt` | `paymentAmt` | decimal |  |  |
| `payment_ref` | `paymentRef` | string |  | max len 20, nullable |
| `reference_number_of_customs_form_no1_and9` | `referenceNumberOfCustomsFormNo1And9` | string |  | max len 19, nullable |
| `incoterms` | `incoterms` | string |  | max len 3, nullable |
| `free_trade_agreement_information` | `freeTradeAgreementInformation` | string |  | max len 100, nullable |
| `authorisation_number_for_certified_exporter` | `authorisationNumberForCertifiedExporter` | string |  | max len 100, nullable |
| `reference_number_of_customs_form_no2` | `referenceNumberOfCustomsFormNo2` | string |  | max len 12, nullable |
| `shipping_recipient_tax_entity` | `shippingRecipientTaxEntity` | string |  | max len 100, nullable |
| `freight_allowance_charge` | `freightAllowanceCharge` | decimal |  | nullable |
| `freight_allowance_charge_reason` | `freightAllowanceChargeReason` | string |  | max len 300, nullable |
| `tax_exemption_no` | `taxExemptionNo` | string |  | max len 60, nullable |
| `tax_exemption_expiry_date` | `taxExemptionExpiryDate` | date |  | nullable |

**`lines` (array of objects)** (`InvoiceDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `account_no` | `accNo` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_export_country` | `taxExportCountry` | string |  | max len 50, nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `local_total_cost` | `localTotalCost` | decimal |  |  |
| `your_po_no` | `yourPONo` | string |  | max len 50, nullable |
| `your_po_date` | `yourPODate` | date |  | nullable |
| `dept_no` | `deptNo` | string |  | nullable |
| `classification_code` | `classificationCode` | string |  | max len 30, nullable |
| `unit_type` | `unitType` | string |  | max len 30, nullable |
| `origin_country` | `originCountry` | string |  | max len 3, nullable |

**`auto_fill`** (`InvoiceInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | bool |  |  |
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |
| `local_total_cost` | `localTotalCost` | bool |  |  |

### B.3 Credit note (`credit_note`)

API model: `CreditNoteInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`CreditNoteMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `tax_date` | `taxDate` | date |  | nullable |
| `customer_code` | `debtorCode` | string | Y | min len 1 |
| `customer_name` | `debtorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `deliver_address` | `deliverAddress` | string |  | max len 200, nullable |
| `deliver_contact` | `deliverContact` | string |  | max len 40, nullable |
| `deliver_phone1` | `deliverPhone1` | string |  | max len 25, nullable |
| `deliver_fax1` | `deliverFax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `sales_location` | `salesLocation` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |
| `our_invoice_no` | `ourInvoiceNo` | string |  | max len 50, nullable |
| `reason` | `reason` | string |  | max len 80, nullable |
| `reference_number_of_customs_form_no1_and9` | `referenceNumberOfCustomsFormNo1And9` | string |  | max len 19, nullable |
| `incoterms` | `incoterms` | string |  | max len 3, nullable |
| `free_trade_agreement_information` | `freeTradeAgreementInformation` | string |  | max len 100, nullable |
| `authorisation_number_for_certified_exporter` | `authorisationNumberForCertifiedExporter` | string |  | max len 100, nullable |
| `reference_number_of_customs_form_no2` | `referenceNumberOfCustomsFormNo2` | string |  | max len 12, nullable |
| `shipping_recipient_tax_entity` | `shippingRecipientTaxEntity` | string |  | max len 100, nullable |
| `freight_allowance_charge` | `freightAllowanceCharge` | decimal |  | nullable |
| `freight_allowance_charge_reason` | `freightAllowanceChargeReason` | string |  | max len 300, nullable |
| `tax_exemption_no` | `taxExemptionNo` | string |  | max len 60, nullable |
| `tax_exemption_expiry_date` | `taxExemptionExpiryDate` | date |  | nullable |

**`lines` (array of objects)** (`CreditNoteDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `account_no` | `accNo` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_export_country` | `taxExportCountry` | string |  | max len 50, nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `unit_cost` | `unitCost` | decimal |  |  |
| `goods_return` | `goodsReturn` | bool |  |  |
| `your_po_no` | `yourPONo` | string |  | max len 50, nullable |
| `your_po_date` | `yourPODate` | date |  | nullable |
| `dept_no` | `deptNo` | string |  | nullable |
| `classification_code` | `classificationCode` | string |  | max len 30, nullable |
| `unit_type` | `unitType` | string |  | max len 30, nullable |
| `origin_country` | `originCountry` | string |  | max len 3, nullable |

**`auto_fill`** (`CreditNoteInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | bool |  |  |
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |
| `unit_cost` | `unitCost` | bool |  |  |

### B.4 Purchase order (`order`)

API model: `PurchaseOrderInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`PurchaseOrderMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `supplier_code` | `creditorCode` | string | Y | min len 1 |
| `supplier_name` | `creditorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `deliver_address` | `deliverAddress` | string |  | max len 200, nullable |
| `deliver_contact` | `deliverContact` | string |  | max len 40, nullable |
| `deliver_phone1` | `deliverPhone1` | string |  | max len 25, nullable |
| `deliver_fax1` | `deliverFax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `purchase_location` | `purchaseLocation` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |

**`lines` (array of objects)** (`PurchaseOrderDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `dept_no` | `deptNo` | string |  | nullable |
| `unit_type` | `unitType` | string |  | max len 30, nullable |

**`auto_fill`** (`PurchaseOrderInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `tax_code` | `taxCode` | bool |  |  |

### B.5 Purchase invoice (`invoice`)

API model: `PurchaseInvoiceInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`PurchaseInvoiceMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `org_doc_date` | `orgDocDate` | date |  | nullable |
| `tax_date` | `taxDate` | date |  | nullable |
| `supplier_code` | `creditorCode` | string | Y | min len 1 |
| `supplier_name` | `creditorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `purchase_location` | `purchaseLocation` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |
| `supplier_invoice_no` | `supplierInvoiceNo` | string |  | max len 50, nullable |

**`lines` (array of objects)** (`PurchaseInvoiceDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `account_no` | `accNo` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `cn_amt` | `cnAmt` | decimal |  |  |
| `our_po_no` | `ourPONo` | string |  | max len 50, nullable |
| `our_po_date` | `ourPODate` | date |  | nullable |
| `dept_no` | `deptNo` | string |  | nullable |
| `unit_type` | `unitType` | string |  | max len 30, nullable |

**`auto_fill`** (`PurchaseInvoiceInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | bool |  |  |
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |

### B.6 Purchase return (`return`)

API model: `PurchaseReturnInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`PurchaseReturnMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `org_doc_date` | `orgDocDate` | date |  | nullable |
| `tax_date` | `taxDate` | date |  | nullable |
| `supplier_code` | `creditorCode` | string | Y | min len 1 |
| `supplier_name` | `creditorName` | string | Y | max len 100 |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `email` | `email` | string |  | max len 255, nullable |
| `email_cc` | `emailCC` | string |  | max len 255, nullable |
| `email_bcc` | `emailBCC` | string |  | max len 255, nullable |
| `address` | `address` | string |  | max len 200, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `purchase_location` | `purchaseLocation` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `is_round_adj` | `isRoundAdj` | bool |  |  |
| `reason` | `reason` | string |  | max len 80, nullable |
| `supplier_invoice_no` | `supplierInvoiceNo` | string |  | max len 50, nullable |
| `supplier_cn_no` | `supplierCNNo` | string |  | max len 50, nullable |

**`lines` (array of objects)** (`PurchaseReturnDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string |  | nullable |
| `product_variant` | `productVariant` | string |  | nullable |
| `account_no` | `accNo` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit` | `unit` | string |  | max len 8, nullable |
| `unit_price` | `unitPrice` | decimal |  |  |
| `discount` | `discount` | string |  | max len 20, nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `goods_return` | `goodsReturn` | bool |  |  |
| `our_po_no` | `ourPONo` | string |  | max len 50, nullable |
| `our_po_date` | `ourPODate` | date |  | nullable |
| `dept_no` | `deptNo` | string |  | nullable |
| `unit_type` | `unitType` | string |  | max len 30, nullable |

**`auto_fill`** (`PurchaseReturnInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | bool |  |  |
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |

### B.7 Payment / receipt voucher

API model: `CashBookEntryInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `payment_details` | `paymentDetails` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`CashBookEntryMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no2` | `docNo2` | string |  | max len 25, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_type` | `docType` | string | Y | max len 2 |
| `doc_date` | `docDate` | date |  |  |
| `tax_date` | `taxDate` | date |  | nullable |
| `currency_code` | `currencyCode` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `journal_type` | `journalType` | string | Y | min len 1 |
| `deal_with` | `dealWith` | string |  | max len 100, nullable |
| `description` | `description` | string |  | max len 80, nullable |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `note` | `note` | string |  | nullable |

**`lines` (array of objects)** (`CashBookEntryDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | string |  | nullable |
| `to_account_rate` | `toAccountRate` | decimal |  |  |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `amount` | `amount` | decimal |  |  |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  |  |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  |  |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_export_country` | `taxExportCountry` | string |  | max len 50, nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `tax_br_no` | `taxBRNo` | string |  | max len 25, nullable |
| `tax_b_name` | `taxBName` | string |  | max len 100, nullable |
| `tax_ref_no` | `taxRefNo` | string |  | max len 30, nullable |
| `tax_register_no` | `taxRegisterNo` | string |  | max len 20, nullable |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `tax_bill_date` | `taxBillDate` | date |  | nullable |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `dept_no` | `deptNo` | string |  | nullable |

**`payment_details` (array of objects)** (`CashBookEntryPaymentDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `payment_method` | `paymentMethod` | string | Y | min len 1 |
| `payment_by` | `paymentBy` | string |  | max len 20, nullable |
| `cheque_no` | `chequeNo` | string |  | max len 20, nullable |
| `float_day` | `floatDay` | int |  |  |
| `bank_charge` | `bankCharge` | decimal |  |  |
| `to_bank_rate` | `toBankRate` | decimal |  |  |
| `payment_amt` | `paymentAmt` | decimal |  |  |
| `bank_charge_tax_code` | `bankChargeTaxCode` | string |  | nullable |
| `bank_charge_tax_rate` | `bankChargeTaxRate` | decimal |  | nullable |
| `bank_charge_tax` | `bankChargeTax` | decimal |  |  |
| `bank_charge_tax_ref_no` | `bankChargeTaxRefNo` | string |  | max len 30, nullable |

**`auto_fill`** (`CashBookEntryInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |

### B.8 Journal entry

API model: `JournalEntryInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`JournalEntryMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no2` | `docNo2` | string |  | max len 25, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `tax_date` | `taxDate` | date |  | nullable |
| `currency_code` | `currencyCode` | string | Y | min len 1 |
| `currency_rate` | `currencyRate` | decimal |  |  |
| `to_tax_currency_rate` | `toTaxCurrencyRate` | decimal |  |  |
| `journal_type` | `journalType` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 80, nullable |
| `note` | `note` | string |  | nullable |

**`lines` (array of objects)** (`JournalEntryDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | string | Y | min len 1 |
| `to_account_rate` | `toAccountRate` | decimal |  |  |
| `ref` | `ref` | string |  | max len 20, nullable |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `dr` | `dr` | decimal |  | nullable |
| `cr` | `cr` | decimal |  | nullable |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_adjustment` | `taxAdjustment` | decimal |  | nullable |
| `local_tax_adjustment` | `localTaxAdjustment` | decimal |  | nullable |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `tax_export_country` | `taxExportCountry` | string |  | max len 50, nullable |
| `tax_permit_no` | `taxPermitNo` | string |  | max len 20, nullable |
| `tax_br_no` | `taxBRNo` | string |  | max len 25, nullable |
| `tax_ref_no` | `taxRefNo` | string |  | max len 30, nullable |
| `tax_register_no` | `taxRegisterNo` | string |  | max len 20, nullable |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `tax_bill_date` | `taxBillDate` | date |  | nullable |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `name` | `name` | string |  | max len 100, nullable |
| `inclusive_tax` | `inclusiveTax` | bool |  |  |
| `dept_no` | `deptNo` | string |  | nullable |

**`auto_fill`** (`JournalEntryInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `tax_code` | `taxCode` | bool |  |  |
| `tariff_code` | `tariffCode` | bool |  |  |

### B.9 Knock-off (settlement) entry

API model: `KnockOffEntryInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |

**`header`** (`KnockOffEntryMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `account_no` | `accNo` | string | Y | min len 1 |
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `dept_no` | `deptNo` | string |  | nullable |

**`lines` (array of objects)** (`KnockOffEntryDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string | Y | min len 1 |
| `doc_type` | `docType` | string | Y | max len 2 |
| `knock_off_amount` | `knockOffAmount` | decimal |  |  |

### B.10 Void request (all cancel tools)

API model: `VoidDocumentInputModel`

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `void_reason` | `voidReason` | string | Y | max len 300 |

### B.11 Status updates

API model: `QuotationUpdateStatusInputModel`

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `document_status` | `documentStatus` | int |  |  |
| `lost_reason` | `lostReason` | string |  | max len 100, nullable |

(Purchase order status, `PurchaseOrderUpdateStatusInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `document_status` | `documentStatus` | int |  |  |

### B.12 Stock adjustment

API model: `StockAdjustmentInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`StockAdjustmentMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 100, nullable |
| `note` | `note` | string |  | nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |

**`lines` (array of objects)** (`StockAdjustmentDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `stock_code` | `stockCode` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit_cost` | `unitCost` | decimal |  |  |
| `location` | `location` | string | Y | min len 1 |
| `dept_no` | `deptNo` | string |  | nullable |

**`auto_fill`** (`StockAdjustmentInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `unit_cost` | `unitCost` | bool |  |  |

### B.13 Stock transfer

API model: `StockTransferInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `header` | `master` | object | Y |
| `lines` | `details` | [object] | Y |
| `auto_fill` | `autoFillOption` | object |  |

**`header`** (`StockTransferMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `doc_no` | `docNo` | string |  | max len 50, nullable |
| `doc_no_format_name` | `docNoFormatName` | string |  | nullable |
| `doc_date` | `docDate` | date |  |  |
| `from_location` | `fromLocation` | string | Y | min len 1 |
| `to_location` | `toLocation` | string | Y | min len 1 |
| `ref` | `ref` | string |  | max len 40, nullable |
| `description` | `description` | string |  | max len 100, nullable |
| `note` | `note` | string |  | nullable |
| `reason` | `reason` | string |  | max len 80, nullable |
| `authorised_by` | `authorisedBy` | string |  | max len 30, nullable |
| `remark1` | `remark1` | string |  | max len 40, nullable |
| `remark2` | `remark2` | string |  | max len 40, nullable |
| `remark3` | `remark3` | string |  | max len 40, nullable |
| `remark4` | `remark4` | string |  | max len 40, nullable |

**`lines` (array of objects)** (`StockTransferDetailInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `stock_code` | `stockCode` | string | Y | min len 1 |
| `description` | `description` | string |  | max len 100, nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |
| `unit_cost` | `unitCost` | decimal |  |  |
| `dept_no` | `deptNo` | string |  | nullable |

**`auto_fill`** (`StockTransferInputAutoFillOption`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `unit_cost` | `unitCost` | bool |  |  |

### B.14 Customer (`DebtorModel`)

API model: `DebtorModel`

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `code` | `accNo` | string |  | max len 12, nullable |
| `parent_code` | `parentAccNo` | string |  | nullable |
| `company_name` | `companyName` | string | Y | max len 100 |
| `desc2` | `desc2` | string |  | max len 100, nullable |
| `register_no` | `registerNo` | string |  | max len 25, nullable |
| `is_active` | `isActive` | bool |  |  |
| `address` | `address` | string |  | max len 200, nullable |
| `post_code` | `postCode` | string |  | max len 10, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `phone2` | `phone2` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `fax2` | `fax2` | string |  | max len 25, nullable |
| `deliver_address` | `deliverAddress` | string |  | max len 200, nullable |
| `deliver_post_code` | `deliverPostCode` | string |  | max len 10, nullable |
| `area_code` | `areaCode` | string |  | nullable |
| `email_address` | `emailAddress` | string |  | max len 255, nullable |
| `web_url` | `webURL` | string |  | max len 80, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `nature_of_business` | `natureOfBusiness` | string |  | max len 40, nullable |
| `sales_agent` | `salesAgent` | string |  | nullable |
| `currency_code` | `currencyCode` | string | Y | min len 1 |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_register_no` | `taxRegisterNo` | string |  | max len 20, nullable |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `tax_exemption_no` | `taxExemptionNo` | string |  | max len 60, nullable |
| `tax_exemption_expiry_date` | `taxExemptionExpiryDate` | date |  | nullable |
| `credit_control_type` | `creditControlType` | int |  |  |
| `credit_limit` | `creditLimit` | decimal |  |  |
| `suspend_reason` | `suspendReason` | string |  | max len 255, nullable |
| `note` | `note` | string |  | nullable |
| `skip_submit_e_invoice` | `skipSubmitEInvoice` | bool |  |  |

### B.15 Supplier (`CreditorModel`)

API model: `CreditorModel`

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `code` | `accNo` | string |  | max len 12, nullable |
| `parent_code` | `parentAccNo` | string |  | nullable |
| `company_name` | `companyName` | string | Y | max len 100 |
| `desc2` | `desc2` | string |  | max len 100, nullable |
| `register_no` | `registerNo` | string |  | max len 25, nullable |
| `is_active` | `isActive` | bool |  |  |
| `address` | `address` | string |  | max len 200, nullable |
| `post_code` | `postCode` | string |  | max len 10, nullable |
| `phone1` | `phone1` | string |  | max len 25, nullable |
| `phone2` | `phone2` | string |  | max len 25, nullable |
| `fax1` | `fax1` | string |  | max len 25, nullable |
| `fax2` | `fax2` | string |  | max len 25, nullable |
| `area_code` | `areaCode` | string |  | nullable |
| `email_address` | `emailAddress` | string |  | max len 255, nullable |
| `web_url` | `webURL` | string |  | max len 80, nullable |
| `attention` | `attention` | string |  | max len 40, nullable |
| `nature_of_business` | `natureOfBusiness` | string |  | max len 40, nullable |
| `currency_code` | `currencyCode` | string | Y | min len 1 |
| `credit_term` | `creditTerm` | string | Y | min len 1 |
| `tax_code` | `taxCode` | string |  | nullable |
| `tax_register_no` | `taxRegisterNo` | string |  | max len 20, nullable |
| `tax_entity` | `taxEntity` | string |  | max len 100, nullable |
| `note` | `note` | string |  | nullable |

### B.16 Product

API model: `ProductInputModel`. Tool arguments:

| Tool field | API field | Type | Req |
|---|---|---|---|
| `product` | `product` | object | Y |
| `product_variant1_options` | `productVariant1Options` | [object] |  |
| `product_variant2_options` | `productVariant2Options` | [object] |  |
| `product_variants` | `productVariants` | [object] |  |
| `product_multi_packs` | `productMultiPacks` | [object] |  |
| `bundle_products` | `bundleProducts` | [object] |  |

**`product`** (`ProductMasterInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_code` | `productCode` | string | Y | max len 30 |
| `product_name` | `productName` | string | Y | max len 100 |
| `product_name2` | `productName2` | string |  | max len 100, nullable |
| `product_type` | `productType` | string | Y | max len 1 |
| `unit` | `unit` | string |  | max len 8, nullable |
| `price` | `price` | decimal |  |  |
| `min_price` | `minPrice` | decimal |  |  |
| `cost` | `cost` | decimal |  |  |
| `product_category_name` | `productCategoryName` | string |  | nullable |
| `posting_group` | `postingGroup` | string |  | nullable |
| `supply_tax_code` | `supplyTaxCode` | string |  | nullable |
| `purchase_tax_code` | `purchaseTaxCode` | string |  | nullable |
| `tariff_code` | `tariffCode` | string |  | nullable |
| `status` | `status` | string | Y | max len 1 |
| `image` | `image` | string |  | nullable |
| `further_description` | `furtherDescription` | string |  | nullable |
| `note` | `note` | string |  | nullable |
| `supplier` | `supplier` | string |  | nullable |
| `variant1_name` | `variant1Name` | string |  | max len 20, nullable |
| `variant2_name` | `variant2Name` | string |  | max len 20, nullable |
| `bar_code` | `barCode` | string |  | max len 30, nullable |
| `classification_code` | `classificationCode` | string |  | max len 5, nullable |
| `unit_type` | `unitType` | string |  | max len 5, nullable |
| `cannot_consolidate_invoice` | `cannotConsolidateInvoice` | bool |  |  |

**`product_variant1_options` (array of objects)** (`ProductVariantOptionInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `variant_option` | `variantOption` | string | Y | max len 20 |
| `image` | `image` | string |  | nullable |

**`product_variant2_options` (array of objects)** (`ProductVariantOptionInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `variant_option` | `variantOption` | string | Y | max len 20 |
| `image` | `image` | string |  | nullable |

**`product_variants` (array of objects)** (`ProductVariantInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_variant1_option_name` | `productVariant1OptionName` | string |  | nullable |
| `product_variant2_option_name` | `productVariant2OptionName` | string |  | nullable |
| `price` | `price` | decimal |  |  |
| `min_price` | `minPrice` | decimal |  |  |
| `stock_code` | `stockCode` | string |  | max len 100, nullable |
| `bar_code` | `barCode` | string |  | max len 30, nullable |
| `image` | `image` | string |  | nullable |

**`product_multi_packs` (array of objects)** (`ProductMultiPackInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `product_variant1_option_name` | `productVariant1OptionName` | string |  | nullable |
| `product_variant2_option_name` | `productVariant2OptionName` | string |  | nullable |
| `multi_pack` | `multiPack` | string |  | max len 8, nullable |
| `multi_pack_rate` | `multiPackRate` | decimal |  |  |
| `price` | `price` | decimal |  |  |
| `min_price` | `minPrice` | decimal |  |  |
| `bar_code` | `barCode` | string |  | max len 30, nullable |
| `unit_type` | `unitType` | string |  | max len 5, nullable |

**`bundle_products` (array of objects)** (`ProductBundleInputModel`)

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `bundle_product_code` | `bundleProductCode` | string |  | nullable |
| `bundle_product_variant` | `bundleProductVariant` | string |  | nullable |
| `qty` | `qty` | decimal |  |  |

### B.17 Tax entity

API model: `TaxEntityInputModel`

| Tool field | API field | Type | Req | Constraints |
|---|---|---|---|---|
| `tin` | `tin` | string |  | max len 20, nullable |
| `tax_branch_id` | `taxBranchId` | string |  | max len 10, nullable |
| `classification` | `classification` | string |  | max len 1, nullable |
| `identity_type` | `identityType` | string |  | max len 8, nullable |
| `identity_no` | `identityNo` | string |  | max len 30, nullable |
| `business_registration_number` | `businessRegistrationNumber` | string |  | max len 20, nullable |
| `sst_registration_number` | `sstRegistrationNumber` | string |  | max len 17, nullable |
| `tourism_tax_registration_number` | `tourismTaxRegistrationNumber` | string |  | max len 17, nullable |
| `msic_code` | `msicCode` | string |  | max len 5, nullable |
| `business_activity_description` | `businessActivityDescription` | string |  | max len 300, nullable |
| `name` | `name` | string | Y | max len 100 |
| `address` | `address` | string |  | max len 200, nullable |
| `post_code` | `postCode` | string |  | max len 10, nullable |
| `city` | `city` | string |  | max len 50, nullable |
| `phone` | `phone` | string |  | max len 25, nullable |
| `email_address` | `emailAddress` | string |  | max len 255, nullable |
| `country_code` | `countryCode` | string |  | max len 3, nullable |
| `state_code` | `stateCode` | string |  | max len 50, nullable |
| `tax_category` | `taxCategory` | string |  | max len 1, nullable |
| `tax_classification` | `taxClassification` | string |  | max len 1, nullable |


---

# Appendix C. Output models (extracted from the Swagger)

List endpoints wrap rows as `{ data: [row], totalCount }`. Field names are shown in `snake_case`. Types ending in `Model` are nested objects.

- `Account`: account_no:string, parent_acc_no:string, description:string, desc2:string, acc_type:string, special_acc_type:string, currency_code:string, msic_code:string, tax_code:string, tariff_code:string

- `AreaListing`: area_code:string, parent_area_code:string, description:string, desc2:string

- `CashBookEntryDetail`: doc_key:int, dtl_key:int, seq:int, account_no:string, to_account_rate:decimal, description:string, further_description:string, amount:decimal, local_amount:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_export_country:string, tax_permit_no:string, tax_br_no:string, tax_b_name:string, tax_ref_no:string, tax_register_no:string, tax_entity:string, tax_bill_date:datetime, amount_ex_tax:decimal, local_amount_ex_tax:decimal, tax:decimal, local_tax:decimal, amount_with_tax:decimal, local_amount_with_tax:decimal, tax_currency_tax:decimal, tax_currency_amount_ex_tax:decimal, sales_agent:string, inclusive_tax:bool, dept_no:string

- `CashBookEntryMaster`: doc_key:int, doc_no:string, doc_no2:string, doc_date:datetime, tax_date:datetime, doc_type:string, currency_code:string, currency_rate:decimal, journal_type:string, deal_with:string, tax_entity:string, description:string, note:string, cancelled:bool, void_reason:string, total_payment:decimal, local_total_payment:decimal, total:decimal, local_total:decimal, total_ex_tax:decimal, local_total_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, net_total:decimal, local_net_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string

- `CashBookEntryPaymentDetail`: doc_key:int, dtl_key:int, seq:int, payment_method:string, payment_by:string, cheque_no:string, float_day:int, bank_charge:decimal, payment_amt:decimal, local_payment_amt:decimal, bank_charge_tax_code:string, bank_charge_tax_rate:decimal, bank_charge_tax:decimal, bank_charge_tax_ref_no:string, to_bank_rate:decimal

- `CashBookEntry`: master:CashBookEntryMaster, details:[CashBookEntryDetail], payment_details:[CashBookEntryPaymentDetail]

- `CompanyProfile`: company_name:string, register_no:string, address:string, post_code:string, deliver_address:string, deliver_post_code:string, deliver_phone1:string, deliver_fax1:string, deliver_contact:string, attention:string, contact:string, phone1:string, phone2:string, fax1:string, fax2:string, nature_of_business:string, email_address:string, logo:string, logo_small:string, report_header:string, remark:string, remark_color:string, tax_register_no:string, sales_tax_register_no:string, service_tax_register_no:string, home_currency:string

- `CreditNoteDetail`: doc_key:int, dtl_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, account_no:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, discount:string, discount_amt:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_export_country:string, tax_permit_no:string, unit_cost:decimal, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, goods_return:bool, your_po_no:string, your_po_date:datetime, dept_no:string, classification_code:string, unit_type:string, origin_country:string, bundle_products:[CreditNoteProductBundleDetail]

- `CreditNoteMaster`: doc_key:int, doc_no:string, doc_date:datetime, tax_date:datetime, customer_code:string, customer_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, deliver_address:string, deliver_contact:string, deliver_phone1:string, deliver_fax1:string, ref:string, description:string, note:string, credit_term:string, sales_agent:string, sales_location:string, remark1:string, remark2:string, remark3:string, remark4:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, total_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, total:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, our_invoice_no:string, reason:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, reference_number_of_customs_form_no1_and9:string, incoterms:string, free_trade_agreement_information:string, authorisation_number_for_certified_exporter:string, reference_number_of_customs_form_no2:string, shipping_recipient_tax_entity:string, freight_allowance_charge:decimal, freight_allowance_charge_reason:string, submit_e_invoice:bool, submit_consolidated_e_invoice:bool, e_invoice_svdp:bool, e_invoice_issue_date_time:datetime, e_invoice_status:string, e_invoice_aip_submission_date_time:datetime, e_invoice_uuid:string, e_invoice_validated_date_time:datetime, e_invoice_validation_link:string, e_invoice_error:string, e_invoice_cancel_date_time:datetime, tax_exemption_no:string, tax_exemption_expiry_date:datetime, submit_sge_invoice:bool, submit_sg_peppol:bool

- `CreditNoteProductBundleDetail`: doc_key:int, dtl_key:int, product_bundle_dtl_key:int, bundle_product_id:int, bundle_product_code:string, bundle_product_variant_id:int, bundle_product_variant1_option:string, bundle_product_variant2_option:string, qty:decimal, price:decimal, unit_cost:decimal, seq:int

- `CreditNote`: master:CreditNoteMaster, details:[CreditNoteDetail]

- `CreditorModel`: account_no:string, parent_acc_no:string, company_name:string, desc2:string, register_no:string, is_active:bool, address:string, post_code:string, phone1:string, phone2:string, fax1:string, fax2:string, area_code:string, email_address:string, web_url:string, attention:string, nature_of_business:string, currency_code:string, credit_term:string, tax_code:string, tax_register_no:string, tax_entity:string, note:string

- `DebtorModel`: account_no:string, parent_acc_no:string, company_name:string, desc2:string, register_no:string, is_active:bool, address:string, post_code:string, phone1:string, phone2:string, fax1:string, fax2:string, deliver_address:string, deliver_post_code:string, area_code:string, email_address:string, web_url:string, attention:string, nature_of_business:string, sales_agent:string, currency_code:string, credit_term:string, tax_code:string, tax_register_no:string, tax_entity:string, tax_exemption_no:string, tax_exemption_expiry_date:datetime, credit_control_type:int, credit_limit:decimal, suspend_reason:string, note:string, skip_submit_e_invoice:bool

- `DepartmentListing`: dept_no:string, parent_dept_no:string, description:string, desc2:string, is_active:bool

- `DocNoFormatListing`: name:string, doc_type:string, next_number:int, max_number:int, format:string, sample:string, one_month_one_set:bool, is_default:bool

- `DocumentKnockOffInfoDetail`: knock_off_key:int, knock_off_amount:decimal, local_knock_off_amount:decimal, source_doc_no:string, source_doc_key:int, source_dtl_key:int, source_doc_type:string

- `DocumentKnockOffInfo`: knock_off_key:int, knock_off_doc_no:string, knock_off_date:datetime, knock_off_amount:decimal, local_knock_off_amount:decimal, debit_details:[DocumentKnockOffInfoDetail], credit_details:[DocumentKnockOffInfoDetail]

- `InvoiceDetail`: doc_key:int, dtl_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, account_no:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, discount:string, discount_amt:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_export_country:string, tax_permit_no:string, local_total_cost:decimal, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, your_po_no:string, your_po_date:datetime, dept_no:string, classification_code:string, unit_type:string, origin_country:string, bundle_products:[InvoiceProductBundleDetail]

- `InvoiceMaster`: doc_key:int, doc_no:string, doc_date:datetime, tax_date:datetime, due_date:datetime, customer_code:string, customer_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, deliver_address:string, deliver_contact:string, deliver_phone1:string, deliver_fax1:string, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, credit_term:string, sales_agent:string, sales_location:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, total_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, total:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, payment_method:string, payment_amt:decimal, payment_ref:string, to_bank_rate:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, reference_number_of_customs_form_no1_and9:string, incoterms:string, free_trade_agreement_information:string, authorisation_number_for_certified_exporter:string, reference_number_of_customs_form_no2:string, shipping_recipient_tax_entity:string, freight_allowance_charge:decimal, freight_allowance_charge_reason:string, submit_e_invoice:bool, submit_consolidated_e_invoice:bool, e_invoice_svdp:bool, e_invoice_issue_date_time:datetime, e_invoice_status:string, e_invoice_aip_submission_date_time:datetime, e_invoice_uuid:string, e_invoice_validated_date_time:datetime, e_invoice_validation_link:string, e_invoice_error:string, e_invoice_cancel_date_time:datetime, tax_exemption_no:string, tax_exemption_expiry_date:datetime, submit_sge_invoice:bool, submit_sg_peppol:bool, outstanding_amount:decimal

- `InvoiceProductBundleDetail`: doc_key:int, dtl_key:int, product_bundle_dtl_key:int, bundle_product_id:int, bundle_product_code:string, bundle_product_variant_id:int, bundle_product_variant1_option:string, bundle_product_variant2_option:string, qty:decimal, price:decimal, local_total_cost:decimal, seq:int

- `Invoice`: master:InvoiceMaster, details:[InvoiceDetail]

- `JournalEntryDetail`: doc_key:int, dtl_key:int, seq:int, account_no:string, to_account_rate:decimal, ref:string, description:string, further_description:string, dr:decimal, cr:decimal, local_dr:decimal, local_cr:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_export_country:string, tax_permit_no:string, tax_br_no:string, tax_b_name:string, tax_ref_no:string, tax_register_no:string, tax_entity:string, tax_bill_date:datetime, tax_dr:decimal, tax_cr:decimal, local_tax_dr:decimal, local_tax_cr:decimal, total_dr:decimal, total_cr:decimal, local_total_dr:decimal, local_total_cr:decimal, total_dr_ex_tax:decimal, total_cr_ex_tax:decimal, local_total_dr_ex_tax:decimal, local_total_cr_ex_tax:decimal, tax_currency_tax_dr:decimal, tax_currency_tax_cr:decimal, tax_currency_dr:decimal, tax_currency_cr:decimal, sales_agent:string, inclusive_tax:bool, name:string, dept_no:string

- `JournalEntryMaster`: doc_key:int, doc_no:string, doc_no2:string, doc_date:datetime, tax_date:datetime, currency_code:string, currency_rate:decimal, journal_type:string, description:string, note:string, cancelled:bool, void_reason:string, total_dr:decimal, total_cr:decimal, local_total_dr:decimal, local_total_cr:decimal, total_dr_ex_tax:decimal, total_cr_ex_tax:decimal, local_total_dr_ex_tax:decimal, local_total_cr_ex_tax:decimal, taxable_dr:decimal, taxable_cr:decimal, local_taxable_dr:decimal, local_taxable_cr:decimal, tax_dr:decimal, tax_cr:decimal, local_tax_dr:decimal, local_tax_cr:decimal, ex_tax_dr:decimal, ex_tax_cr:decimal, local_ex_tax_dr:decimal, local_ex_tax_cr:decimal, net_total_dr:decimal, net_total_cr:decimal, local_net_total_dr:decimal, local_net_total_cr:decimal, to_tax_currency_rate:decimal, tax_currency_tax_dr:decimal, tax_currency_tax_cr:decimal, tax_currency_taxable_dr:decimal, tax_currency_taxable_cr:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string

- `JournalEntry`: master:JournalEntryMaster, details:[JournalEntryDetail]

- `KnockOffEntryDetail`: knock_off_key:int, ko_trans_key:int, knock_off_amount:decimal, local_knock_off_amount:decimal, source_type:string, source_key:int, source_dtl_key:int, doc_no:string, doc_date:datetime, currency_code:string, currency_rate:decimal, amount:decimal, local_amount:decimal

- `KnockOffEntryMaster`: knock_off_key:int, account_no:string, company_name:string, currency_code:string, dept_no:string, doc_no:string, doc_date:datetime, total_dr:decimal, total_cr:decimal, local_total_dr:decimal, local_total_cr:decimal, gain_loss:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string

- `KnockOffEntry`: master:KnockOffEntryMaster, details:[KnockOffEntryDetail]

- `KnockOffTransaction`: ko_trans_key:int, source_type:string, source_key:int, source_dtl_key:int, doc_no:string, doc_date:datetime, account_no:string, currency_code:string, currency_rate:decimal, amount:decimal, local_amount:decimal, knock_off_amount:decimal, local_knock_off_amount:decimal

- `LocationListing`: location:string, description:string, desc2:string, address:string, post_code:string, phone1:string, phone2:string, fax1:string, fax2:string, contact:string, note:string, is_active:bool, area_code:string, is_default:bool

- `PaymentMethodListing`: payment_method:string, bank_account:string, bank_charge_account:string, bank_charge_percent:decimal, merge_bank_charge_trans:bool, special_acc_type:string, journal_type:string, accept_cheque_no:bool, payment_by:string, is_active:bool, min_bank_charge:decimal, bank_charge_tax_code:string, bank_charge_tax_br_no:string, bank_charge_tax_b_name:string, bank_charge_tax_register_no:string, tax_entity:string

- `ProductBalanceData`: product_code:string, quantity:[ProductBalanceQuantity]

- `ProductBalanceQuantity`: location:string, balance_qty:decimal, variant1_name:string, variant1_option:string, variant2_name:string, variant2_option:string

- `ProductBundle`: bundle_product_id:int, bundle_product_code:string, bundle_product_variant_id:int, bundle_product_variant1_option:string, bundle_product_variant2_option:string, qty:decimal, seq:int

- `ProductMaster`: product_id:int, product_code:string, product_name:string, product_name2:string, product_type:string, unit:string, price:decimal, min_price:decimal, cost:decimal, product_category_name:string, posting_group:string, supply_tax_code:string, purchase_tax_code:string, tariff_code:string, status:string, image:string, further_description:string, note:string, stock_code:string, supplier:string, variant1_name:string, variant2_name:string, bar_code:string, classification_code:string, unit_type:string, cannot_consolidate_invoice:bool

- `ProductMultiPack`: product_variant_id:int, product_variant1_option_name:string, product_variant2_option_name:string, multi_pack:string, multi_pack_rate:decimal, price:decimal, min_price:decimal, bar_code:string, unit_type:string

- `ProductVariantOption`: product_variant_option_id:int, variant_index:int, variant_option:string, image:string

- `ProductVariant`: product_variant_id:int, product_variant1_option_name:string, product_variant2_option_name:string, price:decimal, min_price:decimal, stock_code:string, bar_code:string, image:string

- `Product`: product:ProductMaster, product_variant1_options:[ProductVariantOption], product_variant2_options:[ProductVariantOption], product_variants:[ProductVariant], product_multi_packs:[ProductMultiPack], bundle_products:[ProductBundle]

- `PurchaseInvoiceDetail`: dtl_key:int, doc_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, account_no:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, discount:string, discount_amt:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_permit_no:string, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, cn_amt:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, our_po_no:string, our_po_date:datetime, dept_no:string, unit_type:string

- `PurchaseInvoiceMaster`: doc_key:int, doc_no:string, doc_date:datetime, org_doc_date:datetime, tax_date:datetime, due_date:datetime, supplier_code:string, supplier_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, credit_term:string, purchase_location:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, total_ex_tax:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, total:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, supplier_invoice_no:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, submit_sge_invoice:bool

- `PurchaseInvoice`: master:PurchaseInvoiceMaster, details:[PurchaseInvoiceDetail]

- `PurchaseOrderDetail`: doc_key:int, dtl_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, discount:string, discount_amt:decimal, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, dept_no:string, unit_type:string

- `PurchaseOrderMaster`: doc_key:int, doc_no:string, doc_date:datetime, supplier_code:string, supplier_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, deliver_address:string, deliver_contact:string, deliver_phone1:string, deliver_fax1:string, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, credit_term:string, purchase_location:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, document_status:int, total_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, total:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, submit_sge_invoice:bool

- `PurchaseOrder`: master:PurchaseOrderMaster, details:[PurchaseOrderDetail]

- `PurchaseReturnDetail`: doc_key:int, dtl_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, account_no:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, discount:string, discount_amt:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, tariff_code:string, tax_permit_no:string, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, goods_return:bool, our_po_no:string, our_po_date:datetime, dept_no:string, unit_type:string

- `PurchaseReturnMaster`: doc_key:int, doc_no:string, doc_date:datetime, org_doc_date:datetime, tax_date:datetime, supplier_code:string, supplier_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, credit_term:string, purchase_location:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, total_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, total:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, reason:string, supplier_invoice_no:string, supplier_cn_no:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, submit_sge_invoice:bool

- `PurchaseReturn`: master:PurchaseReturnMaster, details:[PurchaseReturnDetail]

- `QuotationDetail`: doc_key:int, dtl_key:int, seq:int, product_id:int, product_code:string, product_variant_id:int, product_variant1_option:string, product_variant2_option:string, description:string, further_description:string, qty:decimal, unit:string, unit_price:decimal, discount:string, discount_amt:decimal, tax_code:string, tax_rate:decimal, tax_adjustment:decimal, local_tax_adjustment:decimal, sub_total_ex_tax:decimal, local_sub_total_ex_tax:decimal, tax:decimal, local_tax:decimal, sub_total:decimal, local_sub_total:decimal, tax_currency_tax:decimal, tax_currency_sub_total_ex_tax:decimal, dept_no:string, bundle_products:[QuotationProductBundleDetail]

- `QuotationMaster`: doc_key:int, doc_no:string, doc_date:datetime, customer_code:string, customer_name:string, tax_entity:string, currency_code:string, currency_rate:decimal, email:string, email_cc:string, email_bcc:string, address:string, attention:string, phone1:string, fax1:string, deliver_address:string, deliver_contact:string, deliver_phone1:string, deliver_fax1:string, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, credit_term:string, sales_agent:string, sales_location:string, inclusive_tax:bool, is_round_adj:bool, cancelled:bool, void_reason:string, document_status:int, lost_reason:string, total_ex_tax:decimal, tax:decimal, local_tax:decimal, ex_tax:decimal, local_ex_tax:decimal, taxable_amt:decimal, local_taxable_amt:decimal, net_total:decimal, local_net_total:decimal, round_adj:decimal, total:decimal, final_total:decimal, to_tax_currency_rate:decimal, tax_currency_tax:decimal, tax_currency_taxable_amt:decimal, created_user_id:string, created_time_stamp:datetime, last_modified_user_id:string, last_modified:datetime, your_ref:string, validity:string, cc:string, delivery_term:string, payment_term:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string, tax_exemption_no:string, tax_exemption_expiry_date:datetime

- `QuotationProductBundleDetail`: doc_key:int, dtl_key:int, product_bundle_dtl_key:int, bundle_product_id:int, bundle_product_code:string, bundle_product_variant_id:int, bundle_product_variant1_option:string, bundle_product_variant2_option:string, qty:decimal, price:decimal, seq:int

- `Quotation`: master:QuotationMaster, details:[QuotationDetail]

- `SalesAgentListing`: sales_agent:string, description:string, desc2:string, is_active:bool, signature:string

- `StockAdjustmentDetail`: doc_key:int, dtl_key:int, seq:int, stock_code:string, description:string, further_description:string, qty:decimal, unit_cost:decimal, location:string, sub_total:decimal, dept_no:string

- `StockAdjustmentMaster`: doc_key:int, doc_no:string, doc_date:datetime, ref:string, description:string, note:string, remark1:string, remark2:string, remark3:string, remark4:string, cancelled:bool, void_reason:string, total:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string

- `StockAdjustment`: master:StockAdjustmentMaster, details:[StockAdjustmentDetail]

- `StockTransferDetail`: doc_key:int, dtl_key:int, in_dtl_key:int, seq:int, stock_code:string, description:string, further_description:string, qty:decimal, unit_cost:decimal, sub_total:decimal, dept_no:string

- `StockTransferMaster`: doc_key:int, doc_no:string, doc_date:datetime, from_location:string, to_location:string, ref:string, description:string, note:string, reason:string, authorised_by:string, remark1:string, remark2:string, remark3:string, remark4:string, cancelled:bool, void_reason:string, total:decimal, created_time_stamp:datetime, created_user_id:string, last_modified:datetime, last_modified_user_id:string, status:string, approver_id:string, approved_time_stamp:datetime, reject_reason:string

- `StockTransfer`: master:StockTransferMaster, details:[StockTransferDetail]

- `TaxEntity`: tax_entity_id:int, tin:string, tax_branch_id:string, classification:string, identity_type:string, identity_no:string, business_registration_number:string, sst_registration_number:string, tourism_tax_registration_number:string, msic_code:string, business_activity_description:string, name:string, address:string, post_code:string, city:string, phone:string, email_address:string, country_code:string, state_code:string, tax_category:string, tax_classification:string

