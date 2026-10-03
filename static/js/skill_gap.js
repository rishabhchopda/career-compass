/* ==========================================================
   CareerCompass — Skill Gap Client Script (Screenshot 1 Reference)
   ========================================================== */

(() => {
  "use strict";

  document.addEventListener("DOMContentLoaded", () => {
    loadSkillGapAnalysis();
  });

  async function loadSkillGapAnalysis() {
    const mainEl = document.getElementById("skillGapMain");
    const loadingEl = document.getElementById("skillGapLoading");
    const emptyResumeEl = document.getElementById("emptyStateResume");
    const emptyJobsEl = document.getElementById("emptyStateJobs");

    try {
      const response = await fetch("/api/skill-gap");
      if (!response.ok) {
        if (response.status === 401) {
          window.location.href = "/login";
          return;
        }
        throw new Error(`API returned status ${response.status}`);
      }

      const data = await response.json();
      if (loadingEl) loadingEl.style.display = "none";

      if (!data.has_resume) {
        if (emptyResumeEl) emptyResumeEl.style.display = "block";
        if (emptyJobsEl) emptyJobsEl.style.display = "none";
        if (mainEl) mainEl.style.display = "none";
        return;
      }

      if (!data.has_relevant_jobs) {
        if (emptyJobsEl) emptyJobsEl.style.display = "block";
        if (emptyResumeEl) emptyResumeEl.style.display = "none";
        if (mainEl) mainEl.style.display = "none";
        return;
      }

      // Show Main Layout
      if (emptyResumeEl) emptyResumeEl.style.display = "none";
      if (emptyJobsEl) emptyJobsEl.style.display = "none";
      if (mainEl) mainEl.style.display = "block";

      // Render Target Role
      const roleSpan = document.getElementById("targetRoleSpan");
      if (roleSpan) roleSpan.textContent = data.target_role || "Target Roles";

      // Render Comparison Chart
      renderComparisonChart(data.skill_comparison || []);

      // Render Priority Skills
      renderPrioritySkills(data.skill_priorities || []);

      // Render You Already Excel
      renderExcelSkills(data.you_already_excel || []);

    } catch (err) {
      console.error("Failed to load skill gap analysis:", err);
      if (loadingEl) loadingEl.style.display = "none";
      if (emptyJobsEl) emptyJobsEl.style.display = "block";
    }
  }

  function renderComparisonChart(skills) {
    const chartContainer = document.getElementById("skillsComparisonChart");
    if (!chartContainer) return;
    chartContainer.innerHTML = "";

    if (!skills || skills.length === 0) {
      chartContainer.innerHTML = `<p style="color:#64748B; font-size:14px;">No skills available for comparison.</p>`;
      return;
    }

    skills.forEach(item => {
      const row = document.createElement("div");
      row.className = "sg-chart-row";

      const evidencePct = Math.max(0, Math.min(100, item.resume_evidence || 0));
      const requiredPct = Math.max(0, Math.min(100, item.required_score || 0));

      row.innerHTML = `
        <div class="sg-skill-label" title="${escapeHtml(item.skill_name)}">${escapeHtml(item.skill_name)}</div>
        <div class="sg-bars-container">
          <div class="sg-bar-track" title="Your Level: ${evidencePct}">
            <div class="sg-bar-fill green" style="width: ${evidencePct}%;"></div>
          </div>
          <div class="sg-bar-track" title="Required: ${requiredPct}">
            <div class="sg-bar-fill yellow" style="width: ${requiredPct}%;"></div>
          </div>
        </div>
      `;
      chartContainer.appendChild(row);
    });

    // Add Axis Ticks
    const axis = document.createElement("div");
    axis.className = "sg-chart-axis";
    axis.innerHTML = `
      <div></div>
      <div class="sg-axis-ticks">
        <span>0</span>
        <span>25</span>
        <span>50</span>
        <span>75</span>
        <span>100</span>
      </div>
    `;
    chartContainer.appendChild(axis);
  }

  function renderPrioritySkills(priorities) {
    const listContainer = document.getElementById("prioritySkillsList");
    if (!listContainer) return;
    listContainer.innerHTML = "";

    if (!priorities || priorities.length === 0) {
      listContainer.innerHTML = `<p style="color:#64748B; font-size:13.5px; margin:0;">Great job! You have no missing skill gaps for your active target roles.</p>`;
      return;
    }

    priorities.forEach(item => {
      const itemEl = document.createElement("div");
      itemEl.className = "sg-priority-item";

      const currentVal = item.resume_evidence || 0;
      const requiredVal = item.required_score || 100;
      const fillPct = Math.max(0, Math.min(100, Math.round((currentVal / requiredVal) * 100)));

      itemEl.innerHTML = `
        <div class="sg-priority-header">
          <span class="sg-priority-name">${escapeHtml(item.skill_name)}</span>
          <span class="sg-priority-pts">${item.gap_pts} pts</span>
        </div>
        <div class="sg-priority-track">
          <div class="sg-priority-fill" style="width: ${fillPct}%;"></div>
        </div>
        <div class="sg-priority-subtext">${currentVal} / ${requiredVal} required</div>
      `;
      listContainer.appendChild(itemEl);
    });
  }

  function renderExcelSkills(excelItems) {
    const badgesContainer = document.getElementById("excelSkillsList");
    if (!badgesContainer) return;
    badgesContainer.innerHTML = "";

    if (!excelItems || excelItems.length === 0) {
      badgesContainer.innerHTML = `<p style="color:#047857; font-size:13px; margin:0;">Upload skills to see areas where you excel.</p>`;
      return;
    }

    excelItems.forEach(item => {
      const badge = document.createElement("div");
      badge.className = "sg-excel-badge";
      badge.textContent = item.skill_name;
      badgesContainer.appendChild(badge);
    });
  }

  function escapeHtml(str) {
    if (!str) return "";
    return str.replace(/[&<>"']/g, match => {
      const map = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;",
      };
      return map[match];
    });
  }
})();
