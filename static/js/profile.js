/* ==========================================================
   CareerCompass — Student Profile Module (Client Logic)
   The Profile page is fully server-rendered from SQLite, so
   there's no data-fetching here. This only wires up the same
   "coming soon" toast pattern used on the Dashboard sidebar,
   for the nav items that aren't built yet.
   ========================================================== */

(() => {
  "use strict";

  const toast = document.getElementById("toast");

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.className = "toast show";
    setTimeout(() => { toast.className = "toast"; }, 2400);
  }

  document.querySelectorAll(".nav-item[data-soon]").forEach((item) => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      showToast(`${item.dataset.soon} module is coming soon.`);
    });
  });
})();