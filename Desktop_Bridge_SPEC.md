# Desktop Bridge MCP Specification V1 (AutoCount Desktop & SQL Accounting Desktop)

Extends [AutoCount_MCP_SPEC_V5.md](file:///c:/Users/user/Desktop/Work/Work%204%20-%20MCP%20for%20Accounting/AutoCount_MCP_SPEC_V5.md) (**58 tools** across **9 sections**: 35 Read, 18 Write, 5 Destructive) to on-premise **AutoCount Desktop** and **SQL Accounting Desktop**.

Clients and LLMs use the **exact same V5 MCP contract** (`/mcp/read`, `/mcp/write`, `/mcp/destructive`). The Cloud MCP Server acts as the control plane and routes each tenant's tool calls to either the **Cloud API Adapter** (AutoCount Cloud) or the **Desktop Bridge Adapter** (a local Windows agent running on the client's LAN).

> **Verification Note:** No AutoCount Desktop SDK or SQL Accounting COM/OLE documentation was attached to this specification. Exact SDK class names, COM ProgIDs, and version-specific e-Invoice field mappings are marked `[Verify against SDK]` in Section 8 and must be confirmed before implementation.

---

## 1. Architecture Overview

```
┌─────────────────────────┐
│   MCP Client / LLM      │
│  Bearer <mcp_api_key>   │
│  x-company-id: <id>     │
└───────────┬─────────────┘
            │ HTTPS (Streamable HTTP)
            ▼
┌───────────────────────────────────────────────────────────┐
│                   Cloud MCP Server                        │
│  • Auth & Tenant Binding (mcp_api_key -> tenant/company)  │
│  • Policy, Rate Limits, Dry-Run & Confirmation Tokens     │
│  • Audit Log (7-year retention) & V5 e-Invoice Guardrails │
│  • Bridge Relay / Command Dispatcher                      │
└───────────┬───────────────────────────────────────────────┘
            │ Outbound WSS / gRPC (Primary)
            │ or HTTPS Long-Poll (Fallback) — Port 443 only
            ▼
┌───────────────────────────────────────────────────────────┐
│              Local Bridge Agent (Windows)                 │
│  • DPAPI-encrypted credentials & mTLS/JWT Bridge Auth     │
│  • Local Allowlist (company_id -> local_book_alias)       │
│  • Idempotency Store (SQLite) & Per-Book Write Mutex      │
│  • Provider Adapter:                                      │
│      ├─ AutoCountDesktopAdapter (.NET SDK + RO SQL)       │
│      └─ SqlAccountingDesktopAdapter (COM/OLE + RO FB)     │
└───────────┬───────────────────────────┬───────────────────┘
            │                           │
            ▼                           ▼
┌───────────────────────┐   ┌───────────────────────────────┐
│   AutoCount Desktop   │   │   SQL Accounting Desktop      │
│  • .NET SDK (Writes)  │   │  • COM/OLE Automation (Writes)│
│  • SQL Server (Reads) │   │  • Firebird DB (Reads)        │
└───────────────────────┘   └───────────────────────────────┘
```

### Core Design Principles
1. **Zero Inbound Ports:** The Local Bridge initiates all connections outbound to `wss://<host>/bridge/v1/connect` over TLS (443). Client sites never open firewall ports, configure port forwarding, or expose SQL Server/Firebird to the internet.
2. **Typed RPC Only (No Raw DB Tunneling):** Only validated V5 tool-call envelopes cross the bridge. The Cloud MCP Server never sends raw SQL queries or arbitrary shell commands.
3. **Never Direct-Write to Accounting Tables:** All Write and Destructive tools MUST execute through the vendor's official SDK/COM layer so double-entry validation, stock costing, document numbering, and audit trails are preserved. Read tools may use a **read-only** database connection where the vendor SDK lacks efficient listing/filtering.
4. **Fail-Fast When Offline:** If the bridge is disconnected, the Cloud MCP Server returns `BRIDGE_OFFLINE` (`503`) immediately. Writes are **never** queued offline for delayed execution.

---

## 2. Authentication & Enrollment (Bridge ↔ Cloud MCP)

