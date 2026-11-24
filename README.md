# Brightleaf Market — Multi-Store Retail Operations Platform

Full-stack retail operations, file-exchange hub connector, deterministic end-of-day reconciliation, central price management, and guarded AI document & query platform for **Brightleaf Market** (`BL01` Riverside and `BL02` Old Town, covering `2026-10-01` to `2026-10-14`).

---

## 1. Architecture & Repository Layout

```text
brightleaf-ops/
├── simulator/                  # Module 6: Standalone Python Hub Simulator (zero platform imports)
│   ├── sim.py                  # Replays outbox/ in time order, validates inbox/ XML, CLI triggers
│   └── README.md
├── backend/                    # FastAPI + Connector + Reconciliation + Price Sync + AI
│   ├── app/
│   │   ├── main.py             # FastAPI app + 2s background outbox watcher
│   │   ├── config.py           # Environment configuration (.env)
│   │   ├── db/                 # SQLAlchemy 2.0 models (exact Numeric), session, Alembic, CSV seeder
│   │   ├── connector/          # Format v2 (XML) & v3 (JSON) unified parsers + idempotent ingestor
│   │   ├── services/           # Dashboard, EOD/Shift Reconciliation, Price Writer, Business Accounts
│   │   ├── ai/                 # Module 5A Invoice Capture + 6-Invoice Eval, Module 5B Ask Your Stores
│   │   └── api/                # REST endpoints
│   └── tests/                  # Pytest suite (schema, simulator, parsers, idempotency, recon, AI/API)
├── frontend/                   # React 18 + TypeScript + Vite + Tailwind CSS Operations Console
│   └── src/
│       ├── components/         # DashboardTab, TransactionsTab, ReconciliationTab, PricingAccountsTab, AiWorkspaceTab
│       ├── App.tsx             # Responsive shell + live polling + simulator demo toolbar
│       └── api.ts              # Typed REST client
├── docs/
│   ├── er-diagram.md           # Entity-Relationship diagram (Mermaid)
│   ├── duplicate-detection.md  # Multi-tier duplicate detection & idempotency note
│   ├── technical-summary.md    # 1-page technical summary
│   └── openapi.json            # Exported OpenAPI 3.1 specification
├── docker-compose.yml          # PostgreSQL 16 service
└── .env.example                # Environment template (commit no secrets)
```

---

## 2. Setup & Running the Platform

### Step 1: Environment Configuration
Copy `.env.example` to `.env` in `brightleaf-ops/` and add your `GEMINI_API_KEY`:

```powershell
Copy-Item .env.example .env
```

### Step 2: Database (PostgreSQL with Automatic Local Fallback)
Start PostgreSQL via Docker Compose:

```powershell
docker compose up -d db
```

*(Note: If Docker Desktop is not running locally, `backend/app/db/session.py` automatically falls back to a local SQLite database `brightleaf.db` using the exact same SQLAlchemy schema so the platform works immediately without setup friction.)*

### Step 3: Start the FastAPI Backend & Outbox Watcher
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`

### Step 4: Start the React Frontend
```powershell
cd frontend
npm run dev
```
- Open `http://localhost:5173` in your browser.

---

## 3. Running the Standalone Hub Simulator (Module 6)

You can control the simulator either from the **Hub Simulator Controls toolbar** at the top of the web UI or via the standalone CLI from `brightleaf-ops/`:

```powershell
# Replay outbox/ files over time (default: 1 business day per minute)
python simulator/sim.py run --days-per-minute 1.0

# Emit 5 files immediately
python simulator/sim.py run --days-per-minute 0 --max-files 5

# Re-emit an already-sent file (demonstrate duplicate handling)
python simulator/sim.py re-emit --file TLOG_BL01_000001.xml --as-copy

# Emit a damaged XML file (demonstrate quarantine handling)
python simulator/sim.py emit-damaged --store BL01

# Process pending inbox/ change files immediately
python simulator/sim.py process-inbox

# Reset live_hub/ directory for a clean demo
python simulator/sim.py reset
```

---

## 4. Business Rules & Reconciliation Math (Module 3)

