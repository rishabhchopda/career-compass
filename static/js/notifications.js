/* ==========================================================
   CareerCompass — Student Notification System (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  const listEl = document.getElementById("notifList");
  const emptyEl = document.getElementById("notifEmptyState");
  const loadingEl = document.getElementById("notifLoading");
  const tabsEl = document.getElementById("notifTabs");
  const markAllBtn = document.getElementById("markAllReadBtn");
  const toastEl = document.getElementById("toast");

  let currentFilter = "all";
  let cachedNotifications = [];

  // ---------- Toast ----------
  function showToast(message, type = "success") {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `toast show ${type}`;
    setTimeout(() => { toastEl.className = "toast"; }, 2600);
  }

  // ---------- "Coming soon" nav items ----------
  document.querySelectorAll(".nav-item[data-soon]").forEach((item) => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      showToast(`${item.dataset.soon} module is coming soon.`);
    });
  });

  // ---------- Relative time formatting ----------
  // The database always stores the real ISO timestamp; this only
  // affects how it's displayed, never what's stored.
  function formatRelativeTime(isoString) {
    if (!isoString) return "";
    // created_at is stored as naive UTC ("YYYY-MM-DDTHH:MM:SS"); treat it as UTC explicitly.
    const isoUtc = isoString.endsWith("Z") ? isoString : isoString + "Z";
    const then = new Date(isoUtc);
    const now = new Date();
    const diffMs = now - then;
    const diffSec = Math.floor(diffMs / 1000);
    const diffMin = Math.floor(diffSec / 60);
    const diffHr = Math.floor(diffMin / 60);
    const diffDay = Math.floor(diffHr / 24);

    if (diffSec < 60) return "Just now";
    if (diffMin < 60) return `${diffMin} minute${diffMin === 1 ? "" : "s"} ago`;
    if (diffHr < 24) return `${diffHr} hour${diffHr === 1 ? "" : "s"} ago`;
    if (diffDay === 1) return "Yesterday";
    if (diffDay < 7) return `${diffDay} days ago`;

    return then.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }

  // ---------- Icon per notification type ----------
  function iconForType(type) {
    if (type === "new_job") {
      return `<svg viewBox="0 0 24 24" fill="none"><path d="M9 6V4a2 2 0 012-2h2a2 2 0 012 2v2h4a1 1 0 011 1v3H4V7a1 1 0 011-1h4zM4 12h16v7a2 2 0 01-2 2H6a2 2 0 01-2-2v-7z" fill="currentColor"/></svg>`;
    }
    return `<svg viewBox="0 0 24 24" fill="none"><path d="M12 2a6 6 0 00-6 6v4l-2 4h16l-2-4V8a6 6 0 00-6-6zm0 20a2.5 2.5 0 002.45-2h-4.9A2.5 2.5 0 0012 22z" fill="currentColor"/></svg>`;
  }

  function escapeHtml(s) {
    const div = document.createElement("div");
    div.textContent = s == null ? "" : String(s);
    return div.innerHTML;
  }

  // ---------- Render ----------
  function renderNotifications(notifications) {
    listEl.innerHTML = "";

    if (notifications.length === 0) {
      listEl.style.display = "none";
      emptyEl.style.display = "block";
      return;
    }

    listEl.style.display = "flex";
    emptyEl.style.display = "none";

    notifications.forEach((n) => {
      const card = document.createElement("div");
      card.className = `notif-card ${n.is_read ? "" : "unread"}`;
      card.dataset.id = n.id;
      card.dataset.jobId = n.job_id || "";

      const chips = [];
      if (n.job_title) chips.push(n.job_title);
      if (n.company_name) chips.push(n.company_name);
      if (n.job_location) chips.push(n.job_location);
      if (n.job_type) chips.push(n.job_type);

      card.innerHTML = `
        ${n.is_read ? "" : '<span class="unread-dot"></span>'}
        <div class="notif-icon">${iconForType(n.type)}</div>
        <div class="notif-body">
          <div class="notif-title-row">
            <span class="notif-title">${escapeHtml(n.title)}</span>
            <span class="notif-time">${formatRelativeTime(n.created_at)}</span>
          </div>
          <p class="notif-message">${escapeHtml(n.message)}</p>
          ${chips.length ? `<div class="notif-job-chip-row">${chips.map(c => `<span class="notif-chip">${escapeHtml(c)}</span>`).join("")}</div>` : ""}
        </div>
      `;

      card.addEventListener("click", () => handleNotificationClick(n));
      listEl.appendChild(card);
    });
  }

  async function handleNotificationClick(n) {
    if (!n.is_read) {
      try {
        await fetch(`/api/notifications/${n.id}/read`, { method: "POST" });
        n.is_read = true;
        if (window.refreshNotificationBadge) window.refreshNotificationBadge();
        // Re-render in place so the card visually updates before navigating.
        applyFilterAndRender();
      } catch (err) {
        // Non-fatal — still navigate even if marking-as-read failed.
      }
    }

    if (n.job_id) {
      window.location.href = `/jobs/${n.job_id}`;
    }
  }

  function applyFilterAndRender() {
    const filtered = currentFilter === "unread"
      ? cachedNotifications.filter((n) => !n.is_read)
      : cachedNotifications;
    renderNotifications(filtered);
  }

  // ---------- Load notifications ----------
  async function loadNotifications() {
    loadingEl.style.display = "flex";
    listEl.style.display = "none";
    emptyEl.style.display = "none";

    try {
      const res = await fetch("/api/notifications");
      const data = await res.json();
      cachedNotifications = data.success ? data.notifications : [];
      applyFilterAndRender();
    } catch (err) {
      showToast("Could not load notifications. Please try again.", "error");
      cachedNotifications = [];
      applyFilterAndRender();
    } finally {
      loadingEl.style.display = "none";
    }
  }

  // ---------- Tabs ----------
  tabsEl.addEventListener("click", (e) => {
    const btn = e.target.closest(".notif-tab");
    if (!btn) return;
    [...tabsEl.children].forEach((t) => t.classList.remove("active"));
    btn.classList.add("active");
    currentFilter = btn.dataset.filter;
    applyFilterAndRender();
  });

  // ---------- Mark all as read ----------
  markAllBtn.addEventListener("click", async () => {
    markAllBtn.disabled = true;
    try {
      const res = await fetch("/api/notifications/mark-all-read", { method: "POST" });
      const data = await res.json();
      if (data.success) {
        cachedNotifications.forEach((n) => { n.is_read = true; });
        applyFilterAndRender();
        if (window.refreshNotificationBadge) window.refreshNotificationBadge();
        showToast("All notifications marked as read.", "success");
      }
    } catch (err) {
      showToast("Could not mark notifications as read.", "error");
    } finally {
      markAllBtn.disabled = false;
    }
  });

  // ---------- Init ----------
  loadNotifications();
})();