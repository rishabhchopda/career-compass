/* ==========================================================
   CareerCompass — Shared Notification Badge Updater
   Included on every Student page that has the sidebar and/or
   the header bell (Dashboard, Settings, Profile, Notifications,
   Job Detail). Fetches the live unread count from SQLite and
   updates whichever badge elements exist on the current page:
     #navNotifBadge   -> sidebar "Notifications" nav item
     #bellNotifBadge  -> Dashboard header bell icon
   A page only needs to include one or both matching elements;
   this script updates whichever are present and skips the rest.
   Never hardcoded — always reflects the real SQLite count.
   ========================================================== */

(() => {
  "use strict";

  function applyBadge(el, count) {
    if (!el) return;
    if (count > 0) {
      el.textContent = count > 99 ? "99+" : String(count);
      el.style.display = "inline-block";
    } else {
      el.style.display = "none";
    }
  }

  async function refreshNotificationBadge() {
    const navBadge = document.getElementById("navNotifBadge");
    const bellBadge = document.getElementById("bellNotifBadge");
    if (!navBadge && !bellBadge) return;

    try {
      const res = await fetch("/api/notifications/unread-count");
      if (!res.ok) return;
      const data = await res.json();
      if (!data.success) return;

      applyBadge(navBadge, data.count);
      applyBadge(bellBadge, data.count);
    } catch (err) {
      // Silently skip — a failed badge refresh shouldn't disrupt the page.
    }
  }

  // Expose so notifications.html can call this again after marking
  // notifications as read, without a full page reload.
  window.refreshNotificationBadge = refreshNotificationBadge;

  function showToast(message) {
    let toastEl = document.getElementById("toast");
    if (!toastEl) {
      toastEl = document.createElement("div");
      toastEl.id = "toast";
      toastEl.className = "toast";
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = message;
    toastEl.className = "toast show";
    if (toastEl._timeout) clearTimeout(toastEl._timeout);
    toastEl._timeout = setTimeout(() => {
      toastEl.className = "toast";
    }, 2500);
  }
  window.showToast = showToast;

  document.addEventListener("DOMContentLoaded", () => {
    refreshNotificationBadge();

    document.querySelectorAll("[data-soon]").forEach((item) => {
      item.addEventListener("click", (e) => {
        e.preventDefault();
        if (e.target.dataset.soonHandled) return;
        e.target.dataset.soonHandled = "true";
        setTimeout(() => { delete e.target.dataset.soonHandled; }, 500);
        const feat = item.dataset.soon;
        const msg = feat.includes("Coming Soon") ? feat : `${feat} — Coming Soon`;
        showToast(msg);
      });
    });
  });
})();