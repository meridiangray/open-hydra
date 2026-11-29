/* taskbar.js - Settings > Bar: Desktop (key hydra-bar, B113; hydra-docs plans/designs/bottom-bar.html, variant B). A taskbar at the foot of the
   window in place of the left menu: the start button opens the launcher (the menu in two columns, a search over the menu and the pages,
   a pin on each entry), pinned pages and the pages opened in this tab as buttons, and the tray (Actions while an entity is carried, +,
   Waiting, Chat, the theme, Settings). windowbar.js mounts it (HydraTaskbar.mount) in the place of its own bar.
   It keeps no menu of its own: the entries come from the rail's nav table as the page draws it (menutop.js hydraNavEntries); the tray only
   opens what the mini rail already has: HydraNotify's Waiting panel, HydraAct's chat and action items, HydraMini's panel placement. */
window.HydraTaskbar = (() => {
    const ICON = {
        'search': '<path d="M3 10a7 7 0 1 0 14 0a7 7 0 1 0 -14 0" /> <path d="M21 21l-6 -6" />',
        'pin': '<path d="M15 4.5l-4 4l-4 1.5l-1.5 1.5l7 7l1.5 -1.5l1.5 -4l4 -4" /> <path d="M9 15l-4.5 4.5" /> <path d="M14.5 4l5.5 5.5" />',
        'pinned': '<path d="M9 4v6l-2 4v2h10v-2l-2 -4v-6" /> <path d="M12 16l0 5" /> <path d="M8 4l8 0" />',
        'bolt': '<path d="M13 3l0 7l6 0l-8 11l0 -7l-6 0l8 -11" />',
        'plus': '<path d="M12 5l0 14" /> <path d="M5 12l14 0" />',
        'clipboard-list': '<path d="M9 5h-2a2 2 0 0 0 -2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-12a2 2 0 0 0 -2 -2h-2" /> <path d="M9 5a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2a2 2 0 0 1 -2 2h-2a2 2 0 0 1 -2 -2" /> <path d="M9 12l.01 0" /> <path d="M13 12l2 0" /> <path d="M9 16l.01 0" /> <path d="M13 16l2 0" />',
        'bell': '<path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6" /> <path d="M9 17v1a3 3 0 0 0 6 0v-1" />',
        'message-circle': '<path d="M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1" />',
        'chevron-left': '<path d="M15 6l-6 6l6 6" />',
        'chevron-right': '<path d="M9 6l6 6l-6 6" />',
        'file-text': '<path d="M14 3v4a1 1 0 0 0 1 1h4" /> <path d="M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2" /> <path d="M9 9l1 0" /> <path d="M9 13l6 0" /> <path d="M9 17l6 0" />'
    };
    const svg = (n, s = 20) => `<svg class="ic" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[n] || ''}</svg>`;
    const mk = (tag, attrs = {}, html) => {
        const x = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
        if (html != null) x.innerHTML = html;
        return x;
    };
    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
    const pref = (k, fb) => { try { const v = hydraPrefs.get(k); return v == null ? fb : v; } catch { return fb; } };
    const setPref = (k, v) => { try { hydraPrefs.set(k, v); } catch {} };
    const here = () => location.pathname + location.search;
    const entries = () => (window.hydraNavEntries ? hydraNavEntries() : []);
    const byPath = e => { const m = {}; for (const x of e) if (x.href) m[x.href.split('?')[0]] = x; return m; };
    const FILE = svg('file-text', 18).replace(/^<svg[^>]*>|<\/svg>$/g, '');

    let bar = null, tray = null, start = null, launcher = null, hl = 0, query = '', found = [], seq = 0, timer = 0, actBtn = null, chatBtn = null, bellBtn = null, workBtn = null, plusBtn = null, swBtn = null;

    /* the pinned pages: the paths of menu entries, kept per reader (hydra-pins); none chosen yet: the first charts */
    const DEFAULT_PINS = ['/collections', '/timeline', '/atlas'];
    const pins = () => {
        let v = null;
        try { v = JSON.parse(pref('hydra-pins', 'null')); } catch {}
        const have = new Set(entries().filter(x => x.href).map(x => x.href));
        return (Array.isArray(v) ? v : DEFAULT_PINS).filter(h => typeof h === 'string' && have.has(h));
    };
    const setPins = list => { setPref('hydra-pins', JSON.stringify(list)); drawMid(); if (launcher) drawLauncher(); };
    const togglePin = href => { const p = pins(), i = p.indexOf(href); if (i < 0) p.push(href); else p.splice(i, 1); setPins(p); };

    /* the pages opened in this tab: first visit order, the last six; the current one is marked */
    const KEEP = 6;
    function visited() {
        let v = [];
        try { v = JSON.parse(sessionStorage.getItem('hydra-visited') || '[]'); } catch {}
        v = Array.isArray(v) ? v.filter(x => x && typeof x.u === 'string') : [];
        const u = here(), t = (document.title || '').split(' · ')[0] || u;
        const at = v.findIndex(x => x.u === u);
        if (at >= 0) v[at].t = t; else v.push({u, t});
        while (v.length > KEEP) v.shift();
        try { sessionStorage.setItem('hydra-visited', JSON.stringify(v)); } catch {}
        return v;
    }
    let seen = [];

    /* ---- the taskbar ---- */
    const brand = () => {
        const h = document.getElementById('site'), a = h && h.querySelector('a.brand');
        const mark = a && (a.querySelector('img.logo')?.cloneNode(true) || a.querySelector('.logo.emblem')?.cloneNode(true));
        if (mark) mark.removeAttribute('class');
        return {mark, name: (a && a.querySelector('.bt b')?.textContent) || 'Archive', href: a ? a.getAttribute('href') : '/'};
    };
    const tool = sel => { const x = document.querySelector('#site ' + sel); return x ? x.cloneNode(true) : null; };

    function drawStart() {
        const b = brand();
        start.replaceChildren();
        const mk1 = mk('span', {class: 'tb-mark', 'aria-hidden': 'true'});
        if (b.mark) mk1.append(b.mark);
        start.append(mk1, mk('span', {class: 'tb-name'}, esc(b.name)));
        start.setAttribute('aria-label', 'Menu');
    }
    const pageBtn = (x, cls) => {
        const a = mk('a', {class: cls, href: x.href || x.u, 'aria-label': x.title || x.t, title: x.title || x.t}, (x.svg || `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${FILE}</svg>`)
                                                                            + `<span>${esc(x.title || x.t)}</span>`);
        const sv = a.querySelector('svg'); if (sv) { sv.setAttribute('width', '18'); sv.setAttribute('height', '18'); }
        return a;
    };
    function drawMid() {
        const all = entries(), at = byPath(all), p = pins(), cur = here().split('?')[0];
        const out = [];
        for (const h of p) {
            const e = all.find(x => x.href === h);
            if (!e) continue;
            const a = pageBtn(e, 'tb-pin');
            if (e.href.split('?')[0] === cur) a.setAttribute('aria-current', 'page');
            else if (seen.some(x => x.u.split('?')[0] === e.href.split('?')[0])) a.classList.add('open');
            out.push(a);
        }
        const pinnedPaths = new Set(p.map(h => h.split('?')[0]));
        const tasks = seen.filter(x => !pinnedPaths.has(x.u.split('?')[0]));
        if (out.length && tasks.length) out.push(mk('span', {class: 'tb-dv', 'aria-hidden': 'true'}));
        for (const x of tasks) {
            const e = at[x.u.split('?')[0]];
            const a = pageBtn({...x, svg: e && e.svg}, 'tb-task');
            if (x.u === here()) a.setAttribute('aria-current', 'page');
            out.push(a);
        }
        mid.replaceChildren(...out);
        // the phone: the current page and a switcher with the count of pages open
        if (swBtn) { swBtn.querySelector('.tb-cnt').textContent = String(seen.length); swBtn.hidden = seen.length < 2; }
    }
    let mid = null;

    const navState = () => {
        const n = window.navigation;
        if (!n || n.canGoBack === undefined) return;
        bar.querySelector('[data-act=back]').disabled = !n.canGoBack;
        bar.querySelector('[data-act=forward]').disabled = !n.canGoForward;
    };

    /* the tray's panels are the mini rail's: one at a time, placed above the button, Esc and a click away close them, Esc returns here */
    const R = () => window.HydraMini;
    function panel(side, btn, rows, label, kb) {
        const r = R();
        if (!r) return;
        if (r.menuOf() === side) { r.menuClose(); return; }
        closeLauncher();
        if (!rows.length) return;
        const w = mk('div', {class: 'nt-menu', role: 'menu', 'aria-label': label}, '');
        for (const it of rows) {
            const b = mk('button', {type: 'button', class: 'mi', role: 'menuitem', title: it.label, 'aria-label': it.label, 'aria-disabled': it.off ? 'true' : null},
                         `${it.svg || ''}<span class="nm">${esc(it.label)}</span>`);
            if (!it.off) b.onclick = () => { r.menuClose(); it.run(); };
            w.append(b);
        }
        r.menu(w, {side, btn, kb});
    }
    const asSvg = ic => ic instanceof Element ? ic.outerHTML : (ic || '');
    const actionRows = () => (window.HydraAct?.actions?.() || []);
    const plusRows = () => (window.HydraAct?.plus?.() || []).map(x => ({label: x.label, svg: asSvg(x.svg), off: x.off, run: x.run}));
    const syncAct = () => { if (actBtn) actBtn.hidden = !(window.HydraAct?.entity?.()); };
    const syncPressed = () => {
        const r = R();
        for (const [b, on] of [[chatBtn, !!window.HydraAct?.chatOn?.()], [bellBtn, r?.menuOf() === 'l'], [workBtn, r?.menuOf() === 'k'], [actBtn, r?.menuOf() === 'a'], [plusBtn, r?.menuOf() === 'p'], [start, !!launcher]])
            if (b) b.setAttribute('aria-pressed', String(on));
    };

    /* ---- the launcher ---- */
    function closeLauncher(back) {
        if (!launcher) return;
        launcher.remove(); launcher = null; query = ''; found = []; hl = 0;
        document.removeEventListener('pointerdown', away, true);
        syncPressed();
        if (back) start.focus({preventScroll: true});
    }
    const away = ev => { if (launcher && !launcher.contains(ev.target) && !start.contains(ev.target)) closeLauncher(); };
    function openLauncher() {
        R()?.close();
        launcher = mk('div', {id: 'hydra-launcher', role: 'dialog', 'aria-label': 'Menu'});
        document.body.append(launcher);
        document.addEventListener('pointerdown', away, true);
        drawLauncher();
        launcher.querySelector('input').focus();
        syncPressed();
    }
    const rowsOf = () => {
        const all = entries(), q = query.trim().toLowerCase();
        if (!q) return {menu: all, pages: [], q};
        return {menu: all.filter(x => x.title.toLowerCase().includes(q)), pages: found, q};
    };
    /* Save and Archives (the desktop app only: chrome-ext.js, served by the desktop server, defines them once for the window bar and here) */
    const deskButtons = () => {
        const d = window.HydraDesk;
        if (!d) return '';
        const sv = `<button type="button" class="lq lq-save" data-desk="save" title="${d.dirty ? 'Save (Ctrl+S)' : 'Save'}" aria-label="Save">${d.saveIcon}</button>`;
        return (d.writable ? sv : '') + `<button type="button" class="lq" data-desk="archives" title="Archives" aria-label="Archives" aria-haspopup="menu">${d.archivesIcon}</button>`;
    };
    function drawLauncher() {
        if (!launcher) return;
        const keep = launcher.querySelector('input'), had = keep && document.activeElement === keep, pos = keep ? keep.selectionStart : 0;
        const {menu, pages, q} = rowsOf(), pinned = new Set(pins());
        let n = 0;
        const row = (x, kind) => {
            const live = x.href && !x.soon;
            const inner = `${x.svg || ''}<span class="lr-t">${esc(x.title)}</span>${kind ? `<small>${esc(kind)}</small>` : ''}`;
            if (!live) return `<span class="lr soon" aria-disabled="true">${inner}<small>Soon</small></span>`;
            const p = !kind && x.href ? `<button type="button" class="lr-pin${pinned.has(x.href) ? ' on' : ''}" data-pin="${esc(x.href)}" aria-label="${pinned.has(x.href) ? 'Unpin' : 'Pin'} ${esc(x.title)}" aria-pressed="${pinned.has(x.href)}" tabindex="-1">${svg(pinned.has(x.href) ? 'pinned' : 'pin', 15)}</button>` : '';
            return `<a class="lr${n === hl ? ' hl' : ''}" href="${esc(x.href)}" data-n="${n++}">${inner}${p}</a>`;
        };
        const group = g => `<section class="lg"><h3>${esc(g[0].group)}</h3>${g.map(x => row(x)).join('')}</section>`;
        let body;
        if (!q) {
            const gs = [];
            for (const x of menu) { const g = gs[gs.length - 1]; if (g && g[0].group === x.group) g.push(x); else gs.push([x]); }
            body = `<div class="lc">${gs.slice(0, 1).map(group).join('')}</div><div class="lc">${gs.slice(1).map(group).join('')}</div>`;
        } else {
            body = `<div class="lc res">${menu.length ? `<section class="lg"><h3>Menu</h3>${menu.map(x => row(x)).join('')}</section>` : ''}`
                 + `${pages.length ? `<section class="lg"><h3>Pages</h3>${pages.map(x => row({title: x.t, href: '/e/' + x.b, svg: ''}, x.k)).join('')}</section>` : ''}</div>`;
        }
        launcher.classList.toggle('res', !!q);
        const quick = [...document.querySelectorAll('#site .quick a')].map(a => `<a class="lq" href="${esc(a.getAttribute('href'))}" title="${esc(a.getAttribute('aria-label'))}" aria-label="${esc(a.getAttribute('aria-label'))}">${a.querySelector('svg')?.outerHTML || ''}</a>`).join('');
        const b = brand(), cog = tool('.tools a.cog'), sett = document.querySelector('#site .tools a[href="/settings"]');
        const foot = `<a class="lf-bk" href="${esc(b.href)}"><span class="tb-mark">${b.mark ? b.mark.outerHTML : ''}</span>${esc(b.name)}</a>`
            + deskButtons()
            + (cog ? `<a class="lq" href="${esc(cog.getAttribute('href'))}" title="Archive settings" aria-label="Archive settings">${cog.querySelector('svg')?.outerHTML || ''}</a>` : '')
            + (sett ? `<a class="lq" href="/settings" title="Settings" aria-label="Settings">${sett.querySelector('svg')?.outerHTML || ''}</a>` : '');
        launcher.innerHTML = `<div class="lh"><label class="lfld">${svg('search', 16)}<input type="search" placeholder="Search..." aria-label="Search" autocomplete="off" value="${esc(query)}"></label>${quick}</div>`
            + `<div class="lb">${body}</div><div class="lf">${foot}</div>`;
        const inp = launcher.querySelector('input');
        if (had) { inp.focus(); try { inp.setSelectionRange(pos, pos); } catch {} }
        launcher.querySelector('.lr.hl')?.scrollIntoView({block: 'nearest'});
    }
    const live = () => [...(launcher?.querySelectorAll('a.lr') || [])];
    function look(q) {
        clearTimeout(timer);
        const mine = ++seq;
        if (!q.trim()) { found = []; return; }
        timer = setTimeout(async () => {
            const got = await fetch('/act/find?q=' + encodeURIComponent(q.trim())).then(r => r.ok ? r.json() : []).catch(() => []);
            if (mine !== seq || !launcher) return;
            found = got.slice(0, 6);
            drawLauncher();
        }, 160);
    }
    document.addEventListener('input', ev => {
        if (!launcher || !launcher.contains(ev.target) || ev.target.tagName !== 'INPUT') return;
        query = ev.target.value; hl = 0; look(query); drawLauncher();
    });
    document.addEventListener('click', ev => {
        const p = ev.target.closest && ev.target.closest('#hydra-launcher .lr-pin');
        if (!p) return;
        ev.preventDefault(); ev.stopPropagation();
        togglePin(p.dataset.pin);
    }, true);
    document.addEventListener('click', ev => {
        const b = ev.target.closest && ev.target.closest('#hydra-launcher [data-desk]');
        if (!b || !window.HydraDesk) return;
        const r = b.getBoundingClientRect();
        closeLauncher();
        if (b.dataset.desk === 'save') window.HydraDesk.open(); else window.HydraDesk.archives(r);
    });
    window.addEventListener('hydra-desk', () => { if (launcher) drawLauncher(); });
    document.addEventListener('keydown', ev => {
        if (!launcher) return;
        if (ev.key === 'Escape') { ev.stopPropagation(); closeLauncher(true); return; }
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
            const n = live().length;
            if (!n) return;
            ev.preventDefault();
            hl = (hl + (ev.key === 'ArrowDown' ? 1 : n - 1)) % n;
            drawLauncher();
        } else if (ev.key === 'Enter' && ev.target.tagName === 'INPUT') {
            const a = live()[hl];
            if (a) { ev.preventDefault(); location.href = a.getAttribute('href'); }
        }
    }, true);

    /* the phone's page switcher */
    function switcher() {
        const r = R();
        if (!r) return;
        if (r.menuOf() === 'w') { r.menuClose(); return; }
        closeLauncher();
        const all = entries(), at = byPath(all);
        const rows = seen.map(x => ({label: x.t, svg: (at[x.u.split('?')[0]]?.svg) || '', run: () => { location.href = x.u; }}));
        panel('w', swBtn, rows, 'Open pages');
    }

    function mount() {
        if (bar) return bar;
        seen = visited();
        bar = mk('div', {id: 'hydra-taskbar', role: 'toolbar', 'aria-label': 'Taskbar'});
        start = mk('button', {type: 'button', class: 'tb-start', 'aria-haspopup': 'dialog', 'aria-pressed': 'false'});
        drawStart();
        start.onclick = () => { if (launcher) closeLauncher(); else openLauncher(); };
        const nav = mk('span', {class: 'tb-nav'}, `<button type="button" class="tb-i" data-act="back" title="Back (Alt+Left)" aria-label="Back">${svg('chevron-left', 16)}</button><button type="button" class="tb-i" data-act="forward" title="Forward (Alt+Right)" aria-label="Forward">${svg('chevron-right', 16)}</button>`);
        nav.querySelector('[data-act=back]').onclick = () => history.back();
        nav.querySelector('[data-act=forward]').onclick = () => history.forward();
        mid = mk('div', {class: 'tb-mid'});
        swBtn = mk('button', {type: 'button', class: 'tb-i tb-sw', title: 'Open pages', 'aria-label': 'Open pages', 'aria-haspopup': 'menu', 'data-panel': 'w'}, '<span class="tb-cnt"></span>');
        swBtn.onclick = switcher;
        actBtn = mk('button', {type: 'button', class: 'tb-i tb-act', title: 'Actions', 'aria-label': 'Actions', 'aria-haspopup': 'menu', 'data-panel': 'a', hidden: ''}, svg('bolt'));
        actBtn.onclick = ev => panel('a', actBtn, actionRows().map(x => ({label: x.label, svg: x.svg, run: x.run})), 'Actions', ev.detail === 0);
        plusBtn = mk('button', {type: 'button', class: 'tb-i tb-plus', title: 'Page tools and Find', 'aria-label': 'Page tools and Find', 'aria-haspopup': 'menu', 'data-panel': 'p'}, svg('plus'));
        plusBtn.onclick = ev => panel('p', plusBtn, plusRows(), 'Page tools', ev.detail === 0);
        workBtn = mk('button', {type: 'button', class: 'tb-i mr-bell mr-work', title: 'Work', 'aria-label': 'Work', 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'data-panel': 'k'}, svg('clipboard-list'));
        workBtn.onclick = ev => { closeLauncher(); window.HydraNotify?.panel(workBtn, ev.detail === 0); };
        bellBtn = mk('button', {type: 'button', class: 'tb-i mr-bell', title: 'Messages', 'aria-label': 'Messages', 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'data-panel': 'l'}, svg('bell'));
        bellBtn.onclick = ev => { closeLauncher(); window.HydraNotify?.panel(bellBtn, ev.detail === 0); };
        chatBtn = mk('button', {type: 'button', class: 'tb-i tb-chat', title: 'Chat', 'aria-label': 'Chat', 'aria-pressed': 'false'}, svg('message-circle'));
        chatBtn.onclick = () => { closeLauncher(); window.HydraAct?.chat?.(); syncPressed(); };
        tray = mk('div', {id: 'hydra-tray', class: 'tb-tray'});
        tray.append(actBtn, plusBtn, mk('span', {class: 'tb-dv', 'aria-hidden': 'true'}), workBtn, bellBtn, chatBtn);
        const sett = tool('.tools a[href="/settings"]');
        const tail = [mk('span', {class: 'tb-dv tb-far', 'aria-hidden': 'true'})];
        if (sett) { sett.removeAttribute('data-tip'); sett.className = 'tb-i tb-far'; sett.title = 'Settings'; tail.push(sett); }
        tray.append(...tail);
        bar.append(start, mk('span', {class: 'tb-dv tb-far', 'aria-hidden': 'true'}), nav, mk('span', {class: 'tb-dv tb-far', 'aria-hidden': 'true'}), mid, swBtn, tray);
        document.body.prepend(bar);
        drawMid();
        navState();
        syncAct();
        if (window.navigation) { navigation.addEventListener('navigatesuccess', navState); navigation.addEventListener('currententrychange', navState); }
        document.addEventListener('keydown', ev => {
            if (!ev.altKey || ev.ctrlKey || ev.shiftKey || ev.metaKey) return;
            if (ev.key === 'ArrowLeft') { ev.preventDefault(); history.back(); }
            if (ev.key === 'ArrowRight') { ev.preventDefault(); history.forward(); }
        });
        window.addEventListener('hydra-act-draw', syncAct);
        window.addEventListener('pageshow', () => { seen = visited(); drawMid(); navState(); syncAct(); });
        /* Esc closes the chat window: the focus comes back to its button (a panel's own Esc does that already) */
        document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !launcher && window.HydraAct?.chatOn?.()) setTimeout(() => { syncPressed(); chatBtn.focus({preventScroll: true}); }, 0); });
        const layer = R()?.layer?.();
        if (layer) new MutationObserver(syncPressed).observe(layer, {childList: true, subtree: true, attributes: true, attributeFilter: ['class']});
        document.addEventListener('pointerdown', syncPressed);
        return bar;
    }
    return {mount, element: () => bar, tray: () => tray, close: () => closeLauncher()};
})();
