/**
 * Courses Module Frontend JS - CareerCompass
 * Fetches /api/courses and renders course card grid or appropriate empty states.
 */

document.addEventListener('DOMContentLoaded', () => {
  fetchCourseRecommendations();
});

async function fetchCourseRecommendations() {
  const loadingEl = document.getElementById('coursesLoading');
  const noResumeEl = document.getElementById('coursesNoResume');
  const noGapsEl = document.getElementById('coursesNoGaps');
  const comingSoonEl = document.getElementById('coursesComingSoon');
  const gridEl = document.getElementById('coursesGrid');

  // Hide all sections initially
  if (noResumeEl) noResumeEl.style.display = 'none';
  if (noGapsEl) noGapsEl.style.display = 'none';
  if (comingSoonEl) comingSoonEl.style.display = 'none';
  if (gridEl) gridEl.style.display = 'none';
  if (loadingEl) loadingEl.style.display = 'flex';

  try {
    const response = await fetch('/api/courses');
    if (!response.ok) {
      throw new Error(`HTTP error ${response.status}`);
    }
    const data = await response.json();

    if (loadingEl) loadingEl.style.display = 'none';

    // State 1: No Resume Uploaded
    if (!data.has_resume) {
      if (noResumeEl) noResumeEl.style.display = 'block';
      return;
    }

    // State 2: No Skill Gap / Student already well covered
    if (!data.has_skill_gap) {
      if (noGapsEl) noGapsEl.style.display = 'block';
      return;
    }

    // State 3: Empty Course Catalog
    if (!data.courses || data.courses.length === 0) {
      if (comingSoonEl) comingSoonEl.style.display = 'block';
      return;
    }

    // State 4: Render Course Cards Grid
    renderCourseGrid(data.courses, gridEl);

  } catch (error) {
    console.error('Error fetching course recommendations:', error);
    if (loadingEl) loadingEl.style.display = 'none';
    if (comingSoonEl) comingSoonEl.style.display = 'block';
  }
}

function renderCourseGrid(courses, gridEl) {
  if (!gridEl) return;
  gridEl.innerHTML = '';

  courses.forEach(course => {
    const card = document.createElement('div');
    card.className = 'course-card';

    // Platform Badge
    const platform = course.platform || 'Course';
    // Relevance score
    const relevance = course.relevance_score !== undefined ? course.relevance_score : 0;
    // Price
    const rawPrice = course.price;
    const priceStr = (rawPrice === 0 || rawPrice === '0' || rawPrice === 'Free' || !rawPrice) ? 'Free' : (typeof rawPrice === 'number' ? `₹${rawPrice}` : String(rawPrice));
    const isFree = priceStr.toLowerCase().trim() === 'free';
    const priceClass = isFree ? 'course-price free' : 'course-price';

    // Duration, Rating, Learners, Type, Certificate
    const duration = course.duration || 'Self-paced';
    const rating = course.rating !== null && course.rating !== undefined ? course.rating : null;
    const learners = course.learner_count || null;
    const courseType = course.type || (course.certificate ? 'Certificate' : null);

    let metaItemsHtml = `
      <span class="meta-item">
        <svg class="meta-icon" viewBox="0 0 24 24"><path d="M12 2a10 10 0 100 20 10 10 0 000-20zm0 18a8 8 0 110-16 8 8 0 010 16zm.5-13H11v6l5.2 3.1.8-1.3-4.5-2.7V7z"/></svg>
        ${escapeHtml(duration)}
      </span>
    `;

    if (rating !== null) {
      metaItemsHtml += `
        <span class="meta-item">
          <svg class="meta-icon star" viewBox="0 0 24 24"><path d="M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z"/></svg>
          ${escapeHtml(rating.toString())}
        </span>
      `;
    }

    if (learners !== null) {
      metaItemsHtml += `
        <span class="meta-item">
          <svg class="meta-icon" viewBox="0 0 24 24"><path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/></svg>
          ${escapeHtml(learners)}
        </span>
      `;
    } else if (courseType) {
      metaItemsHtml += `
        <span class="meta-item">
          <svg class="meta-icon" viewBox="0 0 24 24"><path d="M12 3L1 9l11 6 9-4.91V17h2V9L12 3z"/></svg>
          ${escapeHtml(courseType)}
        </span>
      `;
    }

    // Skills & Difficulty
    const difficulty = course.difficulty || 'All Levels';
    const skillsList = course.skills || [];

    const skillTagsHtml = skillsList
      .slice(0, 4)
      .map(s => `<span class="skill-tag">${escapeHtml(s)}</span>`)
      .join('');

    const targetUrl = course.url && course.url !== '#' ? escapeHtml(course.url) : '#';
    const linkTarget = course.url && course.url !== '#' ? '_blank' : '_self';

    card.innerHTML = `
      <div>
        <div class="course-card-header">
          <span class="platform-badge">${escapeHtml(platform)}</span>
          <span class="relevance-badge">${relevance}% relevant</span>
        </div>
        <h3 class="course-title">${escapeHtml(course.title || 'Untitled Course')}</h3>
        <div class="course-meta">
          ${metaItemsHtml}
        </div>
        <div class="course-tags">
          <span class="difficulty-badge">${escapeHtml(difficulty)}</span>
          ${skillTagsHtml}
        </div>
      </div>
      <div class="course-card-footer">
        <span class="${priceClass}">${escapeHtml(priceStr)}</span>
        <a href="${targetUrl}" target="${linkTarget}" rel="noopener" class="btn-start-learning">
          <span>▷ Start Learning</span>
        </a>
      </div>
    `;

    gridEl.appendChild(card);
  });

  gridEl.style.display = 'grid';
}

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
