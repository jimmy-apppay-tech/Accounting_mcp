# AutoCount Desktop MCP Specification

## 1. Overview & Transport
- **Target:** AutoCount Accounting 2.x / AutoCount POS 5.2 (Local SQL Server + `.NET Framework 4.8` SDK)
- **Endpoints:**
  - Read: `/desktop/mcp/read` (SSE + JSON-RPC)
  - Write: `/desktop/mcp/write` (SSE + JSON-RPC)
- **Bridge:** `AutoCountBridge.exe` (`net48`) running on the client's Windows PC, connected to the online MCP Gateway via Cloudflare Tunnel (or Outbound WebSocket on DigitalOcean).

---

## 2. Read Tools (`/desktop/mcp/read` — SQL `SELECT`)
Fast, read-only queries against dedicated SQL Views (with query timeout + row caps):
1. `health` — Check SQL Server (`(local)\A2006`), database (`AED_DEMO`), and tunnel status.
2. `list_debtors` — List customers (`AccNo`, `CompanyName`, `CurrencyCode`, `CreditLimit`).
3. `list_creditors` — List suppliers (`AccNo`, `CompanyName`, `CurrencyCode`, `CreditLimit`).
4. `list_items` — List stock items/products (`ItemCode`, `Description`, `ItemGroup`, `BaseUOM`).
5. `list_sales_orders` — List Sales Orders (`SO` + `SODTL`).
6. `list_delivery_orders` — List Delivery Orders (`DO` + `DODTL`).
7. `list_invoices` — List Invoices (`IV` + `IVDTL`).
8. `get_account_chart` — List Chart of Accounts (`GLMast`).

---

## 3. Write Tools (`/desktop/mcp/write` — AutoCount `.NET` SDK)
Executed through `AutoCount.dll`, `AutoCount.ARAP.dll`, `AutoCount.Invoicing.dll`, and `AutoCount.Stock.dll` so AutoCount handles numbering, tax, stock, and GL posting in one ACID transaction:
1. `create_debtor` — Create a new customer (`DebtorCommand.NewDebtor()` → `Save()`).
2. `create_item` — Create a new stock item.
3. `create_sales_order` — Create a Sales Order (`SO`).
4. `create_delivery_order` — Create a Delivery Order (`DO`), optionally transferring from an `SO`.
5. `create_invoice` — Create an Invoice (`IV`), optionally transferring from a `DO`.
6. `create_ar_payment` — Record an A/R Payment against an Invoice.

---

## 4. Production Guardrails
- **Idempotency:** Store `operation_id` locally in SQLite at the bridge so retries never double-post.
- **Approval Gate:** High-value or ledger-impacting writes require confirmation (`confirmed: true` / `approval_token`).
- **License Check:** Periodic `POST /api/license/verify` against your DigitalOcean server for subscription control.
