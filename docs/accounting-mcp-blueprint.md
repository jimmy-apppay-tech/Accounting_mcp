# Accounting MCP Server & Agent Blueprint (Production Lessons)

This guide captures the architecture, safety guardrails, API integration patterns, token-efficiency rules, and chat UX standards learned from building and running **AutoCount Cloud MCP** (with n8n + Telegram + Gmail). Use this as the baseline specification for any accounting MCP adapter (AutoCount Cloud, AutoCount Desktop, SQL Accounting, Xero).

---

## 1. Security & Safety Guardrails (Non-Negotiable)

1. **Three-Tier Tool Separation (`/sse`, `/write/sse`, `/destructive/sse`):**
   - **Read:** Queries, reports, lookups, audit log, schema inspection.
   - **Write:** Create/edit master records, documents, payments, settlements.
   - **Destructive:** Void/cancel only (never hard-delete posted accounting records). Require a mandatory `reason` (max 300 chars) and block voiding already-cancelled, e-invoiced, or settled documents.
2. **Server-Enforced Draft-Only Mode (C4):**
   - Never rely on system prompts alone (`"NEVER call dry_run=false"`).
   - Force `dry_run=True` at the MCP tool execution layer (`WriteGuard.force_draft_only=True`) so **every** MCP tool call over `/write/sse` or `/destructive/sse` can only create a draft (`draft_id`) and **never** post to the general ledger.
   - Only a dedicated HTTP endpoint (`POST /drafts/{draft_id}/approve`) — triggered by a human tapping an inline Approve button — may execute the write.
3. **Human-Verified Drafts & Anti-Hallucination:**
   - Bind every `confirmation_token` / `draft_id` to an `operation_id` and payload hash, with TTL expiry and idempotency (`PENDING` → `SUCCEEDED` / `CANCELLED`).
   - Use hex-only `draft_id`s (`secrets.token_hex(6)`) with no underscores (`_`), so Telegram Markdown parsers never break.
   - Verify in the orchestrator (`intermediateSteps`) that any `[[APPROVE|<draft_id>]]` token in the LLM output actually came from a real tool call in that turn.
4. **No LLM-Chosen Email Recipients or Bodies (C2):**
   - Never let the LLM pass `to_email`, `subject`, or `html_body` directly to Gmail/SMTP.
   - Have the LLM output only `[[EMAIL|<doc_no>]]`; the server (`/invoice/email-info?doc_no=...`) looks up the verified customer/supplier email from the accounting system and asks the human to tap **Send Email**.
5. **Compliance Locks:**
   - Force `submitEInvoice = False` and strip `saveApprove` on all AI-created drafts so tax submissions remain under accountant control.
6. **Sender Allow-List & Audit Trail:**
   - Enforce a Telegram user ID allow-list at the trigger before any data is read or drafted.
   - Log every tool call in an append-only audit log (`timestamp`, `company_id`, `tool_name`, `mode`, redacted `arguments`, `outcome`) and expose `audit_get_log` for inspection.

---

## 2. Accounting API Integration Rules

1. **Swagger-First Validation (`dry_run=True`):**
   - Cache the accounting API's OpenAPI/Swagger spec and validate required `POST` fields during `dry_run=True`, returning `MISSING_FIELDS` so the user is asked *before* seeing an Approve button.
2. **Never Guess Internal Codes or Signs:**
   - **Auto-increment codes:** Paginate all pages and handle mixed casing (`accNo` / `AccNo`, `productCode` / `ProductCode`) before generating the next code (`300-0001`, `400-0001`, etc.).
   - **Document numbers on create:** Many accounting APIs return `201 Created` with an empty body or `Location` header. Resolve the created `docNo` via `Location` header or filtered listing query.
   - **Payment methods & GL accounts:** Validate `paymentMethod` against the live `/paymentmethod/listing` endpoint instead of passing free-text like `"Bank Transfer"`.
   - **Knock-offs / Settlements:** Always fetch live `/knockoffentry/outstandingtransactions` during `prepare_settlement` to:
     - Read the exact `sourceType` (`IV`, `OR`, `CN`, `PI`, `PV`, etc.) and remaining balance (`abs(amount) - abs(knockOffAmount)`).
     - Preserve the exact **sign** (`+` for invoices/debits, `-` for receipts/credit notes).
     - Enforce `total debit == total credit` before showing the Approve button.
3. **Unwrap Nested Responses & Strip Heavy Payloads:**
   - Normalize nested listing rows (e.g. `row.get("master", row)`) in reports/summaries.
   - Strip base64 blobs/PDF binaries from MCP tool responses so they never blow up the LLM context window.
4. **Server-Side PDF Generation (When API Lacks PDF Export):**
   - Provide `/invoice/pdf?doc_no=...` (and `?format=do` for Delivery Orders without prices) directly from the server, auto-inferring document type from `doc_no` prefix (`QT-`, `CN-`, `PO-`, `PI-`, `PR-`, `I-`).

---

## 3. Token Efficiency & Scalability

1. **Tool Schemas Are the #1 Token Cost:**
   - Sending 35+ tool schemas on every LLM step costs ~12k tokens/step (~36k for a 3-step turn).
   - **Split by lane:**
     - **0-Token Quick Actions (`/menu`, `GET /quick/{action}`):** Handle routine reports (`ageing`, `products`, `sales_summary`, `audit`) via buttons AND short typed phrases without calling any LLM.
     - **Read-Only Agent (~15 Read tools):** Separate agent + tiny Read-Only prompt.
     - **Focused Write Lane (e.g. Sales & Cash ~16 filtered tools):** Separate from heavy Backoffice/Purchase/Stock/Destructive tools.
2. **Keep Memory & Prompts Lean:**
   - Set `Window Buffer Memory` to `3` turns; move multi-step state into server-side chaining/records where possible.
   - Replace long `NEVER`/`ALWAYS` rule walls with a short persona + 3–5 concrete examples (smaller prompt + better tone).
3. **Mass-Scale Data Protection:**
   - Compute aggregations (ageing, monthly sales/purchase summaries) on the server—never dump raw transaction lists into the LLM.
   - For production scale (thousands of invoices), cache computed summaries/ageing with short TTLs to avoid hitting API rate limits (e.g. 100 req/min) and persist drafts/idempotency/audit logs in SQLite/Postgres rather than in-memory dicts.

---

## 4. Chat UX Standards (Telegram / Mobile)

1. **Answer First, Plain Language:**
   - Put the answer in the first sentence; match the user's language (English, Malay, Chinese, or mixed) and brevity.
   - Hide internal machinery: never show `draft_id`, `operation_id`, `dry_run`, tool names (`sales_create_document`), or raw `AutoCount API error (400): ...` JSON in user-facing messages.
2. **Mobile-Friendly Formatting:**
   - No Markdown tables (`|---|---|`) and no `###` headers. Use clean numbered lists and omit redundant defaults (e.g. `MYR`) unless foreign currency.
3. **One Question at a Time with a Default:**
   - Ask *"Same C.O.D. terms as last time?"* instead of a 5-item form.
4. **Native Button Styling & Lifecycle:**
   - Answer callback queries immediately, remove/clear inline buttons after tap to prevent double-submit, and use Telegram's `style: "success"` (green) / `style: "danger"` (red) for clear Approve/Cancel actions without emoji clutter.
   - Offer logical next-step buttons after creation (e.g. **Email to Customer**, **Delivery Order PDF**, or **Knock-Off** follow-up).
