"""Price List Management, Inbox Change File Writer, and Business Accounts Service (Module 4)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    BusinessAccount,
    BusinessAccountCharge,
    Department,
    Item,
    PriceChangeBatch,
    PriceChangeItem,
    TaxGroup,
    Transaction,
)


def list_catalog_items(
    db: Session,
    store_id: str = "BL01",
    dept_code: str | None = None,
    tax_group: str | None = None,
    search_q: str | None = None,
    active_only: bool = False,
) -> dict:
    """Return price list items with department and tax group metadata."""
    query = db.query(Item).filter(Item.store_id == store_id)
    if dept_code:
        query = query.filter(Item.dept_code == dept_code)
    if tax_group:
        query = query.filter(Item.tax_group_code == tax_group)
    if active_only:
        query = query.filter(Item.active.is_(True))
    if search_q:
        q = f"%{search_q.strip()}%"
        query = query.filter(
            (Item.description.ilike(q)) | (Item.item_code.ilike(q))
        )

    depts = {d.code: d.name for d in db.query(Department).all()}
    tax_groups = {
        t.code: {"rate_percent": str(t.rate_percent), "description": t.description}
        for t in db.query(TaxGroup).all()
    }
    rows = query.order_by(Item.dept_code, Item.item_code, Item.variant).all()

    return {
        "store_id": store_id,
        "departments": [
            {"code": code, "name": name}
            for code, name in sorted(depts.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 999)
        ],
        "tax_groups": [
            {"code": code, **info} for code, info in sorted(tax_groups.items())
        ],
        "items": [
            {
                "id": it.id,
                "store_id": it.store_id,
                "item_code": it.item_code,
                "variant": it.variant,
                "description": it.description,
                "dept_code": it.dept_code,
                "dept_name": depts.get(it.dept_code, f"Dept {it.dept_code}"),
                "price": str(it.price),
                "tax_group_code": it.tax_group_code,
                "min_age": it.min_age,
                "unit": it.unit,
                "containers": it.containers,
                "active": it.active,
            }
            for it in rows
        ],
    }


def apply_cent_ending(price: Decimal, end_digit: int | None) -> Decimal:
    """Round a Decimal price to end in a specific cent digit (e.g. 9 -> .x9)."""
    quantized = price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if end_digit is None or not (0 <= end_digit <= 9):
        return max(quantized, Decimal("0.01"))

    cents = int((quantized * 100).to_integral_value(rounding=ROUND_HALF_UP))
    base_ten = (cents // 10) * 10
    cand_same = base_ten + end_digit
    cand_up = cand_same + 10
    cand_down = max(cand_same - 10, end_digit or 10)

    best_cents = min(
        (cand_down, cand_same, cand_up),
        key=lambda c: (abs(c - cents), -c),
    )
    if best_cents <= 0:
        best_cents = end_digit if end_digit > 0 else 10
    return (Decimal(best_cents) / Decimal(100)).quantize(Decimal("0.01"))


def preview_bulk_price_change(
    db: Session,
    store_id: str,
    dept_code: str | None,
    percent_change: Decimal,
    round_end_digit: int | None = 9,
) -> list[dict]:
    """Compute old and new prices for a bulk change without modifying the database."""
    query = db.query(Item).filter(Item.store_id == store_id, Item.active.is_(True))
    if dept_code:
        query = query.filter(Item.dept_code == dept_code)

    factor = (Decimal("100") + percent_change) / Decimal("100")
    previews: list[dict] = []
    for it in query.order_by(Item.item_code, Item.variant).all():
        raw_new = it.price * factor
        new_price = apply_cent_ending(raw_new, round_end_digit)
        if new_price != it.price:
            previews.append(
                {
                    "item_code": it.item_code,
                    "variant": it.variant,
                    "description": it.description,
                    "dept_code": it.dept_code,
                    "old_price": str(it.price),
                    "new_price": str(new_price),
                    "difference": str(new_price - it.price),
                }
            )
    return previews


def next_change_id(db: Session) -> str:
    """Generate a unique, monotonic changeId (CHG-YYYYMMDD-NNNN)."""
    today_str = datetime.now(UTC).strftime("%Y%m%d")
    prefix = f"CHG-{today_str}-"
    existing = (
        db.query(PriceChangeBatch.change_id)
        .filter(PriceChangeBatch.change_id.like(f"{prefix}%"))
        .all()
    )
    max_seq = 0
    for (cid,) in existing:
        tail = cid.split("-")[-1]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:04d}"


def submit_price_change_batch(
    db: Session,
    inbox_dir: Path,
    store_id: str,
    items: list[dict],
    change_id: str | None = None,
) -> dict:
    """Persist a price change batch and write <change_id>.xml atomically via .tmp to inbox/."""
    if not items:
        raise ValueError("Change batch must contain at least one item.")

    cid = change_id or next_change_id(db)
    existing = db.get(PriceChangeBatch, cid)
    if existing is not None:
        raise ValueError(f"Change ID '{cid}' already exists; refusing duplicate submission.")

    inbox_dir.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    xml_filename = f"{cid}.xml"

    root = ET.Element(
        "ChangeFile",
        {"changeId": cid, "storeId": store_id, "created": now_str},
    )
    items_el = ET.SubElement(root, "Items")

    batch_row = PriceChangeBatch(
        change_id=cid,
        store_id=store_id,
        status="PENDING",
        xml_filename=xml_filename,
    )
    db.add(batch_row)
    db.flush()

    for entry in items:
        action = entry.get("action", "update").strip()
        code = str(entry["item_code"]).strip()
        variant = str(entry.get("variant", "000"))
        old_p = (
            Decimal(str(entry["old_price"])).quantize(Decimal("0.01"))
            if entry.get("old_price") not in (None, "")
            else None
        )
        new_p_raw = entry.get("new_price")
        new_p: Decimal | None = None
        price_attr: str | None = None
        if new_p_raw not in (None, ""):
            try:
                new_p = Decimal(str(new_p_raw)).quantize(Decimal("0.01"))
                price_attr = f"{new_p:.2f}"
            except Exception:
                price_attr = str(new_p_raw)

        xml_attrs: dict[str, str] = {
            "action": action,
            "code": code,
            "variant": variant,
        }
        if entry.get("description") is not None:
            xml_attrs["description"] = str(entry["description"])
        if entry.get("dept_code") is not None:
            xml_attrs["dept"] = str(entry["dept_code"])
        if price_attr is not None and action in ("update", "add"):
            xml_attrs["price"] = price_attr
        if entry.get("tax_group_code") is not None:
            xml_attrs["taxGroup"] = str(entry["tax_group_code"])
        if entry.get("min_age") is not None:
            xml_attrs["minAge"] = str(entry["min_age"])
        if entry.get("unit") is not None:
            xml_attrs["unit"] = str(entry["unit"])
        if entry.get("containers") is not None:
            xml_attrs["containers"] = str(entry["containers"])

        ET.SubElement(items_el, "Item", xml_attrs)

        if old_p is None:
            cat_item = (
                db.query(Item)
                .filter_by(store_id=store_id, item_code=code, variant=variant or "000")
                .first()
            )
            if cat_item:
                old_p = cat_item.price

        db.add(
            PriceChangeItem(
                change_id=cid,
                action=action,
                item_code=code,
                variant=variant,
                description=entry.get("description"),
                dept_code=entry.get("dept_code"),
                old_price=old_p,
                new_price=new_p,
                tax_group_code=entry.get("tax_group_code"),
                min_age=entry.get("min_age"),
                unit=entry.get("unit"),
                containers=entry.get("containers"),
                status="PENDING",
            )
        )

    ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)

    # Atomic write: write as .tmp first, then rename to .xml per spec Section 1
    tmp_path = inbox_dir / f"{xml_filename}.tmp"
    final_path = inbox_dir / xml_filename
    tmp_path.write_bytes(xml_bytes)
    tmp_path.replace(final_path)

    db.commit()
    return get_price_change_batch(db, cid)


def get_price_change_batch(db: Session, change_id: str) -> dict:
    batch = (
        db.query(PriceChangeBatch)
        .options(joinedload(PriceChangeBatch.items))
        .filter_by(change_id=change_id)
        .first()
    )
    if not batch:
        raise ValueError(f"Batch {change_id} not found")
    return _serialize_batch(batch)


def list_price_change_batches(db: Session, store_id: str | None = None) -> list[dict]:
    query = (
        db.query(PriceChangeBatch)
        .options(joinedload(PriceChangeBatch.items))
        .order_by(PriceChangeBatch.created_at.desc(), PriceChangeBatch.change_id.desc())
    )
    if store_id:
        query = query.filter_by(store_id=store_id)
    return [_serialize_batch(b) for b in query.all()]


def _serialize_batch(batch: PriceChangeBatch) -> dict:
    return {
        "change_id": batch.change_id,
        "store_id": batch.store_id,
        "status": batch.status,
        "error_code": batch.error_code,
        "error_message": batch.error_message,
        "xml_filename": batch.xml_filename,
        "created_at": batch.created_at.isoformat(),
        "items": [
            {
                "id": it.id,
                "action": it.action,
                "item_code": it.item_code,
                "variant": it.variant,
                "description": it.description,
                "dept_code": it.dept_code,
                "old_price": str(it.old_price) if it.old_price is not None else None,
                "new_price": str(it.new_price) if it.new_price is not None else None,
                "tax_group_code": it.tax_group_code,
                "status": it.status,
                "error_code": it.error_code,
                "error_message": it.error_message,
            }
            for it in batch.items
        ],
    }


def list_business_accounts_with_statements(
    db: Session, month: str = "2026-10"
) -> list[dict]:
    """Return all business accounts with their charges, payments, and monthly statements."""
    accounts = db.query(BusinessAccount).order_by(BusinessAccount.account_id).all()
    results: list[dict] = []

    for acc in accounts:
        charges = (
            db.query(BusinessAccountCharge)
            .filter(BusinessAccountCharge.account_id == acc.account_id)
            .order_by(
                BusinessAccountCharge.business_date,
                BusinessAccountCharge.id,
            )
            .all()
        )
        tx_ids = [c.transaction_id for c in charges if c.transaction_id is not None]
        tx_seq_map = (
            {
                row.id: row.seq
                for row in db.query(Transaction.id, Transaction.seq)
                .filter(Transaction.id.in_(tx_ids))
                .all()
            }
            if tx_ids
            else {}
        )

        total_charges = Decimal("0.00")
        total_payments = Decimal("0.00")
        lines: list[dict] = []
        running_balance = Decimal("0.00")

        for ch in charges:
            if not str(ch.business_date).startswith(month):
                continue
            if ch.charge_type == "PAYMENT" or ch.amount < Decimal("0.00"):
                pay_amt = abs(ch.amount)
                total_payments += pay_amt
                running_balance -= pay_amt
            else:
                total_charges += ch.amount
                running_balance += ch.amount

            lines.append(
                {
                    "id": ch.id,
                    "business_date": str(ch.business_date),
                    "store_id": ch.store_id,
                    "transaction_seq": tx_seq_map.get(ch.transaction_id),
                    "charge_type": ch.charge_type,
                    "amount": str(ch.amount),
                    "running_balance": str(running_balance),
                }
            )

        available_credit = acc.credit_limit - running_balance
        results.append(
            {
                "account_id": acc.account_id,
                "business_name": acc.business_name,
                "home_store": acc.home_store,
                "credit_limit": str(acc.credit_limit),
                "terms": acc.terms,
                "status": acc.status,
                "month": month,
                "total_charges": str(total_charges),
                "total_payments": str(total_payments),
                "closing_balance": str(running_balance),
                "available_credit": str(available_credit),
                "hub_policy_note": (
                    "Read-only on hub: Rule E410 prohibits creating or editing business "
                    "accounts via inbox/ change files (maintained at hub terminal only)."
                ),
                "statement_lines": lines,
            }
        )
    return results
