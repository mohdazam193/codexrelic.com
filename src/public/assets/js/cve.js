document.addEventListener('DOMContentLoaded', () => {
  const listEl = document.getElementById('cve-list');
  const searchInput = document.getElementById('cve-search-input');
  const filterBtns = document.querySelectorAll('.cve-filter-btn');
  const refreshBtn = document.getElementById('cve-refresh-btn');
  const lastUpdatedEl = document.getElementById('cve-last-updated');
  const countBadgeEl = document.getElementById('cve-visible-count');

  const kpiTotal = document.getElementById('kpi-total');
  const kpiKev = document.getElementById('kpi-kev');
  const kpiCritical = document.getElementById('kpi-critical');
  const kpiRansomware = document.getElementById('kpi-ransomware');

  let allCves = [];
  let activeFilter = 'all';
  let searchQuery = '';

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function safeUrl(url) {
    if (!url || typeof url !== 'string') return '#';
    return /^https?:\/\//i.test(url) ? url : '#';
  }

  function formatTimestamp(iso) {
    if (!iso) return 'Pending initial sync';
    try {
      const d = new Date(iso.endsWith('Z') ? iso : `${iso}Z`);
      return d.toLocaleString(undefined, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return iso;
    }
  }

  function renderKpis(stats = {}, totalKevCatalog = 0) {
    if (kpiTotal) kpiTotal.textContent = stats.total_priority ?? allCves.length;
    if (kpiKev) {
      kpiKev.textContent = stats.kev_count ?? 0;
      const sub = kpiKev.nextElementSibling;
      if (sub && totalKevCatalog) {
        sub.textContent = `of ${totalKevCatalog} in CISA catalog`;
      }
    }
    if (kpiCritical) kpiCritical.textContent = stats.critical_count ?? 0;
    if (kpiRansomware) kpiRansomware.textContent = stats.ransomware_count ?? 0;
  }

  function matchesFilter(item) {
    if (activeFilter === 'kev' && !item.actively_exploited) return false;
    if (activeFilter === 'rapid7' && !item.rapid7_advisory && item.source !== 'Rapid7') return false;
    if (activeFilter === 'critical' && item.severity !== 'CRITICAL') return false;
    if (activeFilter === 'high' && item.severity !== 'HIGH') return false;
    if (
      activeFilter === 'ransomware' &&
      (item.ransomware_use || '').toLowerCase() !== 'known'
    ) {
      return false;
    }

    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      const haystack = [
        item.id,
        item.title,
        item.vendor,
        item.product,
        item.description,
        ...(item.cwes || []),
      ]
        .join(' ')
        .toLowerCase();
      if (!haystack.includes(q)) return false;
    }

    return true;
  }

  function renderCveCard(item) {
    const isCritical = item.severity === 'CRITICAL';
    const sevClass = isCritical ? 'severity-critical' : 'severity-high';
    const sevBadgeClass = isCritical ? 'cve-badge-critical' : 'cve-badge-high';

    const exploitedBadge = item.actively_exploited
      ? `<span class="cve-badge cve-badge-kev"><span class="pulse-dot" style="width:6px;height:6px;"></span>Actively Exploited</span>`
      : '';

    const ransomwareBadge =
      (item.ransomware_use || '').toLowerCase() === 'known'
        ? `<span class="cve-badge cve-badge-ransomware">Ransomware Linked</span>`
        : '';

    const rapid7Badge =
      item.rapid7_advisory && item.source !== 'Rapid7'
        ? `<span class="cve-badge cve-badge-source" style="color:var(--c-accent);border-color:rgba(93,209,197,0.35);">Rapid7 Intel</span>`
        : '';

    const cvssBadge =
      item.cvss_score !== null && item.cvss_score !== undefined
        ? `<span class="cve-badge cve-badge-source">CVSS ${escapeHtml(item.cvss_score)}</span>`
        : '';

    const cweTags = (item.cwes || [])
      .slice(0, 3)
      .map((cwe) => `<span class="cve-meta-tag">${escapeHtml(cwe)}</span>`)
      .join('');

    const dueDateHtml = item.due_date
      ? `<span>Due: <strong>${escapeHtml(item.due_date)}</strong></span>`
      : '';

    const advisoryLinksHtml = (item.advisory_links || [])
      .slice(0, 2)
      .map(
        (url, idx) =>
          `<a href="${escapeHtml(safeUrl(url))}" target="_blank" rel="noopener noreferrer" class="cve-ext-link">Advisory ${idx + 1} ↗</a>`
      )
      .join('');

    const remediationHtml = item.required_action
      ? `
        <div class="cve-remediation">
          <span class="cve-remediation-label">Required Remediation</span>
          ${escapeHtml(item.required_action)}
        </div>
      `
      : '';

    return `
      <article class="cve-card ${sevClass}">
        <div class="cve-card-top">
          <div class="cve-badges">
            <span class="cve-id-pill">${escapeHtml(item.id)}</span>
            <span class="cve-badge ${sevBadgeClass}">${escapeHtml(item.severity)}</span>
            ${exploitedBadge}
            ${ransomwareBadge}
            ${rapid7Badge}
            ${cvssBadge}
            <span class="cve-badge cve-badge-source">${escapeHtml(item.source || 'FEED')}</span>
          </div>
          <div class="cve-dates">
            <span>Added: <strong>${escapeHtml(item.date_added || 'Recent')}</strong></span>
            ${dueDateHtml}
          </div>
        </div>

        <h2 class="cve-title">${escapeHtml(item.title)}</h2>

        <div class="cve-meta-tags">
          <span class="cve-meta-tag">Vendor: ${escapeHtml(item.vendor || 'Unknown')}</span>
          <span class="cve-meta-tag">Product: ${escapeHtml(item.product || 'Unknown')}</span>
          ${cweTags}
        </div>

        <p class="cve-desc">${escapeHtml(item.description)}</p>

        ${remediationHtml}

        <div class="cve-card-footer">
          <div class="cve-links">
            <a href="${escapeHtml(safeUrl(item.rapid7_db_link || `https://www.rapid7.com/db/?q=${encodeURIComponent(item.id || '')}`))}" target="_blank" rel="noopener noreferrer" class="cve-ext-link">Rapid7 DB ↗</a>
            <a href="${escapeHtml(safeUrl(item.nvd_link))}" target="_blank" rel="noopener noreferrer" class="cve-ext-link">NVD Detail ↗</a>
            <a href="${escapeHtml(safeUrl(item.cve_org_link))}" target="_blank" rel="noopener noreferrer" class="cve-ext-link">CVE.org ↗</a>
            ${advisoryLinksHtml}
          </div>
          <span style="font-family:var(--font-mono);font-size:0.7rem;color:var(--c-text-muted);">
            Priority Score: ${escapeHtml(item.priority_score ?? '--')}/100
          </span>
        </div>
      </article>
    `;
  }

  function renderList() {
    const filtered = allCves.filter(matchesFilter);
    if (countBadgeEl) {
      countBadgeEl.textContent = `Showing ${filtered.length} of ${allCves.length} advisories`;
    }

    if (filtered.length === 0) {
      listEl.innerHTML = `
        <div class="bento-panel" style="padding: var(--sp-8); text-align: center;">
          <p style="font-family: var(--font-mono); font-size: 0.85rem; color: var(--c-text-muted);">
            No priority CVEs match your current filter or search query.
          </p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = filtered.map(renderCveCard).join('');
  }

  async function loadCves() {
    try {
      const res = await fetch('/api/cves');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();

      allCves = payload.cves || [];
      renderKpis(payload.stats || {}, payload.total_kev_count || 0);
      if (lastUpdatedEl) {
        lastUpdatedEl.textContent = `Last Synced: ${formatTimestamp(payload.last_fetch)}`;
      }
      renderList();
    } catch (err) {
      console.error('Error loading priority CVEs:', err);
      listEl.innerHTML = `
        <div class="bento-panel" style="padding: var(--sp-8); text-align: center;">
          <p style="font-family: var(--font-mono); font-size: 0.85rem; color: var(--c-red);">
            Failed to load priority CVE feed. Please try refreshing shortly.
          </p>
        </div>
      `;
    }
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      filterBtns.forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      activeFilter = btn.dataset.filter || 'all';
      renderList();
    });
  });

  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      searchQuery = e.target.value.trim();
      renderList();
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener('click', async () => {
      const originalText = refreshBtn.textContent;
      refreshBtn.disabled = true;
      refreshBtn.textContent = 'Syncing...';
      try {
        const res = await fetch('/api/cves/refresh', { method: 'POST' });
        const result = await res.json();
        if (result.data && Array.isArray(result.data.cves)) {
          allCves = result.data.cves;
          renderKpis(result.data.stats || {}, result.data.total_kev_count || 0);
          if (lastUpdatedEl) {
            lastUpdatedEl.textContent = `Last Synced: ${formatTimestamp(result.data.last_fetch)}`;
          }
          renderList();
        }
        refreshBtn.textContent = result.refreshed ? 'Synced ✓' : 'Up to date';
      } catch (err) {
        console.error('Manual CVE refresh failed:', err);
        refreshBtn.textContent = 'Sync failed';
      } finally {
        setTimeout(() => {
          refreshBtn.disabled = false;
          refreshBtn.textContent = originalText;
        }, 2000);
      }
    });
  }

  loadCves();
});
