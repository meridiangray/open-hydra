/* bazaar.js — the Bazaar (wiki/bazaar.py builds the data): one small widget per package, shelved by row (`p.lanes`, from bazaar.py; the chips pick which rows show: Themes, Icon sets,
   Insignia, Archetypes, Symbology, Reference layers, Geographic contexts) under a Featured row, a Themes view of its own, and a
   detail sheet on click. Get adds
   the package to THIS archive (bytes into the machine store, a line in the archive's lock); Remove takes the line out.
   With no archive open the page only browses. State rides in the URL hash (c, q, open). */
(() => {
let M = JSON.parse(document.getElementById('bz-data').textContent);
const LIVE = !!window.BZ_LIVE, root = document.getElementById('bz');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const COLOUR = /^[#\w(),.%\s-]+$/, FONT = /^[\w\s,'"-]+$/;
let err = '', busy = '', srcOpen = false;
const view = {c: 'all', q: '', open: '', lanes: [], set: 'kind'};
const LANES_KEY = 'hydra-bazaar-lanes';
const post = async (path, body) => {
    const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'The request failed');
    return d;
};
const readHash = () => {
    const h = new URLSearchParams(location.hash.slice(1));
    view.c = h.get('c') || 'all'; view.q = h.get('q') || ''; view.open = h.get('open') || '';
};
// the rows shown at once: one set of rows at a time (Kind or Subject), then the chips pick which of its rows show; both kept per reader (uiprefs); none chosen = every row
const theSet = () => M.sets.find(x => x.id === view.set) || M.sets[0];
const setLanes = () => theSet().lanes.filter(c => c.id !== 'theme');
const inLane = (p, id) => (p[theSet().key] || []).includes(id);
const saveLanes = () => { try { view.lanes.length || view.set !== 'kind' ? hydraPrefs.set(LANES_KEY, JSON.stringify({set: view.set, lanes: view.lanes})) : hydraPrefs.remove(LANES_KEY); } catch {} };
const keepLanes = l => { view.lanes = l; saveLanes(); };
const readLanes = () => { try { const d = JSON.parse(hydraPrefs.get(LANES_KEY) || '{}'), l = Array.isArray(d) ? d : d.lanes; view.set = M.sets.some(x => x.id === d.set) ? d.set : 'kind'; view.lanes = Array.isArray(l) ? l.filter(id => setLanes().some(c => c.id === id)) : []; } catch { view.lanes = []; } };
const writeHash = () => {
    const h = new URLSearchParams();
    if (view.c !== 'all') h.set('c', view.c);
    if (view.q) h.set('q', view.q);
    if (view.open) h.set('open', view.open);
    history.replaceState(null, '', location.pathname + location.search + (h.toString() ? '#' + h : ''));
};
const dark = () => { const m = document.documentElement.dataset.mode; return m === 'dark' || (m !== 'light' && matchMedia('(prefers-color-scheme:dark)').matches); };
const catLabel = id => (M.categories.find(c => c.id === id) || {label: id}).label;
const KIND = {theme: 'Theme', icons: 'Icon set', symbology: 'Symbology', archetypes: 'Archetypes', 'reference-layers': 'Reference layers', 'geographic-context': 'Geographic context'};
const bytes = n => !n ? '' : n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1024 / 1024).toFixed(1) + ' MB';
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const title = p => {
    if (p.title) return p.title;
    const ts = p.art.themes || [];
    if (p.category === 'theme' && ts.length === 1) return ts[0].label;
    return cap(p.name.split('/')[1].replace(/^(theme|icons?|context)-/, '').replace(/-/g, ' '));
};
const lic = l => l.replace(/^CC-BY-(\d\.\d)$/, 'CC BY $1').replace(/^CC0-1\.0$/, 'CC0').replace(/-(only|or-later)$/, '');
const licText = p => lic(p.licence[0]);
const installed = p => p.installed.length > 0;
const isUpdate = p => installed(p) && p.update;
const matches = p => {
    if (view.c === 'installed' && !installed(p)) return false;
    if (view.c === 'all' && p.lanes.every(l => l === 'theme')) return false;
    if (view.c === 'theme' && !p.lanes.includes('theme')) return false;
    if (view.c !== 'theme' && view.lanes.length && !view.lanes.some(l => inLane(p, l))) return false;
    if (view.c !== 'theme' && view.c !== 'installed' && view.set !== 'kind' && !(p.subjects || []).length) return false;
    const q = view.q.trim().toLowerCase();
    if (!q) return true;
    return q.split(/\s+/).every(w => [p.name, title(p), p.summary, p.description, p.publisher, ...p.lanes.map(catLabel), ...(p.subjects || []), ...p.tags, ...p.provides].join(' ').toLowerCase().includes(w));
};

/* ---- art ---- */
const pal = (t, mode) => (mode === 'dark' && t.dark) ? t.dark : t.light;
const vars = (p, keys) => keys.map(([k, v]) => p[k] && (COLOUR.test(p[k]) || FONT.test(p[k])) ? `--${v}:${esc(p[k])};` : '').join('');
const MOCKVARS = [['bg', 'm-bg'], ['ink', 'm-ink'], ['muted', 'm-muted'], ['line', 'm-line'], ['soft', 'm-soft'], ['panel', 'm-panel'],
    ['head', 'm-head'], ['headink', 'm-headink'], ['link', 'm-link'], ['accent', 'm-accent'], ['accent2', 'm-accent2'], ['chip', 'm-chip'],
    ['tint', 'm-tint'], ['red', 'm-red'], ['serif', 'm-serif'], ['sans', 'm-sans'], ['radius', 'm-radius']];
/* a theme's page, as a small mock (the sheet) */
const mock = (t, mode) => `<div class=bz-mock style="${vars(pal(t, mode), MOCKVARS)}">
    <div class=m-head><b></b><span></span><span></span></div>
    <div class=m-body><div class=m-rail><i class=on></i><i></i><i></i><i></i></div>
    <div class=m-page><h4>Aa</h4><div class=m-row><span class=m-chip>Chip</span><span class=m-link>Link</span></div><u></u><u></u><u class=s></u></div></div>
    <div class=m-sw>${['bg', 'soft', 'line', 'muted', 'ink', 'link', 'accent', 'accent2', 'red'].map(k => `<i style="background:var(--m-${k})"></i>`).join('')}</div></div>`;
/* widget: five main colours as a strip, and "Aa" in its heading font on its own ground and ink */
const themeArt = t => {
    const c = pal(t, dark() ? 'dark' : 'light');
    return `<div class=bz-th style="${vars(c, MOCKVARS)}"><span class=aa>Aa</span>
        <div class=strip>${['bg', 'ink', 'link', 'accent', 'accent2'].map(k => `<i style="background:var(--m-${k})"></i>`).join('')}</div></div>`;
};
const iconTiles = (p, n) => (p.art.icons || []).filter(i => i.svg).slice(0, n).map(i => `<span class=bz-ic title="${esc(i.name)}">${i.svg}</span>`).join('');
const label = tok => M.labels[tok] || cap(tok.replace(/-/g, ' '));
const symbChips = (p, n) => {
    const icons = p.art.icons || [];
    const toks = [...new Set([...(p.art.rules || []).map(r => r.badge), ...icons.map(i => i.name)])].slice(0, n);
    return toks.map(t => `<span class="badge hint">${(icons.find(i => i.name === t) || {}).svg || M.ico[t] || ''}${esc(label(t))}</span>`).join('');
};
const GLYPH = {
    point: '<circle cx=12 cy=12 r=5 fill=currentColor stroke=none />',
    line: '<polyline points="4,19 9,8 15,15 20,5" fill=none /><circle cx=4 cy=19 r=1.6 fill=currentColor /><circle cx=20 cy=5 r=1.6 fill=currentColor />',
    polygon: '<polygon points="5,6 19,8 17,19 6,17" fill=currentColor fill-opacity=.18 />',
};
const glyph = g => GLYPH[g] ? `<span class=bz-gl title="${esc(g === 'polygon' ? 'area' : g)}"><svg viewBox="0 0 24 24" stroke=currentColor stroke-width=2 stroke-linecap=round stroke-linejoin=round aria-hidden=true>${GLYPH[g]}</svg></span>` : '';
const archArt = (p, many) => {
    const rows = p.art.archetypes || [];
    const first = rows.find(a => a.geometry) || rows[0];
    if (!first) return '';
    return (many ? rows.slice(0, 8) : [first]).map(a => `<div class=bz-ar style="--k:${COLOUR.test(a.colour) ? esc(a.colour) : 'var(--accent)'}">
        <span class=bz-ah><span class=bz-ai>${M.ico[a.icon] || ''}</span>${glyph(a.geometry)}</span>
        <span class=bz-fs>${a.fields.map(f => `<span class=bz-chip>${esc(f)}</span>`).join('')}</span></div>`).join('');
};
const geoArt = p => `<svg class=bz-world viewBox="0 0 360 150" preserveAspectRatio="xMidYMid slice" aria-hidden=true>${p.art.outline ? `<path d="${esc(p.art.outline)}"/>` : ''}</svg>`
    + ((p.art.geo || []).some(g => g.critical) ? '<span class=bz-crit>Critical</span>' : '');
/* a context's region: each of its own layers as one path in a box, the coarsest drawn heaviest */
const regionArt = p => `<svg class="bz-world bz-region" viewBox="0 0 360 150" preserveAspectRatio="xMidYMid meet" aria-hidden=true>${p.art.region.map((d, i) => `<path class="l${i}" d="${esc(d)}"/>`).join('')}</svg>`;
/* on the art itself: Change cover (and Reset cover when the person set one), shown on hover or focus */
const coverBtns = p => !LIVE ? '' : `<span class=bz-cv>
    <button type=button class=bz-cvb data-pick="${esc(p.name)}" title="Change cover" aria-label="Change cover">${M.icons.image}</button>
    ${p.cover ? `<button type=button class=bz-cvb data-reset="${esc(p.name)}" title="Reset cover" aria-label="Reset cover">${M.icons.x}</button>` : ''}
    <input type=file accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml" data-cover="${esc(p.name)}" hidden tabindex=-1></span>`;
const art = (p, big) => {
    const a = p.art, k = p.category;
    let inner = '', kind = k;
    const cover = p.cover || (a.card && a.card.cover);
    if (cover) { inner = `<img src="${esc(cover)}" alt="">`; kind = 'image'; }
    else if (a.image) { inner = `<img src="${esc(a.image)}" alt="">`; kind = 'image'; }
    else if (k === 'theme' && a.themes && a.themes.length) {
        const t = a.themes[0];
        inner = big ? (t.dark ? `<div class=bz-duo>${mock(t, 'light')}${mock(t, 'dark')}</div>` : mock(t, 'light')) : themeArt(t);
    }
    else if (k === 'icons' || (k === 'symbology' && iconTiles(p, 1))) inner = `<div class=bz-tiles>${iconTiles(p, big ? 99 : 9)}</div>`;   /* B92: a symbology package that ships icons shows them, as an icon set does; its badge rules are in the files below */
    else if (k === 'symbology') inner = `<div class=bz-chips>${symbChips(p, big ? 12 : 3)}</div>`;
    else if (k === 'archetypes') inner = `<div class="bz-ars${big ? ' many' : ''}">${archArt(p, big)}</div>`;
    else if (k === 'reference-layers') inner = geoArt(p);
    else if (k === 'geographic-context' && (a.region || []).length) inner = regionArt(p);
    if (!inner) inner = `<div class=bz-blank>${M.icons[p.provides[0]] || ''}</div>`;
    const acc = a.card && a.card.accent && COLOUR.test(a.card.accent) ? ` style="--acc:${esc(a.card.accent)}"` : '';
    return `<div class="bz-art k-${kind}${big ? ' big' : ''}${acc ? ' acc' : ''}"${acc}>${inner}${coverBtns(p)}</div>`;
};

/* ---- widgets ---- */
const tag = p => `<span class=bz-lic title="${esc(p.licence.join(', '))}">${esc(licText(p))}</span>`;
const get = (p, big) => {
    if (!LIVE) return '';
    if (busy === p.name) return `<button type=button class="bz-btn" disabled>${isUpdate(p) ? 'Updating' : installed(p) ? 'Removing' : 'Getting'}</button>`;
    if (isUpdate(p)) return `<button type=button class="bz-btn primary" data-a=install data-n="${esc(p.name)}">Update</button>`;
    if (installed(p)) return big ? `<button type=button class=bz-btn data-a=remove data-n="${esc(p.name)}">Remove</button>` : `<span class=bz-in>${M.icons.check}In this archive</span>`;
    if (p.included) return `<span class=bz-in>${M.icons.check}Included</span>`;
    return `<button type=button class="bz-btn primary" data-a=install data-n="${esc(p.name)}">Get</button>`;
};
const widget = p => `<article class=bz-w data-open="${esc(p.name)}" tabindex=0 aria-label="${esc(title(p))}">
    ${art(p)}<div class=bz-info><h3>${esc(title(p))}</h3><div class=bz-by>${esc(p.publisher)}</div>
    ${p.art.card && p.art.card.tagline ? `<div class=bz-tl>${esc(p.art.card.tagline)}</div>` : ''}<div class=bz-foot>${tag(p)}${get(p)}</div></div></article>`;

/* ---- header ---- */
const drawHead = () => {
    const chip = (id, label) => `<button type=button class="bz-cat${(id === 'all' ? view.c === 'all' && !view.lanes.length : view.c === id) ? ' on' : ''}" data-c="${id}">${esc(label)}</button>`;
    const lane = c => `<button type=button class="bz-cat${view.c !== 'theme' && view.lanes.includes(c.id) ? ' on' : ''}" data-lane="${c.id}" aria-pressed="${view.c !== 'theme' && view.lanes.includes(c.id)}">${esc(c.label)}</button>`;
    document.getElementById('bz-head').innerHTML = `<div class=bz-top><h1>Bazaar</h1>
        <label class=bz-search>${M.icons.search}<input type=search id=bz-q value="${esc(view.q)}" placeholder="Search" aria-label="Search the Bazaar" autocomplete=off></label>
        <button type=button class="bz-gear${srcOpen ? ' on' : ''}" data-src=1 aria-label="Sources" title="Sources">${M.icons.gear}</button></div>
        <div class="bz-cats bz-sets" role=group aria-label="Group by">${M.sets.map(x => `<button type=button class="bz-cat${view.set === x.id ? ' on' : ''}" data-set="${x.id}">${esc(x.label)}</button>`).join('')}</div>
        <div class=bz-cats>${chip('all', 'All')}${setLanes().filter(c => M.packages.some(p => inLane(p, c.id))).map(lane).join('')}${M.archive ? `<span class=bz-sep></span>${chip('installed', 'Active packages')}` : ''}<button type=button class="bz-cat bz-themes${view.c === 'theme' ? ' on' : ''}" data-c="${view.c === 'theme' ? 'all' : 'theme'}">Themes</button></div>
        ${srcOpen ? sources() : ''}`;
};
const sources = () => `<div class=bz-src>
    <ul>${M.registries.map(r => `<li><code>${esc(r.name)}</code>${LIVE && !r.builtin ? `<button type=button class=bz-x data-rm="${esc(r.path)}" aria-label="Remove source">${M.icons.x}</button>` : ''}</li>`).join('')}</ul>
    ${LIVE ? '<form class=bz-add><input name=r placeholder="Folder or https:// address" aria-label="Source"><button type=submit class=bz-btn>Add</button></form>' : ''}</div>`;

/* ---- body: Featured, then a shelf per kind ---- */
const byName = (a, b) => title(a).localeCompare(title(b));
const shelf = (name, items, wrap) => `<section class="bz-shelf s${Math.min(items.length, 3)}"><h2>${esc(name)}</h2><div class="bz-row${wrap ? ' wrap' : ''}">${items.map(widget).join('')}</div></section>`;
const drawBody = () => {
    const all = M.packages.filter(matches).sort(byName);
    const lead = view.c === 'all' && !view.lanes.length && !view.q.trim();
    const feat = lead ? all.filter(p => p.featured) : [];
    const wrap = view.c !== 'all' || view.lanes.length > 0 || !!view.q.trim();
    document.getElementById('bz-body').innerHTML =
        (feat.length ? shelf('Featured', feat, false).replace('class="bz-shelf ', 'class="bz-shelf bz-featured ') : '')
        + (view.c === 'theme' ? M.sets[0] : theSet()).lanes.filter(c => (c.id !== 'theme' || view.c === 'theme' || view.c === 'installed') && (view.c === 'theme' || !view.lanes.length || view.lanes.includes(c.id))).map(c => { const it = all.filter(p => (view.c === 'theme' ? p.lanes : p[theSet().key] || []).includes(c.id)); return it.length ? shelf(c.label, it, wrap) : ''; }).join('')
        + (!M.packages.length && !M.errors.length ? `<div class=bz-empty>${LIVE ? '<button type=button class="bz-btn primary" data-src=1>Add a source</button>' : ''}</div>` : '')
        + M.errors.map(e => `<p class=bz-err>${esc(e.registry)}: ${esc(e.error)}</p>`).join('')
        + (err && !view.open ? `<p class=bz-err>${esc(err)}</p>` : '');
};

/* ---- the detail sheet ---- */
const groups = p => {
    const g = {};
    for (const [path, size] of p.art.files || []) { const k = path.includes('/') ? path.split('/')[0] : 'package'; (g[k] ||= []).push([path, size]); }
    return Object.entries(g).map(([k, rows]) => `<details${rows.length <= 6 ? ' open' : ''}><summary>${esc(k)}</summary>
        <ul>${rows.map(([f, s]) => `<li><code>${esc(f.includes('/') ? f.slice(f.indexOf('/') + 1) : f)}</code><span>${bytes(s)}</span></li>`).join('')}</ul></details>`).join('');
};
const sheet = () => {
    const el = document.getElementById('bz-drawer');
    const p = M.packages.find(x => x.name === view.open);
    document.body.classList.toggle('bz-lock', !!p);
    if (!p) { el.innerHTML = ''; return; }
    el.innerHTML = `<div class=bz-scrim data-close=1></div><section class=bz-dr role=dialog aria-modal=true aria-label="${esc(title(p))}">
        <button type=button class=bz-close data-close=1 aria-label="Close">${M.icons.x}</button>
        ${art(p, true)}
        <div class=bz-drb><h2>${esc(title(p))}</h2>
        <div class=bz-by>${esc(p.publisher)} · ${esc(KIND[p.category] || p.category)} · ${esc(p.version)}${p.size ? ' · ' + bytes(p.size) : ''}</div>
        ${p.art.card && p.art.card.tagline ? `<p class=bz-tl>${esc(p.art.card.tagline)}</p>` : ''}
        <p class=bz-desc>${esc(p.description || p.summary)}</p>
        <div class=bz-dact>${tag(p)}${installed(p) ? `<span class=bz-in>${M.icons.check}In this archive</span>` : ''}<span class=bz-sp></span>${get(p, true)}</div>
        ${err ? `<p class=bz-err>${esc(err)}</p>` : ''}
        ${p.art.files && p.art.files.length ? `<h3>Files</h3><div class=bz-files>${groups(p)}</div>` : ''}
        <h3>Licence</h3><p>${p.licence.map(l => `<span class=bz-lic>${esc(lic(l))}</span>`).join(' ')}</p>${p.attribution ? `<p class=bz-attr>${esc(p.attribution)}</p>` : ''}
        ${p.depends.length ? `<h3>Depends on</h3><p>${p.depends.map(d => `<code>${esc(d)}</code>`).join(' ')}</p>` : ''}</div></section>`;
};
const draw = () => { root.classList.toggle('busy', !!busy); drawHead(); drawBody(); sheet(); };
const shell = () => { root.innerHTML = '<header id=bz-head class=bz-head></header><div id=bz-body class=bz-main></div><div id=bz-drawer></div>'; };

/* a person's cover: cropped to the card's ratio (centred, as the Archive page's header card shows its image) */
const RATIO = 13 / 7.5;
const crop = file => new Promise((ok, no) => {
    const u = URL.createObjectURL(file), im = new Image();
    im.onerror = () => { URL.revokeObjectURL(u); no(new Error('That is not an image Hydra can read')); };
    im.onload = () => {
        const w = im.naturalWidth || 800, h = im.naturalHeight || 800 / RATIO;
        let sw = w, sh = w / RATIO;
        if (sh > h) { sh = h; sw = h * RATIO; }
        const cv = document.createElement('canvas'); cv.width = 780; cv.height = Math.round(780 / RATIO);
        cv.getContext('2d').drawImage(im, (w - sw) / 2, (h - sh) / 2, sw, sh, 0, 0, cv.width, cv.height);
        URL.revokeObjectURL(u);
        ok(cv.toDataURL('image/jpeg', .86));
    };
    im.src = u;
});
const reload = async () => {
    const t = await (await fetch(location.pathname + location.search)).text();
    M = JSON.parse(new DOMParser().parseFromString(t, 'text/html').getElementById('bz-data').textContent);
};
const run = async (name, fn) => { busy = name; err = ''; draw(); try { await fn(); await reload(); } catch (e) { err = e.message; } busy = ''; draw(); };
const open = name => { view.open = name; err = ''; writeHash(); sheet(); };
const close = () => { view.open = ''; err = ''; writeHash(); sheet(); };
root.addEventListener('click', e => {
    const t = e.target, b = t.closest('button');
    if (b && b.dataset.a) { e.stopPropagation(); const n = b.dataset.n; run(n, () => post('/bazaar/' + b.dataset.a, {name: n})); return; }
    if (t.closest('input[data-cover]')) { e.stopPropagation(); return; }
    if (b && b.dataset.pick) { e.stopPropagation(); b.parentNode.querySelector('input[data-cover]').click(); return; }
    if (b && b.dataset.reset) { e.stopPropagation(); const n = b.dataset.reset; run(n, () => post('/bazaar/cover-reset', {name: n})); return; }
    if (b && b.dataset.rm) { run('', async () => { await post('/bazaar/registry', {registry: b.dataset.rm, remove: true}); }); return; }
    if (b && b.dataset.src) { srcOpen = !srcOpen; drawHead(); return; }
    if (b && b.dataset.c) { view.c = b.dataset.c; if (view.c === 'all') keepLanes([]); writeHash(); drawHead(); drawBody(); return; }
    if (b && b.dataset.set) { view.set = b.dataset.set; if (view.c === 'theme') view.c = 'all'; keepLanes([]); writeHash(); drawHead(); drawBody(); return; }
    if (b && b.dataset.lane) { if (view.c === 'theme') view.c = 'all'; const id = b.dataset.lane; keepLanes(view.lanes.includes(id) ? view.lanes.filter(l => l !== id) : [...view.lanes, id]); writeHash(); drawHead(); drawBody(); return; }
    if (t.closest('[data-close]')) { close(); return; }
    const c = t.closest('[data-open]');
    if (c) open(c.dataset.open);
});
root.addEventListener('change', e => {
    const f = e.target.matches('[data-cover]') && e.target.files[0], n = e.target.dataset.cover;
    if (f) run(n, async () => post('/bazaar/cover', {name: n, image: await crop(f)}));
});
root.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('.bz-w')) open(e.target.dataset.open); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && view.open) close(); });
root.addEventListener('input', e => { if (e.target.id === 'bz-q') { view.q = e.target.value; writeHash(); drawBody(); } });
root.addEventListener('submit', e => {
    e.preventDefault();
    const v = new FormData(e.target).get('r');
    run('', () => post('/bazaar/registry', {registry: v}));
});
const redraw = () => { drawBody(); sheet(); };
matchMedia('(prefers-color-scheme:dark)').addEventListener('change', redraw);
new MutationObserver(redraw).observe(document.documentElement, {attributes: true, attributeFilter: ['data-mode']});
readHash();
readLanes();
shell();
draw();
})();
