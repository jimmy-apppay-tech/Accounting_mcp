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

    # --- Remaining 20 Read methods ---

    @abstractmethod
    async def find_tax_entities(
        self, *, page: int = 1, limit: int = 20, fields: list[str] | None = None
    ) -> dict[str, Any]:
        """List tax entities."""

    @abstractmethod
    async def view_tax_entity(self, tax_entity_id: int) -> dict[str, Any]:
        """Get one tax entity."""

    @abstractmethod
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
        """List stock adjustments or transfers."""

    @abstractmethod
    async def view_stock_document(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        """Get one stock adjustment or transfer."""

    @abstractmethod
    async def view_sales_document_settlements(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        """Get knock-off settlements for a sales invoice or credit note."""

    @abstractmethod
    async def view_purchase_document_settlements(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        """Get knock-off settlements for a purchase invoice or return."""

    @abstractmethod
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
        """List payment or receipt vouchers."""

    @abstractmethod
    async def view_payment_voucher(self, doc_no: str) -> dict[str, Any]:
        """Get one payment or receipt voucher."""

    @abstractmethod
    async def view_payment_voucher_settlements(self, doc_no: str) -> dict[str, Any]:
        """Get knock-off settlements for a payment/receipt voucher."""

    @abstractmethod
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
        """List journal entries."""

    @abstractmethod
    async def view_journal_entry(self, doc_no: str) -> dict[str, Any]:
        """Get one journal entry."""

    @abstractmethod
    async def view_journal_entry_settlements(self, doc_no: str) -> dict[str, Any]:
        """Get knock-off settlements for a journal entry."""

    @abstractmethod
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
        """List knock-off settlement entries."""

    @abstractmethod
    async def view_settlement(self, doc_no: str) -> dict[str, Any]:
        """Get one knock-off settlement entry."""

    @abstractmethod
    async def report_sales_summary(
        self,
        date_from: str,
        date_to: str,
        *,
        group_by: str = "customer",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed sales summary report."""

    @abstractmethod
    async def report_purchase_summary(
        self,
        date_from: str,
        date_to: str,
        *,
        group_by: str = "supplier",
        currency_code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed purchase summary report."""

    @abstractmethod
    async def report_ageing(
        self,
        party_type: str,
        as_of: str,
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Server-computed receivable/payable ageing report."""

    @abstractmethod
    async def einvoice_view_status(self, doc_type: str, doc_no: str) -> dict[str, Any]:
        """Check e-Invoice status, UUID, and errors on an invoice or credit note."""

    @abstractmethod
    async def einvoice_check_readiness(
        self, doc_type: str, doc_no: str
    ) -> dict[str, Any]:
        """Read-only e-Invoice readiness check."""

    @abstractmethod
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
        """List invoices or credit notes not yet submitted to LHDN."""

    # --- Phase 2: Write methods ---

    @abstractmethod
    async def save_tax_entity(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        tax_entity_id: int | None = None,
    ) -> dict[str, Any]:
        """Create or edit a tax entity."""

    @abstractmethod
    async def save_customer(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a customer."""

    @abstractmethod
    async def save_supplier(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a supplier."""

    @abstractmethod
    async def save_product(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Create or edit a product."""

    @abstractmethod
    async def create_stock_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a stock adjustment or transfer."""

    @abstractmethod
    async def edit_stock_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a stock adjustment or transfer."""

    @abstractmethod
    async def create_sales_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a quotation, invoice, or credit note."""

    @abstractmethod
    async def edit_sales_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a quotation, invoice, or credit note."""

    @abstractmethod
    async def set_quotation_status(
        self,
        doc_no: str,
        document_status: int,
        *,
        lost_reason: str | None = None,
    ) -> dict[str, Any]:
        """Update quotation status."""

    @abstractmethod
    async def create_purchase_document(
        self,
        doc_type: str,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a purchase order, invoice, or return."""

    @abstractmethod
    async def edit_purchase_document(
        self,
        doc_type: str,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a purchase order, invoice, or return."""

    @abstractmethod
    async def set_purchase_order_status(
        self,
        doc_no: str,
        document_status: int,
    ) -> dict[str, Any]:
        """Update purchase order status."""

    @abstractmethod
    async def create_payment_voucher(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        payment_details: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a payment or receipt voucher."""

    @abstractmethod
    async def edit_payment_voucher(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
        payment_details: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a payment or receipt voucher."""

    @abstractmethod
    async def create_journal_entry(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
        *,
        auto_fill: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a journal entry."""

    @abstractmethod
    async def edit_journal_entry(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a journal entry."""

    @abstractmethod
    async def create_settlement(
        self,
        header: dict[str, Any],
        lines: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Create a knock-off settlement entry."""

    @abstractmethod
    async def edit_settlement(
        self,
        doc_no: str,
        *,
        header_changes: dict[str, Any] | None = None,
        lines: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Edit a knock-off settlement entry."""

    # --- Phase 3: Destructive (Void) methods ---

    @abstractmethod
    async def cancel_stock_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        """Void a stock adjustment or transfer."""

    @abstractmethod
    async def cancel_sales_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        """Void a quotation, invoice, or credit note."""

    @abstractmethod
    async def cancel_purchase_document(
        self, doc_type: str, doc_no: str, reason: str
    ) -> dict[str, Any]:
        """Void a purchase order, invoice, or return."""

    @abstractmethod
    async def cancel_payment_voucher(
        self, doc_no: str, reason: str
    ) -> dict[str, Any]:
        """Void a payment or receipt voucher."""

    @abstractmethod
    async def cancel_journal_entry(
        self, doc_no: str, reason: str
    ) -> dict[str, Any]:
        """Void a journal entry."""
