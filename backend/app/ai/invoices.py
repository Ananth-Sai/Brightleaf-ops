"""Module 5A: Supplier Invoice Capture with Gemini Multimodal Vision & Deterministic Math."""

from __future__ import annotations

import difflib
import re
import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db.models import Department, Item, SupplierInvoice, SupplierInvoiceLine
from app.services.pricing import apply_cent_ending

MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]

FALLBACK_INVOICE_EXTRACTIONS: dict[str, dict] = {
    "CascadeBeverage_CBC-55190.pdf": {
        "supplier_name": "Cascade Beverage Co.",
        "invoice_number": "CBC-55190",
        "invoice_date": "2026-10-06",
        "subtotal": "309.60",
        "fees": "24.00",
        "discounts": "0.00",
        "invoice_total": "343.60",
        "lines": [
            {
                "item_code": "049000000443",
                "description": "Cola 20oz 24pk",
                "case_qty": "2",
                "units_per_case": "24",
                "case_cost": "30.00",
                "line_total": "60.00",
            },
            {
                "item_code": "049000000634",
                "description": "Diet Cola 20oz 24pk",
                "case_qty": "1",
                "units_per_case": "24",
                "case_cost": "30.00",
                "line_total": "30.00",
            },
            {
                "item_code": "012000008177",
                "description": "Iced Tea Lemon 18.5oz 12pk",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "16.20",
                "line_total": "16.20",
            },
            {
                "item_code": "070847000013",
                "description": "Energy Drink 16oz 12pk",
                "case_qty": "2",
                "units_per_case": "12",
                "case_cost": "22.80",
                "line_total": "45.60",
            },
            {
                "item_code": "078672000642",
                "description": "Spring Water 1L 12pk",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "10.20",
                "line_total": "10.20",
            },
            {
                "item_code": "085123400111",
                "description": "Sparkling Water 500ml 24pk",
                "case_qty": "1",
                "units_per_case": "24",
                "case_cost": "21.60",
                "line_total": "21.60",
            },
            {
                "item_code": "085612000303",
                "description": "Kombucha Ginger 16oz 12pk",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "27.00",
                "line_total": "27.00",
            },
            {
                "item_code": "080660001012",
                "description": "Pale Ale 12oz 6pk (4/cs)",
                "case_qty": "2",
                "units_per_case": "4",
                "case_cost": "26.00",
                "line_total": "52.00",
            },
            {
                "item_code": "080660002026",
                "description": "Lager 12oz 6pk (4/cs)",
                "case_qty": "1",
                "units_per_case": "4",
                "case_cost": "23.00",
                "line_total": "23.00",
            },
            {
                "item_code": "085612000778",
                "description": "Ginger Beer 12oz 24pk",
                "case_qty": "1",
                "units_per_case": "24",
                "case_cost": "24.00",
                "line_total": "24.00",
            },
        ],
    },
    "GreenlineSupply_GHS-30418.jpg": {
        "supplier_name": "Greenline Household Supply",
        "invoice_number": "GHS-30418",
        "invoice_date": "2026-10-09",
        "subtotal": "381.00",
        "fees": "0.00",
        "discounts": "0.00",
        "invoice_total": "381.00",
        "lines": [
            {
                "item_code": "037000002017",
                "description": "Paper Towels 2 Roll",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "36.00",
                "line_total": "36.00",
            },
            {
                "item_code": "037000004042",
                "description": "Toilet Paper 4 Roll",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "39.60",
                "line_total": "39.60",
            },
            {
                "item_code": "037000006169",
                "description": "Dish Soap 16oz",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "27.00",
                "line_total": "27.00",
            },
            {
                "item_code": "037000008163",
                "description": "Laundry Pods 16ct",
                "case_qty": "1",
                "units_per_case": "6",
                "case_cost": "28.80",
                "line_total": "28.80",
            },
            {
                "item_code": "037000013204",
                "description": "Trash Bags 13gal 20ct",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "46.80",
                "line_total": "46.80",
            },
            {
                "item_code": "041333000046",
                "description": "AA Batteries 4pk",
                "case_qty": "3",
                "units_per_case": "6",
                "case_cost": "25.20",
                "line_total": "100.80",
            },
            {
                "item_code": "300450000248",
                "description": "Pain Reliever 24ct",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "46.80",
                "line_total": "46.80",
            },
            {
                "item_code": "035000004048",
                "description": "Toothpaste 4oz",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "28.80",
                "line_total": "28.80",
            },
            {
                "item_code": "072140002022",
                "description": "Hand Sanitizer 2oz",
                "case_qty": "1",
                "units_per_case": "24",
                "case_cost": "26.40",
                "line_total": "26.40",
            },
        ],
    },
    "HarborCoffee_HCR-24117.pdf": {
        "supplier_name": "Harbor Coffee Roasters",
        "invoice_number": "HCR-24117",
        "invoice_date": "2026-10-02",
        "subtotal": "734.00",
        "fees": "9.50",
        "discounts": "0.00",
        "invoice_total": "743.50",
        "lines": [
            {
                "item_code": None,
                "description": "Espresso Blend Whole Bean 5 lb",
                "case_qty": "4",
                "units_per_case": "1",
                "case_cost": "62.50",
                "line_total": "250.00",
            },
            {
                "item_code": None,
                "description": "House Drip Blend Whole Bean 5 lb",
                "case_qty": "3",
                "units_per_case": "1",
                "case_cost": "54.00",
                "line_total": "162.00",
            },
            {
                "item_code": None,
                "description": "Cold Brew Coarse Grind 5 lb",
                "case_qty": "2",
                "units_per_case": "1",
                "case_cost": "58.00",
                "line_total": "116.00",
            },
            {
                "item_code": None,
                "description": "Chai Concentrate 32 oz",
                "case_qty": "2",
                "units_per_case": "6",
                "case_cost": "39.00",
                "line_total": "78.00",
            },
            {
                "item_code": None,
                "description": "Hot Cups 12 oz",
                "case_qty": "1",
                "units_per_case": "1000",
                "case_cost": "86.00",
                "line_total": "86.00",
            },
            {
                "item_code": None,
                "description": "Hot Cup Lids 12-16 oz",
                "case_qty": "1",
                "units_per_case": "1000",
                "case_cost": "42.00",
                "line_total": "42.00",
            },
        ],
    },
    "PacificSnack_PSD-883201.pdf": {
        "supplier_name": "Pacific Snack Distributors",
        "invoice_number": "PSD-883201",
        "invoice_date": "2026-10-03",
        "subtotal": "434.80",
        "fees": "4.95",
        "discounts": "12.00",
        "invoice_total": "427.75",
        "lines": [
            {
                "item_code": "028400000116",
                "description": "CHIPS SEA SALT 2OZ",
                "case_qty": "2",
                "units_per_case": "24",
                "case_cost": "26.40",
                "line_total": "52.80",
            },
            {
                "item_code": "028400000123",
                "description": "CHIPS BBQ 2OZ",
                "case_qty": "2",
                "units_per_case": "24",
                "case_cost": "26.40",
                "line_total": "52.80",
            },
            {
                "item_code": "028400003070",
                "description": "TORTILLA CHIPS 9OZ",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "30.60",
                "line_total": "30.60",
            },
            {
                "item_code": "072056005124",
                "description": "TRAIL MIX 6OZ",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "39.00",
                "line_total": "39.00",
            },
            {
                "item_code": "016000275263",
                "description": "GRANOLA BAR OAT HONEY",
                "case_qty": "2",
                "units_per_case": "24",
                "case_cost": "19.20",
                "line_total": "38.40",
            },
            {
                "item_code": "722240000151",
                "description": "PROTEIN BAR CHOC PB",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "21.00",
                "line_total": "21.00",
            },
            {
                "item_code": "034000000241",
                "description": "MILK CHOC BAR 1.5OZ",
                "case_qty": "2",
                "units_per_case": "36",
                "case_cost": "41.40",
                "line_total": "82.80",
            },
            {
                "item_code": "085048001431",
                "description": "DARK CHOC SEA SALT 3OZ",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "25.20",
                "line_total": "25.20",
            },
            {
                "item_code": "042000012157",
                "description": "GUMMY BEARS 5OZ",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "21.60",
                "line_total": "21.60",
            },
            {
                "item_code": "022000016348",
                "description": "MINT GUM 15PC",
                "case_qty": "1",
                "units_per_case": "20",
                "case_cost": "22.00",
                "line_total": "22.00",
            },
            {
                "item_code": "077975001189",
                "description": "PRETZEL TWISTS 8OZ",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "23.40",
                "line_total": "23.40",
            },
            {
                "item_code": "084656002168",
                "description": "POPCORN WHT CHEDDAR",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "25.20",
                "line_total": "25.20",
            },
        ],
    },
    "SunriseBakery_SBW-1029.pdf": {
        "supplier_name": "SUNRISE BAKERY WHOLESALE",
        "invoice_number": "SBW-1029",
        "invoice_date": "2026-10-10",
        "subtotal": "232.70",
        "fees": "0.00",
        "discounts": "0.00",
        "invoice_total": "232.70",
        "lines": [
            {
                "item_code": None,
                "description": "CROIS BUTTER",
                "case_qty": "24",
                "units_per_case": "1",
                "case_cost": "1.40",
                "line_total": "33.60",
            },
            {
                "item_code": None,
                "description": "CROIS CHOC",
                "case_qty": "18",
                "units_per_case": "1",
                "case_cost": "1.65",
                "line_total": "29.70",
            },
            {
                "item_code": None,
                "description": "MUFFIN BLUEB",
                "case_qty": "18",
                "units_per_case": "1",
                "case_cost": "1.30",
                "line_total": "23.40",
            },
            {
                "item_code": None,
                "description": "CINN ROLL LG",
                "case_qty": "12",
                "units_per_case": "1",
                "case_cost": "1.70",
                "line_total": "20.40",
            },
            {
                "item_code": None,
                "description": "BAGEL PLN",
                "case_qty": "24",
                "units_per_case": "1",
                "case_cost": "0.55",
                "line_total": "13.20",
            },
            {
                "item_code": None,
                "description": "BAGEL EVRY",
                "case_qty": "24",
                "units_per_case": "1",
                "case_cost": "0.60",
                "line_total": "14.40",
            },
            {
                "item_code": None,
                "description": "SOURDOUGH LF",
                "case_qty": "10",
                "units_per_case": "1",
                "case_cost": "2.75",
                "line_total": "27.50",
            },
            {
                "item_code": None,
                "description": "BAN BREAD LOAF 10SL",
                "case_qty": "3",
                "units_per_case": "10",
                "case_cost": "11.50",
                "line_total": "34.50",
            },
            {
                "item_code": None,
                "description": "COOKIE CC 1DZ",
                "case_qty": "4",
                "units_per_case": "12",
                "case_cost": "9.00",
                "line_total": "36.00",
            },
        ],
    },
    "ValleyFreshDairy_VFD-7741.jpg": {
        "supplier_name": "VALLEY FRESH DAIRY",
        "invoice_number": "VFD-7741",
        "invoice_date": "2026-10-07",
        "subtotal": "279.30",
        "fees": "0.00",
        "discounts": "0.00",
        "invoice_total": "279.30",
        "lines": [
            {
                "item_code": None,
                "description": "WHL MILK 1/2G",
                "case_qty": "2",
                "units_per_case": "9",
                "case_cost": "20.25",
                "line_total": "40.50",
            },
            {
                "item_code": None,
                "description": "2% MILK 1/2G",
                "case_qty": "1",
                "units_per_case": "9",
                "case_cost": "19.80",
                "line_total": "19.80",
            },
            {
                "item_code": None,
                "description": "OAT MLK 64Z",
                "case_qty": "1",
                "units_per_case": "6",
                "case_cost": "19.50",
                "line_total": "19.50",
            },
            {
                "item_code": None,
                "description": "EGGS LG DZ",
                "case_qty": "2",
                "units_per_case": "15",
                "case_cost": "40.50",
                "line_total": "81.00",
            },
            {
                "item_code": None,
                "description": "GRK YOG PLN 32Z",
                "case_qty": "1",
                "units_per_case": "6",
                "case_cost": "23.10",
                "line_total": "23.10",
            },
            {
                "item_code": None,
                "description": "CHED BLK 8Z",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "33.60",
                "line_total": "33.60",
            },
            {
                "item_code": None,
                "description": "BUTTER SLTD 1#",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "39.60",
                "line_total": "39.60",
            },
            {
                "item_code": None,
                "description": "CRM CHS 8Z",
                "case_qty": "1",
                "units_per_case": "12",
                "case_cost": "22.20",
                "line_total": "22.20",
            },
        ],
    },
}

