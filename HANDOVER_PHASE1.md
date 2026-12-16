# Handover: AutoCount Cloud Accounting MCP — Phase 1 Build

Use this file to continue from the completed specification phase into **Sandbox Verification & Phase 1 Implementation**.

---

## 1. Completed Specs in This Workspace
- **`AutoCount_MCP_SPEC_V5.md`** & **`AutoCount_MCP_SPEC_V5.html`** — Authoritative 58-tool catalogue (35 Read, 18 Write, 5 Destructive across 9 sections).
- **`AutoCount_MCP_Tool_Spec_V3.md`** — Detailed field-level schemas (Appendix B & C), safety contract (§16), architecture (§17), and unknowns (§19).
- **`AutoCount_MCP_Design_Review.md`** — Review checklist and open items.
- **`autocountswagger.json`** *(in `Downloads`)* — Source OpenAPI spec (115 operations).

---

## 2. Locked-In Decisions & Stack
- **Language / Framework:** Python (`FastMCP` + `httpx` + `pydantic`)
- **Transport:** Streamable HTTP (`/mcp/read`, `/health` for Phase 1; `/mcp/write` & `/mcp/destructive` in Phase 2)
- **Test Client:** **n8n** (`Telegram Trigger` → `AI Agent` → `MCP Client Tool` → `Telegram`)
- **Architecture:** Shared `section_verb_object` tool layer + provider adapter interface (`adapters/base.py` → `adapters/autocount_cloud.py`) so SQL Accounting, Xero, and Desktop bridges can plug in later.
- **Auth:**
  - Client → MCP Server: `Authorization: Bearer <mcp_api_key>` + `x-company-id`
  - MCP Server → AutoCount Cloud: `Key-ID` + `API-Key` headers and `/{accountBookId}/...` stored server-side (in `.env` for local testing, never exposed to the LLM).
- **Safety Rules:**
  - **No `DELETE` tools** (only `*_cancel_*` void tools in Destructive).
  - **No e-Invoice submission** (`einvoice_submit` removed; force `submitEInvoice`, `submitConsolidatedEInvoice`, `submitSGEInvoice`, `submitSGPeppol` to `false` on any future writes).
  - **Token efficiency:** `limit` default 20 (max 50), `fields[]` allowlisted projection, strip base64 fields (`logo`, `logoSmall`, `image`, `signature`), and return header summaries (without `lines[]`) on `find_*` listings by default.

---

## 3. Immediate Next Steps (In Order)
1. **Configure `.env`** (never commit): `AUTOCOUNT_KEY_ID`, `AUTOCOUNT_API_KEY`, `AUTOCOUNT_ACCOUNT_BOOK_ID`, `MCP_API_KEY`.
2. **Run Sandbox Probe (read-only):**
   - Test `GET /companyprofile` and `GET /docnoformat/listing`, `/paymentmethod/listing`, `/product/listing`, `/invoice/listing`.
   - Resolve `(unverified)` enums (`docType`, `journalType`, `productType`, `status`, `documentStatus`), actual page size, and date/timezone behavior.
3. **Scaffold & Run Phase 1 (`/mcp/read`):**
   - Implement the **15 Phase 1 Read-only MVP tools**:
     - `setup_view_company_profile`, `setup_find_lookup_data`, `setup_find_accounts`
     - `contact_find_customers`, `contact_view_customer`, `contact_find_suppliers`, `contact_view_supplier`
     - `stock_find_products`, `stock_view_product`, `stock_check_balance`
     - `sales_find_documents`, `sales_view_document`
     - `purchase_find_documents`, `purchase_view_document`
     - `ledger_find_outstanding_items`
4. **Connect n8n + Telegram:** Point n8n's MCP Client Tool to `/mcp/read` (via local URL or `ngrok`/Cloudflare Tunnel) and verify end-to-end queries from Telegram.