### 2.1 Identity Separation
| Credential | Scope | Where Stored | Never Sent To |
|---|---|---|---|
| `mcp_api_key` | MCP Client → Cloud MCP | Client / Cloud MCP | Local Bridge |
| Bridge mTLS Cert / Keypair | Local Bridge → Cloud MCP | Windows DPAPI (`LocalMachine`) | MCP Client / LLM |
| Local DB / Accounting User | Local Bridge → SDK / DB | Windows DPAPI (`LocalMachine`) | Cloud MCP / LLM |

### 2.2 Enrollment (Pairing) Flow
1. **Admin generates an Enrollment Token** in the Cloud MCP Control Plane: single-use, 15-minute TTL, bound to `tenant_id` and `allowed_company_ids[]`.
2. **Bridge Setup** runs on the client Windows host:
   - Generates an ECDSA P-256 (or Ed25519) keypair inside Windows CNG / DPAPI.
   - Submits the Enrollment Token, public key (or CSR), hostname, OS version, and detected accounting software version to `POST https://<host>/bridge/v1/enroll`.
3. **Cloud MCP issues Bridge Identity**:
   - Returns `bridge_id`, signed client certificate (mTLS) or short-lived JWT + rotating refresh token, and the assigned `tenant_id`.
   - Enrollment token is immediately invalidated.

### 2.3 Runtime Authentication & Revocation
- **Transport Auth:** TLS 1.3 with mTLS client certificate (preferred) or `Authorization: Bearer <bridge_jwt>` + request-body/envelope HMAC or signature.
- **Server-Side Binding:** Cloud MCP binds `bridge_id` → `tenant_id` → `company_id[]`. A bridge cannot claim or accept commands for another tenant's `company_id`.
- **Rotation & Revocation:** Certificates/tokens rotate automatically before expiry. Admins can revoke a `bridge_id` in the Control Plane to terminate the active stream immediately.

---

## 3. Transport: Outbound Tunnel vs. Long-Polling

| Mechanism | Role | When Used |
|---|---|---|
| **Outbound WebSocket (WSS) / gRPC Stream** | **Primary** | Default for all deployments. Persistent full-duplex stream over port 443. |
| **HTTPS Long-Polling** | **Fallback** | Automatic fallback if corporate HTTP proxy strips WebSocket upgrades. |

### 3.1 Primary: Outbound WSS / gRPC Stream
- **Endpoint:** `wss://<host>/bridge/v1/stream`
- **Heartbeat:** Ping/Pong every `20s`. If 2 consecutive heartbeats are missed (`40s`), Cloud MCP marks the bridge `OFFLINE` and fails pending commands.
- **Multiplexing:** Supports concurrent in-flight Read commands (configurable per bridge, default max `4`) while Write/Destructive commands are serialized per `local_book_alias`.

### 3.2 Fallback: HTTPS Long-Polling
- `GET https://<host>/bridge/v1/commands/poll?wait_ms=25000` — returns `200 OK` with a batch of pending commands or `204 No Content` on timeout.
- `POST https://<host>/bridge/v1/commands/{command_id}/result` — posts the execution result or structured error.

### 3.3 Command & Result Envelope
Every tool call dispatched from Cloud MCP to the Bridge uses a signed/hashed envelope:

```json
{
  "command_id": "cmd_01J...",
  "operation_id": "op_9f8a...",
  "tenant_id": "ten_abc",
  "company_id": "comp_01",
  "local_book_alias": "AC_MAIN_2026",
  "tool_name": "sales_create_document",
  "tier": "write",
  "dry_run": false,
  "arguments": { "...": "validated V5 payload" },
  "payload_sha256": "e3b0c442...",
  "deadline_ms": 30000
}
```

### 3.4 Reliability, Idempotency & Deadlines
- **Payload Integrity:** Bridge verifies `payload_sha256` before execution.
- **Local Idempotency Cache:** Bridge stores `(operation_id, payload_sha256, status, result_json)` in a local SQLite database (7-day retention). If Cloud MCP retries a command whose `operation_id` already committed locally, Bridge returns the cached verified result instead of double-posting. If `operation_id` matches but `payload_sha256` differs, Bridge rejects with `IDEMPOTENCY_CONFLICT`.
- **Deadlines:** Bridge aborts execution if `deadline_ms` is exceeded before commit and returns `BRIDGE_TIMEOUT`.

