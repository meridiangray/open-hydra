/* act.js — what the mini rail (minirail.js) carries and the windows it opens (owner, 2026-11-19): an entry, its face or its
   type's icon, and what can be done with it: the entry selected in a chart, the entity a page is about (#act-entry,
   wiki/actdata.py), or one found with "Find an entity…"; the Suggestions pill and window of that entry (/suggest/<b>.band);
   Find, Rename, and the chat. Where any of it sits is minirail.js's alone.
     HydraAct.carry(c | null)        c = {b, t, k, face: Element | svg, acts: [{ic: Element | svg, label, href | onclick}]}
     HydraAct.tools(list)            [{ic, label, onclick(b), entry: true when it needs the entry carried}]
     HydraAct.dock(el), undock(el)   a window beside the rail, sliding up; sliding away (one window at a time)
     HydraAct.pill(el), unpill(el)   a small control kept beside the button
     HydraAct.choose(title, find, pick)  a window to find an entry: find(q) -> Promise<[{b, t, k}]>, pick(b)
     HydraAct.rename(c), refresh(b), docked(), close(), chat(), chatOn(), chatOff(), chatEls()
     HydraChat.mount(box), unmount(box)  the full chat in another container (the right rail's Chat tab) */
window.HydraAct = (() => {
    const R = window.HydraMini;
    let C = null, PAGE = null, T = [], drawn = false;
    const live = location.protocol !== 'file:';
    const FIND = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/></svg>';
    const PEN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/></svg>';
    const mk = (tag, attrs = {}, ...kids) => {
        const x = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
        x.append(...kids.filter(k => k != null));
        return x;
    };
    const pillTabs = sel => R.root().querySelectorAll(`:scope>.act-pill [data-tab]${sel || ''}`);
    /* a window beside the rail; the Suggestions window closing leaves no tab of its pill pressed */
    function dock(w) {
        R.show(w, {onclose: () => { if (w.classList.contains('sg-win')) for (const t of pillTabs('[aria-selected=true]')) t.setAttribute('aria-selected', 'false'); }});
    }
    const undock = w => R.hide(w);
    function pill(x) {
        R.pill(x);
        pillItems(x);
        if (!x.classList.contains('act-chatpill')) chatPill();          // an entity's pill holds the chat icon: the chat-only pill goes
        chatSync();
    }
    function unpill(x) {
        if (!x) return;
        R.unpill(x);
        if (!x.classList.contains('act-chatpill')) chatPill();          // no entity's pill left: the chat-only pill comes back
        chatSync();
    }
    /* The pill and window: of the entry the page is about, else of the entity carried (the charts), fetched from
       /suggest/<b>.band after the page is up (an entry's page does not wait for it); gone when nothing is carried; after
       a change, fetched again */
    let SG = null, SGB = '';
    const sgWins = () => [...R.layer().querySelectorAll(':scope>.sg-win:not(.sg-chat)')];
    function sgDrop() {
        if (!SG) return;
        const {box} = SG;
        SG = null;
        unpill(box.querySelector('.act-pill') || R.root().querySelector(':scope>.act-pill:not(.act-chatpill)'));
        for (const w of [...box.querySelectorAll('.sg-win'), ...sgWins()]) { R.hide(w); w.remove(); }   // the chat stays (its own)
        box.remove();
    }
    function sgSync(reopen) {
        const b = PAGE?.b || C?.b || '';
        if (!live || document.querySelector('[data-sg-root]:not([data-live])') || (b === SGB && SG && !reopen)) return;
        SGB = b;
        sgDrop();
        if (!b) return;
        fetch(`/suggest/${encodeURIComponent(b)}.band`).then(r => r.ok ? r.text() : '').then(h => sgMount(h, b)).catch(() => {});
    }
    function sgMount(h, b) {
        if (!h || SGB !== b || SG) return;
        const box = mk('div', {class: 'sg-host'});
        box.innerHTML = h;
        const root = box.firstElementChild, old = root?.querySelector('script');
        if (!root) return;
        root.dataset.live = '1';
        document.body.append(box);
        SG = {box};
        if (old) { const sc = document.createElement('script'); if (old.src) sc.src = old.getAttribute('src'); else sc.textContent = old.textContent; old.replaceWith(sc); }
        if (root.dataset.pending) sgPoll(b, 0);
    }
    /* places the server is still matching (its place worker): the band is asked again, and swapped in once they are in,
       never while its window is open */
    function sgPoll(b, n) {
        setTimeout(() => {
            if (SGB !== b || !SG || n > 40) return;
            if (sgWins().some(w => w.classList.contains('up'))) return sgPoll(b, n + 1);
            fetch(`/suggest/${encodeURIComponent(b)}.band`).then(r => r.ok ? r.text() : '').then(h => {
                if (!h || SGB !== b || !SG) return;
                if (h.includes('data-pending=1')) return sgPoll(b, n + 1);
                sgDrop();
                sgMount(h, b);
            }).catch(() => {});
        }, 1500);
    }
    function refresh(b) {
        if (!SG || SGB !== b) return;
        const win = sgWins().find(w => w.classList.contains('up'));
        const tab = win?.querySelector('[data-tab][aria-selected=true]')?.dataset.tab || '';
        try { if (tab) sessionStorage.setItem('sg-tab:' + b, tab); } catch {}
        sgSync(true);
    }
    /* Rename… (the entity carried takes a new name, entityact.py), then "Find an entity…", wherever the wiki is live */
    const finder = c => live ? [...(c?.b ? [{ic: PEN, label: 'Rename…', onclick: () => rename(c)}] : []),
                                {ic: FIND, label: 'Find an entity…', onclick: () => choose('Find an entity', fetchFind, b => pickEntry(b))}] : [];
    function draw() {
        const c = C || PAGE;
        if (!c && !T.length && !live) { if (drawn) R.draw({hidden: true}); return; }
        drawn = true;
        R.draw({face: c?.face, label: c ? `Actions for ${c.t}` : 'Actions', cap: c ? {t: c.t, k: c.k} : null,
                fold: !c && !T.length,                                           // nothing carried: the main circle unrolls the three tools
                acts: [...(c?.acts || []), ...finder(c)],
                tools: T.map(t => ({ic: t.ic, label: t.label, off: !!t.entry && !c?.b, onclick: () => t.onclick(c?.b || null)}))});
        chatPill();
        if (chatOn()) chatDraw();
        window.dispatchEvent(new CustomEvent('hydra-act-draw', {detail: {b: c?.b || ''}}));      // B113: the taskbar's Actions button follows what is carried
    }
    /* a window to find an entry: type, pick one */
    const fetchFind = q => fetch('/act/find?q=' + encodeURIComponent(q)).then(r => r.ok ? r.json() : []).catch(() => []);
    function choose(title, find, pick) {
        const close = Object.assign(mk('button', {type: 'button', class: 'sc-act', 'aria-label': 'Close', title: 'Close'}), {innerHTML: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>'});
        const q = mk('input', {type: 'search', class: 'gp-q', placeholder: 'Its name…', 'aria-label': title});
        const list = mk('ul', {class: 'gp-list'});
        const w = mk('section', {class: 'gpick act-choose'}, mk('div', {class: 'gp-head'}, mk('b', {}, title), mk('span', {class: 'grow'}), close), q, list);
        close.onclick = () => undock(w);
        let n = 0, t;
        q.oninput = () => {
            clearTimeout(t);
            t = setTimeout(async () => {
                const mine = ++n, got = await find(q.value.trim());
                if (mine !== n) return;
                list.replaceChildren(...got.map(x => mk('li', {class: 'gp-row'}, Object.assign(
                    mk('button', {type: 'button', class: 'gp-pick'}, mk('span', {class: 'gp-n'}, x.t), mk('small', {}, x.k || '')),
                    {onclick: () => { undock(w); pick(x.b); }}))));
            }, 180);
        };
        q.addEventListener('keydown', ev => { if (ev.key === 'Escape') undock(w); if (ev.key === 'Enter') list.querySelector('button')?.click(); });
        dock(w);
        q.focus();
    }
    /* a new name for the entity carried: its records take it, the old one kept as an alias; the page then reloads */
    function rename(c) {
        const q = mk('input', {type: 'text', class: 'gp-q', value: c.t, 'aria-label': 'New name'});
        const err = mk('p', {class: 'gp-err', hidden: ''});
        const w = mk('section', {class: 'gpick act-choose'}, mk('div', {class: 'gp-head'}, mk('b', {}, 'Rename'), mk('span', {class: 'grow'})), q, err);
        const go = async () => {
            const name = q.value.trim();
            if (!name || name === c.t) { undock(w); return; }
            q.disabled = true;
            try {
                const r = await fetch('/entity/act', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'},
                                                      body: JSON.stringify({op: 'rename', body: c.b, name})});
                const j = await r.json().catch(() => ({}));
                if (!r.ok || !j.ok) throw new Error(j.error || `The wiki answered ${r.status}`);
                location.reload();
            } catch (e) { q.disabled = false; err.hidden = false; err.textContent = e.message; q.focus(); }
        };
        q.addEventListener('keydown', ev => { if (ev.key === 'Enter') go(); if (ev.key === 'Escape') undock(w); });
        dock(w);
        q.focus(); q.select();
    }
    /* an entity found: what the wiki says can be done with it */
    async function pickEntry(b) {
        const got = await fetch(`/act/entry/${encodeURIComponent(b)}.json`).then(r => r.ok ? r.json() : null).catch(() => null);
        if (!got) return;
        C = fromData(got);
        draw();
        sgSync();
    }
    const fromData = d => ({b: d.b, t: d.t, k: d.k, face: d.img ? mk('img', {src: d.img, alt: '', draggable: 'false'}) : d.face,
                            acts: (d.acts || []).map(a => ({ic: a.svg, label: a.label, href: a.href}))});

    /* Chat (AE2, AG1; owner 2026-11-20: "always access the chat widget on any page"): attached to the rail (its icon in the
       pill) or detached to its own circle, and one window, kept per entity carried (else per archive) for this browser tab.
       Replies are standard texts from the archive (chatreply.py). A normal chat (BH1): the header (the tab, the
       conversations when there are several, Panel and Detach), the messages filling the middle and kept at the newest
       unless the reader scrolled up, the composer at the foot (Enter sends, Shift+Enter a new line). */
    const SV = (d, n) => `<svg class="ico" aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
    const CHATP = '<path d="M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1"/>';
    const SENDP = '<path d="M10 14l11 -11"/><path d="M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5"/>';
    let CH = null;
    /* B128: the chat window's Dock button: Tabler arrow-up-right, snap back to the rail (docked, the same button detaches: arrow-down-left) */
    const PIN_SNAP = '<path d="M17 7l-10 10"/><path d="M8 7l9 0l0 9"/>', PIN_OUT = '<path d="M17 7l-10 10"/><path d="M16 17l-9 0l0 -9"/>';
    /* B69, B90: the rail's actions, defined once. Each is one action the person may switch on and order (Settings > Minirail, the pref
       `hydra-minirail-items`: a JSON list of ids, in order; none stored: ITEM_DEFAULT). The pill shows ITEM_MAX of them; the rest
       sit in › More (the hinge's panel), where `more` items (Find, Panel) also stand whenever the pill does not hold them.
       Chat is not an item (its own circle at the pill's end, the docking anchor). `tab` is the entity pill's own button for it
       (wiki/suggestview.py TAB_LABEL, PATHS: lucide, ISC); `key` is the Suggestions tab a picked entity opens on; `when` says
       whether the page can do it. */
    const ITEMS = [
        {id: 'transform', label: 'Transform', tab: 'graduate', key: 'graduate', d: '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/>'},
        {id: 'enrich', label: 'Enrich', tab: 'enrich', key: 'enrich', d: '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>'},
        {id: 'find', label: 'Find', more: true, d: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>'},
        {id: 'rename', label: 'Rename', more: true, d: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>'},
        {id: 'panel', label: 'Panel', more: true, when: () => !!window.HydraRail?.show, run: () => { window.HydraRail.show('selected') || window.HydraRail.show('filter'); },
         d: '<path d="M4 6a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2l0 -12"/><path d="M15 4l0 16"/>'}];
    const ITEM_KEY = 'hydra-minirail-items', ITEM_MAX = 5, ITEM_DEFAULT = ['transform', 'enrich'];
    const WORK = '<path d="M9 5h-2a2 2 0 0 0 -2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-12a2 2 0 0 0 -2 -2h-2"/><path d="M9 5a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2a2 2 0 0 1 -2 2h-2a2 2 0 0 1 -2 -2"/><path d="M9 12l.01 0"/><path d="M13 12l2 0"/><path d="M9 16l.01 0"/><path d="M13 16l2 0"/>';   // Tabler clipboard-list
    const BELL = '<path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/>';   // Tabler bell, chevron-left, chevron-right
    const LEFT = '<path d="M15 6l-6 6l6 6"/>', RIGHT = '<path d="M9 6l6 6l-6 6"/>';
    const can = it => !it.when || it.when();
    /* the person's list: known ids only, each once, in order (a stored id no item has any more is dropped) */
    function itemList() {
        let v = null;
        try { v = JSON.parse(hydraPrefs.get(ITEM_KEY) || 'null'); } catch {}
        if (!Array.isArray(v)) return ITEM_DEFAULT.map(id => ITEMS.find(x => x.id === id));
        return v.filter((id, i) => v.indexOf(id) === i).map(id => ITEMS.find(x => x.id === id)).filter(Boolean);
    }
    const pickThen = then => choose('Find an entity', fetchFind, then);
    function itemRun(it) {
        if (it.run) it.run();
        else if (it.key) pickThen(b2 => { try { sessionStorage.setItem('sg-tab:' + b2, it.key); } catch {} pickEntry(b2); });   // the entity picked opens on this tab
        else if (it.id === 'find') choose('Find an entity', fetchFind, b2 => pickEntry(b2));
        else pickThen(async b2 => { const got = await fetch(`/act/entry/${encodeURIComponent(b2)}.json`).then(r => r.ok ? r.json() : null).catch(() => null); if (got) rename({b: got.b, t: got.t}); });
    }
    const itemBtn = it => {
        const x = mk('button', {type: 'button', class: 'si', 'data-item': it.id, 'data-l': it.label, title: it.key ? `${it.label}: pick an entity` : it.label, 'aria-label': it.label});
        x.innerHTML = SV(it.d, 16);
        x.onclick = () => itemRun(it);
        return x;
    };
    /* what › More holds: the items past the pill's fifth, then the `more` ones the pill does not hold */
    function moreItems() {
        const list = itemList().filter(can);
        return [...list.slice(ITEM_MAX), ...ITEMS.filter(x => x.more && can(x) && !list.includes(x))];
    }
    function morePanel(btn, kb) {
        if (R.menuOf() === 'r') { R.menuClose(); return; }
        const rows = moreItems();
        if (!rows.length) return;
        const w = mk('div', {class: 'nt-menu', role: 'menu', 'aria-label': 'More'}, ...rows.map(it => {
            const b = mk('button', {type: 'button', class: 'mi', role: 'menuitem', title: it.label, 'aria-label': it.label});
            b.innerHTML = SV(it.d, 16) + `<span class="nm">${it.label}</span>`;
            b.onclick = () => { R.menuClose(); itemRun(it); };
            return b;
        }));
        R.menu(w, {side: 'r', btn, kb});
    }
    /* B128: ‹ folds the pill's actions away into the hinge (bell, hinge and chat stay), pressing it again (now ›) extends them; kept per reader */
    const FOLD_KEY = 'hydra-pill-folded';
    const folded = () => { try { return hydraPrefs.get(FOLD_KEY) === '1'; } catch { return false; } };
    function setFolded(on) { try { if (on) hydraPrefs.set(FOLD_KEY, '1'); else hydraPrefs.remove(FOLD_KEY); } catch {} }
    function drawHinge(h) {
        const on = folded(), root = R.root();
        root.classList.toggle('hf', on);
        for (const x of (h ? [h] : root.querySelectorAll('.mr-hinge'))) {
            const l = x.querySelector('.mr-l'), r = x.querySelector('.mr-r');
            l.innerHTML = SV(on ? RIGHT : LEFT, 16);
            const t = on ? 'Extend' : 'Fold';
            l.title = t; l.setAttribute('aria-label', t); l.setAttribute('aria-pressed', String(on));
            r.hidden = !moreItems().length;                      // nothing to put in More: no dead button
        }
    }
    /* the pill's tail: the work clipboard and the bell (notify.js badges both; each its own panel), then the hinge. One set per pill, kept across redraws */
    function pillTail(strip) {
        const note = (sel, cls, label, panel, d) => {                  // B133: the work clipboard and the bell, one panel component (notify.js), each its own types
            const b = strip.querySelector(sel) || mk('button', {type: 'button', class: cls, title: label, 'aria-label': label, 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'data-panel': panel});
            if (!b.firstChild) b.innerHTML = SV(d, 17);
            b.onclick = ev => window.HydraNotify?.panel(b, ev.detail === 0);
            return b;
        };
        const work = note('.mr-work', 'si mr-bell mr-work', 'Work', 'k', WORK), bell = note('.mr-bell:not(.mr-work)', 'si mr-bell', 'Messages', 'l', BELL);
        const hinge = strip.querySelector('.mr-hinge') || mk('span', {class: 'mr-hinge'});
        if (!hinge.firstChild) {
            const side = (cls, label, d, k) => { const b = mk('button', {type: 'button', class: cls, title: label, 'aria-label': label}); b.innerHTML = SV(d, 16); if (k) { b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false'); b.dataset.panel = k; } return b; };
            const l = side('mr-l', 'Fold', LEFT), r = side('mr-r', 'More', RIGHT, 'r');
            l.onclick = () => { setFolded(!folded()); drawHinge(); };
            r.onclick = ev => morePanel(r, ev.detail === 0);
            hinge.append(l, r);
        }
        strip.append(work, bell, hinge);
        drawHinge(hinge);
        window.HydraNotify?.badge();
    }
    /* set one pill to the list: the first ITEM_MAX in order, then the tail. An entity pill keeps its own Suggestions buttons for the
       items that have one (hidden when the item is not in the pill); the chat-only pill builds every item. */
    function pillItems(p) {
        const strip = p.querySelector('.strip'), host = p.querySelector('.mr-fold') || strip;
        if (!strip) return;
        for (const x of host.querySelectorAll(':scope>[data-item]:not([data-tab])')) x.remove();
        const shown = itemList().filter(can).slice(0, ITEM_MAX);
        const own = it => it.tab ? strip.querySelector(`[data-tab="${it.tab}"]`) : null;
        for (const it of ITEMS) { const t = own(it); if (t) { t.dataset.item = it.id; t.dataset.l = it.label; t.hidden = !shown.includes(it); } }
        for (const it of shown) host.append(own(it) || itemBtn(it));
        pillTail(strip);
    }
    function itemsChanged() { for (const p of R.root().querySelectorAll(':scope>.act-pill')) pillItems(p); }
    addEventListener('hydra-minirail-items', itemsChanged);
    function addItem(it) { if (it && it.id && it.label && it.d && typeof it.run === 'function' && !ITEMS.some(x => x.id === it.id)) { ITEMS.push({id: it.id, label: it.label, d: it.d, run: it.run}); itemsChanged(); } }   // a page's own action joins the list (off until the person turns it on)
    let chatSel = null;                                  // a conversation picked from the list (null: the page's own)
    const chatB = () => chatSel !== null ? chatSel : ((C || PAGE)?.b || '');
    const chatKey = () => 'sg-chat:' + (chatB() || 'archive');
    const NAMES = 'sg-chat-names';
    const chatNames = () => { try { return JSON.parse(sessionStorage.getItem(NAMES) || '{}'); } catch { return {}; } };
    const chatName = () => { const n = chatNames(), e = C || PAGE; if (e?.b && e.t && chatSel === null && n[e.b] !== e.t) { n[e.b] = e.t; try { sessionStorage.setItem(NAMES, JSON.stringify(n)); } catch {} } };
    /* the conversations this tab holds: one per entity carried, and the archive's; the page's own always listed */
    function chatConvs() {
        const names = chatNames(), out = [], seen = new Set(), pb = (C || PAGE)?.b || '';
        const add = (b, n) => { if (seen.has(b)) return; seen.add(b); out.push({b, n, label: b ? (names[b] || (b === pb ? (C || PAGE).t : '') || b) : 'Archive'}); };
        add(pb, 0);
        try { for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); if (k && k.startsWith('sg-chat:')) { const b = k.slice(8) === 'archive' ? '' : k.slice(8); let n = 0; try { n = JSON.parse(sessionStorage.getItem(k) || '[]').length; } catch {} if (n) add(b, n); } } } catch {}
        return out;
    }
    const chatMsgs = () => { try { return JSON.parse(sessionStorage.getItem(chatKey()) || '[]').map(m => typeof m === 'string' ? {w: 'me', t: m} : m); } catch { return []; } };
    const chatSave = list => { try { sessionStorage.setItem(chatKey(), JSON.stringify(list.slice(-50))); } catch {} };
    let chatStart = [];                                  // the choices a chat opens with: the server names them
    const chatPost = (route, body) => live ? fetch(route, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(body)})
        .then(r => r.ok ? r.json() : null).catch(() => null) : Promise.resolve(null);
    const chatLog = m => chatPost('/chat/log', {b: chatB(), who: m.w, text: m.t, links: m.links, next: m.next});
    /* CK1: the model and the method, kept per machine; the server says which can run (GET /chat/options) and why not */
    const PK = {m: 'hydra-chat-model', k: 'hydra-chat-method'}, PD = {m: 'builtin', k: 'guided'};
    let chatOpts = null;
    const pickGet = w => { let v = null; try { v = localStorage.getItem(PK[w]); } catch {} return v || PD[w]; };
    const pickSet = (w, v) => { try { localStorage.setItem(PK[w], v); } catch {} };
    const pickOk = (w, id) => { const o = (chatOpts && chatOpts[w === 'm' ? 'models' : 'methods'] || []).find(x => x.id === id); return !chatOpts || !o || o.available; };
    const pickNow = w => { const v = pickGet(w); return pickOk(w, v) ? v : PD[w]; };
    const pickLoad = () => { if (chatOpts || !live) return; chatOpts = {models: [], methods: []}; fetch('/chat/options').then(r => r.ok ? r.json() : null).then(j => { if (j) { chatOpts = j; chatDraw(); } else chatOpts = null; }).catch(() => { chatOpts = null; }); };
    /* CO1 (owner 2026-11-21): the model and the method are two small enums; CO2 (owner 2026-11-22): they sit in the composer
       box's foot row, each a pill that names itself (Model, Method) before its choice */
    function chatEnum(w, name) {
        const s = mk('select', {class: 'ch-sel', 'aria-label': name, title: name});
        s.addEventListener('change', () => { pickSet(w, s.value); chatDraw(); });
        return {wrap: mk('label', {class: 'ch-enum'}, mk('span', {class: 'ch-k'}, name), s), s, w};
    }
    function chatEnumFill(e) {
        const list = (chatOpts && chatOpts[e.w === 'm' ? 'models' : 'methods']) || [];
        e.s.replaceChildren(...list.map(o => { const op = mk('option', {value: o.id}, o.label); if (!o.available) { op.disabled = true; op.title = o.why || ''; } return op; }));
        e.s.value = pickNow(e.w);
        e.wrap.hidden = !list.length;
        chatEnumFit(e.s);
    }
    /* a select is as wide as its longest option: size the pill to the chosen one */
    function chatEnumFit(s) {
        if (!s.isConnected) return;
        const cs = getComputedStyle(s), c = chatEnumFit.c || (chatEnumFit.c = document.createElement('canvas').getContext('2d'));
        c.font = cs.font;
        const t = s.options[s.selectedIndex]?.text || '';
        s.style.width = Math.ceil(c.measureText(t).width + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight) + 2) + 'px';
    }
    async function chatClear() {
        const key = chatKey();
        await chatPost('/chat/clear', {b: chatB()});
        try { sessionStorage.removeItem(key); } catch {}
        CH.earlier = []; CH.attached = false;
        if (chatWait === key) chatWait = null;
        chatDraw();
    }
    /* the app keeps the session (this machine's config folder); the tab's storage is only a cache of it */
    async function chatHydrate() {
        if (!live) return;
        const key = chatKey(), b = chatB();
        fetch('/chat/reply?b=' + encodeURIComponent(b) + '&q=').then(r => r.ok ? r.json() : null).then(j => { if (j && chatKey() === key) { chatStart = j.next || []; chatDraw(); } }).catch(() => {});
        const got = await fetch('/chat/log?b=' + encodeURIComponent(b)).then(r => r.ok ? r.json() : null).catch(() => null);
        if (!got || chatKey() !== key || chatWait) return;
        const own = (got.msgs || []).map(m => ({w: m.who, t: m.text, links: m.links, next: m.next}));
        if (own.length || !chatMsgs().length) chatSave(own);
        CH.earlier = got.earlier || [];
        CH.attached = !!got.attached;
        chatDraw();
    }
    async function chatAttach() {
        const r = await chatPost('/chat/attach', {b: chatB()});
        if (r && r.path) { CH.attached = true; chatAttMark(); await chatHydrate(); }
        else { for (const a of CH.atts) a.title = 'Nothing to attach'; setTimeout(chatAttMark, 2000); }
    }
    let chatWait = null;                                 // the key whose reply is on its way (three dots until it lands)
    const chatAttMark = () => { for (const a of CH.atts) { a.classList.toggle('on', !!CH.attached); a.title = CH.attached ? 'Attached' : 'Attach'; a.setAttribute('aria-label', a.title); } };
    /* one chat view: the conversations to pick, the messages, its choices and the composer (message, Attach, Send) at the
       foot; the rail's window and the right rail's Chat tab each hold one, drawn from the same state */
    function chatPane() {
        const log = mk('ol', {class: 'ch-log', 'aria-live': 'polite'});
        const ta = mk('textarea', {name: 'm', rows: '1', placeholder: 'Message', 'aria-label': 'Message'});
        const att = mk('button', {type: 'button', class: 'ch-attach', title: 'Attach', 'aria-label': 'Attach'});
        att.innerHTML = SV('<path d="M15 7l-6.5 6.5a1.5 1.5 0 0 0 3 3l6.5 -6.5a3 3 0 0 0 -6 -6l-6.5 6.5a4.5 4.5 0 0 0 9 9l6.5 -6.5"/>', 15);
        att.addEventListener('click', chatAttach);
        const send = mk('button', {type: 'submit', class: 'ch-send', title: 'Send', 'aria-label': 'Send'});
        send.innerHTML = SV(SENDP, 15);
        const choices = mk('div', {class: 'ch-choices', role: 'group', 'aria-label': 'Choices'});
        const convs = mk('div', {class: 'ch-convs', role: 'group', 'aria-label': 'Conversations'});
        const clr = mk('button', {type: 'button', class: 'ch-clear', title: 'Clear', 'aria-label': 'Clear'});
        clr.innerHTML = SV('<path d="M19 20h-10.5l-4.21 -4.3a1 1 0 0 1 0 -1.41l10 -10a1 1 0 0 1 1.41 0l5 5a1 1 0 0 1 0 1.41l-9.2 9.3"/><path d="M18 13.3l-6.3 -6.3"/>', 14);
        clr.addEventListener('click', chatClear);
        const enums = [chatEnum('m', 'Model'), chatEnum('k', 'Method')];
        /* CO2: one box, as a desktop chat's: the message on top; Attach, the enums and Send along its foot */
        const form = mk('form', {class: 'ch-form'}, ta, mk('div', {class: 'ch-bar'}, att, mk('div', {class: 'ch-enums'}, ...enums.map(e => e.wrap)), send));
        const compose = mk('div', {class: 'ch-compose'}, form);
        form.addEventListener('submit', ev => {
            ev.preventDefault();
            const m = ta.value.trim();
            if (!m) return;
            ta.value = ''; ta.style.height = '';
            chatAsk(m, m);
        });
        ta.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); form.requestSubmit(); } });
        ta.addEventListener('input', () => { ta.style.height = ''; ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'; });
        CH.atts.push(att);
        return {log, ta, choices, convs, form, att, clr, enums, compose};
    }
    function chatBuild() {
        if (CH) return CH;
        CH = {atts: [], views: []};
        const v = chatPane();
        const tab = mk('button', {type: 'button', role: 'tab', 'data-tab': 'chat', 'aria-selected': 'true'});
        tab.innerHTML = SV(CHATP, 14) + 'Chat';
        const pin = mk('button', {type: 'button', class: 'ch-pin', title: 'Dock', 'aria-label': 'Dock'});
        pin.innerHTML = SV(PIN_SNAP, 14);
        pin.addEventListener('click', () => { if (CH.docked) chatDetach(); else chatDockIn(); });
        const open = mk('button', {type: 'button', class: 'ch-pin ch-open', title: 'Panel', 'aria-label': 'Panel', hidden: ''});
        open.innerHTML = SV('<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M15 4v16"/>', 14);
        open.addEventListener('click', () => { if (window.HydraRail?.show) { chatOff(); window.HydraRail.show('chat'); } });
        const icon = mk('button', {type: 'button', class: 'sg-chat-btn mr-chat', title: 'Chat', 'aria-label': 'Chat', 'aria-expanded': 'false'});
        icon.innerHTML = SV(CHATP, 24);
        const grab = mk('div', {class: 'ch-grab', 'aria-hidden': 'true'}, mk('i'));
        const win = mk('div', {class: 'sg sg-win sg-chat ch-win'}, grab,
                       mk('div', {class: 'drawer'}, mk('div', {class: 'vs-tabs', role: 'tablist'}, tab, mk('span', {class: 'ch-tools'}, v.clr, open, pin)),
                          v.convs, v.log, v.choices, v.compose));
        const btn = mk('button', {type: 'button', class: 'ch-btn', title: 'Chat', 'aria-label': 'Chat', 'aria-expanded': 'false'});
        btn.innerHTML = SV(CHATP, 24);
        Object.assign(CH, {win, ta: v.ta, pin, open, icon, btn, docked: false, mini: null, earlier: [], attached: false, at: null, cur: null});
        CH.views.push(v);
        try { const a = JSON.parse(hydraPrefs.get(CPOS) || 'null'); if (Array.isArray(a) && a.length === 2) CH.at = a; } catch {}
        R.layer().append(btn);                                                               // the window joins the layer when it opens
        chatDrag(win);
        chatBtnDrag(btn);
        chatIconDrag(icon);
        chatSheetDrag(grab);
        if (window.ResizeObserver) new ResizeObserver(() => { if (narrow() && chatOn()) chatPair(); }).observe(win);   // the sheet grows as its content loads: keep the circle above it
        addEventListener('resize', () => chatSync());
        if (window.visualViewport) {                                                          // the sheet rides above the on-screen keyboard
            const vv = visualViewport, fit = () => { document.documentElement.style.setProperty('--ch-bot', Math.max(0, Math.round(innerHeight - vv.height - vv.offsetTop)) + 'px'); document.documentElement.style.setProperty('--ch-vh', Math.round(vv.height) + 'px'); chatPair(); };
            vv.addEventListener('resize', fit); vv.addEventListener('scroll', fit);
        }
        chatSync();
        return CH;
    }
    /* AR-chat: the circle floats anywhere (its spot kept per browser, clamped into the window); the window opens by it
       (minirail.js's one rule) and follows it. A drag of the window's tab row frees it where it is dropped; a double-click
       on the row pairs it again. Narrow screens: the circle keeps to the right edge, the window is a bottom sheet. */
    const POS = 'hydra-chat-pos', CPOS = 'hydra-chat-btn', CS = 56, GAPW = 12, EDGE = 8;
    const narrow = () => matchMedia('(max-width: 640px)').matches;
    const clampN = (v, lo, hi) => Math.max(lo, Math.min(v, Math.max(lo, hi)));
    const chatDefault = () => [R.side() === 'right' ? 16 : innerWidth - CS - 16, R.low?.() ? R.bottom() - CS : innerHeight - CS - 30];
    function chatClamp(x, y) {
        const px = narrow() ? innerWidth - CS - 12 : x;
        return [Math.round(clampN(px, EDGE, innerWidth - CS - EDGE)), Math.round(clampN(y, Math.max(EDGE, R.top?.() || 0), (R.low?.() ? R.bottom() : innerHeight - EDGE) - CS))];   // B64: never under the window bar; B113: nor over a bar at the foot
    }
    /* the circle: its stored spot (else the default corner), clamped */
    function chatBtnPut(x, y) {
        if (!CH) return null;
        if (x == null) [x, y] = CH.at || chatDefault();
        const at = chatClamp(x, y);
        CH.btn.style.left = at[0] + 'px';
        CH.btn.style.top = at[1] + 'px';
        CH.cur = at;
        return at;
    }
    /* narrow: a bottom sheet with the circle just above it; else the rail's placement */
    function chatSheet() {
        const s = narrow();
        CH.win.classList.toggle('ch-sheet', s);
        if (s) { CH.win.classList.remove('ch-free'); CH.win.style.left = CH.win.style.top = CH.win.style.width = CH.win.style.maxHeight = ''; }
        return s;
    }
    function chatPair() {
        if (!CH) return;
        chatUnder();
        if (!chatOn()) return;
        if (chatSheet()) {
            const top = innerHeight - (parseFloat(getComputedStyle(CH.win).bottom) || 0) - CH.win.offsetHeight;      // where it will rest, not mid-slide
            CH.btn.style.top = Math.round(clampN(top - CS - 8, EDGE, innerHeight - CS - EDGE)) + 'px';
            return;
        }
        R.place();
    }
    /* the circle by pointer: follows the finger or mouse 1:1, drops where released, no click after a drag */
    function chatBtnDrag(btn) {
        let d = null, moved = false;
        const put = (x, y) => { chatBtnPut(x, y); chatPair(); };
        btn.addEventListener('pointerdown', ev => {
            if (ev.button !== 0) return;
            const r = btn.getBoundingClientRect();
            d = {sx: ev.clientX, sy: ev.clientY, ox: r.left, oy: r.top, on: false};
            moved = false;
            try { btn.setPointerCapture(ev.pointerId); } catch {}
        });
        btn.addEventListener('pointermove', ev => {
            if (!d) return;
            if (!d.on && Math.hypot(ev.clientX - d.sx, ev.clientY - d.sy) > 6) { d.on = true; moved = true; btn.classList.add('dragging'); }
            if (d.on) { put(d.ox + ev.clientX - d.sx, d.oy + ev.clientY - d.sy); chatOver(ev.clientX, ev.clientY); }
        });
        const up = ev => {
            if (!d) return;
            const {on} = d;
            d = null;
            btn.classList.remove('dragging');
            if (!on) return;
            const hit = ev.type === 'pointerup' && chatOver(ev.clientX, ev.clientY);
            chatOver(-1, -1);
            if (hit) { chatDockIn(); return; }                                              // dropped on the pill: attached
            CH.at = CH.cur.slice();                                                          // dropped where released
            try { hydraPrefs.set(CPOS, JSON.stringify(CH.at)); } catch {}
        };
        CH.grab = ev => {                                                                    // a drag handed over from the pill's icon
            const r = btn.getBoundingClientRect();
            d = {sx: ev.clientX, sy: ev.clientY, ox: r.left, oy: r.top, on: true};
            moved = true; btn.classList.add('dragging');
            try { btn.setPointerCapture(ev.pointerId); } catch {}
        };
        btn.addEventListener('pointerup', up);
        btn.addEventListener('pointercancel', up);
        addEventListener('keydown', ev => {                                                  // B64: Esc puts the circle back where it was
            if (ev.key !== 'Escape' || !d?.on) return;
            ev.stopImmediatePropagation();
            try { btn.releasePointerCapture(1); } catch {}
            d = null; btn.classList.remove('dragging'); chatOver(-1, -1);
            chatBtnPut(); chatPair();
        }, true);
        btn.addEventListener('click', ev => { if (moved) { moved = false; ev.preventDefault(); return; } chat(); });
    }
    /* attached to the rail (the pill) or detached to its own circle: kept per browser; narrow screens always use the circle */
    const ATTK = 'hydra-chat-attached';
    let ATT = true;                                      // the rail is the chat's home unless the reader detached it
    try { ATT = hydraPrefs.get(ATTK) !== '0'; } catch {}
    const chatStrip = () => R.root().querySelector(':scope>.act-pill .strip');
    const chatPillEl = () => chatStrip()?.closest('.act-pill') || null;
    function chatSync() {
        if (!CH) return;
        const strip = chatStrip(), pillEl = strip?.closest('.act-pill'), att = ATT && live && !narrow() && !!strip;
        CH.docked = att;
        CH.btn.hidden = att;
        if (att) { if (CH.icon.parentNode !== pillEl) pillEl.append(CH.icon); }
        else CH.icon.remove();
        CH.pin.title = att ? 'Detach' : 'Dock';
        CH.pin.setAttribute('aria-label', CH.pin.title);
        CH.pin.innerHTML = SV(att ? PIN_OUT : PIN_SNAP, 14);
        if (!att) chatBtnPut();
        chatPair();
    }
    addEventListener('load', () => chatSync());                                          // B64: the window bar has mounted: keep the circle under it
    addEventListener('hydra-minirail-mode', () => { for (const x of document.querySelectorAll('.ch-drop')) x.classList.remove('ch-drop'); chatSync(); });   // B64: the rail moved into or out of the top bar
    const chatSet = on => { ATT = on; try { hydraPrefs.set(ATTK, on ? '1' : '0'); } catch {} };
    function chatDockIn() { chatSet(true); chatSync(); }
    function chatDetach(x, y) {
        const was = CH.icon.getBoundingClientRect(), p = chatPillEl()?.getBoundingClientRect();
        chatSet(false);
        chatSync();
        if (x == null) { x = was.left + was.width / 2 - CS / 2; y = (p ? p.top : was.top) - CS - GAPW; }
        const at = chatBtnPut(x, y);
        CH.at = at.slice();
        try { hydraPrefs.set(CPOS, JSON.stringify(CH.at)); } catch {}
        chatPair();
    }
    /* the pill as a drop target while the circle is dragged over it */
    function chatOver(x, y) {
        const p = narrow() ? null : chatPillEl();
        let over = false;
        if (p) {                                                                  // the whole rail (the + and its pill), with room to spare
            const rs = [...R.root().querySelectorAll(':scope>button, :scope>.act-pill')].map(e => e.getBoundingClientRect()).filter(r => r.width);
            const l = Math.min(...rs.map(r => r.left)), t = Math.min(...rs.map(r => r.top)), rt = Math.max(...rs.map(r => r.right)), b = Math.max(...rs.map(r => r.bottom));
            over = x >= l - 24 && x <= rt + 24 && y >= t - 24 && y <= b + 24;
            if (x >= 0 && R.embedded() && R.topZone(y)) over = true;                            // B64: the rail stands in the top bar: let go anywhere in the bar
        }
        p?.classList.toggle('ch-drop', over);
        return over;
    }
    /* the icon in the pill: a press opens the chat; a drag of more than 24px pulls it out as its circle */
    function chatIconDrag(icon) {
        let g = null, moved = false;
        icon.addEventListener('pointerdown', ev => {
            if (ev.button !== 0) return;
            moved = false;
            g = {x: ev.clientX, y: ev.clientY};
            try { icon.setPointerCapture(ev.pointerId); } catch {}
        });
        icon.addEventListener('pointermove', ev => {
            if (!g || Math.hypot(ev.clientX - g.x, ev.clientY - g.y) <= 24) return;
            g = null; moved = true;
            chatDetach(ev.clientX - CS / 2, ev.clientY - CS / 2);
            CH.grab(ev);
        });
        const end = () => { g = null; };
        icon.addEventListener('pointerup', end);
        icon.addEventListener('pointercancel', end);
        icon.addEventListener('click', ev => { if (moved) { moved = false; ev.preventDefault(); return; } chat(); });
    }
    function chatFree(win, x, y) {
        const w = win.offsetWidth || 352, h = win.offsetHeight || 200;
        x = Math.max(EDGE, Math.min(x, innerWidth - w - EDGE));
        y = Math.max(EDGE, Math.min(y, innerHeight - Math.min(h, innerHeight - 16) - EDGE));
        win.classList.add('ch-free');
        win.style.left = Math.round(x) + 'px';
        win.style.top = Math.round(y) + 'px';
        return [Math.round(x), Math.round(y)];
    }
    function chatDrag(win) {
        const bar = win.querySelector('.vs-tabs');
        bar.classList.add('ch-handle');
        bar.title = 'Drag to move · double-click to pair';
        bar.addEventListener('pointerdown', ev => {
            if (ev.button !== 0 || ev.target.closest('.ch-tools') || narrow()) return;
            const r = win.getBoundingClientRect(), dx = ev.clientX - r.left, dy = ev.clientY - r.top;
            let moved = false, at = null;
            try { bar.setPointerCapture(ev.pointerId); } catch {}
            const mv = e => {
                if (!moved && Math.hypot(e.clientX - ev.clientX, e.clientY - ev.clientY) < 4) return;
                moved = true;
                at = chatFree(win, e.clientX - dx, e.clientY - dy);
            };
            const up = () => {
                bar.removeEventListener('pointermove', mv); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up);
                if (moved && at) try { hydraPrefs.set(POS, JSON.stringify(at)); } catch {}
            };
            bar.addEventListener('pointermove', mv); bar.addEventListener('pointerup', up); bar.addEventListener('pointercancel', up);
        });
        bar.addEventListener('dblclick', ev => {
            if (ev.target.closest('.ch-tools')) return;
            try { hydraPrefs.remove(POS); } catch {}
            win.classList.remove('ch-free');
            chatPair();
        });
    }
    /* the sheet's handle: a swipe down closes it */
    function chatSheetDrag(g) {
        g.addEventListener('pointerdown', ev => {
            const win = CH.win, y0 = ev.clientY;
            try { g.setPointerCapture(ev.pointerId); } catch {}
            win.classList.add('ch-pull');
            const mv = e => { win.style.transform = `translateY(${Math.max(0, e.clientY - y0)}px)`; };
            const up = e => {
                g.removeEventListener('pointermove', mv); g.removeEventListener('pointerup', up); g.removeEventListener('pointercancel', up);
                win.classList.remove('ch-pull');
                win.style.transform = '';
                if (e.clientY - y0 > 70) chatOff();
            };
            g.addEventListener('pointermove', mv); g.addEventListener('pointerup', up); g.addEventListener('pointercancel', up);
        });
    }
    /* a choice or a typed message: mine is kept at once, the reply shows three dots for at least half a second, then its text */
    async function chatAsk(shown, q) {
        const key = chatKey(), b = chatB();
        const mine = {w: 'me', t: shown};
        chatName();
        chatSave([...chatMsgs(), mine]);
        const posted = chatLog(mine);
        chatWait = key;
        chatDraw(true);
        const got = await Promise.all([
            fetch('/chat/reply?b=' + encodeURIComponent(b) + '&q=' + encodeURIComponent(q) + '&m=' + encodeURIComponent(pickNow('m')) + '&k=' + encodeURIComponent(pickNow('k'))).then(r => r.ok ? r.json() : null).catch(() => null),
            new Promise(r => setTimeout(r, 600))]).then(x => x[0]);
        const r = got || {text: 'No answer came back. Try again.', links: [], next: chatStart};
        if (chatWait === key) chatWait = null;
        const keep = chatKey() === key ? chatMsgs() : (() => { try { return JSON.parse(sessionStorage.getItem(key) || '[]'); } catch { return []; } })();
        const said = {w: 'reply', t: r.text, links: r.links || [], next: r.next || []};
        try { sessionStorage.setItem(key, JSON.stringify([...keep.map(m => typeof m === 'string' ? {w: 'me', t: m} : m), said].slice(-50))); } catch {}
        chatDraw();
        await posted;
        chatLog(said).then(() => { if (CH.attached) { CH.attached = false; chatAttMark(); } });
    }
    /* the log stays at the newest message unless the reader scrolled up (mine always brings it down) */
    function chatDraw(mine) {
        if (!CH) return;
        const msgs = chatMsgs();
        chatAttMark();
        const waiting = chatWait === chatKey();
        const last = [...msgs].reverse().find(m => m.w === 'reply');
        const names = (last && last.next && last.next.length) ? last.next : chatStart;
        const list = chatConvs(), cur = chatB();
        pickLoad();
        for (const v of CH.views) {
            v.enums.forEach(chatEnumFill);
            const stick = mine || v.key !== chatKey() || v.log.scrollHeight - v.log.scrollTop - v.log.clientHeight < 24;
            v.key = chatKey();
            const old = (CH.earlier || []).flatMap(e => e.msgs.map(m => mk('li', {class: (m.who === 'me' ? 'ch-me' : 'ch-reply') + ' ch-old'}, m.text)));
            const items = [...old, ...msgs.filter(m => m.w !== 'pick').map(m => {
                if (m.w === 'me') return mk('li', {class: 'ch-me'}, m.t);
                const li = mk('li', {class: 'ch-reply'}, m.t);
                for (const l of m.links || []) li.append(' ', mk('a', {href: l.href}, l.t));
                return li;
            })];
            if (waiting) {
                const d = mk('li', {class: 'ch-reply ch-wait', 'aria-label': 'Waiting for a reply', role: 'status'});
                d.innerHTML = '<i></i><i></i><i></i>';
                items.push(d);
            }
            v.log.replaceChildren(...items);
            v.choices.replaceChildren(...names.slice(0, 5).map(n => {
                const bt = mk('button', {type: 'button', class: 'ch-choice'}, n);
                bt.disabled = waiting;
                bt.onclick = () => chatAsk(n, n);
                return bt;
            }));
            v.convs.replaceChildren(...list.map(c => {
                const bt = mk('button', {type: 'button', class: 'ch-conv', 'aria-pressed': String(c.b === cur), title: c.label}, c.label);
                bt.onclick = () => { chatSel = c.b === ((C || PAGE)?.b || '') ? null : c.b; chatDraw(); chatHydrate(); };
                return bt;
            }));
            v.convs.hidden = list.length < 2;
            if (stick) v.log.scrollTop = v.log.scrollHeight;
        }
    }
    /* the right rail's Chat tab (viewside.js): the full chat in its container, the same conversation as the rail's */
    const chatMount = box => {
        if (!box) return;
        chatBuild();
        if (CH.views.some(v => v.box === box)) return;
        const v = chatPane();
        v.box = box;
        v.root = mk('div', {class: 'sg-chat ch-panel'}, v.convs, v.log, v.choices, v.compose);
        v.att.after(v.clr);                      // B161: Clear sits in the composer's foot row beside Attach, so the tab row is the same on every tab
        box.append(v.root);
        CH.views.push(v);
        chatDraw();
        chatHydrate();
    };
    const chatUnmount = box => {
        if (!CH) return;
        const v = CH.views.find(x => x.box === box);
        if (!v) return;
        CH.views.splice(CH.views.indexOf(v), 1);
        CH.atts.splice(CH.atts.indexOf(v.att), 1);
        v.root.remove();
        v.clr.remove();
    };
    window.HydraChat = {mount: chatMount, unmount: chatUnmount};
    const chatOn = () => !!(CH && CH.win.classList.contains('up'));
    const chatMark = on => { if (CH) for (const b of [CH.btn, CH.icon]) { b.setAttribute('aria-expanded', String(on)); b.classList.toggle('on', on); } chatUnder(); };
    /* narrow: the open sheet covers the foot of the screen, so the rail's + and pill step aside until it closes */
    const chatUnder = () => document.getElementById('hydra-act')?.classList.toggle('ch-under', !!(CH && chatOn() && narrow()));
    function chatOff() { if (chatOn()) R.hide(CH.win); }
    function chat() {
        chatBuild();
        if (chatOn()) { chatOff(); return; }
        chatSheet();
        R.show(CH.win, {keep: true, anchor: () => CH.docked ? null : CH.btn, free: () => narrow() || CH.win.classList.contains('ch-free'),
                        onclose: () => { chatMark(false); if (!CH.docked) chatBtnPut(); }});
        let at = null;
        try { at = JSON.parse(hydraPrefs.get(POS) || 'null'); } catch {}
        if (!narrow() && Array.isArray(at)) chatFree(CH.win, at[0], at[1]);
        chatDraw();
        chatHydrate();
        chatPair();
        chatMark(true);
        CH.open.hidden = !window.HydraRail?.show;
        CH.ta.focus({preventScroll: true});
    }
    /* the pill on a page that is not an entity's: the same two icons, each opening Find, folded away until the rail's main circle
       is hovered or pressed (CE3, minirail.js `fold`); the chat's icon after them stays */
    function chatPill() {
        if (!live) return;
        chatBuild();
        const theirs = [...R.root().querySelectorAll(':scope>.act-pill')].some(x => !x.classList.contains('act-chatpill'));
        if (theirs) { if (CH.mini) { const m = CH.mini; CH.mini = null; unpill(m); } return; }
        if (CH.mini?.isConnected) return;
        CH.mini = mk('div', {class: 'sg act-pill act-chatpill'}, mk('div', {class: 'strip'}, mk('div', {class: 'mr-fold'})));
        pill(CH.mini);
    }
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && chatOn()) chatOff(); });
    /* the entry the page is about, and the rail on every page */
    const start = () => {
        try { const j = document.getElementById('act-entry'); if (j) PAGE = fromData(JSON.parse(j.textContent)); } catch {}
        draw();
        if (live) chatBuild();
        if (C || PAGE) sgSync();  // an entry carried while the page was loading (Labels' focus), or the page's own entry: its pill too (AG2)
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
    return {
        carry(c) { C = c && c.t ? c : null; if (document.readyState !== 'loading') { draw(); sgSync(); } },
        tools(list) { T = list || []; if (document.readyState !== 'loading') draw(); },
        dock, undock, pill, unpill, refresh,
        item: addItem, items: () => ITEMS.map(({id, label, d}) => ({id, label, svg: SV(d, 17)})), itemList: () => itemList().map(x => x.id), itemMax: ITEM_MAX,   // Settings > Minirail
        choose: (title, find, pick) => choose(title, find || fetchFind, pick),
        rename: c => rename(c),
        docked: () => R.shown().filter(w => !w.classList.contains('ch-win')),
        close: () => R.close(),
        chat: () => chat(), chatOn: () => chatOn(), chatOff: () => chatOff(),
        /* B113: the taskbar's tray (Bar: Desktop) lists what the rail holds: the entity carried, its action items (the pill's own button when it has one),
           and the page's tools with Find; each {label, svg, run} */
        entity: () => { const c = C || PAGE; return c && c.b ? {b: c.b, t: c.t} : null; },
        actions: () => {
            if (!(C || PAGE)) return [];
            const all = [...itemList().filter(can), ...moreItems()].filter((it, i, a) => a.findIndex(x => x.id === it.id) === i);
            return all.map(it => ({label: it.label, svg: SV(it.d, 16), run: () => {
                const own = it.tab && R.root().querySelector(`:scope>.act-pill [data-tab="${it.tab}"]`);
                if (own) own.click(); else itemRun(it);
            }}));
        },
        plus: () => {
            const c = C || PAGE, ic = x => x instanceof Element ? x.outerHTML : (x || '');
            return [...T.map(t => ({label: t.label, svg: ic(t.ic), off: !!t.entry && !c?.b, run: () => t.onclick(c?.b || null)})),
                    ...finder(c).map(f => ({label: f.label, svg: ic(f.ic), run: f.onclick}))];
        },
        chatEls: () => CH ? {btn: CH.btn, icon: CH.icon, docked: CH.docked} : null,      // the bubble, attached and detached (notify.js badges both)
    };
})();