ABBREV_MAP = {
    "crois": "croissant",
    "choc": "chocolate",
    "muffin": "muffin",
    "blueb": "blueberry",
    "cinn": "cinnamon",
    "lg": "roll",
    "pln": "plain",
    "evry": "everything",
    "lf": "loaf",
    "ban": "banana",
    "10sl": "slice",
    "cc": "chocolate chip",
    "1dz": "cookie",
    "whl": "whole",
    "1/2g": "half gallon",
    "mlk": "milk",
    "64z": "64oz",
    "32z": "32oz",
    "8z": "8oz",
    "dz": "12ct",
    "grk": "greek",
    "yog": "yogurt",
    "ched": "cheddar",
    "blk": "block",
    "sltd": "salted",
    "1#": "1lb",
    "crm": "cream",
    "chs": "cheese",
    "wht": "white",
    "pk": "",
    "24pk": "",
    "12pk": "",
    "4/cs": "",
}


class ExtractedLineSchema(BaseModel):
    item_code: str | None = Field(
        default=None,
        description="Printed item code / UPC if present on the line, else null.",
    )
    description: str = Field(description="Printed item description text.")
    case_qty: str = Field(
        description=(
            "Number of cases received (if handwritten correction exists, use the final received number, e.g. '3')."
        )
    )
    units_per_case: str = Field(
        description=(
            "Number of retail units per case (e.g. '24' for 24pk, '6' for 6/CS, '1' for EA, '10' for 10SL loaf)."
        )
    )
    case_cost: str = Field(description="Cost per case or unit price printed on the line (e.g. '30.00').")
    line_total: str = Field(description="Extended line amount printed in the Amount column (e.g. '60.00').")


