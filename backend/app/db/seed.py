import csv
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import BusinessAccount, Device, Staff, Store


def load_master_data(db: Session, data_dir: Path | None = None) -> dict[str, int]:
    """Idempotently seed stores, devices, staff, and business accounts from data_package."""
    base = data_dir or settings.data_package_dir
    counts = {"stores": 0, "devices": 0, "staff": 0, "business_accounts": 0}

    with (base / "master" / "stores.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not db.get(Store, row["store_id"]):
                db.add(Store(**row))
                counts["stores"] += 1
    db.flush()

    with (base / "master" / "devices.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            exists = (
                db.query(Device)
                .filter_by(store_id=row["store_id"], device_id=row["device_id"])
                .first()
            )
            if not exists:
                db.add(Device(**row))
                counts["devices"] += 1

    with (base / "master" / "staff.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            exists = (
                db.query(Staff)
                .filter_by(store_id=row["store_id"], staff_id=row["staff_id"])
                .first()
            )
            if not exists:
                db.add(Staff(**row))
                counts["staff"] += 1

    with (base / "business_accounts.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not db.get(BusinessAccount, row["account_id"]):
                db.add(
                    BusinessAccount(
                        account_id=row["account_id"],
                        business_name=row["business_name"],
                        home_store=row["home_store"],
                        credit_limit=Decimal(row["credit_limit"]),
                        terms=row["terms"],
                        status=row["status"],
                    )
                )
                counts["business_accounts"] += 1

    db.commit()
    return counts
