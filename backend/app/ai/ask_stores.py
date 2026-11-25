"""Module 5B: 'Ask Your Stores' Natural-Language Q&A over Safe, Validated Query Tools.

The LLM never writes raw SQL. Instead, it selects one of the fixed, pre-validated query
tools and passes typed parameters. All numbers in the response come directly from our
deterministic database queries, and the UI displays the exact query + result table.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db.models import BusinessAccount, Department, Device, Item, Staff, Store, Transaction
from app.services.reconciliation import list_reconciliation_overview


class QueryToolCallSchema(BaseModel):
    tool_name: Literal[
        "compare_department_sales",
        "staff_exception_leaderboard",
        "daily_store_performance",
        "top_selling_items",
        "reconciliation_discrepancies",
        "store_directory_and_roster",
        "cannot_answer",
    ] = Field(description="Which safe query tool to invoke.")
    store_id: Literal["BL01", "BL02", "ALL"] = Field(
        default="ALL",
        description="Store filter: BL01 (Riverside), BL02 (Old Town), or ALL.",
    )
    directory_entity: Literal["STAFF", "DEVICES", "ACCOUNTS", "STORES", "ITEMS"] | None = Field(
        default=None,
        description="Entity to list or count when tool_name='store_directory_and_roster'.",
    )
    department_query: str | None = Field(
        default=None,
        description="Department name or code (e.g. 'Bakery' or '12', 'Coffee', 'Snacks', 'Dairy').",
    )
    event_type: Literal["LINE_VOID", "NO_SALE", "REFUND", "CANCELLED_TX", "CASH_DROP"] | None = Field(
        default=None,
        description="Exception/event type for staff_exception_leaderboard.",
    )
    period1_start: str = Field(
        default="2026-10-01",
        description="Start date (YYYY-MM-DD) within data period 2026-10-01..2026-10-14.",
    )
    period1_end: str = Field(
        default="2026-10-07",
        description="End date (YYYY-MM-DD) within data period 2026-10-01..2026-10-14.",
    )
    period2_start: str | None = Field(
        default="2026-10-08",
        description="Second period start date (YYYY-MM-DD) for week-over-week comparisons.",
    )
    period2_end: str | None = Field(
        default="2026-10-14",
        description="Second period end date (YYYY-MM-DD) for week-over-week comparisons.",
    )
    cannot_answer_reason: str | None = Field(
        default=None,
        description="If tool_name='cannot_answer', explain clearly what data is missing.",
    )


ROUTER_SYSTEM_PROMPT = (
    "You route store owner questions to a fixed set of safe query functions for Brightleaf Market.\n"
    "Available dataset context:\n"
    "- Two stores: BL01 (Riverside) and BL02 (Old Town).\n"
    "- Available date range: 14 business days from 2026-10-01 to 2026-10-14.\n"
    "  - 'Last week' / 'Week 1' = 2026-10-01 to 2026-10-07.\n"
    "  - 'This week' / 'Week 2' = 2026-10-08 to 2026-10-14.\n"
    "  - 'October' / 'All days' = 2026-10-01 to 2026-10-14.\n"
    "- Departments: 10 Coffee & Espresso, 11 Tea & Cold Drinks, 12 Bakery, 13 Sandwiches & Prepared,\n"
    "  20 Snacks & Candy, 21 Grocery, 22 Dairy & Eggs, 23 Fresh Produce, 30 Beer & Wine,\n"
    "  40 Household, 41 Health & Beauty, 50 Bags & Fees, 51 Bottle Deposit.\n\n"
    "Rules:\n"
    "1. Department week-over-week or date comparisons -> 'compare_department_sales'.\n"
    "2. Which staff/cashier had the most voids/no-sales/refunds/cancels -> "
    "'staff_exception_leaderboard' with event_type ('LINE_VOID','NO_SALE','REFUND','CANCELLED_TX').\n"
    "3. Daily sales, counter vs self-checkout, or overall store totals -> 'daily_store_performance'.\n"
    "4. Top/best selling items or products -> 'top_selling_items'.\n"
    "5. Reconciliation mismatches, cash shortages, or EOD discrepancies -> 'reconciliation_discrepancies'.\n"
    "6. Questions asking how many or who are the staff members/employees/cashiers, registers/devices/kiosks, "
    "business accounts, stores, or price list catalog items -> 'store_directory_and_roster' with directory_entity "
    "set to 'STAFF', 'DEVICES', 'ACCOUNTS', 'STORES', or 'ITEMS'.\n"
    "7. Anything NOT in the dataset (weather, customer ages, online orders, employee wages/pay rates, rent, "
    "dates outside Oct 2026) -> 'cannot_answer' and explain why in cannot_answer_reason.\n"
)


def _parse_date_clamped(raw: str | None, fallback: date) -> date:
    if not raw:
        return fallback
    try:
        dt = date.fromisoformat(raw.strip()[:10])
        if dt < date(2026, 10, 1):
            return date(2026, 10, 1)
        if dt > date(2026, 10, 14):
            return date(2026, 10, 14)
        return dt
    except ValueError:
        return fallback


def _select_tool_with_gemini(question: str) -> tuple[QueryToolCallSchema, str]:
    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        raise RuntimeError("COULD NOT VERIFY: GEMINI_API_KEY is not configured in .env")

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=10000),
    )
    chain = ["gemini-3.5-flash-lite"]

    for model_id in chain:
        try:
            resp = client.models.generate_content(
                model=model_id,
                contents=[ROUTER_SYSTEM_PROMPT, f"User question: {question}"],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=QueryToolCallSchema,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
            if not resp.text:
                raise ValueError("Empty response")
            return QueryToolCallSchema.model_validate_json(resp.text), model_id
        except Exception:
            continue

    return _fallback_heuristic_router(question), "fallback-heuristic-router (Gemini API 503)"


def _fallback_heuristic_router(question: str) -> QueryToolCallSchema:
    """Tier-3 deterministic fallback router when live Gemini API returns 503/429."""
    q = question.lower()
    store_id: Literal["BL01", "BL02", "ALL"] = "ALL"
    if "bl01" in q or "riverside" in q:
        store_id = "BL01"
    elif "bl02" in q or "old town" in q:
        store_id = "BL02"

    unanswerable_keywords = (
        "weather",
        "rain",
        "temperature",
        "wage",
        "salary",
        "payroll",
        "rent",
        "age",
        "online",
        "delivery",
    )
    if any(k in q for k in unanswerable_keywords):
        return QueryToolCallSchema(
            tool_name="cannot_answer",
            store_id=store_id,
            cannot_answer_reason=(
                "The POS and hub operations dataset does not track external weather, "
                "payroll wages, customer demographics, or online delivery metrics."
            ),
        )

    if any(k in q for k in ("void", "no-sale", "no sale", "refund", "cancel", "who had")):
        ev: Literal["LINE_VOID", "NO_SALE", "REFUND", "CANCELLED_TX"] = "LINE_VOID"
        if "no-sale" in q or "no sale" in q or "drawer" in q:
            ev = "NO_SALE"
        elif "refund" in q:
            ev = "REFUND"
        elif "cancel" in q:
            ev = "CANCELLED_TX"
        return QueryToolCallSchema(
            tool_name="staff_exception_leaderboard",
            store_id=store_id,
            event_type=ev,
            period1_start="2026-10-01",
            period1_end="2026-10-14",
            period2_end="2026-10-14",
        )

    if any(
        k in q
        for k in (
            "staff",
            "employee",
            "cashier",
            "roster",
            "who works",
            "device",
            "register",
            "kiosk",
            "business account",
            "account",
            "how many store",
            "price list",
            "catalog",
        )
    ):
        ent: Literal["STAFF", "DEVICES", "ACCOUNTS", "STORES", "ITEMS"] = "STAFF"
        if any(w in q for w in ("device", "register", "kiosk")):
            ent = "DEVICES"
        elif "account" in q:
            ent = "ACCOUNTS"
        elif "price list" in q or "catalog" in q or "how many item" in q:
            ent = "ITEMS"
        elif "how many store" in q or "which store" in q:
            ent = "STORES"
        return QueryToolCallSchema(
            tool_name="store_directory_and_roster",
            store_id=store_id,
            directory_entity=ent,
        )

    if any(k in q for k in ("mismatch", "reconcil", "discrepanc", "short", "eod", "counted")):
        return QueryToolCallSchema(
            tool_name="reconciliation_discrepancies",
            store_id=store_id,
        )

    dept_q: str | None = None
    for dname in (
        "bakery",
        "coffee",
        "tea",
        "sandwich",
        "snack",
        "grocery",
        "dairy",
        "produce",
        "beer",
        "wine",
        "household",
        "health",
    ):
        if dname in q:
            dept_q = dname
            break

    if any(k in q for k in ("top", "best", "most sold", "popular")):
        return QueryToolCallSchema(
            tool_name="top_selling_items",
            store_id=store_id,
            department_query=dept_q,
            period1_start="2026-10-01",
            period1_end="2026-10-14",
            period2_end="2026-10-14",
        )

    if dept_q or "compare" in q or "week" in q:
        return QueryToolCallSchema(
            tool_name="compare_department_sales",
            store_id=store_id,
            department_query=dept_q or "Bakery",
            period1_start="2026-10-01",
            period1_end="2026-10-07",
            period2_start="2026-10-08",
            period2_end="2026-10-14",
        )

    return QueryToolCallSchema(
        tool_name="daily_store_performance",
        store_id=store_id,
        period1_start="2026-10-01",
        period1_end="2026-10-14",
        period2_end="2026-10-14",
    )


def ask_stores_question(db: Session, question: str) -> dict:
    """Route a natural-language question to a safe, validated query tool and format results."""
    plan, model_used = _select_tool_with_gemini(question)
    store_filter = None if plan.store_id == "ALL" else plan.store_id

    if plan.tool_name == "cannot_answer":
        reason = (
            plan.cannot_answer_reason or "The store operations database does not contain data to answer that question."
        )
        return {
            "question": question,
            "answerable": False,
            "answer": (
                f"I cannot answer this question from the available store data: {reason} "
                "(Available data covers BL01 and BL02 POS transactions, tenders, price lists, "
                "reconciliation summaries, and supplier invoices from 2026-10-01 to 2026-10-14.)"
            ),
            "tool_name": "cannot_answer",
            "parameters": {"reason": reason},
            "query_description": "No query executed (unsupported domain / unanswerable question).",
            "columns": [],
            "rows": [],
            "model_used": model_used,
        }

    if plan.tool_name == "compare_department_sales":
        return _exec_compare_department_sales(db, question, plan, store_filter, model_used)
    if plan.tool_name == "staff_exception_leaderboard":
        return _exec_staff_exception_leaderboard(db, question, plan, store_filter, model_used)
    if plan.tool_name == "top_selling_items":
        return _exec_top_selling_items(db, question, plan, store_filter, model_used)
    if plan.tool_name == "reconciliation_discrepancies":
        return _exec_reconciliation_discrepancies(db, question, plan, store_filter, model_used)
    if plan.tool_name == "store_directory_and_roster":
        return _exec_store_directory_and_roster(db, question, plan, store_filter, model_used)
    return _exec_daily_store_performance(db, question, plan, store_filter, model_used)


def _exec_store_directory_and_roster(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    entity = plan.directory_entity or "STAFF"
    q_low = question.lower()
    if any(w in q_low for w in ("device", "register", "kiosk")):
        entity = "DEVICES"
    elif "account" in q_low:
        entity = "ACCOUNTS"
    elif "price list" in q_low or "catalog" in q_low:
        entity = "ITEMS"

    if entity == "DEVICES":
        q = db.query(Device).order_by(Device.store_id, Device.device_id)
        if store_filter:
            q = q.filter(Device.store_id == store_filter)
        rows = [
            {
                "store_id": d.store_id,
                "device_id": d.device_id,
                "device_type": d.device_type,
                "display_name": d.display_name,
            }
            for d in q.all()
        ]
        answer = f"Found {len(rows)} device(s)/register(s) for {store_filter or 'all stores (BL01 & BL02)'}."
    elif entity == "ACCOUNTS":
        q = db.query(BusinessAccount).order_by(BusinessAccount.account_id)
        if store_filter:
            q = q.filter(BusinessAccount.home_store == store_filter)
        rows = [
            {
                "account_id": a.account_id,
                "business_name": a.business_name,
                "home_store": a.home_store,
                "credit_limit": f"${a.credit_limit:.2f}",
                "terms": a.terms,
                "status": a.status,
            }
            for a in q.all()
        ]
        answer = f"Found {len(rows)} business account(s) for {store_filter or 'all stores (BL01 & BL02)'}."
    elif entity == "ITEMS":
        q = db.query(Item).order_by(Item.store_id, Item.dept_code, Item.item_code)
        if store_filter:
            q = q.filter(Item.store_id == store_filter)
        items_all = q.all()
        rows = [
            {
                "store_id": it.store_id,
                "item_code": it.item_code,
                "variant": it.variant,
                "description": it.description,
                "dept_code": it.dept_code,
                "price": f"${it.price:.2f}",
                "tax_group": it.tax_group_code,
            }
            for it in items_all[:25]
        ]
        answer = (
            f"There are {len(items_all)} catalog item(s) in "
            f"{store_filter or 'both stores'} (showing first {len(rows)})."
        )
    elif entity == "STORES":
        rows = [
            {
                "store_id": s.store_id,
                "store_name": s.store_name,
                "address": s.address,
                "city": s.city,
                "state": s.state,
            }
            for s in db.query(Store).order_by(Store.store_id).all()
        ]
        store_labels = ", ".join(
            f"{r['store_id']} ({r['store_name']})" for r in rows
        )
        answer = f"Brightleaf Market operates {len(rows)} stores: {store_labels}."
    else:
        q = db.query(Staff).order_by(Staff.store_id, Staff.staff_id)
        if store_filter:
            q = q.filter(Staff.store_id == store_filter)
        rows = [
            {
                "store_id": s.store_id,
                "staff_id": s.staff_id,
                "name": s.name,
                "role": s.role,
            }
            for s in q.all()
        ]
        names = ", ".join(f"{r['name']} (#{r['staff_id']}, {r['role']})" for r in rows)
        answer = f"There are {len(rows)} staff member(s) in {store_filter or 'all stores (BL01 & BL02)'}: {names}."

    params = {"entity": entity, "store_id": store_filter or "ALL"}
    return {
        "question": question,
        "answerable": True,
        "answer": answer,
        "tool_name": "store_directory_and_roster",
        "parameters": params,
        "query_description": f"store_directory_and_roster(entity={entity}, store={params['store_id']})",
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }


def _resolve_dept(db: Session, dept_query: str | None) -> tuple[str | None, str]:
    depts = db.query(Department).all()
    if not dept_query:
        return None, "All Departments"
    q = dept_query.strip().lower()
    for d in depts:
        if d.code == q.lstrip("0") or q in d.name.lower():
            return d.code, f"Dept {d.code} ({d.name})"
    return None, "All Departments"


def _exec_compare_department_sales(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    p1_s = _parse_date_clamped(plan.period1_start, date(2026, 10, 1))
    p1_e = _parse_date_clamped(plan.period1_end, date(2026, 10, 7))
    p2_s = _parse_date_clamped(plan.period2_start, date(2026, 10, 8))
    p2_e = _parse_date_clamped(plan.period2_end, date(2026, 10, 14))
    if p1_s > p2_s:
        p1_s, p1_e, p2_s, p2_e = p2_s, p2_e, p1_s, p1_e
    dept_code, dept_label = _resolve_dept(db, plan.department_query)

    def sum_period(s_dt: date, e_dt: date) -> dict[str, dict[str, Decimal]]:
        q = (
            db.query(Transaction)
            .options(joinedload(Transaction.lines))
            .filter(
                Transaction.status == "COMPLETED",
                Transaction.tx_type.in_(["SALE", "REFUND"]),
                Transaction.business_date >= s_dt,
                Transaction.business_date <= e_dt,
            )
        )
        if store_filter:
            q = q.filter(Transaction.store_id == store_filter)
        by_store: dict[str, dict[str, Decimal]] = defaultdict(
            lambda: {"qty": Decimal("0.000"), "sales": Decimal("0.00")}
        )
        for tx in q.all():
            for ln in tx.lines:
                if ln.status == "VOID":
                    continue
                if dept_code and ln.dept_code != dept_code:
                    continue
                by_store[tx.store_id]["qty"] += ln.qty
                by_store[tx.store_id]["sales"] += ln.amount
        return by_store

    w1 = sum_period(p1_s, p1_e)
    w2 = sum_period(p2_s, p2_e)
    stores = sorted(set(w1.keys()) | set(w2.keys()) | ({"BL01", "BL02"} if not store_filter else {store_filter}))

    rows: list[dict] = []
    tot_w1 = Decimal("0.00")
    tot_w2 = Decimal("0.00")
    for st in stores:
        s1 = w1[st]["sales"]
        s2 = w2[st]["sales"]
        q1 = w1[st]["qty"]
        q2 = w2[st]["qty"]
        diff = s2 - s1
        pct = ((diff / s1) * Decimal("100.0")).quantize(Decimal("0.1")) if s1 > Decimal("0") else Decimal("0.0")
        tot_w1 += s1
        tot_w2 += s2
        rows.append(
            {
                "store_id": st,
                "department": dept_label,
                f"period_1 ({p1_s}..{p1_e})": f"${s1:.2f} ({q1:g} units)",
                f"period_2 ({p2_s}..{p2_e})": f"${s2:.2f} ({q2:g} units)",
                "change_dollars": f"${diff:+.2f}",
                "change_pct": f"{pct:+.1f}%",
            }
        )

    tot_diff = tot_w2 - tot_w1
    tot_pct = (
        ((tot_diff / tot_w1) * Decimal("100.0")).quantize(Decimal("0.1")) if tot_w1 > Decimal("0") else Decimal("0.0")
    )

    answer = (
        f"For {dept_label} ({store_filter or 'Both Stores BL01 & BL02'}): "
        f"Sales went from ${tot_w1:.2f} ({p1_s} to {p1_e}) to ${tot_w2:.2f} ({p2_s} to {p2_e}), "
        f"a change of ${tot_diff:+.2f} ({tot_pct:+.1f}%)."
    )
    params = {
        "store_id": store_filter or "ALL",
        "dept_code": dept_code or "ALL",
        "period_1": f"{p1_s}..{p1_e}",
        "period_2": f"{p2_s}..{p2_e}",
    }
    return {
        "question": question,
        "answerable": True,
        "answer": answer,
        "tool_name": "compare_department_sales",
        "parameters": params,
        "query_description": (
            f"compare_department_sales(store={params['store_id']}, dept={dept_label}, "
            f"p1={p1_s}..{p1_e}, p2={p2_s}..{p2_e})"
        ),
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }


def _exec_staff_exception_leaderboard(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    s_dt = _parse_date_clamped(plan.period1_start, date(2026, 10, 1))
    e_dt = _parse_date_clamped(plan.period2_end or plan.period1_end, date(2026, 10, 14))
    ev_type = plan.event_type or "LINE_VOID"

    staff_lookup = {(s.store_id, s.staff_id): f"{s.name} ({s.role})" for s in db.query(Staff).all()}
    q = (
        db.query(Transaction)
        .options(joinedload(Transaction.lines), joinedload(Transaction.cash_drops))
        .filter(
            Transaction.business_date >= s_dt,
            Transaction.business_date <= e_dt,
        )
    )
    if store_filter:
        q = q.filter(Transaction.store_id == store_filter)

    counts: dict[tuple[str, str], dict[str, Decimal | int]] = defaultdict(
        lambda: {"count": 0, "amount": Decimal("0.00")}
    )

    for tx in q.all():
        key = (tx.store_id, tx.staff_id)
        if ev_type == "LINE_VOID" and tx.status == "COMPLETED":
            for ln in tx.lines:
                if ln.status == "VOID":
                    counts[key]["count"] = int(counts[key]["count"]) + 1
                    counts[key]["amount"] = Decimal(str(counts[key]["amount"])) + ln.amount
        elif ev_type == "NO_SALE" and tx.tx_type == "NO_SALE":
            counts[key]["count"] = int(counts[key]["count"]) + 1
        elif ev_type == "REFUND" and tx.tx_type == "REFUND" and tx.status == "COMPLETED":
            counts[key]["count"] = int(counts[key]["count"]) + 1
            counts[key]["amount"] = Decimal(str(counts[key]["amount"])) + abs(tx.net_sales)
        elif ev_type == "CANCELLED_TX" and tx.status == "CANCELLED":
            counts[key]["count"] = int(counts[key]["count"]) + 1
            amt = sum(
                (ln.amount for ln in tx.lines if ln.status != "VOID"),
                Decimal("0.00"),
            )
            counts[key]["amount"] = Decimal(str(counts[key]["amount"])) + amt

    ranked = sorted(
        counts.items(),
        key=lambda kv: (int(kv[1]["count"]), Decimal(str(kv[1]["amount"]))),
        reverse=True,
    )
    rows = [
        {
            "rank": idx,
            "store_id": st,
            "staff_id": sid,
            "staff_name": staff_lookup.get(
                (st, sid),
                "Self-Checkout (0)" if sid == "0" else f"Staff #{sid}",
            ),
            "event_type": ev_type,
            "event_count": int(info["count"]),
            "total_amount": f"${Decimal(str(info['amount'])):.2f}",
        }
        for idx, ((st, sid), info) in enumerate(ranked, start=1)
    ]

    if rows:
        top = rows[0]
        answer = (
            f"From {s_dt} to {e_dt}, {top['staff_name']} (Staff #{top['staff_id']} at {top['store_id']}) "
            f"had the most {ev_type} events with {top['event_count']} occurrences "
            f"(totaling {top['total_amount']})."
        )
    else:
        answer = f"No {ev_type} events were found between {s_dt} and {e_dt}."

    params = {
        "event_type": ev_type,
        "store_id": store_filter or "ALL",
        "start_date": str(s_dt),
        "end_date": str(e_dt),
    }
    return {
        "question": question,
        "answerable": True,
        "answer": answer,
        "tool_name": "staff_exception_leaderboard",
        "parameters": params,
        "query_description": (
            f"staff_exception_leaderboard(event_type={ev_type}, store={params['store_id']}, dates={s_dt}..{e_dt})"
        ),
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }


def _exec_top_selling_items(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    s_dt = _parse_date_clamped(plan.period1_start, date(2026, 10, 1))
    e_dt = _parse_date_clamped(plan.period2_end or plan.period1_end, date(2026, 10, 14))
    dept_code, dept_label = _resolve_dept(db, plan.department_query)

    q = (
        db.query(Transaction)
        .options(joinedload(Transaction.lines))
        .filter(
            Transaction.status == "COMPLETED",
            Transaction.tx_type.in_(["SALE", "REFUND"]),
            Transaction.business_date >= s_dt,
            Transaction.business_date <= e_dt,
        )
    )
    if store_filter:
        q = q.filter(Transaction.store_id == store_filter)

    agg: dict[str, dict[str, Decimal | str]] = defaultdict(
        lambda: {"description": "", "dept": "", "qty": Decimal("0.000"), "sales": Decimal("0.00")}
    )
    for tx in q.all():
        for ln in tx.lines:
            if ln.status == "VOID":
                continue
            if dept_code and ln.dept_code != dept_code:
                continue
            key = f"{ln.item_code or 'OPEN'}:{ln.variant or '000'}"
            agg[key]["description"] = ln.description
            agg[key]["dept"] = ln.dept_code
            agg[key]["qty"] = Decimal(str(agg[key]["qty"])) + ln.qty
            agg[key]["sales"] = Decimal(str(agg[key]["sales"])) + ln.amount

    ranked = sorted(agg.items(), key=lambda kv: Decimal(str(kv[1]["sales"])), reverse=True)[:10]
    rows = [
        {
            "rank": idx,
            "item_key": k,
            "description": str(v["description"]),
            "dept_code": str(v["dept"]),
            "units_sold": f"{Decimal(str(v['qty'])):g}",
            "net_sales": f"${Decimal(str(v['sales'])):.2f}",
        }
        for idx, (k, v) in enumerate(ranked, start=1)
    ]
    top_str = f"{rows[0]['description']} ({rows[0]['net_sales']})" if rows else "N/A"
    return {
        "question": question,
        "answerable": True,
        "answer": f"Top selling item for {dept_label} ({s_dt} to {e_dt}) is {top_str}.",
        "tool_name": "top_selling_items",
        "parameters": {"store_id": store_filter or "ALL", "dept": dept_label, "dates": f"{s_dt}..{e_dt}"},
        "query_description": (
            f"top_selling_items(store={store_filter or 'ALL'}, dept={dept_label}, dates={s_dt}..{e_dt})"
        ),
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }


def _exec_reconciliation_discrepancies(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    overview = list_reconciliation_overview(db, store_id=store_filter)
    issues = [r for r in overview if r["overall_status"] != "Matched"]
    rows = [
        {
            "store_id": r["store_id"],
            "business_date": r["business_date"],
            "status": r["overall_status"],
            "tx_computed_vs_reported": f"{r['tx_count_computed']} vs {r['tx_count_reported']}",
            "explanation": " | ".join(r["explanations"]) or "See reconciliation detail",
        }
        for r in issues
    ]
    return {
        "question": question,
        "answerable": True,
        "answer": (
            f"Found {len(rows)} store-day(s) with reconciliation mismatches or quarantined files requiring review."
        ),
        "tool_name": "reconciliation_discrepancies",
        "parameters": {"store_id": store_filter or "ALL"},
        "query_description": f"reconciliation_discrepancies(store={store_filter or 'ALL'})",
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }


def _exec_daily_store_performance(
    db: Session,
    question: str,
    plan: QueryToolCallSchema,
    store_filter: str | None,
    model_used: str,
) -> dict:
    s_dt = _parse_date_clamped(plan.period1_start, date(2026, 10, 1))
    e_dt = _parse_date_clamped(plan.period2_end or plan.period1_end, date(2026, 10, 14))

    q = (
        db.query(Transaction)
        .options(joinedload(Transaction.lines), joinedload(Transaction.gift_card_events))
        .filter(
            Transaction.status == "COMPLETED",
            Transaction.tx_type.in_(["SALE", "REFUND"]),
            Transaction.business_date >= s_dt,
            Transaction.business_date <= e_dt,
        )
    )
    if store_filter:
        q = q.filter(Transaction.store_id == store_filter)

    by_store: dict[str, dict[str, Decimal | int]] = defaultdict(
        lambda: {
            "tx_count": 0,
            "net_sales": Decimal("0.00"),
            "counter_sales": Decimal("0.00"),
            "kiosk_sales": Decimal("0.00"),
            "gc_loads": Decimal("0.00"),
        }
    )
    for tx in q.all():
        st = by_store[tx.store_id]
        st["tx_count"] = int(st["tx_count"]) + 1
        net = sum(
            (ln.amount for ln in tx.lines if ln.status != "VOID"),
            Decimal("0.00"),
        )
        st["net_sales"] = Decimal(str(st["net_sales"])) + net
        if tx.device_id.upper().startswith("K"):
            st["kiosk_sales"] = Decimal(str(st["kiosk_sales"])) + net
        else:
            st["counter_sales"] = Decimal(str(st["counter_sales"])) + net
        for gc in tx.gift_card_events:
            if gc.action == "LOAD":
                st["gc_loads"] = Decimal(str(st["gc_loads"])) + gc.amount

    rows: list[dict] = []
    grand_net = Decimal("0.00")
    for sid, info in sorted(by_store.items()):
        net = Decimal(str(info["net_sales"]))
        cnt = int(info["tx_count"])
        avg_b = (net / Decimal(cnt)).quantize(Decimal("0.01")) if cnt else Decimal("0.00")
        grand_net += net
        rows.append(
            {
                "store_id": sid,
                "transactions": cnt,
                "net_sales": f"${net:.2f}",
                "counter_sales": f"${Decimal(str(info['counter_sales'])):.2f}",
                "self_checkout_sales": f"${Decimal(str(info['kiosk_sales'])):.2f}",
                "avg_basket": f"${avg_b:.2f}",
                "gift_card_loads": f"${Decimal(str(info['gc_loads'])):.2f}",
            }
        )

    return {
        "question": question,
        "answerable": True,
        "answer": f"Total net sales from {s_dt} to {e_dt} across {len(rows)} store(s): ${grand_net:.2f}.",
        "tool_name": "daily_store_performance",
        "parameters": {"store_id": store_filter or "ALL", "start_date": str(s_dt), "end_date": str(e_dt)},
        "query_description": f"daily_store_performance(store={store_filter or 'ALL'}, dates={s_dt}..{e_dt})",
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
        "model_used": model_used,
    }
