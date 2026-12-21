"""Streamable HTTP JSON-RPC 2.0 MCP server for Xero Accounting."""

import http.server
import json
import os
from typing import Any

from tools_read import EXCLUDED_TOOLS, READ_TOOLS, UnsupportedError
from tools_write import WRITE_TOOLS
from xero_client import XeroClient

HOST = os.getenv("MCP_HOST", "0.0.0.0")
PORT = int(os.getenv("PORT") or os.getenv("MCP_PORT", "8000"))

client = XeroClient()


def _json_response(handler: http.server.BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class MCPHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/health":
            _json_response(self, 200, {"status": "ok", "provider": "xero", "tenant_id": client.tenant_id})
            return
        _json_response(self, 404, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path not in ("/mcp/read", "/mcp/write"):
            _json_response(self, 404, {"error": "Not found"})
            return
        tool_map = READ_TOOLS if self.path == "/mcp/read" else WRITE_TOOLS

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            req = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            _json_response(self, 400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            return

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}

        if method == "initialize":
            _json_response(self, 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "xero-mcp", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            })
            return

        if method == "tools/list":
            tools = [{"name": name, "description": f"Xero MCP tool: {name}", "inputSchema": {"type": "object"}} for name in tool_map]
            _json_response(self, 200, {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}})
            return

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}

            if name in EXCLUDED_TOOLS:
                _json_response(self, 200, {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({
                            "error": {
                                "code": "UNSUPPORTED",
                                "provider": "xero",
                                "tool": name,
                                "message": f"Tool '{name}' is not supported by Xero's standard Accounting API. No substitute transaction was created.",
                            }
                        })}],
                    },
                })
                return

            fn = tool_map.get(name)
            if not fn:
                _json_response(self, 200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}})
                return

            try:
                out = fn(client, args)
                _json_response(self, 200, {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]},
                })
            except UnsupportedError as e:
                _json_response(self, 200, {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({
                            "error": {"code": "UNSUPPORTED", "provider": "xero", "tool": name, "message": str(e)}
                        })}],
                    },
                })
            except Exception as e:
                _json_response(self, 200, {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"isError": True, "content": [{"type": "text", "text": str(e)}]},
                })
            return

        _json_response(self, 200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}})

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer((HOST, PORT), MCPHandler)
    print(f"Xero MCP server listening on http://{HOST}:{PORT} (POST /mcp/read, GET /health)")
    server.serve_forever()
