# Shared Accounting MCP Core

This folder holds the shared MCP gateway layer across all accounting providers:

- **Shared MCP Gateway:** Streamable HTTP routes (`/mcp/read`, `/mcp/write`, `/mcp/destructive`, `/health`)
- **Auth & Tenant Routing:** `Authorization: Bearer <mcp_api_key>` + `x-company-id` → resolves company provider & credentials server-side
- **Safety & Error Contract:** `dry_run` preview, payload-bound `confirmation_token`, `operation_id` idempotency, and standard `isError` + `structuredContent` responses
- **Adapters (`../adapters/`):**
  - `autocount_cloud/`
  - `autocount_desktop/`
  - `sql_accounting/`
  - `xero/`
