"""AutoCount Cloud Accounting Integration API adapter (Phase 1 Read-Only)."""

from __future__ import annotations

from typing import Any

import httpx

from ..safety import sanitize_write_payload, validate_journal_balanced
from .base import AccountingAdapter

BASE64_FIELDS = frozenset({"logo", "logoSmall", "image", "signature"})
DETAIL_ARRAY_FIELDS = frozenset({"lines", "details", "paymentDetails"})

MAX_LIMIT = 50
DEFAULT_LIMIT = 20

LOOKUP_ENDPOINTS: dict[str, str] = {
    "area": "/area/listing",
    "department": "/department/listing",
    "location": "/location/listing",
    "payment_method": "/paymentmethod/listing",
    "sales_agent": "/salesagent/listing",
    "doc_number_format": "/docnoformat/listing",
}

SALES_LISTING_ENDPOINTS: dict[str, str] = {
    "quotation": "/quotation/listing",
    "invoice": "/invoice/listing",
    "credit_note": "/creditnote/listing",
}

SALES_VIEW_ENDPOINTS: dict[str, str] = {
    "quotation": "/quotation",
    "invoice": "/invoice",
    "credit_note": "/creditnote",
}

PURCHASE_LISTING_ENDPOINTS: dict[str, str] = {
    "order": "/purchaseorder/listing",
    "invoice": "/purchaseinvoice/listing",
    "return": "/purchasereturn/listing",
}

PURCHASE_VIEW_ENDPOINTS: dict[str, str] = {
    "order": "/purchaseorder",
    "invoice": "/purchaseinvoice",
    "return": "/purchasereturn",
}

STOCK_ENDPOINTS: dict[str, str] = {
    "adjustment": "/stockadjustment",
    "transfer": "/stocktransfer",
}


