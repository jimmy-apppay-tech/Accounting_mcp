"""AutoCount Cloud Accounting Integration API adapter (Phase 1 Read-Only)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from difflib import SequenceMatcher
import re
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


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        if obj:
            yield obj.lower()
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)


def _matches_search(row: dict[str, Any], search_text: str | None) -> bool:
    if not search_text:
        return True
    needle = search_text.strip().lower()
    if not needle:
        return True
    strings = list(_iter_strings(row))
    if any(needle in s for s in strings):
        return True
    # Fuzzy/token fallback for minor typos (e.g. "Arabican" -> "Arabica Coffee Beans")
    tokens = [t for t in needle.split() if len(t) >= 3]
    if tokens and any(all(t in s or SequenceMatcher(None, t, w).ratio() >= 0.8 for t in tokens for w in [s]) for s in strings):
        return True
    for s in strings:
        if len(s) >= 3 and SequenceMatcher(None, needle, s).ratio() >= 0.75:
            return True
        if tokens and sum(1 for t in tokens if t in s) >= max(1, len(tokens) - 1):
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

    # --- Remaining 20 Read methods ---

    async def _post_listing(
        self,
        path: str,
        *,
        page: int = 1,
        limit: int = DEFAULT_LIMIT,
        flt: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        strip_lines: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"page": max(1, page)}
        if flt:
            body["filter"] = flt
        raw = await self._request("POST", path, json_body=body)
        rows, total = _extract_list(raw)
        drop = BASE64_FIELDS | DETAIL_ARRAY_FIELDS if strip_lines else BASE64_FIELDS
        rows = _strip_fields(rows, drop)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def find_tax_entities(
        self, *, page: int = 1, limit: int = 20, fields: list[str] | None = None
    ) -> dict[str, Any]:
        raw = await self._request(
            "GET", "/taxentity/listing", params={"page": max(1, page)}
        )
        rows, total = _extract_list(raw)
        rows = _strip_fields(rows, BASE64_FIELDS)[: _clamp_limit(limit)]
        return {"data": _project_rows(rows, fields), "total_count": total}

    async def view_tax_entity(self, tax_entity_id: int) -> dict[str, Any]:
        data = await self._request(
            "GET", "/taxentity", params={"taxEntityId": tax_entity_id}
        )
        return _strip_fields(data, BASE64_FIELDS)

    async def find_stock_documents(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        from_location: str | None = None,
        to_location: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        base = STOCK_ENDPOINTS.get(doc_type)
        if not base:
            raise ValueError(
                f"Unsupported stock doc_type '{doc_type}'. Expected: adjustment, transfer."
            )
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["docDate"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        if doc_type == "transfer":
            if from_location:
                flt["fromLocation"] = from_location
            if to_location:
                flt["toLocation"] = to_location
        return await self._post_listing(
            f"{base}/listing", page=page, limit=limit, flt=flt, fields=fields
        )

    async def view_stock_document(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        base = STOCK_ENDPOINTS.get(doc_type)
        if not base:
            raise ValueError(
                f"Unsupported stock doc_type '{doc_type}'. Expected: adjustment, transfer."
            )
        data = await self._request("GET", base, params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def view_sales_document_settlements(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        dt = doc_type.strip().lower()
        if dt in ("receipt", "payment", "or", "pv"):
            path = "/payment/knockoffdetails"
        elif dt in ("invoice", "credit_note"):
            path = f"{SALES_VIEW_ENDPOINTS[dt]}/knockoffdetails"
        else:
            raise ValueError("doc_type must be 'invoice' or 'credit_note'.")
        data = await self._request("GET", path, params={"docNo": doc_no})
        cleaned = _strip_fields(data, BASE64_FIELDS)
        return {"docNo": doc_no, "knockOffDetails": cleaned} if isinstance(cleaned, list) else cleaned

    async def view_purchase_document_settlements(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        dt = doc_type.strip().lower()
        if dt in ("payment", "receipt", "pv", "or"):
            path = "/payment/knockoffdetails"
        elif dt in ("invoice", "return"):
            path = f"{PURCHASE_VIEW_ENDPOINTS[dt]}/knockoffdetails"
        else:
            raise ValueError("doc_type must be 'invoice' or 'return'.")
        data = await self._request("GET", path, params={"docNo": doc_no})
        cleaned = _strip_fields(data, BASE64_FIELDS)
        return {"docNo": doc_no, "knockOffDetails": cleaned} if isinstance(cleaned, list) else cleaned

    async def find_payment_vouchers(
        self,
        *,
        kind: str | None = None,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["docDate"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        if kind == "payment":
            flt["docType"] = "PV"
        elif kind == "receipt":
            flt["docType"] = "OR"
        return await self._post_listing(
            "/payment/listing", page=page, limit=limit, flt=flt, fields=fields
        )

    async def view_payment_voucher(self, doc_no: str) -> dict[str, Any]:
        data = await self._request("GET", "/payment", params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def view_payment_voucher_settlements(self, doc_no: str) -> dict[str, Any]:
        data = await self._request(
            "GET", "/payment/knockoffdetails", params={"docNo": doc_no}
        )
        return _strip_fields(data, BASE64_FIELDS)

    async def find_journal_entries(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["docDate"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        return await self._post_listing(
            "/journalentry/listing", page=page, limit=limit, flt=flt, fields=fields
        )

    async def view_journal_entry(self, doc_no: str) -> dict[str, Any]:
        data = await self._request("GET", "/journalentry", params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def view_journal_entry_settlements(self, doc_no: str) -> dict[str, Any]:
        data = await self._request(
            "GET", "/journalentry/knockoffdetails", params={"docNo": doc_no}
        )
        return _strip_fields(data, BASE64_FIELDS)

    async def find_settlements(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        account_no: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        flt: dict[str, Any] = {}
        if date_flt := _build_date_filter(date_from, date_to):
            flt["date"] = date_flt
        if doc_no:
            flt["docNo"] = doc_no
        if account_no:
            flt["accNo"] = account_no
        return await self._post_listing(
            "/knockoffentry/listing", page=page, limit=limit, flt=flt, fields=fields
        )

    async def view_settlement(self, doc_no: str) -> dict[str, Any]:
        data = await self._request("GET", "/knockoffentry", params={"docNo": doc_no})
        return _strip_fields(data, BASE64_FIELDS)

    async def _summarize_docs(
        self,
        pos_path: str,
        neg_path: str,
        date_from: str,
        date_to: str,
        *,
        party_key: str,
        group_by: str,
        currency_code: str | None,
    ) -> dict[str, Any]:
        flt: dict[str, Any] = {"docDate": {"from": date_from, "to": date_to}}
        pos = await self._post_listing(pos_path, page=1, limit=MAX_LIMIT, flt=flt)
        neg = await self._post_listing(neg_path, page=1, limit=MAX_LIMIT, flt=flt)

        groups: dict[str, dict[str, float]] = {}
        totals = {"total_ex_tax": 0.0, "tax": 0.0, "final_total": 0.0}

        for sign, rows in ((1.0, pos["data"]), (-1.0, neg["data"])):
            for raw_row in rows:
                row = raw_row.get("master") if isinstance(raw_row.get("master"), dict) else raw_row
                if row.get("cancelled"):
                    continue
                if currency_code and row.get("currencyCode") != currency_code:
                    continue
                ex_tax = float(row.get("totalExTax") or row.get("netTotal") or 0) * sign
                tax = float(row.get("tax") or 0) * sign
                final = float(row.get("finalTotal") or row.get("total") or 0) * sign
                totals["total_ex_tax"] += ex_tax
                totals["tax"] += tax
                totals["final_total"] += final

                if group_by == "period":
                    key = str(row.get("docDate") or "")[:7] or "unknown"
                else:
                    key = str(row.get(party_key) or "unknown")
                bucket = groups.setdefault(
                    key, {"key": key, "total_ex_tax": 0.0, "tax": 0.0, "final_total": 0.0}  # type: ignore[dict-item]
                )
                bucket["total_ex_tax"] += ex_tax
                bucket["tax"] += tax
                bucket["final_total"] += final

        return {
            "totals": {k: round(v, 2) for k, v in totals.items()},
            "rows": [
                {
                    "key": g["key"],
                    "total_ex_tax": round(g["total_ex_tax"], 2),
                    "tax": round(g["tax"], 2),
                    "final_total": round(g["final_total"], 2),
                }
                for g in groups.values()
            ],
            "as_of": datetime.now(timezone.utc).isoformat(),
        }

    async def report_sales_summary(
        self,
        date_from: str,
        date_to: str,
        *,
        group_by: str = "customer",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        return await self._summarize_docs(
            "/invoice/listing",
            "/creditnote/listing",
            date_from,
            date_to,
            party_key="debtorCode",
            group_by=group_by,
            currency_code=currency_code,
        )

    async def report_purchase_summary(
        self,
        date_from: str,
        date_to: str,
        *,
        group_by: str = "supplier",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        return await self._summarize_docs(
            "/purchaseinvoice/listing",
            "/purchasereturn/listing",
            date_from,
            date_to,
            party_key="creditorCode",
            group_by=group_by,
            currency_code=currency_code,
        )

    async def report_ageing(
        self,
        party_type: str,
        as_of: str,
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        if party_type not in ("customer", "supplier"):
            raise ValueError("party_type must be 'customer' or 'supplier'.")
        path = "/invoice/listing" if party_type == "customer" else "/purchaseinvoice/listing"
        party_key = "debtorCode" if party_type == "customer" else "creditorCode"
        flt: dict[str, Any] = {"docDate": {"to": as_of}}
        if code:
            flt[party_key] = code
        res = await self._post_listing(path, page=1, limit=MAX_LIMIT, flt=flt)
        as_of_dt = date.fromisoformat(as_of[:10])
        buckets = {"current": 0.0, "30d": 0.0, "60d": 0.0, "90d_plus": 0.0}
        for raw_row in res["data"]:
            row = raw_row.get("master") if isinstance(raw_row.get("master"), dict) else raw_row
            if row.get("cancelled"):
                continue
            out = float(row.get("outstandingAmount") or 0)
            if out <= 0:
                continue
            ref_str = str(row.get("dueDate") or row.get("docDate") or as_of)[:10]
            days = (as_of_dt - date.fromisoformat(ref_str)).days
            if days <= 0:
                buckets["current"] += out
            elif days <= 30:
                buckets["30d"] += out
            elif days <= 60:
                buckets["60d"] += out
            else:
                buckets["90d_plus"] += out
        return {
            "party_type": party_type,
            "as_of": as_of,
            "buckets": {k: round(v, 2) for k, v in buckets.items()},
            "total_outstanding": round(sum(buckets.values()), 2),
        }

    async def einvoice_view_status(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        if doc_type not in ("invoice", "credit_note"):
            raise ValueError("doc_type must be 'invoice' or 'credit_note'.")
        doc = await self.view_sales_document(doc_type, doc_no)
        master = doc.get("master") if isinstance(doc.get("master"), dict) else doc
        return {
            "doc_no": master.get("docNo") or doc_no,
            "e_invoice_status": master.get("eInvoiceStatus"),
            "e_invoice_uuid": master.get("eInvoiceUuid"),
            "e_invoice_error": master.get("eInvoiceError"),
            "e_invoice_validated_at": master.get("eInvoiceValidatedDateTime"),
            "e_invoice_validation_link": master.get("eInvoiceValidationLink"),
        }

    async def einvoice_check_readiness(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        if doc_type not in ("invoice", "credit_note"):
            raise ValueError("doc_type must be 'invoice' or 'credit_note'.")
        doc = await self.view_sales_document(doc_type, doc_no)
        master = doc.get("master") if isinstance(doc.get("master"), dict) else doc
        details = doc.get("details") or doc.get("lines") or []
        issues: list[dict[str, str]] = []

        if not master.get("debtorCode"):
            issues.append(
                {"field": "debtorCode", "severity": "error", "message": "Missing customer code."}
            )
        else:
            cust = await self.view_customer(str(master["debtorCode"]))
            if not (cust.get("taxRegisterNo") or cust.get("taxEntity")):
                issues.append(
                    {
                        "field": "customer.taxRegisterNo",
                        "severity": "warning",
                        "message": "Customer has no TIN / taxEntity linked.",
                    }
                )
        if not details:
            issues.append(
                {"field": "details", "severity": "error", "message": "Document has no line items."}
            )
        for idx, line in enumerate(details, start=1):
            if not line.get("classificationCode"):
                issues.append(
                    {
                        "field": f"details[{idx}].classificationCode",
                        "severity": "warning",
                        "message": f"Line {idx} missing LHDN classificationCode.",
                    }
                )

        return {
            "ready": not any(i["severity"] == "error" for i in issues),
            "issues": issues,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    async def einvoice_find_pending(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        customer_code: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        if doc_type not in ("invoice", "credit_note"):
            raise ValueError("doc_type must be 'invoice' or 'credit_note'.")
        res = await self.find_sales_documents(
            doc_type,
            page=page,
            limit=MAX_LIMIT,
            date_from=date_from,
            date_to=date_to,
            customer_code=customer_code,
        )
        today = date.today()
        pending: list[dict[str, Any]] = []
        for row in res["data"]:
            if row.get("cancelled"):
                continue
            status = str(row.get("eInvoiceStatus") or "").strip().lower()
            if status in ("valid", "submitted", "validated"):
                continue
            doc_dt_str = str(row.get("docDate") or "")[:10]
            days = (today - date.fromisoformat(doc_dt_str)).days if doc_dt_str else None
            pending.append({**row, "days_since_doc_date": days})

        pending.sort(key=lambda r: str(r.get("docDate") or ""))
        sliced = pending[: _clamp_limit(limit)]
        return {"data": _project_rows(sliced, fields), "total_count": len(pending)}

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

    async def _resolve_new_party_code(
        self, listing_path: str, prefix: str, requested: str | None
    ) -> str:
        existing_codes: set[str] = set()
        page = 1
        seen_rows = 0
        while page <= 20:
            raw = await self._request("GET", listing_path, params={"page": page})
            rows, total = _extract_list(raw)
            if not rows:
                break
            for row in rows:
                code_val = (
                    row.get("accNo")
                    or row.get("AccNo")
                    or row.get("code")
                    or row.get("Code")
                    or ""
                )
                c = str(code_val).strip().upper()
                if c:
                    existing_codes.add(c)
            seen_rows += len(rows)
            if seen_rows >= total:
                break
            page += 1
        if requested and requested.strip().upper() not in existing_codes:
            return requested.strip()
        max_num = 0
        for code in existing_codes:
            m = re.match(rf"^{re.escape(prefix)}-(\d+)$", code)
            if m:
                max_num = max(max_num, int(m.group(1)))
        candidate = f"{prefix}-{max_num + 1:04d}"
        while candidate.upper() in existing_codes:
            max_num += 1
            candidate = f"{prefix}-{max_num + 1:04d}"
        return candidate

    def _normalize_party_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        out = dict(payload)
        if not out.get("companyName"):
            for alias in ("name", "supplierName", "customerName", "debtorName", "creditorName"):
                if out.get(alias):
                    out["companyName"] = out.pop(alias)
                    break
        if not out.get("phone1"):
            for alias in ("phone", "tel", "telNo"):
                if out.get(alias):
                    out["phone1"] = out.pop(alias)
                    break
        if not out.get("emailAddress") and out.get("email"):
            out["emailAddress"] = out.pop("email")
        return out

    async def save_customer(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        enriched = self._normalize_party_payload(payload)
        if action == "create":
            enriched["accNo"] = await self._resolve_new_party_code(
                "/debtor/listing", "300", enriched.get("accNo")
            )
            enriched.setdefault("parentAccNo", "300-0000")
            enriched.setdefault("currencyCode", "MYR")
            enriched.setdefault("creditTerm", "C.O.D.")
            enriched.setdefault("isActive", True)
        res = await self._save_master(
            "/debtor", action, enriched, key_param="code", key_value=code
        )
        if action == "create":
            res["accNo"] = enriched["accNo"]
        return res

    async def save_supplier(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        enriched = self._normalize_party_payload(payload)
        if action == "create":
            enriched["accNo"] = await self._resolve_new_party_code(
                "/creditor/listing", "400", enriched.get("accNo")
            )
            enriched.setdefault("parentAccNo", "400-0000")
            enriched.setdefault("currencyCode", "MYR")
            enriched.setdefault("creditTerm", "C.O.D.")
            enriched.setdefault("isActive", True)
        res = await self._save_master(
            "/creditor", action, enriched, key_param="code", key_value=code
        )
        if action == "create":
            res["accNo"] = enriched["accNo"]
        return res

    async def _resolve_new_product_code(self, requested: str | None) -> str:
        existing_codes: set[str] = set()
        page = 1
        seen_rows = 0
        while page <= 20:
            raw = await self._request("POST", "/product/listing", json_body={"page": page})
            rows, total = _extract_list(raw)
            if not rows:
                break
            for row in rows:
                inner = row.get("product") if isinstance(row.get("product"), dict) else row
                code_val = (
                    inner.get("productCode")
                    or inner.get("ProductCode")
                    or inner.get("itemCode")
                    or inner.get("ItemCode")
                    or ""
                )
                c = str(code_val).strip().upper()
                if c:
                    existing_codes.add(c)
            seen_rows += len(rows)
            if seen_rows >= total:
                break
            page += 1
        if requested and requested.strip().upper() not in existing_codes:
            return requested.strip()
        max_num = 0
        for code in existing_codes:
            m = re.match(r"^ITM-(\d+)$", code)
            if m:
                max_num = max(max_num, int(m.group(1)))
        candidate = f"ITM-{max_num + 1:04d}"
        while candidate.upper() in existing_codes:
            max_num += 1
            candidate = f"ITM-{max_num + 1:04d}"
        return candidate

    def _normalize_product_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        inner = dict(
            payload.get("product") if isinstance(payload.get("product"), dict) else payload
        )
        if "productCode" not in inner and "itemCode" in inner:
            inner["productCode"] = inner.pop("itemCode")
        if "productName" not in inner and "description" in inner:
            inner["productName"] = inner.pop("description")
        if "productCategoryName" not in inner and "category" in inner:
            inner["productCategoryName"] = inner.pop("category")
        inner.setdefault("productType", "I")
        inner.setdefault("status", "A")
        inner.setdefault("unit", "UNIT")
        return (
            {**payload, "product": inner}
            if isinstance(payload.get("product"), dict)
            else {"product": inner}
        )

    async def save_product(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        if action == "create":
            normalized = self._normalize_product_payload(payload)
            inner = normalized["product"]
            inner["productCode"] = await self._resolve_new_product_code(
                inner.get("productCode")
            )
            res = await self._save_master(
                "/product", action, normalized, key_param="code", key_value=code
            )
            res["productCode"] = inner["productCode"]
            return res
        return await self._save_master(
            "/product", action, payload, key_param="code", key_value=code
        )

    async def prepare_stock_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Auto-fill required stock adjustment/transfer fields and report any missing fields."""
        h = dict(header)
        h.setdefault("docDate", date.today().isoformat())
        default_loc: str | None = str(h.get("location") or "").strip() or None
        if not default_loc:
            try:
                locs = await self.find_lookup_data("location", page=1, limit=50)
                loc_rows = locs.get("data", [])
                default_loc = next(
                    (r.get("location") for r in loc_rows if r.get("isDefault") and r.get("location")),
                    None,
                )
                if not default_loc and len(loc_rows) == 1:
                    default_loc = loc_rows[0].get("location")
            except AutoCountAPIError:
                pass

        enriched_lines: list[dict[str, Any]] = []
        for line in lines:
            ln = dict(line)
            if "stockCode" not in ln:
                for alias in ("productCode", "itemCode", "code"):
                    if ln.get(alias):
                        ln["stockCode"] = ln.pop(alias)
                        break
            if "qty" not in ln and ln.get("quantity") is not None:
                ln["qty"] = ln.pop("quantity")
            if doc_type == "adjustment" and not ln.get("location") and default_loc:
                ln["location"] = default_loc

            s_code = ln.get("stockCode")
            if s_code:
                prod_ok = False
                try:
                    prod = await self.view_product(str(s_code))
                    p_inner = prod.get("product") if isinstance(prod.get("product"), dict) else prod
                    if isinstance(p_inner, dict) and (p_inner.get("productCode") or p_inner.get("productName")):
                        prod_ok = True
                        if not ln.get("description") and p_inner.get("productName"):
                            ln["description"] = p_inner["productName"]
                except AutoCountAPIError:
                    pass
                if not prod_ok and ln.get("description"):
                    try:
                        found = await self.find_products(
                            search_text=str(ln["description"]), page=1, limit=5
                        )
                        matches = found.get("data", [])
                        if len(matches) == 1:
                            m_inner = (
                                matches[0].get("product")
                                if isinstance(matches[0].get("product"), dict)
                                else matches[0]
                            )
                            real_code = m_inner.get("productCode")
                            if real_code:
                                ln["stockCode"] = real_code
                                prod_ok = True
                    except AutoCountAPIError:
                        pass
                if not prod_ok:
                    ln["_invalid_product"] = str(s_code)
            enriched_lines.append(ln)

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        missing: list[str] = []
        if doc_type == "transfer":
            if not h.get("fromLocation"):
                missing.append("fromLocation")
            if not h.get("toLocation"):
                missing.append("toLocation")
        if not enriched_lines:
            missing.append("at least 1 line item")
        for idx, ln in enumerate(enriched_lines, start=1):
            bad_prod = ln.pop("_invalid_product", None)
            if bad_prod:
                missing.append(f"line {idx} product '{bad_prod}' does not exist in AutoCount")
            elif not ln.get("stockCode"):
                missing.append(f"line {idx} stockCode")
            if doc_type == "adjustment" and not ln.get("location"):
                missing.append(f"line {idx} location (e.g. HQ)")
            try:
                qty_val = float(ln.get("qty") or 0)
            except (TypeError, ValueError):
                qty_val = 0.0
            if qty_val == 0:
                missing.append(f"line {idx} non-zero quantity (qty)")
        return h, enriched_lines, missing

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
        h, enriched_lines, _ = await self.prepare_stock_document(doc_type, header, lines)
        return await self._create_document(path, h, enriched_lines, auto_fill=auto_fill)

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

    async def prepare_sales_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Auto-fill required sales header/line fields from AutoCount master data and report any still-missing fields."""
        h = dict(header)
        if "debtorCode" not in h and h.get("customerCode"):
            h["debtorCode"] = h.pop("customerCode")
        if "debtorCode" not in h and h.get("code"):
            h["debtorCode"] = h.pop("code")
        h.setdefault("docDate", date.today().isoformat())

        debtor_code = h.get("debtorCode")
        customer_not_found = False
        if debtor_code:
            try:
                cust = await self.view_customer(str(debtor_code))
                if isinstance(cust, dict):
                    h.setdefault("debtorName", cust.get("companyName"))
                    if cust.get("creditTerm"):
                        h.setdefault("creditTerm", cust["creditTerm"])
                    if cust.get("currencyCode"):
                        h.setdefault("currencyCode", cust["currencyCode"])
                    if cust.get("emailAddress"):
                        h.setdefault("email", cust["emailAddress"])
            except AutoCountAPIError:
                customer_not_found = True

        h.setdefault("currencyCode", "MYR")

        if not h.get("salesLocation"):
            try:
                locs = await self.find_lookup_data("location", page=1, limit=50)
                loc_rows = locs.get("data", [])
                default_loc = next(
                    (r.get("location") for r in loc_rows if r.get("isDefault") and r.get("location")),
                    None,
                )
                if not default_loc and len(loc_rows) == 1:
                    default_loc = loc_rows[0].get("location")
                if default_loc:
                    h["salesLocation"] = default_loc
            except AutoCountAPIError:
                pass

        default_sales_acc: str | None = None
        if any(not line.get("accNo") for line in lines):
            try:
                accs = await self.find_accounts(
                    page=1, limit=10, leaf_only=True, account_types=["sales"]
                )
                acc_rows = accs.get("data", [])
                if acc_rows:
                    default_sales_acc = acc_rows[0].get("accNo") or acc_rows[0].get("accountNo")
            except AutoCountAPIError:
                pass
            if not default_sales_acc:
                default_sales_acc = "500-0000"

        enriched_lines: list[dict[str, Any]] = []
        for line in lines:
            ln = dict(line)
            if "productCode" not in ln and ln.get("itemCode"):
                ln["productCode"] = ln.pop("itemCode")
            if "productCode" not in ln and ln.get("code"):
                ln["productCode"] = ln.pop("code")
            if "qty" not in ln and ln.get("quantity") is not None:
                ln["qty"] = ln.pop("quantity")
            if "unitPrice" not in ln and ln.get("price") is not None:
                ln["unitPrice"] = ln.pop("price")
            if "unit" not in ln and ln.get("uom"):
                ln["unit"] = ln.pop("uom")
            if not ln.get("accNo") and default_sales_acc:
                ln["accNo"] = default_sales_acc

            p_code = ln.get("productCode")
            if p_code:
                prod_ok = False
                try:
                    prod = await self.view_product(str(p_code))
                    p_inner = prod.get("product") if isinstance(prod.get("product"), dict) else prod
                    if isinstance(p_inner, dict) and (p_inner.get("productCode") or p_inner.get("productName")):
                        prod_ok = True
                        if not ln.get("description") and p_inner.get("productName"):
                            ln["description"] = p_inner["productName"]
                        if not ln.get("unit") and p_inner.get("unit"):
                            ln["unit"] = p_inner["unit"]
                        if ln.get("unitPrice") is None and p_inner.get("price") is not None:
                            ln["unitPrice"] = p_inner["price"]
                        elif ln.get("unitPrice") is not None and p_inner.get("price") is not None:
                            try:
                                if abs(float(ln["unitPrice"]) - float(p_inner["price"])) > 0.01:
                                    ln["_price_warning"] = (
                                        f"Price mismatch on {p_code}: input RM{float(ln['unitPrice']):.2f} "
                                        f"vs AutoCount catalog RM{float(p_inner['price']):.2f}"
                                    )
                            except (TypeError, ValueError):
                                pass
                except AutoCountAPIError:
                    pass

                if not prod_ok and ln.get("description"):
                    try:
                        found = await self.find_products(
                            search_text=str(ln["description"]), page=1, limit=5
                        )
                        matches = found.get("data", [])
                        if len(matches) == 1:
                            m_inner = (
                                matches[0].get("product")
                                if isinstance(matches[0].get("product"), dict)
                                else matches[0]
                            )
                            real_code = m_inner.get("productCode")
                            if real_code:
                                ln["productCode"] = real_code
                                if not ln.get("unit") and m_inner.get("unit"):
                                    ln["unit"] = m_inner["unit"]
                                if ln.get("unitPrice") is None and m_inner.get("price") is not None:
                                    ln["unitPrice"] = m_inner["price"]
                                prod_ok = True
                    except AutoCountAPIError:
                        pass

                if not prod_ok:
                    ln["_invalid_product"] = str(p_code)
            enriched_lines.append(ln)

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        warnings: list[str] = [str(ln.pop("_price_warning")) for ln in enriched_lines if ln.get("_price_warning")]
        if doc_type in ("quotation", "order", "invoice") and h.get("ref") and debtor_code:
            try:
                existing_docs = await self.find_sales_documents(doc_type, page=1, limit=20, customer_code=str(debtor_code))
                ref_u = str(h["ref"]).strip().upper()
                for row in existing_docs.get("data", []):
                    r_master = row.get("master") if isinstance(row.get("master"), dict) else row
                    if str(r_master.get("ref") or "").strip().upper() == ref_u:
                        warnings.append(f"Duplicate ref '{h['ref']}' already exists on {r_master.get('docNo')}")
                        break
            except Exception:
                pass
        p_codes = [str(ln["productCode"]) for ln in enriched_lines if ln.get("productCode")]
        if doc_type in ("quotation", "order", "invoice") and p_codes:
            try:
                bal_res = await self.check_stock_balance(p_codes, page=1)
                bal_map = {
                    str(b.get("productCode") or b.get("stockCode") or "").upper(): float(b.get("balanceQty") or b.get("qty") or 0)
                    for b in bal_res.get("data", []) if isinstance(b, dict)
                }
                for ln in enriched_lines:
                    pc = str(ln.get("productCode") or "").upper()
                    if pc in bal_map and float(ln.get("qty") or 0) > bal_map[pc]:
                        warnings.append(f"Low stock on {pc}: ordered {ln.get('qty')} > available {bal_map[pc]:g}")
            except Exception:
                pass
        if warnings:
            h["_warnings"] = warnings

        missing: list[str] = []
        if customer_not_found:
            missing.append(
                f"customer '{debtor_code}' does not exist in AutoCount yet (create the customer first)"
            )
        elif not h.get("debtorCode"):
            missing.append("customer (debtorCode)")
        if not h.get("debtorName"):
            missing.append("customer name (debtorName)")
        if not h.get("creditTerm"):
            missing.append("creditTerm (e.g. C.O.D.)")
        if not h.get("salesLocation"):
            missing.append("salesLocation (e.g. HQ)")
        if not enriched_lines:
            missing.append("at least 1 line item")
        for idx, ln in enumerate(enriched_lines, start=1):
            bad_prod = ln.pop("_invalid_product", None)
            if bad_prod:
                missing.append(f"line {idx} product '{bad_prod}' does not exist in AutoCount")
            if not ln.get("accNo"):
                missing.append(f"line {idx} sales account (accNo)")
            try:
                qty_val = float(ln.get("qty") or 0)
            except (TypeError, ValueError):
                qty_val = 0.0
            if qty_val <= 0:
                missing.append(f"line {idx} quantity > 0 (qty)")

        return h, enriched_lines, missing

    async def prepare_purchase_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Auto-fill required purchase header/line fields from AutoCount master data and report any still-missing fields."""
        h = dict(header)
        if "creditorCode" not in h and h.get("supplierCode"):
            h["creditorCode"] = h.pop("supplierCode")
        if "creditorCode" not in h and h.get("code"):
            h["creditorCode"] = h.pop("code")
        h.setdefault("docDate", date.today().isoformat())

        creditor_code = h.get("creditorCode")
        supplier_not_found = False
        if creditor_code:
            try:
                supp = await self.view_supplier(str(creditor_code))
                if isinstance(supp, dict):
                    h.setdefault("creditorName", supp.get("companyName"))
                    if supp.get("creditTerm"):
                        h.setdefault("creditTerm", supp["creditTerm"])
                    if supp.get("currencyCode"):
                        h.setdefault("currencyCode", supp["currencyCode"])
            except AutoCountAPIError:
                supplier_not_found = True

        h.setdefault("currencyCode", "MYR")

        if not h.get("purchaseLocation"):
            try:
                locs = await self.find_lookup_data("location", page=1, limit=50)
                loc_rows = locs.get("data", [])
                default_loc = next(
                    (r.get("location") for r in loc_rows if r.get("isDefault") and r.get("location")),
                    None,
                )
                if not default_loc and len(loc_rows) == 1:
                    default_loc = loc_rows[0].get("location")
                if default_loc:
                    h["purchaseLocation"] = default_loc
            except AutoCountAPIError:
                pass

        needs_acc_no = doc_type in ("invoice", "return")
        default_purchase_acc: str | None = None
        if needs_acc_no and any(not line.get("accNo") for line in lines):
            try:
                accs = await self.find_accounts(
                    page=1,
                    limit=10,
                    leaf_only=True,
                    account_types=["cost_of_goods_sold", "expenses"],
                )
                acc_rows = accs.get("data", [])
                if acc_rows:
                    default_purchase_acc = acc_rows[0].get("accNo") or acc_rows[0].get("accountNo")
            except AutoCountAPIError:
                pass

        enriched_lines: list[dict[str, Any]] = []
        for line in lines:
            ln = dict(line)
            if "productCode" not in ln and ln.get("itemCode"):
                ln["productCode"] = ln.pop("itemCode")
            if "productCode" not in ln and ln.get("code"):
                ln["productCode"] = ln.pop("code")
            if "qty" not in ln and ln.get("quantity") is not None:
                ln["qty"] = ln.pop("quantity")
            if "unitPrice" not in ln and ln.get("price") is not None:
                ln["unitPrice"] = ln.pop("price")
            if "unit" not in ln and ln.get("uom"):
                ln["unit"] = ln.pop("uom")
            if needs_acc_no and not ln.get("accNo") and default_purchase_acc:
                ln["accNo"] = default_purchase_acc

            p_code = ln.get("productCode")
            if p_code:
                prod_ok = False
                try:
                    prod = await self.view_product(str(p_code))
                    p_inner = prod.get("product") if isinstance(prod.get("product"), dict) else prod
                    if isinstance(p_inner, dict) and (p_inner.get("productCode") or p_inner.get("productName")):
                        prod_ok = True
                        if not ln.get("description") and p_inner.get("productName"):
                            ln["description"] = p_inner["productName"]
                        if not ln.get("unit") and p_inner.get("unit"):
                            ln["unit"] = p_inner["unit"]
                        if ln.get("unitPrice") is None and p_inner.get("price") is not None:
                            ln["unitPrice"] = p_inner["price"]
                        elif ln.get("unitPrice") is not None and p_inner.get("price") is not None:
                            try:
                                if abs(float(ln["unitPrice"]) - float(p_inner["price"])) > 0.01:
                                    ln["_price_warning"] = (
                                        f"Price mismatch on {p_code}: input RM{float(ln['unitPrice']):.2f} "
                                        f"vs AutoCount catalog RM{float(p_inner['price']):.2f}"
                                    )
                            except (TypeError, ValueError):
                                pass
                except AutoCountAPIError:
                    pass

                if not prod_ok and ln.get("description"):
                    try:
                        found = await self.find_products(
                            search_text=str(ln["description"]), page=1, limit=5
                        )
                        matches = found.get("data", [])
                        if len(matches) == 1:
                            m_inner = (
                                matches[0].get("product")
                                if isinstance(matches[0].get("product"), dict)
                                else matches[0]
                            )
                            real_code = m_inner.get("productCode")
                            if real_code:
                                ln["productCode"] = real_code
                                if not ln.get("unit") and m_inner.get("unit"):
                                    ln["unit"] = m_inner["unit"]
                                if ln.get("unitPrice") is None and m_inner.get("price") is not None:
                                    ln["unitPrice"] = m_inner["price"]
                                prod_ok = True
                    except AutoCountAPIError:
                        pass

                if not prod_ok:
                    ln["_invalid_product"] = str(p_code)
            enriched_lines.append(ln)

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        missing: list[str] = []
        if supplier_not_found:
            missing.append(
                f"supplier '{creditor_code}' does not exist in AutoCount yet (create the supplier first)"
            )
        elif not h.get("creditorCode"):
            missing.append("supplier (creditorCode)")
        if not h.get("creditorName"):
            missing.append("supplier name (creditorName)")
        if not h.get("creditTerm"):
            missing.append("creditTerm (e.g. C.O.D.)")
        if not h.get("purchaseLocation"):
            missing.append("purchaseLocation (e.g. HQ)")
        if not enriched_lines:
            missing.append("at least 1 line item")
        for idx, ln in enumerate(enriched_lines, start=1):
            bad_prod = ln.pop("_invalid_product", None)
            if bad_prod:
                missing.append(f"line {idx} product '{bad_prod}' does not exist in AutoCount")
            if needs_acc_no and not ln.get("accNo"):
                missing.append(f"line {idx} purchase account (accNo)")
            try:
                qty_val = float(ln.get("qty") or 0)
            except (TypeError, ValueError):
                qty_val = 0.0
            if qty_val <= 0:
                missing.append(f"line {idx} quantity > 0 (qty)")

        return h, enriched_lines, missing

    async def prepare_payment_voucher(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        payment_details: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        """Auto-fill required CashBookEntry (/payment) fields and report any missing fields."""
        h = dict(header)
        h.setdefault("docDate", date.today().isoformat())
        h.setdefault("currencyCode", "MYR")
        if not h.get("currencyRate") or float(h.get("currencyRate") or 0) <= 0:
            h["currencyRate"] = 1
        if not h.get("toTaxCurrencyRate") or float(h.get("toTaxCurrencyRate") or 0) <= 0:
            h["toTaxCurrencyRate"] = 1

        # Normalize docType: OR (Official Receipt) vs PV (Payment Voucher)
        raw_dt = str(h.get("docType") or h.get("type") or "").strip().upper()
        if raw_dt in ("OR", "RECEIPT", "OFFICIAL_RECEIPT", "RC"):
            h["docType"] = "OR"
        elif raw_dt in ("PV", "PAYMENT", "PAYMENT_VOUCHER"):
            h["docType"] = "PV"
        elif not raw_dt:
            line_accs = [str(ln.get("accNo") or ln.get("creditorCode") or "").strip() for ln in (lines or [])]
            if h.get("debtorCode") or h.get("customerCode") or any(a.startswith("300-") for a in line_accs):
                h["docType"] = "OR"
            elif h.get("creditorCode") or h.get("supplierCode") or any(a.startswith("400-") for a in line_accs):
                h["docType"] = "PV"
            else:
                h["docType"] = "OR"

        # Normalize payment_details and infer journalType / paymentMethod
        p_details = [dict(pd) for pd in (payment_details or [])]
        if not p_details and h.get("paymentMethod"):
            p_details = [{"paymentMethod": h.get("paymentMethod")}]

        method_hint = str(
            (p_details[0].get("paymentMethod") if p_details else "")
            or h.get("journalType")
            or h.get("paymentMethod")
            or ""
        ).strip()

        raw_jt = str(h.get("journalType") or "").strip().upper()
        if raw_jt not in ("BANK", "CASH"):
            h["journalType"] = "CASH" if "CASH" in method_hint.upper() else "BANK"

        # Look up valid payment methods from AutoCount to match exact casing/code
        matched_method: str | None = None
        valid_pm_map: dict[str, str] = {}
        try:
            pm_res = await self.find_lookup_data("payment_method", page=1, limit=50)
            pm_rows = pm_res.get("data", [])
            for row in pm_rows:
                pm_name = str(row.get("paymentMethod") or "").strip()
                if not pm_name:
                    continue
                valid_pm_map[pm_name.lower()] = pm_name
                if method_hint and pm_name.lower() == method_hint.lower():
                    matched_method = pm_name
                if not matched_method and h["journalType"] == "CASH" and "cash" in pm_name.lower():
                    matched_method = pm_name
                if not matched_method and h["journalType"] == "BANK" and "bank" in pm_name.lower():
                    matched_method = pm_name
            if not matched_method and pm_rows:
                matched_method = str(pm_rows[0].get("paymentMethod") or "").strip() or None
        except AutoCountAPIError:
            pass

        enriched_lines: list[dict[str, Any]] = []
        total_amt = 0.0
        for ln in (lines or []):
            row = dict(ln)
            if "accNo" not in row and row.get("debtorCode"):
                row["accNo"] = row.pop("debtorCode")
            if "accNo" not in row and row.get("creditorCode"):
                row["accNo"] = row.pop("creditorCode")
            if "amount" not in row and row.get("amt") is not None:
                row["amount"] = row.pop("amt")
            if "amount" not in row and row.get("paymentAmt") is not None:
                row["amount"] = row.pop("paymentAmt")
            try:
                amt = float(row.get("amount") or 0)
            except (TypeError, ValueError):
                amt = 0.0
            total_amt += amt
            enriched_lines.append(row)

        if not p_details:
            p_details = [{}]
        for pd in p_details:
            raw_pm = str(pd.get("paymentMethod") or "").strip()
            if not raw_pm:
                pd["paymentMethod"] = matched_method or ("CASH" if h["journalType"] == "CASH" else "BANK")
            elif valid_pm_map:
                if raw_pm.lower() in valid_pm_map:
                    pd["paymentMethod"] = valid_pm_map[raw_pm.lower()]
                elif matched_method:
                    pd["paymentMethod"] = matched_method
            if pd.get("paymentAmt") is None and total_amt > 0:
                pd["paymentAmt"] = total_amt

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        missing: list[str] = []
        if not h.get("docType"):
            missing.append("docType ('OR' for receipt or 'PV' for payment)")
        if not h.get("journalType"):
            missing.append("journalType ('CASH' or 'BANK')")
        if not enriched_lines:
            missing.append("at least 1 line item with accNo and amount")
        for idx, row in enumerate(enriched_lines, start=1):
            if not row.get("accNo"):
                missing.append(f"line {idx} account/party code (accNo)")
            try:
                a_val = float(row.get("amount") or 0)
            except (TypeError, ValueError):
                a_val = 0.0
            if a_val <= 0:
                missing.append(f"line {idx} amount > 0")
        for idx, pd in enumerate(p_details, start=1):
            if not pd.get("paymentMethod"):
                missing.append(f"payment detail {idx} paymentMethod (e.g. CASH or BANK)")

        return h, enriched_lines, p_details, missing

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
        h, enriched_lines, _ = await self.prepare_sales_document(doc_type, header, lines)
        h.pop("_warnings", None)
        res = await self._create_document(path, h, enriched_lines, auto_fill=auto_fill)

        doc_no = (
            (res.get("data") or {}).get("docNo")
            or ((res.get("data") or {}).get("master") or {}).get("docNo")
            or h.get("docNo")
        )
        if not doc_no and res.get("location"):
            m = re.search(r"docNo=([^&]+)", str(res["location"]))
            if m:
                doc_no = m.group(1)
        if not doc_no and h.get("debtorCode"):
            try:
                found = await self.find_sales_documents(
                    doc_type,
                    page=1,
                    limit=20,
                    date_from=h.get("docDate"),
                    date_to=h.get("docDate"),
                    customer_code=str(h["debtorCode"]),
                )
                rows = found.get("data") or []
                if rows:
                    newest = max(rows, key=lambda r: int(r.get("docKey") or 0))
                    doc_no = newest.get("docNo")
            except AutoCountAPIError:
                pass
        if doc_no:
            res["docNo"] = doc_no
        return res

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
        h, enriched_lines, _ = await self.prepare_purchase_document(doc_type, header, lines)
        res = await self._create_document(path, h, enriched_lines, auto_fill=auto_fill)

        doc_no = (
            (res.get("data") or {}).get("docNo")
            or ((res.get("data") or {}).get("master") or {}).get("docNo")
            or h.get("docNo")
        )
        if not doc_no and res.get("location"):
            m = re.search(r"docNo=([^&]+)", str(res["location"]))
            if m:
                doc_no = m.group(1)
        if not doc_no and h.get("creditorCode"):
            try:
                found = await self.find_purchase_documents(
                    doc_type,
                    page=1,
                    limit=20,
                    date_from=h.get("docDate"),
                    date_to=h.get("docDate"),
                    supplier_code=str(h["creditorCode"]),
                )
                rows = found.get("data") or []
                if rows:
                    newest = max(rows, key=lambda r: int(r.get("docKey") or 0))
                    doc_no = newest.get("docNo")
            except AutoCountAPIError:
                pass
        if doc_no:
            res["docNo"] = doc_no
        return res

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
        h, enriched_lines, enriched_pds, _ = await self.prepare_payment_voucher(
            header, lines, payment_details
        )
        res = await self._create_document(
            "/payment",
            h,
            enriched_lines,
            auto_fill=auto_fill,
            payment_details=enriched_pds,
        )
        doc_no = (
            (res.get("data") or {}).get("docNo")
            or ((res.get("data") or {}).get("master") or {}).get("docNo")
            or h.get("docNo")
        )
        if not doc_no and res.get("location"):
            m = re.search(r"docNo=([^&]+)", str(res["location"]))
            if m:
                doc_no = m.group(1)
        if doc_no:
            res["docNo"] = doc_no
        return res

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

    async def prepare_journal_entry(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Auto-fill required JournalEntry fields and report any missing fields."""
        h = dict(header)
        h.setdefault("docDate", date.today().isoformat())
        h.setdefault("currencyCode", "MYR")
        raw_jt = str(h.get("journalType") or "").strip().upper()
        if raw_jt not in ("BANK", "CASH"):
            h["journalType"] = "BANK"

        enriched_lines: list[dict[str, Any]] = []
        for ln in lines:
            row = dict(ln)
            if "dr" not in row and row.get("debit") is not None:
                row["dr"] = row.pop("debit")
            if "cr" not in row and row.get("credit") is not None:
                row["cr"] = row.pop("credit")
            enriched_lines.append(row)

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        missing: list[str] = []
        if not enriched_lines:
            missing.append("at least 2 balanced journal lines (dr/cr)")
        for idx, row in enumerate(enriched_lines, start=1):
            if not row.get("accNo"):
                missing.append(f"line {idx} account code (accNo)")
        return h, enriched_lines, missing

    async def create_journal_entry(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        h, enriched_lines, _ = await self.prepare_journal_entry(header, lines)
        validate_journal_balanced(enriched_lines)
        return await self._create_document(
            "/journalentry", h, enriched_lines, auto_fill=auto_fill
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

    async def prepare_settlement(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """Auto-fill required KnockOffEntry fields and report any missing fields."""
        h = dict(header)
        if "accNo" not in h:
            for alias in ("debtorCode", "creditorCode", "customerCode", "supplierCode"):
                if h.get(alias):
                    h["accNo"] = h.pop(alias)
                    break
        h.setdefault("docDate", date.today().isoformat())

        doc_type_aliases = {
            "IV": "IV",
            "INVOICE": "IV",
            "SALES_INVOICE": "IV",
            "SALES INVOICE": "IV",
            "CN": "CN",
            "CREDIT_NOTE": "CN",
            "CREDIT NOTE": "CN",
            "CREDITNOTE": "CN",
            "OR": "OR",
            "RECEIPT": "OR",
            "OFFICIAL_RECEIPT": "OR",
            "OFFICIAL RECEIPT": "OR",
            "RC": "OR",
            "PV": "PV",
            "PAYMENT": "PV",
            "PAYMENT_VOUCHER": "PV",
            "PAYMENT VOUCHER": "PV",
            "PI": "PI",
            "PURCHASE_INVOICE": "PI",
            "PURCHASE INVOICE": "PI",
            "PR": "PR",
            "PURCHASE_RETURN": "PR",
            "PURCHASE RETURN": "PR",
            "JE": "JE",
            "JOURNAL": "JE",
            "JOURNAL_ENTRY": "JE",
        }
        enriched_lines: list[dict[str, Any]] = []
        for ln in lines:
            row = dict(ln)
            if "knockOffAmount" not in row and row.get("amount") is not None:
                row["knockOffAmount"] = row.pop("amount")
            raw_dt = str(row.get("docType") or "").strip().upper()
            if raw_dt in doc_type_aliases:
                row["docType"] = doc_type_aliases[raw_dt]
            elif row.get("docNo"):
                u = str(row["docNo"]).strip().upper()
                if u.startswith("I-") or u.startswith("IV"):
                    row["docType"] = "IV"
                elif u.startswith("CN"):
                    row["docType"] = "CN"
                elif u.startswith("OR"):
                    row["docType"] = "OR"
                elif u.startswith("PV"):
                    row["docType"] = "PV"
                elif u.startswith("PI"):
                    row["docType"] = "PI"
                elif u.startswith("PR"):
                    row["docType"] = "PR"
                elif u.startswith("JE"):
                    row["docType"] = "JE"
            enriched_lines.append(row)

        if any(ln.get("taxCode") for ln in enriched_lines):
            try:
                tc_res = await self.find_lookup_data("tax_code", page=1, limit=50)
                valid_tc = {
                    str(r.get("taxCode") or "").strip().upper(): str(r.get("taxCode")).strip()
                    for r in tc_res.get("data", [])
                    if isinstance(r, dict) and r.get("taxCode")
                }
                for ln in enriched_lines:
                    raw_tc = str(ln.get("taxCode") or "").strip().upper()
                    if raw_tc in valid_tc:
                        ln["taxCode"] = valid_tc[raw_tc]
                    else:
                        ln.pop("taxCode", None)
            except AutoCountAPIError:
                pass

        missing: list[str] = []
        if not h.get("accNo"):
            missing.append("customer/supplier code (accNo)")
        if not enriched_lines:
            missing.append("at least 1 document line to knock off")
        for idx, row in enumerate(enriched_lines, start=1):
            if not row.get("docNo"):
                missing.append(f"line {idx} docNo")
            if not row.get("docType"):
                missing.append(f"line {idx} docType (e.g. IV, OR, CN, PI, PV)")

        header_src = next(
            (str(h.get(k)).strip() for k in ("paymentDocNo", "sourceDocNo", "docNo") if h.get(k) and str(h.get(k)).strip().upper().startswith(("OR", "PV", "CN"))),
            None,
        )
        if header_src and not any(str(r.get("docNo") or "").strip().upper() == header_src.upper() for r in enriched_lines):
            enriched_lines.append({"docNo": header_src, "docType": header_src[:2].upper()})

        if h.get("accNo") and enriched_lines and not missing:
            try:
                raw_out = await self._request(
                    "GET",
                    "/knockoffentry/outstandingtransactions",
                    params={"accNo": h["accNo"], "docDate": h["docDate"]},
                )
                items = (
                    raw_out
                    if isinstance(raw_out, list)
                    else (raw_out.get("items") or raw_out.get("data") or raw_out.get("results") or [])
                    if isinstance(raw_out, dict)
                    else []
                )
                out_map: dict[str, tuple[float, str, float]] = {}
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    dno = str(it.get("docNo") or it.get("DocNo") or "").strip().upper()
                    if not dno:
                        continue
                    amt = it.get("outstanding")
                    if amt is None:
                        amt = it.get("outstandingAmount")
                    raw_amt = float(it.get("amount") or 0)
                    sign = -1.0 if raw_amt < 0 else 1.0
                    if amt is None and it.get("amount") is not None:
                        amt = max(0.0, abs(raw_amt) - abs(float(it.get("knockOffAmount") or 0)))
                    src_type = str(it.get("sourceType") or it.get("docType") or "").strip().upper()
                    if amt is not None:
                        out_map[dno] = (abs(float(amt)), src_type, sign)
                positive_reqs = [abs(float(r.get("knockOffAmount") or 0)) for r in enriched_lines if abs(float(r.get("knockOffAmount") or 0)) > 0]
                fallback_req = positive_reqs[0] if positive_reqs else None
                for row in enriched_lines:
                    dno = str(row.get("docNo") or "").strip().upper()
                    if dno not in out_map:
                        missing.append(
                            f"{row.get('docNo')} has RM0.00 unapplied balance in AutoCount knock-off list "
                            "(already knocked off, or recorded as a direct Cash Book entry)"
                        )
                    else:
                        avail, src_type, sign = out_map[dno]
                        if src_type:
                            row["docType"] = src_type[:2]
                        req_abs = abs(float(row.get("knockOffAmount") or 0))
                        if avail <= 0:
                            missing.append(f"{row.get('docNo')} has RM0.00 outstanding (already settled/knocked off)")
                        elif req_abs <= 0:
                            amt_abs = min(avail, fallback_req) if fallback_req else avail
                            row["knockOffAmount"] = sign * amt_abs
                        elif req_abs > avail + 1e-6:
                            missing.append(
                                f"{row.get('docNo')} knockOffAmount ({req_abs:.2f}) exceeds outstanding ({avail:.2f})"
                            )
                        else:
                            row["knockOffAmount"] = sign * req_abs
            except Exception:
                pass

        for idx, row in enumerate(enriched_lines, start=1):
            if row.get("docNo") and row.get("docType") and abs(float(row.get("knockOffAmount") or 0)) <= 0 and not missing:
                missing.append(f"line {idx} ({row.get('docNo')}) knockOffAmount must be non-zero")
        if enriched_lines and not missing:
            net_sum = sum(float(r.get("knockOffAmount") or 0) for r in enriched_lines)
            if abs(net_sum) > 0.01:
                missing.append(
                    f"settlement lines do not balance (net {net_sum:+.2f}); include both the invoice and the receipt/credit note"
                )

        return h, enriched_lines, missing

    async def create_settlement(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> dict[str, Any]:
        h, enriched_lines, _ = await self.prepare_settlement(header, lines)
        return await self._create_document("/knockoffentry", h, enriched_lines)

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

    # --- Phase 3: Destructive (Void) methods & accounting guards ---

    @staticmethod
    def _validate_void_reason(reason: str) -> str:
        clean = (reason or "").strip()
        if not clean:
            raise ValueError("A void reason is mandatory.")
        if len(clean) > 300:
            raise ValueError("Void reason cannot exceed 300 characters.")
        return clean

    async def check_void_allowed(
        self,
        get_path: str,
        doc_no: str,
        *,
        knockoff_path: str | None = None,
    ) -> None:
        """Reject voiding if document is already cancelled, e-invoiced, or settled."""
        doc = await self._request("GET", get_path, params={"docNo": doc_no})
        master = doc.get("master") if isinstance(doc.get("master"), dict) else doc
        if isinstance(master, dict):
            if master.get("cancelled"):
                raise ValueError(f"Document '{doc_no}' is already cancelled.")
            einvoice_status = str(master.get("eInvoiceStatus") or "").strip().lower()
            if einvoice_status in ("valid", "submitted", "validated"):
                raise ValueError(
                    f"Document '{doc_no}' has e-Invoice status '{master.get('eInvoiceStatus')}'. "
                    "Cancel in LHDN MyInvois within 72 hours or issue a Credit Note instead."
                )
        if knockoff_path:
            try:
                ko = await self._request("GET", knockoff_path, params={"docNo": doc_no})
                rows, _ = _extract_list(ko)
                if not rows and isinstance(ko, dict) and (ko.get("knockOffDocNo") or ko.get("knockOffAmount")):
                    rows = [ko]
                if rows:
                    raise ValueError(
                        f"Document '{doc_no}' has existing payments/settlements. "
                        "Void or un-knock-off the settlement first."
                    )
            except AutoCountAPIError as exc:
                if exc.status_code != 404:
                    raise

    async def _void_document(
        self,
        base_path: str,
        doc_no: str,
        reason: str,
        *,
        check_knockoff: bool = False,
    ) -> dict[str, Any]:
        clean_reason = self._validate_void_reason(reason)
        ko_path = f"{base_path}/knockoffdetails" if check_knockoff else None
        await self.check_void_allowed(base_path, doc_no, knockoff_path=ko_path)
        res = await self._write_request(
            "POST",
            f"{base_path}/void",
            params={"docNo": doc_no},
            json_body={"voidReason": clean_reason},
        )
        res["docNo"] = doc_no
        res["voidReason"] = clean_reason
        return res

    async def cancel_stock_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        path = STOCK_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported stock doc_type '{doc_type}'. Expected: adjustment, transfer."
            )
        return await self._void_document(path, doc_no, reason, check_knockoff=False)

    async def cancel_sales_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        path = SALES_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported sales doc_type '{doc_type}'. Expected: quotation, invoice, credit_note."
            )
        return await self._void_document(
            path, doc_no, reason, check_knockoff=(doc_type != "quotation")
        )

    async def cancel_purchase_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        path = PURCHASE_VIEW_ENDPOINTS.get(doc_type)
        if not path:
            raise ValueError(
                f"Unsupported purchase doc_type '{doc_type}'. Expected: order, invoice, return."
            )
        return await self._void_document(
            path, doc_no, reason, check_knockoff=(doc_type != "order")
        )

    async def cancel_payment_voucher(
        self, doc_no: str, reason: str
    ) -> dict[str, Any]:
        return await self._void_document("/payment", doc_no, reason, check_knockoff=True)

    async def cancel_journal_entry(
        self, doc_no: str, reason: str
    ) -> dict[str, Any]:
        return await self._void_document(
            "/journalentry", doc_no, reason, check_knockoff=True
        )