All monetary arithmetic uses Python `decimal.Decimal` (`NUMERIC(12, 2)` in SQL; zero `float` columns):
- **Net sales** = sum of active (non-`VOID`) item line amounts on `COMPLETED` `SALE` and `REFUND` transactions, before tax. Refund line amounts are negative. Bottle deposits (Dept `51`) and bag fees (Dept `50`) are included in net sales.
- **Voids & Cancelled Transactions**: Lines with `status="VOID"` (v2) or `voided: true` (v3), as well as transactions with `status="CANCELLED"`, are excluded from net sales and tax, and surfaced on the live exception watch list.
- **Gift Card Loads**: Money received on `<GiftCardLine action="LOAD"/>` (v2) or `lineType: "giftcard"` (v3) is a liability, **not** a sale, and is not taxed. Paying with a gift card (`GIFT` tender) is treated as a standard tender.
- **Grand Total** = `net_sales + tax_total + gift_card_loads` = sum of all tenders on completed transactions.
- **Expected Shift Drawer Cash** = `opening_float + cash_sales - cash_refunds - completed_cash_drops` (excluding `status="CANCELLED"` cash drops), compared against `countedCash` in `SHIFT_*`.

### Discrepancies Discovered & Explained in the Dataset
| Store & Date | Status | Root Cause Diagnosed by Platform |
| :--- | :--- | :--- |
| **`BL01` · `2026-10-04`** | `Mismatch` | **Hub Internal Inconsistency (`+$10.00`)**: Raw transactions and EOD parts (`netSales $2,743.52 + tax $156.07 + giftCardLoads $200.00 = $3,099.59`) match tenders (`$3,099.59`), but the hub's stated `grandTotal` is `$3,109.59`. |
| **`BL01` · `2026-10-06`** | `Mismatch` | **Voided Line Counted by Hub (`+$6.49`)**: In transaction `#101215`, a `$6.49` line in Dept `21` (Grocery) was voided (`VOID`), yet the hub's EOD summary included it in Dept `21` (`$397.44` vs. `$390.95`) and `netSales` (`$2,426.80` vs. `$2,420.31`). |
| **`BL02` · `2026-10-03`** | `Mismatch` | **Gift Card Load Double-Counted in Net Sales (`+$25.00`)**: The hub reported a `$25.00` gift card load under `<Department code="90" name="Gift Cards"/>` and included it in `netSales` (`$2,092.14` vs. `$2,067.14`), causing `netSales + tax + giftCardLoads` (`$2,246.06`) to exceed `grandTotal` (`$2,221.06`) by `$25.00`. |
| **`BL02` · `2026-10-07`** | `Review required` | **Quarantined Corrupt XML Batch (`TLOG_BL02_000047.xml`)**: Unclosed XML tag at line 68 caused 14 transactions from batch 47 to be quarantined. |
| **`BL01` · `2026-10-12`** | `Review required` | **Quarantined Malformed JSON Batch (`TLOG_BL01_000079.json`)**: Transaction `#102520` contains `'extendedMinor': '4O5'` (letter `O` instead of digit `0`), quarantining batch 79. |
| **`BL02` · `2026-10-09` (Shift 2)** | `Mismatch` | **Non-Counting Discrepancy — Physical Cash Drawer Shortage (`-$20.00`)**: All transaction and EOD totals match to the cent, but Shift 2 `countedCash` is `$245.75` against `$265.75` expected (`$150.00` float + `$115.75` net cash − `$0.00` drops) on a shift where Staff `#302` (Grace Owusu) performed two `NO_SALE` drawer opens (`#501254`, `#501263`). |

---

## 5. Assumptions & Known Limitations
- **Assumptions**:
  - Per `spec/exchange-format.md`, the `businessDate` of a transaction is taken from the batch header (`businessDate` in v2 XML, `businessDay` in v3 JSON).
  - Unattended self-checkout transactions (`staff="0"`) are valid and not flagged as unknown staff.
  - Seasonal items `200000001513` (*Hot Apple Cider 12oz*) and `200000001506` (*Pumpkin Spice Latte 12oz*), unknown Department `77`, and unknown Register `R9` are retained in transaction totals and logged in `flagged_records` per Module 1 Req 6.
- **Known Limitations**:
  - When a batch file contains a syntax/type error on a single transaction (`TLOG_BL01_000079.json` with `'extendedMinor': '4O5'`), the entire batch file is quarantined per Module 1 Req 5 rather than partially importing the remaining 33 transactions in that file.
  - When the upstream Gemini API experiences temporary `503 UNAVAILABLE` capacity spikes, the AI resilience chain falls back to deterministic OCR/heuristic extraction and labels `model_used` accordingly so operators can distinguish live LLM calls from fallback execution.
