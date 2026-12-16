# Review Request: AutoCount Cloud Accounting MCP Spec (V4)

Please review our **AutoCount Cloud Accounting MCP Specification** and suggest concrete improvements, gaps, or edge cases we may have missed.

## 1. Files to Review
1. **`AutoCount_MCP_SPEC_V4.html`** — The interactive 52-tool spec (29 Read, 18 Write, 5 Destructive), including Endpoints, Headers, and tool tables.
2. **`AutoCount_MCP_Tool_Spec_V3.md`** — The detailed companion spec with full Swagger field-level schemas (Appendix B & C), safety contract, and coverage matrix.
3. **`autocountswagger.json`** — The source AutoCount Cloud Integration API OpenAPI file (115 operations).

## 2. Decisions Already Locked In
- **Naming:** `section_verb_object` across 7 sections (`setup_`, `contact_`, `stock_`, `sales_`, `purchase_`, `payment_`, `ledger_`).
- **No Deletes:** All 10 `DELETE` endpoints (4 master-data + 6 document) are intentionally excluded; only the 5 `*_cancel_*` (void) tools are exposed as `Destructive`.
- **Listings:** Only `POST .../listing` is exposed for documents (the 11 `GET .../listing` date-only endpoints are omitted).
- **Auth:** Client → MCP Server uses `Authorization: Bearer <mcp_api_key>` + `x-company-id`. MCP Server → AutoCount Cloud uses `Key-ID`, `API-Key`, and `/{accountBookId}/...` stored server-side.
- **Unverified Enums:** Because `autocountswagger.json` has 0 `enum` definitions, `documentStatus`, `docType` (vouchers/settlements), `journalType`, `productType`, and `status` are marked `(unverified)` pending sandbox testing.

## 3. What We Want You to Check
1. **Tool Grouping & LLM Ergonomics:**
   - With 52 tools, are any merged tools (e.g. `sales_create_document` handling `quotation`, `invoice`, and `credit_note`) too overloaded for an LLM, or is the current grouping optimal?
   - Are any tool names, descriptions, or parameter names ambiguous?
2. **Parameter & Output Accuracy:**
   - Do the **Parameters** and **Output** columns in `AutoCount_MCP_SPEC_V4.html` accurately reflect `autocountswagger.json`?
   - Are there any important required fields or constraints missing from the summary?
3. **Accounting & Safety Gaps:**
   - Are there any accounting workflow gaps (e.g., handling `POST` `201` with no body, `PUT` read-modify-write, or debit-note alternatives)?
   - Any security, tenancy, or rate-limit (100 req/min) risks we should tighten before building?

## 4. Output Format Requested
Please group your feedback into:
- **Must-Fix Bugs / Mismatches** (against `autocountswagger.json`)
- **High-Value Improvements** (ergonomics, safety, clarity)
- **Nice-to-Have / Phase 2+ Ideas**
