/* ==========================================================
   CareerCompass — Recruiter Portal (Client Logic)
   Single shared script across all 5 recruiter pages. Each
   section guards on the presence of its elements, so this
   file works whether the current page has that feature or not.
   ========================================================== */

(() => {
  "use strict";

  const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  // ---------- Toast (shared) ----------
  const toastEl = document.getElementById("toast");
  function showToast(message, type = "success") {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `r-toast show ${type}`;
    setTimeout(() => { toastEl.className = "r-toast"; }, 2800);
  }

  function showError(fieldId, message) {
    const el = document.getElementById(`err-${fieldId}`);
    if (el) el.textContent = message || "";
  }

  function clearErrors(scope) {
    (scope || document).querySelectorAll(".r-error-msg").forEach((el) => { el.textContent = ""; });
  }

  function setButtonLoading(btn, isLoading) {
    if (!btn) return;
    btn.classList.toggle("loading", isLoading);
    btn.disabled = isLoading;
  }

  // ---------- "Coming soon" nav items (shared across all pages) ----------
  document.querySelectorAll(".r-nav-item[data-soon]").forEach((item) => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      showToast(`${item.dataset.soon} module is coming soon.`);
    });
  });

  // ==================================================================
  // RECRUITER LOGIN PAGE
  // ==================================================================
  const recruiterLoginForm = document.getElementById("recruiterLoginForm");
  if (recruiterLoginForm) {
    const emailInput = document.getElementById("companyEmail");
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
    const resetEmail = document.getElementById("resetEmail");

    function openForgotModal() {
      resetEmail.value = emailInput.value.trim();
      modalOverlay.classList.add("show");
    }
    function closeForgotModal() { modalOverlay.classList.remove("show"); }

    forgotBtn.addEventListener("click", openForgotModal);
    closeModalBtn.addEventListener("click", closeForgotModal);
    cancelResetBtn.addEventListener("click", closeForgotModal);
    modalOverlay.addEventListener("click", (e) => { if (e.target === modalOverlay) closeForgotModal(); });

    sendResetBtn.addEventListener("click", () => {
      const val = resetEmail.value.trim();
      if (!val || !EMAIL_REGEX.test(val)) {
        resetEmail.classList.add("invalid");
        return;
      }
      resetEmail.classList.remove("invalid");
      closeForgotModal();
      showToast("If that email exists, a reset link has been sent.", "success");
    });

    recruiterLoginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearErrors();

      const email = emailInput.value.trim();
      const password = passwordInput.value;

      let valid = true;
      if (!email || !EMAIL_REGEX.test(email)) {
        showError("email", "Enter a valid company email.");
        valid = false;
      }
      if (!password) {
        showError("password", "Password is required.");
        valid = false;
      }
      if (!valid) return;

      setButtonLoading(submitBtn, true);

      try {
        const res = await fetch("/api/recruiter/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email,
            password,
            remember_me: document.getElementById("rememberMe").checked,
          }),
        });
        const data = await res.json();

        if (!res.ok || !data.success) {
          const errors = data.errors || {};
          if (errors.email) showError("email", errors.email);
          if (errors.password) showError("password", errors.password);
          if (!errors.email && !errors.password) showError("general", "Something went wrong.");
          showToast(errors.email || errors.password || "Login failed.", "error");
          return;
        }

        showToast("Login successful! Redirecting...", "success");
        setTimeout(() => { window.location.href = data.redirect || "/recruiter/dashboard"; }, 800);
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(submitBtn, false);
      }
    });
  }

  // ==================================================================
  // POST JOB PAGE
  // ==================================================================
  const postJobForm = document.getElementById("postJobForm");
  if (postJobForm) {
    const statusPills = document.getElementById("statusPills");
    let selectedStatus = "Active";

    statusPills.addEventListener("click", (e) => {
      const pill = e.target.closest(".r-status-pill");
      if (!pill) return;
      [...statusPills.children].forEach((p) => p.classList.remove("selected"));
      pill.classList.add("selected");
      selectedStatus = pill.dataset.value;
    });

    postJobForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearErrors(postJobForm);

      const payload = {
        title: document.getElementById("title").value.trim(),
        job_type: document.getElementById("jobType").value,
        location: document.getElementById("location").value.trim(),
        salary: document.getElementById("salary").value.trim(),
        experience: document.getElementById("experience").value.trim(),
        skills: document.getElementById("skills").value.trim(),
        description: document.getElementById("description").value.trim(),
        status: selectedStatus,
      };

      const btn = document.getElementById("postJobBtn");
      setButtonLoading(btn, true);

      try {
        const res = await fetch("/api/recruiter/post-job", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();

        if (!res.ok || !data.success) {
          const errors = data.errors || {};
          const map = { job_type: "jobType" };
          Object.entries(errors).forEach(([field, msg]) => showError(map[field] || field, msg));
          showToast("Please fix the errors and try again.", "error");
          return;
        }

        showToast("Job posted successfully!", "success");
        setTimeout(() => { window.location.href = data.redirect || "/recruiter/manage-jobs"; }, 800);
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(btn, false);
      }
    });
  }

  // ==================================================================
  // MANAGE JOBS PAGE
  // ==================================================================
  const jobsTableBody = document.getElementById("jobsTableBody");
  if (jobsTableBody) {
    // ---- Edit Job Modal ----
    const editModalOverlay = document.getElementById("editJobModalOverlay");
    const editJobForm = document.getElementById("editJobForm");
    const editStatusPills = document.getElementById("editStatusPills");
    let editSelectedStatus = "Active";

    function openEditModal(jobId) {
      fetch(`/api/recruiter/jobs/${jobId}`)
        .then((res) => res.json())
        .then((data) => {
          if (!data.success) {
            showToast("Could not load job details.", "error");
            return;
          }
          const job = data.job;
          document.getElementById("editJobId").value = job.id;
          document.getElementById("editTitle").value = job.title;
          document.getElementById("editJobType").value = job.job_type;
          document.getElementById("editLocation").value = job.location;
          document.getElementById("editSalary").value = job.salary || "";
          document.getElementById("editExperience").value = job.experience || "";
          document.getElementById("editSkills").value = job.skills || "";
          document.getElementById("editDescription").value = job.description || "";

          editSelectedStatus = job.status;
          [...editStatusPills.children].forEach((p) => {
            p.classList.toggle("selected", p.dataset.value === editSelectedStatus);
          });

          clearErrors(editJobForm);
          editModalOverlay.classList.add("show");
        })
        .catch(() => showToast("Network error loading job.", "error"));
    }

    function closeEditModal() { editModalOverlay.classList.remove("show"); }

    jobsTableBody.addEventListener("click", (e) => {
      const editBtn = e.target.closest(".edit-job-btn");
      if (editBtn) openEditModal(editBtn.dataset.jobId);
    });

    document.getElementById("closeEditModalBtn").addEventListener("click", closeEditModal);
    document.getElementById("cancelEditBtn").addEventListener("click", closeEditModal);
    editModalOverlay.addEventListener("click", (e) => { if (e.target === editModalOverlay) closeEditModal(); });

    editStatusPills.addEventListener("click", (e) => {
      const pill = e.target.closest(".r-status-pill");
      if (!pill) return;
      [...editStatusPills.children].forEach((p) => p.classList.remove("selected"));
      pill.classList.add("selected");
      editSelectedStatus = pill.dataset.value;
    });

    editJobForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearErrors(editJobForm);

      const jobId = document.getElementById("editJobId").value;
      const payload = {
        title: document.getElementById("editTitle").value.trim(),
        job_type: document.getElementById("editJobType").value,
        location: document.getElementById("editLocation").value.trim(),
        salary: document.getElementById("editSalary").value.trim(),
        experience: document.getElementById("editExperience").value.trim(),
        skills: document.getElementById("editSkills").value.trim(),
        description: document.getElementById("editDescription").value.trim(),
        status: editSelectedStatus,
      };

      const btn = document.getElementById("saveEditBtn");
      setButtonLoading(btn, true);

      try {
        const res = await fetch(`/api/recruiter/jobs/${jobId}/update`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();

        if (!res.ok || !data.success) {
          const errors = data.errors || {};
          const map = { job_type: "editJobType", title: "editTitle", location: "editLocation", description: "editDescription" };
          Object.entries(errors).forEach(([field, msg]) => showError(map[field] || field, msg));
          showToast("Please fix the errors and try again.", "error");
          return;
        }

        showToast("Job updated successfully.", "success");
        setTimeout(() => window.location.reload(), 700);
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(btn, false);
      }
    });

    // ---- Delete Job Modal ----
    const deleteModalOverlay = document.getElementById("deleteJobModalOverlay");
    const deleteJobTitle = document.getElementById("deleteJobTitle");
    const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");
    let jobIdPendingDelete = null;

    function openDeleteModal(jobId, jobTitle) {
      jobIdPendingDelete = jobId;
      deleteJobTitle.textContent = jobTitle;
      deleteModalOverlay.classList.add("show");
    }
    function closeDeleteModal() {
      deleteModalOverlay.classList.remove("show");
      jobIdPendingDelete = null;
    }

    jobsTableBody.addEventListener("click", (e) => {
      const delBtn = e.target.closest(".delete-job-btn");
      if (delBtn) openDeleteModal(delBtn.dataset.jobId, delBtn.dataset.jobTitle);
    });

    document.getElementById("closeDeleteModalBtn").addEventListener("click", closeDeleteModal);
    document.getElementById("cancelDeleteBtn").addEventListener("click", closeDeleteModal);
    deleteModalOverlay.addEventListener("click", (e) => { if (e.target === deleteModalOverlay) closeDeleteModal(); });

    confirmDeleteBtn.addEventListener("click", async () => {
      if (!jobIdPendingDelete) return;
      setButtonLoading(confirmDeleteBtn, true);

      try {
        const res = await fetch(`/api/recruiter/jobs/${jobIdPendingDelete}/delete`, { method: "POST" });
        const data = await res.json();

        if (!res.ok || !data.success) {
          showToast(data.message || "Could not delete job.", "error");
          return;
        }

        showToast("Job deleted successfully.", "success");
        const row = jobsTableBody.querySelector(`tr[data-job-id="${jobIdPendingDelete}"]`);
        if (row) row.remove();
        closeDeleteModal();
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      } finally {
        setButtonLoading(confirmDeleteBtn, false);
      }
    });
  }

  // ==================================================================
  // APPLICANTS PAGE
  // ==================================================================
  const applicantsTableBody = document.getElementById("applicantsTableBody");
  if (applicantsTableBody) {
    // ---- View Applicant Modal ----
    const viewModalOverlay = document.getElementById("viewApplicantModalOverlay");

    function openViewModal(btn) {
      document.getElementById("viewName").textContent = btn.dataset.name;
      document.getElementById("viewEmail").textContent = btn.dataset.email;
      document.getElementById("viewJob").textContent = btn.dataset.job;
      document.getElementById("viewPhone").textContent = btn.dataset.phone || "Not provided";
      document.getElementById("viewStatus").textContent = btn.dataset.status;
      viewModalOverlay.classList.add("show");
    }
    function closeViewModal() { viewModalOverlay.classList.remove("show"); }

    applicantsTableBody.addEventListener("click", (e) => {
      const viewBtn = e.target.closest(".view-applicant-btn");
      if (viewBtn) openViewModal(viewBtn);
    });

    document.getElementById("closeViewModalBtn").addEventListener("click", closeViewModal);
    document.getElementById("closeViewModalBtn2").addEventListener("click", closeViewModal);
    viewModalOverlay.addEventListener("click", (e) => { if (e.target === viewModalOverlay) closeViewModal(); });

    // ---- Rejection Remark Modal ----
    const rejectModalOverlay = document.getElementById("rejectApplicantModalOverlay");
    const closeRejectModalBtn = document.getElementById("closeRejectModalBtn");
    const cancelRejectBtn = document.getElementById("cancelRejectBtn");
    const confirmRejectBtn = document.getElementById("confirmRejectBtn");
    const rejectionRemarkInput = document.getElementById("rejectionRemarkInput");
    const rejectionRemarkError = document.getElementById("rejectionRemarkError");

    let pendingRejectAppId = null;
    let pendingRejectRow = null;

    function openRejectModal(appId, row) {
      pendingRejectAppId = appId;
      pendingRejectRow = row;
      if (rejectionRemarkInput) rejectionRemarkInput.value = "";
      if (rejectionRemarkError) rejectionRemarkError.style.display = "none";
      if (rejectModalOverlay) rejectModalOverlay.classList.add("show");
    }

    function closeRejectModal() {
      if (rejectModalOverlay) rejectModalOverlay.classList.remove("show");
      pendingRejectAppId = null;
      pendingRejectRow = null;
    }

    if (closeRejectModalBtn) closeRejectModalBtn.addEventListener("click", closeRejectModal);
    if (cancelRejectBtn) cancelRejectBtn.addEventListener("click", closeRejectModal);
    if (rejectModalOverlay) {
      rejectModalOverlay.addEventListener("click", (e) => {
        if (e.target === rejectModalOverlay) closeRejectModal();
      });
    }

    if (confirmRejectBtn) {
      confirmRejectBtn.addEventListener("click", () => {
        const remark = (rejectionRemarkInput ? rejectionRemarkInput.value : "").trim();
        if (!remark) {
          if (rejectionRemarkError) rejectionRemarkError.style.display = "block";
          return;
        }
        if (rejectionRemarkError) rejectionRemarkError.style.display = "none";
        const appId = pendingRejectAppId;
        const row = pendingRejectRow;
        closeRejectModal();
        if (appId && row) {
          updateStatus(appId, "Rejected", row, remark);
        }
      });
    }

    // ---- Shared application status workflow ----
    const BADGE_CLASS_BY_STATUS = {
      Applied: "r-badge-applied",
      Shortlisted: "r-badge-shortlisted",
      OA: "r-badge-oa",
      Interview: "r-badge-interview",
      Offer: "r-badge-offer",
      Rejected: "r-badge-rejected",
    };

    async function updateStatus(applicationId, newStatus, row, rejectionRemark = "") {
      try {
        const res = await fetch(`/api/recruiter/applications/${applicationId}/status`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: newStatus, rejection_remark: rejectionRemark }),
        });
        const data = await res.json();

        if (!res.ok || !data.success) {
          showToast(data.message || "Could not update status.", "error");
          return;
        }

        const badge = row.querySelector(".r-status-cell");
        if (badge) {
          badge.className = `r-status-cell r-badge ${BADGE_CLASS_BY_STATUS[newStatus] || ""}`;
          badge.textContent = newStatus;
        }
        const viewBtn = row.querySelector(".view-applicant-btn");
        if (viewBtn) viewBtn.dataset.status = newStatus;

        showToast(`Application marked as ${newStatus}.`, "success");
        window.setTimeout(() => window.location.reload(), 450);
      } catch (err) {
        showToast("Network error. Please try again.", "error");
      }
    }

    applicantsTableBody.addEventListener("click", (e) => {
      const btn = e.target.closest(".update-status-btn");
      if (!btn) return;
      const row = btn.closest("tr");
      const select = row.querySelector(".r-status-select");
      if (!select || !select.value) {
        showToast("Choose a status first.", "error");
        return;
      }
      if (select.value === "Rejected") {
        openRejectModal(btn.dataset.applicationId, row);
      } else {
        updateStatus(btn.dataset.applicationId, select.value, row);
      }
    });
  }
})();
