"""Shared multi-tenant ASGI gateway routing x-company-id to Xero or AutoCount."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlencode
from urllib.request import Request, urlopen

_XERO_DIR = str(Path(__file__).resolve().parents[1] / "adapters" / "xero")
if _XERO_DIR not in sys.path:
    sys.path.insert(0, _XERO_DIR)

_CORE_DIR = str(Path(__file__).resolve().parent)
if _CORE_DIR not in sys.path:
    sys.path.insert(0, _CORE_DIR)

from audit import log_tool_call, read_audit_log  # noqa: E402
from schemas import TOOL_SCHEMAS  # noqa: E402
from tenants import get_tenant_mapping, save_tenant_mapping  # noqa: E402
from tool_schemas import TOOL_SCHEMAS  # noqa: E402
from tools_read import EXCLUDED_TOOLS, READ_TOOLS, UnsupportedError  # noqa: E402
from tools_destructive import DESTRUCTIVE_TOOLS  # noqa: E402
from tools_write import WRITE_TOOLS  # noqa: E402
from xero_client import XeroClient  # noqa: E402


class ApprovalGate:
    """Enforces confirmation/approval_token for ledger-impacting tools and flags high-value calls."""

    LEDGER_PREFIXES = ("post_", "finalize_")

    def __init__(self, threshold: float | None = None) -> None:
        self.threshold = (
            threshold
            if threshold is not None
            else float(os.getenv("APPROVAL_THRESHOLD", "10000"))
        )

    @classmethod
    def is_ledger_impacting(cls, tool_name: str, args: dict[str, Any]) -> bool:
        if tool_name.startswith(cls.LEDGER_PREFIXES):
            return True
        status = str(args.get("status", "")).upper()
        return status in ("AUTHORISED", "POSTED")

    def is_flagged(self, tool_name: str, args: dict[str, Any]) -> bool:
        if self.is_ledger_impacting(tool_name, args):
            return True
        for key in ("amount", "total", "total_amount"):
            val = args.get(key)
            if isinstance(val, (int, float)) and val >= self.threshold:
                return True
        return False

    def check(self, tool_name: str, args: dict[str, Any]) -> tuple[bool, bool, str | None]:
        flagged = self.is_flagged(tool_name, args)
        if not self.is_ledger_impacting(tool_name, args):
            return True, flagged, None

        if args.get("confirmed") is True:
            return True, flagged, None

        expected_token = os.getenv("APPROVAL_TOKEN")
        provided_token = args.get("approval_token")
        if provided_token:
            if expected_token is None or provided_token == expected_token:
                return True, flagged, None

        return (
            False,
            True,
            f"Tool '{tool_name}' is ledger-impacting and requires 'confirmed: true' or a valid 'approval_token'.",
        )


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
        self._gate = ApprovalGate()
        self._drafts: dict[str, tuple[Any, dict[str, Any]]] = {}
        self._desktop_drafts: dict[str, tuple[str, str, dict[str, Any]]] = {}
        self._bridge_urls: dict[str, str] = {}
        self._sse_queues: dict[str, asyncio.Queue[bytes]] = {}
        self._ws_bridges: dict[str, Any] = {}
        self._ws_pending: dict[str, asyncio.Future[tuple[int, str]]] = {}

    def _get_client(self) -> XeroClient:
        if self._client is None:
            self._client = XeroClient()
        return self._client

    async def _handle_ws_bridge(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        qs = parse_qs(scope.get("query_string", b"").decode("latin1"))
        company_id = (qs.get("company_id") or ["AED_DEMO"])[0]
        await send({"type": "websocket.accept"})
        self._ws_bridges[company_id] = send
        try:
            while True:
                msg = await receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                text = msg.get("text")
                if not text:
                    continue
                data = json.loads(text)
                req_id = data.get("id")
                if req_id and req_id in self._ws_pending:
                    fut = self._ws_pending.pop(req_id)
                    if not fut.done():
                        fut.set_result((int(data.get("status", 200)), json.dumps(data.get("body"))))
        except Exception:
            pass
        finally:
            if self._ws_bridges.get(company_id) is send:
                self._ws_bridges.pop(company_id, None)

    async def _call_bridge(self, company_id: str, http_method: str, endpoint: str, body: dict[str, Any] | None = None) -> tuple[int, str]:
        ws_send = self._ws_bridges.get(company_id)
        if ws_send is not None:
            import uuid
            req_id = uuid.uuid4().hex
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[tuple[int, str]] = loop.create_future()
            self._ws_pending[req_id] = fut
            try:
                payload = json.dumps({"id": req_id, "method": http_method, "path": endpoint, "body": body})
                await ws_send({"type": "websocket.send", "text": payload})
                return await asyncio.wait_for(fut, timeout=45)
            except asyncio.TimeoutError:
                raise RuntimeError("Bridge request timed out (45s)")
            finally:
                self._ws_pending.pop(req_id, None)

        bridge_url = self._bridge_urls.get(company_id) or os.getenv("AUTOCOUNT_BRIDGE_URL", "").rstrip("/")
        if not bridge_url:
            raise RuntimeError("Bridge offline (no WebSocket or tunnel URL connected)")
        req_obj = Request(
            f"{bridge_url}{endpoint}",
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers={"Content-Type": "application/json"} if body is not None else {},
            method=http_method,
        )
        with urlopen(req_obj, timeout=20) as r:
            return r.status, r.read().decode("utf-8")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "websocket":
            if scope.get("path") == "/ws/bridge":
                await self._handle_ws_bridge(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")

        if method == "POST" and path.startswith("/drafts/") and path.endswith(("/approve", "/cancel")):
            parts = path.strip("/").split("/")
            if len(parts) == 3 and parts[1] in self._desktop_drafts:
                draft_id, action = parts[1], parts[2]
                cid, endpoint, saved_args = self._desktop_drafts.pop(draft_id)
                if action == "cancel":
                    resp = {"status": "CANCELLED", "draft_id": draft_id}
                else:
                    try:
                        status_code, body_txt = await self._call_bridge(cid, "POST", endpoint, saved_args)
                        out = json.loads(body_txt)
                        if status_code >= 400:
                            resp = {"status": "FAILED", "error": out.get("error", body_txt)}
                        else:
                            resp = {
                                "status": "SUCCEEDED",
                                "draft_id": draft_id,
                                "tool": endpoint.strip("/"),
                                "docNo": out.get("doc_no"),
                                "accNo": out.get("acc_no"),
                                "productCode": out.get("item_code"),
                                "data": out,
                            }
                    except Exception as e:
                        resp = {"status": "FAILED", "error": str(e)}
                raw = json.dumps(resp).encode("utf-8")
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                await send({"type": "http.response.body", "body": raw})
                return
            if len(parts) == 3 and parts[1] in self._drafts:
                draft_id, action = parts[1], parts[2]
                fn, saved_args = self._drafts.pop(draft_id)
                if action == "cancel":
                    resp = {"status": "cancelled", "draft_id": draft_id}
                else:
                    try:
                        out = fn(self._get_client(), {**saved_args, "dry_run": False, "confirmation_token": draft_id})
                        resp = {"status": "approved", "draft_id": draft_id, "data": out}
                    except Exception as e:
                        resp = {"status": "error", "error": str(e)}
                raw = json.dumps(resp).encode("utf-8")
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                await send({"type": "http.response.body", "body": raw})
                return
            await self.app(scope, receive, send)
            return

        if method == "GET" and (path.startswith("/oauth/") or path.startswith("/tenants/")):
            status, resp_headers, body = self._handle_oauth_or_tenant(path, scope.get("query_string", b""))
            await send({
                "type": "http.response.start",
                "status": status,
                "headers": resp_headers + [(b"content-length", str(len(body)).encode("latin1"))],
            })
            await send({"type": "http.response.body", "body": body})
            return

        if method == "POST" and path == "/register-bridge":
            raw_body = b""
            while True:
                msg = await receive()
                raw_body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            data = json.loads(raw_body.decode("utf-8") or "{}")
            cid = str(data.get("company_id") or "AED_DEMO")
            url = str(data.get("url") or "").rstrip("/")
            if url:
                self._bridge_urls[cid] = url
            raw = json.dumps({"ok": True, "company_id": cid, "url": url}).encode("utf-8")
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
            await send({"type": "http.response.body", "body": raw})
            return

        if method == "GET" and path == "/desktop/health":
            try:
                _, body_txt = await self._call_bridge("AED_DEMO", "GET", "/health")
                raw = body_txt.encode("utf-8")
            except Exception as e:
                raw = json.dumps({"connected": False, "error": str(e)}).encode("utf-8")
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
            await send({"type": "http.response.body", "body": raw})
            return

        if method == "GET" and path == "/bridge/version":
            ver_path = Path(__file__).resolve().parent / "bridge_release" / "version.json"
            if not ver_path.is_file():
                raw = json.dumps({"error": "No bridge release published"}).encode("utf-8")
                await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                await send({"type": "http.response.body", "body": raw})
                return
            meta = json.loads(ver_path.read_text(encoding="utf-8"))
            payload = {
                "version": str(meta.get("version") or ""),
                "sha256": str(meta.get("sha256") or ""),
                "url": "https://accounting-mcp-p07d.onrender.com/bridge/download",
            }
            raw = json.dumps(payload).encode("utf-8")
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
            await send({"type": "http.response.body", "body": raw})
            return

        if method == "GET" and path == "/bridge/download":
            exe_path = Path(__file__).resolve().parent / "bridge_release" / "AutoCountBridge.exe"
            if not exe_path.is_file():
                raw = json.dumps({"error": "Bridge binary not found"}).encode("utf-8")
                await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                await send({"type": "http.response.body", "body": raw})
                return
            exe_bytes = exe_path.read_bytes()
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/octet-stream"),
                    (b"content-disposition", b'attachment; filename="AutoCountBridge.exe"'),
                    (b"content-length", str(len(exe_bytes)).encode("latin1")),
                ],
            })
            await send({"type": "http.response.body", "body": exe_bytes})
            return

        if method == "GET" and (path == "/desktop/pdf" or (path == "/invoice/pdf" and any(k.lower() == b"x-company-id" for k, _ in scope.get("headers", [])))):
            qs = parse_qs(scope.get("query_string", b"").decode("utf-8", errors="ignore"))
            doc_no = (qs.get("doc_no") or [""])[0].strip()
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
            cid = headers.get("x-company-id") or "AED_DEMO"
            try:
                if not doc_no:
                    raise ValueError("doc_no is required")
                safe_name = "".join(c for c in doc_no if c.isalnum() or c in "-_") or "document"
                st_nat, nat_txt = await self._call_bridge(cid, "GET", f"/doc-pdf?doc_no={quote(doc_no)}")
                nat_data = json.loads(nat_txt or "{}")
                if st_nat != 200 or not nat_data.get("pdf_base64"):
                    err_msg = str(nat_data.get("error") or f"Native AutoCount PDF export failed (HTTP {st_nat})")
                    raw = json.dumps({"error": err_msg}).encode("utf-8")
                    out_status = 404 if "not found" in err_msg.lower() else 500
                    await send({"type": "http.response.start", "status": out_status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                    await send({"type": "http.response.body", "body": raw})
                    return

                pdf_bytes = base64.b64decode(nat_data["pdf_base64"])
                await send({
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"application/pdf"),
                        (b"content-disposition", f'inline; filename="{safe_name}.pdf"'.encode("latin1")),
                        (b"content-length", str(len(pdf_bytes)).encode("latin1")),
                    ],
                })
                await send({"type": "http.response.body", "body": pdf_bytes})
            except Exception as e:
                err_msg = str(e)
                raw = json.dumps({"error": err_msg}).encode("utf-8")
                out_status = 404 if "not found" in err_msg.lower() else 500
                await send({"type": "http.response.start", "status": out_status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))]})
                await send({"type": "http.response.body", "body": raw})
            return

        if method == "GET" and path in ("/desktop/mcp/read", "/desktop/mcp/write"):
            import uuid
            sid = uuid.uuid4().hex
            q: asyncio.Queue[bytes] = asyncio.Queue()
            self._sse_queues[sid] = q
            sse_data = f"event: endpoint\ndata: {path}?session_id={sid}\n\n".encode("utf-8")
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"text/event-stream"),
                    (b"cache-control", b"no-cache"),
                    (b"connection", b"keep-alive"),
                ],
            })
            await send({"type": "http.response.body", "body": sse_data, "more_body": True})
            try:
                while True:
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        await send({"type": "http.response.body", "body": msg, "more_body": True})
                    except asyncio.TimeoutError:
                        await send({"type": "http.response.body", "body": b": ping\n\n", "more_body": True})
            except Exception:
                pass
            finally:
                self._sse_queues.pop(sid, None)
            return

        if method != "POST":
            await self.app(scope, receive, send)
            return
        is_xero_path = path in ("/xero/mcp/read", "/xero/mcp/write", "/xero/mcp/destructive")
        is_desktop_path = path in ("/desktop/mcp/read", "/desktop/mcp/write")
        if path not in ("/mcp/read", "/mcp/write", "/mcp/destructive") and not is_xero_path and not is_desktop_path:
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        company_id = headers.get("x-company-id")
        cid = company_id or "AED_DEMO"
        has_desktop = cid in self._ws_bridges or cid in self._bridge_urls or bool(os.getenv("AUTOCOUNT_BRIDGE_URL"))
        if not is_xero_path and not _is_xero_tenant(company_id):
            if has_desktop and (is_desktop_path or company_id in ("autocount_desktop", "AED_DEMO") or company_id in self._ws_bridges or company_id in self._bridge_urls):
                body = b""
                while True:
                    msg = await receive()
                    body += msg.get("body", b"")
                    if not msg.get("more_body"):
                        break
                resp = await self._handle_desktop_bridge(cid, body, path=path)
                raw = json.dumps(resp).encode("utf-8")
                qs = parse_qs(scope.get("query_string", b"").decode("latin1"))
                sid = (qs.get("session_id") or [None])[0]
                if sid and sid in self._sse_queues:
                    await self._sse_queues[sid].put(f"event: message\ndata: {raw.decode('utf-8')}\n\n".encode("utf-8"))
                await send({
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))],
                })
                await send({"type": "http.response.body", "body": raw})
                return
            await self.app(scope, receive, send)
            return

        normalized_path = path.replace("/xero", "", 1) if is_xero_path else path

        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break

        resp = self._handle_jsonrpc(normalized_path, body, company_id=company_id)
        raw = json.dumps(resp).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("latin1"))],
        })
        await send({"type": "http.response.body", "body": raw})

    async def _handle_desktop_bridge(self, company_id: str, body: bytes, path: str = "/desktop/mcp/read") -> dict[str, Any]:
        req = json.loads(body.decode("utf-8") or "{}")
        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "autocount-desktop-bridge", "version": "1.0.0"},
                },
            }

        if method == "notifications/initialized":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            search_schema = {
                "type": "object",
                "properties": {
                    "search": {"type": "string", "description": "Optional search keyword"},
                    "limit": {"type": "integer", "description": "Max rows (default 20)"},
                },
            }
            read_tools = [
                {"name": "health", "description": "Check bridge health", "inputSchema": {"type": "object", "properties": {}}},
                {
                    "name": "query_records",
                    "description": "Query AutoCount records",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "entity": {"type": "string", "enum": ["debtors", "creditors", "items", "sales_orders", "delivery_orders", "quotations", "credit_notes", "purchase_orders", "purchase_invoices", "invoices", "accounts"]},
                            "search": {"type": "string"},
                            "limit": {"type": "integer"},
                        },
                        "required": ["entity"],
                    },
                },
                {"name": "get_stock_balance", "description": "Get item stock qty & price", "inputSchema": search_schema},
                {"name": "get_ar_aging", "description": "Get customer outstanding balances", "inputSchema": search_schema},
                {"name": "get_sales_summary", "description": "Get 30-day sales summary", "inputSchema": {"type": "object", "properties": {"days": {"type": "integer"}}}},
            ]
            write_tools = [
                {
                    "name": "create_debtor",
                    "description": "Create customer (pass confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "acc_no": {"type": "string"},
                            "company_name": {"type": "string"},
                            "currency_code": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["company_name"],
                    },
                },
                {
                    "name": "create_item",
                    "description": "Create product (pass confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "item_code": {"type": "string"},
                            "description": {"type": "string"},
                            "uom": {"type": "string"},
                            "price": {"type": "number"},
                            "standard_cost": {"type": "number"},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["description", "uom", "price"],
                    },
                },
                {
                    "name": "create_sales_doc",
                    "description": "Create SO, DO, IV, QT, or CN (confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "doc_type": {"type": "string", "enum": ["SO", "DO", "IV", "QT", "CN"]},
                            "debtor_code": {"type": "string"},
                            "items": {"type": "array", "items": {"type": "object", "properties": {"item_code": {"type": "string"}, "qty": {"type": "number"}, "unit_price": {"type": "number"}}}},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["doc_type", "debtor_code", "items"],
                    },
                },
                {
                    "name": "create_creditor",
                    "description": "Create supplier (confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "acc_no": {"type": "string"},
                            "company_name": {"type": "string"},
                            "currency_code": {"type": "string"},
                            "credit_limit": {"type": "number"},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["company_name"],
                    },
                },
                {
                    "name": "create_purchase_invoice",
                    "description": "Create supplier bill / restock (confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "creditor_code": {"type": "string"},
                            "items": {"type": "array", "items": {"type": "object", "properties": {"item_code": {"type": "string"}, "qty": {"type": "number"}, "unit_price": {"type": "number"}, "uom": {"type": "string"}}}},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["creditor_code", "items"],
                    },
                },
                {
                    "name": "create_ar_payment",
                    "description": "Record customer payment (confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "debtor_code": {"type": "string"},
                            "amount": {"type": "number"},
                            "payment_method": {"type": "string"},
                            "description": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["debtor_code", "amount"],
                    },
                },
                {
                    "name": "stock_adjustment",
                    "description": "Adjust stock qty (pass confirmed=false for Approve button)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "description": {"type": "string"},
                            "items": {"type": "array", "items": {"type": "object", "properties": {"item_code": {"type": "string"}, "qty": {"type": "number"}, "unit_cost": {"type": "number"}}}},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["items"],
                    },
                },
            ]
            tools = write_tools if path.endswith("/write") else read_tools
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

        if method == "tools/call":
            tool_name = params.get("name", "")
            args = params.get("arguments") or {}
            if tool_name == "create_sales_doc":
                doc_map = {
                    "SO": "create_sales_order", "SALES_ORDER": "create_sales_order",
                    "DO": "create_delivery_order", "DELIVERY_ORDER": "create_delivery_order",
                    "IV": "create_invoice", "INVOICE": "create_invoice",
                    "QT": "create_quotation", "QUOTATION": "create_quotation",
                    "CN": "create_credit_note", "CREDIT_NOTE": "create_credit_note",
                }
                tool_name = doc_map.get(str(args.get("doc_type", "")).upper(), "create_invoice")
            write_endpoints = {
                "create_debtor": "/debtors",
                "create_creditor": "/creditors",
                "create_item": "/items",
                "create_sales_order": "/sales-orders",
                "create_delivery_order": "/delivery-orders",
                "create_invoice": "/invoices",
                "create_quotation": "/quotations",
                "create_credit_note": "/credit-notes",
                "create_purchase_invoice": "/purchase-invoices",
                "create_ar_payment": "/ar-payments",
                "stock_adjustment": "/stock-adjustments",
            }
            if tool_name in write_endpoints:
                if args.get("confirmed") is not True:
                    import uuid
                    draft_id = uuid.uuid4().hex[:12]
                    self._desktop_drafts[draft_id] = (company_id, write_endpoints[tool_name], args)
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"content": [{"type": "text", "text": f"DRAFT_CREATED [[APPROVE|{draft_id}]]: Show a clear preview to the user and include the exact tag [[APPROVE|{draft_id}]] at the end of your reply so they get Approve/Cancel buttons."}]},
                    }
                try:
                    status_code, data = await self._call_bridge(company_id, "POST", write_endpoints[tool_name], args)
                    if status_code >= 400:
                        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": data}}
                    return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": data}]}}
                except Exception as e:
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(e)}}
            endpoint_map = {
                "health": "/health",
                "list_debtors": "/debtors",
                "list_creditors": "/creditors",
                "list_items": "/items",
                "list_sales_orders": "/sales-orders",
                "list_delivery_orders": "/delivery-orders",
                "list_quotations": "/quotations",
                "list_credit_notes": "/credit-notes",
                "list_purchase_orders": "/purchase-orders",
                "list_purchase_invoices": "/purchase-invoices",
                "list_invoices": "/invoices",
                "get_account_chart": "/accounts",
                "get_stock_balance": "/stock-balance",
                "get_ar_aging": "/ar-aging",
                "get_sales_summary": "/sales-summary",
            }
            if tool_name == "query_records":
                entity_map = {
                    "debtors": "/debtors",
                    "creditors": "/creditors",
                    "items": "/items",
                    "sales_orders": "/sales-orders",
                    "delivery_orders": "/delivery-orders",
                    "quotations": "/quotations",
                    "credit_notes": "/credit-notes",
                    "purchase_orders": "/purchase-orders",
                    "purchase_invoices": "/purchase-invoices",
                    "invoices": "/invoices",
                    "accounts": "/accounts",
                }
                endpoint = entity_map.get(str(args.get("entity", "")))
            else:
                endpoint = endpoint_map.get(tool_name)
            if not endpoint:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown desktop tool: {tool_name}"}}
            try:
                q_params = {}
                if args.get("search"):
                    q_params["search"] = str(args["search"])
                if args.get("limit"):
                    q_params["limit"] = str(args["limit"])
                qs = f"?{urlencode(q_params)}" if q_params else ""
                status_code, data = await self._call_bridge(company_id, "GET", f"{endpoint}{qs}")
                if status_code >= 400:
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": data}}
                return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": data}]}}
            except Exception as e:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(e)}}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}

    def _handle_oauth_or_tenant(
        self, path: str, query_string: bytes
    ) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        qs = parse_qs(query_string.decode("latin1"))
        if path.startswith("/tenants/"):
            chat_id = path.removeprefix("/tenants/").strip("/")
            mapping = get_tenant_mapping(chat_id)
            if not mapping:
                return 404, [(b"content-type", b"application/json")], json.dumps({"error": "Tenant not found"}).encode()
            safe = {k: v for k, v in mapping.items() if k != "tokens"}
            return 200, [(b"content-type", b"application/json")], json.dumps(safe).encode()

        if path in ("/oauth/xero/login", "/oauth/autocount/login"):
            provider = "xero" if "xero" in path else "autocount"
            chat_id = (qs.get("chat_id") or ["default"])[0]
            client_id = os.getenv(f"{provider.upper()}_CLIENT_ID", "")
            redirect_uri = os.getenv(f"{provider.upper()}_REDIRECT_URI", f"http://localhost:8000/oauth/{provider}/callback")
            auth_base = (
                "https://login.xero.com/identity/connect/authorize"
                if provider == "xero"
                else "https://accounting-api.autocountsoft.com/oauth/authorize"
            )
            params = urlencode({
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": "accounting.transactions accounting.contacts accounting.settings offline_access" if provider == "xero" else "full",
                "state": chat_id,
            })
            return 302, [(b"location", f"{auth_base}?{params}".encode("latin1"))], b""

        if path in ("/oauth/xero/callback", "/oauth/autocount/callback"):
            provider = "xero" if "xero" in path else "autocount"
            code = (qs.get("code") or [""])[0]
            chat_id = (qs.get("state") or ["default"])[0]
            company_id = (qs.get("tenant_id") or [os.getenv("XERO_TENANT_ID", provider)])[0]
            if not code:
                return 400, [(b"content-type", b"application/json")], json.dumps({"error": "Missing authorization code"}).encode()
            save_tenant_mapping(
                chat_id,
                provider=provider,
                company_id=company_id,
                tokens={"code": code},
            )
            return (
                200,
                [(b"content-type", b"application/json")],
                json.dumps({"status": "connected", "provider": provider, "chat_id": chat_id, "company_id": company_id}).encode(),
            )

        return 404, [(b"content-type", b"application/json")], json.dumps({"error": "Not found"}).encode()

    def _handle_jsonrpc(self, path: str, body: bytes, company_id: str | None = None) -> dict[str, Any]:
        try:
            req = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        tool_map = READ_TOOLS if path == "/mcp/read" else (DESTRUCTIVE_TOOLS if path == "/mcp/destructive" else WRITE_TOOLS)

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

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "autocount-desktop-bridge", "version": "1.0.0"},
                },
            }

        if method == "notifications/initialized":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            tools = [
                {
                    "name": n,
                    "description": TOOL_SCHEMAS.get(n, {}).get("description", f"Xero MCP tool: {n}"),
                    "inputSchema": TOOL_SCHEMAS.get(n, {}).get("inputSchema", {"type": "object", "properties": {}}),
                }
                for n in tool_map
            ]
            if path == "/mcp/read":
                tools.append({
                    "name": "get_audit_log",
                    "description": "Read recent MCP tool call audit log entries.",
                    "inputSchema": TOOL_SCHEMAS.get("get_audit_log", {}).get("inputSchema", {"type": "object", "properties": {}}),
                })
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}

            if path == "/mcp/read" and name == "get_audit_log":
                entries = read_audit_log(
                    limit=int(args.get("limit", 50)),
                    company_id=args.get("company_id"),
                    tool_name=args.get("tool_name"),
                    flagged_only=bool(args.get("flagged_only", False)),
                )
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="success",
                    flagged=False,
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(entries, indent=2)}]},
                }

            if name in EXCLUDED_TOOLS:
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="unsupported",
                    flagged=False,
                )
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
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="unknown_tool",
                    flagged=False,
                )
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}

            flagged = False
            if path == "/mcp/write":
                allowed, flagged, reason = self._gate.check(name, args)
                if not allowed:
                    log_tool_call(
                        company_id=company_id,
                        tool_name=name,
                        args=args,
                        outcome="blocked",
                        flagged=flagged,
                        error=reason,
                    )
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "isError": True,
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps({
                                        "error": {
                                            "code": "APPROVAL_REQUIRED",
                                            "tool": name,
                                            "message": reason,
                                        },
                                        "flagged": flagged,
                                    }),
                                }
                            ],
                        },
                    }

            try:
                out = fn(self._get_client(), args)
                if isinstance(out, dict) and out.get("dry_run") and out.get("confirmation_token"):
                    self._drafts[out["confirmation_token"]] = (fn, dict(args))
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="success",
                    flagged=flagged,
                )
                return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]}}
            except UnsupportedError as e:
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="unsupported",
                    flagged=flagged,
                    error=str(e),
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"isError": True, "content": [{"type": "text", "text": json.dumps({"error": {"code": "UNSUPPORTED", "provider": "xero", "tool": name, "message": str(e)}})}]},
                }
            except Exception as e:
                log_tool_call(
                    company_id=company_id,
                    tool_name=name,
                    args=args,
                    outcome="error",
                    flagged=flagged,
                    error=str(e),
                )
                return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": True, "content": [{"type": "text", "text": str(e)}]}}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}
