/* ==========================================================
   CareerCompass — Student Jobs Module (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  const searchInput = document.getElementById("jobsSearchInput");
  const toggleFiltersBtn = document.getElementById("toggleFiltersBtn");
  const filterPanel = document.getElementById("jobsFilterPanel");

  const filterJobType = document.getElementById("filterJobType");
  const filterLocation = document.getElementById("filterLocation");
  const filterExperience = document.getElementById("filterExperience");
  const filterDatePosted = document.getElementById("filterDatePosted");
  const filterSort = document.getElementById("filterSort");

  const jobsList = document.getElementById("jobsList");
  const emptyEl = document.getElementById("jobsEmptyState");
  const loadingEl = document.getElementById("jobsLoading");
  const resultsCountEl = document.getElementById("jobsResultsCount");
  const toastEl = document.getElementById("toast");
  const paginationEl = document.getElementById("jobsPagination");
  const previousPageBtn = document.getElementById("jobsPreviousPage");
  const nextPageBtn = document.getElementById("jobsNextPage");
  const pageLabel = document.getElementById("jobsPageLabel");

  let searchDebounceTimer = null;
  let currentPage = 1;
  let hasMorePages = false;

  // ---------- Toast ----------
  function showToast(message, type = "success") {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `toast show ${type}`;
    setTimeout(() => { toastEl.className = "toast"; }, 2600);
  }

  // ---------- Filter Panel Toggle ----------
  if (toggleFiltersBtn && filterPanel) {
    toggleFiltersBtn.addEventListener("click", () => {
      const isVisible = filterPanel.style.display !== "none";
      filterPanel.style.display = isVisible ? "none" : "flex";
    });
  }

  // ---------- Relative time ----------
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

  // ---------- Render ----------
  function renderJobs(jobs) {
    jobsList.innerHTML = "";

    if (jobs.length === 0) {
      jobsList.style.display = "none";
      emptyEl.style.display = "block";
      resultsCountEl.textContent = "0 jobs found";
      return;
    }

    jobsList.style.display = "grid";
    emptyEl.style.display = "none";
    resultsCountEl.textContent = `${jobs.length} job${jobs.length === 1 ? "" : "s"} available`;

    jobs.forEach((job) => {
      const card = document.createElement("div");
      card.className = "job-card";

      const companyInitial = (job.company_name || "?").charAt(0).toUpperCase();
      const bgClass = getBgColorClass(job.company_name);
      const isSaved = Boolean(job.is_saved);
      const isApplied = Boolean(job.is_applied);

      let skillsList = [];
      if (job.skills) {
        skillsList = job.skills.split(",").map(s => s.trim()).filter(Boolean).slice(0, 3);
      }

      const isRemote = (job.job_type && job.job_type.toLowerCase().includes("remote")) ||
                       (job.location && job.location.toLowerCase().includes("remote"));

      card.innerHTML = `
        <div>
          <div class="job-card-header">
            <div class="company-avatar ${bgClass}">${escapeHtml(companyInitial)}</div>
            <div class="job-header-info">
              <h3 class="job-title-text">${escapeHtml(job.title)}</h3>
              <p class="company-name-text">${escapeHtml(job.company_name)}</p>
            </div>
          </div>

          <div class="job-meta-line">
            ${job.location ? `<span class="job-meta-item">📍 ${escapeHtml(job.location)}</span>` : ""}
            ${job.salary ? `<span class="job-meta-item">💰 ${escapeHtml(job.salary)}</span>` : ""}
            <span class="job-meta-item">🕒 ${formatRelativeTime(job.created_at)}</span>
          </div>

          <div class="job-tags-row">
            ${isRemote ? `<span class="tag-pill remote">Remote</span>` : ""}
            ${job.job_type ? `<span class="tag-pill">${escapeHtml(job.job_type)}</span>` : ""}
            ${skillsList.map(sk => `<span class="tag-pill">${escapeHtml(sk)}</span>`).join("")}
          </div>
        </div>

        <div class="job-actions-row">
          <button class="job-btn-apply ${isApplied ? 'applied' : ''}" data-job-id="${job.id}" ${isApplied ? 'disabled' : ''}>
            ${isApplied ? 'Applied' : 'Apply Now'}
          </button>
          <button class="job-btn-icon job-save-btn ${isSaved ? 'saved' : ''}" data-job-id="${job.id}" data-saved="${isSaved}" title="${isSaved ? 'Saved' : 'Save Job'}">
            <svg viewBox="0 0 24 24" fill="${isSaved ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><path d="M6 2h12a1 1 0 011 1v18l-7-4-7 4V3a1 1 0 011-1z"/></svg>
          </button>
          <a href="/jobs/${job.id}" class="job-btn-icon" title="View Job Details">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6M15 3h6v6M10 14L21 3"/></svg>
          </a>
        </div>
      `;
      jobsList.appendChild(card);
    });
  }

  // ---------- Toggle Save Job ----------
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
    const applyBtn = e.target.closest('.job-btn-apply');
    if (applyBtn && !applyBtn.disabled) {
      e.preventDefault();
      applyToJob(applyBtn);
    }
  });

  // ---------- Load jobs from API with current filter state ----------
  async function loadJobs(page = currentPage) {
    currentPage = page;
    loadingEl.style.display = "grid";
    jobsList.style.display = "none";
    emptyEl.style.display = "none";

    const params = new URLSearchParams({
      search: searchInput.value.trim(),
      job_type: filterJobType.value,
      location: filterLocation.value,
      experience: filterExperience.value,
      date_posted: filterDatePosted.value,
      sort: filterSort.value,
      page: String(currentPage),
      page_size: "20",
    });

    try {
      const res = await fetch(`/api/jobs?${params.toString()}`);
      const data = await res.json();
      renderJobs(data.success ? data.jobs : []);
      hasMorePages = Boolean(data.pagination && data.pagination.has_more);
      if (paginationEl) paginationEl.style.display = "flex";
      if (previousPageBtn) previousPageBtn.disabled = currentPage <= 1;
      if (nextPageBtn) nextPageBtn.disabled = !hasMorePages;
      if (pageLabel) pageLabel.textContent = `Page ${currentPage}`;
    } catch (err) {
      showToast("Could not load jobs. Please try again.", "error");
      renderJobs([]);
    } finally {
      loadingEl.style.display = "none";
    }
  }

  // ---------- Event wiring ----------
  searchInput.addEventListener("input", () => {
    clearTimeout(searchDebounceTimer);
    searchDebounceTimer = setTimeout(() => loadJobs(1), 350);
  });

  [filterJobType, filterLocation, filterExperience, filterDatePosted, filterSort].forEach((el) => {
    el.addEventListener("change", () => loadJobs(1));
  });

  if (previousPageBtn) previousPageBtn.addEventListener("click", () => loadJobs(Math.max(1, currentPage - 1)));
  if (nextPageBtn) nextPageBtn.addEventListener("click", () => { if (hasMorePages) loadJobs(currentPage + 1); });

  // ---------- Init ----------
  loadJobs();
})();
