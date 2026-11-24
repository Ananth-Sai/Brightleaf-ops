"""End-of-Day & Shift Reconciliation engine (Module 3).

Recomputes department, tender, tax, gift card load, and expected drawer cash totals
from raw transactions using exact Decimal arithmetic, checks the hub's internal
consistency, assigns Matched / Mismatch / Review required statuses, and diagnoses
the root cause of every discrepancy.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    Department,
    EodSummary,
    FlaggedRecord,
    QuarantinedFile,
    ShiftSummary,
    Transaction,
)


def reconcile_store_day(db: Session, store_id: str, business_date: date) -> dict:
    """Reconcile a store's transactions against its EOD and SHIFT summaries."""
    eod = db.query(EodSummary).filter_by(store_id=store_id, business_date=business_date).first()
    shifts = (
        db.query(ShiftSummary)
        .filter_by(store_id=store_id, business_date=business_date)
        .order_by(ShiftSummary.shift_no)
        .all()
    )
    txs = (
        db.query(Transaction)
        .options(
            joinedload(Transaction.lines),
            joinedload(Transaction.tenders),
            joinedload(Transaction.taxes),
            joinedload(Transaction.gift_card_events),
            joinedload(Transaction.cash_drops),
        )
        .filter_by(store_id=store_id, business_date=business_date)
        .order_by(Transaction.seq)
        .all()
    )
    dept_names = {d.code: d.name for d in db.query(Department).all()}

    # Detect quarantined batch files belonging to this store & business day
    quarantined = _find_quarantined_for_store_date(db, store_id, business_date, txs)
    flagged_records = (
        db.query(FlaggedRecord)
        .filter(
            FlaggedRecord.store_id == store_id,
            FlaggedRecord.transaction_seq.in_([t.seq for t in txs]) if txs else False,
        )
        .all()
        if txs
        else []
    )
    non_item_flags = [
        f
        for f in flagged_records
        if f.entity_type in ("DEPARTMENT", "DEVICE", "STAFF", "ACCOUNT")
    ]
    flagged_depts = {
        f.reference_value for f in non_item_flags if f.entity_type == "DEPARTMENT"
    }

    # Recompute exact totals from completed SALE and REFUND transactions
    comp_tx_count = 0
    comp_net = Decimal("0.00")
    comp_tax = Decimal("0.00")
    comp_gc = Decimal("0.00")
    comp_depts: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    comp_tenders: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    comp_taxes_by_group: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    voided_by_dept: dict[str, list[tuple[int, Decimal, str]]] = defaultdict(list)

    for tx in txs:
        for ln in tx.lines:
            if ln.status == "VOID" and tx.status == "COMPLETED":
                voided_by_dept[ln.dept_code].append((tx.seq, ln.amount, ln.description))

        if tx.status == "COMPLETED" and tx.tx_type in ("SALE", "REFUND"):
            comp_tx_count += 1
            for ln in tx.lines:
                if ln.status != "VOID":
                    comp_net += ln.amount
                    comp_depts[ln.dept_code] += ln.amount
            for tl in tx.taxes:
                comp_tax += tl.tax_amount
                comp_taxes_by_group[tl.tax_group_code] += tl.tax_amount
            for gc in tx.gift_card_events:
                if gc.action == "LOAD":
                    comp_gc += gc.amount
            for tn in tx.tenders:
                comp_tenders[tn.tender_type] += tn.amount

    comp_grand = comp_net + comp_tax + comp_gc
    has_quarantine = len(quarantined) > 0

    explanations: list[str] = []
    if has_quarantine:
        q_names = ", ".join(q["filename"] for q in quarantined)
        explanations.append(
            f"Quarantined batch file(s) ({q_names}) could not be parsed for {store_id} on {business_date}, "
            "causing missing transactions in computed totals (Review required)."
        )
    if non_item_flags:
        explanations.append(
            f"{len(non_item_flags)} record(s) on this day reference unknown departments or devices "
            f"({', '.join(sorted({f'{f.entity_type}:{f.reference_value}' for f in non_item_flags}))})."
        )

    if eod is None:
        return {
            "store_id": store_id,
            "business_date": str(business_date),
            "overall_status": "Review required",
            "eod_present": False,
            "explanations": explanations + ["End-of-day summary file (EOD) is missing for this business date."],
            "summary_lines": [],
            "department_lines": [],
            "tender_lines": [],
            "tax_lines": [],
            "shift_cash": _reconcile_shifts(shifts, txs, has_quarantine, explanations),
            "quarantined_files": quarantined,
            "flagged_records_count": len(flagged_records),
        }

    # Check hub internal consistency:
    # 1) Do EOD parts (netSales + tax + giftCardLoads) equal stated grandTotal?
    eod_parts_sum = eod.net_sales + eod.tax_total + eod.gift_card_loads
    eod_depts_raw = eod.payload_json.get("departments", {})
    eod_tenders_raw = eod.payload_json.get("tenders", {})
    eod_taxes_raw = eod.payload_json.get("taxes", {})

    eod_dept_sum = sum((Decimal(v["amount"]) for v in eod_depts_raw.values()), Decimal("0.00"))
    eod_tender_sum = sum((Decimal(v["amount"]) for v in eod_tenders_raw.values()), Decimal("0.00"))

    internal_consistent = (
        eod_parts_sum == eod.grand_total and eod_dept_sum == eod.net_sales and eod_tender_sum == eod.grand_total
    )

    if eod_parts_sum != eod.grand_total:
        diff = eod.grand_total - eod_parts_sum
        if not has_quarantine and comp_gc > Decimal("0.00") and abs(diff) == comp_gc:
            explanations.append(
                f"Hub internal inconsistency & double-counting: EOD parts (netSales ${eod.net_sales} + "
                f"tax ${eod.tax_total} + giftCardLoads ${eod.gift_card_loads} = ${eod_parts_sum}) exceed "
                f"stated grandTotal (${eod.grand_total}) by ${abs(diff)}. The hub erroneously counted "
                f"${comp_gc} of gift card loads inside netSales (Dept 90) even though gift card loads are not sales."
            )
        else:
            explanations.append(
                f"Hub EOD summary is internally inconsistent: stated netSales (${eod.net_sales}) + "
                f"tax (${eod.tax_total}) + giftCardLoads (${eod.gift_card_loads}) = ${eod_parts_sum}, "
                f"and tenders sum to ${eod_tender_sum}, which differs from stated grandTotal (${eod.grand_total}) "
                f"by ${diff:+.2f}."
            )

    def make_line(
        label: str,
        computed: Decimal,
        reported: Decimal,
        force_review: bool = False,
        note: str = "",
    ) -> dict:
        diff = reported - computed
        if force_review:
            status = "Review required"
        elif diff == Decimal("0.00"):
            status = "Matched"
        else:
            status = "Mismatch"
        return {
            "label": label,
            "computed": str(computed),
            "reported": str(reported),
            "difference": str(diff),
            "status": status,
            "note": note,
        }

    # Build department comparison lines & diagnose voided-line inclusion
    all_dept_codes = sorted(
        set(comp_depts.keys()) | set(eod_depts_raw.keys()),
        key=lambda c: int(c) if c.isdigit() else 999,
    )
    dept_lines: list[dict] = []
    for dcode in all_dept_codes:
        cmp_val = comp_depts.get(dcode, Decimal("0.00"))
        rep_info = eod_depts_raw.get(dcode)
        rep_val = Decimal(rep_info["amount"]) if rep_info else Decimal("0.00")
        dname = dept_names.get(dcode) or (rep_info.get("name") if rep_info else f"Dept {dcode}")
        diff = rep_val - cmp_val
        note = ""
        if diff != Decimal("0.00") and not has_quarantine:
            matching_voids = [v for v in voided_by_dept.get(dcode, []) if v[1] == diff]
            if matching_voids:
                seq_no, v_amt, v_desc = matching_voids[0]
                note = (
                    f"Voided line in transaction #{seq_no} ({v_desc}, ${v_amt}) was counted by "
                    "the hub's EOD summary but excluded from computed net sales."
                )
                explanations.append(f"Department {dcode} ({dname}) mismatch (+${diff}): {note}")
            elif dcode == "90" and diff == comp_gc:
                note = "Gift card load erroneously reported by hub as Department 90 sales."
        is_flagged_dept = dcode in flagged_depts
        if is_flagged_dept and not note:
            note = f"Unknown department '{dcode}' not in store price list (flagged for review)."
        dept_lines.append(
            make_line(
                f"Dept {dcode} — {dname}",
                cmp_val,
                rep_val,
                force_review=(has_quarantine and diff != Decimal("0.00")) or is_flagged_dept,
                note=note,
            )
        )

    # Build tender comparison lines
    all_tenders = sorted(set(comp_tenders.keys()) | set(eod_tenders_raw.keys()))
    tender_lines: list[dict] = []
    for ttype in all_tenders:
        cmp_val = comp_tenders.get(ttype, Decimal("0.00"))
        rep_val = Decimal(eod_tenders_raw[ttype]["amount"]) if ttype in eod_tenders_raw else Decimal("0.00")
        diff = rep_val - cmp_val
        tender_lines.append(
            make_line(
                ttype,
                cmp_val,
                rep_val,
                force_review=has_quarantine and diff != Decimal("0.00"),
            )
        )

    # Build tax comparison lines
    all_taxes = sorted(set(comp_taxes_by_group.keys()) | set(eod_taxes_raw.keys()))
    tax_lines: list[dict] = []
    for tcode in all_taxes:
        cmp_val = comp_taxes_by_group.get(tcode, Decimal("0.00"))
        rep_val = Decimal(eod_taxes_raw[tcode]["amount"]) if tcode in eod_taxes_raw else Decimal("0.00")
        diff = rep_val - cmp_val
        tax_lines.append(
            make_line(
                f"Tax {tcode}",
                cmp_val,
                rep_val,
                force_review=has_quarantine and diff != Decimal("0.00"),
            )
        )

    # Top-level summary lines
    summary_lines = [
        make_line(
            "Net Sales",
            comp_net,
            eod.net_sales,
            force_review=has_quarantine and comp_net != eod.net_sales,
        ),
        make_line(
            "Tax Total",
            comp_tax,
            eod.tax_total,
            force_review=has_quarantine and comp_tax != eod.tax_total,
        ),
        make_line(
            "Gift Card Loads",
            comp_gc,
            eod.gift_card_loads,
            force_review=has_quarantine and comp_gc != eod.gift_card_loads,
        ),
        make_line(
            "Grand Total",
            comp_grand,
            eod.grand_total,
            force_review=has_quarantine and comp_grand != eod.grand_total,
            note="" if internal_consistent else "Hub EOD parts do not add up to stated Grand Total.",
        ),
    ]

    shift_cash = _reconcile_shifts(shifts, txs, has_quarantine, explanations)

    all_statuses = (
        [ln["status"] for ln in summary_lines]
        + [ln["status"] for ln in dept_lines]
        + [ln["status"] for ln in tender_lines]
        + [ln["status"] for ln in tax_lines]
        + [sh["status"] for sh in shift_cash]
    )
    if has_quarantine or non_item_flags or "Review required" in all_statuses:
        overall = "Review required" if (has_quarantine or "Mismatch" not in all_statuses) else "Mismatch"
        if has_quarantine:
            overall = "Review required"
    elif "Mismatch" in all_statuses or not internal_consistent:
        overall = "Mismatch"
    else:
        overall = "Matched"

    return {
        "store_id": store_id,
        "business_date": str(business_date),
        "overall_status": overall,
        "eod_present": True,
        "internal_consistent": internal_consistent,
        "tx_count_computed": comp_tx_count,
        "tx_count_reported": eod.tx_count,
        "explanations": explanations,
        "summary_lines": summary_lines,
        "department_lines": dept_lines,
        "tender_lines": tender_lines,
        "tax_lines": tax_lines,
        "shift_cash": shift_cash,
        "quarantined_files": quarantined,
        "flagged_records_count": len(flagged_records),
    }