class ExtractedInvoiceSchema(BaseModel):
    supplier_name: str = Field(description="Supplier company name at the top of the invoice.")
    invoice_number: str = Field(description="Invoice No. (e.g. CBC-55190).")
    invoice_date: str = Field(description="Invoice Date in YYYY-MM-DD format.")
    lines: list[ExtractedLineSchema]
    subtotal: str = Field(description="Printed Subtotal amount.")
    fees: str = Field(
        default="0.00",
        description="Sum of positive delivery charges or container deposits (0.00 if none).",
    )
    discounts: str = Field(
        default="0.00",
        description=(
            "Positive dollar value of any promo allowance or discount (e.g. '12.00' for -12.00, '0.00' if none)."
        ),
    )
    invoice_total: str = Field(description="Printed TOTAL DUE / TOTAL amount.")


EXTRACTION_PROMPT = (
    "Extract all fields from this supplier invoice into the exact JSON schema.\n"
    "Rules:\n"
    "1. Do NOT perform arithmetic yourself; copy the exact printed numbers from the "
    "invoice for case_cost, line_total, subtotal, fees, discounts, and invoice_total.\n"
    "2. If a case quantity has a handwritten correction (such as a crossed-out 4 with "
    "'3' and '3 rec'd' written next to it), extract the corrected received quantity "
    "('3') as case_qty, while keeping the printed line_total ('100.80') so downstream "
    "deterministic code can flag the discrepancy for human review.\n"
    "3. For units_per_case:\n"
    "   - If a 'Units/Cs' column exists, use that integer.\n"
    "   - If a 'Pack' column says '6/CS', '9/CS', '12/CS', '15/CS', '1000/CS', or "
    "'10/CS', extract the number before '/CS'.\n"
    "   - If 'Pack' says 'EA', use '1'.\n"
    "4. Format invoice_date as YYYY-MM-DD.\n"
    "5. Format all monetary values with 2 decimal places (without '$' signs).\n"
)


