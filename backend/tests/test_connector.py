import shutil
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.connector.ingestor import ingest_outbox_directory, ingest_single_file
from app.db.base import Base
from app.db.models import (
    EodSummary,
    FlaggedRecord,
    ImportLog,
    Item,
    QuarantinedFile,
    ShiftSummary,
    Transaction,
)
from app.db.seed import load_master_data

DATA_DIR = (
    Path(__file__).resolve().parents[3]
    / "data_package-20261123T103445Z-1-001"
    / "data_package"
)


def make_db() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    load_master_data(db, DATA_DIR)
    return db


def test_ingest_v2_xml_and_v3_json_and_idempotency(tmp_path: Path) -> None:
    db = make_db()
    outbox = DATA_DIR / "outbox"

    # Ingest pricelists
    assert ingest_single_file(db, outbox / "PRICELIST_BL01.xml") == "PROCESSED"
    assert ingest_single_file(db, outbox / "PRICELIST_BL02.xml") == "PROCESSED"
    assert db.query(Item).count() > 50

    # Ingest v2 XML TLOG and v3 JSON TLOG
    assert ingest_single_file(db, outbox / "TLOG_BL01_000001.xml") == "PROCESSED"
    tx_count_after_first = db.query(Transaction).count()
    assert tx_count_after_first == 40

    # Re-ingesting exact same file is skipped
    assert ingest_single_file(db, outbox / "TLOG_BL01_000001.xml") == "SKIPPED"
    assert db.query(Transaction).count() == tx_count_after_first

    # Re-ingesting a copied/renamed duplicate file is detected as DUPLICATE
    dup_file = tmp_path / "DUP_TLOG_BL01_000001.xml"
    shutil.copyfile(outbox / "TLOG_BL01_000001.xml", dup_file)
    assert ingest_single_file(db, dup_file) == "DUPLICATE"
    assert db.query(Transaction).count() == tx_count_after_first

    # Ingest v3 JSON TLOG, SHIFT, and EOD
    assert ingest_single_file(db, outbox / "TLOG_BL02_000071.json") == "PROCESSED"
    assert ingest_single_file(db, outbox / "SHIFT_BL01_20261001_1.xml") == "PROCESSED"
    assert ingest_single_file(db, outbox / "SHIFT_BL02_20261014_1.json") == "PROCESSED"
    assert ingest_single_file(db, outbox / "EOD_BL01_20261001.xml") == "PROCESSED"
    assert ingest_single_file(db, outbox / "EOD_BL01_20261010.json") == "PROCESSED"

    assert db.query(ShiftSummary).count() == 2
    assert db.query(EodSummary).count() == 2


def test_quarantine_damaged_file_and_full_package_ingest() -> None:
    db = make_db()
    outbox = DATA_DIR / "outbox"

    # Full directory ingestion on the real data_package/outbox
    stats = ingest_outbox_directory(db, outbox)
    assert stats["processed"] > 200
    assert stats["quarantined"] >= 1

    # Verify TLOG_BL02_000047.xml was quarantined
    q_files = {q.filename for q in db.query(QuarantinedFile).all()}
    assert "TLOG_BL02_000047.xml" in q_files

    # Verify unknown references were flagged and retained (not dropped)
    flagged = db.query(FlaggedRecord).all()
    assert len(flagged) >= 1
    assert db.query(ImportLog).count() > 200
