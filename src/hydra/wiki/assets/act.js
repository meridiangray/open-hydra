/* act.js — what the mini rail (minirail.js) carries and the windows it opens (owner, 2026-11-19): an entry, its face or its
   type's icon, and what can be done with it: the entry selected in a chart, the entity a page is about (#act-entry,
   wiki/actdata.py), or one found with "Find an entity…"; the Suggestions pill and window of that entry (/suggest/<b>.band);
   Find, Rename, and the chat. Where any of it sits is minirail.js's alone.
     HydraAct.carry(c | null)        c = {b, t, k, face: Element | svg, acts: [{ic: Element | svg, label, href | onclick}]}
     HydraAct.tools(list)            [{ic, label, onclick(b), entry: true when it needs the entry carried}]
     HydraAct.dock(el), undock(el)   a window beside the rail, sliding up; sliding away (one window at a time)
     HydraAct.pill(el), unpill(el)   a small control kept beside the button
     HydraAct.choose(title, find, pick)  a window to find an entry: find(q) -> Promise<[{b, t, k}]>, pick(b)
     HydraAct.rename(c), refresh(b), docked(), close(), chat(direct), chatOn(), chatOff(), chatEls()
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
        const box = mk('div');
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
    const TABS3 = [   // the Suggestions pill's own three (wiki/suggestview.py TAB_LABEL, PATHS: lucide, ISC)
        ['Transform', '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/>'],
        ['Enrich', '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>'],
        ['Link', '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>']];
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
        pin.innerHTML = SV('<path d="M9 15l6 -6"/><path d="M11 6l.463 -.536a5 5 0 0 1 7.071 7.072l-.534 .464"/><path d="M13 18l-.397 .534a5.068 5.068 0 0 1 -7.127 0a4.972 4.972 0 0 1 0 -7.071l.524 -.463"/>', 14);
        pin.addEventListener('click', () => { if (CH.docked) chatDetach(); else chatDockIn(); });
        const open = mk('button', {type: 'button', class: 'ch-pin ch-open', title: 'Panel', 'aria-label': 'Panel', hidden: ''});
        open.innerHTML = SV('<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M15 4v16"/>', 14);
        open.addEventListener('click', () => { if (window.HydraRail?.show) { chatOff(); window.HydraRail.show('chat'); } });
        const icon = mk('button', {type: 'button', class: 'si sg-chat-btn', title: 'Chat', 'aria-label': 'Chat', 'aria-expanded': 'false'});
        icon.innerHTML = SV(CHATP, 17);
        const sep = mk('span', {class: 'sg-sep', 'aria-hidden': 'true'});
        const grab = mk('div', {class: 'ch-grab', 'aria-hidden': 'true'}, mk('i'));
        const win = mk('div', {class: 'sg sg-win sg-chat ch-win'}, grab,
                       mk('div', {class: 'drawer'}, mk('div', {class: 'vs-tabs', role: 'tablist'}, tab, mk('span', {class: 'ch-tools'}, v.clr, open, pin)),
                          v.convs, v.log, v.choices, v.compose));
        const btn = mk('button', {type: 'button', class: 'ch-btn', title: 'Chat', 'aria-label': 'Chat', 'aria-expanded': 'false'});
        btn.innerHTML = SV(CHATP, 24);
        Object.assign(CH, {win, ta: v.ta, pin, open, icon, sep, btn, docked: false, mini: null, earlier: [], attached: false, at: null, cur: null});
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
    const chatDefault = () => [R.side() === 'right' ? 16 : innerWidth - CS - 16, innerHeight - CS - 30];
    function chatClamp(x, y) {
        const px = narrow() ? innerWidth - CS - 12 : x;
        return [Math.round(clampN(px, EDGE, innerWidth - CS - EDGE)), Math.round(clampN(y, EDGE, innerHeight - CS - EDGE))];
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
        const strip = chatStrip(), att = ATT && live && !narrow() && !!strip;
        CH.docked = att;
        CH.btn.hidden = att;
        if (att) { if (CH.icon.parentNode !== strip) strip.append(CH.sep, CH.icon); }
        else { CH.sep.remove(); CH.icon.remove(); }
        CH.pin.title = att ? 'Detach' : 'Dock';
        CH.pin.setAttribute('aria-label', CH.pin.title);
        if (!att) chatBtnPut();
        chatPair();
    }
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
        if (p) { const r = p.getBoundingClientRect(); over = x >= r.left - 8 && x <= r.right + 8 && y >= r.top - 8 && y <= r.bottom + 8; }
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
        const side = box.closest('.vside')?.querySelector('.vs-tabs .vs-side');      // Clear joins the rail's own tools while Chat is open
        if (side) { v.clr.classList.add('sg-chat', 'vs-chclear'); side.before(v.clr); }
        else v.root.prepend(mk('div', {class: 'vs-head'}, mk('span', {class: 'grow'}), v.clr));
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
    function chat(direct) {
        chatBuild();
        if (chatOn()) { chatOff(); return; }
        if (!direct && window.HydraNotify?.menu()) return;              // something waits: its menu first (notify.js), the chat is its last row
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
    /* the pill on a page that is not an entity's: the same three icons, each opening Find, folded away until the rail's main circle
       is hovered or pressed (CE3, minirail.js `fold`); the chat's icon after them stays */
    function chatPill() {
        if (!live) return;
        chatBuild();
        const theirs = [...R.root().querySelectorAll(':scope>.act-pill')].some(x => !x.classList.contains('act-chatpill'));
        if (theirs) { if (CH.mini) { const m = CH.mini; CH.mini = null; unpill(m); } return; }
        if (CH.mini?.isConnected) return;
        const three = TABS3.map(([label, d]) => {
            const x = mk('button', {type: 'button', class: 'si', title: `${label}: pick an entity`, 'aria-label': label});
            x.innerHTML = SV(d, 16);
            x.onclick = () => choose('Find an entity', fetchFind, b2 => pickEntry(b2));
            return x;
        });
        CH.mini = mk('div', {class: 'sg act-pill act-chatpill'}, mk('div', {class: 'strip'}, mk('div', {class: 'mr-fold'}, ...three)));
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
        choose: (title, find, pick) => choose(title, find || fetchFind, pick),
        rename: c => rename(c),
        docked: () => R.shown().filter(w => !w.classList.contains('ch-win')),
        close: () => R.close(),
        chat: direct => chat(direct), chatOn: () => chatOn(), chatOff: () => chatOff(),
        chatEls: () => CH ? {btn: CH.btn, icon: CH.icon, docked: CH.docked} : null,      // the bubble, attached and detached (notify.js badges both)
    };
})();
