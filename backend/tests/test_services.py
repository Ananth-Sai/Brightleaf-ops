from datetime import date
from decimal import Decimal
from pathlib import Path

from simulator.sim import HubSimulator

from app.connector.ingestor import ingest_outbox_directory
from app.services.dashboard import (
    get_daily_dashboard,
    get_transaction_detail,
    search_transactions,
)
from app.services.pricing import (
    list_business_accounts_with_statements,
    list_catalog_items,
    preview_bulk_price_change,
    submit_price_change_batch,
)
from app.services.reconciliation import reconcile_store_day
from tests.test_connector import DATA_DIR, make_db


def test_dashboard_and_reconciliation_discrepancies() -> None:
    db = make_db()
    ingest_outbox_directory(db, DATA_DIR / "outbox")

    # 1. Dashboard on BL01 2026-10-01
    dash = get_daily_dashboard(db, "BL01", date(2026, 10, 1))
    assert dash["headlines"]["total_sales"] == "2495.14"
    assert dash["headlines"]["transaction_count"] == 214
    assert dash["headlines"]["gift_card_loads"] == "50.00"
    assert len(dash["sales_by_hour"]) == 15
    assert len(dash["watchlist"]) > 0

    tx_list = search_transactions(db, store_id="BL01", start_date=date(2026, 10, 1), end_date=date(2026, 10, 1))
    assert len(tx_list) > 0
    detail = get_transaction_detail(db, "BL01", 100001)
    assert detail is not None
    assert detail["grand_total"] == "4.11"

    # 2. Clean day: BL01 2026-10-01 -> Matched
    r_clean = reconcile_store_day(db, "BL01", date(2026, 10, 1))
    assert r_clean["overall_status"] == "Matched"

    # 3. Hub internal inconsistency: BL01 2026-10-04 -> Mismatch ($10 grandTotal error)
    r_oct4 = reconcile_store_day(db, "BL01", date(2026, 10, 4))
    assert r_oct4["overall_status"] == "Mismatch"
    assert r_oct4["internal_consistent"] is False
    assert any("internally inconsistent" in ex for ex in r_oct4["explanations"])

    # 4. Voided line counted by hub: BL01 2026-10-06 -> Mismatch ($6.49 in tx #101215)
    r_oct6 = reconcile_store_day(db, "BL01", date(2026, 10, 6))
    assert r_oct6["overall_status"] == "Mismatch"
    assert any("101215" in ex and "6.49" in ex for ex in r_oct6["explanations"])

    # 5. Gift card load counted in netSales: BL02 2026-10-03 -> Mismatch ($25.00)
    r_oct3 = reconcile_store_day(db, "BL02", date(2026, 10, 3))
    assert r_oct3["overall_status"] == "Mismatch"
    assert any("gift card" in ex.lower() for ex in r_oct3["explanations"])

    # 6. Quarantined batch file: BL02 2026-10-07 -> Review required (TLOG_BL02_000047.xml)
    r_oct7 = reconcile_store_day(db, "BL02", date(2026, 10, 7))
    assert r_oct7["overall_status"] == "Review required"
    assert any("TLOG_BL02_000047.xml" in q["filename"] for q in r_oct7["quarantined_files"])

    # 7. Physical cash shortage (not a counting error): BL02 2026-10-09 Shift 2 (-$20.00)
    r_oct9 = reconcile_store_day(db, "BL02", date(2026, 10, 9))
    assert r_oct9["overall_status"] == "Mismatch"
    shift2 = [s for s in r_oct9["shift_cash"] if s["shift_no"] == 2][0]
    assert shift2["difference"] == "-20.00"
    assert "not a counting error" in shift2["note"]


def test_price_change_roundtrip_and_business_accounts(tmp_path: Path) -> None:
    db = make_db()
    ingest_outbox_directory(db, DATA_DIR / "outbox")

    catalog = list_catalog_items(db, store_id="BL01", dept_code="20")
    assert len(catalog["items"]) > 0

    previews = preview_bulk_price_change(
        db, store_id="BL01", dept_code="20", percent_change=Decimal("5.0"), round_end_digit=9
    )
    assert len(previews) > 0
    assert all(p["new_price"].endswith("9") for p in previews)

    sim = HubSimulator(source_dir=DATA_DIR, live_dir=tmp_path / "live_hub")

    # Submit batch with 1 valid change and 1 invalid change (missing variant -> E312)
    batch = submit_price_change_batch(
        db,
        inbox_dir=sim.inbox_dir,
        store_id="BL01",
        items=[
            {"action": "update", "item_code": "200000001025", "variant": "000", "new_price": "4.59"},
            {"action": "update", "item_code": "200000001056", "variant": "", "new_price": "4.69"},
        ],
        change_id="CHG-20261020-0100",
    )
    assert batch["status"] == "PENDING"

    # Simulator processes inbox and writes ACK to live_hub/outbox
    sim.process_inbox()
    ingest_outbox_directory(db, sim.outbox_dir)

    from app.services.pricing import get_price_change_batch

    updated = get_price_change_batch(db, "CHG-20261020-0100")
    assert updated["status"] == "PARTIAL"
    statuses = {it["item_code"]: (it["status"], it["error_code"]) for it in updated["items"]}
    assert statuses["200000001025"] == ("APPLIED", None)
    assert statuses["200000001056"] == ("REJECTED", "E312")

    # Fix rejected item and re-send
    fixed = submit_price_change_batch(
        db,
        inbox_dir=sim.inbox_dir,
        store_id="BL01",
        items=[
            {"action": "update", "item_code": "200000001056", "variant": "000", "new_price": "4.69"},
        ],
        change_id="CHG-20261020-0101",
    )
    assert fixed["status"] == "PENDING"
    sim.process_inbox()
    ingest_outbox_directory(db, sim.outbox_dir)
    assert get_price_change_batch(db, "CHG-20261020-0101")["status"] == "APPLIED"

    # Business accounts statement
    statements = list_business_accounts_with_statements(db, month="2026-10")
    assert len(statements) == 6
    assert any(Decimal(s["total_charges"]) > Decimal("0.00") for s in statements)
