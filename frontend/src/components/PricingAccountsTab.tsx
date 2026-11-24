import React, { useEffect, useState } from "react";
import { api } from "../api";

interface PricingAccountsTabProps {
  storeId: string;
}

export const PricingAccountsTab: React.FC<PricingAccountsTabProps> = ({
  storeId,
}) => {
  const [subTab, setSubTab] = useState<"catalog" | "changes" | "accounts">("catalog");
  const [catalog, setCatalog] = useState<any | null>(null);
  const [deptFilter, setDeptFilter] = useState("");
  const [taxFilter, setTaxFilter] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [loading, setLoading] = useState(false);

  // Bulk preview state
  const [bulkDept, setBulkDept] = useState("20");
  const [bulkPct, setBulkPct] = useState("5.0");
  const [bulkEndDigit, setBulkEndDigit] = useState("9");
  const [bulkPreviews, setBulkPreviews] = useState<any[]>([]);
  const [includeDeliberateRejectDemo, setIncludeDeliberateRejectDemo] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  // Single item edit state
  const [editingItem, setEditingItem] = useState<any | null>(null);
  const [editPrice, setEditPrice] = useState("");
  const [editVariant, setEditVariant] = useState("000");
  const [editDesc, setEditDesc] = useState("");

  // Change history & Business accounts
  const [batches, setBatches] = useState<any[]>([]);
  const [fixingItem, setFixingItem] = useState<{
    batchStoreId: string;
    item: any;
    newPrice: string;
    variant: string;
    description: string;
  } | null>(null);
  const [accounts, setAccounts] = useState<any[]>([]);

  const loadCatalog = async () => {
    setLoading(true);
    try {
      const res = await api.getCatalog({
        store_id: storeId,
        dept_code: deptFilter,
        tax_group: taxFilter,
        search_q: searchQ,
      });
      setCatalog(res);
    } finally {
      setLoading(false);
    }
  };

  const loadBatches = async () => {
    const res = await api.getPriceChanges();
    setBatches(res);
  };

  const loadAccounts = async () => {
    const res = await api.getBusinessAccounts("2026-10");
    setAccounts(res);
  };

  useEffect(() => {
    loadCatalog();
    loadBatches();
    loadAccounts();
  }, [storeId, deptFilter, taxFilter]);

  const handlePreviewBulk = async () => {
    const res = await api.previewBulkPrices({
      store_id: storeId,
      dept_code: bulkDept || null,
      percent_change: bulkPct,
      round_end_digit: bulkEndDigit === "" ? null : Number(bulkEndDigit),
    });
    setBulkPreviews(res);
  };

  const handleSendBulkToHub = async () => {
    if (bulkPreviews.length === 0) return;
    setSubmitting(true);
    setBannerMsg(null);
    try {
      const payloadItems = bulkPreviews.map((p, idx) => ({
        action: "update",
        item_code: p.item_code,
        // If user checked deliberate rejection demo, omit variant on item #1 to trigger E312!
        variant: includeDeliberateRejectDemo && idx === 0 ? "" : p.variant,
        old_price: p.old_price,
        new_price: p.new_price,
      }));
      const batch = await api.submitPriceChanges({
        store_id: storeId,
        items: payloadItems,
        auto_process_simulator: true,
      });
      setBannerMsg(
        `Sent ChangeFile ${batch.change_id} (${payloadItems.length} items) to inbox/ → Hub replied: ${batch.status}`
      );
      setBulkPreviews([]);
      await loadCatalog();
      await loadBatches();
      setSubTab("changes");
    } catch (err: any) {
      setBannerMsg(`Error: ${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendSingleEdit = async () => {
    if (!editingItem) return;
    setSubmitting(true);
    setBannerMsg(null);
    try {
      const batch = await api.submitPriceChanges({
        store_id: storeId,
        items: [
          {
            action: "update",
            item_code: editingItem.item_code,
            variant: editVariant,
            description: editDesc !== editingItem.description ? editDesc : undefined,
            old_price: editingItem.price,
            new_price: editPrice,
          },
        ],
        auto_process_simulator: true,
      });
      setBannerMsg(
        `Sent single-item ChangeFile ${batch.change_id} to inbox/ → Hub replied: ${batch.status}`
      );
      setEditingItem(null);
      await loadCatalog();
      await loadBatches();
      setSubTab("changes");
    } catch (err: any) {
      setBannerMsg(`Error: ${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendFixedItem = async () => {
    if (!fixingItem) return;
    setSubmitting(true);
    setBannerMsg(null);
    try {
      const batch = await api.submitPriceChanges({
        store_id: fixingItem.batchStoreId,
        items: [
          {
            action: fixingItem.item.action || "update",
            item_code: fixingItem.item.item_code,
            variant: fixingItem.variant,
            description: fixingItem.description || undefined,
            old_price: fixingItem.item.old_price,
            new_price: fixingItem.newPrice,
          },
        ],
        auto_process_simulator: true,
      });
      setBannerMsg(
        `Re-sent corrected item ${fixingItem.item.item_code} in ${batch.change_id} → Hub status: ${batch.status}`
      );
      setFixingItem(null);
      await loadCatalog();
      await loadBatches();
    } catch (err: any) {
      setBannerMsg(`Error: ${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const statusBadge = (st: string) => {
    if (st === "APPLIED") return "bg-emerald-50 text-emerald-800 border-emerald-200";
    if (st === "PARTIAL" || st === "PENDING")
      return "bg-amber-50 text-amber-800 border-amber-200";
    return "bg-rose-50 text-rose-800 border-rose-200";
  };

  return (
    <div className="space-y-6">
      {/* Sub-navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-lg p-3 shadow-sm">
        <div className="flex items-center gap-2 text-xs">
          <button
            onClick={() => setSubTab("catalog")}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              subTab === "catalog"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Price List & Bulk Editor ({catalog?.items?.length || 0} items)
          </button>
          <button
            onClick={() => setSubTab("changes")}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              subTab === "changes"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Hub Change Files & ACK/REJ ({batches.length})
          </button>
          <button
            onClick={() => setSubTab("accounts")}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              subTab === "accounts"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            Business Accounts & Statements ({accounts.length})
          </button>
        </div>

        {bannerMsg && (
          <div className="text-xs font-medium px-3 py-1.5 rounded bg-teal-50 text-teal-900 border border-teal-200">
            {bannerMsg}
          </div>
        )}
      </div>

      {subTab === "catalog" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left: Price List Table */}
          <div className="lg:col-span-8 bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
            <div className="p-4 border-b border-slate-200 flex flex-wrap items-end gap-3 text-xs">
              <div>
                <label className="block font-medium text-slate-600 mb-1">
                  Department
                </label>
                <select
                  value={deptFilter}
                  onChange={(e) => setDeptFilter(e.target.value)}
                  className="border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
                >
                  <option value="">All Departments</option>
                  {catalog?.departments?.map((d: any) => (
                    <option key={d.code} value={d.code}>
                      {d.code} — {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-medium text-slate-600 mb-1">
                  Tax Group
                </label>
                <select
                  value={taxFilter}
                  onChange={(e) => setTaxFilter(e.target.value)}
                  className="border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
                >
                  <option value="">All Tax Groups</option>
                  <option value="T0">T0 (0% Exempt)</option>
                  <option value="T1">T1 (8.00% General)</option>
                  <option value="T2">T2 (9.50% Prepared)</option>
                </select>
              </div>
              <div className="flex-1 min-w-[160px]">
                <label className="block font-medium text-slate-600 mb-1">
                  Search SKU or Description
                </label>
                <input
                  type="text"
                  placeholder="e.g. Coffee or 200000001025"
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && loadCatalog()}
                  className="w-full border border-slate-300 rounded-md px-2.5 py-1.5"
                />
              </div>
              <button
                onClick={loadCatalog}
                disabled={loading}
                className="px-3 py-1.5 rounded-md bg-slate-900 hover:bg-slate-800 text-white font-medium"
              >
                Filter
              </button>
            </div>

            <div className="overflow-x-auto max-h-[540px]">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                  <tr>
                    <th className="py-2.5 px-3">Item Code</th>
                    <th className="py-2.5 px-3">Var</th>
                    <th className="py-2.5 px-3">Description</th>
                    <th className="py-2.5 px-3">Department</th>
                    <th className="py-2.5 px-3">Tax / Age</th>
                    <th className="py-2.5 px-3 text-right">Price</th>
                    <th className="py-2.5 px-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {catalog?.items?.map((it: any) => (
                    <tr key={`${it.item_code}-${it.variant}`} className="hover:bg-slate-50">
                      <td className="py-2 px-3 font-mono text-slate-700">
                        {it.item_code}
                      </td>
                      <td className="py-2 px-3 font-mono text-slate-500">
                        {it.variant}
                      </td>
                      <td className="py-2 px-3 font-medium text-slate-900">
                        {it.description}
                        {!it.active && (
                          <span className="ml-1.5 px-1.5 py-0.5 rounded bg-slate-200 text-slate-700 text-[10px]">
                            INACTIVE
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-3 text-slate-600">
                        {it.dept_code} · {it.dept_name}
                      </td>
                      <td className="py-2 px-3 font-mono text-slate-600">
                        {it.tax_group_code}
                        {it.min_age > 0 ? ` (${it.min_age}+)` : ""}
                      </td>
                      <td className="py-2 px-3 font-mono tabular-nums text-right font-semibold text-slate-900">
                        ${it.price}
                      </td>
                      <td className="py-2 px-3 text-right">
                        <button
                          onClick={() => {
                            setEditingItem(it);
                            setEditPrice(it.price);
                            setEditVariant(it.variant);
                            setEditDesc(it.description);
                          }}
                          className="px-2.5 py-1 rounded border border-slate-300 hover:border-teal-700 text-slate-700 hover:text-teal-800 font-medium"
                        >
                          Edit
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right: Bulk Price Change + Single Item Editor */}
          <div className="lg:col-span-4 space-y-6">
            {editingItem && (
              <div className="bg-white border-2 border-teal-700 rounded-lg p-5 shadow-sm space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Edit Item ({editingItem.item_code})
                  </h3>
                  <button
                    onClick={() => setEditingItem(null)}
                    className="text-slate-500 hover:text-slate-800"
                  >
                    Cancel
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-medium text-slate-600 mb-1">
                      Variant (leave blank to test E312 reject)
                    </label>
                    <input
                      type="text"
                      value={editVariant}
                      onChange={(e) => setEditVariant(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2.5 py-1.5 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 mb-1">
                      New Price (Old: ${editingItem.price})
                    </label>
                    <input
                      type="text"
                      value={editPrice}
                      onChange={(e) => setEditPrice(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2.5 py-1.5 font-mono"
                    />
                  </div>
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">
                    Description (max 24 chars per Rule E315)
                  </label>
                  <input
                    type="text"
                    value={editDesc}
                    onChange={(e) => setEditDesc(e.target.value)}
                    className="w-full border border-slate-300 rounded px-2.5 py-1.5"
                  />
                </div>
                <button
                  onClick={handleSendSingleEdit}
                  disabled={submitting}
                  className="w-full py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-semibold disabled:opacity-50"
                >
                  {submitting
                    ? "Writing .tmp → .xml to inbox/..."
                    : `Send ChangeFile to ${storeId} inbox/`}
                </button>
              </div>
            )}

            {/* Bulk Price Editor */}
            <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-4 text-xs">
              <div>
                <h3 className="text-base font-semibold text-slate-900">
                  Bulk Department Price Change
                </h3>
                <p className="text-slate-500 mt-0.5">
                  Preview old and new prices before writing the ChangeFile XML to{" "}
                  <code className="font-mono">inbox/</code>
                </p>
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div className="col-span-3">
                  <label className="block font-medium text-slate-600 mb-1">
                    Target Department
                  </label>
                  <select
                    value={bulkDept}
                    onChange={(e) => setBulkDept(e.target.value)}
                    className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
                  >
                    {catalog?.departments?.map((d: any) => (
                      <option key={d.code} value={d.code}>
                        Dept {d.code} — {d.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="col-span-2">
                  <label className="block font-medium text-slate-600 mb-1">
                    Change % (e.g. 5.0 or -5.0)
                  </label>
                  <input
                    type="number"
                    step="0.5"
                    value={bulkPct}
                    onChange={(e) => setBulkPct(e.target.value)}
                    className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">
                    End Cent
                  </label>
                  <select
                    value={bulkEndDigit}
                    onChange={(e) => setBulkEndDigit(e.target.value)}
                    className="w-full border border-slate-300 rounded-md px-2.5 py-1.5 bg-white font-mono"
                  >
                    <option value="9">.x9</option>
                    <option value="5">.x5</option>
                    <option value="">Exact</option>
                  </select>
                </div>
              </div>

              <button
                onClick={handlePreviewBulk}
                className="w-full py-2 rounded-md bg-slate-900 hover:bg-slate-800 text-white font-medium"
              >
                Preview Old vs. New Prices
              </button>

              {bulkPreviews.length > 0 && (
                <div className="space-y-3 pt-2 border-t border-slate-200">
                  <div className="flex items-center justify-between font-semibold text-slate-800">
                    <span>Preview ({bulkPreviews.length} items)</span>
                  </div>
                  <div className="max-h-56 overflow-y-auto border border-slate-200 rounded">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="bg-slate-50 border-b border-slate-200 sticky top-0">
                        <tr>
                          <th className="py-1.5 px-2">Item</th>
                          <th className="py-1.5 px-2 text-right">Old</th>
                          <th className="py-1.5 px-2 text-right">New</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200">
                        {bulkPreviews.map((p) => (
                          <tr key={`${p.item_code}-${p.variant}`}>
                            <td className="py-1.5 px-2">
                              <div className="font-medium text-slate-900">
                                {p.description}
                              </div>
                              <div className="font-mono text-[10px] text-slate-500">
                                {p.item_code} ({p.variant})
                              </div>
                            </td>
                            <td className="py-1.5 px-2 font-mono text-right text-slate-500">
                              ${p.old_price}
                            </td>
                            <td className="py-1.5 px-2 font-mono text-right font-semibold text-teal-800">
                              ${p.new_price}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <label className="flex items-start gap-2 p-2.5 rounded bg-amber-50 border border-amber-200 text-amber-900 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeDeliberateRejectDemo}
                      onChange={(e) =>
                        setIncludeDeliberateRejectDemo(e.target.checked)
                      }
                      className="mt-0.5 rounded border-amber-300"
                    />
                    <span>
                      <strong>Demo Checklist #5 Mode:</strong> Deliberately omit{" "}
                      <code className="font-mono">variant</code> on the 1st item so
                      the hub rejects 1 item (<code className="font-mono">E312</code>
                      ) and you can fix &amp; re-send it live!
                    </span>
                  </label>

                  <button
                    onClick={handleSendBulkToHub}
                    disabled={submitting}
                    className="w-full py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-semibold disabled:opacity-50"
                  >
                    {submitting
                      ? "Sending to inbox/..."
                      : `Send ${bulkPreviews.length} Price Changes to ${storeId} Hub`}
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {subTab === "changes" && (
        <div className="space-y-4">
          {fixingItem && (
            <div className="bg-white border-2 border-teal-700 rounded-lg p-5 shadow-sm space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">
                  Fix & Re-Send Rejected Item ({fixingItem.item.item_code}) — Error{" "}
                  {fixingItem.item.error_code}: {fixingItem.item.error_message}
                </h3>
                <button
                  onClick={() => setFixingItem(null)}
                  className="text-slate-500 hover:text-slate-800"
                >
                  Cancel
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">
                    Variant (Required: 000 for base item)
                  </label>
                  <input
                    type="text"
                    value={fixingItem.variant}
                    onChange={(e) =>
                      setFixingItem({ ...fixingItem, variant: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2.5 py-1.5 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">
                    Price ($0.01–$999.99, 2 decimals)
                  </label>
                  <input
                    type="text"
                    value={fixingItem.newPrice}
                    onChange={(e) =>
                      setFixingItem({ ...fixingItem, newPrice: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2.5 py-1.5 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">
                    Description (optional, max 24 chars)
                  </label>
                  <input
                    type="text"
                    maxLength={24}
                    value={fixingItem.description}
                    onChange={(e) =>
                      setFixingItem({ ...fixingItem, description: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2.5 py-1.5"
                  />
                </div>
              </div>
              <button
                onClick={handleResendFixedItem}
                disabled={submitting}
                className="px-4 py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-semibold"
              >
                {submitting
                  ? "Re-sending to inbox/..."
                  : "Send Corrected ChangeFile to Hub"}
              </button>
            </div>
          )}

          {batches.map((b) => (
            <div
              key={b.change_id}
              className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="font-mono font-semibold text-sm text-slate-900">
                    {b.change_id}
                  </span>
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                    Store {b.store_id}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded border text-xs font-semibold ${statusBadge(
                      b.status
                    )}`}
                  >
                    {b.status}
                  </span>
                </div>
                <span className="text-xs font-mono text-slate-500">
                  File: {b.xml_filename}
                </span>
              </div>

              {b.error_code && (
                <div className="bg-rose-50 border border-rose-200 rounded p-3 text-xs text-rose-900">
                  <strong>Whole-File Rejection ({b.error_code}):</strong>{" "}
                  {b.error_message}
                </div>
              )}

              {b.items?.length > 0 && (
                <div className="overflow-x-auto border border-slate-200 rounded">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                      <tr>
                        <th className="py-2 px-3">Action</th>
                        <th className="py-2 px-3">Item Code</th>
                        <th className="py-2 px-3">Variant</th>
                        <th className="py-2 px-3 text-right">Old → New Price</th>
                        <th className="py-2 px-3">Hub Status</th>
                        <th className="py-2 px-3">Reason / Error</th>
                        <th className="py-2 px-3 text-right">Fix</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200">
                      {b.items.map((it: any, idx: number) => (
                        <tr key={idx}>
                          <td className="py-2 px-3 font-mono uppercase">
                            {it.action}
                          </td>
                          <td className="py-2 px-3 font-mono font-medium">
                            {it.item_code}
                          </td>
                          <td className="py-2 px-3 font-mono">
                            {it.variant || (
                              <span className="text-rose-600 font-semibold">
                                (empty)
                              </span>
                            )}
                          </td>
                          <td className="py-2 px-3 font-mono text-right">
                            {it.old_price ? `$${it.old_price} → ` : ""}
                            {it.new_price ? `$${it.new_price}` : "—"}
                          </td>
                          <td className="py-2 px-3">
                            <span
                              className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusBadge(
                                it.status
                              )}`}
                            >
                              {it.status}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-slate-600">
                            {it.error_code
                              ? `${it.error_code}: ${it.error_message}`
                              : "Applied on hub"}
                          </td>
                          <td className="py-2 px-3 text-right">
                            {it.status === "REJECTED" && (
                              <button
                                onClick={() =>
                                  setFixingItem({
                                    batchStoreId: b.store_id,
                                    item: it,
                                    newPrice: it.new_price || "4.49",
                                    variant: it.variant || "000",
                                    description:
                                      it.description && it.description.length > 24
                                        ? it.description.slice(0, 24)
                                        : it.description || "",
                                  })
                                }
                                className="px-2.5 py-1 rounded bg-teal-700 hover:bg-teal-600 text-white font-medium"
                              >
                                Fix & Re-Send
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {subTab === "accounts" && (
        <div className="space-y-4">
          <div className="bg-amber-50 border border-amber-200 rounded-lg p-3.5 text-xs text-amber-900">
            <strong>Hub Specification Rule 7.1 (E410):</strong> Business accounts are created and edited at the in-store hub terminal only. Any <code className="font-mono">inbox/</code> change file containing account maintenance is rejected as a whole with <code className="font-mono">REJ_* (E410)</code>. Below are the read-only monthly statements compiled from <code className="font-mono">ACCOUNT</code> tenders.
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {accounts.map((acc) => (
              <div
                key={acc.account_id}
                className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-3 text-xs"
              >
                <div className="flex items-start justify-between border-b border-slate-200 pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-sm text-slate-900">
                        {acc.account_id} — {acc.business_name}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                          acc.status === "ACTIVE"
                            ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                            : "bg-rose-50 text-rose-800 border border-rose-200"
                        }`}
                      >
                        {acc.status}
                      </span>
                    </div>
                    <div className="text-slate-500 mt-1">
                      Home Store: <span className="font-mono">{acc.home_store}</span> ·
                      Terms: <span className="font-mono">{acc.terms}</span> · Statement
                      Month: <span className="font-mono">{acc.month}</span>
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-2 font-mono bg-slate-50 p-3 rounded border border-slate-200">
                  <div>
                    <div className="text-[10px] text-slate-500">Credit Limit</div>
                    <div className="font-semibold">${acc.credit_limit}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Oct Charges</div>
                    <div className="font-semibold text-slate-900">
                      ${acc.total_charges}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Payments</div>
                    <div className="font-semibold text-emerald-700">
                      ${acc.total_payments}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Balance Due</div>
                    <div className="font-semibold text-teal-800">
                      ${acc.closing_balance}
                    </div>
                  </div>
                </div>

                {acc.statement_lines.length > 0 ? (
                  <div className="max-h-48 overflow-y-auto border border-slate-200 rounded">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="bg-slate-50 border-b border-slate-200 sticky top-0">
                        <tr>
                          <th className="py-1.5 px-2.5">Date</th>
                          <th className="py-1.5 px-2.5">Store / Receipt</th>
                          <th className="py-1.5 px-2.5 text-right">Amount</th>
                          <th className="py-1.5 px-2.5 text-right">Balance</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 font-mono">
                        {acc.statement_lines.map((ln: any) => (
                          <tr key={ln.id}>
                            <td className="py-1.5 px-2.5">{ln.business_date}</td>
                            <td className="py-1.5 px-2.5">
                              {ln.store_id} · #{ln.transaction_seq}
                            </td>
                            <td className="py-1.5 px-2.5 text-right">${ln.amount}</td>
                            <td className="py-1.5 px-2.5 text-right font-semibold">
                              ${ln.running_balance}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="text-slate-400 italic py-2">
                    No account charges recorded in {acc.month}.
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
