"""Shared multi-tenant ASGI gateway routing x-company-id to Xero or AutoCount."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

_XERO_DIR = str(Path(__file__).resolve().parents[1] / "adapters" / "xero")
if _XERO_DIR not in sys.path:
    sys.path.insert(0, _XERO_DIR)

from tools_read import EXCLUDED_TOOLS, READ_TOOLS, UnsupportedError  # noqa: E402
from tools_write import WRITE_TOOLS  # noqa: E402
from xero_client import XeroClient  # noqa: E402


def _is_xero_tenant(company_id: str | None) -> bool:
    if not company_id:
        return False
    xero_id = os.getenv("XERO_TENANT_ID", "629c7d71-1ee4-4566-b0bf-56db65f90f30")
    return company_id.lower() == "xero" or company_id == xero_id


class XeroGatewayMiddleware:
    """Routes /mcp/read and /mcp/write to Xero when x-company-id targets Xero."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._client: XeroClient | None = None

    def _get_client(self) -> XeroClient:
        if self._client is None:
            self._client = XeroClient()
        return self._client

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        is_xero_path = path in ("/xero/mcp/read", "/xero/mcp/write")
        if path not in ("/mcp/read", "/mcp/write") and not is_xero_path:
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        if not is_xero_path and not _is_xero_tenant(headers.get("x-company-id")):
            await self.app(scope, receive, send)
            return

        normalized_path = path.replace("/xero", "", 1) if is_xero_path else path

        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break

        resp = self._handle_jsonrpc(normalized_path, body)
        raw = json.dumps(resp).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))],
        })
        await send({"type": "http.response.body", "body": raw})

    def _handle_jsonrpc(self, path: str, body: bytes) -> dict[str, Any]:
        try:
            req = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        tool_map = READ_TOOLS if path == "/mcp/read" else WRITE_TOOLS

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "xero-mcp", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            }

        if method == "tools/list":
            tools = [{"name": n, "description": f"Xero MCP tool: {n}", "inputSchema": {"type": "object"}} for n in tool_map]
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            if name in EXCLUDED_TOOLS:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({"error": {"code": "UNSUPPORTED", "provider": "xero", "tool": name}})}],
                    },
                }
            fn = tool_map.get(name)
            if not fn:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
            try:
                out = fn(self._get_client(), args)
                return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]}}
            except UnsupportedError as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"isError": True, "content": [{"type": "text", "text": json.dumps({"error": {"code": "UNSUPPORTED", "provider": "xero", "tool": name, "message": str(e)}})}]},
                }
            except Exception as e:
                return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": True, "content": [{"type": "text", "text": str(e)}]}}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}
