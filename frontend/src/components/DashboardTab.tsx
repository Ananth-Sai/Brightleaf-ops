import React from "react";

interface DashboardTabProps {
  data: any;
  loading: boolean;
  onInspectTransaction: (storeId: string, seq: number) => void;
}

export const DashboardTab: React.FC<DashboardTabProps> = ({
  data,
  loading,
  onInspectTransaction,
}) => {
  if (loading && !data) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="h-24 bg-slate-200 rounded-lg" />
          ))}
        </div>
        <div className="h-64 bg-slate-200 rounded-lg" />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="bg-white border border-slate-200 rounded-lg p-8 text-center text-slate-500">
        No dashboard data available for this store and business date.
      </div>
    );
  }

  const { headlines, sales_by_hour, tenders, departments, watchlist } = data;
  const maxHourly = Math.max(
    ...sales_by_hour.map((h: any) => Math.abs(Number(h.sales)) || 0),
    10
  );
  const totalTenderAmt = tenders.reduce(
    (acc: number, t: any) => acc + Math.max(0, Number(t.amount)),
    0
  );

  const kpis = [
    { label: "Total Net Sales", value: `$${headlines.total_sales}`, sub: "Completed sales & refunds" },
    { label: "Counter Sales (R*)", value: `$${headlines.counter_sales}`, sub: "Staffed registers" },
    { label: "Self-Checkout (K*)", value: `$${headlines.self_checkout_sales}`, sub: "Unattended kiosks" },
    { label: "Transactions", value: String(headlines.transaction_count), sub: "Completed receipts" },
    { label: "Average Basket", value: `$${headlines.average_basket}`, sub: "Net sales per receipt" },
    { label: "Gift Card Loads", value: `$${headlines.gift_card_loads}`, sub: "Liability (non-sale)" },
  ];

  const badgeClass = (ev: string) => {
    switch (ev) {
      case "LINE_VOID":
        return "bg-amber-50 text-amber-800 border-amber-200";
      case "CANCELLED_TX":
        return "bg-rose-50 text-rose-800 border-rose-200";
      case "REFUND":
        return "bg-orange-50 text-orange-800 border-orange-200";
      case "NO_SALE":
        return "bg-slate-100 text-slate-800 border-slate-300";
      default:
        return "bg-teal-50 text-teal-800 border-teal-200";
    }
  };

  return (
    <div className="space-y-6">
      {/* Headline KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        {kpis.map((k) => (
          <div
            key={k.label}
            className="bg-white border border-slate-200 rounded-lg p-4 shadow-sm"
          >
            <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
              {k.label}
            </div>
            <div className="mt-1.5 text-2xl font-semibold font-mono tabular-nums text-slate-900">
              {k.value}
            </div>
            <div className="mt-1 text-xs text-slate-500">{k.sub}</div>
          </div>
        ))}
      </div>

      {/* Hourly Sales Chart + Tenders Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Net Sales by Hour (07:00–21:00)
              </h2>
              <p className="text-xs text-slate-500">
                Before-tax completed sales and refunds across all registers and kiosks
              </p>
            </div>
            <span className="text-xs font-mono text-slate-500">
              {data.store_id} · {data.business_date}
            </span>
          </div>

          <div className="h-56 flex items-end gap-2 pt-6 pb-2 border-b border-slate-200">
            {sales_by_hour.map((h: any) => {
              const val = Number(h.sales);
              const pct = Math.max(4, Math.round((Math.abs(val) / maxHourly) * 100));
              return (
                <div
                  key={h.hour}
                  className="flex-1 flex flex-col items-center justify-end h-full group relative"
                >
                  <div className="opacity-0 group-hover:opacity-100 transition-opacity absolute -top-6 bg-slate-900 text-white text-[11px] font-mono px-1.5 py-0.5 rounded whitespace-nowrap z-10 pointer-events-none">
                    ${h.sales_exact}
                  </div>
                  <div
                    style={{ height: `${pct}%` }}
                    className="w-full max-w-[32px] bg-teal-700 hover:bg-teal-600 rounded-t transition-all"
                  />
                </div>
              );
            })}
          </div>
          <div className="flex justify-between gap-2 pt-2 text-[11px] font-mono text-slate-500">
            {sales_by_hour.map((h: any) => (
              <div key={h.hour} className="flex-1 text-center truncate">
                {h.hour.slice(0, 2)}h
              </div>
            ))}
          </div>
        </div>

        {/* Tenders Breakdown */}
        <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm flex flex-col justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Tenders Received</h2>
            <p className="text-xs text-slate-500 mb-4">
              Includes net sales, tax, and gift card loads
            </p>
            <div className="space-y-3">
              {tenders.map((t: any) => {
                const amt = Number(t.amount);
                const share =
                  totalTenderAmt > 0
                    ? Math.round((Math.max(0, amt) / totalTenderAmt) * 100)
                    : 0;
                return (
                  <div key={t.tender_type} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-slate-800">
                        {t.tender_type}
                        <span className="ml-1.5 font-normal text-slate-500">
                          ({t.count} tx)
                        </span>
                      </span>
                      <span className="font-mono tabular-nums font-medium text-slate-900">
                        ${t.amount}
                      </span>
                    </div>
                    <div className="w-full h-2 bg-slate-100 rounded overflow-hidden">
                      <div
                        style={{ width: `${share}%` }}
                        className="h-full bg-teal-700 rounded"
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-200 flex items-center justify-between text-xs">
            <span className="font-medium text-slate-600">Total Tenders Collected</span>
            <span className="font-mono font-semibold text-slate-900">
              ${totalTenderAmt.toFixed(2)}
            </span>
          </div>
        </div>
      </div>

      {/* Department Sales + Live Watch List */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200">
            <h2 className="text-base font-semibold text-slate-900">
              Sales by Department
            </h2>
            <p className="text-xs text-slate-500">
              Active item lines across all departments (bottle deposit & bag fees included)
            </p>
          </div>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                <tr>
                  <th className="py-2.5 px-4 font-semibold">Dept</th>
                  <th className="py-2.5 px-4 font-semibold">Name</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Qty</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Net Sales</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {departments.map((d: any) => (
                  <tr key={d.dept_code} className="hover:bg-slate-50">
                    <td className="py-2 px-4 font-mono text-slate-600">{d.dept_code}</td>
                    <td className="py-2 px-4 font-medium text-slate-900">{d.name}</td>
                    <td className="py-2 px-4 font-mono tabular-nums text-right text-slate-600">
                      {Number(d.qty)}
                    </td>
                    <td className="py-2 px-4 font-mono tabular-nums text-right font-medium text-slate-900">
                      ${d.amount}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Watch List */}
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Live Exception & Event Watch List ({watchlist.length})
              </h2>
              <p className="text-xs text-slate-500">
                Voids, cancelled transactions, refunds, no-sales, and cash drops (newest first)
              </p>
            </div>
          </div>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                <tr>
                  <th className="py-2.5 px-3 font-semibold">Time</th>
                  <th className="py-2.5 px-3 font-semibold">Event</th>
                  <th className="py-2.5 px-3 font-semibold">Seq</th>
                  <th className="py-2.5 px-3 font-semibold">Register / Staff</th>
                  <th className="py-2.5 px-3 font-semibold">Details</th>
                  <th className="py-2.5 px-3 font-semibold text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {watchlist.map((w: any, idx: number) => (
                  <tr
                    key={`${w.seq}-${w.event_type}-${idx}`}
                    onClick={() => onInspectTransaction(data.store_id, w.seq)}
                    className="hover:bg-slate-50 cursor-pointer"
                  >
                    <td className="py-2 px-3 font-mono text-slate-600 whitespace-nowrap">
                      {w.time.slice(11, 19)}
                    </td>
                    <td className="py-2 px-3">
                      <span
                        className={`inline-block px-2 py-0.5 rounded border text-[11px] font-medium ${badgeClass(
                          w.event_type
                        )}`}
                      >
                        {w.label}
                      </span>
                    </td>
                    <td className="py-2 px-3 font-mono font-medium text-teal-700 underline">
                      #{w.seq}
                    </td>
                    <td className="py-2 px-3 text-slate-700 whitespace-nowrap">
                      <span className="font-mono font-semibold">{w.device_id}</span> ·{" "}
                      {w.staff_name}
                    </td>
                    <td className="py-2 px-3 text-slate-600">{w.details}</td>
                    <td className="py-2 px-3 font-mono tabular-nums text-right font-medium text-slate-900">
                      ${w.amount}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
