from decimal import Decimal

from fastapi.testclient import TestClient

from app.ai.invoices import (
    ExtractedInvoiceSchema,
    ExtractedLineSchema,
    save_reviewed_invoice,
    validate_and_enrich_invoice,
)
from app.connector.ingestor import ingest_outbox_directory
from app.main import app
from tests.test_connector import DATA_DIR, make_db


def test_deterministic_invoice_math_and_catalog_matching() -> None:
    db = make_db()
    ingest_outbox_directory(db, DATA_DIR / "outbox")

    # Simulate GreenlineSupply_GHS-30418.jpg where AA Batteries has handwritten 3 cases @ 25.20 vs 100.80 printed
    sample = ExtractedInvoiceSchema(
        supplier_name="Greenline Household Supply",
        invoice_number="GHS-30418",
        invoice_date="2026-10-09",
        lines=[
            ExtractedLineSchema(
                item_code="037000002017",
                description="Paper Towels 2 Roll",
                case_qty="1",
                units_per_case="12",
                case_cost="36.00",
                line_total="36.00",
            ),
            ExtractedLineSchema(
                item_code="041333000046",
                description="AA Batteries 4pk",
                case_qty="3",
                units_per_case="6",
                case_cost="25.20",
                line_total="100.80",
            ),
            ExtractedLineSchema(
                item_code=None,
                description="CROIS BUTTER",
                case_qty="24",
                units_per_case="1",
                case_cost="1.40",
                line_total="33.60",
            ),
            ExtractedLineSchema(
                item_code="085612000778",
                description="Ginger Beer 12oz 24pk",
                case_qty="1",
                units_per_case="24",
                case_cost="24.00",
                line_total="24.00",
            ),
        ],
        subtotal="194.40",
        fees="0.00",
        discounts="0.00",
        invoice_total="194.40",
    )

    enriched = validate_and_enrich_invoice(
        db=db,
        extracted=sample,
        filename="GreenlineSupply_GHS-30418.jpg",
        store_id="BL01",
        target_margin_pct=Decimal("35.0"),
    )

    # Overall math is invalid because line 2 (3 * 25.20 = 75.60 != 100.80)
    assert enriched["math_valid"] is False
    assert len(enriched["math_warnings"]) >= 1

    # Line 1: exact item code match + unit cost = 36.00 / 12 = 3.00
    l1 = enriched["lines"][0]
    assert l1["unit_cost"] == "3.00"
    assert l1["matched_item"] is not None
    assert l1["matched_item"]["item_code"] == "037000002017"
    assert l1["is_new_item"] is False

    # Line 3: fuzzy description match ('CROIS BUTTER' -> 'Butter Croissant')
    l3 = enriched["lines"][2]
    assert l3["matched_item"] is not None
    assert "Croissant" in l3["matched_item"]["description"]

    # Line 4: new item code not in catalog -> is_new_item = True
    l4 = enriched["lines"][3]
    assert l4["is_new_item"] is True

    # Save reviewed invoice
    saved = save_reviewed_invoice(
        db,
        {
            "filename": "GreenlineSupply_GHS-30418.jpg",
            "supplier_name": "Greenline Household Supply",
            "invoice_number": "GHS-30418",
            "invoice_date": "2026-10-09",
            "subtotal": "169.20",
            "fees": "0.00",
            "discounts": "0.00",
            "invoice_total": "169.20",
            "math_valid": True,
            "lines": [
                {
                    "raw_item_code": "041333000046",
                    "description": "AA Batteries 4pk",
                    "case_qty": "3",
                    "units_per_case": "6",
                    "case_cost": "25.20",
                    "line_total": "75.60",
                    "matched_item_id": l1["matched_item"]["item_id"],
                    "match_confidence": "1.00",
                    "is_new_item": False,
                }
            ],
        },
    )
    assert saved["status"] == "SAVED"
    assert saved["invoice_total"] == "169.20"
    assert saved["lines"][0]["unit_cost"] == "4.20"


def test_fastapi_endpoints() -> None:
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200

        r_meta = client.get("/api/meta")
        assert r_meta.status_code == 200
        meta = r_meta.json()
        assert len(meta["stores"]) == 2
        assert len(meta["business_dates"]) == 14

        r_dash = client.get("/api/dashboard?store_id=BL01&business_date=2026-10-01")
        assert r_dash.status_code == 200
        assert r_dash.json()["headlines"]["total_sales"] == "2495.14"

        r_rec = client.get("/api/reconciliation/BL02/2026-10-09")
        assert r_rec.status_code == 200
        assert r_rec.json()["overall_status"] == "Mismatch"

        r_samples = client.get("/api/invoices/samples")
        assert r_samples.status_code == 200
        assert len(r_samples.json()) == 6

        r_sim_dup = client.post(
            "/api/simulator/action",
            json={"action": "re_emit", "store_id": "BL01", "filename": "TLOG_BL01_000001.xml"},
        )
        assert r_sim_dup.status_code == 200
        assert r_sim_dup.json()["ingest_result"] in ("DUPLICATE", "SKIPPED")

        r_sim_dam = client.post(
            "/api/simulator/action",
            json={"action": "emit_damaged", "store_id": "BL01"},
        )
        assert r_sim_dam.status_code == 200
        assert r_sim_dam.json()["ingest_result"] in ("QUARANTINED", "SKIPPED")

        r_ask_staff = client.post(
            "/api/ai/ask",
            json={"question": "how many staff members are there in bl01?"},
        )
        assert r_ask_staff.status_code == 200
        assert r_ask_staff.json()["answerable"] is True
        assert len(r_ask_staff.json()["rows"]) == 4
