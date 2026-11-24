"""Idempotent, non-destructive outbox connector (Module 1)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.connector.parsers import (
    extract_logical_timestamp,
    parse_ack_or_rej_xml,
    parse_eod_json,
    parse_eod_xml,
    parse_pricelist_xml,
    parse_shift_json,
    parse_shift_xml,
    parse_tlog_json,
    parse_tlog_xml,
)
from app.db.models import (
    BusinessAccount,
    BusinessAccountCharge,
    CashDrop,
    Department,
    Device,
    EodSummary,
    FlaggedRecord,
    GiftCardEvent,
    ImportLog,
    Item,
    PriceChangeBatch,
    PriceChangeItem,
    QuarantinedFile,
    ShiftSummary,
    Staff,
    TaxGroup,
    Tender,
    Transaction,
    TransactionLine,
    TransactionTax,
)


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()


def detect_file_type(filename: str) -> str:
    upper = filename.upper()
    if upper.startswith("DUP_"):
        upper = upper[4:]
    for prefix in ("PRICELIST_", "TLOG_", "SHIFT_", "EOD_", "ACK_", "REJ_"):
        if upper.startswith(prefix):
            return prefix.rstrip("_")
    return "UNKNOWN"


def ingest_outbox_directory(db: Session, outbox_dir: Path) -> dict[str, int]:
    """Scan outbox_dir without modifying any files; process new files in chronological order."""
    stats = {"processed": 0, "duplicates": 0, "quarantined": 0, "flagged_rows": 0}
    if not outbox_dir.exists():
        return stats

    files = sorted(
        (p for p in outbox_dir.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=extract_logical_timestamp,
    )
    for path in files:
        res = ingest_single_file(db, path)
        if res == "PROCESSED":
            stats["processed"] += 1
        elif res == "DUPLICATE":
            stats["duplicates"] += 1
        elif res == "QUARANTINED":
            stats["quarantined"] += 1
    return stats


def ingest_single_file(db: Session, path: Path) -> str:
    """Ingest a single file from outbox/ idempotently."""
    filename = path.name
    try:
        content = path.read_text(encoding="utf-8")
    except Exception as exc:
        _record_quarantine(db, filename, "unreadable", f"File read error: {exc}")
        return "QUARANTINED"

    fhash = sha256_text(content)
    ftype = detect_file_type(filename)

    # Check if this exact filename + hash was already processed
    existing_log = db.query(ImportLog).filter_by(filename=filename, file_hash=fhash).first()
    if existing_log is not None:
        return "SKIPPED"

    # If a different filename has the exact same content hash for a TLOG/EOD/SHIFT, log duplicate
    same_hash_log = (
        db.query(ImportLog)
        .filter(
            ImportLog.file_hash == fhash,
            ImportLog.status == "ACCEPTED",
            ImportLog.file_type.in_(["TLOG", "EOD", "SHIFT"]),
        )
        .first()
    )
    if same_hash_log is not None:
        db.add(
            ImportLog(
                filename=filename,
                file_hash=fhash,
                file_type=ftype,
                format_version=same_hash_log.format_version,
                store_id=same_hash_log.store_id,
                status="DUPLICATE",
                records_accepted=0,
                duplicates_skipped=same_hash_log.records_accepted,
                rows_flagged=0,
            )
        )
        db.commit()
        return "DUPLICATE"

    try:
        if ftype == "PRICELIST":
            return _ingest_pricelist(db, filename, fhash, content)
        if ftype == "TLOG":
            return _ingest_tlog(db, filename, fhash, content)
        if ftype == "SHIFT":
            return _ingest_shift(db, filename, fhash, content)
        if ftype == "EOD":
            return _ingest_eod(db, filename, fhash, content)
        if ftype in ("ACK", "REJ"):
            return _ingest_ack_rej(db, filename, fhash, content, ftype)
        _record_quarantine(db, filename, fhash, f"Unsupported file type: {filename}")
        return "QUARANTINED"
    except Exception as exc:
        db.rollback()
        _record_quarantine(db, filename, fhash, f"Parse error: {exc}")
        return "QUARANTINED"


def _record_quarantine(db: Session, filename: str, fhash: str, reason: str) -> None:
    db.add(QuarantinedFile(filename=filename, file_hash=fhash, reason=reason))
    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type=detect_file_type(filename),
            format_version="unknown",
            store_id=None,
            status="QUARANTINED",
            records_accepted=0,
            duplicates_skipped=0,
            rows_flagged=0,
        )
    )
    db.commit()


def _ingest_pricelist(db: Session, filename: str, fhash: str, content: str) -> str:
    plist = parse_pricelist_xml(content)

    for tg in plist.tax_groups:
        existing_tg = db.get(TaxGroup, tg["code"])
        if not existing_tg:
            db.add(TaxGroup(**tg))

    for dept in plist.departments:
        existing_dept = db.get(Department, dept["code"])
        if not existing_dept:
            db.add(Department(**dept))

    db.flush()

    accepted = 0
    for item_data in plist.items:
        existing_item = (
            db.query(Item)
            .filter_by(
                store_id=plist.store_id,
                item_code=item_data["item_code"],
                variant=item_data["variant"],
            )
            .first()
        )
        if existing_item:
            for k, v in item_data.items():
                setattr(existing_item, k, v)
        else:
            db.add(Item(store_id=plist.store_id, **item_data))
        accepted += 1

    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type="PRICELIST",
            format_version=plist.format_version,
            store_id=plist.store_id,
            status="ACCEPTED",
            records_accepted=accepted,
            duplicates_skipped=0,
            rows_flagged=0,
        )
    )
    db.commit()
    return "PROCESSED"


def _ingest_tlog(db: Session, filename: str, fhash: str, content: str) -> str:
    batch = parse_tlog_json(content) if filename.lower().endswith(".json") else parse_tlog_xml(content)

    # Preload reference sets for unknown reference detection
    known_devices = {d.device_id for d in db.query(Device).filter_by(store_id=batch.store_id).all()}
    known_staff = {s.staff_id for s in db.query(Staff).filter_by(store_id=batch.store_id).all()} | {
        "0"
    }  # '0' is unattended self-checkout per spec
    known_depts = {d.code for d in db.query(Department).all()}
    known_items = {(i.item_code, i.variant) for i in db.query(Item).filter_by(store_id=batch.store_id).all()}
    known_accounts = {a.account_id for a in db.query(BusinessAccount).all()}

    accepted = 0
    duplicates = 0
    flagged_count = 0

    for ntx in batch.transactions:
        exists = db.query(Transaction.id).filter_by(store_id=batch.store_id, seq=ntx.seq).first()
        if exists is not None:
            duplicates += 1
            continue

        tx_flagged = False
        if known_devices and ntx.device_id not in known_devices:
            tx_flagged = True
            flagged_count += 1
            db.add(
                FlaggedRecord(
                    store_id=batch.store_id,
                    source_file=filename,
                    transaction_seq=ntx.seq,
                    entity_type="DEVICE",
                    reference_value=ntx.device_id,
                    reason=f"Unknown device '{ntx.device_id}' in store {batch.store_id}",
                )
            )

        if known_staff and ntx.staff_id not in known_staff:
            tx_flagged = True
            flagged_count += 1
            db.add(
                FlaggedRecord(
                    store_id=batch.store_id,
                    source_file=filename,
                    transaction_seq=ntx.seq,
                    entity_type="STAFF",
                    reference_value=ntx.staff_id,
                    reason=f"Unknown staff '{ntx.staff_id}' in store {batch.store_id}",
                )
            )

        tx_row = Transaction(
            store_id=batch.store_id,
            seq=ntx.seq,
            business_date=batch.business_date,
            batch_seq=batch.batch_seq,
            tx_type=ntx.tx_type,
            status=ntx.status,
            device_id=ntx.device_id,
            staff_id=ntx.staff_id,
            shift=ntx.shift,
            original_seq=ntx.original_seq,
            start_time=ntx.start_time,
            end_time=ntx.end_time,
            net_sales=ntx.net_sales,
            tax_total=ntx.tax_total,
            gift_card_loads=ntx.gift_card_loads,
            grand_total=ntx.grand_total,
            is_flagged=tx_flagged,
            source_file=filename,
        )
        db.add(tx_row)
        db.flush()

        for nl in ntx.lines:
            line_flagged = False
            if known_depts and nl.dept_code not in known_depts:
                line_flagged = True
                tx_row.is_flagged = True
                flagged_count += 1
                db.add(
                    FlaggedRecord(
                        store_id=batch.store_id,
                        source_file=filename,
                        transaction_seq=ntx.seq,
                        entity_type="DEPARTMENT",
                        reference_value=nl.dept_code,
                        reason=f"Unknown department '{nl.dept_code}' on line {nl.line_no}",
                    )
                )

            if nl.item_code:
                var = nl.variant or "000"
                if known_items and (nl.item_code, var) not in known_items:
                    line_flagged = True
                    tx_row.is_flagged = True
                    flagged_count += 1
                    db.add(
                        FlaggedRecord(
                            store_id=batch.store_id,
                            source_file=filename,
                            transaction_seq=ntx.seq,
                            entity_type="ITEM",
                            reference_value=f"{nl.item_code}:{var}",
                            reason=f"Unknown item '{nl.item_code}' (variant {var}) on line {nl.line_no}",
                        )
                    )

            db.add(
                TransactionLine(
                    transaction_id=tx_row.id,
                    line_no=nl.line_no,
                    item_code=nl.item_code,
                    variant=nl.variant,
                    description=nl.description,
                    dept_code=nl.dept_code,
                    qty=nl.qty,
                    unit_price=nl.unit_price,
                    amount=nl.amount,
                    tax_group_code=nl.tax_group_code,
                    status=nl.status,
                    is_flagged=line_flagged,
                )
            )

        for ngl in ntx.gift_card_lines:
            db.add(
                GiftCardEvent(
                    transaction_id=tx_row.id,
                    line_no=ngl.line_no,
                    action=ngl.action,
                    card_last4=ngl.card_last4,
                    amount=ngl.amount,
                )
            )

        for ntl in ntx.taxes:
            db.add(
                TransactionTax(
                    transaction_id=tx_row.id,
                    tax_group_code=ntl.tax_group_code,
                    taxable_amount=ntl.taxable_amount,
                    tax_amount=ntl.tax_amount,
                )
            )

        for ntn in ntx.tenders:
            db.add(
                Tender(
                    transaction_id=tx_row.id,
                    tender_type=ntn.tender_type,
                    amount=ntn.amount,
                    tendered=ntn.tendered,
                    change=ntn.change,
                    card_type=ntn.card_type,
                    last4=ntn.last4,
                    auth_code=ntn.auth_code,
                    wallet=ntn.wallet,
                    account_id=ntn.account_id,
                )
            )
            if ntn.tender_type == "ACCOUNT" and ntn.account_id:
                if known_accounts and ntn.account_id not in known_accounts:
                    tx_row.is_flagged = True
                    flagged_count += 1
                    db.add(
                        FlaggedRecord(
                            store_id=batch.store_id,
                            source_file=filename,
                            transaction_seq=ntx.seq,
                            entity_type="ACCOUNT",
                            reference_value=ntn.account_id,
                            reason=f"Unknown business account '{ntn.account_id}'",
                        )
                    )
                elif ntx.status == "COMPLETED" and ntn.account_id in known_accounts:
                    db.add(
                        BusinessAccountCharge(
                            account_id=ntn.account_id,
                            transaction_id=tx_row.id,
                            store_id=batch.store_id,
                            business_date=batch.business_date,
                            amount=ntn.amount,
                            charge_type="CHARGE",
                        )
                    )

        for ncd in ntx.cash_drops:
            db.add(
                CashDrop(
                    transaction_id=tx_row.id,
                    envelope=ncd.envelope,
                    amount=ncd.amount,
                    status=ncd.status,
                )
            )

        accepted += 1

    status = "DUPLICATE" if accepted == 0 and duplicates > 0 else "ACCEPTED"
    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type="TLOG",
            format_version=batch.format_version,
            store_id=batch.store_id,
            status=status,
            records_accepted=accepted,
            duplicates_skipped=duplicates,
            rows_flagged=flagged_count,
        )
    )
    db.commit()
    return "DUPLICATE" if status == "DUPLICATE" else "PROCESSED"


def _ingest_shift(db: Session, filename: str, fhash: str, content: str) -> str:
    shift = parse_shift_json(content) if filename.lower().endswith(".json") else parse_shift_xml(content)
    existing = (
        db.query(ShiftSummary)
        .filter_by(
            store_id=shift.store_id,
            business_date=shift.business_date,
            shift_no=shift.shift_no,
        )
        .first()
    )
    if existing:
        existing.opening_float = shift.opening_float
        existing.counted_cash = shift.counted_cash
        existing.payload_json = shift.payload
        existing.source_file = filename
        dup = 1
        acc = 0
    else:
        db.add(
            ShiftSummary(
                store_id=shift.store_id,
                business_date=shift.business_date,
                shift_no=shift.shift_no,
                opening_float=shift.opening_float,
                counted_cash=shift.counted_cash,
                payload_json=shift.payload,
                source_file=filename,
            )
        )
        dup = 0
        acc = 1

    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type="SHIFT",
            format_version=shift.format_version,
            store_id=shift.store_id,
            status="ACCEPTED" if acc else "DUPLICATE",
            records_accepted=acc,
            duplicates_skipped=dup,
            rows_flagged=0,
        )
    )
    db.commit()
    return "PROCESSED" if acc else "DUPLICATE"


def _ingest_eod(db: Session, filename: str, fhash: str, content: str) -> str:
    eod = parse_eod_json(content) if filename.lower().endswith(".json") else parse_eod_xml(content)
    existing = db.query(EodSummary).filter_by(store_id=eod.store_id, business_date=eod.business_date).first()
    if existing:
        existing.tx_count = eod.tx_count
        existing.net_sales = eod.net_sales
        existing.tax_total = eod.tax_total
        existing.gift_card_loads = eod.gift_card_loads
        existing.grand_total = eod.grand_total
        existing.payload_json = eod.payload
        existing.source_file = filename
        dup = 1
        acc = 0
    else:
        db.add(
            EodSummary(
                store_id=eod.store_id,
                business_date=eod.business_date,
                tx_count=eod.tx_count,
                net_sales=eod.net_sales,
                tax_total=eod.tax_total,
                gift_card_loads=eod.gift_card_loads,
                grand_total=eod.grand_total,
                payload_json=eod.payload,
                source_file=filename,
            )
        )
        dup = 0
        acc = 1

    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type="EOD",
            format_version=eod.format_version,
            store_id=eod.store_id,
            status="ACCEPTED" if acc else "DUPLICATE",
            records_accepted=acc,
            duplicates_skipped=dup,
            rows_flagged=0,
        )
    )
    db.commit()
    return "PROCESSED" if acc else "DUPLICATE"


def _ingest_ack_rej(db: Session, filename: str, fhash: str, content: str, ftype: str) -> str:
    res = parse_ack_or_rej_xml(content)
    batch_id = res.change_id
    batch = db.get(PriceChangeBatch, batch_id)
    if batch is not None and batch.store_id != res.store_id:
        batch_id = f"{res.change_id}-{res.store_id}"
        batch = db.get(PriceChangeBatch, batch_id)

    now_utc = datetime.now(UTC)
    if not batch:
        batch = PriceChangeBatch(
            change_id=batch_id,
            store_id=res.store_id,
            status=res.result,
            error_code=res.error_code,
            error_message=res.error_message,
            xml_filename=f"{res.change_id}.xml",
            ack_at=now_utc,
        )
        db.add(batch)
        db.flush()
    else:
        batch.status = res.result
        batch.error_code = res.error_code
        batch.error_message = res.error_message
        batch.ack_at = now_utc

    if res.kind == "REJ":
        for item in batch.items:
            item.status = "REJECTED"
            item.error_code = res.error_code
            item.error_message = res.error_message
    else:
        existing_items = {(i.item_code, i.variant, i.action): i for i in batch.items}
        for ir in res.item_results:
            key = (ir["code"], ir["variant"], ir["action"])
            target = existing_items.get(key)
            catalog_item = (
                db.query(Item)
                .filter_by(
                    store_id=res.store_id,
                    item_code=ir["code"],
                    variant=ir["variant"] or "000",
                )
                .first()
            )
            if target:
                target.status = ir["result"]
                target.error_code = ir["error_code"]
                target.error_message = ir["error_message"]
            else:
                target = PriceChangeItem(
                    change_id=batch.change_id,
                    action=ir["action"] or "update",
                    item_code=ir["code"],
                    variant=ir["variant"] or "",
                    description=catalog_item.description if catalog_item else None,
                    dept_code=catalog_item.dept_code if catalog_item else None,
                    old_price=catalog_item.price if catalog_item else None,
                    new_price=catalog_item.price if catalog_item else None,
                    status=ir["result"],
                    error_code=ir["error_code"],
                    error_message=ir["error_message"],
                )
                db.add(target)

            if ir["result"] == "APPLIED":
                if catalog_item and target:
                    if target.action == "update" and target.new_price is not None:
                        catalog_item.price = target.new_price
                    elif target.action == "deactivate":
                        catalog_item.active = False
                elif catalog_item is None and target and target.action == "add":
                    db.add(
                        Item(
                            store_id=res.store_id,
                            item_code=target.item_code,
                            variant=target.variant or "000",
                            description=target.description or target.item_code,
                            dept_code=target.dept_code or "10",
                            price=target.new_price or Decimal("1.00"),
                            tax_group_code=target.tax_group_code or "T0",
                            min_age=target.min_age or 0,
                            unit=target.unit or "EA",
                            containers=target.containers or 0,
                            active=True,
                        )
                    )

    db.add(
        ImportLog(
            filename=filename,
            file_hash=fhash,
            file_type=ftype,
            format_version="2.1",
            store_id=res.store_id,
            status="ACCEPTED",
            records_accepted=1,
            duplicates_skipped=0,
            rows_flagged=0,
        )
    )
    db.commit()
    return "PROCESSED"
