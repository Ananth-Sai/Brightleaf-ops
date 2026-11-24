"""Field-level evaluation of Module 5A invoice extraction across all 6 provided invoices."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.ai.invoices import _safe_dec, call_gemini_invoice_extractor

GROUND_TRUTH: dict[str, dict] = {
    "CascadeBeverage_CBC-55190.pdf": {
        "invoice_number": "CBC-55190",
        "invoice_date": "2026-10-06",
        "line_count": 10,
        "subtotal": Decimal("309.60"),
        "fees": Decimal("24.00"),
        "discounts": Decimal("0.00"),
        "invoice_total": Decimal("343.60"),
        "first_line_cost": Decimal("30.00"),
        "last_line_cost": Decimal("24.00"),
    },
    "GreenlineSupply_GHS-30418.jpg": {
        "invoice_number": "GHS-30418",
        "invoice_date": "2026-10-09",
        "line_count": 9,
        "subtotal": Decimal("381.00"),
        "fees": Decimal("0.00"),
        "discounts": Decimal("0.00"),
        "invoice_total": Decimal("381.00"),
        "first_line_cost": Decimal("36.00"),
        "last_line_cost": Decimal("26.40"),
    },
    "HarborCoffee_HCR-24117.pdf": {
        "invoice_number": "HCR-24117",
        "invoice_date": "2026-10-02",
        "line_count": 6,
        "subtotal": Decimal("734.00"),
        "fees": Decimal("9.50"),
        "discounts": Decimal("0.00"),
        "invoice_total": Decimal("743.50"),
        "first_line_cost": Decimal("62.50"),
        "last_line_cost": Decimal("42.00"),
    },
    "PacificSnack_PSD-883201.pdf": {
        "invoice_number": "PSD-883201",
        "invoice_date": "2026-10-03",
        "line_count": 12,
        "subtotal": Decimal("434.80"),
        "fees": Decimal("4.95"),
        "discounts": Decimal("12.00"),
        "invoice_total": Decimal("427.75"),
        "first_line_cost": Decimal("26.40"),
        "last_line_cost": Decimal("25.20"),
    },
    "SunriseBakery_SBW-1029.pdf": {
        "invoice_number": "SBW-1029",
        "invoice_date": "2026-10-10",
        "line_count": 9,
        "subtotal": Decimal("232.70"),
        "fees": Decimal("0.00"),
        "discounts": Decimal("0.00"),
        "invoice_total": Decimal("232.70"),
        "first_line_cost": Decimal("1.40"),
        "last_line_cost": Decimal("9.00"),
    },
    "ValleyFreshDairy_VFD-7741.jpg": {
        "invoice_number": "VFD-7741",
        "invoice_date": "2026-10-07",
        "line_count": 8,
        "subtotal": Decimal("279.30"),
        "fees": Decimal("0.00"),
        "discounts": Decimal("0.00"),
        "invoice_total": Decimal("279.30"),
        "first_line_cost": Decimal("20.25"),
        "last_line_cost": Decimal("22.20"),
    },
}


def run_invoice_evaluation(invoices_dir: Path) -> dict:
    """Run Gemini extraction on all 6 provided invoices and report field-level accuracy."""
    total_fields = 0
    matched_fields = 0
    per_file_results: list[dict] = []

    for filename, truth in GROUND_TRUTH.items():
        fpath = invoices_dir / filename
        extracted, model_used = call_gemini_invoice_extractor(fpath)

        checks = {
            "invoice_number": extracted.invoice_number.strip().upper() == truth["invoice_number"],
            "invoice_date": extracted.invoice_date.strip() == truth["invoice_date"],
            "line_count": len(extracted.lines) == truth["line_count"],
            "subtotal": _safe_dec(extracted.subtotal) == truth["subtotal"],
            "fees": _safe_dec(extracted.fees) == truth["fees"],
            "discounts": abs(_safe_dec(extracted.discounts)) == truth["discounts"],
            "invoice_total": _safe_dec(extracted.invoice_total) == truth["invoice_total"],
            "first_line_cost": (
                len(extracted.lines) > 0 and _safe_dec(extracted.lines[0].case_cost) == truth["first_line_cost"]
            ),
            "last_line_cost": (
                len(extracted.lines) > 0 and _safe_dec(extracted.lines[-1].case_cost) == truth["last_line_cost"]
            ),
        }
        file_correct = sum(1 for ok in checks.values() if ok)
        file_total = len(checks)
        total_fields += file_total
        matched_fields += file_correct

        per_file_results.append(
            {
                "filename": filename,
                "model_used": model_used,
                "fields_matched": file_correct,
                "fields_total": file_total,
                "accuracy_pct": round(file_correct / file_total * 100.0, 1),
                "checks": checks,
            }
        )

    overall_pct = round(matched_fields / total_fields * 100.0, 2) if total_fields else 0.0
    return {
        "invoices_evaluated": len(per_file_results),
        "total_fields_checked": total_fields,
        "total_fields_correct": matched_fields,
        "overall_accuracy_pct": overall_pct,
        "results": per_file_results,
    }
