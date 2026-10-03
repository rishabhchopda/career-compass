/* ==========================================================
   CareerCompass — Resume AI Client Logic (Matching Screenshot 1)
   ========================================================== */

(() => {
  "use strict";

  const RADIUS = 58;
  const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

  function setProgressRing(percent) {
    const ring = document.getElementById("raiScoreRingFill");
    if (!ring) return;
    const p = Math.max(0, Math.min(100, percent));
    const offset = CIRCUMFERENCE - (p / 100) * CIRCUMFERENCE;
    ring.style.strokeDasharray = `${CIRCUMFERENCE} ${CIRCUMFERENCE}`;
    ring.style.strokeDashoffset = offset;

    if (p >= 80) ring.style.stroke = "#10B981";
    else if (p >= 65) ring.style.stroke = "#F59E0B";
    else ring.style.stroke = "#EF4444";
  }

  function getMetricColorClass(score) {
    if (score >= 80) return "emerald";
    if (score >= 65) return "amber";
    return "coral";
  }

  function renderMetric(idPrefix, score) {
    const valEl = document.getElementById(`${idPrefix}Val`);
    const fillEl = document.getElementById(`${idPrefix}Fill`);
    if (valEl) valEl.textContent = score;
    if (fillEl) {
      fillEl.style.width = `${score}%`;
      fillEl.className = `rai-metric-fill ${getMetricColorClass(score)}`;
    }
  }

  function renderSuggestionCard(item) {
    const card = document.createElement("div");
    card.className = `rai-card ${item.type || 'info'}`;

    const isPositive = (item.type || "").startsWith("positive");
    const iconChar = isPositive ? "✓" : "!";

    card.innerHTML = `
      <div class="rai-card-icon">${iconChar}</div>
      <div class="rai-card-body">
        <div class="rai-card-title">${item.title || ''}</div>
        <div class="rai-card-desc">${item.description || ''}</div>
      </div>
    `;
    return card;
  }

  async function loadResumeAIAnalysis() {
    const urlParams = new URLSearchParams(window.location.search);
    const jobId = urlParams.get("job_id");
    let apiUrl = "/api/resume-ai/analysis";
    if (jobId) {
      apiUrl += `?job_id=${encodeURIComponent(jobId)}`;
    }

    const container = document.getElementById("raiContent");
    const emptyCard = document.getElementById("raiEmptyCard");

    try {
      const res = await fetch(apiUrl);
      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        if (container) container.style.display = "none";
        if (emptyCard) {
          emptyCard.style.display = "block";
          if (errorData.message) {
            const descEl = emptyCard.querySelector(".rai-empty-desc");
            if (descEl) descEl.textContent = errorData.message;
            const titleEl = emptyCard.querySelector(".rai-empty-title");
            if (titleEl && errorData.message.includes("could not be parsed")) {
              titleEl.textContent = "Resume Unparseable";
            }
          }
        }
        return;
      }

      const data = await res.json();
      if (!data.success || !data.analysis) {
        if (container) container.style.display = "none";
        if (emptyCard) emptyCard.style.display = "block";
        return;
      }

      const ai = data.analysis;
      if (emptyCard) emptyCard.style.display = "none";
      if (container) container.style.display = "grid";

      // 1. Overall Score & Ring
      const scoreNum = document.getElementById("raiOverallScore");
      const catLabel = document.getElementById("raiCategoryLabel");
      const percLabel = document.getElementById("raiPercentileLabel");

      if (scoreNum) scoreNum.textContent = ai.overall_score;
      if (catLabel) catLabel.textContent = ai.category_label || "Overall Score";
      if (percLabel) percLabel.textContent = ai.percentile_label || "";

      setProgressRing(ai.overall_score);

      // 2. Metrics Breakdown
      const m = ai.metrics || {};
      renderMetric("raiAts", m.ats_compatibility ?? 0);
      renderMetric("raiKw", m.keyword_density ?? 0);
      renderMetric("raiCq", m.content_quality ?? 0);
      renderMetric("raiImp", m.impact_statements ?? 0);
      renderMetric("raiFmt", m.formatting ?? 0);

      // 3. Improvement Suggestions Stack
      const stack = document.getElementById("raiSuggestionStack");
      if (stack) {
        stack.innerHTML = "";
        const suggestions = ai.suggestions || [];
        if (suggestions.length === 0) {
          stack.appendChild(renderSuggestionCard({
            type: "positive",
            title: "Great Job! No Critical Issues Found",
            description: "Your resume meets standard ATS criteria and section completeness rules.",
          }));
        } else {
          suggestions.forEach((item) => {
            stack.appendChild(renderSuggestionCard(item));
          });
        }
      }
    } catch (err) {
      if (container) container.style.display = "none";
      if (emptyCard) emptyCard.style.display = "block";
    }
  }

  document.addEventListener("DOMContentLoaded", loadResumeAIAnalysis);
})();
