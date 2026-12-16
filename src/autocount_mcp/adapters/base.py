"""Abstract provider adapter interface for accounting backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AccountingAdapter(ABC):
    """Provider-agnostic interface for Phase 1 read-only accounting tools."""

    @abstractmethod
    async def view_company_profile(self) -> dict[str, Any]:
        """Return sanitized company profile."""

    @abstractmethod
    async def find_lookup_data(
        self,
        lookup_type: str,
        *,
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        leaf_only: bool | None = None,
        doc_type: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List reference/lookup data."""

    @abstractmethod
    async def find_accounts(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        search_text: str | None = None,
        leaf_only: bool | None = None,
        account_types: list[str] | None = None,
        special_account_types: list[str] | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search chart of accounts."""

    @abstractmethod
    async def find_customers(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List customers."""

    @abstractmethod
    async def view_customer(self, code: str) -> dict[str, Any]:
        """Get customer details by code."""

    @abstractmethod
    async def find_suppliers(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        active_only: bool | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List suppliers."""

    @abstractmethod
    async def view_supplier(self, code: str) -> dict[str, Any]:
        """Get supplier details by code."""

    @abstractmethod
    async def find_products(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        categories: list[str] | None = None,
        product_types: list[str] | None = None,
        statuses: list[str] | None = None,
        search_text: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List products."""

    @abstractmethod
    async def view_product(self, code: str) -> dict[str, Any]:
        """Get product details by code."""

    @abstractmethod
    async def check_stock_balance(
        self, codes: list[str], *, page: int = 1
    ) -> dict[str, Any]:
        """Get stock balance for one or many product codes."""

    @abstractmethod
    async def find_sales_documents(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        customer_code: str | None = None,
        sales_agent: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List quotations, invoices, or credit notes (header summaries)."""

    @abstractmethod
    async def view_sales_document(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        """Get one sales document with lines."""

    @abstractmethod
    async def find_purchase_documents(
        self,
        doc_type: str,
        *,
        page: int = 1,
        limit: int = 20,
        date_from: str | None = None,
        date_to: str | None = None,
        doc_no: str | None = None,
        supplier_code: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List purchase orders, invoices, or returns (header summaries)."""

    @abstractmethod
    async def view_purchase_document(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        """Get one purchase document with lines."""

    @abstractmethod
    async def find_outstanding_items(
        self,
        account_no: str,
        doc_date: str,
        *,
        limit: int = 20,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """List open items for a customer or supplier account."""
