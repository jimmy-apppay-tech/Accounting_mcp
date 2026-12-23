"""Dynamic OpenAPI/Swagger required-field validator for AutoCount Cloud endpoints."""

from __future__ import annotations

from typing import Any

import httpx

SWAGGER_URL = "https://accounting-api.autocountcloud.com/swagger/v1/swagger.json"


class SwaggerValidator:
    """Fetches and caches AutoCount's swagger.json to validate POST payloads dynamically."""

    def __init__(self, swagger_url: str = SWAGGER_URL) -> None:
        self._url = swagger_url
        self._spec: dict[str, Any] | None = None
        self._attempted = False

    def load_from_dict(self, spec: dict[str, Any]) -> None:
        self._spec = spec
        self._attempted = True

    async def ensure_loaded(self) -> bool:
        if self._spec is not None:
            return True
        if self._attempted:
            return False
        self._attempted = True
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(self._url)
                if resp.status_code == 200:
                    self._spec = resp.json()
                    return True
        except Exception:
            pass
        return False

    def _resolve_schema(self, schema: dict[str, Any]) -> dict[str, Any]:
        if not self._spec or "$ref" not in schema:
            return schema
        name = str(schema["$ref"]).split("/")[-1]
        return self._spec.get("components", {}).get("schemas", {}).get(name, {})

    def validate_post(self, path: str, payload: dict[str, Any]) -> list[str]:
        """Return missing required fields for POST /{accountBookId}{path}, or [] if valid/unavailable."""
        if not self._spec:
            return []
        full_path = f"/{{accountBookId}}{path}" if not path.startswith("/{accountBookId}") else path
        op = self._spec.get("paths", {}).get(full_path, {}).get("post")
        if not op:
            return []
        rb = (
            op.get("requestBody", {})
            .get("content", {})
            .get("application/json", {})
            .get("schema", {})
        )
        root = self._resolve_schema(rb)
        props = root.get("properties") or {}
        missing: list[str] = []

        if "master" in props and "details" in props:
            master_data = payload.get("master") if isinstance(payload.get("master"), dict) else (payload.get("header") or {})
            master_schema = self._resolve_schema(props["master"])
            for req in master_schema.get("required") or []:
                if master_data.get(req) in (None, ""):
                    missing.append(f"master.{req}")

            details_data = payload.get("details") if isinstance(payload.get("details"), list) else (payload.get("lines") or [])
            detail_schema = self._resolve_schema((props["details"].get("items") or {}))
            detail_reqs = detail_schema.get("required") or []
            for idx, row in enumerate(details_data, start=1):
                if isinstance(row, dict):
                    for req in detail_reqs:
                        if row.get(req) in (None, ""):
                            missing.append(f"line {idx} {req}")
        else:
            for req in root.get("required") or []:
                if payload.get(req) in (None, ""):
                    missing.append(req)

        return missing
