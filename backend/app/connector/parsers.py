"""Unified parsers for v2 (XML) and v3 (JSON) hub files into common internal dataclasses."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from app.connector.schemas import (
    NormalizedBatch,
    NormalizedCashDrop,
    NormalizedChangeResult,
    NormalizedEodSummary,
    NormalizedGiftCardLine,
    NormalizedItemLine,
    NormalizedPriceList,
    NormalizedShiftSummary,
    NormalizedTaxLine,
    NormalizedTender,
    NormalizedTransaction,
)

TIMESTAMP_RE = re.compile(r"(2026-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})")


def extract_logical_timestamp(path: Path) -> tuple[int, str, str]:
    """Return a sort key (priority, timestamp_str, filename) for chronological processing."""
    name = path.name
    if name.startswith("PRICELIST_"):
        return (0, "2026-10-01 00:00:00", name)
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:600]
    except OSError:
        head = ""
    match = TIMESTAMP_RE.search(head)
    if match:
        return (1, match.group(1).replace("T", " "), name)
    date_match = re.search(r"(2026\d{4})", name)
    if date_match:
        d = date_match.group(1)
        return (1, f"{d[:4]}-{d[4:6]}-{d[6:8]} 21:00:00", name)
    return (2, "2026-10-15 00:00:00", name)


def norm_dept(code: str | None) -> str:
    """Normalize v2 ('10') and v3 ('010') department codes to canonical 2-digit strings."""
    if not code:
        return "99"
    stripped = code.strip().lstrip("0")
    return stripped or "0"


def minor_to_dec(minor: int | str | None) -> Decimal:
    """Convert v3 integer cents (e.g. 465) to exact Decimal ('4.65')."""
    if minor is None:
        return Decimal("0.00")
    return (Decimal(str(minor)) / Decimal("100")).quantize(Decimal("0.01"))


def str_to_dec(val: str | int | None, places: str = "0.01") -> Decimal:
    if val is None or val == "":
        return Decimal(places)
    return Decimal(str(val)).quantize(Decimal(places))


def parse_dt(raw: str) -> datetime:
    """Parse either v2 'YYYY-MM-DD HH:MM:SS' or v3 ISO-8601 timestamp."""
    raw = raw.strip()
    if "T" in raw:
        return datetime.fromisoformat(raw)
    dt = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    return dt.replace(tzinfo=UTC)


def parse_tlog_xml(content: str) -> NormalizedBatch:
    root = ET.fromstring(content)
    if root.tag != "TransactionLog":
        raise ValueError(f"Expected <TransactionLog>, got <{root.tag}>")

    store_id = root.attrib["storeId"]
    b_date = date.fromisoformat(root.attrib["businessDate"])
    batch_seq = int(root.attrib["batchSeq"])
    fmt = root.get("formatVersion", "2.1")
    rec_count = int(root.get("recordCount", "0"))

    tx_list: list[NormalizedTransaction] = []
    for tx_el in root.findall("Transaction"):
        seq = int(tx_el.attrib["seq"])
        tx_type = tx_el.attrib["type"].upper()
        status = tx_el.attrib["status"].upper()
        device = tx_el.attrib["device"]
        staff = tx_el.attrib["staff"]
        shift = int(tx_el.attrib["shift"])
        orig_seq = int(tx_el.attrib["originalSeq"]) if tx_el.get("originalSeq") else None
        start_dt = parse_dt(tx_el.attrib["start"])
        end_dt = parse_dt(tx_el.attrib["end"])

        lines: list[NormalizedItemLine] = []
        for il in tx_el.findall("ItemLine"):
            lines.append(
                NormalizedItemLine(
                    line_no=int(il.attrib["line"]),
                    item_code=il.get("itemCode"),
                    variant=il.get("variant"),
                    description=il.get("desc", ""),
                    dept_code=norm_dept(il.get("dept")),
                    qty=str_to_dec(il.get("qty", "0"), "0.001"),
                    unit_price=str_to_dec(il.get("unitPrice", "0.00")),
                    amount=str_to_dec(il.get("amount", "0.00")),
                    tax_group_code=il.get("taxGroup", "T0"),
                    status="VOID" if il.get("status", "").upper() == "VOID" else "ACTIVE",
                )
            )

        gc_lines: list[NormalizedGiftCardLine] = []
        for gl in tx_el.findall("GiftCardLine"):
            gc_lines.append(
                NormalizedGiftCardLine(
                    line_no=int(gl.attrib["line"]),
                    action=gl.get("action", "LOAD").upper(),
                    card_last4=gl.get("cardLast4", ""),
                    amount=str_to_dec(gl.get("amount", "0.00")),
                )
            )

        taxes: list[NormalizedTaxLine] = []
        for tl in tx_el.findall("Tax"):
            taxes.append(
                NormalizedTaxLine(
                    tax_group_code=tl.attrib["group"],
                    taxable_amount=str_to_dec(tl.get("taxable", "0.00")),
                    tax_amount=str_to_dec(tl.get("amount", "0.00")),
                )
            )

        tenders: list[NormalizedTender] = []
        for tn in tx_el.findall("Tender"):
            t_type = tn.attrib["type"].upper()
            tenders.append(
                NormalizedTender(
                    tender_type=t_type,
                    amount=str_to_dec(tn.attrib["amount"]),
                    tendered=str_to_dec(tn.get("tendered")) if tn.get("tendered") else None,
                    change=str_to_dec(tn.get("change")) if tn.get("change") else None,
                    card_type=tn.get("cardType"),
                    last4=tn.get("last4") or tn.get("cardLast4"),
                    auth_code=tn.get("auth"),
                    wallet=tn.get("wallet"),
                    account_id=tn.get("account"),
                )
            )

        drops: list[NormalizedCashDrop] = []
        for cd in tx_el.findall("CashDrop"):
            drops.append(
                NormalizedCashDrop(
                    envelope=cd.get("envelope", ""),
                    amount=str_to_dec(cd.get("amount", "0.00")),
                    status=cd.get("status", "OK").upper(),
                )
            )

        tot_el = tx_el.find("Total")
        net_s = str_to_dec(tot_el.get("net", "0.00")) if tot_el is not None else Decimal("0.00")
        tax_t = str_to_dec(tot_el.get("tax", "0.00")) if tot_el is not None else Decimal("0.00")
        gc_t = (
            str_to_dec(tot_el.get("giftCardLoads", "0.00"))
            if tot_el is not None
            else Decimal("0.00")
        )
        grand_t = (
            str_to_dec(tot_el.get("total", "0.00")) if tot_el is not None else Decimal("0.00")
        )

        tx_list.append(
            NormalizedTransaction(
                seq=seq,
                tx_type=tx_type,
                status=status,
                device_id=device,
                staff_id=staff,
                shift=shift,
                start_time=start_dt,
                end_time=end_dt,
                original_seq=orig_seq,
                net_sales=net_s,
                tax_total=tax_t,
                gift_card_loads=gc_t,
                grand_total=grand_t,
                lines=lines,
                gift_card_lines=gc_lines,
                taxes=taxes,
                tenders=tenders,
                cash_drops=drops,
            )
        )

    return NormalizedBatch(
        format_version=fmt,
        store_id=store_id,
        business_date=b_date,
        batch_seq=batch_seq,
        record_count=rec_count or len(tx_list),
        transactions=tx_list,
    )


def parse_tlog_json(content: str) -> NormalizedBatch:
    data = json.loads(content)
    if not str(data.get("schema", "")).startswith("tlog/"):
        raise ValueError(f"Unexpected JSON schema: {data.get('schema')}")

    store_id = data["store"]
    b_date = date.fromisoformat(data["businessDay"])
    batch_info = data["batch"]
    batch_seq = int(batch_info["seq"])
    rec_count = int(batch_info.get("records", 0))

    tx_list: list[NormalizedTransaction] = []
    for tx in data.get("transactions", []):
        seq = int(tx["sequenceNo"])
        tx_type = tx["kind"].upper()
        status = tx["state"].upper()
        device = tx["terminal"]
        staff = str(tx["operator"])
        shift = int(tx["shiftNo"])
        orig_seq = int(tx["refundOf"]) if tx.get("refundOf") is not None else None
        start_dt = parse_dt(tx["startedAt"])
        end_dt = parse_dt(tx["endedAt"])

        lines: list[NormalizedItemLine] = []
        gc_lines: list[NormalizedGiftCardLine] = []
        for ln in tx.get("lines", []):
            ltype = ln.get("lineType", "item")
            if ltype == "item":
                lines.append(
                    NormalizedItemLine(
                        line_no=int(ln["lineNo"]),
                        item_code=ln.get("sku"),
                        variant=ln.get("variant"),
                        description=ln.get("text", ""),
                        dept_code=norm_dept(ln.get("department")),
                        qty=str_to_dec(ln.get("quantity", "0"), "0.001"),
                        unit_price=minor_to_dec(ln.get("unitPriceMinor", 0)),
                        amount=minor_to_dec(ln.get("extendedMinor", 0)),
                        tax_group_code=ln.get("taxCode", "T0"),
                        status="VOID" if ln.get("voided") else "ACTIVE",
                    )
                )
            elif ltype == "giftcard":
                gc_lines.append(
                    NormalizedGiftCardLine(
                        line_no=int(ln["lineNo"]),
                        action=str(ln.get("action", "load")).upper(),
                        card_last4=str(ln.get("cardSuffix", "")),
                        amount=minor_to_dec(ln.get("amountMinor", 0)),
                    )
                )

        taxes: list[NormalizedTaxLine] = []
        for tl in tx.get("taxes", []):
            taxes.append(
                NormalizedTaxLine(
                    tax_group_code=tl["code"],
                    taxable_amount=minor_to_dec(tl.get("taxableMinor", 0)),
                    tax_amount=minor_to_dec(tl.get("taxMinor", 0)),
                )
            )

        tenders: list[NormalizedTender] = []
        for pm in tx.get("payments", []):
            tenders.append(
                NormalizedTender(
                    tender_type=str(pm["method"]).upper(),
                    amount=minor_to_dec(pm["amountMinor"]),
                    tendered=minor_to_dec(pm["tenderedMinor"])
                    if pm.get("tenderedMinor") is not None
                    else None,
                    change=minor_to_dec(pm["changeMinor"])
                    if pm.get("changeMinor") is not None
                    else None,
                    card_type=pm.get("network"),
                    last4=pm.get("panSuffix") or pm.get("cardSuffix"),
                    auth_code=pm.get("approval"),
                    wallet=pm.get("wallet"),
                    account_id=pm.get("accountId"),
                )
            )

        drops: list[NormalizedCashDrop] = []
        if "drop" in tx and tx["drop"]:
            dr = tx["drop"]
            drops.append(
                NormalizedCashDrop(
                    envelope=str(dr.get("envelopeNo", "")),
                    amount=minor_to_dec(dr.get("amountMinor", 0)),
                    status="CANCELLED" if dr.get("cancelled") else "OK",
                )
            )

        totals = tx.get("totals") or {}
        tx_list.append(
            NormalizedTransaction(
                seq=seq,
                tx_type=tx_type,
                status=status,
                device_id=device,
                staff_id=staff,
                shift=shift,
                start_time=start_dt,
                end_time=end_dt,
                original_seq=orig_seq,
                net_sales=minor_to_dec(totals.get("netMinor", 0)),
                tax_total=minor_to_dec(totals.get("taxMinor", 0)),
                gift_card_loads=minor_to_dec(totals.get("giftCardLoadsMinor", 0)),
                grand_total=minor_to_dec(totals.get("grandMinor", 0)),
                lines=lines,
                gift_card_lines=gc_lines,
                taxes=taxes,
                tenders=tenders,
                cash_drops=drops,
            )
        )

    return NormalizedBatch(
        format_version="3.0",
        store_id=store_id,
        business_date=b_date,
        batch_seq=batch_seq,
        record_count=rec_count or len(tx_list),
        transactions=tx_list,
    )


def parse_shift_xml(content: str) -> NormalizedShiftSummary:
    root = ET.fromstring(content)
    if root.tag != "ShiftClose":
        raise ValueError(f"Expected <ShiftClose>, got <{root.tag}>")

    store_id = root.attrib["storeId"]
    b_date = date.fromisoformat(root.attrib["businessDate"])
    shift_no = int(root.attrib["shiftNo"])
    fmt = root.get("formatVersion", "2.1")

    cash_el = root.find("Cash")
    opening_float = (
        str_to_dec(cash_el.get("openingFloat", "0.00"))
        if cash_el is not None
        else Decimal("0.00")
    )
    counted_cash = (
        str_to_dec(cash_el.get("countedCash", "0.00"))
        if cash_el is not None
        else Decimal("0.00")
    )

    tenders = {
        el.attrib["type"].upper(): {
            "count": int(el.get("count", "0")),
            "amount": str(str_to_dec(el.get("amount", "0.00"))),
        }
        for el in root.findall("./Tenders/Tender")
    }
    gc_el = root.find("GiftCards")
    drops_el = root.find("CashDrops")
    exc_el = root.find("Exceptions")
    charges = [
        {
            "account_id": el.attrib["account"],
            "seq": int(el.attrib["seq"]),
            "amount": str(str_to_dec(el.attrib["amount"])),
        }
        for el in root.findall("./AccountCharges/Charge")
    ]

    payload = {
        "tenders": tenders,
        "gift_cards": {
            "count": int(gc_el.get("loadCount", "0")) if gc_el is not None else 0,
            "amount": str(str_to_dec(gc_el.get("loadAmount", "0.00")))
            if gc_el is not None
            else "0.00",
        },
        "cash_drops": {
            "count": int(drops_el.get("count", "0")) if drops_el is not None else 0,
            "amount": str(str_to_dec(drops_el.get("amount", "0.00")))
            if drops_el is not None
            else "0.00",
            "cancelled_count": int(drops_el.get("cancelledCount", "0"))
            if drops_el is not None
            else 0,
        },
        "exceptions": dict(exc_el.attrib) if exc_el is not None else {},
        "account_charges": charges,
    }

    return NormalizedShiftSummary(
        format_version=fmt,
        store_id=store_id,
        business_date=b_date,
        shift_no=shift_no,
        opening_float=opening_float,
        counted_cash=counted_cash,
        payload=payload,
    )


def parse_shift_json(content: str) -> NormalizedShiftSummary:
    data = json.loads(content)
    store_id = data["store"]
    b_date = date.fromisoformat(data["businessDay"])
    shift_no = int(data["shiftNo"])
    cash = data.get("cash") or {}
    opening_float = minor_to_dec(cash.get("openingFloatMinor", 0))
    counted_cash = minor_to_dec(cash.get("countedMinor", 0))

    tenders = {
        pm["method"].upper(): {
            "count": int(pm.get("count", 0)),
            "amount": str(minor_to_dec(pm.get("amountMinor", 0))),
        }
        for pm in data.get("payments", [])
    }
    gc = data.get("giftCards") or {}
    cd = data.get("cashDrops") or {}
    charges = [
        {
            "account_id": ch["accountId"],
            "seq": int(ch["sequenceNo"]),
            "amount": str(minor_to_dec(ch["amountMinor"])),
        }
        for ch in data.get("accountCharges", [])
    ]

    payload = {
        "tenders": tenders,
        "gift_cards": {
            "count": int(gc.get("loads", 0)),
            "amount": str(minor_to_dec(gc.get("loadAmountMinor", 0))),
        },
        "cash_drops": {
            "count": int(cd.get("count", 0)),
            "amount": str(minor_to_dec(cd.get("amountMinor", 0))),
            "cancelled_count": int(cd.get("cancelled", 0)),
        },
        "exceptions": data.get("exceptions") or {},
        "account_charges": charges,
    }

    return NormalizedShiftSummary(
        format_version="3.0",
        store_id=store_id,
        business_date=b_date,
        shift_no=shift_no,
        opening_float=opening_float,
        counted_cash=counted_cash,
        payload=payload,
    )


def parse_eod_xml(content: str) -> NormalizedEodSummary:
    root = ET.fromstring(content)
    if root.tag != "EndOfDay":
        raise ValueError(f"Expected <EndOfDay>, got <{root.tag}>")

    store_id = root.attrib["storeId"]
    b_date = date.fromisoformat(root.attrib["businessDate"])
    fmt = root.get("formatVersion", "2.1")

    depts = {
        norm_dept(el.attrib["code"]): {
            "name": el.get("name", ""),
            "qty": str(str_to_dec(el.get("qty", "0"), "0.001")),
            "amount": str(str_to_dec(el.get("amount", "0.00"))),
        }
        for el in root.findall("./Departments/Department")
    }
    taxes = {
        el.attrib["group"]: {
            "taxable": str(str_to_dec(el.get("taxable", "0.00"))),
            "amount": str(str_to_dec(el.get("amount", "0.00"))),
        }
        for el in root.findall("./Taxes/Tax")
    }
    tenders = {
        el.attrib["type"].upper(): {
            "count": int(el.get("count", "0")),
            "amount": str(str_to_dec(el.get("amount", "0.00"))),
        }
        for el in root.findall("./Tenders/Tender")
    }
    gc_el = root.find("GiftCards")
    drops_el = root.find("CashDrops")
    exc_el = root.find("Exceptions")
    tot_el = root.find("Totals")
    if tot_el is None:
        raise ValueError("EndOfDay missing <Totals>")

    charges = [
        {
            "account_id": el.attrib["account"],
            "seq": int(el.attrib["seq"]),
            "amount": str(str_to_dec(el.attrib["amount"])),
        }
        for el in root.findall("./AccountCharges/Charge")
    ]

    payload = {
        "departments": depts,
        "taxes": taxes,
        "tenders": tenders,
        "gift_cards": {
            "count": int(gc_el.get("loadCount", "0")) if gc_el is not None else 0,
            "amount": str(str_to_dec(gc_el.get("loadAmount", "0.00")))
            if gc_el is not None
            else "0.00",
        },
        "cash_drops": {
            "count": int(drops_el.get("count", "0")) if drops_el is not None else 0,
            "amount": str(str_to_dec(drops_el.get("amount", "0.00")))
            if drops_el is not None
            else "0.00",
            "cancelled_count": int(drops_el.get("cancelledCount", "0"))
            if drops_el is not None
            else 0,
        },
        "exceptions": dict(exc_el.attrib) if exc_el is not None else {},
        "account_charges": charges,
    }

    return NormalizedEodSummary(
        format_version=fmt,
        store_id=store_id,
        business_date=b_date,
        tx_count=int(tot_el.get("transactions", "0")),
        net_sales=str_to_dec(tot_el.get("netSales", "0.00")),
        tax_total=str_to_dec(tot_el.get("tax", "0.00")),
        gift_card_loads=str_to_dec(tot_el.get("giftCardLoads", "0.00")),
        grand_total=str_to_dec(tot_el.get("grandTotal", "0.00")),
        payload=payload,
    )


def parse_eod_json(content: str) -> NormalizedEodSummary:
    data = json.loads(content)
    store_id = data["store"]
    b_date = date.fromisoformat(data["businessDay"])

    depts = {
        norm_dept(d["department"]): {
            "name": d.get("name", ""),
            "qty": str(str_to_dec(d.get("quantity", "0"), "0.001")),
            "amount": str(minor_to_dec(d.get("amountMinor", 0))),
        }
        for d in data.get("departments", [])
    }
    taxes = {
        t["code"]: {
            "taxable": str(minor_to_dec(t.get("taxableMinor", 0))),
            "amount": str(minor_to_dec(t.get("taxMinor", 0))),
        }
        for t in data.get("taxes", [])
    }
    tenders = {
        pm["method"].upper(): {
            "count": int(pm.get("count", 0)),
            "amount": str(minor_to_dec(pm.get("amountMinor", 0))),
        }
        for pm in data.get("payments", [])
    }
    gc = data.get("giftCards") or {}
    cd = data.get("cashDrops") or {}
    tot = data["totals"]
    charges = [
        {
            "account_id": ch["accountId"],
            "seq": int(ch["sequenceNo"]),
            "amount": str(minor_to_dec(ch["amountMinor"])),
        }
        for ch in data.get("accountCharges", [])
    ]

    payload = {
        "departments": depts,
        "taxes": taxes,
        "tenders": tenders,
        "gift_cards": {
            "count": int(gc.get("loads", 0)),
            "amount": str(minor_to_dec(gc.get("loadAmountMinor", 0))),
        },
        "cash_drops": {
            "count": int(cd.get("count", 0)),
            "amount": str(minor_to_dec(cd.get("amountMinor", 0))),
            "cancelled_count": int(cd.get("cancelled", 0)),
        },
        "exceptions": data.get("exceptions") or {},
        "account_charges": charges,
    }

    return NormalizedEodSummary(
        format_version="3.0",
        store_id=store_id,
        business_date=b_date,
        tx_count=int(tot.get("transactions", 0)),
        net_sales=minor_to_dec(tot.get("netMinor", 0)),
        tax_total=minor_to_dec(tot.get("taxMinor", 0)),
        gift_card_loads=minor_to_dec(tot.get("giftCardLoadsMinor", 0)),
        grand_total=minor_to_dec(tot.get("grandMinor", 0)),
        payload=payload,
    )


def parse_pricelist_xml(content: str) -> NormalizedPriceList:
    root = ET.fromstring(content)
    if root.tag != "PriceList":
        raise ValueError(f"Expected <PriceList>, got <{root.tag}>")

    store_id = root.attrib["storeId"]
    fmt = root.get("formatVersion", "2.1")

    tax_groups = [
        {
            "code": el.attrib["code"],
            "rate_percent": str_to_dec(el.get("ratePercent", "0.00")),
            "description": el.get("description", ""),
        }
        for el in root.findall("./TaxGroups/TaxGroup")
    ]
    departments = [
        {
            "code": norm_dept(el.attrib["code"]),
            "name": el.get("name", ""),
            "default_tax_group": el.get("defaultTaxGroup", "T0"),
            "min_age": int(el.get("minAge", "0")),
        }
        for el in root.findall("./Departments/Department")
    ]
    items = [
        {
            "item_code": el.attrib["code"],
            "variant": el.get("variant", "000"),
            "description": el.get("description", ""),
            "dept_code": norm_dept(el.get("dept", "10")),
            "price": str_to_dec(el.get("price", "0.00")),
            "tax_group_code": el.get("taxGroup", "T0"),
            "min_age": int(el.get("minAge", "0")),
            "unit": el.get("unit", "EA"),
            "containers": int(el.get("containers", "0")),
            "active": el.get("active", "Y").upper() == "Y",
        }
        for el in root.findall("./Items/Item")
    ]

    return NormalizedPriceList(
        format_version=fmt,
        store_id=store_id,
        tax_groups=tax_groups,
        departments=departments,
        items=items,
    )


def parse_ack_or_rej_xml(content: str) -> NormalizedChangeResult:
    root = ET.fromstring(content)
    if root.tag == "ChangeAck":
        item_results = [
            {
                "code": el.get("code", ""),
                "variant": el.get("variant", ""),
                "action": el.get("action", ""),
                "result": el.get("result", ""),
                "error_code": el.get("errorCode"),
                "error_message": el.get("message"),
            }
            for el in root.findall("ItemResult")
        ]
        return NormalizedChangeResult(
            kind="ACK",
            change_id=root.attrib["changeId"],
            store_id=root.attrib["storeId"],
            result=root.get("result", "APPLIED"),
            item_results=item_results,
        )
    if root.tag == "ChangeReject":
        return NormalizedChangeResult(
            kind="REJ",
            change_id=root.attrib["changeId"],
            store_id=root.attrib["storeId"],
            result="REJECTED",
            error_code=root.get("errorCode"),
            error_message=root.get("message"),
        )
    raise ValueError(f"Expected <ChangeAck> or <ChangeReject>, got <{root.tag}>")
