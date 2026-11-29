/* documents.js — the Documents page (wiki/pages/documentspage.py): the local sources as a list with a kind filter, and the one
   picked as a workbench: its crumb and icon buttons (Retrieve for Wikipedia), the step strip, and the Local tab (the retrieved
   text, the catalogue card on the right). The pick is kept in the address
   (#d=<entry>) and Esc lets it go. The right rail is the standard one (viewside.js). */
(function () {
const D = JSON.parse(document.getElementById('dc-data').textContent);
if (document.documentElement.getAttribute('data-wikipedia') === 'hide') {      /* B98: Settings > Wikipedia > Hide */
    D.docs = D.docs.filter(d => !d.iswp);
    D.kinds = D.kinds.filter(k => D.docs.some(d => d.k === k[0]));
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const $ = id => document.getElementById(id);
/* B127, B172: a Wikipedia document's first step is the pair Local | Original. Local is our version of the page: the archive's own sections for
   the entity the article is about (the entity page's views, drawn by the server). Original is Wikipedia's article, with its W mark. Kept per
   reader (hydra-doc-view); with Wikipedia hidden the documents are not listed. */
const view = d => !d.local ? 'wiki' : (() => { try {
    if (hydraPrefs.get('hydra-doc-view') == null && hydraPrefs.get('hydra-wpcard') === 'local') hydraPrefs.set('hydra-doc-view', 'local');      /* B141: the card's old switch pref, moved once */
    hydraPrefs.remove('hydra-wpcard');
    return hydraPrefs.get('hydra-doc-view') === 'local' ? 'local' : 'wiki'; } catch (x) { return 'wiki'; } })();
/* the first step of a Wikipedia document: Local (ours, only when an entity holds the article's Wikidata key) and Original (Wikipedia's) */
const pair = d => [...d.local ? [['local', 'Local', '']] : [], ['wiki', 'Original', D.icons.wikipedia]]
    .map(([v, t, ic]) => `<button type="button" class="dc-st dc-view ${!step && view(d) === v ? 'open' : ''}" data-v="${v}">${ic}${t}</button>`).join('');
const bar = document.querySelector('.dc-kinds');
let kind = 'all', cur = null, step = 0;      /* step: 0 the document (Local / Original for Wikipedia), 1 Text */
const ents = () => new Set(D.docs.find(d => d.b === cur)?.ents || []);   /* the entities whose records cite the picked source */
const side = HydraSide({el: document.querySelector('.vside'), key: 'dc:filter', nodes: D.nodes, links: [], sets: D.sets, conf: {hide: [], hide_links: []},
    colour: () => '#888', title: b => D.nodes[b]?.t, onchange: () => {}, list: (b, shows) => shows && (!cur || ents().has(b)), onfeature: f => { const n = D.nodes[f.b]; if (n) side.card({b: f.b, t: n.t, k: n.k, s: n.s}); }, onclose: () => {}});
const kindOf = k => D.kinds.find(x => x[0] === k);
const shown = () => D.docs.filter(d => kind === 'all' || d.k === kind);
function keep() { history.replaceState(null, '', location.pathname + location.search + (cur ? '#d=' + encodeURIComponent(cur) : '')); }
function rail() {
    bar.innerHTML = [['all', 'All', D.all], ...D.kinds].map(([k, l, svg]) => `<button type="button" role="tab" data-k="${esc(k)}" aria-selected="${k === kind}" title="${esc(l)}" aria-label="${esc(l)}">${svg}</button>`).join('');
    bar.querySelectorAll('button').forEach(b => b.onclick = () => { kind = b.dataset.k; rail(); list(); });
}
function list() {
    $('dc-rows').innerHTML = shown().map(d => `<button type="button" class="dc-row" data-b="${esc(d.b)}" aria-current="${d.b === cur}">
      <span class="ic">${d.ic}</span><span class="tx"><b title="${esc(d.t)}">${esc(d.t)}</b><i><em>${esc([d.outlet, d.date].filter(Boolean).join(' · '))}</em>${d.n ? `<span class="dc-n" title="Records citing it">${d.n}</span>` : ''}</i></span></button>`).join('');
    $('dc-rows').querySelectorAll('.dc-row').forEach(r => r.onclick = () => pick(r.dataset.b));
}
/* B176: a document's pills and tables are built on the server when it is opened (GET /documents/records), kept on d for the next time */
function records(d, w) {
    const show = () => {
        const main = w.querySelector('.dc-main');
        if (cur !== d.b || step || !main || !d.recs || main.querySelector('.xpanel')) return;
        main.insertAdjacentHTML('afterbegin', d.recs);
        try { hydraPanels(); hydraRefs(); } catch (x) { /* the views stay shown, one after another */ }
    };
    if (d.recs !== undefined) return show();
    d.recsp = d.recsp || fetch('/documents/records?b=' + encodeURIComponent(d.b), {headers: {'X-Hydra-Review': '1'}}).then(r => r.ok ? r.json() : {html: ''}).then(j => { d.recs = j.html || ''; }, () => { d.recs = ''; });
    d.recsp.then(show);
}
function work(d) {
    const w = $('dc-work');
    if (!d) { w.innerHTML = ''; return; }
    const k = kindOf(d.k);
    w.innerHTML = `<div class="dc-scroll"><div class="dc-float"><div class="dc-top"><div class="dc-crumbs"><a data-k="${esc(d.k)}">${esc(k ? k[1] : '')}</a>${d.site ? `<span title="${esc(d.site)}">${esc(d.site)}</span>` : ''}</div>
      ${ops(d)}</div>
      <h2 class="dc-title">${esc(d.t)}</h2>
      <ol class="dc-steps">${D.steps.map((s, i) => `<li>${i ? `<span class="arr">${D.icons['chevron-right']}</span>` : ''}${!i && d.wk === 'wikipedia' ? pair(d) : i < 2 ? `<button type="button" class="dc-st ${i === step ? 'open' : ''}" data-s="${i}">${s}</button>` : `<span class="dc-st todo">${s}</span>`}</li>`).join('')}</ol></div>
      
      <p class="dc-err" role="alert" hidden></p>
      ${step ? '<div class="dc-body"><div class="dc-main"><div class="dc-text" id="dc-text"></div></div></div>'
        : `<div class="dc-body" data-v="${view(d)}"><div class="dc-main">${d.recs || ''}${d.wp || ''}${d.local ? `<div class="wp-local">${d.local}</div>` : ''}</div>${d.card ? `<aside class="dc-card${d.cat ? ' cat' : ''}">${d.card}</aside>` : ''}</div>`}</div>`;
    w.querySelectorAll('.dc-st[data-s]').forEach(s => s.onclick = () => { if (+s.dataset.s !== step) { step = +s.dataset.s; cardOff(); work(d); } });
    if (step) d.drawn = text(d);
    else if (d.local || d.recs) { try { hydraPanels(); hydraRefs(); } catch (x) { /* the views stay shown, one after another */ } }
    else if (!d.wk && d.ents.length) records(d, w);
    w.querySelectorAll('.dc-view').forEach(b => b.onclick = () => {
        try { b.dataset.v === 'local' ? hydraPrefs.set('hydra-doc-view', 'local') : hydraPrefs.remove('hydra-doc-view'); } catch (x) { /* kept for this page only */ }
        step = 0; cardOff(); work(d);
        document.dispatchEvent(new Event('hydra:doc-view'));
    });
    const a = w.querySelector('.dc-crumbs a');
    if (a) a.onclick = () => { kind = d.k; rail(); list(); };
    const pull = w.querySelector('.dc-pull');
    if (pull) pull.onclick = () => retrieve(d, pull);
    w.querySelector('.dc-scroll').scrollTop = 0;
}
/* B127: a Wikipedia note's marker, its back-links and the Local view's citation marks scroll to their place in the pane; the address keeps its #d= */
$('dc-work').addEventListener('click', ev => {
    const a = ev.target.closest && ev.target.closest('a[href^="#wpn-"], a[href^="#wpr-"], a[href^="#cite-"]');
    const t = a && document.getElementById(decodeURIComponent(a.getAttribute('href').slice(1)));
    if (!t) return;
    ev.preventDefault();
    t.scrollIntoView({block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
    const hit = t.closest('li') || t;
    hit.classList.remove('wp-hit'); void hit.offsetWidth; hit.classList.add('wp-hit');
    setTimeout(() => hit.classList.remove('wp-hit'), 1800);
});
/* B124: the card (portrait + infobox) sticks while the text scrolls; when it is taller than the panel, its stick point moves up
   by the excess, so scrolling brings its bottom into view before it lets go */
const fitRO = new ResizeObserver(() => fitCard());
function fitCard() {
    const w = $('dc-work'), sc = w.querySelector('.dc-scroll'), c = w.querySelector('.dc-card');
    if (!sc || !c) return;
    fitRO.disconnect(); fitRO.observe(c); fitRO.observe(sc);
    const room = sc.clientHeight - c.offsetHeight - 12;
    c.style.top = room < 12 ? room + 'px' : '';
}
new MutationObserver(fitCard).observe($('dc-work'), {childList: true, subtree: true});
$('dc-work').addEventListener('load', fitCard, true);
$('dc-work').addEventListener('click', () => setTimeout(fitCard, 0));
/* the toolbar, one group, one order: Retrieve (Wikipedia), the source's archive app, the photo app, the original link. Highlights
   are CSS (html[data-doc-hl]); the link is hidden by html[data-doc-link=0] and by Hyperlinks: Hide. An app with nowhere to go is
   dimmed and disabled; its title says what it would open and why it cannot. */
function ops(d) {
    const parts = [];
    if (d.pull) parts.push(`<button type="button" class="dc-ib dc-pull" title="${d.wp ? 'Retrieve again' : 'Retrieve'}" aria-label="${d.wp ? 'Retrieve again' : 'Retrieve'}">${D.icons.retrieve}</button>`);
    for (const a of [d.app || {}, d.photo || {}]) {
        if (!a.k) continue;
        const t = a.href ? 'Open in ' + a.n : `Open in ${a.n}: ${a.why}`;
        parts.push(a.href ? `<a class="dc-ib dc-app hl" href="${esc(a.href)}" title="${esc(t)}" aria-label="${esc(t)}">${D.apps[a.k]}</a>`
            : `<button type="button" class="dc-ib dc-app hl" disabled title="${esc(t)}" aria-label="${esc(t)}">${D.apps[a.k]}</button>`);
    }
    if (d.url) parts.push(`<a class="dc-ib dc-link hl" href="${esc(d.url)}" target="_blank" rel="noopener noreferrer" title="The original" aria-label="The original">${D.icons.link}</a>`);
    return parts.length ? `<div class="dc-ops" role="toolbar" aria-label="Source">${parts.join('')}</div>` : '';
}
/* Retrieve: a POST on the person's click starts the job; GET /documents/progress follows it (steps done / total) and the ring fills.
   The answer is kept on the document and the middle drawn again. */
const H = {'X-Hydra-Review': '1'};
async function retrieve(d, btn) {
    const err = $('dc-work').querySelector('.dc-err');
    err.hidden = true;
    btn.disabled = true; btn.setAttribute('aria-busy', 'true');
    const ring = HydraRing.attach(btn, {check: D.icons.check});
    ring.set(null);
    try {
        const r = await fetch('/documents/retrieve', {method: 'POST', headers: {'Content-Type': 'application/json', ...H}, body: JSON.stringify({b: d.b})});
        const job = await r.json().catch(() => ({}));
        if (!r.ok || !job.job) throw new Error(job.error || 'Could not retrieve it.');
        for (let got; ;) {
            got = await fetch('/documents/progress?job=' + encodeURIComponent(job.job), {headers: H, cache: 'no-store'}).then(x => x.json()).catch(() => ({state: 'failed'}));
            if (got.state === 'running') { ring.set(got.total ? got.done / got.total : null); await new Promise(f => setTimeout(f, 300)); continue; }
            if (got.state !== 'done' || !got.html) throw new Error(got.error || 'Could not retrieve it.');
            d.wp = got.html;
            d.local = got.local || '';
            ring.set(1);
            await ring.done();
            break;
        }
        if (cur === d.b) work(d);
    } catch (x) {
        ring.fail();
        if (cur !== d.b) return;
        btn.disabled = false; btn.removeAttribute('aria-busy');
        err.textContent = x.message || 'Could not retrieve it.'; err.hidden = false;
    }
}
/* B82: the Text step. The kept text comes from GET /documents/text on the first open of the step; it is drawn as one <p> per line, each
   built from the raw text by offset (every piece escaped), so markup never moves an offset. A cited quote is a <mark> over its exact
   [s, e); where marks overlap the line is cut at every edge and each piece names all the marks it lies in (data-m). Lines are drawn in
   slices of about 10 ms, the first screen at once; a locate draws up to the wanted offset first. */
const mex = s => String(s ?? '').replace(/[&<>]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]));
const pc = (s, flow) => mex(flow ? s.replace(/\n/g, ' ') : s);          /* a hard-wrapped paragraph flows: each newline becomes one space, so no offset moves */
function paras(t) {                                                    /* [start, end, flow] per paragraph: blank-line separated, a very long one cut at a newline */
    const out = [], re = /\S[\s\S]*?(?=\n[ \t]*\n|\s*$)/g;
    for (let m; (m = re.exec(t));) {
        let s = m.index; const e = s + m[0].length;
        while (e - s > 6000) { const i = t.indexOf('\n', s + 6000); if (i < 0 || i >= e) break; out.push([s, i]); s = i + 1; }
        out.push([s, e]);
    }
    for (const p of out) { const ls = t.slice(p[0], p[1]).split('\n'); p[2] = ls.length > 1 && ls.slice(0, -1).every(l => l.length >= 35); }
    return out;
}
let card = null, pinned = false;
function cardOff() { if (card) { card.remove(); card = null; } pinned = false; }
function cardOn(el, keep) {
    const d = D.docs.find(x => x.b === cur), T = d && d.txt;
    if (!T) return;
    cardOff();
    pinned = keep;
    card = document.createElement('div');
    card.className = 'dc-mcard' + (keep ? ' pin' : '');
    card.setAttribute('role', 'dialog');
    card.innerHTML = el.dataset.m.split(' ').map(i => {
        const m = T.marks[+i], r = T.records[m.r] || {};
        return `<div class="dc-mrec" data-r="${esc(m.r)}"><b>${r.h ? `<a href="${esc(r.h)}">${esc(r.t)}</a>` : esc(r.t || m.r)}</b><i>${esc([r.k, m.f && m.f[0].toUpperCase() + m.f.slice(1)].filter(Boolean).join(' · '))}</i></div>`;
    }).join('');
    document.body.appendChild(card);
    const a = el.getBoundingClientRect(), c = card.getBoundingClientRect();
    card.style.left = Math.max(8, Math.min(a.left, innerWidth - c.width - 8)) + 'px';
    card.style.top = (a.bottom + c.height + 12 > innerHeight && a.top > c.height + 12 ? a.top - c.height - 6 : a.bottom + 6) + 'px';
}
const marked = (b, record) => document.dispatchEvent(new CustomEvent('hydra:doc-mark', {detail: {b, record}}));
function lineHtml(T, st, s, e, flow) {
    const M = T.marks, t = T.text;
    let pg = '';
    while (st.pi < T.pages.length && T.pages[st.pi].s < e) { if (T.pages[st.pi].s >= st.pe) pg = `<span class="dc-pg">p. ${esc(T.pages[st.pi].p)}</span>`; st.pi++; }
    st.pe = e;
    while (st.mi < M.length && M[st.mi].s < e) st.live.push(st.mi++);
    st.live = st.live.filter(i => M[i].e > s);
    let h;
    if (!st.live.length) h = pc(t.slice(s, e), flow);
    else {
        const pts = [...new Set([s, e, ...st.live.flatMap(i => [M[i].s, M[i].e]).filter(x => x > s && x < e)])].sort((a, b) => a - b);
        h = '';
        for (let k = 0; k + 1 < pts.length; k++) {
            const a = pts[k], z = pts[k + 1], on = st.live.filter(i => M[i].s <= a && M[i].e >= z);
            h += on.length ? `<mark class="c-${esc(M[on[0]].c)}${on.every(i => M[i].q) ? ' q' : ''}" tabindex="0" data-s="${a}" data-e="${z}" data-m="${on.join(' ')}">${pc(t.slice(a, z), flow)}</mark>` : pc(t.slice(a, z), flow);
        }
    }
    return `${pg}<p class="dc-ln" data-i="${st.n}">${h}</p>`;
}
function draw(d, box) {
    const T = d.txt, lines = paras(T.text);
    const st = {n: 0, mi: 0, pi: 0, pe: 0, live: []};
    d.lines = lines;
    const fill = (ms, upto) => {
        const t0 = performance.now();
        let h = '';
        while (st.n < lines.length && (upto != null ? lines[st.n][0] <= upto : performance.now() - t0 < ms)) { h += lineHtml(T, st, ...lines[st.n]); st.n++; }
        if (h) box.insertAdjacentHTML('beforeend', h);
    };
    d.fill = upto => { if ($('dc-text') === box) fill(0, upto); };
    fill(30); performance.mark('dc-text-first');
    const more = () => { if ($('dc-text') !== box || st.n >= lines.length) { performance.mark('dc-text-done'); return; } fill(10); setTimeout(more, 0); };
    setTimeout(more, 0);
}
async function text(d) {
    const box = $('dc-text'), err = $('dc-work').querySelector('.dc-err');
    performance.mark('dc-text-open');
    try {
        if (!d.txt) {
            d.txtp = d.txtp || fetch('/documents/text?b=' + encodeURIComponent(d.b), {headers: {'X-Hydra-Review': '1'}}).then(r => r.ok ? r.json() : Promise.reject(new Error('Could not load the text.')));
            d.txt = await d.txtp;
        }
    } catch (x) {
        d.txtp = null;
        if (cur === d.b && step === 1 && $('dc-text') === box) { err.textContent = x.message || 'Could not load the text.'; err.hidden = false; }
        return;
    }
    if (cur !== d.b || step !== 1 || $('dc-text') !== box) return;
    draw(d, box);
}
function seg(box, d, at, record) {
    d.fill(at);
    const lines = d.lines;
    let lo = 0, hi = lines.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (lines[m][0] <= at) lo = m; else hi = m - 1; }
    const p = box.querySelector(`p[data-i="${lo}"]`);
    const ms = p ? [...p.querySelectorAll('mark')].filter(x => +x.dataset.s <= at && +x.dataset.e > at) : [];
    return ms.find(x => x.dataset.m.split(' ').some(i => d.txt.marks[+i].r === record)) || ms[0] || p;
}
document.addEventListener('hydra:doc-locate', async ev => {
    const {b, record, at} = ev.detail || {}, d = D.docs.find(x => x.b === b);
    if (!d) return;
    if (cur !== b || step !== 1) { step = 1; cardOff(); if (cur === b) work(d); else pick(b); }
    await d.drawn;
    const box = $('dc-text');
    if (!box || cur !== b || !d.txt) return;
    const m0 = d.txt.marks.find(m => m.r === record && !m.q) || d.txt.marks.find(m => m.r === record);
    const off = Array.isArray(at) ? at[0] : m0 ? m0.s : null;
    if (off == null) return;
    const el = seg(box, d, off, record);
    if (!el) return;
    const go = () => el.scrollIntoView({block: 'center'});
    go(); requestAnimationFrame(go); setTimeout(go, 200);
    el.classList.remove('fl'); void el.offsetWidth; el.classList.add('fl');
    setTimeout(() => el.classList.remove('fl'), 1600);
});
document.addEventListener('mouseover', ev => { const m = ev.target.closest && ev.target.closest('#dc-text mark'); if (m && !pinned) cardOn(m, false); });
document.addEventListener('mouseout', ev => { if (!pinned && ev.target.closest && ev.target.closest('#dc-text mark')) cardOff(); });
document.addEventListener('click', ev => {
    const m = ev.target.closest && ev.target.closest('#dc-text mark'), r = ev.target.closest && ev.target.closest('.dc-mcard .dc-mrec');
    if (r && !ev.target.closest('a')) marked(cur, r.dataset.r);
    else if (m) { cardOn(m, true); marked(cur, D.docs.find(x => x.b === cur).txt.marks[+m.dataset.m.split(' ')[0]].r); }
    else if (!r) cardOff();
});
document.addEventListener('keydown', ev => {      /* capture: Esc closes the card before it lets the document go */
    if (ev.key === 'Escape' && card) { cardOff(); ev.preventDefault(); }
    else if (ev.key === 'Enter' && ev.target.matches && ev.target.matches('#dc-text mark')) { ev.preventDefault(); ev.target.click(); }
}, true);
function pick(b) {
    cur = D.docs.some(d => d.b === b) ? b : null;
    document.querySelectorAll('.dc-row').forEach(r => r.setAttribute('aria-current', String(r.dataset.b === cur)));
    work(D.docs.find(d => d.b === cur));
    side.redraw();
    keep();
}
document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && cur && !ev.defaultPrevented && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '')) pick(null);
});
/* B118: the list folds to a thin strip (the button and the kind icons); kept per reader (hydra-doc-list) */
const wrap = document.querySelector('.dc-wrap'), fb = $('dc-fold');
function folded(on, keepIt) {
    wrap.classList.toggle('dc-folded', on);
    const t = on ? 'Unfold the list' : 'Fold the list';
    fb.innerHTML = on ? D.icons.unfold : D.icons.fold;
    fb.setAttribute('aria-expanded', String(!on)); fb.setAttribute('aria-label', t); fb.title = t;
    if (keepIt) try { on ? hydraPrefs.set('hydra-doc-list', '1') : hydraPrefs.remove('hydra-doc-list'); } catch {}
    dispatchEvent(new Event('resize'));
}
fb.onclick = () => folded(!wrap.classList.contains('dc-folded'), true);
document.addEventListener('keydown', ev => {
    if (ev.key !== '[' || ev.ctrlKey || ev.metaKey || ev.altKey || ev.defaultPrevented) return;
    const t = document.activeElement;
    if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    fb.click();
});
try { folded(hydraPrefs.get('hydra-doc-list') === '1', false); } catch { folded(false, false); }
const m = /#d=([^&]+)/.exec(location.hash);
const start = m && D.docs.find(d => d.b === decodeURIComponent(m[1])) || null;
if (start) kind = 'all';
rail(); list();
pick(start ? start.b : shown()[0]?.b);
})();
