/* ==========================================================
   CareerCompass — Student Login Module (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  const els = {
    email: document.getElementById("email"),
    password: document.getElementById("password"),
    togglePw: document.getElementById("togglePw"),
    rememberMe: document.getElementById("rememberMe"),

    form: document.getElementById("loginForm"),
    submitBtn: document.getElementById("submitBtn"),

    forgotBtn: document.getElementById("forgotPasswordBtn"),
    modalOverlay: document.getElementById("forgotModalOverlay"),
    closeModalBtn: document.getElementById("closeModalBtn"),
    sendResetBtn: document.getElementById("sendResetBtn"),
    resetEmail: document.getElementById("resetEmail"),

    toast: document.getElementById("toast"),
  };

  const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  // ---------- Helpers ----------
  function showError(fieldId, message) {
    const el = document.getElementById(`err-${fieldId}`);
    if (el) el.textContent = message || "";
  }

  function clearErrors() {
    showError("email", "");
    showError("password", "");
    showError("general", "");
  }

  function setInputState(input, isValid) {
    input.classList.remove("valid", "invalid");
    if (isValid === true) input.classList.add("valid");
    if (isValid === false) input.classList.add("invalid");
  }

  function showToast(message, type = "success") {
    els.toast.textContent = message;
    els.toast.className = `toast show ${type}`;
    setTimeout(() => {
      els.toast.className = "toast";
    }, 3200);
  }

  // ---------- Field validation ----------
  function validateEmail() {
    const val = els.email.value.trim();
    if (!val) {
      showError("email", "Email is required.");
      setInputState(els.email, false);
      return false;
    }
    if (!EMAIL_REGEX.test(val)) {
      showError("email", "Enter a valid email address.");
      setInputState(els.email, false);
      return false;
    }
    showError("email", "");
    setInputState(els.email, true);
    return true;
  }

  function validatePassword() {
    const val = els.password.value;
    if (!val) {
      showError("password", "Password is required.");
      setInputState(els.password, false);
      return false;
    }
    showError("password", "");
    setInputState(els.password, true);
    return true;
  }

  els.email.addEventListener("blur", validateEmail);
  els.password.addEventListener("blur", validatePassword);

  // ---------- Show / hide password ----------
  els.togglePw.addEventListener("click", () => {
    const isPw = els.password.type === "password";
    els.password.type = isPw ? "text" : "password";
    els.togglePw.textContent = isPw ? "🙈" : "👁";
  });

  // ---------- Forgot Password (dummy) ----------
  function openModal() {
    els.resetEmail.value = els.email.value.trim();
    els.modalOverlay.classList.add("show");
  }

  function closeModal() {
    els.modalOverlay.classList.remove("show");
  }

  els.forgotBtn.addEventListener("click", openModal);
  els.closeModalBtn.addEventListener("click", closeModal);
  els.modalOverlay.addEventListener("click", (e) => {
    if (e.target === els.modalOverlay) closeModal();
  });

  els.sendResetBtn.addEventListener("click", () => {
    const val = els.resetEmail.value.trim();
    if (!val || !EMAIL_REGEX.test(val)) {
      els.resetEmail.classList.add("invalid");
      return;
    }
    els.resetEmail.classList.remove("invalid");
    // Dummy behavior only — no backend endpoint / no email is actually sent.
    closeModal();
    showToast("If that email exists, a reset link has been sent.", "success");
  });

  // ---------- Submit ----------
  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors();

    const validEmail = validateEmail();
    const validPassword = validatePassword();
    if (!validEmail || !validPassword) return;

    const payload = {
      email: els.email.value.trim().toLowerCase(),
      password: els.password.value,
      remember_me: els.rememberMe.checked,
    };

    els.submitBtn.classList.add("loading");
    els.submitBtn.disabled = true;

    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        const errors = data.errors || {};
        if (errors.email) {
          showError("email", errors.email);
          setInputState(els.email, false);
        }
        if (errors.password) {
          showError("password", errors.password);
          setInputState(els.password, false);
        }
        if (!errors.email && !errors.password) {
          showError("general", "Something went wrong. Please try again.");
        }
        showToast(errors.email || errors.password || "Login failed.", "error");
        els.submitBtn.classList.remove("loading");
        els.submitBtn.disabled = false;
        return;
      }

      showToast("Login successful! Redirecting...", "success");
      setTimeout(() => {
        window.location.href = data.redirect || "/dashboard";
      }, 900);
    } catch (err) {
      showError("general", "Network error. Please try again.");
      showToast("Network error. Please try again.", "error");
      els.submitBtn.classList.remove("loading");
      els.submitBtn.disabled = false;
    }
  });
})();