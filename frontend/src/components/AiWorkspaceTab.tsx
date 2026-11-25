import React, { useEffect, useState } from "react";
import { api } from "../api";

interface AiWorkspaceTabProps {
  storeId: string;
}

export const AiWorkspaceTab: React.FC<AiWorkspaceTabProps> = ({ storeId }) => {
  const [section, setSection] = useState<"invoice" | "ask" | "eval">("invoice");
  const [samples, setSamples] = useState<any[]>([]);
  const [selectedSample, setSelectedSample] = useState("GreenlineSupply_GHS-30418.jpg");
  const [targetMargin, setTargetMargin] = useState("35.0");
  const [extracting, setExtracting] = useState(false);
  const [extracted, setExtracted] = useState<any | null>(null);
  const [savedInvoices, setSavedInvoices] = useState<any[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // 5B Ask Your Stores state
  const [question, setQuestion] = useState(
    "How did bakery sales do this week compared with last week?"
  );
  const [asking, setAsking] = useState(false);
  const [qaResult, setQaResult] = useState<any | null>(null);

  // 5A Eval state
  const [evaluating, setEvaluating] = useState(false);
  const [evalReport, setEvalReport] = useState<any | null>(null);

  useEffect(() => {
    api.getSampleInvoices().then(setSamples).catch(() => {});
    api.getSavedInvoices().then(setSavedInvoices).catch(() => {});
  }, []);

  const handleExtractSample = async () => {
    setExtracting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.extractSampleInvoice({
        filename: selectedSample,
        store_id: storeId,
        target_margin_pct: targetMargin,
      });
      setExtracted(res);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setExtracting(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setExtracting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.uploadInvoice(file, storeId, targetMargin);
      setExtracted(res);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setExtracting(false);
    }
  };

  const updateLineField = (idx: number, field: string, value: string) => {
    if (!extracted) return;
    const nextLines = [...extracted.lines];
    const line = { ...nextLines[idx], [field]: value };
    const qty = Number(line.case_qty) || 0;
    const units = Math.max(Number(line.units_per_case) || 1, 1);
    const cost = Number(line.case_cost) || 0;
    line.unit_cost = (cost / units).toFixed(2);
    line.expected_line_total = (qty * cost).toFixed(2);
    if (field === "case_qty" || field === "case_cost") {
      line.printed_line_total = line.expected_line_total;
    }
    line.line_math_valid =
      Number(line.printed_line_total).toFixed(2) === line.expected_line_total;
    nextLines[idx] = line;

    const newSub = nextLines.reduce(
      (acc, l) => acc + (Number(l.printed_line_total) || 0),
      0
    );
    const fees = Number(extracted.fees) || 0;
    const disc = Number(extracted.discounts) || 0;
    const newWarnings: string[] = [];
    nextLines.forEach((l) => {
      if (!l.line_math_valid) {
        newWarnings.push(
          `Line ${l.line_no} (${l.description}): ${Number(l.case_qty)} cases × $${l.case_cost} = $${l.expected_line_total}, but line total is $${l.printed_line_total}.`
        );
      }
    });
    setExtracted({
      ...extracted,
      lines: nextLines,
      computed_subtotal: newSub.toFixed(2),
      printed_subtotal: newSub.toFixed(2),
      computed_invoice_total: (newSub + fees - disc).toFixed(2),
      printed_invoice_total: (newSub + fees - disc).toFixed(2),
      math_valid: newWarnings.length === 0,
      math_warnings: newWarnings,
    });
  };

  const updateMatchCandidate = (lineIdx: number, itemIdStr: string) => {
    if (!extracted) return;
    const nextLines = [...extracted.lines];
    const line = { ...nextLines[lineIdx] };
    if (!itemIdStr) {
      line.matched_item = null;
      line.is_new_item = true;
    } else {
      const chosen = (line.candidates || []).find(
        (c: any) => String(c.item_id) === itemIdStr
      );
      if (chosen) {
        line.matched_item = chosen;
        line.match_confidence = chosen.confidence;
        line.is_new_item = false;
      }
    }
    nextLines[lineIdx] = line;
    setExtracted({ ...extracted, lines: nextLines });
  };

  const handleSavePurchase = async () => {
    if (!extracted) return;
    setErrorMsg(null);
    try {
      await api.saveInvoice({
        filename: extracted.filename,
        supplier_name: extracted.supplier_name,
        invoice_number: extracted.invoice_number,
        invoice_date: extracted.invoice_date,
        subtotal: extracted.computed_subtotal,
        fees: extracted.fees,
        discounts: extracted.discounts,
        invoice_total: extracted.computed_invoice_total,
        math_valid: extracted.math_valid,
        lines: extracted.lines.map((l: any) => ({
          raw_item_code: l.raw_item_code,
          description: l.description,
          case_qty: l.case_qty,
          units_per_case: l.units_per_case,
          case_cost: l.case_cost,
          line_total: l.printed_line_total,
          matched_item_id: l.matched_item?.item_id || null,
          match_confidence: l.match_confidence,
          is_new_item: l.is_new_item,
        })),
      });
      setStatusMsg(
        `Saved verified purchase invoice ${extracted.invoice_number} (${extracted.supplier_name}).`
      );
      const list = await api.getSavedInvoices();
      setSavedInvoices(list);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleSendSuggestedPrice = async (line: any) => {
    if (!line.matched_item) return;
    setErrorMsg(null);
    try {
      const batch = await api.submitPriceChanges({
        store_id: storeId,
        items: [
          {
            action: "update",
            item_code: line.matched_item.item_code,
            variant: line.matched_item.variant,
            old_price: line.matched_item.current_price,
            new_price: line.matched_item.suggested_price,
          },
        ],
        auto_process_simulator: true,
      });
      setStatusMsg(
        `Sent suggested retail price $${line.matched_item.suggested_price} for ${line.matched_item.description} via Module 4 (${batch.change_id} → ${batch.status}).`
      );
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleAskQuestion = async (qText?: string) => {
    const q = qText || question;
    if (!q.trim()) return;
    setQuestion(q);
    setAsking(true);
    setErrorMsg(null);
    try {
      const res = await api.askStores(q);
      setQaResult(res);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setAsking(false);
    }
  };

  const handleRunEval = async () => {
    setEvaluating(true);
    setErrorMsg(null);
    try {
      const res = await api.evaluateInvoices();
      setEvalReport(res);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setEvaluating(false);
    }
  };

  const presets = [
    "How did bakery sales do this week compared with last week?",
    "Which staff member had the most voids in October?",
    "Which staff member had the most no-sale drawer opens?",
    "What were the top selling items in Coffee & Espresso?",
    "Which days had reconciliation mismatches or cash shortages?",
    "What was the weather and foot traffic in Lakeport last week?",
  ];

  return (
    <div className="space-y-6">
      {/* Sub-navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-lg p-3 shadow-sm">
        <div className="flex items-center gap-2 text-xs">
          <button
            onClick={() => {
              setSection("invoice");
              setErrorMsg(null);
            }}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              section === "invoice"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            5A. Supplier Invoice Capture & Margin Calculator
          </button>
          <button
            onClick={() => {
              setSection("ask");
              setErrorMsg(null);
            }}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              section === "ask"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            5B. Ask Your Stores (Safe Query Tools)
          </button>
          <button
            onClick={() => {
              setSection("eval");
              setErrorMsg(null);
            }}
            className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
              section === "eval"
                ? "bg-teal-700 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            5A. 6-Invoice Accuracy Evaluation
          </button>
        </div>

        {statusMsg && (
          <div className="text-xs font-medium px-3 py-1.5 rounded bg-emerald-50 text-emerald-900 border border-emerald-200">
            {statusMsg}
          </div>
        )}
      </div>

      {errorMsg && (
        <div className="bg-rose-50 border border-rose-200 rounded-lg p-4 text-xs text-rose-900">
          <strong>Verification / AI Error:</strong> {errorMsg}
        </div>
      )}

      {section === "invoice" && (
        <div className="space-y-6">
          {/* Controls */}
          <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-end text-xs">
              <div className="md:col-span-5">
                <label className="block font-medium text-slate-700 mb-1">
                  Select Sample Invoice from <code className="font-mono">data_package/invoices/</code>
                </label>
                <select
                  value={selectedSample}
                  onChange={(e) => setSelectedSample(e.target.value)}
                  className="w-full border border-slate-300 rounded-md px-3 py-2 bg-white"
                >
                  {samples.map((s) => (
                    <option key={s.filename} value={s.filename}>
                      {s.filename} ({s.type} · {s.size_kb} KB)
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="block font-medium text-slate-700 mb-1">
                  Target Margin %
                </label>
                <input
                  type="number"
                  step="1"
                  value={targetMargin}
                  onChange={(e) => setTargetMargin(e.target.value)}
                  className="w-full border border-slate-300 rounded-md px-3 py-2 font-mono"
                />
              </div>
              <div className="md:col-span-2">
                <button
                  onClick={handleExtractSample}
                  disabled={extracting}
                  className="w-full py-2 px-3 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-semibold disabled:opacity-50"
                >
                  {extracting ? "Extracting..." : "Extract Invoice"}
                </button>
              </div>
              <div className="md:col-span-3">
                <label className="block font-medium text-slate-700 mb-1">
                  Or Upload PDF / Photo (.jpg)
                </label>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png"
                  onChange={handleFileUpload}
                  className="w-full text-xs text-slate-600"
                />
              </div>
            </div>
          </div>

          {extracted && (
            <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
                <div>
                  <div className="flex items-center gap-2.5">
                    <h3 className="text-base font-semibold text-slate-900">
                      Review & Verify Extracted Invoice: {extracted.supplier_name} (
                      <span className="font-mono">{extracted.invoice_number}</span>)
                    </h3>
                    <span
                      className={`px-2.5 py-0.5 rounded border text-xs font-semibold ${
                        extracted.math_valid
                          ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                          : "bg-amber-50 text-amber-800 border-amber-200"
                      }`}
                    >
                      {extracted.math_valid
                        ? "Deterministic Math Verified"
                        : "Math Discrepancy Flagged for Review"}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1 font-mono">
                    File: {extracted.filename} · Date: {extracted.invoice_date} · Model:{" "}
                    {extracted.model_used}
                  </p>
                </div>
                <button
                  onClick={handleSavePurchase}
                  className="px-4 py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white text-xs font-semibold"
                >
                  Save Verified Invoice as Purchase
                </button>
              </div>

              <div className="grid grid-cols-2 md:grid-cols-5 gap-3 bg-slate-50 border border-slate-200 rounded-md p-3 text-xs">
                <div>
                  <label className="block text-slate-500 mb-1">Supplier Name</label>
                  <input
                    type="text"
                    value={extracted.supplier_name}
                    onChange={(e) =>
                      setExtracted({ ...extracted, supplier_name: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white font-medium"
                  />
                </div>
                <div>
                  <label className="block text-slate-500 mb-1">Invoice Number</label>
                  <input
                    type="text"
                    value={extracted.invoice_number}
                    onChange={(e) =>
                      setExtracted({ ...extracted, invoice_number: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-500 mb-1">Invoice Date</label>
                  <input
                    type="text"
                    value={extracted.invoice_date}
                    onChange={(e) =>
                      setExtracted({ ...extracted, invoice_date: e.target.value })
                    }
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-500 mb-1">Fees / Deposits ($)</label>
                  <input
                    type="text"
                    value={extracted.fees}
                    onChange={(e) => {
                      const f = Number(e.target.value) || 0;
                      const sub = Number(extracted.computed_subtotal) || 0;
                      const d = Number(extracted.discounts) || 0;
                      setExtracted({
                        ...extracted,
                        fees: e.target.value,
                        computed_invoice_total: (sub + f - d).toFixed(2),
                      });
                    }}
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-500 mb-1">Discounts ($)</label>
                  <input
                    type="text"
                    value={extracted.discounts}
                    onChange={(e) => {
                      const d = Number(e.target.value) || 0;
                      const sub = Number(extracted.computed_subtotal) || 0;
                      const f = Number(extracted.fees) || 0;
                      setExtracted({
                        ...extracted,
                        discounts: e.target.value,
                        computed_invoice_total: (sub + f - d).toFixed(2),
                      });
                    }}
                    className="w-full border border-slate-300 rounded px-2 py-1 bg-white font-mono"
                  />
                </div>
              </div>

              {extracted.math_warnings?.length > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-md p-3.5 text-xs text-amber-900 space-y-1">
                  <div className="font-semibold">
                    Deterministic Python Math Check Warnings (Click any field below to correct before saving):
                  </div>
                  {extracted.math_warnings.map((w: string, i: number) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
              )}

              <div className="overflow-x-auto border border-slate-200 rounded-md">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2 px-2.5">#</th>
                      <th className="py-2 px-2.5">Printed SKU / Description</th>
                      <th className="py-2 px-2.5 text-right">Cases</th>
                      <th className="py-2 px-2.5 text-right">Units/Cs</th>
                      <th className="py-2 px-2.5 text-right">Case Cost</th>
                      <th className="py-2 px-2.5 text-right">Unit Cost</th>
                      <th className="py-2 px-2.5 text-right">Line Total</th>
                      <th className="py-2 px-2.5">Price List Match & Confidence</th>
                      <th className="py-2 px-2.5 text-right">Margin & Target Price</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {extracted.lines.map((ln: any, idx: number) => (
                      <tr
                        key={idx}
                        className={ln.line_math_valid ? "" : "bg-amber-50/60"}
                      >
                        <td className="py-2 px-2.5 font-mono">{ln.line_no}</td>
                        <td className="py-2 px-2.5">
                          <input
                            type="text"
                            value={ln.description}
                            onChange={(e) =>
                              updateLineField(idx, "description", e.target.value)
                            }
                            className="w-44 border border-slate-300 rounded px-1.5 py-1 font-medium text-slate-900"
                          />
                          <div className="font-mono text-[10px] text-slate-500 mt-0.5">
                            SKU: {ln.raw_item_code || "None printed"}
                          </div>
                        </td>
                        <td className="py-2 px-2.5 text-right">
                          <input
                            type="text"
                            value={ln.case_qty}
                            onChange={(e) =>
                              updateLineField(idx, "case_qty", e.target.value)
                            }
                            className="w-14 border border-slate-300 rounded px-1.5 py-1 font-mono text-right"
                          />
                        </td>
                        <td className="py-2 px-2.5 text-right">
                          <input
                            type="text"
                            value={ln.units_per_case}
                            onChange={(e) =>
                              updateLineField(idx, "units_per_case", e.target.value)
                            }
                            className="w-16 border border-slate-300 rounded px-1.5 py-1 font-mono text-right"
                          />
                        </td>
                        <td className="py-2 px-2.5 text-right">
                          <input
                            type="text"
                            value={ln.case_cost}
                            onChange={(e) =>
                              updateLineField(idx, "case_cost", e.target.value)
                            }
                            className="w-20 border border-slate-300 rounded px-1.5 py-1 font-mono text-right"
                          />
                        </td>
                        <td className="py-2 px-2.5 font-mono text-right text-slate-700">
                          ${ln.unit_cost}
                        </td>
                        <td className="py-2 px-2.5 text-right">
                          <input
                            type="text"
                            value={ln.printed_line_total}
                            onChange={(e) =>
                              updateLineField(
                                idx,
                                "printed_line_total",
                                e.target.value
                              )
                            }
                            className={`w-20 border rounded px-1.5 py-1 font-mono text-right ${
                              ln.line_math_valid
                                ? "border-slate-300"
                                : "border-rose-500 bg-rose-50 text-rose-900 font-semibold"
                            }`}
                          />
                          {!ln.line_math_valid && (
                            <div className="text-[10px] font-mono text-rose-700">
                              Exp: ${ln.expected_line_total}
                            </div>
                          )}
                        </td>
                        <td className="py-2 px-2.5">
                          <select
                            value={
                              ln.matched_item
                                ? String(ln.matched_item.item_id)
                                : ""
                            }
                            onChange={(e) =>
                              updateMatchCandidate(idx, e.target.value)
                            }
                            className="w-56 border border-slate-300 rounded px-1.5 py-1 bg-white text-xs font-medium"
                          >
                            <option value="">
                              -- Flag as New Item / Supply --
                            </option>
                            {(ln.candidates || []).map((c: any) => (
                              <option key={c.item_id} value={String(c.item_id)}>
                                {c.description} ({c.item_code} ·{" "}
                                {Math.round(c.confidence * 100)}%)
                              </option>
                            ))}
                          </select>
                          {ln.matched_item ? (
                            <div className="font-mono text-[10px] text-teal-800 mt-0.5">
                              {ln.matched_item.item_code} · Conf:{" "}
                              {Math.round((ln.match_confidence || 0) * 100)}% (
                              {ln.matched_item.match_type})
                            </div>
                          ) : (
                            <div className="text-[10px] text-amber-800 font-medium mt-0.5">
                              Flagged as new item (top candidate conf:{" "}
                              {Math.round((ln.match_confidence || 0) * 100)}%)
                            </div>
                          )}
                        </td>
                        <td className="py-2 px-2.5 text-right">
                          {ln.matched_item ? (
                            <div className="space-y-1">
                              <div className="font-mono text-[11px]">
                                Now: ${ln.matched_item.current_price} (
                                <span className="font-semibold">
                                  {ln.matched_item.current_margin_pct}%
                                </span>
                                )
                              </div>
                              <div className="flex items-center justify-end gap-1.5">
                                <span className="font-mono text-[11px] text-teal-800 font-semibold">
                                  Sug: ${ln.matched_item.suggested_price}
                                </span>
                                <button
                                  onClick={() => handleSendSuggestedPrice(ln)}
                                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-700 text-white text-[10px]"
                                  title="Send price update through Module 4"
                                >
                                  Send
                                </button>
                              </div>
                            </div>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap justify-end gap-6 pt-2 font-mono text-xs">
                <div>Subtotal: ${extracted.computed_subtotal}</div>
                <div>Fees: ${extracted.fees}</div>
                <div>Discounts: -${extracted.discounts}</div>
                <div className="font-semibold text-slate-900">
                  Computed Total: ${extracted.computed_invoice_total} (Printed: $
                  {extracted.printed_invoice_total})
                </div>
              </div>
            </div>
          )}

          {savedInvoices.length > 0 && (
            <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Saved Supplier Purchases ({savedInvoices.length})
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                {savedInvoices.map((inv) => (
                  <div
                    key={inv.id}
                    className="border border-slate-200 rounded p-3 bg-slate-50/50 space-y-1"
                  >
                    <div className="flex justify-between font-semibold">
                      <span>{inv.supplier_name}</span>
                      <span className="font-mono">${inv.invoice_total}</span>
                    </div>
                    <div className="font-mono text-slate-500">
                      #{inv.invoice_number} · {inv.invoice_date} · {inv.lines.length}{" "}
                      lines
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {section === "ask" && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Module 5B — Ask Your Stores (Plain-English Q&A)
              </h3>
              <p className="text-xs text-slate-500">
                Guardrail: The model never writes raw SQL. It selects a validated Python query tool, and every figure below comes directly from your database.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              {presets.map((p) => (
                <button
                  key={p}
                  onClick={() => setQuestion(p)}
                  className={`text-xs px-2.5 py-1.5 rounded-md border transition-colors ${
                    question === p
                      ? "border-teal-700 bg-teal-50 text-teal-900 font-semibold"
                      : "border-slate-200 bg-slate-50 hover:border-teal-700 hover:bg-teal-50/40 text-slate-700"
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleAskQuestion()}
                placeholder="Ask a question about sales, departments, voids, staff, or reconciliation..."
                className="flex-1 border border-slate-300 rounded-md px-3 py-2 text-xs"
              />
              <button
                onClick={() => handleAskQuestion()}
                disabled={asking}
                className="px-4 py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white text-xs font-semibold disabled:opacity-50"
              >
                {asking ? "Running Safe Tool..." : "Ask Stores"}
              </button>
            </div>
          </div>

          {qaResult && (
            <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2 py-0.5 rounded font-semibold ${
                      qaResult.answerable
                        ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                        : "bg-amber-50 text-amber-800 border border-amber-200"
                    }`}
                  >
                    {qaResult.answerable ? "Verified Database Answer" : "Unanswerable Question Guardrail"}
                  </span>
                  <span className="font-mono text-slate-500">
                    Tool: {qaResult.tool_name} · Model: {qaResult.model_used}
                  </span>
                </div>
              </div>

              <div className="text-sm font-medium text-slate-900 leading-relaxed">
                {qaResult.answer}
              </div>

              <div className="bg-slate-900 text-slate-100 rounded-md p-3 font-mono text-xs">
                <div className="text-slate-400 text-[11px] mb-1">
                  Validated Safe Query Invoked:
                </div>
                <div>{qaResult.query_description}</div>
              </div>

              {qaResult.rows?.length > 0 && (
                <div className="overflow-x-auto border border-slate-200 rounded-md">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                      <tr>
                        {qaResult.columns.map((col: string) => (
                          <th key={col} className="py-2 px-3 font-semibold">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 font-mono">
                      {qaResult.rows.map((r: any, idx: number) => (
                        <tr key={idx} className="hover:bg-slate-50">
                          {qaResult.columns.map((col: string) => (
                            <td key={col} className="py-2 px-3">
                              {String(r[col] ?? "")}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {section === "eval" && (
        <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-sm space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Module 5A — Field-Level Invoice Extraction Evaluation (All 6 Provided Invoices)
              </h3>
              <p className="text-slate-500">
                Runs Gemini multimodal extraction on all 6 PDFs &amp; phone photos in{" "}
                <code className="font-mono">invoices/</code> and compares 9 fields per invoice (54 total fields) against ground truth.
              </p>
            </div>
            <button
              onClick={handleRunEval}
              disabled={evaluating}
              className="px-4 py-2 rounded-md bg-teal-700 hover:bg-teal-600 text-white font-semibold disabled:opacity-50"
            >
              {evaluating
                ? "Evaluating all 6 invoices (~15s)..."
                : "Run 6-Invoice Accuracy Evaluation"}
            </button>
          </div>

          {evalReport && (
            <div className="space-y-4 pt-3 border-t border-slate-200">
              <div className="grid grid-cols-3 gap-4">
                <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Invoices Evaluated</div>
                  <div className="text-xl font-bold font-mono mt-1">
                    {evalReport.invoices_evaluated} / 6
                  </div>
                </div>
                <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Fields Matched</div>
                  <div className="text-xl font-bold font-mono mt-1">
                    {evalReport.total_fields_correct} /{" "}
                    {evalReport.total_fields_checked}
                  </div>
                </div>
                <div className="p-3.5 rounded-lg bg-emerald-50 border border-emerald-200">
                  <div className="text-emerald-800">Overall Field Accuracy</div>
                  <div className="text-xl font-bold font-mono text-emerald-900 mt-1">
                    {evalReport.overall_accuracy_pct}%
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto border border-slate-200 rounded-md">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="py-2 px-3">Invoice File</th>
                      <th className="py-2 px-3">Model</th>
                      <th className="py-2 px-3 text-right">Matched</th>
                      <th className="py-2 px-3 text-right">Accuracy</th>
                      <th className="py-2 px-3">Field Breakdown</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 font-mono">
                    {evalReport.results.map((r: any) => (
                      <tr key={r.filename}>
                        <td className="py-2 px-3 font-semibold">{r.filename}</td>
                        <td className="py-2 px-3 text-slate-500">{r.model_used}</td>
                        <td className="py-2 px-3 text-right">
                          {r.fields_matched}/{r.fields_total}
                        </td>
                        <td className="py-2 px-3 text-right font-semibold text-emerald-700">
                          {r.accuracy_pct}%
                        </td>
                        <td className="py-2 px-3">
                          <div className="flex flex-wrap gap-1">
                            {Object.entries(r.checks).map(([k, ok]) => (
                              <span
                                key={k}
                                className={`px-1.5 py-0.5 rounded text-[10px] ${
                                  ok
                                    ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                                    : "bg-rose-50 text-rose-800 border border-rose-200"
                                }`}
                              >
                                {k}: {ok ? "OK" : "DIFF"}
                              </span>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
