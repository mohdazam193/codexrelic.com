document.addEventListener('DOMContentLoaded', () => {
  const listEl = document.getElementById('learnings-list');
  const searchInput = document.getElementById('learnings-search-input');
  const tagFilterRow = document.getElementById('learnings-tag-filters');
  const todayDateBadge = document.getElementById('learnings-today-date');
  const countEl = document.getElementById('learnings-count');

  let allEntries = [];
  let activeTag = 'all';
  let searchQuery = '';

  const todayIso = new Date().toISOString().slice(0, 10);
  if (todayDateBadge) {
    todayDateBadge.textContent = `Today: ${todayIso}`;
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function renderTagFilters(entries) {
    if (!tagFilterRow) return;
    const tagSet = new Set();
    entries.forEach((entry) => (entry.tags || []).forEach((t) => tagSet.add(t)));

    const buttons = ['all', ...Array.from(tagSet).slice(0, 8)];
    tagFilterRow.innerHTML = buttons
      .map((tag) => {
        const label = tag === 'all' ? 'All Topics' : tag;
        const activeCls = activeTag === tag ? 'active' : '';
        return `<button class="cve-filter-btn ${activeCls}" data-tag="${escapeHtml(tag)}">${escapeHtml(label)}</button>`;
      })
      .join('');

    tagFilterRow.querySelectorAll('.cve-filter-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeTag = btn.dataset.tag || 'all';
        tagFilterRow.querySelectorAll('.cve-filter-btn').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        renderEntries();
      });
    });
  }

  function matches(entry) {
    if (activeTag !== 'all' && !(entry.tags || []).includes(activeTag)) {
      return false;
    }
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      const haystack = [
        entry.date,
        entry.title,
        entry.category,
        entry.summary,
        ...(entry.tags || []),
        ...(entry.steps || []).map((s) => `${s.heading} ${s.body}`),
      ]
        .join(' ')
        .toLowerCase();
      if (!haystack.includes(q)) return false;
    }
    return true;
  }

  function renderCard(entry) {
    const isToday = entry.date === todayIso;
    const todayPill = isToday
      ? `<span class="bento-status status-green">TODAY</span>`
      : '';

    const tagsHtml = (entry.tags || [])
      .map((t) => `<span class="cve-meta-tag">${escapeHtml(t)}</span>`)
      .join('');

    const archHtml = entry.architecture
      ? `<pre class="learning-arch-box">${escapeHtml(entry.architecture)}</pre>`
      : '';

    const stepsHtml = (entry.steps || [])
      .map((step, idx) => {
        const calloutHtml = step.callout
          ? `
            <div class="guide-callout">
              <svg class="guide-callout-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
              <div class="guide-callout-text">${escapeHtml(step.callout)}</div>
            </div>
          `
          : '';

        const codeId = `code-${entry.id}-${idx}`;
        const codeHtml = step.code
          ? `
            <div class="learning-code-wrap">
              <div class="learning-code-bar">
                <span>${escapeHtml(step.code_lang || 'code')}</span>
                <button class="learning-copy-btn" data-copy-target="${escapeHtml(codeId)}">Copy</button>
              </div>
              <pre class="learning-code-pre"><code id="${escapeHtml(codeId)}">${escapeHtml(step.code)}</code></pre>
            </div>
          `
          : '';

        return `
          <div class="learning-step">
            <div class="learning-step-head">
              <span class="learning-step-num">STEP ${escapeHtml(step.step)}</span>
              <h3 class="learning-step-title">${escapeHtml(step.heading)}</h3>
            </div>
            <p class="learning-step-body">${escapeHtml(step.body)}</p>
            ${calloutHtml}
            ${codeHtml}
          </div>
        `;
      })
      .join('');

    const checklistHtml =
      entry.checklist && entry.checklist.length
        ? `
          <div>
            <span class="cve-remediation-label" style="margin-bottom:var(--sp-2);">Production Readiness Checklist</span>
            <div class="learning-checklist">
              ${entry.checklist
                .map(
                  (c) => `
                  <div class="learning-check-item">
                    <span class="learning-check-icon">✓</span>
                    <span>${escapeHtml(c)}</span>
                  </div>
                `
                )
                .join('')}
            </div>
          </div>
        `
        : '';

    return `
      <article class="learning-card">
        <div class="learning-top">
          <div class="learning-date-group">
            <span class="learning-date-pill">${escapeHtml(entry.date)}</span>
            ${todayPill}
            <span class="cve-badge cve-badge-source">${escapeHtml(entry.category || 'Engineering')}</span>
          </div>
          <span class="read-time-badge">${escapeHtml(entry.read_time || '5 min read')}</span>
        </div>

        <h2 class="learning-title">${escapeHtml(entry.title)}</h2>

        <div class="cve-meta-tags">${tagsHtml}</div>

        <p class="cve-desc">${escapeHtml(entry.summary)}</p>

        ${archHtml}

        <div class="learning-steps">${stepsHtml}</div>

        ${checklistHtml}
      </article>
    `;
  }

  function renderEntries() {
    const filtered = allEntries.filter(matches);
    if (countEl) {
      countEl.textContent = `Showing ${filtered.length} of ${allEntries.length} learning ${allEntries.length === 1 ? 'entry' : 'entries'}`;
    }
    if (filtered.length === 0) {
      listEl.innerHTML = `
        <div class="bento-panel" style="padding: var(--sp-8); text-align: center;">
          <p style="font-family: var(--font-mono); font-size: 0.85rem; color: var(--c-text-muted);">
            No daily learnings match your current filter or search query.
          </p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = filtered.map(renderCard).join('');

    listEl.querySelectorAll('.learning-copy-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const targetEl = document.getElementById(btn.dataset.copyTarget);
        if (!targetEl) return;
        try {
          await navigator.clipboard.writeText(targetEl.textContent);
          const orig = btn.textContent;
          btn.textContent = 'Copied ✓';
          setTimeout(() => {
            btn.textContent = orig;
          }, 1600);
        } catch {
          btn.textContent = 'Copy failed';
        }
      });
    });
  }

  async function loadLearnings() {
    try {
      const res = await fetch('/api/daily-learnings');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      allEntries = await res.json();
      renderTagFilters(allEntries);
      renderEntries();
    } catch (err) {
      console.error('Error loading daily learnings:', err);
      listEl.innerHTML = `
        <div class="bento-panel" style="padding: var(--sp-8); text-align: center;">
          <p style="font-family: var(--font-mono); font-size: 0.85rem; color: var(--c-red);">
            Failed to load daily learnings. Please try again shortly.
          </p>
        </div>
      `;
    }
  }

  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      searchQuery = e.target.value.trim();
      renderEntries();
    });
  }

  loadLearnings();
});