---

## 4. Company / Database Selection & Routing

### 4.1 Cloud-to-Local Mapping
Per V5 §5.3, `x-company-id` is never trusted alone:
1. MCP Client sends `Authorization: Bearer <mcp_api_key>` + `x-company-id: <company_id>`.
2. Cloud MCP verifies `mcp_api_key` is authorized for `(tenant_id, company_id)`.
3. Cloud MCP looks up the routing record: `company_id` → `(bridge_id, provider_type, local_book_alias)`.
4. Bridge receives `local_book_alias` and looks up its **local DPAPI-encrypted config**:

| Provider | Local Target Configuration |
|---|---|
| **AutoCount Desktop** | `sql_server_instance` (e.g., `SERVER\A2006`), `database_name` (e.g., `AED_ACME`), `autocount_user`, `autocount_password` (DPAPI), `read_only_sql_user` (DPAPI) |
| **SQL Accounting Desktop** | `dcf_or_fdb_path` (e.g., `\\SERVER\SQLAcc\DB\ACME.FDB`), `sqlacc_user`, `sqlacc_password` (DPAPI), `read_only_fb_user` (DPAPI) |

### 4.2 Isolation & Concurrency Rules
- **Local Allowlist:** Bridge rejects any command whose `(company_id, local_book_alias)` is not explicitly configured and enabled locally (`COMPANY_NOT_MAPPED`).
- **No Cross-Company Session Reuse:** Each `local_book_alias` uses an isolated SDK/COM session and DB connection pool.
- **Per-Book Write Mutex:** Desktop SDKs and COM/OLE Automation are sensitive to concurrent writes (and COM objects are typically **STA — Single-Threaded Apartment**). Bridge enforces an exclusive write lock per `local_book_alias`.

---

## 5. Shared V5 Contract & Capability Differences

### 5.1 Contract Invariants (Unchanged from V5)
- **All 58 V5 tool names and schemas** remain identical to `AutoCount_MCP_SPEC_V5.md` and `AutoCount_MCP_Tool_Spec_V3.md`.
- **Dry-Run & Human Approval:** Cloud MCP continues to own `dry_run` preview generation (calling the Bridge in read/validate mode) and `confirmation_token` issuance/verification before dispatching `dry_run=false`.
- **e-Invoice Rules (V5 §5.1):**
  - No `einvoice_submit` tool.
  - `submitEInvoice`, `submitConsolidatedEInvoice`, `submitSGEInvoice`, `submitSGPeppol` are forced `false` by Cloud MCP **and** double-checked by the Bridge Adapter.
  - `*_cancel_document` is blocked if `e_invoice_status` is anything other than not-submitted.
- **Reports (V5 §5.4):** `report_financial` remains out of scope; `report_sales_summary`, `report_purchase_summary`, and `report_ageing` are computed from document/outstanding queries.

### 5.2 Capability Matrix: Cloud API vs. AutoCount Desktop vs. SQL Accounting Desktop

