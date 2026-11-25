const API_BASE = "/api";

async function parseErrorResponse(res: Response): Promise<string> {
  const raw = await res.text();
  if (!raw) return `HTTP ${res.status}`;
  try {
    const errJson = JSON.parse(raw);
    return errJson.detail || raw;
  } catch {
    return raw;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    const detail = await parseErrorResponse(res);
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getMeta: () => request<any>("/meta"),
  getDashboard: (storeId: string, businessDate: string) =>
    request<any>(
      `/dashboard?store_id=${encodeURIComponent(storeId)}&business_date=${encodeURIComponent(businessDate)}`
    ),
  getTransactions: (params: Record<string, string>) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "" && v !== undefined)
    ).toString();
    return request<any[]>(`/transactions${qs ? `?${qs}` : ""}`);
  },
  getTransactionDetail: (storeId: string, seq: number) =>
    request<any>(`/transactions/${encodeURIComponent(storeId)}/${seq}`),
  getReconciliationOverview: (storeId?: string) =>
    request<any[]>(
      `/reconciliation${storeId ? `?store_id=${encodeURIComponent(storeId)}` : ""}`
    ),
  getReconciliationDetail: (storeId: string, businessDate: string) =>
    request<any>(
      `/reconciliation/${encodeURIComponent(storeId)}/${encodeURIComponent(businessDate)}`
    ),
  getImports: () => request<any>("/imports"),
  getCatalog: (params: Record<string, string>) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "" && v !== undefined)
    ).toString();
    return request<any>(`/catalog${qs ? `?${qs}` : ""}`);
  },
  previewBulkPrices: (body: {
    store_id: string;
    dept_code: string | null;
    percent_change: string;
    round_end_digit: number | null;
  }) =>
    request<any[]>("/prices/preview-bulk", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  submitPriceChanges: (body: {
    store_id: string;
    change_id?: string;
    items: any[];
    auto_process_simulator?: boolean;
  }) =>
    request<any>("/prices/changes", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPriceChanges: (storeId?: string) =>
    request<any[]>(
      `/prices/changes${storeId ? `?store_id=${encodeURIComponent(storeId)}` : ""}`
    ),
  getBusinessAccounts: (month = "2026-10") =>
    request<any[]>(`/business-accounts?month=${encodeURIComponent(month)}`),
  getSampleInvoices: () => request<any[]>("/invoices/samples"),
  extractSampleInvoice: (body: {
    filename: string;
    store_id: string;
    target_margin_pct: string;
  }) =>
    request<any>("/invoices/extract-sample", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  uploadInvoice: async (
    file: File,
    storeId: string,
    targetMarginPct: string
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("store_id", storeId);
    form.append("target_margin_pct", targetMarginPct);
    const res = await fetch(`${API_BASE}/invoices/upload`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      const detail = await parseErrorResponse(res);
      throw new Error(detail);
    }
    return res.json();
  },
  saveInvoice: (payload: any) =>
    request<any>("/invoices/save", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getSavedInvoices: () => request<any[]>("/invoices"),
  evaluateInvoices: () =>
    request<any>("/invoices/eval", {
      method: "POST",
    }),
  askStores: (question: string) =>
    request<any>("/ai/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  simulatorAction: (body: {
    action: string;
    count?: number;
    store_id?: string;
    filename?: string;
  }) =>
    request<any>("/simulator/action", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
