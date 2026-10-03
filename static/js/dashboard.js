/* ==========================================================
   CareerCompass — Student Dashboard Module (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  const data = window.__DASHBOARD_DATA__ || {};

  // ---------- Toast ----------
  const toast = document.getElementById("toast");
  function showToast(message) {
    toast.textContent = message;
    toast.className = "toast show";
    setTimeout(() => { toast.className = "toast"; }, 2400);
  }

  // ---------- "Coming soon" elements (nav items + inline links) ----------
  document.querySelectorAll("[data-soon]").forEach((item) => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      const feat = item.dataset.soon;
      const msg = feat.includes("Coming Soon") ? feat : `${feat} — Coming Soon`;
      showToast(msg);
    });
  });

  // Notification bell is now a real link to /notifications — no JS needed.

  // ---------- Application Activity Chart (real, server-scoped data) ----------
  const ctx = document.getElementById("applicationChart");
  const chart = data.chart;
  function drawCanvasFallback(canvas, chartData) {
    const width = Math.max(canvas.clientWidth || 600, 320);
    const height = 260;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    canvas.style.height = `${height}px`;
    const draw = canvas.getContext("2d");
    draw.scale(ratio, ratio);
    const padding = { top: 18, right: 20, bottom: 34, left: 30 };
    const innerWidth = width - padding.left - padding.right;
    const innerHeight = height - padding.top - padding.bottom;
    const values = [...(chartData.applications || []), ...(chartData.interviews || [])];
    const max = Math.max(1, ...values);
    draw.strokeStyle = "#F1F5F9";
    draw.fillStyle = "#64748B";
    draw.font = "12px Roboto, sans-serif";
    for (let line = 0; line <= 4; line += 1) {
      const y = padding.top + (innerHeight * line / 4);
      draw.beginPath(); draw.moveTo(padding.left, y); draw.lineTo(width - padding.right, y); draw.stroke();
      draw.fillText(String(Math.round(max - (max * line / 4))), 2, y + 4);
    }
    const point = (value, index, count) => ({
      x: padding.left + (count > 1 ? innerWidth * index / (count - 1) : innerWidth / 2),
      y: padding.top + innerHeight - (value / max) * innerHeight,
    });
    const plot = (valuesToPlot, color) => {
      draw.strokeStyle = color; draw.lineWidth = 3; draw.lineJoin = "round";
      draw.beginPath();
      valuesToPlot.forEach((value, index) => {
        const position = point(value, index, valuesToPlot.length);
        if (index) draw.lineTo(position.x, position.y); else draw.moveTo(position.x, position.y);
      });
      draw.stroke();
      valuesToPlot.forEach((value, index) => { const position = point(value, index, valuesToPlot.length); draw.fillStyle = color; draw.beginPath(); draw.arc(position.x, position.y, 3, 0, Math.PI * 2); draw.fill(); });
    };
    plot(chartData.applications || [], "#10B981");
    plot(chartData.interviews || [], "#F59E0B");
    (chartData.labels || []).forEach((label, index, labels) => { const position = point(0, index, labels.length); draw.fillStyle = "#64748B"; draw.fillText(label, position.x - 10, height - 10); });
  }

  if (ctx && window.Chart && chart) {
    new Chart(ctx, {
      type: "line",
      data: {
        labels: chart.labels || [],
        datasets: [
          {
            label: "Applications",
            data: chart.applications || [],
            borderColor: "#10B981",
            backgroundColor: "rgba(16,185,129,0.08)",
            tension: 0.45,
            fill: true,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 3,
          },
          {
            label: "Interviews",
            data: chart.interviews || [],
            borderColor: "#F59E0B",
            backgroundColor: "rgba(245,158,11,0.06)",
            tension: 0.45,
            fill: true,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderWidth: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "#0F172A",
            padding: 10,
            cornerRadius: 8,
            titleFont: { family: "Roboto" },
            bodyFont: { family: "Roboto" },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { color: "#64748B", font: { size: 12 } },
          },
          y: {
            beginAtZero: true,
            grid: { color: "#F1F5F9" },
            ticks: { color: "#64748B", font: { size: 12 }, precision: 0 },
          },
        },
      },
    });
  } else if (ctx && chart) {
    drawCanvasFallback(ctx, chart);
  }

})();
