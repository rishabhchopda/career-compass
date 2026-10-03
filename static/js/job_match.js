/* ==========================================================
   CareerCompass — Job Match Module Client Logic
   ========================================================== */

(() => {
  "use strict";

  const bannerFileName = document.getElementById("resumeFileName");
  const refreshBtn = document.getElementById("refreshMatchesBtn");

  const noResumeState = document.getElementById("noResumeState");
  const noJobsState = document.getElementById("noJobsState");
  const loadingEl = document.getElementById("jobMatchLoading");

  const resultsHeader = document.getElementById("matchResultsHeader");
  const resultsCount = document.getElementById("matchResultsCount");
  const matchGrid = document.getElementById("jobMatchGrid");
  const toastEl = document.getElementById("toast");

  function showToast(message, type = "success") {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `toast show ${type}`;
    setTimeout(() => { toastEl.className = "toast"; }, 2600);
  }

  function escapeHtml(s) {
    const div = document.createElement("div");
    div.textContent = s == null ? "" : String(s);
    return div.innerHTML;
  }

  function getBgColorClass(name) {
    if (!name) return "bg-0";
    let hash = 0;
    for (let i = 0; i < name.length; i++) hash += name.charCodeAt(i);
    return `bg-${hash % 5}`;
  }

  function formatRelativeTime(isoString) {
    if (!isoString) return "";
    const isoUtc = isoString.endsWith("Z") ? isoString : isoString + "Z";
    const then = new Date(isoUtc);
    const now = new Date();
    const diffMs = now - then;
    const diffSec = Math.floor(diffMs / 1000);
    const diffMin = Math.floor(diffSec / 60);
    const diffHr = Math.floor(diffMin / 60);
    const diffDay = Math.floor(diffHr / 24);

    if (diffSec < 60) return "Just now";
    if (diffMin < 60) return `${diffMin}m ago`;
    if (diffHr < 24) return `${diffHr}h ago`;
    if (diffDay === 1) return "1d ago";
    if (diffDay < 7) return `${diffDay}d ago`;
    return then.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function renderMatchCards(matches) {
    matchGrid.innerHTML = "";

    if (!matches || matches.length === 0) {
      matchGrid.style.display = "none";
      resultsHeader.style.display = "none";
      noJobsState.style.display = "block";
      return;
    }

    noJobsState.style.display = "none";
    resultsHeader.style.display = "flex";
    matchGrid.style.display = "grid";
    resultsCount.textContent = `${matches.length} job${matches.length === 1 ? "" : "s"} ranked by match score`;

    matches.forEach((item) => {
      const job = item.job;
      const match = item.match;

      const card = document.createElement("div");
      card.className = "match-card";

      const score = match.overall_match_percentage || 0;
      let scoreClass = "low";
      if (score >= 80) scoreClass = "high";
      else if (score >= 60) scoreClass = "medium";

      const companyInitial = (job.company_name || "?").charAt(0).toUpperCase();
      const bgClass = getBgColorClass(job.company_name);
      const isSaved = Boolean(job.is_saved);
      const isApplied = Boolean(job.is_applied);

      const compScores = match.hybrid_component_scores || match.component_scores || {};
      const skillsScore = compScores.skills && compScores.skills.score != null ? `${Math.round(compScores.skills.score)}%` : "N/A";
      const expScore = compScores.experience && compScores.experience.score != null ? `${Math.round(compScores.experience.score)}%` : "N/A";
      const eduScore = compScores.education && compScores.education.score != null ? `${Math.round(compScores.education.score)}%` : "N/A";
      const projScore = compScores.projects && compScores.projects.score != null ? `${Math.round(compScores.projects.score)}%` : "N/A";

      const missingSkills = (match.skills_breakdown && match.skills_breakdown.missing_required) || [];
      const whyMatches = match.why_this_matches || "Matching evaluation completed.";

      const isRemote = (job.job_type && job.job_type.toLowerCase().includes("remote")) ||
                       (job.location && job.location.toLowerCase().includes("remote"));

      let skillsList = [];
      if (job.skills) {
        skillsList = job.skills.split(",").map(s => s.trim()).filter(Boolean).slice(0, 3);
      }

      card.innerHTML = `
        <div>
          <div class="match-card-top">
            <div style="display:flex; align-items:flex-start; gap:12px;">
              <div class="company-logo-circle ${bgClass}">${escapeHtml(companyInitial)}</div>
              <div>
                <h3 class="match-job-title">${escapeHtml(job.title)}</h3>
                <p class="match-company-name">${escapeHtml(job.company_name)}</p>
              </div>
            </div>
            <span class="match-score-pill ${scoreClass}">${score}% match</span>
          </div>

          <div class="match-meta-row">
            ${job.location ? `<span>📍 ${escapeHtml(job.location)}</span>` : ""}
            ${job.salary ? `<span>💰 ${escapeHtml(job.salary)}</span>` : ""}
            <span>🕒 ${formatRelativeTime(job.created_at)}</span>
          </div>

          <div class="match-tags-row">
            ${isRemote ? `<span class="match-tag remote">Remote</span>` : ""}
            ${job.job_type ? `<span class="match-tag">${escapeHtml(job.job_type)}</span>` : ""}
            ${skillsList.map(sk => `<span class="match-tag">${escapeHtml(sk)}</span>`).join("")}
          </div>

          <!-- Breakdown Grid -->
          <div class="component-scores-grid">
            <div class="comp-score-item">
              <span class="comp-name">Skills Match</span>
              <span class="comp-val">${skillsScore}</span>
            </div>
            <div class="comp-score-item">
              <span class="comp-name">Experience Match</span>
              <span class="comp-val">${expScore}</span>
            </div>
            <div class="comp-score-item">
              <span class="comp-name">Education Match</span>
              <span class="comp-val">${eduScore}</span>
            </div>
            <div class="comp-score-item">
              <span class="comp-name">Projects Match</span>
              <span class="comp-val">${projScore}</span>
            </div>
          </div>

          <!-- Why it matches -->
          <div class="why-match-box">
            <strong>Why it matches:</strong> ${escapeHtml(whyMatches)}
          </div>

          <!-- Missing skills -->
          ${missingSkills.length > 0 ? `
            <div class="missing-skills-box">
              <span class="missing-label">Missing skills:</span>
              <div class="missing-chips-row">
                ${missingSkills.slice(0, 4).map(sk => `<span class="missing-chip">${escapeHtml(sk)}</span>`).join("")}
              </div>
            </div>
          ` : ""}
        </div>

        <div class="match-actions-row">
          <button class="match-btn-apply ${isApplied ? 'applied' : ''}" data-job-id="${job.id}" ${isApplied ? 'disabled' : ''}>
            ${isApplied ? 'Applied' : 'Apply Now'}
          </button>
          <button class="match-btn-icon job-save-btn ${isSaved ? 'saved' : ''}" data-job-id="${job.id}" data-saved="${isSaved}" title="${isSaved ? 'Saved' : 'Save Job'}">
            <svg viewBox="0 0 24 24" fill="${isSaved ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><path d="M6 2h12a1 1 0 011 1v18l-7-4-7 4V3a1 1 0 011-1z"/></svg>
          </button>
          <a href="/jobs/${job.id}" class="match-btn-icon" title="View Job Details">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6M15 3h6v6M10 14L21 3"/></svg>
          </a>
        </div>
      `;
      matchGrid.appendChild(card);
    });
  }

  async function loadJobMatches() {
    loadingEl.style.display = "grid";
    matchGrid.style.display = "none";
    resultsHeader.style.display = "none";
    noResumeState.style.display = "none";
    noJobsState.style.display = "none";

    try {
      const res = await fetch("/api/job-match");
      const data = await res.json();

      if (!data.has_resume) {
        if (bannerFileName) bannerFileName.textContent = "No active resume";
        noResumeState.style.display = "block";
        return;
      }

      if (data.resume_info && data.resume_info.original_filename) {
        if (bannerFileName) bannerFileName.textContent = data.resume_info.original_filename;
      }

      renderMatchCards(data.matches || []);
    } catch (err) {
      showToast("Could not calculate job matches. Please try again.", "error");
    } finally {
      loadingEl.style.display = "none";
    }
  }

  async function toggleSaveJob(btn) {
    const jobId = btn.dataset.jobId;
    const currentlySaved = btn.dataset.saved === "true";
    const endpoint = currentlySaved ? `/api/jobs/${jobId}/unsave` : `/api/jobs/${jobId}/save`;

    btn.disabled = true;
    try {
      const res = await fetch(endpoint, { method: "POST" });
      const data = await res.json();
      if (data.success) {
        const newSavedState = !currentlySaved;
        btn.dataset.saved = String(newSavedState);
        if (newSavedState) {
          btn.classList.add("saved");
          btn.querySelector("svg").setAttribute("fill", "currentColor");
          showToast("Job saved to your Saved Jobs!");
        } else {
          btn.classList.remove("saved");
          btn.querySelector("svg").setAttribute("fill", "none");
          showToast("Job removed from Saved Jobs.");
        }
      } else {
        showToast(data.message || "Failed to update saved status.", "error");
      }
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      btn.disabled = false;
    }
  }

  async function applyToJob(btn) {
    if (btn.dataset.resumeUrl) {
      window.location.href = btn.dataset.resumeUrl;
      return;
    }
    const jobId = btn.dataset.jobId;
    btn.disabled = true;
    try {
      const res = await fetch(`/api/jobs/${jobId}/apply`, { method: "POST" });
      const data = await res.json();
      if (data.success || data.applied) {
        btn.textContent = 'Applied';
        btn.classList.add('applied');
        btn.disabled = true;
        showToast(data.message || 'Application submitted successfully.');
      } else if (data.resume_required) {
        showToast(`${data.title || 'Resume Required'}: ${data.message}`, 'error');
        btn.textContent = 'Go to Resume';
        btn.dataset.resumeUrl = data.resume_url || '/resume';
        btn.disabled = false;
      } else {
        showToast(data.message || 'Unable to submit application.', 'error');
        btn.disabled = false;
      }
    } catch (err) {
      showToast('Network error. Please try again.', 'error');
      btn.disabled = false;
    }
  }

  document.addEventListener("click", (e) => {
    const saveBtn = e.target.closest(".job-save-btn");
    if (saveBtn) {
      e.preventDefault();
      toggleSaveJob(saveBtn);
    }
    const applyBtn = e.target.closest('.match-btn-apply');
    if (applyBtn && !applyBtn.disabled) {
      e.preventDefault();
      applyToJob(applyBtn);
    }
  });

  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => {
      showToast("Refreshing job matches...");
      loadJobMatches();
    });
  }

  // Init
  loadJobMatches();
})();
