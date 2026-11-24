from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass
class NormalizedItemLine:
    line_no: int
    item_code: str | None
    variant: str | None
    description: str
    dept_code: str
    qty: Decimal
    unit_price: Decimal
    amount: Decimal
    tax_group_code: str
    status: str = "ACTIVE"  # ACTIVE or VOID


@dataclass
class NormalizedGiftCardLine:
    line_no: int
    action: str  # LOAD
    card_last4: str
    amount: Decimal


@dataclass
class NormalizedTaxLine:
    tax_group_code: str
    taxable_amount: Decimal
    tax_amount: Decimal


@dataclass
class NormalizedTender:
    tender_type: str  # CASH, CARD, MOBILE, GIFT, ACCOUNT
    amount: Decimal
    tendered: Decimal | None = None
    change: Decimal | None = None
    card_type: str | None = None
    last4: str | None = None
    auth_code: str | None = None
    wallet: str | None = None
    account_id: str | None = None


@dataclass
class NormalizedCashDrop:
    envelope: str
    amount: Decimal
    status: str  # OK or CANCELLED


@dataclass
class NormalizedTransaction:
    seq: int
    tx_type: str  # SALE, REFUND, NO_SALE, CASH_DROP
    status: str  # COMPLETED, CANCELLED
    device_id: str
    staff_id: str
    shift: int
    start_time: datetime
    end_time: datetime
    original_seq: int | None = None
    net_sales: Decimal = Decimal("0.00")
    tax_total: Decimal = Decimal("0.00")
    gift_card_loads: Decimal = Decimal("0.00")
    grand_total: Decimal = Decimal("0.00")
    lines: list[NormalizedItemLine] = field(default_factory=list)
    gift_card_lines: list[NormalizedGiftCardLine] = field(default_factory=list)
    taxes: list[NormalizedTaxLine] = field(default_factory=list)
    tenders: list[NormalizedTender] = field(default_factory=list)
    cash_drops: list[NormalizedCashDrop] = field(default_factory=list)


@dataclass
class NormalizedBatch:
    format_version: str
    store_id: str
    business_date: date
    batch_seq: int
    record_count: int
    transactions: list[NormalizedTransaction]


@dataclass
class NormalizedShiftSummary:
    format_version: str
    store_id: str
    business_date: date
    shift_no: int
    opening_float: Decimal
    counted_cash: Decimal
    payload: dict


@dataclass
class NormalizedEodSummary:
    format_version: str
    store_id: str
    business_date: date
    tx_count: int
    net_sales: Decimal
    tax_total: Decimal
    gift_card_loads: Decimal
    grand_total: Decimal
    payload: dict


@dataclass
class NormalizedPriceList:
    format_version: str
    store_id: str
    tax_groups: list[dict]
    departments: list[dict]
    items: list[dict]


@dataclass
class NormalizedChangeResult:
    kind: str  # ACK or REJ
    change_id: str
    store_id: str
    result: str  # APPLIED, PARTIAL, REJECTED, ALREADY_APPLIED
    error_code: str | None = None
    error_message: str | None = None
    item_results: list[dict] = field(default_factory=list)
