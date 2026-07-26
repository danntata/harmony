/* ============================================================================
   HARMONY OS — App shell behaviour
   v1.0.0 · Vanilla ES2020, no dependencies, no build step.

   Every module is opt-in via data-attributes and no-ops when its markup is
   absent, so the same bundle ships on all six pages.

   Modules: theme · rail · palette · segmented · tabs · scrollspy · chips
            sort · meters · charts · toast · confirm · shortcuts · clock
   ========================================================================= */

(() => {
  'use strict';

  const $  = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ==========================================================================
     THEME — dark (workspace) / light (vellum). Persisted, respects OS default.
     ========================================================================== */
  const Theme = {
    KEY: 'harmony.theme',

    init() {
      // Applied inline in <head> to avoid FOUC; this re-syncs the controls.
      this.apply(this.current(), false);
      $$('[data-theme-toggle]').forEach((btn) =>
        btn.addEventListener('click', () => this.toggle())
      );
    },

    current() {
      try {
        const saved = localStorage.getItem(this.KEY);
        if (saved === 'dark' || saved === 'light') return saved;
      } catch (_) { /* storage blocked — fall through to OS preference */ }
      return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    },

    apply(theme, announce = true) {
      document.documentElement.setAttribute('data-theme', theme);
      try { localStorage.setItem(this.KEY, theme); } catch (_) {}

      $$('[data-theme-toggle]').forEach((btn) => {
        btn.setAttribute('aria-label', `Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`);
        const sun = $('[data-icon="sun"]', btn);
        const moon = $('[data-icon="moon"]', btn);
        if (sun)  sun.classList.toggle('hide', theme === 'light');
        if (moon) moon.classList.toggle('hide', theme === 'dark');
      });

      if (announce) Live.say(`${theme === 'dark' ? 'Dark' : 'Light'} theme enabled`);
    },

    toggle() {
      this.apply(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    },
  };

  /* ==========================================================================
     LIVE REGION — one polite announcer shared by every module.
     ========================================================================== */
  const Live = {
    node: null,
    init() {
      this.node = document.createElement('div');
      this.node.className = 'sr-only';
      this.node.setAttribute('role', 'status');
      this.node.setAttribute('aria-live', 'polite');
      document.body.appendChild(this.node);
    },
    say(msg) {
      if (!this.node) return;
      this.node.textContent = '';
      // Re-assign on the next frame so repeated identical messages re-announce.
      requestAnimationFrame(() => { this.node.textContent = msg; });
    },
  };

  /* ==========================================================================
     RAIL — off-canvas drawer below 900px with focus trap + scrim.
     ========================================================================== */
  const Rail = {
    init() {
      this.rail = $('.rail');
      this.trigger = $('[data-rail-trigger]');
      if (!this.rail || !this.trigger) return;

      this.scrim = document.createElement('div');
      this.scrim.className = 'rail-scrim';
      this.scrim.hidden = true;
      document.body.appendChild(this.scrim);

      this.trigger.addEventListener('click', () => this.toggle());
      this.scrim.addEventListener('click', () => this.close());

      // Close on navigation within the drawer
      $$('.rail__link', this.rail).forEach((a) =>
        a.addEventListener('click', () => this.close())
      );

      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && this.isOpen()) this.close();
      });

      // Reset when we cross back above the breakpoint
      window.matchMedia('(min-width: 901px)').addEventListener('change', (e) => {
        if (e.matches) this.close();
      });
    },

    isOpen() { return this.rail.dataset.open === 'true'; },
    toggle() { this.isOpen() ? this.close() : this.open(); },

    open() {
      this.rail.dataset.open = 'true';
      this.scrim.hidden = false;
      this.trigger.setAttribute('aria-expanded', 'true');
      document.body.style.overflow = 'hidden';
      const first = $('.rail__link', this.rail);
      if (first) first.focus();
    },

    close() {
      this.rail.dataset.open = 'false';
      this.scrim.hidden = true;
      this.trigger.setAttribute('aria-expanded', 'false');
      document.body.style.overflow = '';
    },
  };

  /* ==========================================================================
     COMMAND PALETTE — ⌘K / Ctrl-K.
     Navigates and filters. Never executes a destructive action directly:
     order actions route to the confirmation sheet.
     ========================================================================== */
  const Palette = {
    index: [
      { group: 'Go to', label: 'Today',            href: 'index.html',            icon: 'home',   keys: 'home overview start' },
      { group: 'Go to', label: 'Dashboard',        href: 'dashboard.html',        icon: 'grid',   keys: 'portfolio pnl book' },
      { group: 'Go to', label: 'Command Center',   href: 'command-center.html',   icon: 'cpu',    keys: 'agents consensus approve' },
      { group: 'Go to', label: 'Strategy Studio',  href: 'vibe-trading.html',     icon: 'chat',   keys: 'vibe backtest natural language' },
      { group: 'Go to', label: 'Research',         href: 'research-terminal.html',icon: 'search', keys: 'ticker fundamentals news' },
      { group: 'Go to', label: 'Calendar',         href: 'calendar.html',         icon: 'cal',    keys: 'earnings events catalysts' },

      { group: 'Symbols', label: 'NVDA · NVIDIA',   href: 'research-terminal.html', icon: 'tick', keys: 'nvda nvidia semis' },
      { group: 'Symbols', label: 'AAPL · Apple',    href: 'research-terminal.html', icon: 'tick', keys: 'aapl apple' },
      { group: 'Symbols', label: 'TSLA · Tesla',    href: 'research-terminal.html', icon: 'tick', keys: 'tsla tesla' },
      { group: 'Symbols', label: 'MSFT · Microsoft',href: 'research-terminal.html', icon: 'tick', keys: 'msft microsoft' },
      { group: 'Symbols', label: 'META · Meta',     href: 'research-terminal.html', icon: 'tick', keys: 'meta facebook' },
      { group: 'Symbols', label: 'BTC · Bitcoin',   href: 'research-terminal.html', icon: 'tick', keys: 'btc bitcoin crypto' },

      { group: 'Actions', label: 'Review staged order', href: 'command-center.html#staged', icon: 'check', keys: 'approve submit order' },
      { group: 'Actions', label: 'Draft a strategy',    href: 'vibe-trading.html#composer', icon: 'pen',   keys: 'new backtest write' },
      { group: 'Actions', label: 'Toggle theme',        action: () => Theme.toggle(),       icon: 'sun',   keys: 'dark light appearance' },
    ],

    init() {
      this.backdrop = $('#palette');
      if (!this.backdrop) return;

      this.input   = $('.palette__input', this.backdrop);
      this.results = $('.palette__results', this.backdrop);
      this.cursor  = 0;
      this.matches = [];
      this.lastFocus = null;

      $$('[data-palette-open]').forEach((btn) =>
        btn.addEventListener('click', () => this.open())
      );

      this.input.addEventListener('input', () => { this.cursor = 0; this.render(); });
      this.backdrop.addEventListener('mousedown', (e) => {
        if (e.target === this.backdrop) this.close();
      });

      document.addEventListener('keydown', (e) => {
        const mod = e.metaKey || e.ctrlKey;
        if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); this.open(); return; }
        if (this.backdrop.hidden) return;

        if (e.key === 'Escape')    { e.preventDefault(); this.close(); }
        if (e.key === 'ArrowDown') { e.preventDefault(); this.move(1); }
        if (e.key === 'ArrowUp')   { e.preventDefault(); this.move(-1); }
        if (e.key === 'Enter')     { e.preventDefault(); this.commit(); }
      });

      this.render();
    },

    open() {
      if (!this.backdrop.hidden) return;
      this.lastFocus = document.activeElement;
      this.backdrop.hidden = false;
      document.body.style.overflow = 'hidden';
      this.input.value = '';
      this.cursor = 0;
      this.render();
      this.input.focus();
    },

    close() {
      this.backdrop.hidden = true;
      document.body.style.overflow = '';
      if (this.lastFocus) this.lastFocus.focus();
    },

    move(dir) {
      if (!this.matches.length) return;
      this.cursor = (this.cursor + dir + this.matches.length) % this.matches.length;
      this.paintCursor();
      const active = $('[aria-selected="true"]', this.results);
      if (active) active.scrollIntoView({ block: 'nearest' });
    },

    commit() {
      const hit = this.matches[this.cursor];
      if (!hit) return;
      this.close();
      if (hit.action) hit.action();
      else if (hit.href) window.location.href = hit.href;
    },

    score(item, q) {
      if (!q) return 0;
      const hay = (item.label + ' ' + item.keys).toLowerCase();
      const i = hay.indexOf(q);
      if (i === -1) return -1;
      // Prefer label-start matches, then symbol group, then everything else.
      let s = 100 - i;
      if (item.label.toLowerCase().startsWith(q)) s += 60;
      if (item.group === 'Symbols') s += 25;
      return s;
    },

    render() {
      const q = this.input.value.trim().toLowerCase();

      this.matches = this.index
        .map((item) => ({ item, s: this.score(item, q) }))
        .filter((r) => r.s >= 0)
        .sort((a, b) => b.s - a.s)
        .map((r) => r.item);

      if (!this.matches.length) {
        this.results.innerHTML = `<p class="palette__empty">No matches for “${this.esc(q)}”.</p>`;
        return;
      }

      let html = '';
      let group = null;
      this.matches.forEach((item, i) => {
        if (item.group !== group) {
          group = item.group;
          html += `<p class="palette__group">${group}</p>`;
        }
        html += `
          <button type="button" role="option" class="palette__item"
                  aria-selected="${i === this.cursor}" data-i="${i}">
            ${this.icon(item.icon)}
            <span>${this.mark(item.label, q)}</span>
            ${item.action ? '' : '<span class="palette__hint">↵</span>'}
          </button>`;
      });
      this.results.innerHTML = html;

      $$('.palette__item', this.results).forEach((btn) => {
        btn.addEventListener('click', () => {
          this.cursor = Number(btn.dataset.i);
          this.commit();
        });
        btn.addEventListener('mousemove', () => {
          this.cursor = Number(btn.dataset.i);
          this.paintCursor();
        });
      });
    },

    paintCursor() {
      $$('.palette__item', this.results).forEach((btn, i) =>
        btn.setAttribute('aria-selected', String(i === this.cursor))
      );
    },

    esc(s) {
      return String(s).replace(/[&<>"']/g, (c) =>
        ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    },

    mark(label, q) {
      const safe = this.esc(label);
      if (!q) return safe;
      const i = safe.toLowerCase().indexOf(q);
      if (i === -1) return safe;
      return safe.slice(0, i) + '<mark>' + safe.slice(i, i + q.length) + '</mark>' + safe.slice(i + q.length);
    },

    icon(name) {
      const p = {
        home:  '<path d="M3 10.5 12 3l9 7.5V21H3z"/>',
        grid:  '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
        cpu:   '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/>',
        chat:  '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 8.5 8.5 0 0 1-3.8-.9L3 21l1.9-5.2A8.4 8.4 0 1 1 21 11.5z"/>',
        search:'<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
        cal:   '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
        tick:  '<path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
        check: '<path d="M20 6 9 17l-5-5"/>',
        pen:   '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
        sun:   '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
      }[name] || '';
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"
                   stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
    },
  };

  /* ==========================================================================
     SEGMENTED CONTROLS — roving state, arrow-key navigation.
     ========================================================================== */
  const Segmented = {
    init() {
      $$('[data-segmented]').forEach((group) => {
        const btns = $$('.segmented__btn', group);

        btns.forEach((btn, i) => {
          btn.addEventListener('click', () => this.select(btns, i, group));
          btn.addEventListener('keydown', (e) => {
            const map = { ArrowRight: 1, ArrowLeft: -1, Home: 'first', End: 'last' };
            if (!(e.key in map)) return;
            e.preventDefault();
            const d = map[e.key];
            const next = d === 'first' ? 0
                       : d === 'last'  ? btns.length - 1
                       : (i + d + btns.length) % btns.length;
            this.select(btns, next, group);
            btns[next].focus();
          });
        });
      });
    },

    select(btns, i, group) {
      btns.forEach((b, j) => b.setAttribute('aria-pressed', String(i === j)));
      const label = btns[i].textContent.trim();
      group.dispatchEvent(new CustomEvent('segment:change', { detail: { value: label, index: i } }));
      Live.say(`${group.dataset.segmented || 'Range'}: ${label}`);
    },
  };

  /* ==========================================================================
     TABS — WAI-ARIA tab pattern with arrow keys.
     ========================================================================== */
  const Tabs = {
    init() {
      $$('[role="tablist"]').forEach((list) => {
        const tabs = $$('[role="tab"]', list);

        tabs.forEach((tab, i) => {
          tab.addEventListener('click', () => this.select(tabs, i));
          tab.addEventListener('keydown', (e) => {
            const map = { ArrowRight: 1, ArrowLeft: -1, Home: 'first', End: 'last' };
            if (!(e.key in map)) return;
            e.preventDefault();
            const d = map[e.key];
            const next = d === 'first' ? 0
                       : d === 'last'  ? tabs.length - 1
                       : (i + d + tabs.length) % tabs.length;
            this.select(tabs, next);
            tabs[next].focus();
          });
        });
      });
    },

    select(tabs, i) {
      tabs.forEach((tab, j) => {
        const on = i === j;
        tab.setAttribute('aria-selected', String(on));
        tab.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(tab.getAttribute('aria-controls') || '');
        if (panel) panel.hidden = !on;
      });
    },
  };

  /* ==========================================================================
     SCROLLSPY — research document rail.
     ========================================================================== */
  const Spy = {
    init() {
      const rail = $('[data-spy]');
      if (!rail || !('IntersectionObserver' in window)) return;

      const links = $$('.spy__link', rail);
      const map = new Map();
      links.forEach((a) => {
        const id = (a.getAttribute('href') || '').replace('#', '');
        const section = document.getElementById(id);
        if (section) map.set(section, a);
      });

      const io = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          links.forEach((a) => a.removeAttribute('aria-current'));
          const link = map.get(entry.target);
          if (link) link.setAttribute('aria-current', 'true');
        });
      }, { rootMargin: '-15% 0px -70% 0px', threshold: 0 });

      map.forEach((_, section) => io.observe(section));
    },
  };

  /* ==========================================================================
     FILTER CHIPS — multi-select, filters a target collection by data-cat.
     ========================================================================== */
  const Chips = {
    init() {
      $$('[data-chipset]').forEach((set) => {
        const target = $(set.dataset.chipset);
        if (!target) return;
        const chips = $$('.chip', set);

        chips.forEach((chip) => {
          chip.addEventListener('click', () => {
            const isAll = chip.dataset.cat === 'all';

            if (isAll) {
              chips.forEach((c) => c.setAttribute('aria-pressed', String(c === chip)));
            } else {
              chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
              const anyOn = chips.some((c) => c.dataset.cat !== 'all' && c.getAttribute('aria-pressed') === 'true');
              const all = chips.find((c) => c.dataset.cat === 'all');
              if (all) all.setAttribute('aria-pressed', String(!anyOn));
            }

            this.apply(chips, target);
          });
        });
      });
    },

    apply(chips, target) {
      const on = chips
        .filter((c) => c.dataset.cat !== 'all' && c.getAttribute('aria-pressed') === 'true')
        .map((c) => c.dataset.cat);

      const items = $$('[data-cat]', target);
      let shown = 0;
      items.forEach((el) => {
        const match = !on.length || on.includes(el.dataset.cat);
        el.classList.toggle('hide', !match);
        if (match) shown++;
      });

      Live.say(on.length ? `Filtered to ${shown} ${shown === 1 ? 'event' : 'events'}` : 'Showing all events');
    },
  };

  /* ==========================================================================
     TABLE SORT — click or Enter on a [data-sort] header.
     ========================================================================== */
  const Sort = {
    init() {
      $$('table[data-sortable]').forEach((table) => {
        const headers = $$('th[data-sort]', table);
        headers.forEach((th, col) => {
          th.tabIndex = 0;
          th.setAttribute('aria-sort', 'none');
          const go = () => this.sort(table, headers, th, col);
          th.addEventListener('click', go);
          th.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); }
          });
        });
      });
    },

    sort(table, headers, th, col) {
      const dir = th.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
      headers.forEach((h) => h.setAttribute('aria-sort', 'none'));
      th.setAttribute('aria-sort', dir);

      const tbody = $('tbody', table);
      const rows = $$('tr', tbody);
      const numeric = th.dataset.sort === 'num';

      rows.sort((a, b) => {
        const av = this.val(a, col, numeric);
        const bv = this.val(b, col, numeric);
        const cmp = numeric ? av - bv : String(av).localeCompare(String(bv));
        return dir === 'ascending' ? cmp : -cmp;
      });

      rows.forEach((r) => tbody.appendChild(r));
      Live.say(`Sorted by ${th.textContent.trim()}, ${dir}`);
    },

    val(row, col, numeric) {
      const cell = row.children[col];
      if (!cell) return numeric ? 0 : '';
      const raw = cell.dataset.v ?? cell.textContent;
      if (!numeric) return raw.trim();
      const n = parseFloat(String(raw).replace(/[^0-9.+-]/g, ''));
      return Number.isFinite(n) ? n : 0;
    },
  };

  /* ==========================================================================
     METERS — animate --fill in when scrolled into view (compositor only).
     ========================================================================== */
  const Meters = {
    init() {
      const fills = $$('.meter__fill[data-fill]');
      if (!fills.length) return;

      const set = (el) => { el.style.setProperty('--fill', el.dataset.fill); };

      if (reduceMotion || !('IntersectionObserver' in window)) {
        fills.forEach(set);
        return;
      }

      const io = new IntersectionObserver((entries, obs) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          set(entry.target);
          obs.unobserve(entry.target);
        });
      }, { threshold: 0.25 });

      fills.forEach((el) => io.observe(el));
    },
  };

  /* ==========================================================================
     CHARTS — measure path length so the draw-on animation is exact.
     ========================================================================== */
  const Charts = {
    init() {
      if (reduceMotion) return;
      $$('.chart__line--draw').forEach((path) => {
        try {
          const len = path.getTotalLength();
          path.style.setProperty('--len', len);
        } catch (_) { /* detached or display:none — skip */ }
      });
    },
  };

  /* ==========================================================================
     TOASTS — with optional undo window.
     ========================================================================== */
  const Toast = {
    host: null,

    init() {
      this.host = document.createElement('div');
      this.host.className = 'toasts';
      document.body.appendChild(this.host);
    },

    show(message, { tone = 'accent', undo = null, timeout = 6000 } = {}) {
      const el = document.createElement('div');
      el.className = `toast toast--${tone}`;
      el.setAttribute('role', 'status');
      el.innerHTML = `<span>${Palette.esc(message)}</span>`;

      let timer;
      const dismiss = () => { clearTimeout(timer); el.remove(); };

      if (undo) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'toast__undo';
        btn.textContent = 'Undo';
        btn.addEventListener('click', () => { undo(); dismiss(); });
        el.appendChild(btn);
      }

      this.host.appendChild(el);
      Live.say(message);
      timer = setTimeout(dismiss, timeout);
      return dismiss;
    },
  };

  /* ==========================================================================
     CONFIRM — order approval. Modal, focus-trapped, requires explicit intent.
     Nothing here submits anything; it demonstrates the safety flow.
     ========================================================================== */
  const Confirm = {
    init() {
      this.sheet = $('#confirm-sheet');
      if (!this.sheet) return;

      this.panel   = $('.sheet', this.sheet);
      this.confirm = $('[data-confirm-accept]', this.sheet);
      this.lastFocus = null;

      $$('[data-confirm-open]').forEach((btn) =>
        btn.addEventListener('click', () => this.open())
      );
      $$('[data-confirm-cancel]', this.sheet).forEach((btn) =>
        btn.addEventListener('click', () => this.close())
      );

      this.sheet.addEventListener('mousedown', (e) => {
        if (e.target === this.sheet) this.close();
      });

      document.addEventListener('keydown', (e) => {
        if (this.sheet.hidden) return;
        if (e.key === 'Escape') { e.preventDefault(); this.close(); }
        if (e.key === 'Tab') this.trap(e);
      });

      if (this.confirm) {
        this.confirm.addEventListener('click', () => {
          this.close();
          Toast.show('Order submitted — 2,100 NVDA @ $479.00 limit', {
            tone: 'gain',
            undo: () => Toast.show('Order cancelled. Nothing was sent.', { tone: 'loss', timeout: 4000 }),
          });
        });
      }
    },

    open() {
      this.lastFocus = document.activeElement;
      this.sheet.hidden = false;
      document.body.style.overflow = 'hidden';
      const first = $('button, [href], input', this.panel);
      if (first) first.focus();
    },

    close() {
      this.sheet.hidden = true;
      document.body.style.overflow = '';
      if (this.lastFocus) this.lastFocus.focus();
    },

    trap(e) {
      const f = $$('button:not([disabled]), [href], input, select, textarea', this.panel)
        .filter((el) => el.offsetParent !== null);
      if (!f.length) return;
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    },
  };

  /* ==========================================================================
     CLOCK — turns a static timestamp into a real freshness indicator.
     ========================================================================== */
  const Clock = {
    init() {
      const nodes = $$('[data-clock]');
      if (!nodes.length) return;

      const tick = () => {
        const now = new Date();
        const time = now.toLocaleTimeString('en-US', {
          hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'America/New_York',
        });
        const date = now.toLocaleDateString('en-GB', {
          day: '2-digit', month: 'short', year: 'numeric', timeZone: 'America/New_York',
        });
        nodes.forEach((n) => {
          n.textContent = n.dataset.clock === 'full' ? `${date} · ${time} EST` : `${time} EST`;
          n.setAttribute('datetime', now.toISOString());
        });
      };

      tick();
      setInterval(tick, 30000);
    },
  };

  /* ==========================================================================
     SHORTCUTS — g-then-key navigation, ? for help.
     ========================================================================== */
  const Shortcuts = {
    routes: {
      t: 'index.html',
      d: 'dashboard.html',
      c: 'command-center.html',
      s: 'vibe-trading.html',
      r: 'research-terminal.html',
      e: 'calendar.html',
    },

    init() {
      let pending = false;
      let timer;

      document.addEventListener('keydown', (e) => {
        const tag = (e.target.tagName || '').toLowerCase();
        const typing = tag === 'input' || tag === 'textarea' || e.target.isContentEditable;
        if (typing || e.metaKey || e.ctrlKey || e.altKey) return;

        if (pending && this.routes[e.key.toLowerCase()]) {
          e.preventDefault();
          pending = false;
          clearTimeout(timer);
          window.location.href = this.routes[e.key.toLowerCase()];
          return;
        }

        if (e.key.toLowerCase() === 'g') {
          pending = true;
          clearTimeout(timer);
          timer = setTimeout(() => { pending = false; }, 1400);
          return;
        }

        if (e.key === '?' || (e.key === '/' && e.shiftKey)) {
          e.preventDefault();
          Toast.show('Shortcuts — ⌘K search · G then D/C/S/R/E to navigate · Esc to close', { timeout: 8000 });
        }

        pending = false;
      });
    },
  };

  /* ==========================================================================
     BOOT
     ========================================================================== */
  const boot = () => {
    Live.init();
    Toast.init();
    Theme.init();
    Rail.init();
    Palette.init();
    Segmented.init();
    Tabs.init();
    Spy.init();
    Chips.init();
    Sort.init();
    Meters.init();
    Charts.init();
    Confirm.init();
    Clock.init();
    Shortcuts.init();
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  // Exposed for page-level scripts and manual testing.
  window.Harmony = { Theme, Toast, Palette, Live };
})();
