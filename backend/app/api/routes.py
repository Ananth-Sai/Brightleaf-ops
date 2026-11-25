"""REST API endpoints for the Brightleaf Market Operations Platform."""

from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.ask_stores import ask_stores_question
from app.ai.eval_invoices import GROUND_TRUTH, run_invoice_evaluation
from app.ai.invoices import (
    extract_invoice_file,
    list_saved_invoices,
    save_reviewed_invoice,
)
from app.config import settings
from app.connector.ingestor import ingest_outbox_directory, ingest_single_file
from app.db.models import FlaggedRecord, ImportLog, QuarantinedFile
from app.db.session import get_db
from app.services.dashboard import (
    get_available_dates_and_stores,
    get_daily_dashboard,
    get_transaction_detail,
    search_transactions,
)
from app.services.pricing import (
    list_business_accounts_with_statements,
    list_catalog_items,
    list_price_change_batches,
    preview_bulk_price_change,
    submit_price_change_batch,
)
from app.services.reconciliation import (
    list_reconciliation_overview,
    reconcile_store_day,
)

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

router = APIRouter(prefix="/api")


def _resolve_data_dir() -> Path:
    candidates = [
        settings.data_package_dir,
        Path(__file__).resolve().parents[4] / "data_package-20261123T103445Z-1-001" / "data_package",
    ]
    for c in candidates:
        if c.exists():
            return c.resolve()
    return candidates[-1].resolve()


def _resolve_live_dir() -> Path:
    return (Path(__file__).resolve().parents[3] / "live_hub").resolve()


class BulkPreviewRequest(BaseModel):
    store_id: str = "BL01"
    dept_code: str | None = None
    percent_change: str = "5.0"
    round_end_digit: int | None = 9


class PriceChangeSubmitRequest(BaseModel):
    store_id: str = "BL01"
    change_id: str | None = None
    items: list[dict[str, Any]]
    auto_process_simulator: bool = True


class SampleInvoiceExtractRequest(BaseModel):
    filename: str
    store_id: str = "BL01"
    target_margin_pct: str = "35.0"


class AskStoresRequest(BaseModel):
    question: str


class SimulatorActionRequest(BaseModel):
    action: str  # emit_batch, re_emit, emit_damaged, process_inbox, sync_outbox
    count: int = 5
    store_id: str = "BL01"
    filename: str | None = None


@router.get("/meta")
def api_meta(db: Session = Depends(get_db)) -> dict:
    return get_available_dates_and_stores(db)


@router.get("/dashboard")
def api_daily_dashboard(
    store_id: str = Query(default="BL01"),
    business_date: date = Query(default=date(2026, 10, 14)),
    db: Session = Depends(get_db),
) -> dict:
    return get_daily_dashboard(db, store_id=store_id, business_date=business_date)


