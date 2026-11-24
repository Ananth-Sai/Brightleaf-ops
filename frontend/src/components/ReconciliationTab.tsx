import React, { useEffect, useState } from "react";
import { api } from "../api";

interface ReconciliationTabProps {
  storeId: string;
  businessDate: string;
  onSelectStoreDate: (storeId: string, date: string) => void;
}

export const ReconciliationTab: React.FC<ReconciliationTabProps> = ({
  storeId,
  businessDate,
  onSelectStoreDate,
}) => {
  const [overview, setOverview] = useState<any[]>([]);
  const [detail, setDetail] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.getReconciliationOverview().then(setOverview).catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    api
      .getReconciliationDetail(storeId, businessDate)
      .then(setDetail)
      .finally(() => setLoading(false));
  }, [storeId, businessDate]);

  const statusPill = (status: string) => {
    if (status === "Matched") {
      return "bg-emerald-50 text-emerald-800 border-emerald-200";
    }
    if (status === "Review required") {
      return "bg-amber-50 text-amber-800 border-amber-200";
    }
    return "bg-rose-50 text-rose-800 border-rose-200";
  };

  const discrepancies = overview.filter((o) => o.overall_status !== "Matched");

  return (
    <div className="space-y-6">
      {/* Discrepancy Quick-Jump Cards across the 14 Business Days */}
      <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              14-Day Reconciliation Audit Overview ({discrepancies.length} Discrepancies Detected)
            </h2>
            <p className="text-xs text-slate-500">
              Click any flagged store-day below to inspect the exact root cause and line-level math
            </p>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="px-2 py-0.5 rounded border bg-emerald-50 text-emerald-800 border-emerald-200">
              Matched
            </span>
            <span className="px-2 py-0.5 rounded border bg-rose-50 text-rose-800 border-rose-200">
              Mismatch
            </span>
            <span className="px-2 py-0.5 rounded border bg-amber-50 text-amber-800 border-amber-200">
              Review required
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {discrepancies.map((d) => {
            const active =
              d.store_id === storeId && d.business_date === businessDate;
            return (
              <button
                key={`${d.store_id}-${d.business_date}`}
                onClick={() => onSelectStoreDate(d.store_id, d.business_date)}
                className={`text-left p-3 rounded-lg border transition-colors ${
                  active
                    ? "border-teal-700 bg-teal-50/40 ring-1 ring-teal-700"
                    : "border-slate-200 hover:border-slate-300 bg-slate-50/50"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-xs text-slate-900">
                    {d.store_id} · {d.business_date}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                      d.overall_status
                    )}`}
                  >
                    {d.overall_status}
                  </span>
                </div>
                <p className="text-xs text-slate-600 mt-1.5 line-clamp-2">
                  {d.explanations[0] || "Click to inspect difference"}
                </p>
              </button>
            );
          })}
        </div>
      </div>

      {loading || !detail ? (
        <div className="bg-white border border-slate-200 rounded-lg p-8 text-center text-xs text-slate-500">
          Recomputing exact Decimal totals from raw transaction logs...
        </div>
      ) : (
        <>
          {/* Root-Cause Explanation Banner */}
          <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <h3 className="text-lg font-semibold text-slate-900 font-mono">
                  {detail.store_id} · {detail.business_date}
                </h3>
                <span
                  className={`px-2.5 py-0.5 rounded border text-xs font-semibold ${statusPill(
                    detail.overall_status
                  )}`}
                >
                  {detail.overall_status}
                </span>
              </div>
              <div className="text-xs font-mono text-slate-600">
                Transactions: Computed {detail.tx_count_computed} vs Hub EOD{" "}
                {detail.tx_count_reported} · Hub Internal Consistency:{" "}
                <span
                  className={
                    detail.internal_consistent
                      ? "text-emerald-700 font-semibold"
                      : "text-rose-700 font-semibold"
                  }
                >
                  {detail.internal_consistent ? "PASS" : "FAIL"}
                </span>
              </div>
            </div>

            {detail.explanations.length > 0 ? (
              <div className="bg-amber-50/80 border border-amber-200 rounded-md p-3.5 text-xs text-slate-800 space-y-1.5">
                <div className="font-semibold text-amber-900">
                  Root-Cause Diagnosis:
                </div>
                {detail.explanations.map((ex: string, i: number) => (
                  <div key={i} className="leading-relaxed">
                    • {ex}
                  </div>
                ))}
              </div>
            ) : (
              <div className="bg-emerald-50/70 border border-emerald-200 rounded-md p-3 text-xs text-emerald-900">
                All computed transaction totals, department sums, tenders, taxes, and shift cash counts match the hub summary to the exact cent.
              </div>
            )}
          </div>

          {/* Top Summary Totals + Shift Expected vs Counted Cash */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h3 className="text-sm font-semibold text-slate-900">
                  Headline Totals (Computed vs. Hub EOD)
                </h3>
              </div>
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="py-2.5 px-4">Metric</th>
                    <th className="py-2.5 px-4 text-right">Computed (TLOG)</th>
                    <th className="py-2.5 px-4 text-right">Reported (EOD)</th>
                    <th className="py-2.5 px-4 text-right">Difference</th>
                    <th className="py-2.5 px-4 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {detail.summary_lines.map((ln: any) => (
                    <tr key={ln.label}>
                      <td className="py-2.5 px-4 font-medium text-slate-900">
                        <div>{ln.label}</div>
                        {ln.note && (
                          <div className="text-[11px] text-rose-700 font-normal">
                            {ln.note}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-4 font-mono tabular-nums text-right">
                        ${ln.computed}
                      </td>
                      <td className="py-2.5 px-4 font-mono tabular-nums text-right">
                        ${ln.reported}
                      </td>
                      <td className="py-2.5 px-4 font-mono tabular-nums text-right font-semibold">
                        ${ln.difference}
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        <span
                          className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                            ln.status
                          )}`}
                        >
                          {ln.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Shift Drawer Cash Reconciliation */}
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h3 className="text-sm font-semibold text-slate-900">
                  Shift Cash Drawer Audit (Expected vs. Counted Cash)
                </h3>
                <p className="text-[11px] text-slate-500">
                  Expected Cash = Opening Float + Cash Sales − Cash Refunds − Completed Cash Drops
                </p>
              </div>
              <div className="p-4 space-y-3">
                {detail.shift_cash.map((sh: any) => (
                  <div
                    key={sh.shift_no}
                    className="border border-slate-200 rounded-md p-3.5 text-xs space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        Shift {sh.shift_no} ({sh.shift_no === 1 ? "07:00–14:00" : "14:00–21:00"})
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                          sh.status
                        )}`}
                      >
                        {sh.status} (Diff: ${sh.difference})
                      </span>
                    </div>
                    <div className="grid grid-cols-3 md:grid-cols-6 gap-2 font-mono bg-slate-50 p-2.5 rounded border border-slate-200">
                      <div>
                        <div className="text-[10px] text-slate-500">Float</div>
                        <div>${sh.opening_float}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">+ Cash In</div>
                        <div>${sh.cash_sales}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">− Refunds</div>
                        <div>${sh.cash_refunds}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500">− Drops</div>
                        <div>${sh.cash_drops}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500 font-semibold">
                          = Expected
                        </div>
                        <div className="font-semibold text-slate-900">
                          ${sh.expected_cash}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-slate-500 font-semibold">
                          Hub Counted
                        </div>
                        <div className="font-semibold text-teal-800">
                          ${sh.counted_cash}
                        </div>
                      </div>
                    </div>
                    <div className="text-[11px] text-slate-600">{sh.note}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Departments + Tenders & Taxes Breakdown */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h3 className="text-sm font-semibold text-slate-900">
                  Department Reconciliation
                </h3>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2 px-4">Department</th>
                      <th className="py-2 px-4 text-right">Computed</th>
                      <th className="py-2 px-4 text-right">Reported</th>
                      <th className="py-2 px-4 text-right">Diff</th>
                      <th className="py-2 px-4 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {detail.department_lines.map((ln: any) => (
                      <tr key={ln.label}>
                        <td className="py-2 px-4 font-medium text-slate-900">
                          <div>{ln.label}</div>
                          {ln.note && (
                            <div className="text-[11px] text-rose-700 font-normal">
                              {ln.note}
                            </div>
                          )}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.computed}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.reported}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right font-medium">
                          ${ln.difference}
                        </td>
                        <td className="py-2 px-4 text-right">
                          <span
                            className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                              ln.status
                            )}`}
                          >
                            {ln.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="lg:col-span-5 space-y-6">
              <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-200">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Tender Reconciliation
                  </h3>
                </div>
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2 px-4">Tender</th>
                      <th className="py-2 px-4 text-right">Computed</th>
                      <th className="py-2 px-4 text-right">Reported</th>
                      <th className="py-2 px-4 text-right">Diff</th>
                      <th className="py-2 px-4 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {detail.tender_lines.map((ln: any) => (
                      <tr key={ln.label}>
                        <td className="py-2 px-4 font-medium">{ln.label}</td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.computed}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.reported}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.difference}
                        </td>
                        <td className="py-2 px-4 text-right">
                          <span
                            className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                              ln.status
                            )}`}
                          >
                            {ln.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-200">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Tax Group Reconciliation
                  </h3>
                </div>
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2 px-4">Tax Group</th>
                      <th className="py-2 px-4 text-right">Computed</th>
                      <th className="py-2 px-4 text-right">Reported</th>
                      <th className="py-2 px-4 text-right">Diff</th>
                      <th className="py-2 px-4 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {detail.tax_lines.map((ln: any) => (
                      <tr key={ln.label}>
                        <td className="py-2 px-4 font-medium">{ln.label}</td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.computed}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.reported}
                        </td>
                        <td className="py-2 px-4 font-mono tabular-nums text-right">
                          ${ln.difference}
                        </td>
                        <td className="py-2 px-4 text-right">
                          <span
                            className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusPill(
                              ln.status
                            )}`}
                          >
                            {ln.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
