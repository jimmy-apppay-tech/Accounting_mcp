# AutoCount MCP Design Review

Reviewed: `AutoCount_MCP_SPEC_V4.md`, `AutoCount_MCP_Tool_Spec_V3.md`, `autocountswagger.json` (invoice schemas only). Result: `AutoCount_MCP_SPEC_V5.md`.
Nothing here was tested against a live API. V3 states that no authenticated calls have been made.

## 1. Score: 7.5 / 10 (paper design)

| Area | Score | Why |
|---|---|---|
| Safety design (writes, voids, tokens) | 9 | V3 §16: re-read before write, `UNKNOWN` outcome state, payload-bound single-use tokens, audit trail |
| Human control (V5) | 8.5 | Human approves every write; human submits e-invoices. Approval channel not yet built |
| API fit | 8 | Tools map to the Swagger; unknowns listed honestly. Some fields still unverified |
| Multi-tenant readiness | 7 | Isolation rules sound; commercial pieces missing (PDPA, liability, support, key rotation, per-client tiers) |
| Reports | 6.5 | `report_financial` dropped; ageing and summaries need validation |
| Compliance (e-invoice, audit) | 7 | Decision sound; enforcement only written down; void rules open |
| Operations | 6 | No monitoring, sandbox plan or support model; cache freshness unmeasured |
| Evidence | 3 | No sandbox calls, nothing measured |

Evidence is the limiting factor. The design cannot score above about 8 until it runs against a sandbox account book.

## 2. Key findings

### E-invoice
- The Swagger has no e-invoice endpoint. Submission is a flag on the invoice input model: `submitEInvoice`, `submitConsolidatedEInvoice`, `submitSGEInvoice`, `submitSGPeppol`.
- So any create or edit tool could submit if it passes those flags through. Removing `einvoice_submit` alone is not enough: the server must strip or force-false the flags on every create and edit.
- Status fields are readable: `eInvoiceStatus`, `eInvoiceUuid`, `eInvoiceError`, `eInvoiceValidatedDateTime`, `eInvoiceCancelDateTime`, `eInvoiceValidationLink`. Line `classificationCode` exists.
- Only invoice schemas were checked. Credit note field names are unverified.
- LHDN cancellation is limited to 72 hours after validation; after that a credit note is needed.

### Reports
- `report_financial` rebuilt a trial balance from document and journal listings. It would lack opening balances, system postings and period-end entries, so it could look exact and be wrong. Dropped.
- Ageing needs a defined basis (invoice or due date) and handling of unapplied receipts, credit notes and foreign currency.
- Sales and purchase summaries sum documents directly, but still need validation against AutoCount's own reports.

### Writes and safety
- V3 already covers concurrency, idempotency, unknown outcomes, prompt-injection handling, tenancy and rate limits (100 requests/minute, quota scope unknown).
- Still open: void rules for settled, e-invoiced and closed-period documents; tax code lookup; document number gaps.

### Multi-client sale
- One key per client company, bound server-side; do not trust `x-company-id` alone.
- Encrypted per-tenant credentials, caches and logs; per-tenant Read/Write/Destructive switches; key rotation and expiry; write-volume limits.
- Contract items: PDPA data processing, liability for postings, support ownership, log retention (7 years suggested).

## 3. Decisions made

| Decision | Outcome |
|---|---|
| Human approves every write | Yes; approval outside the chat; token bound to payload |
| e-Invoice | Model creates and checks; human submits in AutoCount |
| `einvoice_submit` | Removed |
| New read-only tools | `einvoice_check_readiness`, `einvoice_find_pending` (in scope) |
| `report_financial` | Dropped |
| Delete tools | Out of scope; only void tools are Destructive |
| `saveApprove` | Hidden until behaviour verified |
| V3 vs V5 | V3 authoritative unless V5 states a deliberate change |

Tool counts in V5: 58 total (35 Read, 18 Write, 5 Destructive), based on my tally of the V4 tables.

## 4. Conflicts found between V3 and V4
- V3 hid all e-invoice fields; V4 added `einvoice_submit`.
- V3 had `*_delete_document` tools and a release-phase column; V4 dropped both.
- Report tool names differ (`report_get_*` in V3).

## 5. Open items
1. Verify credit note submit-flag names in the Swagger.
2. Resolve the unverified fields: `document_status` ints, `docType` (payment), `journalType`.
3. Confirm AutoCount's e-invoice auto-submit option is off for the account book used.
4. Define void rules for e-invoiced, settled and closed-period documents.
5. Add a tax code lookup tool.
6. Define ageing basis and validate all three summary reports.
7. Recount tool totals against the tables.

## 6. Path to 9 / 10
1. Run V3 §19.2 Phase 0–2 gates on a sandbox; close the §19.1 unknowns.
2. Build and test the server rule that forces submit flags false.
3. Validate ageing and summaries against AutoCount's own reports.
4. Build the human approval channel outside the chat.
5. Prepare contract and PDPA terms, a support model and monitoring.
