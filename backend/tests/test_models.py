import csv
from pathlib import Path

from sqlalchemy import Float

from app.db import Base

DATA_DIR = Path(__file__).resolve().parents[3] / "data_package-20261123T103445Z-1-001" / "data_package"


def test_no_float_columns_in_schema() -> None:
    """Ensure all money and quantity columns use exact Numeric types, never Float."""
    for table in Base.metadata.tables.values():
        for col in table.columns:
            assert not isinstance(col.type, Float), f"{table.name}.{col.name} must not use Float"


def test_expected_tables_present() -> None:
    expected = {
        "stores",
        "devices",
        "staff",
        "tax_groups",
        "departments",
        "items",
        "business_accounts",
        "transactions",
        "transaction_lines",
        "transaction_taxes",
        "tenders",
        "gift_card_events",
        "cash_drops",
        "business_account_charges",
        "shift_summaries",
        "eod_summaries",
        "import_logs",
        "quarantined_files",
        "flagged_records",
        "price_change_batches",
        "price_change_items",
        "supplier_invoices",
        "supplier_invoice_lines",
    }
    assert expected.issubset(set(Base.metadata.tables.keys()))


def test_master_csvs_readable() -> None:
    with (DATA_DIR / "master" / "stores.csv").open(encoding="utf-8") as f:
        stores = list(csv.DictReader(f))
    assert {s["store_id"] for s in stores} == {"BL01", "BL02"}

    with (DATA_DIR / "business_accounts.csv").open(encoding="utf-8") as f:
        accounts = list(csv.DictReader(f))
    assert len(accounts) >= 6
