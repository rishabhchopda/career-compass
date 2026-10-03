/* ==========================================================
   CareerCompass — Student Settings Module (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  const settingsData = window.__SETTINGS_DATA__ || { theme: "light", privacyMode: "public" };

  // ---------- Toast ----------
  const toastEl = document.getElementById("toast");
  function showToast(message, type = "success") {
    toastEl.textContent = message;
    toastEl.className = `toast show ${type}`;
    setTimeout(() => { toastEl.className = "toast"; }, 2800);
  }

  function showError(fieldId, message) {
    const el = document.getElementById(`err-${fieldId}`);
    if (el) el.textContent = message || "";
  }

  function clearErrors(form) {
    form.querySelectorAll(".error-msg").forEach((el) => { el.textContent = ""; });
  }

  function setButtonLoading(btn, isLoading) {
    btn.classList.toggle("loading", isLoading);
    btn.disabled = isLoading;
  }

  // ---------- "Coming soon" nav items ----------
  document.querySelectorAll(".nav-item[data-soon]").forEach((item) => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      showToast(`${item.dataset.soon} module is coming soon.`);
    });
  });

  // ---------- Tabs ----------
  const tabButtons = document.querySelectorAll(".tab-btn");
  const tabPanels = document.querySelectorAll(".tab-panel");

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      tabButtons.forEach((b) => b.classList.toggle("active", b === btn));
      tabPanels.forEach((p) => p.classList.toggle("active", p.dataset.panel === target));
    });
  });

  // ---------- ACCOUNT: Personal Information ----------
  const accountForm = document.getElementById("accountForm");
  accountForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors(accountForm);

    const payload = {
      first_name: document.getElementById("firstName").value.trim(),
      last_name: document.getElementById("lastName").value.trim(),
      email: document.getElementById("email").value.trim(),
      phone: document.getElementById("phone").value.trim(),
      location: document.getElementById("location").value.trim(),
      website: document.getElementById("website").value.trim(),
    };

    const btn = document.getElementById("accountSaveBtn");
    setButtonLoading(btn, true);

    try {
      const res = await fetch("/api/settings/account", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        const errors = data.errors || {};
        Object.entries(errors).forEach(([field, msg]) => {
          const map = { first_name: "firstName", last_name: "lastName", email: "email" };
          showError(map[field] || field, msg);
        });
        showToast("Please fix the errors and try again.", "error");
        return;
      }

      showToast("Personal information updated.", "success");
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });

  // ---------- ACCOUNT: Change Password ----------
  const passwordForm = document.getElementById("passwordForm");
  passwordForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors(passwordForm);

    const payload = {
      current_password: document.getElementById("currentPassword").value,
      new_password: document.getElementById("newPassword").value,
      confirm_password: document.getElementById("confirmPassword").value,
    };

    const btn = document.getElementById("passwordSaveBtn");
    setButtonLoading(btn, true);

    try {
      const res = await fetch("/api/settings/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        const errors = data.errors || {};
        Object.entries(errors).forEach(([field, msg]) => {
          const map = {
            current_password: "currentPassword",
            new_password: "newPassword",
            confirm_password: "confirmPassword",
          };
          showError(map[field] || field, msg);
        });
        showToast("Please fix the errors and try again.", "error");
        return;
      }

      showToast("Password updated successfully.", "success");
      passwordForm.reset();
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });

  // ---------- Show / hide password (works for all 3 fields) ----------
  document.querySelectorAll(".toggle-pw").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      const isPw = input.type === "password";
      input.type = isPw ? "text" : "password";
      btn.textContent = isPw ? "🙈" : "👁";
    });
  });

  // ---------- NOTIFICATIONS ----------
  const notificationsForm = document.getElementById("notificationsForm");
  notificationsForm.addEventListener("submit", async (e) => {
    e.preventDefault();

    const payload = {
      email_notifications: document.getElementById("emailNotifications").checked,
      push_notifications: document.getElementById("pushNotifications").checked,
      interview_alerts: document.getElementById("interviewAlerts").checked,
      application_updates: document.getElementById("applicationUpdates").checked,
      course_recommendations: document.getElementById("courseRecommendations").checked,
    };

    const btn = document.getElementById("notificationsSaveBtn");
    setButtonLoading(btn, true);

    try {
      const res = await fetch("/api/settings/notifications", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        showToast("Could not save preferences. Please try again.", "error");
        return;
      }
      showToast("Notification preferences saved.", "success");
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });

  // ---------- PRIVACY: choice cards ----------
  const privacyGrid = document.getElementById("privacyGrid");
  let selectedPrivacy = settingsData.privacyMode || "public";

  function renderPrivacySelection() {
    [...privacyGrid.children].forEach((card) => {
      card.classList.toggle("selected", card.dataset.value === selectedPrivacy);
    });
  }
  renderPrivacySelection();

  privacyGrid.addEventListener("click", (e) => {
    const card = e.target.closest(".choice-card");
    if (!card) return;
    selectedPrivacy = card.dataset.value;
    renderPrivacySelection();
  });

  const privacyForm = document.getElementById("privacyForm");
  privacyForm.addEventListener("submit", async (e) => {
    e.preventDefault();

    const btn = document.getElementById("privacySaveBtn");
    setButtonLoading(btn, true);

    try {
      const res = await fetch("/api/settings/privacy", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ privacy_mode: selectedPrivacy }),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        showToast("Could not save privacy settings.", "error");
        return;
      }
      showToast("Privacy settings saved.", "success");
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });

  // ---------- APPEARANCE: theme + font size ----------
  const themeGrid = document.getElementById("themeGrid");
  let selectedTheme = settingsData.theme || "light";

  function renderThemeSelection() {
    [...themeGrid.children].forEach((card) => {
      card.classList.toggle("selected", card.dataset.value === selectedTheme);
    });
  }
  renderThemeSelection();

  themeGrid.addEventListener("click", (e) => {
    const card = e.target.closest(".theme-card");
    if (!card) return;
    selectedTheme = card.dataset.value;
    renderThemeSelection();
  });

  // Font size is a local/browser-only preference (not part of the
  // stored schema) — selecting it just updates the UI state here.
  const fontSizeGrid = document.getElementById("fontSizeGrid");
  let selectedFontSize = "medium";

  function renderFontSizeSelection() {
    [...fontSizeGrid.children].forEach((btn) => {
      btn.classList.toggle("selected", btn.dataset.value === selectedFontSize);
    });
  }
  renderFontSizeSelection();

  fontSizeGrid.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill-choice");
    if (!btn) return;
    selectedFontSize = btn.dataset.value;
    renderFontSizeSelection();
  });

  const appearanceForm = document.getElementById("appearanceForm");
  appearanceForm.addEventListener("submit", async (e) => {
    e.preventDefault();

    const btn = document.getElementById("appearanceSaveBtn");
    setButtonLoading(btn, true);

    try {
      const res = await fetch("/api/settings/appearance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme: selectedTheme }),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        showToast("Could not save appearance preference.", "error");
        return;
      }
      showToast("Appearance preference saved.", "success");
    } catch (err) {
      showToast("Network error. Please try again.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });
})();