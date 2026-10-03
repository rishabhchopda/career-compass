/* ==========================================================
   CareerCompass — Admin Portal (Client Logic)
   Single shared script across all admin pages. Each section
   guards on the presence of its elements, so this file works
   whether the current page has that feature or not.
   ========================================================== */

(() => {
  "use strict";

  // ---------- Toast (shared) ----------
  const toastEl = document.getElementById("toast");
  function showToast(message, type = "success") {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `a-toast show ${type}`;
    setTimeout(() => { toastEl.className = "a-toast"; }, 2800);
  }

  function showError(fieldId, message) {
    const el = document.getElementById(`err-${fieldId}`);
    if (el) el.textContent = message || "";
  }

  function clearErrors() {
    document.querySelectorAll(".a-error-msg").forEach((el) => { el.textContent = ""; });
  }

  function setButtonLoading(btn, isLoading) {
    if (!btn) return;
    btn.classList.toggle("loading", isLoading);
    btn.disabled = isLoading;
  }

  // ==================================================================
  // ADMIN LOGIN PAGE
  // ==================================================================
  const adminLoginForm = document.getElementById("adminLoginForm");
  if (adminLoginForm) {
    const usernameInput = document.getElementById("username");
    const passwordInput = document.getElementById("password");
    const togglePw = document.getElementById("togglePw");
    const submitBtn = document.getElementById("submitBtn");

    togglePw.addEventListener("click", () => {
      const isPw = passwordInput.type === "password";
      passwordInput.type = isPw ? "text" : "password";
      togglePw.textContent = isPw ? "🙈" : "👁";
    });

    // Forgot password (dummy) modal
    const forgotBtn = document.getElementById("forgotPasswordBtn");
    const modalOverlay = document.getElementById("forgotModalOverlay");
    const closeModalBtn = document.getElementById("closeModalBtn");
    const cancelResetBtn = document.getElementById("cancelResetBtn");
    const sendResetBtn = document.getElementById("sendResetBtn");
    const resetUsername = document.getElementById("resetUsername");

    function openForgotModal() {
      resetUsername.value = usernameInput.value.trim();
      modalOverlay.classList.add("show");
    }
    function closeForgotModal() { modalOverlay.classList.remove("show"); }

    forgotBtn.addEventListener("click", openForgotModal);
    closeModalBtn.addEventListener("click", closeForgotModal);
    cancelResetBtn.addEventListener("click", closeForgotModal);
    modalOverlay.addEventListener("click", (e) => { if (e.target === modalOverlay) closeForgotModal(); });

    sendResetBtn.addEventListener("click", () => {
      const val = resetUsername.value.trim();
      if (!val) {
        resetUsername.classList.add("invalid");
        return;
      }
      resetUsername.classList.remove("invalid");
      closeForgotModal();
      showToast("If that account exists, a reset link has been sent.", "success");
    });

    adminLoginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearErrors();

      const username = usernameInput.value.trim();
      const password = passwordInput.value;

      let valid = true;
      if (!username) { showError("username", "Username is required."); valid = false; }
      if (!password) { showError("password", "Password is required."); valid = false; }
      if (!valid) return;

      setButtonLoading(submitBtn, true);

      try {
        const res = await fetch("/api/admin/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username,
            password,
            remember_me: document.getElementById("rememberMe").checked,
          }),
        });
        const data = await res.json();

        if (!res.ok || !data.success) {
          const errors = data.errors || {};
          showError("general", errors.general || errors.username || errors.password || "Login failed.");
          showToast(errors.general || "Invalid username or password.", "error");
          return;
        }

        showToast("Login successful! Redirecting...", "success");
        setTimeout(() => { window.location.href = data.redirect || "/admin/dashboard"; }, 800);
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(submitBtn, false);
      }
    });
  }

  // ==================================================================
  // GENERIC DELETE-CONFIRMATION MODAL
  // Reused on Manage Students / Manage Recruiters / Manage Jobs.
  // Any button with data-delete-url + data-delete-name triggers it.
  // ==================================================================
  const deleteModalOverlay = document.getElementById("deleteModalOverlay");
  if (deleteModalOverlay) {
    const deleteModalMessage = document.getElementById("deleteModalMessage");
    const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");
    const deleteModalTitle = document.getElementById("deleteModalTitle");
    const deleteModalImpact = document.getElementById("deleteModalImpact");
    let pendingDeleteUrl = null;
    let pendingDeleteRow = null;
    let pendingStatusAction = false;

    function openDeleteModal(url, name, row, options = {}) {
      pendingDeleteUrl = url;
      pendingDeleteRow = row;
      pendingStatusAction = Boolean(options.statusAction);
      deleteModalMessage.innerHTML = options.message || `Are you sure you want to delete <strong>${name}</strong>? This action cannot be undone.`;
      if (deleteModalTitle && options.title) deleteModalTitle.textContent = options.title;
      if (deleteModalImpact && options.impact) deleteModalImpact.textContent = options.impact;
      const buttonText = confirmDeleteBtn.querySelector(".a-btn-text");
      if (buttonText && options.buttonText) buttonText.textContent = options.buttonText;
      deleteModalOverlay.classList.add("show");
    }
    function closeDeleteModal() {
      deleteModalOverlay.classList.remove("show");
      pendingDeleteUrl = null;
      pendingDeleteRow = null;
      pendingStatusAction = false;
    }

    document.querySelectorAll("[data-delete-url]").forEach((btn) => {
      btn.addEventListener("click", () => {
        openDeleteModal(btn.dataset.deleteUrl, btn.dataset.deleteName, btn.closest("tr"));
      });
    });
    document.querySelectorAll("[data-deactivate-url]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const name = btn.dataset.deactivateName;
        openDeleteModal(btn.dataset.deactivateUrl, name, btn.closest("tr"), {
          statusAction: true,
          title: "Deactivate Recruiter",
          message: `Deactivate <strong>${name}</strong>? The account will no longer be able to log in.`,
          impact: "Jobs, applications, and history will be preserved.",
          buttonText: "Deactivate",
        });
      });
    });
    document.querySelectorAll("[data-reactivate-url]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const name = btn.dataset.reactivateName;
        openDeleteModal(btn.dataset.reactivateUrl, name, btn.closest("tr"), {
          statusAction: true,
          title: "Reactivate Recruiter",
          message: `Reactivate <strong>${name}</strong>? The recruiter will be able to log in again.`,
          impact: "The existing account, jobs, applications, and history will be retained.",
          buttonText: "Reactivate",
        });
      });
    });

    document.getElementById("closeDeleteModalBtn").addEventListener("click", closeDeleteModal);
    document.getElementById("cancelDeleteBtn").addEventListener("click", closeDeleteModal);
    deleteModalOverlay.addEventListener("click", (e) => { if (e.target === deleteModalOverlay) closeDeleteModal(); });

    confirmDeleteBtn.addEventListener("click", async () => {
      if (!pendingDeleteUrl) return;
      setButtonLoading(confirmDeleteBtn, true);

      try {
        const res = await fetch(pendingDeleteUrl, { method: "POST" });
        const data = await res.json();

        if (!res.ok || !data.success) {
          showToast(data.message || "Could not delete.", "error");
          return;
        }

        showToast(data.message || "Updated successfully.", "success");
        if (pendingStatusAction) {
          window.location.reload();
          return;
        }
        if (pendingDeleteRow) pendingDeleteRow.remove();
        closeDeleteModal();
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(confirmDeleteBtn, false);
      }
    });
  }
})();
