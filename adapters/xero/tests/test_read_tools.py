"""Unit tests for Xero MCP Read tools."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools_read import EXCLUDED_TOOLS, READ_TOOLS, UnsupportedError


def test_read_tools_count():
    assert len(READ_TOOLS) == 32


def test_excluded_tools_count():
    assert len(EXCLUDED_TOOLS) == 9


@pytest.mark.parametrize("kind", ["location", "sales_agent"])
def test_setup_find_lookup_data_unsupported(kind):
    client = MagicMock()
    with pytest.raises(UnsupportedError):
        READ_TOOLS["setup_find_lookup_data"](client, {"type": kind})


def test_stock_check_balance_location_unsupported():
    client = MagicMock()
    with pytest.raises(UnsupportedError):
        READ_TOOLS["stock_check_balance"](client, {"location": "WH1"})


def test_setup_view_tax_entity():
    client = MagicMock()
    client.request.return_value = {"TaxRates": [{"TaxType": "OUTPUT", "Name": "GST", "EffectiveRate": 6.0, "Status": "ACTIVE"}]}
    res = READ_TOOLS["setup_view_tax_entity"](client, {"tax_type": "OUTPUT"})
    assert res["tax_type"] == "OUTPUT"
    assert res["effective_rate"] == 6.0


def test_report_sales_and_purchase_summary():
    client = MagicMock()
    client.request.return_value = {"Invoices": [{"Total": 100.0, "AmountDue": 40.0}, {"Total": 50.0, "AmountDue": 0.0}]}
    sales = READ_TOOLS["report_sales_summary"](client, {})
    assert sales == {"document_count": 2, "total_amount": 150.0, "outstanding_amount": 40.0}
    purchase = READ_TOOLS["report_purchase_summary"](client, {})
    assert purchase == {"document_count": 2, "total_amount": 150.0, "outstanding_amount": 40.0}


def test_ledger_find_outstanding_items():
    client = MagicMock()
    client.request.return_value = {"Invoices": [{"InvoiceNumber": "INV-001", "AmountDue": 25.0, "Total": 100.0, "Contact": {"Name": "Acme"}}]}
    res = READ_TOOLS["ledger_find_outstanding_items"](client, {"party_type": "customer"})
    assert res["total_count"] == 1
    assert res["data"][0]["doc_no"] == "INV-001"
