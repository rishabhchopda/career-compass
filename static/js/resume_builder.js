/* ==========================================================
   CareerCompass -- Resume Builder Client Logic
   ========================================================== */

(() => {
  'use strict';

  let resume = window.__INITIAL_RESUME__ || {};
  let currentTemplate = window.__INITIAL_TEMPLATE__ || 'classic';

  const toastEl = document.getElementById('toast');

  function showToast(msg, type = 'success') {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.className = 'toast show ' + type;
    setTimeout(() => { toastEl.className = 'toast'; }, 2800);
  }

  // --- TAB SWITCHING ---
  document.querySelectorAll('.rb-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.rb-tab').forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.rb-tab-pane').forEach(p => p.classList.remove('active'));
      tab.classList.add('active');
      const targetPane = document.getElementById('pane-' + tab.dataset.tab);
      if (targetPane) targetPane.classList.add('active');
    });
  });

  function updateTemplateDisplay(tpl) {
    const displayEl = document.getElementById('selectedTplDisplay');
    const tagEl = document.getElementById('tplTag');
    const nameMap = {
      classic: 'Professional', professional: 'Professional',
      modern: 'Modern', minimal: 'Minimal', creative: 'Creative'
    };
    const displayName = nameMap[tpl] || 'Professional';
    if (displayEl) displayEl.textContent = displayName;
    if (tagEl) tagEl.textContent = displayName + ' ATS';
  }

  // --- TEMPLATE PICKER ---
  document.querySelectorAll('.rb-tpl-card').forEach(card => {
    card.addEventListener('click', () => {
      document.querySelectorAll('.rb-tpl-card').forEach(c => c.classList.remove('active'));
      card.classList.add('active');
      currentTemplate = card.dataset.tpl;
      updateTemplateDisplay(currentTemplate);
      renderPreview();
    });
  });

  const useBtn = document.getElementById('useTplBtn');
  if (useBtn) {
    useBtn.addEventListener('click', () => {
      showToast('Selected template: ' + currentTemplate.toUpperCase());
      const workspace = document.querySelector('.rb-workspace');
      if (workspace) workspace.scrollIntoView({ behavior: 'smooth' });
    });
  }

  const activeCard = document.querySelector('.rb-tpl-card[data-tpl="' + currentTemplate + '"]');
  if (activeCard) {
    document.querySelectorAll('.rb-tpl-card').forEach(c => c.classList.remove('active'));
    activeCard.classList.add('active');
    updateTemplateDisplay(currentTemplate);
  }

  // --- INPUT BINDINGS ---
  // FIX: Use the correct element IDs that match resume_builder.html
  function initPersonalInputs() {
    const p = resume.personal || {};

    const fieldMap = {
      name:      'inpName',
      email:     'inpEmail',
      phone:     'inpPhone',
      location:  'inpLocation',
      linkedin:  'inpLinkedin',
      github:    'inpGithub',
      portfolio: 'inpPortfolio'
    };

    Object.entries(fieldMap).forEach(function(entry) {
      const key = entry[0];
      const elId = entry[1];
      const el = document.getElementById(elId);
      if (!el) return;
      el.value = p[key] || '';
      el.addEventListener('input', function() {
        if (!resume.personal) resume.personal = {};
        resume.personal[key] = el.value;
        renderPreview();
      });
    });

    const sumEl = document.getElementById('inpSummary');
    if (sumEl) {
      sumEl.value = resume.summary || '';
      sumEl.addEventListener('input', function() {
        resume.summary = sumEl.value;
        renderPreview();
      });
    }

    const skillsEl = document.getElementById('inpSkills');
    if (skillsEl) {
      skillsEl.value = Array.isArray(resume.skills) ? resume.skills.join(', ') : (resume.skills || '');
      skillsEl.addEventListener('input', function() {
        resume.skills = skillsEl.value.split(',').map(function(s) { return s.trim(); }).filter(Boolean);
        renderPreview();
      });
    }
  }

  // --- DYNAMIC LIST RENDERERS ---
  // FIX: Container IDs now match resume_builder.html (expList, eduList, projList, certList)
  function renderExpList() {
    var container = document.getElementById('expList');
    if (!container) return;
    container.innerHTML = '';
    (resume.experience || []).forEach(function(exp, idx) {
      var div = document.createElement('div');
      div.className = 'rb-item-card';
      div.innerHTML =
        '<button class="rb-item-del" data-type="exp" data-idx="' + idx + '">&times;</button>' +
        '<div class="rb-form-grid">' +
          '<div class="rb-field"><label>Job Title</label><input type="text" value="' + escapeHtml(exp.title || '') + '" oninput="updateExp(' + idx + ', &quot;title&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Company</label><input type="text" value="' + escapeHtml(exp.company || '') + '" oninput="updateExp(' + idx + ', &quot;company&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Start Date</label><input type="text" value="' + escapeHtml(exp.start || '') + '" oninput="updateExp(' + idx + ', &quot;start&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>End Date</label><input type="text" value="' + escapeHtml(exp.end || '') + '" oninput="updateExp(' + idx + ', &quot;end&quot;, this.value)"></div>' +
          '<div class="rb-field full-width"><label>Description / Bullet Points</label><textarea rows="3" oninput="updateExp(' + idx + ', &quot;description&quot;, this.value)">' + escapeHtml(exp.description || '') + '</textarea></div>' +
        '</div>';
      container.appendChild(div);
    });
  }

  function renderEduList() {
    var container = document.getElementById('eduList');
    if (!container) return;
    container.innerHTML = '';
    (resume.education || []).forEach(function(edu, idx) {
      var div = document.createElement('div');
      div.className = 'rb-item-card';
      div.innerHTML =
        '<button class="rb-item-del" data-type="edu" data-idx="' + idx + '">&times;</button>' +
        '<div class="rb-form-grid">' +
          '<div class="rb-field"><label>Institution</label><input type="text" value="' + escapeHtml(edu.institution || '') + '" oninput="updateEdu(' + idx + ', &quot;institution&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Degree / Field</label><input type="text" value="' + escapeHtml(edu.degree || '') + '" oninput="updateEdu(' + idx + ', &quot;degree&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Start Date</label><input type="text" value="' + escapeHtml(edu.start || '') + '" oninput="updateEdu(' + idx + ', &quot;start&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>End Date</label><input type="text" value="' + escapeHtml(edu.end || '') + '" oninput="updateEdu(' + idx + ', &quot;end&quot;, this.value)"></div>' +
        '</div>';
      container.appendChild(div);
    });
  }

  function renderProjList() {
    var container = document.getElementById('projList');
    if (!container) return;
    container.innerHTML = '';
    (resume.projects || []).forEach(function(proj, idx) {
      var div = document.createElement('div');
      div.className = 'rb-item-card';
      div.innerHTML =
        '<button class="rb-item-del" data-type="proj" data-idx="' + idx + '">&times;</button>' +
        '<div class="rb-form-grid">' +
          '<div class="rb-field"><label>Project Name</label><input type="text" value="' + escapeHtml(proj.name || '') + '" oninput="updateProj(' + idx + ', &quot;name&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Technologies Used</label><input type="text" value="' + escapeHtml(proj.tech || '') + '" oninput="updateProj(' + idx + ', &quot;tech&quot;, this.value)"></div>' +
          '<div class="rb-field full-width"><label>Description</label><textarea rows="2" oninput="updateProj(' + idx + ', &quot;description&quot;, this.value)">' + escapeHtml(proj.description || '') + '</textarea></div>' +
        '</div>';
      container.appendChild(div);
    });
  }

  function renderCertList() {
    var container = document.getElementById('certList');
    if (!container) return;
    container.innerHTML = '';
    (resume.certifications || []).forEach(function(cert, idx) {
      var div = document.createElement('div');
      div.className = 'rb-item-card';
      div.innerHTML =
        '<button class="rb-item-del" data-type="cert" data-idx="' + idx + '">&times;</button>' +
        '<div class="rb-form-grid">' +
          '<div class="rb-field"><label>Certification Name</label><input type="text" value="' + escapeHtml(cert.name || '') + '" oninput="updateCert(' + idx + ', &quot;name&quot;, this.value)"></div>' +
          '<div class="rb-field"><label>Issuer / Date</label><input type="text" value="' + escapeHtml(cert.issuer || '') + '" oninput="updateCert(' + idx + ', &quot;issuer&quot;, this.value)"></div>' +
        '</div>';
      container.appendChild(div);
    });
  }

  // --- DYNAMIC UPDATE HELPERS ---
  window.updateExp  = function(idx, key, val) { if (resume.experience)     { resume.experience[idx][key]     = val; renderPreview(); } };
  window.updateEdu  = function(idx, key, val) { if (resume.education)      { resume.education[idx][key]      = val; renderPreview(); } };
  window.updateProj = function(idx, key, val) { if (resume.projects)       { resume.projects[idx][key]       = val; renderPreview(); } };
  window.updateCert = function(idx, key, val) { if (resume.certifications) { resume.certifications[idx][key] = val; renderPreview(); } };

  // --- ADD ITEM HANDLERS ---
  var addExpBtn = document.getElementById('addExpBtn');
  if (addExpBtn) {
    addExpBtn.addEventListener('click', function() {
      if (!resume.experience) resume.experience = [];
      resume.experience.push({ title: '', company: '', start: '', end: '', description: '' });
      renderExpList(); renderPreview();
    });
  }

  var addEduBtn = document.getElementById('addEduBtn');
  if (addEduBtn) {
    addEduBtn.addEventListener('click', function() {
      if (!resume.education) resume.education = [];
      resume.education.push({ institution: '', degree: '', start: '', end: '' });
      renderEduList(); renderPreview();
    });
  }

  var addProjBtn = document.getElementById('addProjBtn');
  if (addProjBtn) {
    addProjBtn.addEventListener('click', function() {
      if (!resume.projects) resume.projects = [];
      resume.projects.push({ name: '', tech: '', description: '' });
      renderProjList(); renderPreview();
    });
  }

  var addCertBtn = document.getElementById('addCertBtn');
  if (addCertBtn) {
    addCertBtn.addEventListener('click', function() {
      if (!resume.certifications) resume.certifications = [];
      resume.certifications.push({ name: '', issuer: '' });
      renderCertList(); renderPreview();
    });
  }

  // Delete delegation
  document.addEventListener('click', function(e) {
    var delBtn = e.target.closest('.rb-item-del');
    if (delBtn) {
      var type = delBtn.dataset.type;
      var idx = parseInt(delBtn.dataset.idx, 10);
      if      (type === 'exp'  && resume.experience)     { resume.experience.splice(idx, 1);     renderExpList(); }
      else if (type === 'edu'  && resume.education)      { resume.education.splice(idx, 1);      renderEduList(); }
      else if (type === 'proj' && resume.projects)       { resume.projects.splice(idx, 1);       renderProjList(); }
      else if (type === 'cert' && resume.certifications) { resume.certifications.splice(idx, 1); renderCertList(); }
      renderPreview();
    }
  });

  // --- LIVE PREVIEW RENDERER ---
  function renderPreview() {
    var paper = document.getElementById('resumePaper');
    if (!paper) return;
    paper.className = 'rb-paper tpl-' + currentTemplate;

    var p = resume.personal || {};
    var name = (p.name && p.name.trim()) ? p.name.trim() : 'Your Name';
    var contactParts = [p.email, p.phone, p.location, p.linkedin, p.github, p.portfolio]
      .filter(function(v) { return v && v.trim(); });

    var html =
      '<h1 class="rp-name">' + escapeHtml(name) + '</h1>' +
      '<div class="rp-contact">' + escapeHtml(contactParts.join('  \u00b7  ')) + '</div>';

    if (resume.summary && resume.summary.trim()) {
      html += '<div class="rp-sec-head">Professional Summary</div>' +
              '<div class="rp-desc">' + escapeHtml(resume.summary.trim()) + '</div>';
    }

    if (resume.experience && resume.experience.length) {
      html += '<div class="rp-sec-head">Work Experience</div>';
      resume.experience.forEach(function(exp) {
        var period = [exp.start, exp.end].filter(Boolean).join(' - ');
        var parts = [exp.title, exp.company].filter(function(v) { return v && v.trim(); });
        var titleLine = parts.join(' \u2014 ');
        if (!titleLine) return;
        html +=
          '<div class="rp-item-title">' + escapeHtml(titleLine) + '</div>' +
          '<div class="rp-item-sub">' + escapeHtml(period) + (exp.location ? ' | ' + escapeHtml(exp.location) : '') + '</div>' +
          (exp.description && exp.description.trim() ? '<div class="rp-desc">' + escapeHtml(exp.description.trim()) + '</div>' : '');
      });
    }

    if (resume.education && resume.education.length) {
      html += '<div class="rp-sec-head">Education</div>';
      resume.education.forEach(function(edu) {
        var period = [edu.start, edu.end].filter(Boolean).join(' - ');
        if (!edu.institution && !edu.degree) return;
        html +=
          '<div class="rp-item-title">' + escapeHtml(edu.institution || '') + '</div>' +
          '<div class="rp-item-sub">' + escapeHtml(edu.degree || '') + (period ? ' (' + escapeHtml(period) + ')' : '') + '</div>';
      });
    }

    if (resume.projects && resume.projects.length) {
      html += '<div class="rp-sec-head">Key Projects</div>';
      resume.projects.forEach(function(proj) {
        if (!proj.name && !proj.tech) return;
        html +=
          '<div class="rp-item-title">' + escapeHtml(proj.name || '') + (proj.tech ? ' | ' + escapeHtml(proj.tech) : '') + '</div>' +
          (proj.description && proj.description.trim() ? '<div class="rp-desc">' + escapeHtml(proj.description.trim()) + '</div>' : '');
      });
    }

    if (resume.skills && resume.skills.length) {
      html += '<div class="rp-sec-head">Technical Skills</div><div class="rp-skills-list">';
      resume.skills.forEach(function(sk) {
        if (sk && sk.trim()) html += '<span class="rp-skill-chip">' + escapeHtml(sk) + '</span>';
      });
      html += '</div>';
    }

    if (resume.certifications && resume.certifications.length) {
      html += '<div class="rp-sec-head" style="margin-top:14px;">Certifications</div>';
      resume.certifications.forEach(function(c) {
        if (c.name && c.name.trim()) {
          html += '<div class="rp-desc" style="margin-bottom:4px;">\u2022 ' + escapeHtml(c.name) + (c.issuer ? ' \u2014 ' + escapeHtml(c.issuer) : '') + '</div>';
        }
      });
    }

    paper.innerHTML = html;
  }

  function escapeHtml(str) {
    if (!str) return '';
    var div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
  }

  // --- SAVE RESUME ---
  var saveBtn = document.getElementById('saveResumeBtn');
  if (saveBtn) {
    saveBtn.addEventListener('click', async function() {
      saveBtn.disabled = true;
      try {
        var res = await fetch('/api/resume/save', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ resume: resume, template: currentTemplate })
        });
        var data = await res.json();
        if (data.success) {
          showToast('Resume saved successfully!');
        } else {
          showToast(data.message || 'Failed to save.', 'error');
        }
      } catch (err) {
        showToast('Network error while saving.', 'error');
      } finally {
        saveBtn.disabled = false;
      }
    });
  }

  // --- DOWNLOAD PDF ---
  var pdfBtn = document.getElementById('downloadPdfBtn');
  if (pdfBtn) {
    pdfBtn.addEventListener('click', async function() {
      pdfBtn.disabled = true;
      showToast('Generating text-based PDF on server...');
      try {
        var res = await fetch('/api/resume/pdf', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ resume: resume, template: currentTemplate })
        });
        if (res.ok) {
          var blob = await res.blob();
          var url = window.URL.createObjectURL(blob);
          var a = document.createElement('a');
          a.href = url;
          var name = (resume.personal && resume.personal.name)
            ? resume.personal.name.replace(/\s+/g, '_')
            : 'Resume';
          a.download = name + '_' + currentTemplate.toUpperCase() + '.pdf';
          document.body.appendChild(a);
          a.click();
          a.remove();
          window.URL.revokeObjectURL(url);
          showToast('PDF downloaded!');
        } else {
          showToast('PDF generation error.', 'error');
        }
      } catch (err) {
        showToast('Network error during PDF download.', 'error');
      } finally {
        pdfBtn.disabled = false;
      }
    });
  }

  // --- INITIALIZE ---
  initPersonalInputs();
  renderExpList();
  renderEduList();
  renderProjList();
  renderCertList();
  renderPreview();

})();
