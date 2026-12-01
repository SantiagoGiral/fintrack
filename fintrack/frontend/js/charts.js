/**
 * Gráficos interactivos de FINTRACK (Chart.js + fallback Canvas offline).
 */
window.FintrackCharts = (() => {
  const instances = {};

  function destroy(id) {
    if (instances[id]) {
      instances[id].destroy();
      delete instances[id];
    }
  }

  function renderDashboard(summary) {
    const hist = summary.monthly_cashflow || [];
    const proj = summary.projections || [];
    const cats = summary.top_expense_categories || [];

    if (typeof window.Chart === "undefined") {
      return;
    }

    const labels = [...hist.map((h) => h.period), ...proj.map((p) => `${p.period} (Est.)`)];
    const incomeSeries = [
      ...hist.map((h) => Number(h.inflows)),
      ...proj.map((p) => Number(p.projected_income)),
    ];
    const expenseSeries = [
      ...hist.map((h) => Number(h.outflows)),
      ...proj.map((p) => Number(p.projected_expenses)),
    ];
    const cumulativeSeries = [
      ...hist.map((h) => Number(h.cumulative_balance)),
      ...proj.map((p) => Number(p.projected_cumulative_balance)),
    ];

    // 1. Flujo de Caja + Proyección
    destroy("chart-cashflow");
    instances["chart-cashflow"] = new Chart(document.getElementById("chart-cashflow"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Ingresos", data: incomeSeries, backgroundColor: "#10b981", borderRadius: 5 },
          { label: "Gastos", data: expenseSeries, backgroundColor: "#ef4444", borderRadius: 5 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true } },
      },
    });

    // 2. Categorías de mayor consumo
    destroy("chart-categories");
    instances["chart-categories"] = new Chart(document.getElementById("chart-categories"), {
      type: "doughnut",
      data: {
        labels: cats.length ? cats.map((c) => c.category) : ["Sin gastos"],
        datasets: [
          {
            data: cats.length ? cats.map((c) => Number(c.amount)) : [1],
            backgroundColor: ["#ef4444", "#8b5cf6", "#f97316", "#3b82f6", "#f59e0b", "#06b6d4", "#ec4899"],
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });

    // 3. Saldo acumulado histórico + proyectado
    destroy("chart-cumulative");
    instances["chart-cumulative"] = new Chart(document.getElementById("chart-cumulative"), {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: `Saldo Acumulado (${summary.currency})`,
            data: cumulativeSeries,
            borderColor: "#0284c7",
            backgroundColor: "rgba(2, 132, 199, 0.14)",
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
      },
    });
  }

  return { renderDashboard };
})();
