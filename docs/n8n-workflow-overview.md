# AutoCount Cloud MCP — n8n Workflow Architecture

- **n8n Instance:** `https://n8n.app360.my` (Self-hosted v2.34.4)
- **Primary Workflow:** `AutoCount MCP - Telegram Assistant (Inline Approve + PDF Email)` (`x0EPHIK6QqQZHDN1`, 52 nodes, Active)
- **Companion Workflows:**
  - `AutoCount MCP - Gmail PO Watcher` (`achbQhAf4WtBmuZT`, Active) — Polls Gmail for incoming customer POs and sends Telegram `✅ Approve | ❌ Cancel` previews.
  - `AutoCount MCP - Keep Render Warm` (`8zgIaOmtI5lPqvgr`, Active) — Pings `/health` every 12 min (Mon–Sat, 8 AM–7 PM) to prevent Render Free tier cold starts.
- **MCP Backend:** `https://accounting-mcp-p07d.onrender.com` (Python FastMCP + Starlette, also aliased under `/accloud/...`)
- **LLM & Memory:** Self-hosted Ollama (`glm-5.3-flash`) + `Window Buffer Memory` (window = 5)

---

## 1. High-Level Flow Diagram

```text
Telegram Trigger
  └─► Config
        └─► Is Button Click?
              ├── [TRUE: Inline Button Callback] ──► Parse Button Click ──► Answer Callback
              │     └─► Is Cmd Button?
              │           ├── [TRUE: cmd|ageing|products|sales_summary|audit]
              │           │     └─► Fetch Quick Action (GET /quick/{action}) ──► Telegram Quick Reply (0 tokens!)
              │           └── [FALSE] ──► Is Ask Button?
              │                 ├── [TRUE: ask|<prompt>] ──► Is Write Intent? (runs AI follow-up)
              │                 └── [FALSE] ──► If Email Button?
              │                       ├── [TRUE: email|<doc_no>] ──► Get Email Info ──► If Email Info OK?
              │                       │     ├── [TRUE] ──► Fetch Email PDF (Button) ──► Send Gmail (Button) ──► Telegram Email Button Sent
              │                       │     └── [FALSE] ──► Telegram Email Error
              │                       └── [FALSE] ──► If DO Button?
              │                             ├── [TRUE: do|<doc_no>] ──► Fetch DO PDF (?format=do) ──► Telegram Send DO PDF
              │                             └── [FALSE: approve/cancel|<draft_id>]
              │                                   ├──► Clear Preview Buttons
              │                                   └──► Commit or Cancel Draft (POST /drafts/{id}/approve|cancel)
              │                                         ├──► Telegram Button Result
              │                                         ├──► If Sales Doc Created? ──► Fetch Created PDF ──► Telegram Send PDF
              │                                         └──► If Party Saved? ──► Build Follow-up Prompt ──► Is Backoffice or Void?
              │
              └── [FALSE: Text / Voice Message] ──► Is Menu Command? (/start or /menu)
                    ├── [TRUE] ──► Telegram Quick Menu (4 buttons, 0 tokens)
                    └── [FALSE] ──► Telegram Typing + Is Write Intent?
                          ├── [FALSE: Read Query] ──► AI Agent (Read Only) [15 Read tools] ──► Parse Agent Output
                          └── [TRUE: Write Query] ──► Is Backoffice or Void?
                                ├── [TRUE: Purchase/Stock/Journal/Void/Product] ──► AI Agent [Full Read + Write + Destructive] ──► Parse Agent Output
                                └── [FALSE: Sales/Customer/Receipt/Knock-off] ──► AI Agent (Sales & Cash) [16 filtered Sales/Cash tools] ──► Parse Agent Output
```

---

## 2. Output & Approval Pipeline (`Parse Agent Output`)

Every AI Agent (`AI Agent (Read Only)`, `AI Agent (Sales & Cash)`, `AI Agent`) feeds into **`Parse Agent Output`**:

1. **Draft Verification (`returnIntermediateSteps`):**
   - Inspects `intermediateSteps` from the agent run to verify every `[[APPROVE|<draft_id>]]` token actually came from a real `dry_run=true` MCP tool call (prevents hallucinated draft IDs).
   - Supports multi-draft outputs (renders one `✅ Approve | ❌ Cancel` pair per draft).
2. **Routing after `Parse Agent Output`:**
   - **`If Needs Approval` = TRUE:** Sends message + inline `✅ Approve` / `❌ Cancel` buttons via `Telegram Approval Buttons`. **Nothing is posted to AutoCount until the human taps Approve.**
   - **`If Needs Approval` = FALSE:** Checks `If Send PDF` (for `[[SEND_PDF|<doc_no>|<email>]]`):
     - If TRUE → `Fetch Invoice PDF` → `Send Gmail with PDF` → `Telegram Confirm PDF Sent`.
     - If FALSE → `Telegram Reply` (plain text answer).

---

## 3. Token Optimization & Guardrails

| Mechanism | Purpose | Token Impact |
| :--- | :--- | :--- |
| **`/menu` + `GET /quick/{action}`** | Instant Customer Ageing, Stock & Products, Sales & Purchase Summary, Recent Audit + recommendation buttons | **0 LLM tokens** |
| **`Is Write Intent?`** | Routes pure questions/reports to `AI Agent (Read Only)` (no Write/Destructive schemas) | **~12k tokens** (vs 36k) |
| **`Is Backoffice or Void?`** | Splits daily Sales/Receipt/Knock-off (`16` filtered tools) from Purchase/Stock/Journal/Void (`37` tools) | **~4.5k tokens/step** (~60% savings on daily writes) |
| **Human-in-the-Loop Gate** | All writes run `dry_run=true` first → `draft_id` → human clicks `✅ Approve` → `POST /drafts/{id}/approve` | Prevents unapproved GL postings |
| **Auto-Chaining (`If Party Saved?`)** | After approving a new Customer/Supplier or Receipt/Payment, auto-triggers follow-up to create the pending Invoice/PO or Knock-off draft | Seamless multi-step UX |
