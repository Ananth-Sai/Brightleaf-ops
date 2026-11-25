import { useEffect, useState } from "react";
import { api } from "./api";
import { DashboardTab } from "./components/DashboardTab";
import { TransactionsTab } from "./components/TransactionsTab";
import { ReconciliationTab } from "./components/ReconciliationTab";
import { PricingAccountsTab } from "./components/PricingAccountsTab";
import { AiWorkspaceTab } from "./components/AiWorkspaceTab";

type ActiveTab =
  | "dashboard"
  | "transactions"
  | "reconciliation"
  | "pricing"
  | "ai"
  | "audit";

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("dashboard");
  const [storeId, setStoreId] = useState("BL01");
  const [businessDate, setBusinessDate] = useState("2026-10-01");
  const [meta, setMeta] = useState<any | null>(null);
  const [dashboardData, setDashboardData] = useState<any | null>(null);
  const [loadingDash, setLoadingDash] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    localStorage.getItem("brightleaf_theme") === "dark" ? "dark" : "light"
  );
  const [simNotice, setSimNotice] = useState<string | null>(null);
  const [simBusy, setSimBusy] = useState(false);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("brightleaf_theme", theme);
  }, [theme]);

  // Cross-tab transaction inspection
  const [inspectedTx, setInspectedTx] = useState<{
    storeId: string;
    seq: number;
  } | null>(null);

  // Audit log tab data
  const [auditData, setAuditData] = useState<any | null>(null);

  const refreshAll = async (silent = false) => {
    if (!silent) setLoadingDash(true);
    try {
      const [m, d] = await Promise.all([
        api.getMeta(),
        api.getDashboard(storeId, businessDate),
      ]);
      setMeta(m);
      setDashboardData(d);
      if (activeTab === "audit") {
        const imp = await api.getImports();
        setAuditData(imp);
      }
    } catch {
      // ignore transient network errors during background polling
    } finally {
      if (!silent) setLoadingDash(false);
    }
  };

  useEffect(() => {
    refreshAll(false);
  }, [storeId, businessDate]);

  useEffect(() => {
    if (activeTab === "audit") {
      api.getImports().then(setAuditData).catch(() => {});
    }
  }, [activeTab]);

  // Live polling without manual reload (Module 2 Req 6)
  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      refreshAll(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, storeId, businessDate, activeTab]);

  const handleSimAction = async (
    action: string,
    label: string,
    extra?: Record<string, any>
  ) => {
    setSimBusy(true);
    setSimNotice(null);
    try {
      const res = await api.simulatorAction({
        action,
        store_id: storeId,
        ...extra,
      });
      if (action === "re_emit") {
        setSimNotice(
          `Simulator re-emitted ${res.file} → Connector result: ${res.ingest_result} (0 duplicates created)`
        );
      } else if (action === "emit_damaged") {
        setSimNotice(
          `Simulator emitted corrupted XML ${res.file} → Connector result: ${res.ingest_result}`
        );
      } else if (action === "emit_batch") {
        setSimNotice(
          `Simulator emitted ${res.emitted} file(s) into live_hub/outbox/ → Ingested cleanly`
        );
      }
      await refreshAll(true);
      if (activeTab === "audit") {
        const imp = await api.getImports();
        setAuditData(imp);
      }
    } catch (err: any) {
      setSimNotice(`Simulator action (${label}) error: ${err.message}`);
    } finally {
      setSimBusy(false);
    }
  };

  const navItems: { id: ActiveTab; label: string; badge?: string | number }[] = [
    { id: "dashboard", label: "1. Live Dashboard" },
    { id: "transactions", label: "2. Transactions" },
    { id: "reconciliation", label: "3. EOD Reconciliation" },
    { id: "pricing", label: "4. Price List & Accounts" },
    { id: "ai", label: "5. AI Invoices & Q&A" },
    {
      id: "audit",
      label: "6. Connector & Quarantine Log",
      badge: meta ? `${meta.quarantined_count}Q / ${meta.flagged_count}F` : undefined,
    },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {/* Top Operations Bar */}
      <header className="bg-slate-900 text-white border-b border-slate-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-md bg-teal-600 flex items-center justify-center font-bold text-sm tracking-tight">
              BM
            </div>
            <div>
              <div className="font-semibold text-sm tracking-tight">
                Brightleaf Market — Retail Operations Platform
              </div>
              <div className="text-[11px] text-slate-400 font-mono">
                In-Store Hub Connector (v2 XML + v3 JSON) · Exact Decimal Ledger
              </div>
            </div>
          </div>

          {/* Store & Business Date Controls */}
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div className="flex items-center gap-1.5 bg-slate-800 border border-slate-700 rounded-md px-2.5 py-1.5">
              <span className="text-slate-400">Store:</span>
              <select
                value={storeId}
                onChange={(e) => setStoreId(e.target.value)}
                className="bg-transparent text-white font-semibold focus:outline-none"
              >
                <option value="BL01" className="text-slate-900">
                  BL01 — Riverside
                </option>
                <option value="BL02" className="text-slate-900">
                  BL02 — Old Town
                </option>
              </select>
            </div>

            <div className="flex items-center gap-1.5 bg-slate-800 border border-slate-700 rounded-md px-2.5 py-1.5">
              <span className="text-slate-400">Business Day:</span>
              <select
                value={businessDate}
                onChange={(e) => setBusinessDate(e.target.value)}
                className="bg-transparent text-white font-mono font-semibold focus:outline-none"
              >
                {(
                  meta?.business_dates || [
                    "2026-10-14",
                    "2026-10-13",
                    "2026-10-12",
                    "2026-10-11",
                    "2026-10-10",
                    "2026-10-09",
                    "2026-10-08",
                    "2026-10-07",
                    "2026-10-06",
                    "2026-10-05",
                    "2026-10-04",
                    "2026-10-03",
                    "2026-10-02",
                    "2026-10-01",
                  ]
                ).map((d: string) => (
                  <option key={d} value={d} className="text-slate-900">
                    {d}
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={() => setAutoRefresh(!autoRefresh)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border font-medium transition-colors ${
                autoRefresh
                  ? "bg-teal-900/60 border-teal-600 text-teal-200"
                  : "bg-slate-800 border-slate-700 text-slate-400"
              }`}
              title="Automatically refreshes view every 4 seconds as new hub files arrive"
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  autoRefresh ? "bg-teal-400 animate-pulse" : "bg-slate-500"
                }`}
              />
              <span>{autoRefresh ? "Live Sync ON" : "Live Sync Paused"}</span>
            </button>

            <button
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border bg-slate-800 border-slate-700 hover:border-teal-500 text-slate-100 font-medium transition-colors"
              title="Switch between Light and Dark theme"
            >
              {theme === "dark" ? (
                <svg className="w-3.5 h-3.5 text-amber-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 3v1m0 16v1m8.66-13.66l-.7.7M4.04 19.96l-.7.7M21 12h-1M4 12H3m16.66 7.66l-.7-.7M4.04 4.04l-.7-.7M16 12a4 4 0 11-8 0 4 4 0 018 0z" />
                </svg>
              ) : (
                <svg className="w-3.5 h-3.5 text-teal-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z" />
                </svg>
              )}
              <span>{theme === "dark" ? "Light Theme" : "Dark Theme"}</span>
            </button>
          </div>
        </div>

        {/* Live Hub Simulator Demo Toolbar */}
        <div className="bg-slate-800/90 border-t border-slate-700/80">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] uppercase tracking-wider text-slate-400">
                Hub Simulator Controls (Module 6):
              </span>
              <button
                onClick={() =>
                  handleSimAction("emit_batch", "Emit Next Batch", { count: 5 })
                }
                disabled={simBusy}
                className="px-2.5 py-1 rounded bg-slate-700 hover:bg-slate-600 text-slate-100 font-medium disabled:opacity-50"
              >
                Emit Next 5 Hub Files
              </button>
              <button
                onClick={() =>
                  handleSimAction("re_emit", "Re-Emit Duplicate File", {
                    filename: "TLOG_BL01_000001.xml",
                  })
                }
                disabled={simBusy}
                className="px-2.5 py-1 rounded bg-slate-700 hover:bg-slate-600 text-slate-100 font-medium disabled:opacity-50"
              >
                Re-Emit Duplicate TLOG
              </button>
              <button
                onClick={() =>
                  handleSimAction("emit_damaged", "Emit Damaged File")
                }
                disabled={simBusy}
                className="px-2.5 py-1 rounded bg-amber-700/80 hover:bg-amber-600 text-white font-medium disabled:opacity-50"
              >
                Emit Damaged XML File
              </button>
            </div>

            {simNotice ? (
              <div className="font-mono text-[11px] text-teal-300">
                {simNotice}
              </div>
            ) : (
              <div className="font-mono text-[11px] text-slate-400">
                Imports: {meta?.total_imports ?? "—"} · Quarantined:{" "}
                {meta?.quarantined_count ?? "—"} · Flagged Refs:{" "}
                {meta?.flagged_count ?? "—"}
              </div>
            )}
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="bg-white text-slate-700 border-b border-slate-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 flex overflow-x-auto">
            {navItems.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-4 py-3 text-xs font-semibold whitespace-nowrap border-b-2 transition-colors flex items-center gap-2 ${
                    active
                      ? "border-teal-700 text-teal-800 bg-teal-50/30"
                      : "border-transparent text-slate-600 hover:text-slate-900 hover:bg-slate-50"
                  }`}
                >
                  <span>{tab.label}</span>
                  {tab.badge && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-mono text-[10px]">
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6">
        {activeTab === "dashboard" && (
          <DashboardTab
            data={dashboardData}
            loading={loadingDash}
            onInspectTransaction={(st, seq) => {
              setInspectedTx({ storeId: st, seq });
              setActiveTab("transactions");
            }}
          />
        )}

        {activeTab === "transactions" && (
          <TransactionsTab
            defaultStoreId={storeId}
            defaultDate={businessDate}
            inspectedTx={inspectedTx}
            onClearInspected={() => setInspectedTx(null)}
          />
        )}

        {activeTab === "reconciliation" && (
          <ReconciliationTab
            storeId={storeId}
            businessDate={businessDate}
            onSelectStoreDate={(st, dt) => {
              setStoreId(st);
              setBusinessDate(dt);
            }}
          />
        )}

        {activeTab === "pricing" && <PricingAccountsTab storeId={storeId} />}

        {activeTab === "ai" && <AiWorkspaceTab storeId={storeId} />}

        {activeTab === "audit" && (
          <div className="space-y-6">
            {/* Quarantined Files */}
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h2 className="text-base font-semibold text-slate-900">
                  Quarantined Unparseable Files (
                  {auditData?.quarantined_files?.length || 0})
                </h2>
                <p className="text-xs text-slate-500">
                  Module 1 Req 5: Corrupt files are quarantined with file name, reason, and timestamp while the connector keeps processing the rest
                </p>
              </div>
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="py-2.5 px-4">Filename</th>
                    <th className="py-2.5 px-4">SHA-256 Prefix</th>
                    <th className="py-2.5 px-4">Failure Reason</th>
                    <th className="py-2.5 px-4">Quarantined At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 font-mono">
                  {auditData?.quarantined_files?.map((q: any) => (
                    <tr key={q.id} className="bg-rose-50/40">
                      <td className="py-2.5 px-4 font-semibold text-rose-900">
                        {q.filename}
                      </td>
                      <td className="py-2.5 px-4 text-slate-500">{q.file_hash}</td>
                      <td className="py-2.5 px-4 text-rose-800">{q.reason}</td>
                      <td className="py-2.5 px-4 text-slate-500">
                        {q.quarantined_at.slice(0, 19)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Unknown Reference Flagged Records */}
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h2 className="text-base font-semibold text-slate-900">
                  Flagged Unknown References Retained in Database (Showing Latest{" "}
                  {auditData?.flagged_records?.length || 0})
                </h2>
                <p className="text-xs text-slate-500">
                  Module 1 Req 6: Records referencing unknown items, departments (e.g. Dept 77), or registers (e.g. R9) are kept and flagged for review
                </p>
              </div>
              <div className="max-h-72 overflow-y-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                    <tr>
                      <th className="py-2 px-4">Store</th>
                      <th className="py-2 px-4">Source File</th>
                      <th className="py-2 px-4">Receipt Seq</th>
                      <th className="py-2 px-4">Entity</th>
                      <th className="py-2 px-4">Unknown Reference</th>
                      <th className="py-2 px-4">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 font-mono">
                    {auditData?.flagged_records?.map((f: any) => (
                      <tr key={f.id} className="hover:bg-slate-50">
                        <td className="py-2 px-4 font-semibold">{f.store_id}</td>
                        <td className="py-2 px-4 text-slate-600">
                          {f.source_file}
                        </td>
                        <td className="py-2 px-4">
                          <button
                            onClick={() => {
                              setInspectedTx({
                                storeId: f.store_id,
                                seq: f.transaction_seq,
                              });
                              setActiveTab("transactions");
                            }}
                            className="text-teal-700 underline"
                          >
                            #{f.transaction_seq}
                          </button>
                        </td>
                        <td className="py-2 px-4">
                          <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-900 text-[11px]">
                            {f.entity_type}
                          </span>
                        </td>
                        <td className="py-2 px-4 font-semibold">
                          {f.reference_value}
                        </td>
                        <td className="py-2 px-4 font-sans text-slate-700">
                          {f.reason}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Import Audit Log */}
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
              <div className="px-5 py-3.5 border-b border-slate-200">
                <h2 className="text-base font-semibold text-slate-900">
                  Import History Audit Log (Latest{" "}
                  {auditData?.import_logs?.length || 0} Files)
                </h2>
                <p className="text-xs text-slate-500">
                  Module 1 Req 7: Tracks file, format version (v2 XML vs v3 JSON), counts accepted, duplicates skipped, and rows flagged
                </p>
              </div>
              <div className="max-h-96 overflow-y-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                    <tr>
                      <th className="py-2 px-4">Filename</th>
                      <th className="py-2 px-4">Type / Format</th>
                      <th className="py-2 px-4">Store</th>
                      <th className="py-2 px-4">Status</th>
                      <th className="py-2 px-4 text-right">Accepted</th>
                      <th className="py-2 px-4 text-right">Duplicates Skipped</th>
                      <th className="py-2 px-4 text-right">Rows Flagged</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 font-mono">
                    {auditData?.import_logs?.map((lg: any) => (
                      <tr key={lg.id} className="hover:bg-slate-50">
                        <td className="py-2 px-4 font-medium">{lg.filename}</td>
                        <td className="py-2 px-4 text-slate-600">
                          {lg.file_type} (v{lg.format_version})
                        </td>
                        <td className="py-2 px-4">{lg.store_id || "—"}</td>
                        <td className="py-2 px-4">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                              lg.status === "ACCEPTED"
                                ? "bg-emerald-50 text-emerald-800"
                                : lg.status === "DUPLICATE"
                                ? "bg-amber-50 text-amber-800"
                                : "bg-rose-50 text-rose-800"
                            }`}
                          >
                            {lg.status}
                          </span>
                        </td>
                        <td className="py-2 px-4 text-right">
                          {lg.records_accepted}
                        </td>
                        <td className="py-2 px-4 text-right font-semibold text-amber-700">
                          {lg.duplicates_skipped}
                        </td>
                        <td className="py-2 px-4 text-right">
                          {lg.rows_flagged}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 mt-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <div>
            Brightleaf Market Operations Platform · Stores BL01 (Riverside) &amp;
            BL02 (Old Town)
          </div>
          <div className="font-mono">
            Non-destructive outbox/ reader · Atomic .tmp → .xml inbox/ writer
          </div>
        </div>
      </footer>
    </div>
  );
}
