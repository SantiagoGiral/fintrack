/**
 * Controlador SPA principal de FINTRACK.
 */
(() => {
  const state = {
    user: null,
    view: "dashboard",
    accounts: [],
    categories: [],
  };

  const TITLES = {
    dashboard: ["Dashboard Financiero", "Ingresos, gastos, ahorro, flujo de caja y categorías principales"],
    accounts: ["Cuentas y Saldos", "Bancos, efectivo, billeteras digitales y verificación contable"],
    transactions: ["Transacciones", "Ingresos, gastos, transferencias internas e historial de modificaciones"],
    budgets: ["Presupuestos Mensuales", "Límites por categoría y alertas por exceso de consumo"],
    cashflow: ["Flujo de Caja & Obligaciones", "Saldo acumulado, deudas, cuotas y calendario de pagos"],
    analytics: ["Inteligencia Financiera", "Proyecciones con incertidumbre, gastos atípicos y recomendaciones"],
    assistant: ["Asistente Financiero IA", "Respuestas en lenguaje natural basadas en tus datos reales"],
    profile: ["Perfil y Moneda", "Configuración regional, moneda principal y datos de organización"],
  };

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(msg, isError = false) {
    const box = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast${isError ? " error" : ""}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 4000);
  }

  function switchView(name) {
    state.view = name;
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    document.querySelectorAll(".view-section").forEach((s) => s.classList.toggle("active", s.id === `view-${name}`));
    const [t, sub] = TITLES[name] || ["FINTRACK", ""];
    document.getElementById("view-title").textContent = t;
    document.getElementById("view-subtitle").textContent = sub;
    loadActiveView();
  }

  async function enterApp(user) {
    state.user = user;
    document.getElementById("chip-user").textContent = user.full_name;
    document.getElementById("chip-meta").textContent = `${user.role} · ${user.currency} (${user.locale})`;
    document.getElementById("sidebar-biz").textContent = user.business_name || "Gestión Financiera";
    document.getElementById("auth-view").classList.add("hidden");
    document.getElementById("app-shell").classList.remove("hidden");
    document.getElementById("tx-date").value = new Date().toISOString().slice(0, 10);
    document.getElementById("ob-due").value = new Date(Date.now() + 10 * 86400000).toISOString().slice(0, 10);
    await preloadCatalogs();
    await loadDashboard();
  }

  function leaveApp() {
    FintrackAPI.setToken("");
    state.user = null;
    document.getElementById("app-shell").classList.add("hidden");
    document.getElementById("auth-view").classList.remove("hidden");
  }

  async function preloadCatalogs() {
    const [accData, cats] = await Promise.all([FintrackAPI.listAccounts(), FintrackAPI.listCategories()]);
    state.accounts = accData.accounts || [];
    state.categories = cats || [];

    const accOpts = state.accounts
      .map((a) => `<option value="${a.id}">${esc(a.name)} (${esc(a.current_balance_formatted)})</option>`)
      .join("");
    ["tx-account", "tx-dest-account", "adj-account-id"].forEach((id) => {
      document.getElementById(id).innerHTML = accOpts || `<option value="">Sin cuentas</option>`;
    });

    const expCats = state.categories.filter((c) => c.kind === "expense");
    document.getElementById("bud-category").innerHTML =
      `<option value="">Presupuesto Global Mensual</option>` +
      expCats.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");

    syncTxCategoryOptions();
  }

  function syncTxCategoryOptions() {
    const type = document.getElementById("tx-type").value;
    const dst = document.getElementById("tx-dest-account");
    const cat = document.getElementById("tx-category");
    if (type === "transfer") {
      dst.classList.remove("hidden");
      cat.classList.add("hidden");
    } else {
      dst.classList.add("hidden");
      cat.classList.remove("hidden");
      const filtered = state.categories.filter((c) => c.kind === type);
      cat.innerHTML = filtered.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
    }
  }

  async function loadActiveView() {
    try {
      switch (state.view) {
        case "dashboard": await loadDashboard(); break;
        case "accounts": await loadAccounts(); break;
        case "transactions": await loadTransactions(); break;
        case "budgets": await loadBudgets(); break;
        case "cashflow": await loadCashflowAndObligations(); break;
        case "analytics": await loadAnalytics(); break;
        case "assistant": await loadAssistant(); break;
        case "profile": loadProfile(); break;
      }
    } catch (err) {
      if (err.status === 401) leaveApp();
      else toast(err.message, true);
    }
  }

  // 1. Dashboard
  async function loadDashboard() {
    const s = await FintrackAPI.dashboardSummary();
    const k = s.kpis;
    document.getElementById("kpi-balance").textContent = k.total_balance.formatted;
    document.getElementById("kpi-currency-meta").textContent = `Moneda: ${s.currency} · Periodo ${s.period}`;
    document.getElementById("kpi-income").textContent = k.monthly_income_formatted;
    document.getElementById("kpi-income-delta").textContent = `vs mes anterior: ${k.deltas.income_pct ?? 0}%`;
    document.getElementById("kpi-expenses").textContent = k.monthly_expenses_formatted;
    document.getElementById("kpi-expenses-delta").textContent = `vs mes anterior: ${k.deltas.expenses_pct ?? 0}%`;
    document.getElementById("kpi-savings").textContent = k.monthly_savings_formatted;
    document.getElementById("kpi-savings-rate").textContent = `Tasa de ahorro: ${k.savings_rate_pct}%`;
    document.getElementById("kpi-obligations").textContent = k.upcoming_obligations_30d;
    document.getElementById("kpi-budget-alerts").textContent = `${k.budget_alerts_count} alerta(s) de presupuesto`;

    const banner = document.getElementById("dashboard-alerts-banner");
    banner.innerHTML = (s.budget_alerts || []).length
      ? `<div class="alert-banner"><strong>Alertas de Presupuesto:</strong> ${s.budget_alerts.map((a) => esc(a.message)).join(" | ")}</div>`
      : "";

    FintrackCharts.renderDashboard(s);
  }

  // 2. Cuentas
  async function loadAccounts() {
    await preloadCatalogs();
    const grid = document.getElementById("accounts-grid");
    grid.innerHTML = state.accounts
      .map(
        (a) => `
      <div class="item-card">
        <div class="item-header">
          <strong>${esc(a.name)}</strong>
          <span class="badge b-transfer">${esc(a.account_type)}</span>
        </div>
        <div class="muted xs">${esc(a.institution || "Sin entidad")} · ${esc(a.currency)}</div>
        <div style="font-size:1.35rem; font-weight:700; margin:0.6rem 0; font-family:var(--font-mono);">${esc(a.current_balance_formatted)}</div>
        <button class="btn btn-secondary btn-sm" data-verify-acc="${a.id}">Verificar Integridad Contable</button>
      </div>`
      )
      .join("");

    grid.querySelectorAll("[data-verify-acc]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await FintrackAPI.verifyAccount(Number(btn.dataset.verifyAcc));
          toast(
            `${res.account_name}: ${res.is_balanced ? "CONCILIADA (diferencia 0.0000)" : "DESCUADRE"} · ${res.transactions_audited} movimientos auditados.`
          );
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  // 3. Transacciones
  async function loadTransactions() {
    const txs = await FintrackAPI.listTransactions({
      search: document.getElementById("tx-search").value,
      tx_type: document.getElementById("tx-filter-type").value,
      limit: 120,
    });
    const tbody = document.getElementById("tx-tbody");
    if (!txs.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="muted">Sin transacciones para este filtro.</td></tr>`;
      return;
    }
    tbody.innerHTML = txs
      .map(
        (t) => `
      <tr>
        <td><code>${esc(t.tx_date)}</code></td>
        <td><span class="badge b-${esc(t.tx_type)}">${esc(t.tx_type)}</span></td>
        <td>${esc(t.account_name)}${t.destination_account_name ? ` → ${esc(t.destination_account_name)}` : ""}</td>
        <td>${esc(t.category_name)}</td>
        <td>${esc(t.description)} ${(t.tags || []).map((tg) => `<span class="badge b-transfer">#${esc(tg)}</span>`).join(" ")}</td>
        <td style="font-family:var(--font-mono); font-weight:600;">${esc(t.amount_formatted)}</td>
        <td>
          <button class="btn btn-ghost btn-sm" data-hist-tx="${t.id}">Historial (${t.history_count})</button>
          <button class="btn btn-danger-outline btn-sm" data-void-tx="${t.id}">Anular</button>
        </td>
      </tr>`
      )
      .join("");

    tbody.querySelectorAll("[data-hist-tx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const hist = await FintrackAPI.txHistory(Number(btn.dataset.histTx));
        toast(`Historial (${hist.length} registros): último = ${hist[hist.length - 1]?.action} (${hist[hist.length - 1]?.reason || ""})`);
      });
    });

    tbody.querySelectorAll("[data-void-tx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await FintrackAPI.voidTransaction(Number(btn.dataset.voidTx), "Anulación manual desde interfaz");
          toast("Transacción anulada y saldo revertido exactamente.");
          await preloadCatalogs();
          await loadTransactions();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  // 4. Presupuestos
  async function loadBudgets() {
    const data = await FintrackAPI.getBudgets();
    document.getElementById("budgets-period-meta").textContent = `Periodo ${data.period} · Gasto total: ${data.total_expenses_formatted}`;
    const list = document.getElementById("budgets-list");
    if (!data.budgets.length) {
      list.innerHTML = `<div class="muted">No hay presupuestos configurados para este mes.</div>`;
      return;
    }
    list.innerHTML = data.budgets
      .map(
        (b) => `
      <div class="item-card">
        <div class="item-header">
          <strong>${esc(b.category_name)}</strong>
          <span class="badge b-${esc(b.status)}">${esc(b.status)} (${b.execution_pct}%)</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill ${esc(b.status)}" style="width:${Math.min(100, b.execution_pct)}%"></div>
        </div>
        <div class="muted xs">
          Gastado: <strong>${esc(b.spent_formatted)}</strong> / Límite: <strong>${esc(b.limit_formatted)}</strong> · Disponible: <strong>${esc(b.remaining_formatted)}</strong>
        </div>
      </div>`
      )
      .join("");
  }

  // 5. Flujo de Caja & Obligaciones
  async function loadCashflowAndObligations() {
    const [cf, ob] = await Promise.all([FintrackAPI.monthlyCashflow(6), FintrackAPI.listObligations()]);
    document.getElementById("cashflow-tbody").innerHTML = cf.series
      .map(
        (r) => `
      <tr>
        <td><strong>${esc(r.period)}</strong></td>
        <td style="color:var(--green);">${esc(r.inflows_formatted)}</td>
        <td style="color:var(--red);">${esc(r.outflows_formatted)}</td>
        <td><strong>${esc(r.net_formatted)}</strong></td>
        <td style="font-family:var(--font-mono);">${esc(r.cumulative_formatted)}</td>
        <td>${r.savings_rate_pct}%</td>
      </tr>`
      )
      .join("");

    document.getElementById("obligations-summary-meta").textContent = `Deuda pendiente: ${ob.total_remaining_formatted}`;
    document.getElementById("obligations-list").innerHTML = ob.obligations
      .map(
        (o) => `
      <div class="item-card">
        <div class="item-header">
          <strong>${esc(o.title)} (${esc(o.creditor)})</strong>
          <span class="badge b-${esc(o.urgency)}">${esc(o.urgency)} · Vence ${esc(o.due_date)}</span>
        </div>
        <div class="muted xs">
          Pendiente: <strong>${esc(o.remaining_formatted)}</strong> · Cuota: <strong>${esc(o.installment_formatted)}</strong> (${o.paid_installments}/${o.total_installments} cuotas)
        </div>
        ${
          o.status !== "paid"
            ? `<button class="btn btn-secondary btn-sm" style="margin-top:0.5rem;" data-pay-ob="${o.id}" data-pay-amt="${o.installment_amount}">Registrar Pago de Cuota</button>`
            : ""
        }
      </div>`
      )
      .join("");

    document.querySelectorAll("[data-pay-ob]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const accId = state.accounts[0]?.id || null;
          await FintrackAPI.payObligation(Number(btn.dataset.payOb), {
            amount: btn.dataset.payAmt,
            account_id: accId,
            notes: "Pago de cuota desde calendario FINTRACK",
          });
          toast("Pago de cuota registrado y saldo actualizado.");
          await preloadCatalogs();
          await loadCashflowAndObligations();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  // 6. Inteligencia Financiera
  async function loadAnalytics() {
    const data = await FintrackAPI.analyticsOverview();
    const p = data.projection;
    document.getElementById("proj-model-meta").textContent =
      `Modelo: ${p.model} · Periodo analizado: ${p.analyzed_period.from} a ${p.analyzed_period.to} · Incertidumbre relativa: ${p.uncertainty.relative_uncertainty_pct}% (Confianza ${p.uncertainty.confidence_level_pct}%)`;

    document.getElementById("proj-assumptions").innerHTML =
      `<strong>Supuestos y Transparencia:</strong><ul style="padding-left:1.2rem; margin-top:0.3rem;">${p.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>`;

    document.getElementById("projections-tbody").innerHTML = p.projections
      .map(
        (r) => `
      <tr>
        <td><strong>${esc(r.period)}</strong></td>
        <td>${esc(r.projected_income_formatted)}</td>
        <td>${esc(r.projected_expenses_formatted)}</td>
        <td><strong>${esc(r.projected_net_formatted)}</strong><div class="muted xs">Rango: ${esc(r.net_lower_bound)} a ${esc(r.net_upper_bound)}</div></td>
        <td style="font-family:var(--font-mono);">${esc(r.projected_cumulative_formatted)}</td>
      </tr>`
      )
      .join("");

    document.getElementById("atypical-list").innerHTML = data.atypical_expenses.length
      ? data.atypical_expenses
          .map(
            (a) => `
          <div class="item-card">
            <div class="item-header"><strong>${esc(a.description)}</strong><span class="badge b-exceeded">${a.ratio_to_category_mean}x promedio</span></div>
            <p class="muted xs">${esc(a.reason)} (${esc(a.tx_date)})</p>
          </div>`
          )
          .join("")
      : `<div class="muted">No se detectaron gastos atípicos significativos.</div>`;

    document.getElementById("growth-list").innerHTML = data.category_growth
      .map(
        (g) => `
      <div class="item-card">
        <div class="item-header">
          <strong>${esc(g.category)}</strong>
          <span class="badge ${g.growth_pct > 15 ? "b-exceeded" : g.growth_pct < 0 ? "b-ok" : "b-transfer"}">${g.growth_pct >= 0 ? "+" : ""}${g.growth_pct}%</span>
        </div>
        <div class="muted xs">Actual: ${esc(g.current_formatted)} · Anterior: ${esc(g.previous_formatted)} (Δ ${esc(g.delta_formatted)})</div>
      </div>`
      )
      .join("");

    document.getElementById("savings-trend-meta").textContent =
      `Ahorro promedio: ${data.savings_trend.average_savings_rate_pct}% (tendencia ${data.savings_trend.direction})`;

    document.getElementById("recommendations-list").innerHTML = data.recommendations
      .map(
        (r) => `
      <div class="item-card">
        <div class="item-header"><strong>${esc(r.area)}</strong><span class="badge ${r.priority === "high" ? "b-exceeded" : r.priority === "medium" ? "b-warning" : "b-ok"}">${esc(r.priority)}</span></div>
        <p>${esc(r.recommendation)}</p>
      </div>`
      )
      .join("");
  }

  // 7. Asistente Financiero IA
  async function loadAssistant() {
    const res = await FintrackAPI.assistantSuggestions();
    const box = document.getElementById("assistant-suggestions");
    box.innerHTML = (res.suggestions || [])
      .map((q) => `<button type="button" class="pill-btn" data-ask-q="${esc(q)}">${esc(q)}</button>`)
      .join("");
    box.querySelectorAll("[data-ask-q]").forEach((btn) => {
      btn.addEventListener("click", () => sendAssistantQuestion(btn.dataset.askQ));
    });
  }

  async function sendAssistantQuestion(q) {
    const chat = document.getElementById("chat-messages");
    chat.innerHTML += `<div class="chat-msg user">${esc(q)}</div>`;
    try {
      const res = await FintrackAPI.askAssistant(q);
      chat.innerHTML += `<div class="chat-msg bot">${esc(res.answer)}<div class="muted xs" style="margin-top:0.4rem;">Fuentes reales consultadas: ${esc((res.data_sources || []).join(", "))}</div></div>`;
    } catch (err) {
      chat.innerHTML += `<div class="chat-msg bot" style="color:var(--red);">${esc(err.message)}</div>`;
    }
    chat.scrollTop = chat.scrollHeight;
  }

  // 8. Perfil
  function loadProfile() {
    if (!state.user) return;
    document.getElementById("prof-fullname").value = state.user.full_name;
    document.getElementById("prof-business").value = state.user.business_name || "";
    document.getElementById("prof-currency").value = state.user.currency;
    document.getElementById("prof-locale").value = state.user.locale;
  }

  // Listeners
  document.addEventListener("DOMContentLoaded", async () => {
    document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const isReg = btn.dataset.authTab === "register";
        document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b === btn));
        document.getElementById("login-form").classList.toggle("hidden", isReg);
        document.getElementById("register-form").classList.toggle("hidden", !isReg);
      });
    });

    document.querySelectorAll(".pill-btn[data-user]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("login-username").value = btn.dataset.user;
        document.getElementById("login-password").value = btn.dataset.pass;
      });
    });

    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = document.getElementById("auth-error");
      errEl.classList.add("hidden");
      try {
        const res = await FintrackAPI.login(
          document.getElementById("login-username").value.trim(),
          document.getElementById("login-password").value
        );
        FintrackAPI.setToken(res.access_token);
        await enterApp(res.user);
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    });

    document.getElementById("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await FintrackAPI.register({
          full_name: document.getElementById("reg-fullname").value.trim(),
          username: document.getElementById("reg-username").value.trim(),
          email: document.getElementById("reg-email").value.trim(),
          password: document.getElementById("reg-password").value,
          currency: document.getElementById("reg-currency").value,
          profile_type: document.getElementById("reg-profile-type").value,
        });
        FintrackAPI.setToken(res.access_token);
        await enterApp(res.user);
      } catch (err) {
        toast(err.message, true);
      }
    });

    document.getElementById("logout-btn").addEventListener("click", async () => {
      try { await FintrackAPI.logout(); } catch {}
      leaveApp();
    });

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    document.getElementById("refresh-btn").addEventListener("click", loadActiveView);

    document.getElementById("export-excel-btn").addEventListener("click", async () => {
      try {
        await FintrackAPI.downloadFile("/reports/export/excel", "fintrack_informe.xlsx");
        toast("Informe Excel descargado.");
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("export-pdf-btn").addEventListener("click", async () => {
      try {
        await FintrackAPI.downloadFile("/reports/export/pdf", "fintrack_informe.pdf");
        toast("Informe PDF descargado.");
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("tx-type").addEventListener("change", syncTxCategoryOptions);
    document.getElementById("tx-filter-btn").addEventListener("click", loadTransactions);

    document.getElementById("create-account-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await FintrackAPI.createAccount({
          name: document.getElementById("acc-name").value.trim(),
          account_type: document.getElementById("acc-type").value,
          institution: document.getElementById("acc-institution").value.trim() || null,
          initial_balance: document.getElementById("acc-initial").value,
        });
        toast("Cuenta creada correctamente.");
        e.target.reset();
        await loadAccounts();
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("adjustment-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await FintrackAPI.registerAdjustment(Number(document.getElementById("adj-account-id").value), {
          delta_amount: document.getElementById("adj-delta").value,
          reason: document.getElementById("adj-reason").value.trim(),
        });
        toast("Ajuste contable registrado con historial.");
        e.target.reset();
        await loadAccounts();
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("create-tx-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const type = document.getElementById("tx-type").value;
      const tagsRaw = document.getElementById("tx-tags").value;
      try {
        await FintrackAPI.createTransaction({
          tx_type: type,
          account_id: Number(document.getElementById("tx-account").value),
          destination_account_id: type === "transfer" ? Number(document.getElementById("tx-dest-account").value) : null,
          category_id: type === "transfer" ? null : Number(document.getElementById("tx-category").value || 0) || null,
          amount: document.getElementById("tx-amount").value,
          tx_date: document.getElementById("tx-date").value,
          description: document.getElementById("tx-desc").value.trim(),
          tags: tagsRaw ? tagsRaw.split(",").map((t) => t.trim()).filter(Boolean) : [],
        });
        toast("Transacción registrada y saldo actualizado.");
        document.getElementById("tx-desc").value = "";
        document.getElementById("tx-amount").value = "";
        await preloadCatalogs();
        await loadTransactions();
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("budget-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const now = new Date();
      const catVal = document.getElementById("bud-category").value;
      try {
        await FintrackAPI.upsertBudget({
          year: now.getFullYear(),
          month: now.getMonth() + 1,
          category_id: catVal ? Number(catVal) : null,
          limit_amount: document.getElementById("bud-limit").value,
          alert_threshold_pct: document.getElementById("bud-threshold").value,
        });
        toast("Presupuesto mensual actualizado.");
        await loadBudgets();
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("obligation-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await FintrackAPI.createObligation({
          title: document.getElementById("ob-title").value.trim(),
          creditor: document.getElementById("ob-creditor").value.trim(),
          obligation_type: document.getElementById("ob-type").value,
          total_amount: document.getElementById("ob-total").value,
          installment_amount: document.getElementById("ob-installment").value,
          total_installments: Number(document.getElementById("ob-count").value),
          due_date: document.getElementById("ob-due").value,
        });
        toast("Obligación registrada en el calendario.");
        e.target.reset();
        await loadCashflowAndObligations();
      } catch (err) { toast(err.message, true); }
    });

    document.getElementById("assistant-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = document.getElementById("assistant-input");
      const q = input.value.trim();
      if (!q) return;
      input.value = "";
      await sendAssistantQuestion(q);
    });

    document.getElementById("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const updated = await FintrackAPI.updateProfile({
          full_name: document.getElementById("prof-fullname").value.trim(),
          business_name: document.getElementById("prof-business").value.trim(),
          currency: document.getElementById("prof-currency").value,
          locale: document.getElementById("prof-locale").value.trim(),
        });
        state.user = updated;
        document.getElementById("chip-meta").textContent = `${updated.role} · ${updated.currency} (${updated.locale})`;
        toast("Perfil y configuración de moneda actualizados.");
      } catch (err) { toast(err.message, true); }
    });

    if (FintrackAPI.getToken()) {
      try {
        const user = await FintrackAPI.me();
        await enterApp(user);
      } catch {
        leaveApp();
      }
    }
  });
})();
