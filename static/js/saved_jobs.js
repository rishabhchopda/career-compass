/* ==========================================================
   CareerCompass -- Saved Jobs Module (Client Logic)
   ========================================================== */

(() => {
  'use strict';

  const toastEl = document.getElementById('toast');

  function showToast(message, type = 'success') {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `toast show ${type}`;
    setTimeout(() => { toastEl.className = 'toast'; }, 2800);
  }

  // Coming-soon nav items
  document.querySelectorAll('[data-soon]').forEach(item => {
    item.addEventListener('click', e => {
      e.preventDefault();
      showToast(`${item.dataset.soon} module is coming soon.`);
    });
  });

  function unsaveJob(jobId) {
    const card = document.getElementById(`sj-card-${jobId}`);
    if (!card) return;

    // Optimistic: animate out immediately
    card.classList.add('sj-removing');

    fetch(`/api/jobs/${jobId}/unsave`, { method: 'POST' })
      .then(r => r.json())
      .then(data => {
        if (data.success) {
          setTimeout(() => {
            card.remove();
            updateCount();
            checkEmpty();
            showToast('Job removed from saved list.');
          }, 340);
        } else {
          card.classList.remove('sj-removing');
          showToast('Could not remove job. Please try again.', 'error');
        }
      })
      .catch(() => {
        card.classList.remove('sj-removing');
        showToast('Could not remove job. Please try again.', 'error');
      });
  }

  function updateCount() {
    const countEl = document.querySelector('.sj-count');
    if (!countEl) return;
    const remaining = document.querySelectorAll('.sj-card').length;
    countEl.textContent = `${remaining} saved job${remaining !== 1 ? 's' : ''}`;
  }

  function checkEmpty() {
    const list = document.getElementById('savedJobsList');
    if (!list) return;
    if (list.querySelectorAll('.sj-card').length === 0) {
      list.remove();
      const main = document.querySelector('.main-content');
      if (main) {
        const countEl = document.querySelector('.sj-count');
        if (countEl) countEl.remove();
        const emptyHtml = `
          <div class="sj-empty-state">
            <div class="sj-empty-icon">
              <svg viewBox="0 0 24 24" fill="none"><path d="M6 2h12a1 1 0 011 1v18l-7-4-7 4V3a1 1 0 011-1z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </div>
            <h2>No saved jobs yet</h2>
            <p>Save interesting opportunities from the Jobs section and they will appear here.</p>
            <a href="/jobs" class="sj-browse-btn" style="margin-top:20px;display:inline-flex;">Browse Jobs</a>
          </div>`;
        main.insertAdjacentHTML('beforeend', emptyHtml);
      }
    }
  }

  // Wire up unsave buttons
  document.addEventListener('click', e => {
    const btn = e.target.closest('.sj-remove-btn');
    if (btn) {
      const jobId = btn.dataset.jobId;
      if (jobId) unsaveJob(parseInt(jobId, 10));
    }
  });

})();
