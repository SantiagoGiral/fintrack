/**
 * Cliente HTTP modular para la API REST de FINTRACK.
 */
window.FintrackAPI = (() => {
  const BASE = "/api/v1";
  let token = localStorage.getItem("fintrack_jwt") || "";

  function setToken(t) {
    token = t || "";
    if (token) localStorage.setItem("fintrack_jwt", token);
    else localStorage.removeItem("fintrack_jwt");
  }

  function getToken() {
    return token;
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const res = await fetch(`${BASE}${path}`, { ...options, headers });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      const err = new Error((data && data.detail) || `Error HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function downloadFile(path, filename) {
    const res = await fetch(`${BASE}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error(`No se pudo descargar el reporte (HTTP ${res.status}).`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return {
    setToken,
    getToken,
    downloadFile,
    login: (username, password) =>
      request("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
    register: (payload) =>
      request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
    logout: () => request("/auth/logout", { method: "POST" }),
    me: () => request("/auth/me"),
    updateProfile: (payload) =>
      request("/auth/profile", { method: "PATCH", body: JSON.stringify(payload) }),
    dashboardSummary: () => request("/dashboard/summary"),
    listAccounts: () => request("/accounts"),
    createAccount: (payload) =>
      request("/accounts", { method: "POST", body: JSON.stringify(payload) }),
    registerAdjustment: (accountId, payload) =>
      request(`/accounts/${accountId}/adjustments`, { method: "POST", body: JSON.stringify(payload) }),
    verifyAccount: (accountId) => request(`/accounts/${accountId}/verify`),
    listCategories: () => request("/categories"),
    listTransactions: (params = {}) => {
      const qs = new URLSearchParams(
        Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined)
      ).toString();
      return request(`/transactions${qs ? `?${qs}` : ""}`);
    },
    createTransaction: (payload) =>
      request("/transactions", { method: "POST", body: JSON.stringify(payload) }),
    voidTransaction: (id, reason) =>
      request(`/transactions/${id}/void`, { method: "POST", body: JSON.stringify({ reason }) }),
    txHistory: (id) => request(`/transactions/${id}/history`),
    getBudgets: () => request("/budgets"),
    upsertBudget: (payload) =>
      request("/budgets", { method: "POST", body: JSON.stringify(payload) }),
    monthlyCashflow: (months = 6) => request(`/cashflow/monthly?months=${months}`),
    listObligations: () => request("/obligations"),
    createObligation: (payload) =>
      request("/obligations", { method: "POST", body: JSON.stringify(payload) }),
    payObligation: (id, payload) =>
      request(`/obligations/${id}/payments`, { method: "POST", body: JSON.stringify(payload) }),
    analyticsOverview: () => request("/analytics/overview"),
    assistantSuggestions: () => request("/assistant/suggestions"),
    askAssistant: (question) =>
      request("/assistant/ask", { method: "POST", body: JSON.stringify({ question }) }),
  };
})();
