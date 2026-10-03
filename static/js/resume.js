(() => {
  "use strict";

  const form = document.getElementById('uploadResumeForm');
  const triggerBtn = document.getElementById('triggerChooseFileBtn');
  const fileInput = document.getElementById('uploadedResumeFile');
  const toast = document.getElementById('toast');

  const notify = (message, error = false) => {
    if (!toast) return;
    toast.textContent = message;
    toast.className = `toast show${error ? ' error' : ''}`;
    setTimeout(() => { toast.className = 'toast'; }, 3200);
  };

  if (triggerBtn && fileInput) {
    triggerBtn.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => {
      if (fileInput.files && fileInput.files.length > 0) {
        form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
      }
    });
  }

  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const file = fileInput && fileInput.files ? fileInput.files[0] : null;

      if (!file) {
        notify('Choose a PDF resume to upload.', true);
        return;
      }
      if (!/\.pdf$/i.test(file.name)) {
        notify('Only PDF resumes are accepted.', true);
        if (fileInput) fileInput.value = '';
        return;
      }
      if (file.size === 0 || file.size > 5 * 1024 * 1024) {
        notify('Resume must be a PDF smaller than 5 MB.', true);
        if (fileInput) fileInput.value = '';
        return;
      }

      if (triggerBtn) triggerBtn.disabled = true;
      notify('Uploading resume...');

      try {
        const formData = new FormData();
        formData.append('resume', file);

        const response = await fetch('/api/resume/upload', {
          method: 'POST',
          body: formData,
        });

        const data = await response.json();
        if (!response.ok || !data.success) {
          throw new Error(data.message || 'Resume upload failed. Please try again.');
        }

        notify('Resume uploaded successfully!');
        setTimeout(() => {
          window.location.reload();
        }, 500);
      } catch (error) {
        notify(error.message || 'Resume upload failed. Please try again.', true);
        if (fileInput) fileInput.value = '';
      } finally {
        if (triggerBtn) triggerBtn.disabled = false;
      }
    });
  }

  const deleteButton = document.getElementById('deleteResumeBtn');
  if (deleteButton) {
    deleteButton.addEventListener('click', async () => {
      if (!window.confirm('Delete your uploaded resume?')) return;
      deleteButton.disabled = true;
      try {
        const response = await fetch('/api/resume/uploaded/delete', { method: 'POST' });
        const data = await response.json();
        if (!data.success) throw new Error(data.message || 'Resume deletion failed.');
        window.location.reload();
      } catch (error) {
        notify(error.message || 'Resume deletion failed.', true);
        deleteButton.disabled = false;
      }
    });
  }
})();
