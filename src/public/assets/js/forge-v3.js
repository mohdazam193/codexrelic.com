/* ============================================================
   codexrelic.com — ForgeUI v3 Motion & Interaction Layer
   Zero dependencies · Reduced-motion aware
   ============================================================ */

(function () {
  const stored = localStorage.getItem('cr-theme-v11');
  document.documentElement.setAttribute('data-theme', stored || 'dark');
})();

document.addEventListener('DOMContentLoaded', () => {
  const root = document.documentElement;
  const toggle = document.getElementById('fg-theme-toggle');

  function getTheme() {
    return root.getAttribute('data-theme') || 'dark';
  }

  function sunIcon() {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>`;
  }

  function moonIcon() {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;
  }

  function applyTheme(theme) {
    root.setAttribute('data-theme', theme);
    localStorage.setItem('cr-theme-v11', theme);
    if (toggle) {
      const label = toggle.querySelector('.toggle-label');
      const icon = toggle.querySelector('.toggle-icon');
      if (label) label.textContent = theme === 'dark' ? 'Light' : 'Dark';
      if (icon) icon.innerHTML = theme === 'dark' ? sunIcon() : moonIcon();
    }
    document.querySelectorAll('img.brand-logo').forEach(img => {
      const src = img.getAttribute('src');
      if (src && !src.endsWith('.svg')) {
        const baseDir = src.substring(0, src.lastIndexOf('/') + 1);
        img.setAttribute('src', baseDir + (theme === 'dark' ? 'logo-dark.png' : 'logo-light.png'));
      }
    });
  }

  if (toggle) {
    toggle.addEventListener('click', () => {
      applyTheme(getTheme() === 'dark' ? 'light' : 'dark');
    });
    applyTheme(getTheme());
  } else {
    applyTheme(getTheme());
  }

  /* Mobile Drawer */
  const drawerBtn = document.getElementById('fg-drawer-toggle');
  const backdrop = document.getElementById('fg-backdrop');
  const sidebar = document.querySelector('.fg-sidebar');

  function setDrawer(open) {
    if (!sidebar) return;
    sidebar.classList.toggle('drawer-open', open);
    if (backdrop) backdrop.classList.toggle('open', open);
    if (drawerBtn) drawerBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    document.body.style.overflow = open ? 'hidden' : '';
  }

  if (drawerBtn) drawerBtn.addEventListener('click', () => setDrawer(!sidebar.classList.contains('drawer-open')));
  if (backdrop) backdrop.addEventListener('click', () => setDrawer(false));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && sidebar && sidebar.classList.contains('drawer-open')) setDrawer(false);
  });

  /* Spotlight Card Pointer Tracking (ForgeUI effect) */
  document.querySelectorAll('.fg-card').forEach(card => {
    card.addEventListener('pointermove', (e) => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--mx', `${e.clientX - rect.left}px`);
      card.style.setProperty('--my', `${e.clientY - rect.top}px`);
    });
  });

  /* Animated Tabs Sliding Indicator + Live Filter/Search */
  const tabsWrap = document.querySelector('.fg-tabs');
  const indicator = document.querySelector('.fg-tab-indicator');
  const tabs = Array.from(document.querySelectorAll('.fg-tab'));
  const cards = Array.from(document.querySelectorAll('[data-fg-cat]'));
  const searchInput = document.getElementById('fg-search');
  const countEl = document.getElementById('fg-visible-count');
  let activeCat = 'all';

  function moveIndicator(tab) {
    if (!indicator || !tab || !tabsWrap) return;
    const parentRect = tabsWrap.getBoundingClientRect();
    const tabRect = tab.getBoundingClientRect();
    indicator.style.width = `${tabRect.width}px`;
    indicator.style.transform = `translateX(${tabRect.left - parentRect.left - 4}px)`;
  }

  function applyFilters() {
    if (cards.length === 0) return;
    const q = (searchInput ? searchInput.value : '').trim().toLowerCase();
    let shown = 0;
    cards.forEach(card => {
      const cat = card.dataset.fgCat || '';
      const text = (card.dataset.fgText || card.textContent || '').toLowerCase();
      const visible = (activeCat === 'all' || cat === activeCat) && (!q || text.includes(q));
      card.style.display = visible ? '' : 'none';
      if (visible) shown++;
    });
    if (countEl) countEl.textContent = `${shown} module${shown === 1 ? '' : 's'}`;
  }

  if (tabs.length > 0 && indicator) {
    const initial = tabs.find(t => t.classList.contains('active')) || tabs[0];
    requestAnimationFrame(() => moveIndicator(initial));
    window.addEventListener('resize', () => {
      const cur = tabs.find(t => t.classList.contains('active'));
      if (cur) moveIndicator(cur);
    });
    tabs.forEach(tab => {
      tab.addEventListener('click', () => {
        tabs.forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        activeCat = tab.dataset.fgFilter || 'all';
        moveIndicator(tab);
        applyFilters();
      });
    });
  }

  if (searchInput) searchInput.addEventListener('input', applyFilters);
});