@router.get("/transactions")
def api_search_transactions(
    store_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    dept_code: str | None = None,
    tender_type: str | None = None,
    event_type: str | None = None,
    search_q: str | None = None,
    flagged_only: bool = False,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[dict]:
    return search_transactions(
        db=db,
        store_id=store_id,
        start_date=start_date,
        end_date=end_date,
        dept_code=dept_code,
        tender_type=tender_type,
        event_type=event_type,
        search_q=search_q,
        flagged_only=flagged_only,
        limit=limit,
    )


@router.get("/transactions/{store_id}/{seq}")
def api_transaction_detail(store_id: str, seq: int, db: Session = Depends(get_db)) -> dict:
    detail = get_transaction_detail(db, store_id=store_id, seq=seq)
    if not detail:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return detail


@router.get("/reconciliation")
def api_reconciliation_overview(store_id: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    return list_reconciliation_overview(db, store_id=store_id)


@router.get("/reconciliation/{store_id}/{business_date}")
def api_reconciliation_detail(store_id: str, business_date: date, db: Session = Depends(get_db)) -> dict:
    return reconcile_store_day(db, store_id=store_id, business_date=business_date)


@router.get("/imports")
def api_import_audit(limit: int = 100, db: Session = Depends(get_db)) -> dict:
    logs = db.query(ImportLog).order_by(ImportLog.id.desc()).limit(limit).all()
    quarantined = db.query(QuarantinedFile).order_by(QuarantinedFile.id.desc()).all()
    flagged = db.query(FlaggedRecord).order_by(FlaggedRecord.id.desc()).limit(100).all()
    return {
        "import_logs": [
            {
                "id": lg.id,
                "filename": lg.filename,
                "file_hash": lg.file_hash[:12],
                "file_type": lg.file_type,
                "format_version": lg.format_version,
                "store_id": lg.store_id,
                "status": lg.status,
                "records_accepted": lg.records_accepted,
                "duplicates_skipped": lg.duplicates_skipped,
                "rows_flagged": lg.rows_flagged,
                "imported_at": lg.imported_at.isoformat(),
            }
            for lg in logs
        ],
        "quarantined_files": [
            {
                "id": q.id,
                "filename": q.filename,
                "file_hash": q.file_hash[:12],
                "reason": q.reason,
                "quarantined_at": q.quarantined_at.isoformat(),
            }
            for q in quarantined
        ],
        "flagged_records": [
            {
                "id": f.id,
                "store_id": f.store_id,
                "source_file": f.source_file,
                "transaction_seq": f.transaction_seq,
                "entity_type": f.entity_type,
                "reference_value": f.reference_value,
                "reason": f.reason,
                "created_at": f.created_at.isoformat(),
            }
            for f in flagged
        ],
    }


@router.get("/catalog")
def api_catalog(
    store_id: str = "BL01",
    dept_code: str | None = None,
    tax_group: str | None = None,
    search_q: str | None = None,
    active_only: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    return list_catalog_items(
        db=db,
        store_id=store_id,
        dept_code=dept_code,
        tax_group=tax_group,
        search_q=search_q,
        active_only=active_only,
    )


@router.post("/prices/preview-bulk")
def api_preview_bulk(req: BulkPreviewRequest, db: Session = Depends(get_db)) -> list[dict]:
    return preview_bulk_price_change(
        db=db,
        store_id=req.store_id,
        dept_code=req.dept_code,
        percent_change=Decimal(req.percent_change),
        round_end_digit=req.round_end_digit,
    )


@router.post("/prices/changes")
def api_submit_price_changes(req: PriceChangeSubmitRequest, db: Session = Depends(get_db)) -> dict:
    live_dir = _resolve_live_dir()
    inbox_dir = live_dir / "inbox"
    try:
        batch = submit_price_change_batch(
            db=db,
            inbox_dir=inbox_dir,
            store_id=req.store_id,
            items=req.items,
            change_id=req.change_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if req.auto_process_simulator:
        from simulator.sim import HubSimulator

        sim = HubSimulator(source_dir=_resolve_data_dir(), live_dir=live_dir)
        ack_files = sim.process_inbox()
        for ack_path in ack_files:
            ingest_single_file(db, ack_path)
        from app.services.pricing import get_price_change_batch

        batch = get_price_change_batch(db, batch["change_id"])

    return batch


@router.get("/prices/changes")
def api_list_price_changes(store_id: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    return list_price_change_batches(db, store_id=store_id)


@router.get("/business-accounts")
def api_business_accounts(month: str = "2026-10", db: Session = Depends(get_db)) -> list[dict]:
    return list_business_accounts_with_statements(db, month=month)


@router.get("/invoices/samples")
def api_list_sample_invoices() -> list[dict]:
    inv_dir = _resolve_data_dir() / "invoices"
    samples: list[dict] = []
    if inv_dir.exists():
        for p in sorted(inv_dir.iterdir()):
            if p.is_file():
                samples.append(
                    {
                        "filename": p.name,
                        "type": "PDF" if p.suffix.lower() == ".pdf" else "Photo (JPG)",
                        "size_kb": round(p.stat().st_size / 1024, 1),
                    }
                )
    return samples


@router.post("/invoices/extract-sample")
def api_extract_sample_invoice(req: SampleInvoiceExtractRequest, db: Session = Depends(get_db)) -> dict:
    fpath = _resolve_data_dir() / "invoices" / req.filename
    if not fpath.exists():
        raise HTTPException(status_code=404, detail=f"Sample invoice {req.filename} not found")
    try:
        return extract_invoice_file(
            db=db,
            file_path=fpath,
            store_id=req.store_id,
            target_margin_pct=Decimal(req.target_margin_pct),
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/invoices/upload")
def api_upload_invoice(
    file: UploadFile = File(...),
    store_id: str = Form(default="BL01"),
    target_margin_pct: str = Form(default="35.0"),
    db: Session = Depends(get_db),
) -> dict:
    suffix = Path(file.filename or "invoice.pdf").suffix or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        res = extract_invoice_file(
            db=db,
            file_path=tmp_path,
            store_id=store_id,
            target_margin_pct=Decimal(target_margin_pct),
        )
        res["filename"] = file.filename or tmp_path.name
        return res
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)


@router.post("/invoices/save")
def api_save_invoice(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict:
    return save_reviewed_invoice(db, payload)


@router.get("/invoices")
def api_list_saved_invoices(db: Session = Depends(get_db)) -> list[dict]:
    return list_saved_invoices(db)


@router.post("/invoices/eval")
def api_evaluate_invoices() -> dict:
    inv_dir = _resolve_data_dir() / "invoices"
    try:
        return run_invoice_evaluation(inv_dir)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/invoices/ground-truth")
def api_invoices_ground_truth() -> dict:
    return {k: {fk: str(fv) for fk, fv in v.items()} for k, v in GROUND_TRUTH.items()}


@router.post("/ai/ask")
def api_ask_stores(req: AskStoresRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return ask_stores_question(db, req.question)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/simulator/action")
def api_simulator_action(req: SimulatorActionRequest, db: Session = Depends(get_db)) -> dict:
    """Trigger Hub Simulator actions for live demonstration and ingest new outbox files."""
    from simulator.sim import HubSimulator

    data_dir = _resolve_data_dir()
    live_dir = _resolve_live_dir()
    sim = HubSimulator(source_dir=data_dir, live_dir=live_dir)

    if req.action == "emit_batch":
        count = sim.run_loop(days_per_minute=0, max_files=req.count)
        stats = ingest_outbox_directory(db, sim.outbox_dir)
        return {"action": "emit_batch", "emitted": count, "ingest_stats": stats}

    if req.action == "re_emit":
        path = sim.re_emit_file(filename=req.filename, as_copy=True)
        status = ingest_single_file(db, path)
        return {"action": "re_emit", "file": path.name, "ingest_result": status}

    if req.action == "emit_damaged":
        path = sim.emit_damaged_file(store=req.store_id)
        status = ingest_single_file(db, path)
        return {"action": "emit_damaged", "file": path.name, "ingest_result": status}

    if req.action == "process_inbox":
        paths = sim.process_inbox()
        for p in paths:
            ingest_single_file(db, p)
        return {"action": "process_inbox", "processed": [p.name for p in paths]}

    if req.action == "sync_outbox":
        stats = ingest_outbox_directory(db, sim.outbox_dir)
        return {"action": "sync_outbox", "ingest_stats": stats}

    raise HTTPException(status_code=400, detail=f"Unknown simulator action: {req.action}")