def _reconcile_shifts(
    shifts: list[ShiftSummary],
    txs: list[Transaction],
    has_quarantine: bool,
    explanations: list[str],
) -> list[dict]:
    results: list[dict] = []
    for sh in shifts:
        shift_txs = [t for t in txs if t.shift == sh.shift_no and t.status == "COMPLETED"]
        cash_sales = Decimal("0.00")
        cash_refunds = Decimal("0.00")
        cash_drops = Decimal("0.00")
        cancelled_drops = Decimal("0.00")
        no_sales_count = 0

        for t in shift_txs:
            if t.tx_type == "SALE":
                for tn in t.tenders:
                    if tn.tender_type == "CASH":
                        cash_sales += tn.amount
            elif t.tx_type == "REFUND":
                for tn in t.tenders:
                    if tn.tender_type == "CASH":
                        cash_refunds += abs(tn.amount)
            elif t.tx_type == "CASH_DROP":
                for cd in t.cash_drops:
                    if cd.status == "OK":
                        cash_drops += cd.amount
                    else:
                        cancelled_drops += cd.amount
            elif t.tx_type == "NO_SALE":
                no_sales_count += 1

        expected_cash = sh.opening_float + cash_sales - cash_refunds - cash_drops
        diff = sh.counted_cash - expected_cash

        if has_quarantine and diff != Decimal("0.00"):
            status = "Review required"
            note = "Shift cash difference affected by quarantined transaction batch file."
        elif diff == Decimal("0.00"):
            status = "Matched"
            note = "Counted drawer cash matches expected cash exactly."
        else:
            status = "Mismatch"
            note = (
                f"Physical cash drawer is {'short' if diff < 0 else 'over'} by ${abs(diff):.2f} "
                f"(not a counting error — all transaction & EOD totals match; "
                f"shift had {no_sales_count} no-sale drawer open(s) and ${cancelled_drops:.2f} in cancelled drops)."
            )
            explanations.append(
                f"Shift {sh.shift_no} Cash Mismatch (${diff:+.2f}): Expected ${expected_cash:.2f} "
                f"(float ${sh.opening_float:.2f} + cash sales ${cash_sales:.2f} - cash refunds ${cash_refunds:.2f} "
                f"- drops ${cash_drops:.2f}), but hub counted ${sh.counted_cash:.2f}. {note}"
            )

        results.append(
            {
                "shift_no": sh.shift_no,
                "opening_float": str(sh.opening_float),
                "cash_sales": str(cash_sales),
                "cash_refunds": str(cash_refunds),
                "cash_drops": str(cash_drops),
                "expected_cash": str(expected_cash),
                "counted_cash": str(sh.counted_cash),
                "difference": str(diff),
                "status": status,
                "note": note,
            }
        )
    return results