| Area / Tool Group | AutoCount Cloud API (V5) | AutoCount Desktop (Bridge) | SQL Accounting Desktop (Bridge) |
|---|---|---|---|
| **Setup: Company Profile & Lookups** (`setup_view_company_profile`, `setup_find_lookup_data`, `setup_find_accounts`) | Native REST | **Supported** (RO SQL read; maps `Area`, `Dept`, `Location`, `PayMethod`, `SalesAgent`, `DocNoFormat`, `GLMast`) | **Supported** (RO Firebird read; maps `AR_AREA`/`AREA`, `PROJECT`/`DEPT`, `LOCATION`, `AGENT`, `GL_ACC`; `doc_number_format` via `DOCNO` settings) |
| **Setup: Tax Entities** (`setup_find_tax_entities`, `setup_view_tax_entity`, `setup_save_tax_entity`) | Native REST (`/taxentity`) | **Version-Dependent** (Supported if MyInvois Tax Entity table exists in Desktop build; else `CAPABILITY_NOT_SUPPORTED`) | **Not Native** (TIN/BRN stored directly on Customer/Supplier/Company profile; `CAPABILITY_NOT_SUPPORTED` for standalone Tax Entity CRUD) |
| **Contacts** (`contact_find_*`, `contact_view_*`, `contact_save_*`) | Native REST (`/debtor`, `/creditor`) | **Supported** (RO SQL for find/view; .NET SDK for save) | **Supported** (RO Firebird for find/view; COM `AR_CUSTOMER` / `AP_SUPPLIER` for save) |
| **Products & Stock** (`stock_find_products`, `stock_view_product`, `stock_save_product`, `stock_check_balance`) | Native REST (`/product`, `/balancequantity`) | **Supported** (`Item`, `ItemUOM`, `ItemBalQty`; 2D variants only if Matrix module enabled) | **Partial** (`ST_ITEM`, `ST_ITEM_UOM`, `ST_LOCATION`; 2D matrix variants `variant1`/`variant2` not native → returned empty/null) |
| **Stock Documents** (`stock_find/view/create/edit/cancel_document`) | Native REST (Adjustment, Transfer) | **Supported** (.NET SDK for Adjustment & Transfer) | **Supported** (COM `ST_ADJ` / `ST_TRANSFER` or equivalent stock datasets `[Verify against SDK]`) |
| **Sales & Purchasing** (`sales_*`, `purchase_*`) | Native REST (QT, IV, CN, PO, PI, PR) | **Supported** (.NET SDK for create/edit/void; status update mapped to Desktop doc status) | **Supported** (COM `SL_QT`, `SL_IV`, `SL_CN`, `PH_PO`, `PH_PI`, `PH_PR`; status enums mapped or rejected if unsupported) |
| **Payments & Knock-offs** (`payment_*`, `ledger_*_settlement`) | Native REST (`/payment`, `/knockoffentry`) | **Supported** (.NET SDK; knock-off via Payment/Receipt/CN/KnockOff objects) | **Partial** (Payment/Receipt supported via COM; standalone `ledger_edit_settlement` may require void + re-create depending on COM rules `[Verify against SDK]`) |
| **Journal Entries** (`ledger_*_journal_entry*`) | Native REST (`/journalentry`) | **Supported** (.NET SDK; DR == CR pre-checked) | **Supported** (COM `GL_JE`; DR == CR pre-checked) |
| **Reports** (`report_sales_summary`, `report_purchase_summary`, `report_ageing`) | Server-computed from REST listings | **Supported** (Bridge/Cloud-computed from RO SQL queries) | **Supported** (Bridge/Cloud-computed from RO Firebird queries) |
| **e-Invoice (Read-Only)** (`einvoice_view_status`, `einvoice_check_readiness`, `einvoice_find_pending`) | Native REST fields | **Version-Dependent** (Supported on AutoCount 2.1/2.2+ with MyInvois; returns `CAPABILITY_NOT_SUPPORTED` on older builds) | **Version-Dependent** (Supported on SQL Accounting with MyInvois module; returns `CAPABILITY_NOT_SUPPORTED` on older builds) |
| **Optimistic Concurrency** (`modified_date` check on RMW) | Verified via `modified_date` | **Supported** (Check `LastModified` / `Timestamp` before SDK save) | **Partial** (Check `LASTMODIFIED` / row version if present; else full-record hash comparison before COM `Post`) |

---

## 6. Adapter Execution & Safety Rules

### 6.1 Read-Modify-Write & Dry-Run on Desktop
- **Dry-Run (`dry_run: true`):**
  1. Bridge reads current record (for edits/voids) and validates referenced codes (customer, item, tax code, account, period lock) against the local DB.
  2. Returns the current state + proposed changes to Cloud MCP so Cloud MCP can compute the line diff and issue a `confirmation_token`.
  3. **No SDK/COM `Save()` or `Post()` is called during `dry_run`.**
- **Commit (`dry_run: false`):**
  1. Cloud MCP verifies `confirmation_token`, binds it to `payload_sha256`, and dispatches to Bridge.
  2. Bridge acquires the per-`local_book_alias` write mutex, re-reads the target record (for edits/voids) to verify `modified_date` / hash has not changed since `dry_run`, executes the SDK/COM write, and re-reads the committed document to return verified `doc_no` and totals.

