/* ============================================================
   codexrelic.com — Core JavaScript
   ============================================================ */

/* ── Theme: init before paint to prevent flash ── */
(function () {
  const isV2 = document.documentElement.getAttribute('data-ui') === 'v2';
  if (isV2) {
    const stored = localStorage.getItem('cr-theme-v7');
    document.documentElement.setAttribute('data-theme', stored || 'dark');
  } else {
    const stored = localStorage.getItem('cr-theme');
    const preferred = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', stored || preferred);
  }
})();

/* ── Main Init ── */
document.addEventListener('DOMContentLoaded', () => {

  /* Theme Toggle */
  const toggle = document.getElementById('theme-toggle');
  const root   = document.documentElement;

  function getTheme() {
    return root.getAttribute('data-theme') || 'dark';
  }

  function setTheme(theme) {
    const isV2 = root.getAttribute('data-ui') === 'v2';
    root.setAttribute('data-theme', theme);
    localStorage.setItem(isV2 ? 'cr-theme-v7' : 'cr-theme', theme);
    if (toggle) {
      const label = toggle.querySelector('.toggle-label');
      const icon  = toggle.querySelector('.toggle-icon');
      if (label) {
        label.textContent = isV2
          ? (theme === 'dark' ? 'Light' : 'Dark')
          : (theme === 'dark' ? 'Light mode' : 'Dark mode');
      }
      if (icon)  icon.innerHTML    = theme === 'dark' ? sunIcon() : moonIcon();
    }
    // Swap brand logo source dynamically (skip custom SVG marks)
    document.querySelectorAll('.sidebar-brand img, img.brand-logo').forEach(img => {
      const src = img.getAttribute('src');
      if (src && !src.endsWith('.svg')) {
        const baseDir = src.substring(0, src.lastIndexOf('/') + 1);
        img.setAttribute('src', baseDir + (theme === 'dark' ? 'logo-dark.png' : 'logo-light.png'));
      }
    });
  }

  if (toggle) {
    toggle.addEventListener('click', () => {
      setTheme(getTheme() === 'dark' ? 'light' : 'dark');
    });
    // Sync label on load
    setTheme(getTheme());
  }



  /* Mobile Drawer (cr-v2 / Tilda Principles layout) */
  const crMenuBtn = document.getElementById('cr-menu-btn');
  const crMobileDrawer = document.getElementById('cr-mobile-drawer');
  if (crMenuBtn && crMobileDrawer) {
    crMenuBtn.addEventListener('click', () => {
      const open = crMobileDrawer.classList.toggle('open');
      crMenuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  /* Top-Nav Mobile Menu (Midnight Glass) */
  const mgMenuBtn = document.getElementById('mg-menu-btn');
  const mgMobileMenu = document.getElementById('mg-mobile-menu');
  if (mgMenuBtn && mgMobileMenu) {
    mgMenuBtn.addEventListener('click', () => {
      const open = mgMobileMenu.classList.toggle('open');
      mgMenuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  /* Mobile Slide-Out Drawer (UI/UX 2.0) */
  const drawerBtn = document.getElementById('ops-drawer-toggle');
  const drawerBackdrop = document.getElementById('ops-drawer-backdrop');
  const sidebarEl = document.querySelector('.sidebar, .nat-sidebar, .ov-sidebar');

  function setDrawerOpen(open) {
    if (!sidebarEl) return;
    sidebarEl.classList.toggle('drawer-open', open);
    if (drawerBackdrop) drawerBackdrop.classList.toggle('open', open);
    if (drawerBtn) drawerBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    document.body.style.overflow = open ? 'hidden' : '';
  }

  if (drawerBtn && sidebarEl) {
    drawerBtn.addEventListener('click', () => {
      setDrawerOpen(!sidebarEl.classList.contains('drawer-open'));
    });
  }
  if (drawerBackdrop) {
    drawerBackdrop.addEventListener('click', () => setDrawerOpen(false));
  }
  if (sidebarEl) {
    sidebarEl.querySelectorAll('.nav-link').forEach(link => {
      link.addEventListener('click', () => {
        if (window.innerWidth <= 960) setDrawerOpen(false);
      });
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && sidebarEl && sidebarEl.classList.contains('drawer-open')) {
      setDrawerOpen(false);
    }
  });

  /* Live UTC Clock (UI/UX 2.0) */
  const utcClockEls = document.querySelectorAll('[data-utc-clock]');
  if (utcClockEls.length > 0) {
    const tickClock = () => {
      const now = new Date();
      const pad = (n) => String(n).padStart(2, '0');
      const formatted = `${pad(now.getUTCHours())}:${pad(now.getUTCMinutes())}:${pad(now.getUTCSeconds())} UTC`;
      utcClockEls.forEach(el => { el.textContent = formatted; });
    };
    tickClock();
    setInterval(tickClock, 1000);
  }

  /* Active Nav Link */
  const fullPath = window.location.pathname;
  const path = fullPath.split('/').pop() || 'index.html';
  document.querySelectorAll('.nav-link, .mobile-nav-item').forEach(link => {
    const rawHref = link.getAttribute('href') || '';
    const href = rawHref.split('/').pop();
    if (href === path || (path === '' && (href === 'index.html' || href === '')) || (fullPath.includes('/projects/') && href === 'projects.html') || (fullPath.includes('/blog/') && href === 'blog.html')) {
      link.classList.add('active');
    }
  });

  /* Scroll Reveal */
  const observer = new IntersectionObserver((entries) => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        e.target.classList.add('visible');
        observer.unobserve(e.target);
      }
    });
  }, { threshold: 0.08, rootMargin: '0px 0px -40px 0px' });

  document.querySelectorAll('.reveal').forEach(el => observer.observe(el));

  /* Blog / Events category filter */
  const filterBtns  = document.querySelectorAll('.filter-btn');
  const filterItems = document.querySelectorAll('[data-category]');

  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      const filter = btn.dataset.filter;
      filterBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      filterItems.forEach(item => {
        item.style.display =
          (filter === 'all' || item.dataset.category === filter) ? '' : 'none';
      });
    });
  });

  /* Role rotator (hero page) */
  const roles = document.querySelectorAll('.hero-role');
  if (roles.length > 1) {
    let idx = 0;
    setInterval(() => {
      roles[idx].classList.remove('active');
      idx = (idx + 1) % roles.length;
      roles[idx].classList.add('active');
    }, 2600);
  }

  /* CVE Security News Ticker */
  fetch('/api/cve-news')
    .then(response => response.json())
    .then(data => {
      if (data && data.length > 0) {
        const tickerContainer = document.createElement('div');
        tickerContainer.className = 'cve-ticker';
        
        const label = document.createElement('a');
        label.href = window.location.pathname.includes('/projects/') ? '../cve.html' : 'cve.html';
        label.className = 'cve-ticker-label';
        label.title = 'Open High Priority CVE';
        label.innerHTML = '<span class="pulse-dot"></span> HIGH PRIORITY CVE';
        tickerContainer.appendChild(label);

        const contentWrap = document.createElement('div');
        contentWrap.className = 'cve-ticker-wrap';

        const content = document.createElement('div');
        content.className = 'cve-ticker-content';

        data.forEach(item => {
          const alertLink = document.createElement('a');
          alertLink.href = /^https?:\/\//i.test(item.link || '') ? item.link : label.href;
          alertLink.target = /^https?:\/\//i.test(item.link || '') ? '_blank' : '_self';
          alertLink.rel = 'noopener noreferrer';
          alertLink.className = 'cve-ticker-item';

          const iconSpan = document.createElement('span');
          iconSpan.className = 'cve-ticker-icon';
          iconSpan.textContent = item.actively_exploited ? '🚨' : '⚠️';

          const titleSpan = document.createElement('span');
          titleSpan.className = 'cve-ticker-title';
          titleSpan.textContent = item.title || '';

          alertLink.appendChild(iconSpan);
          alertLink.appendChild(document.createTextNode(' '));
          alertLink.appendChild(titleSpan);
          content.appendChild(alertLink);
        });

        // Clone for infinite scroll effect
        contentWrap.appendChild(content);
        const clone = content.cloneNode(true);
        contentWrap.appendChild(clone);

        tickerContainer.appendChild(contentWrap);
        
        // Append to layout or body
        const mainEl = document.querySelector('.main') || document.body;
        mainEl.appendChild(tickerContainer);
      }
    })
    .catch(err => console.error('Error loading CVE news:', err));

  /* Live VM Stats WebSocket */
  const vmWidget = document.getElementById('vm-stats-widget');
  if (vmWidget) {
    const wsProto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${wsProto}//${window.location.host}/api/ws/stats`;
    let ws = new WebSocket(wsUrl);

    const statusEl = document.getElementById('vm-connection-status');
    const cpuContainer = document.getElementById('vm-cpu-container');
    const memBar = document.getElementById('vm-mem-bar');
    const memText = document.getElementById('vm-mem-text');
    const swpBar = document.getElementById('vm-swp-bar');
    const swpText = document.getElementById('vm-swp-text');
    const tasksText = document.getElementById('vm-tasks-text');
    const loadText = document.getElementById('vm-load-text');
    const uptimeText = document.getElementById('vm-uptime-text');

    // Helper to convert bytes to GB/MB
    function formatBytes(bytes) {
      if (bytes === 0) return '0K';
      const k = 1024;
      const sizes = ['B', 'K', 'M', 'G', 'T'];
      const i = Math.floor(Math.log(bytes) / Math.log(k));
      return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + sizes[i];
    }

    ws.onopen = () => {
      if (statusEl) {
        statusEl.textContent = 'LIVE WS';
        statusEl.className = document.body.classList.contains('ops-v2') ? 'ed-ws-state' : 'bento-status status-green';
      }
      const dot = document.getElementById('ed-status-dot');
      if (dot) dot.classList.remove('is-off');
    };

    ws.onclose = () => {
      if (statusEl) {
        statusEl.textContent = 'STANDBY';
        statusEl.className = document.body.classList.contains('ops-v2') ? 'ed-ws-state' : 'bento-status status-red';
      }
      const dot = document.getElementById('ed-status-dot');
      if (dot) dot.classList.add('is-off');
    };

    ws.onmessage = (event) => {
      try {
        const stats = JSON.parse(event.data);

        // Update CPU bars dynamically based on cores
        if (cpuContainer.children.length !== stats.cpu.length) {
          cpuContainer.innerHTML = ''; // clear
          stats.cpu.forEach((_, i) => {
            const row = document.createElement('div');
            row.className = 'vm-stat-row';
            row.innerHTML = `
              <span class="vm-stat-label">CPU${i}[</span>
              <div class="vm-bar-track">
                <div id="vm-cpu-bar-${i}" class="vm-bar-fill" style="width:0%; background:var(--c-green)"></div>
              </div>
              <span id="vm-cpu-text-${i}" class="vm-stat-value">0.0%]</span>
            `;
            cpuContainer.appendChild(row);
          });
        }

        // Update CPU values
        stats.cpu.forEach((perc, i) => {
          const bar = document.getElementById(`vm-cpu-bar-${i}`);
          const txt = document.getElementById(`vm-cpu-text-${i}`);
          if (bar) bar.style.width = `${perc}%`;
          if (txt) txt.textContent = `${perc.toFixed(1)}%]`;
        });

        // Update Mem
        memBar.style.width = `${stats.memory.percent}%`;
        memText.textContent = `${formatBytes(stats.memory.used)}/${formatBytes(stats.memory.total)}]`;

        // Update Swap
        swpBar.style.width = `${stats.swap.percent}%`;
        swpText.textContent = `${formatBytes(stats.swap.used)}/${formatBytes(stats.swap.total)}]`;

        // Update Text
        tasksText.textContent = `${stats.tasks.total}, ${stats.tasks.running} running`;
        loadText.textContent = `${stats.load[0].toFixed(2)} ${stats.load[1].toFixed(2)} ${stats.load[2].toFixed(2)}`;
        uptimeText.textContent = stats.uptime;
      } catch (e) {
        console.error('Error parsing VM stats:', e);
      }
    };
  }

  if (!window.location.pathname.startsWith('/admin')) {
    try {
      let sid = sessionStorage.getItem('cr-sid');
      if (!sid) {
        sid = (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
        sessionStorage.setItem('cr-sid', sid);
      }

      const navConn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
      const connInfo = navConn ? `${navConn.effectiveType || ''} ${navConn.downlink ? navConn.downlink + 'Mbps' : ''}`.trim() : '';

      const payload = JSON.stringify({
        p: window.location.pathname + window.location.search,
        t: document.title || '',
        r: document.referrer || 'Direct',
        s: sid,
        ua: navigator.userAgent || '',
        pl: (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '',
        l: (navigator.languages && navigator.languages.length ? navigator.languages.join(', ') : navigator.language) || '',
        tz: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        sc: `${window.screen.width}x${window.screen.height}`,
        vp: `${window.innerWidth}x${window.innerHeight}`,
        c: navigator.hardwareConcurrency || null,
        m: navigator.deviceMemory || null,
        n: connInfo,
        tc: (navigator.maxTouchPoints || 0) > 0,
        dpr: window.devicePixelRatio || null,
        th: document.documentElement.getAttribute('data-theme') || '',
      });

      if (navigator.sendBeacon) {
        navigator.sendBeacon('/api/m', new Blob([payload], { type: 'application/json' }));
      } else {
        fetch('/api/m', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: payload,
          keepalive: true,
        }).catch(() => {});
      }
    } catch (_) {}
  }

});

/* ── SVG helpers ── */
function sunIcon() {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/>
    <line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/>
    <line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/>
    <line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/>
    <line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>
  </svg>`;
}

function moonIcon() {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>
  </svg>`;
}
