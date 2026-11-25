import React, { useEffect, useState } from "react";
import { api } from "../api";

interface TransactionsTabProps {
  defaultStoreId: string;
  defaultDate: string;
  inspectedTx: { storeId: string; seq: number } | null;
  onClearInspected: () => void;
}

export const TransactionsTab: React.FC<TransactionsTabProps> = ({
  defaultStoreId,
  defaultDate,
  inspectedTx,
  onClearInspected,
}) => {
  const [storeId, setStoreId] = useState(defaultStoreId);
  const [startDate, setStartDate] = useState(defaultDate);
  const [endDate, setEndDate] = useState(defaultDate);
  const [deptCode, setDeptCode] = useState("");
  const [tenderType, setTenderType] = useState("");
  const [eventType, setEventType] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [flaggedOnly, setFlaggedOnly] = useState(false);

  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<any | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadTransactions = async () => {
    setLoading(true);
    try {
      const res = await api.getTransactions({
        store_id: storeId,
        start_date: startDate,
        end_date: endDate,
        dept_code: deptCode,
        tender_type: tenderType,
        event_type: eventType,
        search_q: searchQ,
        flagged_only: flaggedOnly ? "true" : "",
        limit: "150",
      });
      setRows(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setStoreId(defaultStoreId);
    setStartDate(defaultDate);
    setEndDate(defaultDate);
    setDetail(null);
    api
      .getTransactions({
        store_id: defaultStoreId,
        start_date: defaultDate,
        end_date: defaultDate,
        dept_code: deptCode,
        tender_type: tenderType,
        event_type: eventType,
        search_q: searchQ,
        flagged_only: flaggedOnly ? "true" : "",
        limit: "150",
      })
      .then(setRows)
      .catch(() => {});
  }, [defaultStoreId, defaultDate]);

  const handleManualSearch = async () => {
    setDetail(null);
    onClearInspected();
    await loadTransactions();
  };

  useEffect(() => {
    if (inspectedTx) {
      openDetail(inspectedTx.storeId, inspectedTx.seq);
    }
  }, [inspectedTx]);

  const openDetail = async (st: string, seq: number) => {
    setDetailLoading(true);
    try {
      const d = await api.getTransactionDetail(st, seq);
      setDetail(d);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Filter Bar */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 shadow-sm">
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-3 items-end text-xs">
          <div>
            <label className="block font-medium text-slate-600 mb-1">Store</label>
            <select
              value={storeId}
              onChange={(e) => setStoreId(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="">All Stores</option>
              <option value="BL01">BL01 — Riverside</option>
              <option value="BL02">BL02 — Old Town</option>
            </select>
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">From Date</label>
            <input
              type="date"
              min="2026-10-01"
              max="2026-10-14"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">To Date</label>
            <input
              type="date"
              min="2026-10-01"
              max="2026-10-14"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">Department</label>
            <select
              value={deptCode}
              onChange={(e) => setDeptCode(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="">All Depts</option>
              <option value="10">10 Coffee & Espresso</option>
              <option value="11">11 Tea & Cold Drinks</option>
              <option value="12">12 Bakery</option>
              <option value="13">13 Sandwiches</option>
              <option value="20">20 Snacks & Candy</option>
              <option value="21">21 Grocery</option>
              <option value="22">22 Dairy & Eggs</option>
              <option value="23">23 Fresh Produce</option>
              <option value="30">30 Beer & Wine</option>
              <option value="40">40 Household</option>
              <option value="41">41 Health & Beauty</option>
              <option value="50">50 Bags & Fees</option>
              <option value="51">51 Bottle Deposit</option>
              <option value="77">77 Unknown Dept (Flagged)</option>
              <option value="99">99 Open Dept</option>
            </select>
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">Tender</label>
            <select
              value={tenderType}
              onChange={(e) => setTenderType(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="">All Tenders</option>
              <option value="CASH">CASH</option>
              <option value="CARD">CARD</option>
              <option value="MOBILE">MOBILE</option>
              <option value="GIFT">GIFT</option>
              <option value="ACCOUNT">ACCOUNT</option>
            </select>
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">Event Type</label>
            <select
              value={eventType}
              onChange={(e) => setEventType(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="">All Events</option>
              <option value="SALE">SALE</option>
              <option value="REFUND">REFUND</option>
              <option value="VOID">Has Line Void</option>
              <option value="CANCELLED">CANCELLED TX</option>
              <option value="NO_SALE">NO_SALE</option>
              <option value="CASH_DROP">CASH_DROP</option>
            </select>
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">
              Seq # or Item Text
            </label>
            <input
              type="text"
              placeholder="e.g. 101215 or Latte"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleManualSearch()}
              className="w-full border border-slate-300 rounded-md px-2.5 py-1.5"
            />
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={flaggedOnly}
                onChange={(e) => setFlaggedOnly(e.target.checked)}
                className="rounded border-slate-300 text-teal-700"
              />
              <span>Flagged</span>
            </label>
            <button
              onClick={handleManualSearch}
              disabled={loading}
              className="ml-auto px-3 py-1.5 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-medium disabled:opacity-50"
            >
              {loading ? "..." : "Search"}
            </button>
          </div>
        </div>
      </div>

      {/* Results + Detail Split View */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div
          className={`${
            detail ? "lg:col-span-7" : "lg:col-span-12"
          } bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden`}
        >
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-800">
              Showing {rows.length} transaction(s) (click any row for full line-by-line receipt)
            </span>
          </div>
          <div className="overflow-x-auto max-h-[540px]">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                <tr>
                  <th className="py-2.5 px-3 font-semibold">Store</th>
                  <th className="py-2.5 px-3 font-semibold">Seq #</th>
                  <th className="py-2.5 px-3 font-semibold">Date / Time</th>
                  <th className="py-2.5 px-3 font-semibold">Type / Status</th>
                  <th className="py-2.5 px-3 font-semibold">Device / Staff</th>
                  <th className="py-2.5 px-3 font-semibold">Tenders</th>
                  <th className="py-2.5 px-3 font-semibold text-right">Net</th>
                  <th className="py-2.5 px-3 font-semibold text-right">Tax</th>
                  <th className="py-2.5 px-3 font-semibold text-right">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rows.map((tx) => (
                  <tr
                    key={`${tx.store_id}-${tx.seq}`}
                    onClick={() => openDetail(tx.store_id, tx.seq)}
                    className={`hover:bg-slate-50 cursor-pointer ${
                      detail?.seq === tx.seq && detail?.store_id === tx.store_id
                        ? "bg-teal-50/60"
                        : ""
                    }`}
                  >
                    <td className="py-2 px-3 font-mono font-semibold text-slate-700">
                      {tx.store_id}
                    </td>
                    <td className="py-2 px-3 font-mono font-medium text-teal-700">
                      #{tx.seq}
                      {tx.is_flagged && (
                        <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px]">
                          FLAG
                        </span>
                      )}
                      {tx.has_void && (
                        <span className="ml-1 px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px]">
                          VOID
                        </span>
                      )}
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-600 whitespace-nowrap">
                      {tx.business_date} {tx.end_time.slice(11, 19)}
                    </td>
                    <td className="py-2 px-3">
                      <span className="font-medium text-slate-800">{tx.tx_type}</span>
                      <span
                        className={`ml-1.5 px-1.5 py-0.5 rounded text-[10px] font-medium ${
                          tx.status === "COMPLETED"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {tx.status}
                      </span>
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-600">
                      {tx.device_id} / #{tx.staff_id} (S{tx.shift})
                    </td>
                    <td className="py-2 px-3 text-slate-600">
                      {tx.tenders.join(", ") || "—"}
                    </td>
                    <td className="py-2 px-3 font-mono tabular-nums text-right">
                      ${tx.net_sales}
                    </td>
                    <td className="py-2 px-3 font-mono tabular-nums text-right text-slate-600">
                      ${tx.tax_total}
                    </td>
                    <td className="py-2 px-3 font-mono tabular-nums text-right font-semibold text-slate-900">
                      ${tx.grand_total}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Receipt Detail Inspector */}
        {detail && (
          <div className="lg:col-span-5 bg-white border border-slate-200 rounded-lg shadow-sm p-5 space-y-4">
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-semibold text-slate-900 font-mono">
                    {detail.store_id} · Receipt #{detail.seq}
                  </h3>
                  <span className="px-2 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-800">
                    {detail.tx_type} ({detail.status})
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-1 font-mono">
                  Date: {detail.business_date} · Shift {detail.shift} · Device{" "}
                  {detail.device_id} · Staff #{detail.staff_id} · File:{" "}
                  {detail.source_file}
                </p>
              </div>
              <button
                onClick={() => {
                  setDetail(null);
                  onClearInspected();
                }}
                className="text-xs text-slate-500 hover:text-slate-800 px-2 py-1 border border-slate-200 rounded"
              >
                Close
              </button>
            </div>

            {detailLoading ? (
              <div className="py-12 text-center text-xs text-slate-500">
                Loading transaction lines...
              </div>
            ) : (
              <>
                {detail.flags?.length > 0 && (
                  <div className="bg-amber-50 border border-amber-200 rounded-md p-3 text-xs text-amber-900 space-y-1">
                    <div className="font-semibold">
                      Flagged Reference(s) Retained for Review:
                    </div>
                    {detail.flags.map((f: any, i: number) => (
                      <div key={i}>
                        • <span className="font-mono">{f.entity_type}</span> (
                        {f.reference_value}): {f.reason}
                      </div>
                    ))}
                  </div>
                )}

                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                    Item Lines ({detail.lines.length})
                  </h4>
                  <div className="border border-slate-200 rounded-md overflow-hidden">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                        <tr>
                          <th className="py-1.5 px-2.5">#</th>
                          <th className="py-1.5 px-2.5">Item / Dept</th>
                          <th className="py-1.5 px-2.5 text-right">Qty × Unit</th>
                          <th className="py-1.5 px-2.5 text-right">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200">
                        {detail.lines.map((ln: any) => (
                          <tr
                            key={ln.line_no}
                            className={
                              ln.status === "VOID"
                                ? "bg-rose-50/50 text-slate-400 line-through"
                                : ""
                            }
                          >
                            <td className="py-1.5 px-2.5 font-mono">{ln.line_no}</td>
                            <td className="py-1.5 px-2.5">
                              <div className="font-medium text-slate-900">
                                {ln.description}
                                {ln.status === "VOID" && (
                                  <span className="ml-1.5 no-underline inline-block px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px]">
                                    VOID
                                  </span>
                                )}
                              </div>
                              <div className="font-mono text-[11px] text-slate-500">
                                SKU: {ln.item_code || "OPEN"} ({ln.variant || "—"}) · Dept{" "}
                                {ln.dept_code} · Tax {ln.tax_group_code}
                              </div>
                            </td>
                            <td className="py-1.5 px-2.5 font-mono tabular-nums text-right">
                              {Number(ln.qty)} × ${ln.unit_price}
                            </td>
                            <td className="py-1.5 px-2.5 font-mono tabular-nums text-right font-medium">
                              ${ln.amount}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {detail.gift_card_events?.length > 0 && (
                  <div className="text-xs space-y-1">
                    <div className="font-semibold text-slate-700">Gift Card Activity</div>
                    {detail.gift_card_events.map((gc: any) => (
                      <div
                        key={gc.line_no}
                        className="flex justify-between font-mono bg-slate-50 p-2 rounded border border-slate-200"
                      >
                        <span>
                          Line {gc.line_no}: {gc.action} (Card *{gc.card_last4})
                        </span>
                        <span>${gc.amount}</span>
                      </div>
                    ))}
                  </div>
                )}

                {detail.cash_drops?.length > 0 && (
                  <div className="text-xs space-y-1">
                    <div className="font-semibold text-slate-700">Cash Drop</div>
                    {detail.cash_drops.map((cd: any, i: number) => (
                      <div
                        key={i}
                        className="flex justify-between font-mono bg-slate-50 p-2 rounded border border-slate-200"
                      >
                        <span>
                          Envelope #{cd.envelope} ({cd.status})
                        </span>
                        <span>${cd.amount}</span>
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-2 gap-4 pt-2 border-t border-slate-200 text-xs">
                  <div>
                    <div className="font-semibold text-slate-700 mb-1">Taxes & Tenders</div>
                    {detail.taxes.map((t: any) => (
                      <div key={t.tax_group_code} className="flex justify-between font-mono text-slate-600">
                        <span>
                          {t.tax_group_code} (on ${t.taxable_amount}):
                        </span>
                        <span>${t.tax_amount}</span>
                      </div>
                    ))}
                    {detail.tenders.map((tn: any, i: number) => (
                      <div key={i} className="flex justify-between font-mono text-slate-800 mt-1">
                        <span>
                          {tn.tender_type}
                          {tn.account_id ? ` (${tn.account_id})` : ""}
                          {tn.last4 ? ` (*${tn.last4})` : ""}:
                        </span>
                        <span>${tn.amount}</span>
                      </div>
                    ))}
                  </div>
                  <div className="space-y-1 font-mono text-right">
                    <div className="text-slate-600">Net Sales: ${detail.net_sales}</div>
                    <div className="text-slate-600">Tax Total: ${detail.tax_total}</div>
                    <div className="text-slate-600">
                      Gift Card Loads: ${detail.gift_card_loads}
                    </div>
                    <div className="text-sm font-semibold text-slate-900 pt-1 border-t border-slate-200">
                      Grand Total: ${detail.grand_total}
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