### 6.2 Standardized Bridge Error Codes
Bridge maps vendor SDK/COM/DB exceptions into deterministic V5 error codes:

| Error Code | Meaning |
|---|---|
| `BRIDGE_OFFLINE` | Bridge is not connected or missed heartbeat (Cloud MCP generated) |
| `BRIDGE_TIMEOUT` | Local SDK/DB did not complete before `deadline_ms` |
| `COMPANY_NOT_MAPPED` | `local_book_alias` not in Bridge's local allowlist |
| `CAPABILITY_NOT_SUPPORTED` | Feature/module (e.g., MyInvois, Matrix Variants, Tax Entity) unavailable in this Desktop version |
| `CONCURRENCY_CONFLICT` | Document `modified_date` or hash changed between `dry_run` and commit |
| `PERIOD_CLOSED` | Accounting period is locked in Desktop settings |
| `SDK_VALIDATION_ERROR` | Vendor SDK/COM rejected payload (e.g., invalid tax code, credit limit exceeded, unbalanced JE) |
| `LICENSE_OR_SESSION_BUSY` | Vendor user seat/dongle exhausted or COM STA thread unavailable |

---

## 7. Windows Deployment & Operations

- **Runtime Mode:**
  - **AutoCount Desktop:** Runs as a **Windows Service** (`LocalService` or dedicated service account) if headless `.NET` SDK calls do not require an interactive desktop; otherwise runs as a **per-user Windows Tray Agent** in an active session.
  - **SQL Accounting Desktop:** COM/OLE Automation (`SQLAcc.BizApp`) typically requires an interactive Windows user session and access to the SQL Accounting client binaries/license server. Deploy as a **Windows Tray Agent** (or dedicated Windows VM session) with auto-start on login.
- **Prerequisites:**
  - .NET Runtime matching the installed AutoCount Desktop SDK version (x86/x64 bitness must match vendor DLLs/COM!).
  - Dedicated non-admin **MCP Service User** inside AutoCount / SQL Accounting with role permissions matching the tenant's enabled tiers (Read / Write / Destructive), and **e-Invoice auto-submit disabled**.
- **Local Observability:**
  - Rolling local audit log (`C:\ProgramData\AccountingBridge\logs\`) recording `command_id`, `operation_id`, `tool_name`, `local_book_alias`, `status`, and duration (never logging passwords or full PII payloads if redacted).
  - Health telemetry sent on heartbeat: `bridge_version`, `provider`, `sdk_version`, `db_reachable` per `local_book_alias`, and `active_sessions`.

---

## 8. Open Verification Items (Pre-Implementation Checklist)

Because no Desktop SDK or COM documentation was attached, the following items must be verified against the vendor SDKs during Phase 1:

1. **AutoCount Desktop (.NET SDK):**
   - Exact assembly names, target .NET Framework version (e.g., .NET 4.8 x86 vs x64), and headless `Windows Service` compatibility.
   - Exact SDK entry points for `StockAdjustment`, `StockTransfer`, `JournalEntry`, `KnockOff`, and `Void` operations.
2. **SQL Accounting Desktop (COM / OLE Automation):**
   - Exact ProgIDs (`SQLAcc.BizApp` / `BizObject` methods), dataset field names for all 9 V5 sections, and license seat consumption per open company.
   - Confirm whether `ledger_edit_settlement` can modify an existing knock-off directly or must be marked `CAPABILITY_NOT_SUPPORTED` / void-and-recreate.
3. **e-Invoice Schema Mapping:**
   - Exact table/column and SDK property names for `e_invoice_status`, `e_invoice_uuid`, `e_invoice_error`, and `classificationCode` in MyInvois-enabled builds of both products.
4. **Status Enums & Read-Only Queries:**
   - Verified enum mappings for `sales_set_quotation_status` and `purchase_set_order_status` (carrying over V5 §5.5).
   - Verified read-only SQL Server / Firebird table schemas for `report_sales_summary`, `report_purchase_summary`, and `report_ageing`.
