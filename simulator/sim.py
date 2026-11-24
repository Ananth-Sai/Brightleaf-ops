"""Standalone In-Store Hub Simulator (Module 6).

Plays the role of the BL01 and BL02 in-store hubs without hardware:
1. Replays historical files from data_package/outbox/ into live_hub/outbox/ in time order.
2. Polls live_hub/inbox/ (ignoring *.tmp), validates ChangeFile XMLs against section 7.1
   of the spec, updates its price list, moves files to inbox/processed/, and writes
   ACK_<store>_<changeId>.xml or REJ_<store>_<changeId>.xml to live_hub/outbox/.
3. On request, re-emits an already-sent file or emits a damaged file for live demos.
4. Logs all activity to live_hub/simulator.log and stdout.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

PRICE_RE = re.compile(r"^\d+\.\d{2}$")
TIMESTAMP_RE = re.compile(r"(2026-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})")
VALID_STORES = {"BL01", "BL02"}
FORBIDDEN_TAGS = {"Accounts", "Account", "Staff", "Devices", "Device", "Departments", "Department"}


def extract_logical_timestamp(path: Path) -> tuple[int, str, str]:
    """Return a sort key (priority, timestamp_str, filename) for chronological replay.

    PRICELIST files get priority 0 so initial catalogs exist when the hub starts.
    Other files are sorted by their embedded creation/close/process timestamp.
    """
    name = path.name
    if name.startswith("PRICELIST_"):
        return (0, "2026-10-01 00:00:00", name)

    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:600]
    except OSError:
        head = ""

    match = TIMESTAMP_RE.search(head)
    if match:
        ts = match.group(1).replace("T", " ")
        return (1, ts, name)

    date_match = re.search(r"(2026\d{4})", name)
    if date_match:
        d = date_match.group(1)
        return (1, f"{d[:4]}-{d[4:6]}-{d[6:8]} 21:00:00", name)

    return (2, "2026-10-15 00:00:00", name)


class HubSimulator:
    """File-based simulator for Brightleaf Market in-store hubs (BL01 & BL02)."""

    def __init__(self, source_dir: Path, live_dir: Path) -> None:
        self.source_dir = source_dir.resolve()
        self.source_outbox = self.source_dir / "outbox"
        self.live_dir = live_dir.resolve()
        self.outbox_dir = self.live_dir / "outbox"
        self.inbox_dir = self.live_dir / "inbox"
        self.processed_dir = self.inbox_dir / "processed"
        self.state_file = self.live_dir / "sim_state.json"
        self.log_file = self.live_dir / "simulator.log"

        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)

        self.emitted_files: list[str] = []
        self.applied_change_ids: dict[str, set[str]] = {"BL01": set(), "BL02": set()}
        self.catalogs: dict[str, dict] = {}

        self._load_state()
        self._load_catalogs()

    def log(self, message: str) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] {message}"
        print(line, flush=True)
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _load_state(self) -> None:
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                self.emitted_files = data.get("emitted_files", [])
                for store in VALID_STORES:
                    self.applied_change_ids[store] = set(
                        data.get("applied_change_ids", {}).get(store, [])
                    )
            except (OSError, json.JSONDecodeError):
                pass

    def _save_state(self) -> None:
        data = {
            "emitted_files": self.emitted_files,
            "applied_change_ids": {s: sorted(ids) for s, ids in self.applied_change_ids.items()},
        }
        self.state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _load_catalogs(self) -> None:
        """Load departments, tax groups, and items per store from PRICELIST XML."""
        for store in VALID_STORES:
            plist_path = self.outbox_dir / f"PRICELIST_{store}.xml"
            if not plist_path.exists():
                plist_path = self.source_outbox / f"PRICELIST_{store}.xml"

            tax_groups: set[str] = set()
            departments: set[str] = set()
            items: dict[tuple[str, str], dict[str, str]] = {}

            if plist_path.exists():
                root = ET.fromstring(plist_path.read_text(encoding="utf-8"))
                for tg in root.findall("./TaxGroups/TaxGroup"):
                    if tg.get("code"):
                        tax_groups.add(tg.attrib["code"])
                for dept in root.findall("./Departments/Department"):
                    if dept.get("code"):
                        departments.add(dept.attrib["code"])
                for item in root.findall("./Items/Item"):
                    code = item.get("code", "")
                    variant = item.get("variant", "000")
                    items[(code, variant)] = dict(item.attrib)

            self.catalogs[store] = {
                "tax_groups": tax_groups,
                "departments": departments,
                "items": items,
            }

    def _write_updated_pricelist(self, store: str) -> None:
        """Persist updated store catalog to live_hub/outbox/PRICELIST_<store>.xml."""
        src_path = self.outbox_dir / f"PRICELIST_{store}.xml"
        if not src_path.exists():
            src_path = self.source_outbox / f"PRICELIST_{store}.xml"
        if not src_path.exists():
            return

        root = ET.fromstring(src_path.read_text(encoding="utf-8"))
        items_el = root.find("Items")
        if items_el is not None:
            items_el.clear()
            for (_, _), attrs in sorted(self.catalogs[store]["items"].items()):
                ET.SubElement(items_el, "Item", attrs)

        ET.indent(root, space="  ")
        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        (self.outbox_dir / f"PRICELIST_{store}.xml").write_bytes(xml_bytes)

    def get_ordered_source_files(self) -> list[Path]:
        files = [p for p in self.source_outbox.iterdir() if p.is_file()]
        return sorted(files, key=extract_logical_timestamp)

    def emit_next_file(self) -> Path | None:
        """Emit the next un-emitted source file into live_hub/outbox/."""
        emitted_set = set(self.emitted_files)
        for src in self.get_ordered_source_files():
            if src.name not in emitted_set:
                dest = self.outbox_dir / src.name
                shutil.copyfile(src, dest)
                self.emitted_files.append(src.name)
                self._save_state()
                self.log(f"EMIT outbox/{src.name}")
                return dest
        return None

    def re_emit_file(self, filename: str | None = None, as_copy: bool = False) -> Path:
        """Re-emit an already-sent file (or the first TLOG) to demonstrate duplicate handling."""
        if not filename:
            tlogs = [f for f in self.emitted_files if f.startswith("TLOG_")]
            filename = tlogs[-1] if tlogs else "TLOG_BL01_000001.xml"

        src = self.source_outbox / filename
        if not src.exists():
            raise FileNotFoundError(f"Source file not found: {src}")

        target_name = f"DUP_{filename}" if as_copy else filename
        dest = self.outbox_dir / target_name
        shutil.copyfile(src, dest)
        self.log(f"RE-EMIT outbox/{target_name} (from {filename})")
        return dest

    def emit_damaged_file(self, store: str = "BL01", filename: str | None = None) -> Path:
        """Emit a corrupted XML file into outbox/ to test quarantine handling."""
        target_name = filename or f"TLOG_{store}_999999_DAMAGED.xml"
        dest = self.outbox_dir / target_name
        corrupted = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<TransactionLog formatVersion="2.1" storeId="{store}" businessDate="2026-10-14">\n'
            '  <Transaction seq="999999" type="SALE" status="COMPLETED">\n'
            '    <ItemLine line="1" desc="TRUNCATED_CORRUPT_XML"\n'
        )
        dest.write_text(corrupted, encoding="utf-8")
        self.log(f"EMIT-DAMAGED outbox/{target_name}")
        return dest

    def process_inbox(self) -> list[Path]:
        """Poll inbox/, ignore *.tmp, validate change files, and write ACK or REJ to outbox/."""
        results: list[Path] = []
        candidates = sorted(
            p for p in self.inbox_dir.iterdir()
            if p.is_file() and not p.name.endswith(".tmp") and not p.name.startswith(".")
        )
        for path in candidates:
            out_path = self._process_single_change_file(path)
            shutil.move(str(path), str(self.processed_dir / path.name))
            results.append(out_path)
        return results

    def _process_single_change_file(self, path: Path) -> Path:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fallback_change_id = path.stem
        fallback_store = "BL01"

        try:
            raw_text = path.read_text(encoding="utf-8")
            root = ET.fromstring(raw_text)
        except Exception:
            return self._write_rej(
                fallback_store,
                fallback_change_id,
                now_str,
                "E302",
                "File is not well-formed XML.",
            )

        if root.tag != "ChangeFile":
            return self._write_rej(
                root.get("storeId", fallback_store),
                root.get("changeId", fallback_change_id),
                now_str,
                "E302",
                "Root element must be ChangeFile.",
            )

        change_id = root.get("changeId", "").strip() or fallback_change_id
        store_id = root.get("storeId", "").strip()

        if store_id not in VALID_STORES:
            return self._write_rej(
                store_id or fallback_store,
                change_id,
                now_str,
                "E301",
                "storeId does not match the hub.",
            )

        for child in root:
            if child.tag in FORBIDDEN_TAGS or child.tag != "Items":
                if child.tag in FORBIDDEN_TAGS:
                    return self._write_rej(
                        store_id,
                        change_id,
                        now_str,
                        "E410",
                        "Account, staff, device and department maintenance is not accepted through files.",
                    )
                return self._write_rej(
                    store_id,
                    change_id,
                    now_str,
                    "E302",
                    f"Unexpected element <{child.tag}> in ChangeFile.",
                )

        items_el = root.find("Items")
        if items_el is None or len(items_el) == 0:
            return self._write_rej(
                store_id,
                change_id,
                now_str,
                "E302",
                "ChangeFile must contain an <Items> element with at least one <Item>.",
            )

        if change_id in self.applied_change_ids[store_id]:
            ack_root = ET.Element(
                "ChangeAck",
                {
                    "changeId": change_id,
                    "storeId": store_id,
                    "processed": now_str,
                    "result": "ALREADY_APPLIED",
                },
            )
            return self._write_xml_outbox(f"ACK_{store_id}_{change_id}.xml", ack_root)

        catalog = self.catalogs[store_id]
        item_results: list[dict[str, str]] = []
        applied_count = 0
        rejected_count = 0

        for item_el in items_el:
            if item_el.tag != "Item":
                continue
            res = self._validate_and_apply_item(item_el, catalog)
            item_results.append(res)
            if res["result"] == "APPLIED":
                applied_count += 1
            else:
                rejected_count += 1

        if applied_count > 0 and rejected_count == 0:
            overall = "APPLIED"
        elif applied_count > 0 and rejected_count > 0:
            overall = "PARTIAL"
        else:
            overall = "REJECTED"

        if applied_count > 0:
            self.applied_change_ids[store_id].add(change_id)
            self._save_state()
            self._write_updated_pricelist(store_id)

        ack_root = ET.Element(
            "ChangeAck",
            {
                "changeId": change_id,
                "storeId": store_id,
                "processed": now_str,
                "result": overall,
            },
        )
        for ir in item_results:
            ET.SubElement(ack_root, "ItemResult", ir)

        return self._write_xml_outbox(f"ACK_{store_id}_{change_id}.xml", ack_root)

    def _validate_and_apply_item(self, item_el: ET.Element, catalog: dict) -> dict[str, str]:
        action = item_el.get("action", "").strip()
        code = item_el.get("code", "").strip()
        variant = item_el.get("variant")
        base_info = {"code": code, "variant": variant or "", "action": action}

        if variant is None or variant.strip() == "":
            return {
                **base_info,
                "result": "REJECTED",
                "errorCode": "E312",
                "message": "Variant is required. Send 000 for the base item.",
            }
        variant = variant.strip()
        base_info["variant"] = variant

        desc = item_el.get("description")
        if desc is not None and len(desc) > 24:
            return {
                **base_info,
                "result": "REJECTED",
                "errorCode": "E315",
                "message": "Description longer than 24 characters.",
            }

        key = (code, variant)
        exists = key in catalog["items"]

        if action in ("update", "deactivate") and not exists:
            return {
                **base_info,
                "result": "REJECTED",
                "errorCode": "E330",
                "message": "Item does not exist on the hub.",
            }
        if action == "add" and exists:
            return {
                **base_info,
                "result": "REJECTED",
                "errorCode": "E331",
                "message": "Item already exists on the hub.",
            }

        if action in ("add", "update"):
            price_str = item_el.get("price", "")
            if not PRICE_RE.match(price_str):
                return {
                    **base_info,
                    "result": "REJECTED",
                    "errorCode": "E318",
                    "message": "Price must have exactly 2 decimal places between 0.01 and 999.99.",
                }
            try:
                price_val = Decimal(price_str)
            except InvalidOperation:
                price_val = Decimal("0")
            if price_val <= Decimal("0.00") or price_val > Decimal("999.99"):
                return {
                    **base_info,
                    "result": "REJECTED",
                    "errorCode": "E318",
                    "message": "Price must be greater than 0.00 and at most 999.99.",
                }

        dept = item_el.get("dept")
        if action == "add" or dept is not None:
            if not dept or dept not in catalog["departments"]:
                return {
                    **base_info,
                    "result": "REJECTED",
                    "errorCode": "E320",
                    "message": "Department does not exist on the hub.",
                }

        tax_group = item_el.get("taxGroup")
        if action == "add" or tax_group is not None:
            if not tax_group or tax_group not in catalog["tax_groups"]:
                return {
                    **base_info,
                    "result": "REJECTED",
                    "errorCode": "E321",
                    "message": "Tax group does not exist on the hub.",
                }

        if action == "update":
            record = catalog["items"][key]
            record["price"] = item_el.attrib["price"]
            if desc is not None:
                record["description"] = desc
            if dept is not None:
                record["dept"] = dept
            if tax_group is not None:
                record["taxGroup"] = tax_group
        elif action == "add":
            catalog["items"][key] = {
                "code": code,
                "variant": variant,
                "description": desc or "",
                "dept": dept or "10",
                "price": item_el.attrib["price"],
                "taxGroup": tax_group or "T0",
                "minAge": item_el.get("minAge", "0"),
                "unit": item_el.get("unit", "EA"),
                "containers": item_el.get("containers", "0"),
                "active": "Y",
            }
        elif action == "deactivate":
            catalog["items"][key]["active"] = "N"
        else:
            return {
                **base_info,
                "result": "REJECTED",
                "errorCode": "E302",
                "message": f"Unsupported item action '{action}'.",
            }

        return {**base_info, "result": "APPLIED"}

    def _write_rej(
        self, store_id: str, change_id: str, processed: str, error_code: str, message: str
    ) -> Path:
        rej_root = ET.Element(
            "ChangeReject",
            {
                "changeId": change_id,
                "storeId": store_id,
                "processed": processed,
                "errorCode": error_code,
                "message": message,
            },
        )
        return self._write_xml_outbox(f"REJ_{store_id}_{change_id}.xml", rej_root)

    def _write_xml_outbox(self, filename: str, root: ET.Element) -> Path:
        ET.indent(root, space="  ")
        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        out_path = self.outbox_dir / filename
        out_path.write_bytes(xml_bytes)
        self.log(f"INBOX-RESULT outbox/{filename} ({root.get('result') or root.get('errorCode')})")
        return out_path

    def reset(self) -> None:
        """Clear live_hub/ so a fresh simulation can start."""
        if self.live_dir.exists():
            shutil.rmtree(self.live_dir)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self.emitted_files = []
        self.applied_change_ids = {"BL01": set(), "BL02": set()}
        self._save_state()
        self._load_catalogs()
        self.log("RESET live_hub/ state cleared")

    def run_loop(
        self, days_per_minute: float = 1.0, max_files: int | None = None
    ) -> int:
        """Continuously emit outbox files and poll inbox/."""
        total_files = len(self.get_ordered_source_files())
        # 14 business days across total_files -> interval per file in seconds
        files_per_day = max(total_files / 14.0, 1.0)
        interval_sec = 60.0 / (days_per_minute * files_per_day) if days_per_minute > 0 else 0.0

        self.log(
            f"START simulator (days_per_minute={days_per_minute}, interval={interval_sec:.2f}s)"
        )
        emitted_this_run = 0
        try:
            while True:
                self.process_inbox()
                emitted = self.emit_next_file()
                if emitted is not None:
                    emitted_this_run += 1
                    if max_files is not None and emitted_this_run >= max_files:
                        self.log(f"STOP reached max_files={max_files}")
                        break
                elif max_files is not None:
                    break

                if interval_sec > 0:
                    time.sleep(interval_sec)
                elif emitted is None:
                    break
        except KeyboardInterrupt:
            self.log("STOP simulator interrupted by user")
        return emitted_this_run


def build_parser() -> argparse.ArgumentParser:
    default_src = (
        Path(__file__).resolve().parents[2]
        / "data_package-20261123T103445Z-1-001"
        / "data_package"
    )
    default_live = Path(__file__).resolve().parents[1] / "live_hub"

    parser = argparse.ArgumentParser(description="Brightleaf Market In-Store Hub Simulator")
    parser.add_argument("--source-dir", type=Path, default=default_src)
    parser.add_argument("--live-dir", type=Path, default=default_live)

    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Replay outbox files and watch inbox")
    run_p.add_argument(
        "--days-per-minute",
        type=float,
        default=1.0,
        help="Simulation speed in business days per minute (0 for instant replay)",
    )
    run_p.add_argument("--max-files", type=int, default=None, help="Stop after N files")

    re_p = sub.add_parser("re-emit", help="Re-emit an already-sent file")
    re_p.add_argument("--file", type=str, default=None, help="Filename to re-emit")
    re_p.add_argument("--as-copy", action="store_true", help="Emit as DUP_<file>")

    dam_p = sub.add_parser("emit-damaged", help="Emit a corrupted XML file")
    dam_p.add_argument("--store", type=str, default="BL01", choices=["BL01", "BL02"])

    sub.add_parser("process-inbox", help="Process pending inbox change files once")
    sub.add_parser("reset", help="Clear live_hub directory and simulator state")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    sim = HubSimulator(source_dir=args.source_dir, live_dir=args.live_dir)

    if args.command == "run":
        sim.run_loop(days_per_minute=args.days_per_minute, max_files=args.max_files)
    elif args.command == "re-emit":
        sim.re_emit_file(filename=args.file, as_copy=args.as_copy)
    elif args.command == "emit-damaged":
        sim.emit_damaged_file(store=args.store)
    elif args.command == "process-inbox":
        sim.process_inbox()
    elif args.command == "reset":
        sim.reset()


if __name__ == "__main__":
    main()
