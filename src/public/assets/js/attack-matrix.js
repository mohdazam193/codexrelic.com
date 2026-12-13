document.addEventListener('DOMContentLoaded', () => {
  const kpiBlocked = document.getElementById('matrix-kpi-blocked');
  const kpiBans = document.getElementById('matrix-kpi-bans');
  const kpiVector = document.getElementById('matrix-kpi-vector');
  const kpiCountry = document.getElementById('matrix-kpi-country');

  const vectorsListEl = document.getElementById('matrix-vectors-list');
  const targetsListEl = document.getElementById('matrix-targets-list');
  const originsGridEl = document.getElementById('matrix-origins-grid');
  const eventsListEl = document.getElementById('matrix-events-list');
  const visibleCountEl = document.getElementById('matrix-visible-count');
  const streamStatusEl = document.getElementById('matrix-stream-status');

  const filterBtns = document.querySelectorAll('.cve-filter-btn');
  const searchInput = document.getElementById('matrix-search-input');

  let activeFilter = 'all';
  let searchQuery = '';
  let cachedEvents = [];

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function renderBars(container, items, emptyMsg) {
    if (!container) return;
    if (!items || items.length === 0) {
      container.innerHTML = `<p style="font-family:var(--font-mono);font-size:0.78rem;color:var(--c-text-muted);">${escapeHtml(emptyMsg)}</p>`;
      return;
    }
    container.innerHTML = items
      .map(
        (item) => `
      <div class="matrix-bar-item">
        <div class="matrix-bar-meta">
          <span>${escapeHtml(item.name)}</span>
          <span class="matrix-bar-count">${escapeHtml(item.count)} (${escapeHtml(item.percent)}%)</span>
        </div>
        <div class="matrix-bar-track">
          <div class="matrix-bar-fill" style="width:${Math.max(4, Math.min(100, item.percent || 0))}%"></div>
        </div>
      </div>
    `
      )
      .join('');
  }

  function renderOrigins(origins) {
    if (!originsGridEl) return;
    if (!origins || origins.length === 0) {
      originsGridEl.innerHTML = `<p style="font-family:var(--font-mono);font-size:0.78rem;color:var(--c-text-muted);">No attacker origins recorded yet — perimeter is quiet.</p>`;
      return;
    }
    originsGridEl.innerHTML = origins
      .map((o) => {
        const cc = o.country_code ? ` (${o.country_code})` : '';
        const locLabel = o.city && o.city !== 'Unknown' ? `${o.city}, ${o.country}${cc}` : `${o.country}${cc}`;
        return `
          <div class="matrix-origin-chip">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(locLabel)}</span>
            <span class="cve-id-pill" style="font-size:0.72rem;padding:1px 7px;">${escapeHtml(o.count)}</span>
          </div>
        `;
      })
      .join('');
  }

  function matches(e) {
    if (activeFilter !== 'all') {
      if (activeFilter === 'banned') {
        if (!(e.action || '').includes('BANNED')) return false;
      } else if (!(e.vector || '').toLowerCase().includes(activeFilter)) {
        return false;
      }
    }
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      const hay = [
        e.ip,
        e.country,
        e.city,
        e.isp,
        e.path,
        e.vector,
        e.target_surface,
        e.user_agent,
      ]
        .join(' ')
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }

  function renderEventCard(e) {
    const isCritical = e.severity === 'CRITICAL';
    const sevCls = isCritical ? 'sev-critical' : 'sev-high';
    const sevBadge = isCritical ? 'cve-badge-critical' : 'cve-badge-high';
    const isBanned = (e.action || '').includes('BANNED');
    const actionBadge = isBanned
      ? `<span class="cve-badge cve-badge-kev">${escapeHtml(e.action)}</span>`
      : `<span class="cve-badge cve-badge-source">${escapeHtml(e.action || 'BLOCKED (403)')}</span>`;

    const locParts = [e.city, e.region, e.country].filter((x) => x && x !== 'Unknown');
    const locStr = locParts.length ? locParts.join(', ') : e.country || 'Unknown';
    const ccStr = e.country_code ? ` (${e.country_code})` : '';

    return `
      <article class="threat-event-card ${sevCls}">
        <div class="cve-card-top">
          <div class="cve-badges">
            <span class="cve-id-pill">${escapeHtml(e.ip || 'unknown')}</span>
            <span class="cve-badge ${sevBadge}">${escapeHtml(e.severity || 'HIGH')}</span>
            <span class="cve-badge cve-badge-source">${escapeHtml(e.vector || 'Recon Probe')}</span>
            ${actionBadge}
          </div>
          <div class="cve-dates">
            <span>${escapeHtml(e.date || '')} <strong>${escapeHtml(e.time || '')}</strong></span>
          </div>
        </div>

        <div style="display:flex;flex-wrap:wrap;gap:var(--sp-2);align-items:center;">
          <span class="cve-meta-tag">Target: <strong>${escapeHtml(e.target_surface || 'Web Surface')}</strong></span>
          <span class="cve-meta-tag">Origin: ${escapeHtml(locStr + ccStr)}</span>
          <span class="cve-meta-tag">ISP: ${escapeHtml(e.isp || 'Unknown')}</span>
          ${e.asn ? `<span class="cve-meta-tag">${escapeHtml(e.asn)}</span>` : ''}
        </div>

        <div>
          <code class="threat-path-code">${escapeHtml(e.method || 'GET')} ${escapeHtml(e.path || '/')}</code>
        </div>

        <div style="font-family:var(--font-mono);font-size:0.7rem;color:var(--c-text-muted);word-break:break-all;">
          UA: ${escapeHtml(e.user_agent || 'Unknown')}
        </div>
      </article>
    `;
  }

  function renderEvents() {
    const filtered = cachedEvents.filter(matches);
    if (visibleCountEl) {
      visibleCountEl.textContent = `Showing ${filtered.length} of ${cachedEvents.length} blocked threat events`;
    }
    if (filtered.length === 0) {
      eventsListEl.innerHTML = `
        <div class="bento-panel" style="padding: var(--sp-8); text-align: center;">
          <p style="font-family: var(--font-mono); font-size: 0.85rem; color: var(--c-text-muted);">
            ${cachedEvents.length === 0 ? 'No malicious probes detected yet. Real-time guard is active.' : 'No threat events match your current filter or search.'}
          </p>
        </div>
      `;
      return;
    }
    eventsListEl.innerHTML = filtered.map(renderEventCard).join('');
  }

  async function loadMatrix() {
    try {
      const res = await fetch('/api/threats');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      const s = data.stats || {};
      if (kpiBlocked) kpiBlocked.textContent = s.total_blocked ?? 0;
      if (kpiBans) kpiBans.textContent = s.active_bans ?? 0;
      if (kpiVector) kpiVector.textContent = s.top_vector || 'None';
      if (kpiCountry) kpiCountry.textContent = s.top_country || 'None';

      renderBars(vectorsListEl, data.vectors || [], 'No attack vectors recorded yet.');
      renderBars(targetsListEl, data.targets || [], 'No targeted surfaces recorded yet.');
      renderOrigins(data.origins || []);

      cachedEvents = data.events || [];
      renderEvents();
    } catch (err) {
      console.error('Error loading attack matrix:', err);
    }
  }

  function connectThreatStream() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${window.location.host}/api/ws/threats`);

    ws.onopen = () => {
      if (streamStatusEl) {
        streamStatusEl.textContent = 'LIVE STREAM';
        streamStatusEl.className = 'bento-status status-green';
      }
    };

    ws.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data);
        if (parsed.type === 'threat_event' && parsed.event) {
          // Refresh full matrix stats + list cleanly on new live threat
          loadMatrix();
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      if (streamStatusEl) {
        streamStatusEl.textContent = 'POLLING';
        streamStatusEl.className = 'bento-status status-amber';
      }
      setTimeout(connectThreatStream, 5000);
    };
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      filterBtns.forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      activeFilter = btn.dataset.vector || 'all';
      renderEvents();
    });
  });

  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      searchQuery = e.target.value.trim();
      renderEvents();
    });
  }

  loadMatrix();
  connectThreatStream();
  setInterval(loadMatrix, 30000);
});