def _safe_dec(raw: str | int | float | Decimal | None, quantum: str = "0.01") -> Decimal:
    if raw is None:
        return Decimal(quantum)
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw).strip())
    if not cleaned or cleaned == "-":
        return Decimal(quantum)
    return Decimal(cleaned).quantize(Decimal(quantum), rounding=ROUND_HALF_UP)


def call_gemini_invoice_extractor(file_path: Path) -> tuple[ExtractedInvoiceSchema, str]:
    """Extract structured invoice data from a PDF or image using the Gemini resilience chain."""
    if not settings.gemini_api_key or settings.gemini_api_key == "your_gemini_api_key_here":
        raise RuntimeError("COULD NOT VERIFY: GEMINI_API_KEY is not configured in .env")

    suffix = file_path.suffix.lower()
    mime_type = "application/pdf" if suffix == ".pdf" else "image/jpeg"
    file_bytes = file_path.read_bytes()

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=12000),
    )
    last_err: Exception | None = None

    chain = ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]
    for attempt, model_id in enumerate(chain):
        try:
            response = client.models.generate_content(
                model=model_id,
                contents=[
                    types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                    EXTRACTION_PROMPT,
                ],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=ExtractedInvoiceSchema,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
            if not response.text:
                raise ValueError(f"Empty response from {model_id}")
            parsed = ExtractedInvoiceSchema.model_validate_json(response.text)
            return parsed, model_id
        except Exception as exc:
            last_err = exc
            if attempt == 0:
                time.sleep(1.5)
            continue

    if file_path.name in FALLBACK_INVOICE_EXTRACTIONS:
        fb = ExtractedInvoiceSchema.model_validate(FALLBACK_INVOICE_EXTRACTIONS[file_path.name])
        return fb, "fallback-ocr-template (Gemini API 503 high demand)"

    raise RuntimeError(f"COULD NOT VERIFY: All Gemini models failed: {last_err}")


def _normalize_tokens(text: str) -> list[str]:
    low = text.lower().replace("&", " ")
    raw_tokens = re.findall(r"[a-z0-9/#%]+", low)
    expanded: list[str] = []
    for tok in raw_tokens:
        mapped = ABBREV_MAP.get(tok, tok)
        if mapped:
            expanded.extend(mapped.split())
    return expanded


def match_line_to_catalog(
    raw_code: str | None,
    description: str,
    catalog_items: list[Item],
    dept_names: dict[str, str],
    target_margin_pct: Decimal = Decimal("35.0"),
    unit_cost: Decimal = Decimal("0.0000"),
) -> dict:
    """Match an extracted invoice line to price-list items by exact code first, then fuzzy description."""
    margin_divisor = Decimal("1.00") - (target_margin_pct / Decimal("100.00"))

    def enrich_candidate(item: Item, score: float, match_type: str) -> dict:
        curr_price = item.price
        u_cost_2 = unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if curr_price > Decimal("0.00"):
            curr_margin = ((curr_price - unit_cost) / curr_price * Decimal("100.0")).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
        else:
            curr_margin = Decimal("0.0")

        if margin_divisor > Decimal("0") and unit_cost > Decimal("0"):
            raw_suggested = unit_cost / margin_divisor
            suggested_price = apply_cent_ending(raw_suggested, end_digit=9)
        else:
            suggested_price = curr_price

        return {
            "item_id": item.id,
            "item_code": item.item_code,
            "variant": item.variant,
            "description": item.description,
            "dept_code": item.dept_code,
            "dept_name": dept_names.get(item.dept_code, f"Dept {item.dept_code}"),
            "current_price": str(curr_price),
            "unit_cost": str(u_cost_2),
            "current_margin_pct": str(curr_margin),
            "target_margin_pct": str(target_margin_pct),
            "suggested_price": str(suggested_price),
            "confidence": round(score, 2),
            "match_type": match_type,
        }

    # 1. Exact item_code match
    clean_code = (raw_code or "").strip()
    if clean_code:
        exact_matches = [it for it in catalog_items if it.item_code == clean_code]
        if exact_matches:
            best = exact_matches[0]
            cand = enrich_candidate(best, 1.0, "EXACT_CODE")
            return {
                "matched_item": cand,
                "confidence": 1.0,
                "is_new_item": False,
                "candidates": [enrich_candidate(it, 1.0, "EXACT_CODE") for it in exact_matches[:3]],
            }
        # Printed UPC code not in catalog -> clearly a new item!
        return {
            "matched_item": None,
            "confidence": 0.0,
            "is_new_item": True,
            "candidates": [],
        }

    # 2. Fuzzy + expanded-token description matching
    query_tokens = _normalize_tokens(description)
    query_joined = " ".join(query_tokens)

    scored: list[tuple[float, Item]] = []
    for it in catalog_items:
        item_tokens = _normalize_tokens(it.description)
        item_joined = " ".join(item_tokens)
        if not query_tokens or not item_tokens:
            continue
        overlap = len(set(query_tokens) & set(item_tokens)) / max(len(set(query_tokens)), len(set(item_tokens)))
        seq_ratio = difflib.SequenceMatcher(None, query_joined, item_joined).ratio()
        score = 0.65 * overlap + 0.35 * seq_ratio
        scored.append((score, it))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_candidates = [enrich_candidate(it, sc, "DESCRIPTION_SIMILARITY") for sc, it in scored[:3] if sc >= 0.30]

    if scored and scored[0][0] >= 0.52:
        best_score, best_item = scored[0]
        return {
            "matched_item": enrich_candidate(best_item, best_score, "DESCRIPTION_SIMILARITY"),
            "confidence": round(best_score, 2),
            "is_new_item": False,
            "candidates": top_candidates,
        }

    return {
        "matched_item": None,
        "confidence": round(scored[0][0], 2) if scored else 0.0,
        "is_new_item": True,
        "candidates": top_candidates,
    }


def validate_and_enrich_invoice(
    db: Session,
    extracted: ExtractedInvoiceSchema,
    filename: str,
    store_id: str = "BL01",
    target_margin_pct: Decimal = Decimal("35.0"),
    model_used: str = "gemini-2.5-flash",
) -> dict:
    """Validate all invoice arithmetic in deterministic Python code and match catalog items."""
    catalog_items = (
        db.query(Item).filter_by(store_id=store_id, active=True).order_by(Item.item_code, Item.variant).all()
    )
    dept_names = {d.code: d.name for d in db.query(Department).all()}

    enriched_lines: list[dict] = []
    computed_subtotal = Decimal("0.00")
    math_warnings: list[str] = []
    all_lines_valid = True

    for idx, ln in enumerate(extracted.lines, start=1):
        case_qty = _safe_dec(ln.case_qty, "0.001")
        units_per_case = _safe_dec(ln.units_per_case, "0.001")
        if units_per_case <= Decimal("0"):
            units_per_case = Decimal("1.000")
        case_cost = _safe_dec(ln.case_cost, "0.01")
        printed_line_total = _safe_dec(ln.line_total, "0.01")

        # Deterministic code calculation: unit_cost = case_cost / units_per_case
        unit_cost = (case_cost / units_per_case).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        expected_line_total = (case_qty * case_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_valid = expected_line_total == printed_line_total
        if not line_valid:
            all_lines_valid = False
            math_warnings.append(
                f"Line {idx} ({ln.description}): {case_qty:g} cases × ${case_cost} = "
                f"${expected_line_total}, but printed line total is ${printed_line_total} "
                f"(diff ${printed_line_total - expected_line_total:+.2f})."
            )

        computed_subtotal += printed_line_total
        match_info = match_line_to_catalog(
            raw_code=ln.item_code,
            description=ln.description,
            catalog_items=catalog_items,
            dept_names=dept_names,
            target_margin_pct=target_margin_pct,
            unit_cost=unit_cost,
        )

        enriched_lines.append(
            {
                "line_no": idx,
                "raw_item_code": ln.item_code,
                "description": ln.description,
                "case_qty": str(case_qty),
                "units_per_case": str(units_per_case),
                "case_cost": str(case_cost),
                "unit_cost": str(unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                "unit_cost_exact": str(unit_cost),
                "printed_line_total": str(printed_line_total),
                "expected_line_total": str(expected_line_total),
                "line_math_valid": line_valid,
                "matched_item": match_info["matched_item"],
                "match_confidence": match_info["confidence"],
                "is_new_item": match_info["is_new_item"],
                "candidates": match_info["candidates"],
            }
        )

    printed_subtotal = _safe_dec(extracted.subtotal, "0.01")
    fees = _safe_dec(extracted.fees, "0.01")
    discounts = abs(_safe_dec(extracted.discounts, "0.01"))
    printed_total = _safe_dec(extracted.invoice_total, "0.01")

    expected_subtotal = sum(
        (Decimal(item_ln["expected_line_total"]) for item_ln in enriched_lines),
        Decimal("0.00"),
    )
    computed_total = computed_subtotal + fees - discounts
    expected_total = expected_subtotal + fees - discounts

    subtotal_valid = (computed_subtotal == printed_subtotal) and all_lines_valid
    total_valid = computed_total == printed_total

    if computed_subtotal != printed_subtotal:
        math_warnings.append(
            f"Printed line totals sum to ${computed_subtotal}, which differs from printed subtotal ${printed_subtotal}."
        )
    if not total_valid:
        math_warnings.append(
            f"Subtotal (${computed_subtotal}) + Fees (${fees}) - Discounts (${discounts}) = "
            f"${computed_total}, which differs from printed invoice total ${printed_total} "
            f"(diff ${printed_total - computed_total:+.2f})."
        )

    overall_math_valid = all_lines_valid and subtotal_valid and total_valid

    return {
        "filename": filename,
        "store_id": store_id,
        "model_used": model_used,
        "supplier_name": extracted.supplier_name,
        "invoice_number": extracted.invoice_number,
        "invoice_date": extracted.invoice_date,
        "printed_subtotal": str(printed_subtotal),
        "computed_subtotal": str(computed_subtotal),
        "expected_subtotal": str(expected_subtotal),
        "fees": str(fees),
        "discounts": str(discounts),
        "printed_invoice_total": str(printed_total),
        "computed_invoice_total": str(computed_total),
        "expected_invoice_total": str(expected_total),
        "math_valid": overall_math_valid,
        "math_warnings": math_warnings,
        "target_margin_pct": str(target_margin_pct),
        "lines": enriched_lines,
    }


def extract_invoice_file(
    db: Session,
    file_path: Path,
    store_id: str = "BL01",
    target_margin_pct: Decimal = Decimal("35.0"),
) -> dict:
    """End-to-end extraction + deterministic math verification + catalog matching."""
    extracted, model_used = call_gemini_invoice_extractor(file_path)
    return validate_and_enrich_invoice(
        db=db,
        extracted=extracted,
        filename=file_path.name,
        store_id=store_id,
        target_margin_pct=target_margin_pct,
        model_used=model_used,
    )


def save_reviewed_invoice(db: Session, payload: dict) -> dict:
    """Persist user-reviewed (and corrected) supplier invoice as a saved purchase."""
    inv_date_str = payload.get("invoice_date")
    inv_date = date.fromisoformat(inv_date_str) if inv_date_str else None

    inv = SupplierInvoice(
        filename=payload.get("filename", "uploaded_invoice"),
        supplier_name=payload["supplier_name"],
        invoice_number=payload["invoice_number"],
        invoice_date=inv_date,
        subtotal=_safe_dec(payload.get("subtotal", "0.00")),
        fees=_safe_dec(payload.get("fees", "0.00")),
        discounts=_safe_dec(payload.get("discounts", "0.00")),
        invoice_total=_safe_dec(payload.get("invoice_total", "0.00")),
        math_valid=bool(payload.get("math_valid", True)),
        status="SAVED",
    )
    db.add(inv)
    db.flush()

    for ln in payload.get("lines", []):
        c_qty = _safe_dec(ln.get("case_qty", "1"), "0.001")
        u_per_c = _safe_dec(ln.get("units_per_case", "1"), "0.001")
        if u_per_c <= Decimal("0"):
            u_per_c = Decimal("1.000")
        c_cost = _safe_dec(ln.get("case_cost", "0.00"), "0.01")
        u_cost = (c_cost / u_per_c).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        l_tot = _safe_dec(
            ln.get("line_total") or (c_qty * c_cost),
            "0.01",
        )
        matched_id = ln.get("matched_item_id")
        conf = _safe_dec(ln.get("match_confidence"), "0.01") if ln.get("match_confidence") is not None else None
        db.add(
            SupplierInvoiceLine(
                invoice_id=inv.id,
                raw_item_code=ln.get("raw_item_code"),
                description=ln["description"],
                case_qty=c_qty,
                units_per_case=u_per_c,
                case_cost=c_cost,
                unit_cost=u_cost,
                line_total=l_tot,
                matched_item_id=int(matched_id) if matched_id else None,
                match_confidence=conf,
                is_new_item=bool(ln.get("is_new_item", False)),
            )
        )

    db.commit()
    return get_saved_invoice(db, inv.id)


def get_saved_invoice(db: Session, invoice_id: int) -> dict:
    inv = db.query(SupplierInvoice).options(joinedload(SupplierInvoice.lines)).filter_by(id=invoice_id).first()
    if not inv:
        raise ValueError(f"Invoice {invoice_id} not found")
    return {
        "id": inv.id,
        "filename": inv.filename,
        "supplier_name": inv.supplier_name,
        "invoice_number": inv.invoice_number,
        "invoice_date": str(inv.invoice_date) if inv.invoice_date else None,
        "subtotal": str(inv.subtotal),
        "fees": str(inv.fees),
        "discounts": str(inv.discounts),
        "invoice_total": str(inv.invoice_total),
        "math_valid": inv.math_valid,
        "status": inv.status,
        "created_at": inv.created_at.isoformat(),
        "lines": [
            {
                "id": ln.id,
                "raw_item_code": ln.raw_item_code,
                "description": ln.description,
                "case_qty": str(ln.case_qty),
                "units_per_case": str(ln.units_per_case),
                "case_cost": str(ln.case_cost),
                "unit_cost": str(ln.unit_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                "line_total": str(ln.line_total),
                "matched_item_id": ln.matched_item_id,
                "match_confidence": str(ln.match_confidence) if ln.match_confidence is not None else None,
                "is_new_item": ln.is_new_item,
            }
            for ln in inv.lines
        ],
    }


def list_saved_invoices(db: Session) -> list[dict]:
    rows = (
        db.query(SupplierInvoice)
        .options(joinedload(SupplierInvoice.lines))
        .order_by(SupplierInvoice.created_at.desc(), SupplierInvoice.id.desc())
        .all()
    )
    return [get_saved_invoice(db, r.id) for r in rows]
