/* ==========================================================
   CareerCompass — Student Registration Module (Client Logic)
   ========================================================== */

(() => {
  "use strict";

  // ---------- State ----------
  const state = {
    currentStep: 1,
    career_type: null,
    job_preference: null,
    skills: new Set(),
  };

  // ---------- Element refs ----------
  const els = {
    stepIndicatorText: document.getElementById("stepIndicatorText"),
    steps: document.querySelectorAll(".form-step"),
    stepper: document.querySelectorAll(".stepper .step"),
    stepLines: document.querySelectorAll(".step-line"),

    firstName: document.getElementById("firstName"),
    lastName: document.getElementById("lastName"),
    email: document.getElementById("email"),
    password: document.getElementById("password"),
    togglePw: document.getElementById("togglePw"),
    pwStrengthLabel: document.getElementById("pwStrengthLabel"),
    pwBar: document.querySelectorAll(".pw-bar span"),
    hintEmail: document.getElementById("hint-email"),

    toStep2: document.getElementById("toStep2"),
    toStep1: document.getElementById("toStep1"),
    toStep3: document.getElementById("toStep3"),
    toStep2b: document.getElementById("toStep2b"),

    careerTypeGrid: document.getElementById("careerTypeGrid"),
    jobPrefGrid: document.getElementById("jobPrefGrid"),
    skillGrid: document.getElementById("skillGrid"),
    targetRole: document.getElementById("targetRole"),

    form: document.getElementById("registerForm"),
    submitBtn: document.getElementById("submitBtn"),
    toast: document.getElementById("toast"),
  };

  const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  let emailCheckTimer = null;
  let emailIsAvailable = null; // null = unknown, true/false once checked

  // ---------- Helpers ----------
  function showError(fieldId, message) {
    const el = document.getElementById(`err-${fieldId}`);
    if (el) el.textContent = message || "";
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

  function goToStep(stepNum) {
    state.currentStep = stepNum;
    els.steps.forEach((s) => {
      s.classList.toggle("active", Number(s.dataset.step) === stepNum);
    });
    els.stepper.forEach((s) => {
      const n = Number(s.dataset.step);
      s.classList.toggle("active", n === stepNum);
      s.classList.toggle("completed", n < stepNum);
    });
    els.stepLines.forEach((line, idx) => {
      line.classList.toggle("filled", idx < stepNum - 1);
    });
    els.stepIndicatorText.textContent = stepNum;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // ---------- Step 1: Basic Info Validation ----------
  function validateFirstName() {
    const val = els.firstName.value.trim();
    if (!val) {
      showError("firstName", "First name is required.");
      setInputState(els.firstName, false);
      return false;
    }
    showError("firstName", "");
    setInputState(els.firstName, true);
    return true;
  }

  function validateLastName() {
    const val = els.lastName.value.trim();
    if (!val) {
      showError("lastName", "Last name is required.");
      setInputState(els.lastName, false);
      return false;
    }
    showError("lastName", "");
    setInputState(els.lastName, true);
    return true;
  }

  function validateEmailFormat() {
    const val = els.email.value.trim();
    if (!val) {
      showError("email", "Email is required.");
      setInputState(els.email, false);
      els.hintEmail.textContent = "";
      return false;
    }
    if (!EMAIL_REGEX.test(val)) {
      showError("email", "Enter a valid email address.");
      setInputState(els.email, false);
      els.hintEmail.textContent = "";
      return false;
    }
    showError("email", "");
    checkEmailAvailability(val);
    return true;
  }

  function checkEmailAvailability(email) {
    clearTimeout(emailCheckTimer);
    els.hintEmail.textContent = "Checking availability...";
    els.hintEmail.className = "hint-msg";
    emailCheckTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/check-email?email=${encodeURIComponent(email)}`);
        const data = await res.json();
        if (data.available) {
          emailIsAvailable = true;
          els.hintEmail.textContent = "Email is available.";
          els.hintEmail.className = "hint-msg ok";
          setInputState(els.email, true);
        } else {
          emailIsAvailable = false;
          els.hintEmail.textContent = data.message || "Email already registered.";
          els.hintEmail.className = "hint-msg bad";
          setInputState(els.email, false);
        }
      } catch (e) {
        els.hintEmail.textContent = "";
      }
    }, 450);
  }

  function scorePassword(pw) {
    let score = 0;
    if (pw.length >= 8) score++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
    if (/\d/.test(pw)) score++;
    if (/[^A-Za-z0-9]/.test(pw)) score++;
    return score; // 0-4
  }

  function validatePassword() {
    const val = els.password.value;
    const score = scorePassword(val);

    els.pwBar.forEach((bar, i) => {
      bar.style.background = i < score ? barColor(score) : "";
    });

    const labels = ["", "Weak", "Fair", "Good", "Strong"];
    els.pwStrengthLabel.textContent = val ? labels[Math.min(score, 4)] : "";
    els.pwStrengthLabel.style.color = score >= 3 ? "#10B981" : score === 2 ? "#F59E0B" : "#EF4444";

    if (!val) {
      showError("password", "Password is required.");
      setInputState(els.password, false);
      return false;
    }
    if (val.length < 8) {
      showError("password", "Password must be at least 8 characters.");
      setInputState(els.password, false);
      return false;
    }
    showError("password", "");
    setInputState(els.password, true);
    return true;
  }

  function barColor(score) {
    if (score <= 1) return "#EF4444";
    if (score === 2) return "#F59E0B";
    return "#10B981";
  }

  function validateStep1() {
    const validFirst = validateFirstName();
    const validLast = validateLastName();
    const validEmailFormat = validateEmailFormat();
    const validPassword = validatePassword();
    // Note: emailIsAvailable is checked async; re-validated again on submit.
    return validFirst && validLast && validEmailFormat && validPassword;
  }

  // ---------- Step 2: Career Goals ----------
  function setupChipGroup(container, stateKey, errorFieldId) {
    container.addEventListener("click", (e) => {
      const chip = e.target.closest(".choice-chip");
      if (!chip) return;
      [...container.children].forEach((c) => c.classList.remove("selected"));
      chip.classList.add("selected");
      state[stateKey] = chip.dataset.value;
      showError(errorFieldId, "");
    });
  }

  function validateStep2() {
    let valid = true;
    if (!state.career_type) {
      showError("careerType", "Please select a career type.");
      valid = false;
    }
    if (!state.job_preference) {
      showError("jobPref", "Please select what you're looking for.");
      valid = false;
    }
    return valid;
  }

  // ---------- Step 3: Skills ----------
  function setupSkillGrid() {
    els.skillGrid.addEventListener("click", (e) => {
      const chip = e.target.closest(".skill-chip");
      if (!chip) return;
      const val = chip.dataset.value;
      if (state.skills.has(val)) {
        state.skills.delete(val);
        chip.classList.remove("selected");
      } else {
        state.skills.add(val);
        chip.classList.add("selected");
      }
      if (state.skills.size > 0) showError("skills", "");
    });
  }

  function validateStep3() {
    let valid = true;
    if (state.skills.size === 0) {
      showError("skills", "Select at least one skill.");
      valid = false;
    }
    if (!els.targetRole.value.trim()) {
      showError("targetRole", "Target role is required.");
      valid = false;
    } else {
      showError("targetRole", "");
    }
    return valid;
  }

  // ---------- Navigation wiring ----------
  els.toStep2.addEventListener("click", () => {
    if (validateStep1()) {
      if (emailIsAvailable === false) {
        showError("email", "This email is already registered.");
        return;
      }
      goToStep(2);
    }
  });

  els.toStep1.addEventListener("click", () => goToStep(1));

  els.toStep3.addEventListener("click", () => {
    if (validateStep2()) goToStep(3);
  });

  els.toStep2b.addEventListener("click", () => goToStep(2));

  els.togglePw.addEventListener("click", () => {
    const isPw = els.password.type === "password";
    els.password.type = isPw ? "text" : "password";
    els.togglePw.textContent = isPw ? "🙈" : "👁";
  });

  els.firstName.addEventListener("blur", validateFirstName);
  els.lastName.addEventListener("blur", validateLastName);
  els.email.addEventListener("blur", validateEmailFormat);
  els.password.addEventListener("input", validatePassword);

  setupChipGroup(els.careerTypeGrid, "career_type", "careerType");
  setupChipGroup(els.jobPrefGrid, "job_preference", "jobPref");
  setupSkillGrid();

  // ---------- Submit ----------
  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateStep3()) return;

    // Re-validate everything defensively before final submit.
    if (!validateStep1() || !validateStep2() || !validateStep3()) {
      return;
    }
    if (emailIsAvailable === false) {
      goToStep(1);
      showError("email", "This email is already registered.");
      return;
    }

    const payload = {
      first_name: els.firstName.value.trim(),
      last_name: els.lastName.value.trim(),
      email: els.email.value.trim().toLowerCase(),
      password: els.password.value,
      career_type: state.career_type,
      job_preference: state.job_preference,
      skills: [...state.skills],
      target_role: els.targetRole.value.trim(),
    };

    els.submitBtn.classList.add("loading");
    els.submitBtn.disabled = true;

    try {
      const res = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok || !data.success) {
        // Map server-side errors back onto the correct step/field.
        const errors = data.errors || {};
        Object.entries(errors).forEach(([field, msg]) => {
          const map = {
            first_name: "firstName",
            last_name: "lastName",
            email: "email",
            password: "password",
            career_type: "careerType",
            job_preference: "jobPref",
            skills: "skills",
            target_role: "targetRole",
          };
          showError(map[field] || field, msg);
        });
        showToast("Please fix the errors and try again.", "error");
        els.submitBtn.classList.remove("loading");
        els.submitBtn.disabled = false;
        return;
      }

      showToast("Registration successful! Redirecting to login...", "success");
      setTimeout(() => {
        window.location.href = data.redirect || "/login";
      }, 1200);
    } catch (err) {
      showToast("Network error. Please try again.", "error");
      els.submitBtn.classList.remove("loading");
      els.submitBtn.disabled = false;
    }
  });

  // ---------- Init ----------
  goToStep(1);
})();