class AutoCountAPIError(RuntimeError):
    """Raised when the AutoCount Cloud API returns an error response."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(f"AutoCount API error ({status_code}): {message}")


def _clamp_limit(limit: int) -> int:
    if limit < 1:
        return 1
    return min(limit, MAX_LIMIT)


def _strip_fields(obj: Any, drop: frozenset[str]) -> Any:
    if isinstance(obj, dict):
        return {
            k: _strip_fields(v, drop) for k, v in obj.items() if k not in drop
        }
    if isinstance(obj, list):
        return [_strip_fields(item, drop) for item in obj]
    return obj


def _project_rows(
    rows: list[dict[str, Any]], fields: list[str] | None
) -> list[dict[str, Any]]:
    if not fields:
        return rows
    allowed = set(fields)
    return [{k: v for k, v in row.items() if k in allowed} for row in rows]


def _extract_list(payload: Any) -> tuple[list[dict[str, Any]], int]:
    if isinstance(payload, list):
        rows = [r for r in payload if isinstance(r, dict)]
        return rows, len(rows)
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            rows = [r for r in data if isinstance(r, dict)]
            total = payload.get("totalCount")
            return rows, int(total) if isinstance(total, int) else len(rows)
    return [], 0


def _matches_search(row: dict[str, Any], search_text: str | None) -> bool:
    if not search_text:
        return True
    needle = search_text.strip().lower()
    if not needle:
        return True
    for val in row.values():
        if isinstance(val, str) and needle in val.lower():
            return True
    return False


def _build_date_filter(
    date_from: str | None, date_to: str | None
) -> dict[str, str] | None:
    if not date_from and not date_to:
        return None
    flt: dict[str, str] = {}
    if date_from:
        flt["from"] = date_from
    if date_to:
        flt["to"] = date_to
    return flt


class AutoCountCloudAdapter(AccountingAdapter):
    """Async adapter for AutoCount Cloud Accounting Integration API."""

    def __init__(
        self,
        *,
        base_url: str,
        key_id: str,
        api_key: str,
        account_book_id: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/{account_book_id.strip()}",
            headers={
                "Key-ID": key_id,
                "API-Key": api_key,
                "Accept": "application/json",
            },
            timeout=30.0,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        clean_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )
        resp = await self._client.request(
            method, path, params=clean_params, json=json_body
        )
        if resp.status_code >= 400:
            raise AutoCountAPIError(resp.status_code, resp.text[:500])
        return resp.json()

    async def view_company_profile(self) -> dict[str, Any]:
        data = await self._request("GET", "/companyprofile")
        return _strip_fields(data, BASE64_FIELDS)

    async def find_lookup_data(
        self,
        lookup_type: str,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        active_only: bool | None = None,
        leaf_only: bool | None = None,
        doc_type: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        path = LOOKUP_ENDPOINTS.get(lookup_type)
        if not path:
            raise ValueError(
                f"Unsupported lookup_type '{lookup_type}'. "
                f"Expected one of: {', '.join(LOOKUP_ENDPOINTS)}"
            )
        params: dict[str, Any] = {"page": max(1, page)}
        if lookup_type in ("department", "location", "payment_method", "sales_agent"):
            params["activeOnly"] = active_only
        if lookup_type in ("area", "department"):
            params["leafOnly"] = leaf_only
        if lookup_type == "doc_number_format":
            params["docType"] = doc_type

        raw = await self._request("GET", path, params=params)
        rows, total = _extract_list(raw)
        rows = _strip_fields(rows, BASE64_FIELDS)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def find_accounts(
        self,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        search_text: str | None = None,
        leaf_only: bool | None = None,
        account_types: list[str] | None = None,
        special_account_types: list[str] | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        params = {
            "page": max(1, page),
            "leafOnly": leaf_only,
            "searchText": search_text,
        }
        body: dict[str, Any] = {}
        if account_types:
            body["filterByAccTypes"] = True
            body["accTypes"] = account_types
        if special_account_types:
            body["filterBySpecialAccTypes"] = True
            body["specialAccTypes"] = special_account_types

        raw = await self._request("POST", "/account/listing", params=params, json_body=body)
        rows, total = _extract_list(raw)
        rows = rows[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def find_customers(
        self,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        raw = await self._request(
            "GET",
            "/debtor/listing",
            params={"page": max(1, page), "activeOnly": active_only},
        )
        rows, total = _extract_list(raw)
        rows = [r for r in rows if _matches_search(r, search_text)]
        rows = _strip_fields(rows, BASE64_FIELDS)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_customer(self, code: str) -> dict[str, Any]:
        data = await self._request("GET", "/debtor", params={"code": code})
        return _strip_fields(data, BASE64_FIELDS)

    async def find_suppliers(
        self,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        raw = await self._request(
            "GET",
            "/creditor/listing",
            params={"page": max(1, page), "activeOnly": active_only},
        )
        rows, total = _extract_list(raw)
        rows = [r for r in rows if _matches_search(r, search_text)]
        rows = _strip_fields(rows, BASE64_FIELDS)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_supplier(self, code: str) -> dict[str, Any]:
        data = await self._request("GET", "/creditor", params={"code": code})
        return _strip_fields(data, BASE64_FIELDS)

    async def find_products(
        self,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        categories: list[str] | None = None,
        product_types: list[str] | None = None,
        statuses: list[str] | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        flt: dict[str, Any] = {}
        if categories:
            flt["categories"] = categories
        if product_types:
            flt["productTypes"] = product_types
        if statuses:
            flt["statuses"] = statuses

        body: dict[str, Any] = {"page": max(1, page)}
        if flt:
            body["filter"] = flt

        raw = await self._request("POST", "/product/listing", json_body=body)
        rows, total = _extract_list(raw)
        rows = [r for r in rows if _matches_search(r, search_text)]
        rows = _strip_fields(rows, BASE64_FIELDS)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_product(self, code: str) -> dict[str, Any]:
        data = await self._request("GET", "/product", params={"code": code})
        return _strip_fields(data, BASE64_FIELDS)

    async def check_stock_balance(
        self, codes: list[str], *, page: int = 1
    ) -> dict[str, Any]:
        if not codes:
            raise ValueError("codes must contain at least one product code.")
        if len(codes) > MAX_LIMIT:
            raise ValueError(f"codes cannot exceed {MAX_LIMIT} items per call.")
        if len(codes) == 1:
            raw = await self._request(
                "GET", "/product/balancequantity", params={"code": codes[0]}
            )
        else:
            raw = await self._request(
                "POST",
                "/product/balancequantity",
                json_body={"page": max(1, page), "codes": codes},
            )
        rows, total = _extract_list(raw)
        return {"data": rows, "total_count": total}

    async def find_sales_documents(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        customer_code: str | None = None,
        sales_agent: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        path = SALES_LISTING_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported sales doc_type '{doc_type}'. "
                f"Expected one of: {', '.join(SALES_LISTING_ENDPOINTS)}"
            )
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["docDate"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        if customer_code:
            flt["debtorCode"] = customer_code
        if sales_agent:
            flt["salesAgent"] = sales_agent

        body: dict[str, Any] = {"page": max(1, page)}
        if flt:
            body["filter"] = flt

        raw = await self._request("POST", path, json_body=body)
        rows, total = _extract_list(raw)
        rows = _strip_fields(rows, BASE64_FIELDS | DETAIL_ARRAY_FIELDS)[
            : _clamp_limit(limit)
        ]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_sales_document(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        path = SALES_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported sales doc_type '{doc_type}'. "
                f"Expected one of: {', '.join(SALES_VIEW_ENDPOINTS)}"
            )
        data = await self._request("GET", path, params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def find_purchase_documents(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        supplier_code: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        path = PURCHASE_LISTING_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported purchase doc_type '{doc_type}'. "
                f"Expected one of: {', '.join(PURCHASE_LISTING_ENDPOINTS)}"
            )
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["docDate"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        if supplier_code:
            flt["creditorCode"] = supplier_code

        body: dict[str, Any] = {"page": max(1, page)}
        if flt:
            body["filter"] = flt

        raw = await self._request("POST", path, json_body=body)
        rows, total = _extract_list(raw)
        rows = _strip_fields(rows, BASE64_FIELDS | DETAIL_ARRAY_FIELDS)[
            : _clamp_limit(limit)
        ]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_purchase_document(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        path = PURCHASE_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported purchase doc_type '{doc_type}'. "
                f"Expected one of: {', '.join(PURCHASE_VIEW_ENDPOINTS)}"
            )
        data = await self._request("GET", path, params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def find_outstanding_items(
        self,
        account_no: str,
        doc_date: str,
        *,
        limit: int = DEFAULT_LIMIT,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        raw = await self._request(
            "GET",
            "/knockoffentry/outstandingtransactions",
            params={"accNo": account_no, "docDate": doc_date},
        )
        rows, total = _extract_list(raw)
        rows = rows[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    # --- Phase 2: Write helpers & 18 Write methods ---

    async def _write_request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )
        clean_body = sanitize_write_payload(json_body) if json_body is not None else None
        resp = await self._client.request(
            method, path, params=clean_params, json=clean_body
        )
        if resp.status_code >= 400:
            raise AutoCountAPIError(resp.status_code, resp.text[:500])

        result: dict[str, Any] = {"status": "SUCCEEDED", "http_status": resp.status_code}
        if location := resp.headers.get("location"):
            result["location"] = location
        if resp.text.strip():
            try:
                result["data"] = _strip_fields(resp.json(), BASE64_FIELDS)
            except ValueError:
                result["raw"] = resp.text[:500]
        return result

    async def _save_master(
        self,
        path: str,
        action: str,
        payload: dict[str, Any],
        *,
        key_param: str | None = None,
        key_value: Any = None,
    ) -> dict[str, Any]:
        if action == "create":
            return await self._write_request("POST", path, json_body=payload)
        if action == "edit":
            if key_value is None or not key_param:
                raise ValueError("Edit action requires an identifier.")
            existing = await self._request("GET", path, params={key_param: key_value})
            merged = {**existing, **payload} if isinstance(existing, dict) else payload
            return await self._write_request(
                "PUT", path, params={key_param: key_value}, json_body=merged
            )
        raise ValueError(f"Unsupported action '{action}'. Expected 'create' or 'edit'.")

    async def _create_document(
        self,
        path: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"master": header, "details": lines}
        if payment_details is not None:
            body["paymentDetails"] = payment_details
        if auto_fill is not None:
            body["autoFillOption"] = auto_fill
        return await self._write_request("POST", path, json_body=body)

    async def _edit_document(
        self,
        path: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        existing = await self._request("GET", path, params={"docNo": doc_no})
        if isinstance(existing, dict) and "master" in existing:
            master = {**(existing.get("master") or {}), **(header_changes or {})}
            details = lines if lines is not None else existing.get("details", [])
            body: dict[str, Any] = {"master": master, "details": details}
            if payment_details is not None or "paymentDetails" in existing:
                body["paymentDetails"] = (
                    payment_details
                    if payment_details is not None
                    else existing.get("paymentDetails", [])
                )
        else:
            master = {**(existing if isinstance(existing, dict) else {}), **(header_changes or {})}
            existing_lines = master.pop("details", master.pop("lines", []))
            body = {
                "master": master,
                "details": lines if lines is not None else existing_lines,
            }
            if payment_details is not None:
                body["paymentDetails"] = payment_details
        return await self._write_request(
            "PUT", path, params={"docNo": doc_no}, json_body=body
        )

    async def save_tax_entity(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        tax_entity_id: int | None = None,
    ) -> dict[str, Any]:
        return await self._save_master(
            "/taxentity",
            action,
            payload,
            key_param="taxEntityId",
            key_value=tax_entity_id,
        )

    async def save_customer(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        return await self._save_master(
            "/debtor", action, payload, key_param="code", key_value=code
        )

    async def save_supplier(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        return await self._save_master(
            "/creditor", action, payload, key_param="code", key_value=code
        )

    async def save_product(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        return await self._save_master(
            "/product", action, payload, key_param="code", key_value=code
        )

    async def create_stock_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        path = STOCK_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported stock doc_type '{doc_type}'. Expected: adjustment, transfer."
            )
        return await self._create_document(path, header, lines, auto_fill=auto_fill)

    async def edit_stock_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        path = STOCK_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported stock doc_type '{doc_type}'. Expected: adjustment, transfer."
            )
        return await self._edit_document(
            path, doc_no, header_changes=header_changes, lines=lines
        )

    async def create_sales_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        path = SALES_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported sales doc_type '{doc_type}'. Expected: quotation, invoice, credit_note."
            )
        return await self._create_document(path, header, lines, auto_fill=auto_fill)

    async def edit_sales_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        path = SALES_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported sales doc_type '{doc_type}'. Expected: quotation, invoice, credit_note."
            )
        return await self._edit_document(
            path, doc_no, header_changes=header_changes, lines=lines
        )

    async def set_quotation_status(
        self,
        doc_no: str,
        document_status: int,
        *,
        lost_reason: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"documentStatus": document_status}
        if lost_reason is not None:
            body["lostReason"] = lost_reason
        return await self._write_request(
            "PUT", "/quotation/updatestatus", params={"docNo": doc_no}, json_body=body
        )

    async def create_purchase_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        path = PURCHASE_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported purchase doc_type '{doc_type}'. Expected: order, invoice, return."
            )
        return await self._create_document(path, header, lines, auto_fill=auto_fill)

    async def edit_purchase_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        path = PURCHASE_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported purchase doc_type '{doc_type}'. Expected: order, invoice, return."
            )
        return await self._edit_document(
            path, doc_no, header_changes=header_changes, lines=lines
        )

    async def set_purchase_order_status(
        self,
        doc_no: str,
        document_status: int,
    ) -> dict[str, Any]:
        return await self._write_request(
            "PUT",
            "/purchaseorder/updatestatus",
            params={"docNo": doc_no},
            json_body={"documentStatus": document_status},
        )

    async def create_payment_voucher(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        payment_details: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self._create_document(
            "/payment",
            header,
            lines,
            auto_fill=auto_fill,
            payment_details=payment_details,
        )

    async def edit_payment_voucher(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return await self._edit_document(
            "/payment",
            doc_no,
            header_changes=header_changes,
            lines=lines,
            payment_details=payment_details,
        )

    async def create_journal_entry(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        validate_journal_balanced(lines)
        return await self._create_document(
            "/journalentry", header, lines, auto_fill=auto_fill
        )

    async def edit_journal_entry(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if lines is not None:
            validate_journal_balanced(lines)
        return await self._edit_document(
            "/journalentry", doc_no, header_changes=header_changes, lines=lines
        )

    async def create_settlement(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await self._create_document("/knockoffentry", header, lines)

    async def edit_settlement(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return await self._edit_document(
            "/knockoffentry", doc_no, header_changes=header_changes, lines=lines
        )
