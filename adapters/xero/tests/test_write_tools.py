"""Unit tests for Xero MCP Write tools."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools_write import WRITE_TOOLS


def test_write_tools_count():
    assert len(WRITE_TOOLS) == 16


def test_dry_run_preview_and_confirmation_token():
    client = MagicMock()
    args = {"company_name": "Acme Sdn Bhd", "dry_run": True}
    preview = WRITE_TOOLS["contact_save_customer"](client, args)
    assert preview["dry_run"] is True
    assert preview["confirmation_token"]
    client.request.assert_not_called()

    # Execute with the returned confirmation_token
    client.request.return_value = {"Contacts": [{"Name": "Acme Sdn Bhd"}]}
    res = WRITE_TOOLS["contact_save_customer"](client, {"company_name": "Acme Sdn Bhd", "dry_run": False, "confirmation_token": preview["confirmation_token"]})
    assert res["Contacts"][0]["Name"] == "Acme Sdn Bhd"
    client.request.assert_called_once()


def test_optimistic_concurrency_conflict():
    client = MagicMock()
    args = {"doc_no": "INV-1", "lines": [], "updated_date_utc": "2026-01-01T00:00:00"}
    token = WRITE_TOOLS["sales_edit_document"](client, {**args, "dry_run": True})["confirmation_token"]
    client.request.return_value = {"Invoices": [{"InvoiceID": "INV-1", "UpdatedDateUTC": "2026-01-02T00:00:00"}]}
    with pytest.raises(ValueError, match="Concurrency conflict"):
        WRITE_TOOLS["sales_edit_document"](client, {**args, "dry_run": False, "confirmation_token": token})