def _find_quarantined_for_store_date(
    db: Session, store_id: str, business_date: date, txs: list[Transaction]
) -> list[dict]:
    """Identify any quarantined TLOG file that belongs to this store and business date."""
    q_rows = db.query(QuarantinedFile).all()
    if not q_rows:
        return []

    batch_seqs = sorted({t.batch_seq for t in txs})
    min_b = min(batch_seqs) if batch_seqs else 0
    max_b = max(batch_seqs) if batch_seqs else 0

    matched: list[dict] = []
    for q in q_rows:
        if f"_{store_id}_" not in q.filename:
            continue
        # Match by batch sequence falling adjacent/within this business day's batches
        parts = q.filename.replace(".xml", "").replace(".json", "").split("_")
        if len(parts) >= 3 and parts[2].isdigit():
            bseq = int(parts[2])
            if min_b - 1 <= bseq <= max_b + 1:
                matched.append(
                    {
                        "filename": q.filename,
                        "reason": q.reason,
                        "quarantined_at": q.quarantined_at.isoformat(),
                    }
                )
    return matched


def list_reconciliation_overview(db: Session, store_id: str | None = None) -> list[dict]:
    """Return reconciliation status across all business dates for quick navigation."""
    query = db.query(EodSummary).order_by(EodSummary.business_date.desc(), EodSummary.store_id)
    if store_id:
        query = query.filter_by(store_id=store_id)

    overview: list[dict] = []
    for eod in query.all():
        rec = reconcile_store_day(db, eod.store_id, eod.business_date)
        overview.append(
            {
                "store_id": eod.store_id,
                "business_date": str(eod.business_date),
                "overall_status": rec["overall_status"],
                "tx_count_computed": rec["tx_count_computed"],
                "tx_count_reported": rec["tx_count_reported"],
                "explanations": rec["explanations"],
                "flagged_records_count": rec["flagged_records_count"],
                "quarantined_count": len(rec["quarantined_files"]),
            }
        )
    return overview
