"""Read-only AutoCount Cloud sandbox probe.

Tests connectivity, pagination/page size, date/timezone formats, listing fields,
and discovers actual enum values (docType, journalType, productType, status,
documentStatus) from existing records without performing any writes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv


def _load_config() -> tuple[str, str, str, str]:
    load_dotenv()
    base_url = os.getenv(
        "AUTOCOUNT_BASE_URL", "https://accounting-api.autocountcloud.com"
    ).rstrip("/")
    key_id = os.getenv("AUTOCOUNT_KEY_ID", "").strip()
    api_key = os.getenv("AUTOCOUNT_API_KEY", "").strip()
    book_id = os.getenv("AUTOCOUNT_ACCOUNT_BOOK_ID", "").strip()

    if book_id and base_url.endswith(f"/{book_id}"):
        base_url = base_url[: -(len(book_id) + 1)]

    missing = [
        name
        for name, val in [
            ("AUTOCOUNT_KEY_ID", key_id),
            ("AUTOCOUNT_API_KEY", api_key),
            ("AUTOCOUNT_ACCOUNT_BOOK_ID", book_id),
        ]
        if not val or val.startswith("your-")
    ]
    if missing:
        print(
            f"ERROR: Missing or placeholder env vars in .env: {', '.join(missing)}",
            file=sys.stderr,
        )
        print(
            "Copy .env.example to .env and fill in your AutoCount credentials.",
            file=sys.stderr,
        )
        sys.exit(1)

    return base_url, key_id, api_key, book_id


def _extract_rows(payload: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Normalize list responses across dict-wrapped and bare-list endpoints."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)], {"shape": "list"}
    if isinstance(payload, dict):
        for key in ("data", "items", "records", "result", "list"):
            if isinstance(payload.get(key), list):
                meta = {k: v for k, v in payload.items() if k != key}
                meta["shape"] = f"dict.{key}"
                return [r for r in payload[key] if isinstance(r, dict)], meta
        return [payload], {"shape": "dict.single", "keys": list(payload.keys())}
    return [], {"shape": type(payload).__name__}


def _collect_distinct(rows: list[dict[str, Any]], fields: list[str]) -> dict[str, list[Any]]:
    found: dict[str, set[str]] = {f: set() for f in fields}
    for row in rows:
        for f in fields:
            if f in row and row[f] is not None:
                found[f].add(json.dumps(row[f], sort_keys=True))
    return {
        f: [json.loads(v) for v in sorted(vals)] for f, vals in found.items() if vals
    }


def main() -> None:
    base_url, key_id, api_key, book_id = _load_config()
    headers = {
        "Key-ID": key_id,
        "API-Key": api_key,
        "Accept": "application/json",
    }

    endpoints: list[tuple[str, str, dict[str, Any] | None, dict[str, Any] | None]] = [
        ("GET", "/companyprofile", None, None),
        ("GET", "/docnoformat/listing", {"page": 1}, None),
        ("GET", "/paymentmethod/listing", {"page": 1}, None),
        ("GET", "/taxentity/listing", {"page": 1}, None),
        ("GET", "/debtor/listing", {"page": 1}, None),
        ("GET", "/creditor/listing", {"page": 1}, None),
        ("POST", "/account/listing", {"page": 1}, {}),
        ("POST", "/product/listing", None, {"page": 1}),
        ("POST", "/invoice/listing", None, {"page": 1}),
        ("POST", "/quotation/listing", None, {"page": 1}),
        ("POST", "/purchaseorder/listing", None, {"page": 1}),
        ("POST", "/payment/listing", None, {"page": 1}),
        ("POST", "/journalentry/listing", None, {"page": 1}),
    ]

    enum_fields = [
        "docType",
        "journalType",
        "productType",
        "status",
        "documentStatus",
        "approvalStatus",
        "accType",
        "specialAccType",
        "eInvoiceStatus",
    ]
    date_fields = ["docDate", "dueDate", "createdDateTime", "lastModifiedDateTime"]

    report: dict[str, Any] = {"base_url": base_url, "endpoints": {}}

    with httpx.Client(base_url=f"{base_url}/{book_id}", headers=headers, timeout=30.0) as client:
        for method, path, params, body in endpoints:
            print(f"Probing {method} {path} ...", end=" ", flush=True)
            try:
                if method == "GET":
                    resp = client.get(path, params=params)
                else:
                    resp = client.post(path, params=params, json=body)
                print(f"{resp.status_code}")
            except httpx.HTTPError as exc:
                print(f"ERROR: {exc}")
                report["endpoints"][f"{method} {path}"] = {"error": str(exc)}
                continue

            entry: dict[str, Any] = {
                "status_code": resp.status_code,
                "headers": {
                    k: v
                    for k, v in resp.headers.items()
                    if k.lower().startswith(("x-", "content-type", "date"))
                },
            }

            if resp.status_code != 200:
                entry["error_body"] = resp.text[:500]
                report["endpoints"][f"{method} {path}"] = entry
                continue

            try:
                data = resp.json()
            except ValueError:
                entry["raw_text"] = resp.text[:500]
                report["endpoints"][f"{method} {path}"] = entry
                continue

            rows, meta = _extract_rows(data)
            entry["meta"] = meta
            entry["row_count"] = len(rows)

            if rows:
                sample = rows[0]
                entry["fields"] = list(sample.keys())
                if path == "/companyprofile":
                    entry["has_base64_fields"] = [
                        k for k in ("logo", "logoSmall", "image", "signature") if k in sample
                    ]
                    entry["home_currency"] = sample.get("homeCurrency")
                    entry["company_name"] = sample.get("companyName")
                entry["distinct_enums"] = _collect_distinct(rows, enum_fields)
                entry["sample_dates"] = {
                    f: sample[f] for f in date_fields if f in sample
                }

            report["endpoints"][f"{method} {path}"] = entry

    out_path = Path("probe_report.json")
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved full probe report to {out_path.resolve()}")

    print("\n=== Summary ===")
    for name, info in report["endpoints"].items():
        if "error" in info:
            print(f"  {name}: ERROR {info['error']}")
            continue
        if info["status_code"] != 200:
            print(f"  {name}: HTTP {info['status_code']}")
            continue
        enums = info.get("distinct_enums") or {}
        enum_str = f" | enums={enums}" if enums else ""
        print(
            f"  {name}: 200 OK | rows={info['row_count']} | meta={info['meta']}{enum_str}"
        )


if __name__ == "__main__":
    main()
