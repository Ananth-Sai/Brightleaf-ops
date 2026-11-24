"""Operations Dashboard & Transactions query service (Module 2)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    Department,
    Device,
    FlaggedRecord,
    ImportLog,
    QuarantinedFile,
    Staff,
    Store,
    Transaction,
    TransactionLine,
)


def get_available_dates_and_stores(db: Session) -> dict:
    stores = [
        {
            "store_id": s.store_id,
            "store_name": s.store_name,
            "city": s.city,
            "state": s.state,
        }
        for s in db.query(Store).order_by(Store.store_id).all()
    ]
    dates = [
        str(row[0])
        for row in db.query(Transaction.business_date)
        .distinct()
        .order_by(Transaction.business_date.desc())
        .all()
    ]
    latest_import = (
        db.query(func.max(ImportLog.imported_at)).scalar()
    )
    return {
        "stores": stores,
        "business_dates": dates,
        "latest_import_at": latest_import.isoformat() if latest_import else None,
        "total_imports": db.query(ImportLog).count(),
        "quarantined_count": db.query(QuarantinedFile).count(),
        "flagged_count": db.query(FlaggedRecord).count(),
    }


def get_daily_dashboard(db: Session, store_id: str, business_date: date) -> dict:
    """Compute live daily dashboard metrics for a store and business day."""
    txs = (
        db.query(Transaction)
        .options(
            joinedload(Transaction.lines),
            joinedload(Transaction.tenders),
            joinedload(Transaction.gift_card_events),
            joinedload(Transaction.cash_drops),
        )
        .filter_by(store_id=store_id, business_date=business_date)
        .order_by(Transaction.end_time.desc(), Transaction.seq.desc())
        .all()
    )

    staff_map = {
        s.staff_id: s.name
        for s in db.query(Staff).filter_by(store_id=store_id).all()
    }
    staff_map["0"] = "Self-Checkout (Unattended)"
    dept_map = {d.code: d.name for d in db.query(Department).all()}
    device_map = {
        d.device_id: d.device_type
        for d in db.query(Device).filter_by(store_id=store_id).all()
    }

    total_sales = Decimal("0.00")
    counter_sales = Decimal("0.00")
    kiosk_sales = Decimal("0.00")
    completed_tx_count = 0
    gift_card_loads = Decimal("0.00")

    hourly_sales: dict[int, Decimal] = {h: Decimal("0.00") for h in range(7, 22)}
    tenders_agg: dict[str, dict[str, Decimal | int]] = defaultdict(
        lambda: {"count": 0, "amount": Decimal("0.00")}
    )
    depts_agg: dict[str, dict[str, Decimal | str]] = defaultdict(
        lambda: {"name": "", "qty": Decimal("0.000"), "amount": Decimal("0.00")}
    )
    watchlist: list[dict] = []

    for tx in txs:
        staff_name = staff_map.get(tx.staff_id, f"Staff #{tx.staff_id}")
        is_kiosk = tx.device_id.upper().startswith("K") or (
            device_map.get(tx.device_id) == "SELF_CHECKOUT"
        )

        # Watch list events: cancelled tx, refund, no-sale, cash drop, or line voids
        if tx.status == "CANCELLED" and tx.tx_type in ("SALE", "REFUND"):
            cancelled_amt = sum(
                (ln.amount for ln in tx.lines if ln.status != "VOID"),
                Decimal("0.00"),
            )
            watchlist.append(
                {
                    "seq": tx.seq,
                    "event_type": "CANCELLED_TX",
                    "label": "Cancelled Transaction",
                    "device_id": tx.device_id,
                    "staff_id": tx.staff_id,
                    "staff_name": staff_name,
                    "time": tx.end_time.isoformat(),
                    "amount": str(cancelled_amt),
                    "details": f"{len(tx.lines)} item line(s) abandoned before payment",
                }
            )
        elif tx.tx_type == "REFUND" and tx.status == "COMPLETED":
            watchlist.append(
                {
                    "seq": tx.seq,
                    "event_type": "REFUND",
                    "label": "Refund",
                    "device_id": tx.device_id,
                    "staff_id": tx.staff_id,
                    "staff_name": staff_name,
                    "time": tx.end_time.isoformat(),
                    "amount": str(tx.net_sales),
                    "details": (
                        f"Refunding original seq #{tx.original_seq}"
                        if tx.original_seq
                        else "Unlinked refund (no originalSeq)"
                    ),
                }
            )
        elif tx.tx_type == "NO_SALE":
            watchlist.append(
                {
                    "seq": tx.seq,
                    "event_type": "NO_SALE",
                    "label": "No-Sale Drawer Open",
                    "device_id": tx.device_id,
                    "staff_id": tx.staff_id,
                    "staff_name": staff_name,
                    "time": tx.end_time.isoformat(),
                    "amount": "0.00",
                    "details": "Cash drawer opened without sale",
                }
            )
        elif tx.tx_type == "CASH_DROP":
            for cd in tx.cash_drops:
                watchlist.append(
                    {
                        "seq": tx.seq,
                        "event_type": "CASH_DROP",
                        "label": f"Cash Drop ({cd.status})",
                        "device_id": tx.device_id,
                        "staff_id": tx.staff_id,
                        "staff_name": staff_name,
                        "time": tx.end_time.isoformat(),
                        "amount": str(cd.amount),
                        "details": f"Envelope #{cd.envelope} ({cd.status})",
                    }
                )

        for ln in tx.lines:
            if ln.status == "VOID" and tx.status == "COMPLETED":
                watchlist.append(
                    {
                        "seq": tx.seq,
                        "event_type": "LINE_VOID",
                        "label": "Line Void",
                        "device_id": tx.device_id,
                        "staff_id": tx.staff_id,
                        "staff_name": staff_name,
                        "time": tx.end_time.isoformat(),
                        "amount": str(ln.amount),
                        "details": f"Line {ln.line_no}: {ln.description}",
                    }
                )

        if tx.status == "COMPLETED" and tx.tx_type in ("SALE", "REFUND"):
            completed_tx_count += 1
            tx_net = sum(
                (ln.amount for ln in tx.lines if ln.status != "VOID"),
                Decimal("0.00"),
            )
            total_sales += tx_net
            if is_kiosk:
                kiosk_sales += tx_net
            else:
                counter_sales += tx_net

            hr = tx.end_time.hour
            hourly_sales[hr] = hourly_sales.get(hr, Decimal("0.00")) + tx_net

            for gc in tx.gift_card_events:
                if gc.action == "LOAD":
                    gift_card_loads += gc.amount

            for tn in tx.tenders:
                entry = tenders_agg[tn.tender_type]
                entry["count"] = int(entry["count"]) + 1
                entry["amount"] = Decimal(str(entry["amount"])) + tn.amount

            for ln in tx.lines:
                if ln.status != "VOID":
                    dentry = depts_agg[ln.dept_code]
                    dentry["name"] = dept_map.get(ln.dept_code, f"Dept {ln.dept_code}")
                    dentry["qty"] = Decimal(str(dentry["qty"])) + ln.qty
                    dentry["amount"] = Decimal(str(dentry["amount"])) + ln.amount

    avg_basket = (
        (total_sales / Decimal(completed_tx_count)).quantize(Decimal("0.01"))
        if completed_tx_count > 0
        else Decimal("0.00")
    )

    watchlist.sort(key=lambda x: (x["time"], x["seq"]), reverse=True)

    return {
        "store_id": store_id,
        "business_date": str(business_date),
        "headlines": {
            "total_sales": str(total_sales),
            "counter_sales": str(counter_sales),
            "self_checkout_sales": str(kiosk_sales),
            "transaction_count": completed_tx_count,
            "average_basket": str(avg_basket),
            "gift_card_loads": str(gift_card_loads),
        },
        "sales_by_hour": [
            {"hour": f"{h:02d}:00", "sales": float(amt), "sales_exact": str(amt)}
            for h, amt in sorted(hourly_sales.items())
        ],
        "tenders": [
            {
                "tender_type": ttype,
                "count": info["count"],
                "amount": str(info["amount"]),
            }
            for ttype, info in sorted(tenders_agg.items())
        ],
        "departments": [
            {
                "dept_code": dcode,
                "name": info["name"],
                "qty": str(info["qty"]),
                "amount": str(info["amount"]),
            }
            for dcode, info in sorted(depts_agg.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 999)
        ],
        "watchlist": watchlist,
    }


def search_transactions(
    db: Session,
    store_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    dept_code: str | None = None,
    tender_type: str | None = None,
    event_type: str | None = None,
    search_q: str | None = None,
    flagged_only: bool = False,
    limit: int = 100,
) -> list[dict]:
    """Filter transactions for the Transactions Explorer screen."""
    query = db.query(Transaction).options(
        joinedload(Transaction.lines),
        joinedload(Transaction.tenders),
    )

    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if start_date:
        query = query.filter(Transaction.business_date >= start_date)
    if end_date:
        query = query.filter(Transaction.business_date <= end_date)
    if flagged_only:
        query = query.filter(Transaction.is_flagged.is_(True))

    if event_type:
        ev = event_type.upper()
        if ev == "CANCELLED":
            query = query.filter(Transaction.status == "CANCELLED")
        elif ev == "VOID":
            query = query.filter(Transaction.lines.any(status="VOID"))
        elif ev in ("SALE", "REFUND", "NO_SALE", "CASH_DROP"):
            query = query.filter(Transaction.tx_type == ev)

    if dept_code:
        query = query.filter(Transaction.lines.any(dept_code=dept_code))
    if tender_type:
        query = query.filter(Transaction.tenders.any(tender_type=tender_type.upper()))
    if search_q:
        q = search_q.strip()
        if q.isdigit():
            query = query.filter(Transaction.seq == int(q))
        else:
            query = query.filter(
                Transaction.lines.any(TransactionLine.description.ilike(f"%{q}%"))
            )

    rows = (
        query.order_by(Transaction.business_date.desc(), Transaction.seq.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": tx.id,
            "store_id": tx.store_id,
            "seq": tx.seq,
            "business_date": str(tx.business_date),
            "tx_type": tx.tx_type,
            "status": tx.status,
            "device_id": tx.device_id,
            "staff_id": tx.staff_id,
            "shift": tx.shift,
            "start_time": tx.start_time.isoformat(),
            "end_time": tx.end_time.isoformat(),
            "net_sales": str(tx.net_sales),
            "tax_total": str(tx.tax_total),
            "gift_card_loads": str(tx.gift_card_loads),
            "grand_total": str(tx.grand_total),
            "is_flagged": tx.is_flagged,
            "source_file": tx.source_file,
            "tenders": [tn.tender_type for tn in tx.tenders],
            "has_void": any(ln.status == "VOID" for ln in tx.lines),
            "line_count": len(tx.lines),
        }
        for tx in rows
    ]


def get_transaction_detail(db: Session, store_id: str, seq: int) -> dict | None:
    tx = (
        db.query(Transaction)
        .options(
            joinedload(Transaction.lines),
            joinedload(Transaction.tenders),
            joinedload(Transaction.taxes),
            joinedload(Transaction.gift_card_events),
            joinedload(Transaction.cash_drops),
        )
        .filter_by(store_id=store_id, seq=seq)
        .first()
    )
    if not tx:
        return None

    flags = (
        db.query(FlaggedRecord)
        .filter_by(store_id=store_id, transaction_seq=seq)
        .all()
    )
    return {
        "id": tx.id,
        "store_id": tx.store_id,
        "seq": tx.seq,
        "business_date": str(tx.business_date),
        "batch_seq": tx.batch_seq,
        "tx_type": tx.tx_type,
        "status": tx.status,
        "device_id": tx.device_id,
        "staff_id": tx.staff_id,
        "shift": tx.shift,
        "original_seq": tx.original_seq,
        "start_time": tx.start_time.isoformat(),
        "end_time": tx.end_time.isoformat(),
        "net_sales": str(tx.net_sales),
        "tax_total": str(tx.tax_total),
        "gift_card_loads": str(tx.gift_card_loads),
        "grand_total": str(tx.grand_total),
        "is_flagged": tx.is_flagged,
        "source_file": tx.source_file,
        "lines": [
            {
                "line_no": ln.line_no,
                "item_code": ln.item_code,
                "variant": ln.variant,
                "description": ln.description,
                "dept_code": ln.dept_code,
                "qty": str(ln.qty),
                "unit_price": str(ln.unit_price),
                "amount": str(ln.amount),
                "tax_group_code": ln.tax_group_code,
                "status": ln.status,
                "is_flagged": ln.is_flagged,
            }
            for ln in sorted(tx.lines, key=lambda x: x.line_no)
        ],
        "taxes": [
            {
                "tax_group_code": tl.tax_group_code,
                "taxable_amount": str(tl.taxable_amount),
                "tax_amount": str(tl.tax_amount),
            }
            for tl in tx.taxes
        ],
        "tenders": [
            {
                "tender_type": tn.tender_type,
                "amount": str(tn.amount),
                "tendered": str(tn.tendered) if tn.tendered is not None else None,
                "change": str(tn.change) if tn.change is not None else None,
                "card_type": tn.card_type,
                "last4": tn.last4,
                "auth_code": tn.auth_code,
                "wallet": tn.wallet,
                "account_id": tn.account_id,
            }
            for tn in tx.tenders
        ],
        "gift_card_events": [
            {
                "line_no": gc.line_no,
                "action": gc.action,
                "card_last4": gc.card_last4,
                "amount": str(gc.amount),
            }
            for gc in tx.gift_card_events
        ],
        "cash_drops": [
            {
                "envelope": cd.envelope,
                "amount": str(cd.amount),
                "status": cd.status,
            }
            for cd in tx.cash_drops
        ],
        "flags": [
            {
                "entity_type": f.entity_type,
                "reference_value": f.reference_value,
                "reason": f.reason,
            }
            for f in flags
        ],
    }
