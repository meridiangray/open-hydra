/* domains.js: the Rolodex (domainspage.py, facets.py). The right column (viewside.js) filters, as on the charts, and holds the
   selected entry; this draws the entries it keeps as cards or rows, sorted and grouped by any shown facet. A click selects
   one, Ctrl or Cmd opens its page. The address keeps the view, the filter and the selection. */
(function () {
const DATA = JSON.parse(document.getElementById('dm-data').textContent);
const F = DATA.facets, E = DATA.entities;
const NEG = new Set(['None', 'No image']);
const KEY = 'dm:filter';
let shown = 90, mode = 'cards', sortBy = 'name', groupBy = F.some(f => f.key === 'type') ? 'type' : '', picked = '';   // by type, the largest first
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const vals = (e, key) => (e.f[key] || []).filter(v => !NEG.has(v));
const TIME = new Set(['decade']);
const BY = new Map(E.map(e => [e.b, e]));
/* the address brings the filter back: the right column keeps it in this tab (viewside.js), so it is put there first */
function load() {
    try {
        const st = JSON.parse(decodeURIComponent(location.hash.slice(1)));
        mode = st.m || mode; sortBy = st.s || sortBy; groupBy = st.g ?? groupBy; picked = st.p || '';
        if (st.v) sessionStorage.setItem(KEY, st.v);
    } catch (e) {}
}
load();
const side = HydraSide({el: document.querySelector('.vside'), key: KEY, nodes: DATA.nodes, links: [], sets: DATA.sets, conf: {hide: [], hide_links: []},
    colour: () => '#888', title: b => DATA.nodes[b]?.t, onchange: () => { shown = 90; draw(); }, onfeature: f => select(f.b), onclose: () => { picked = ''; mark(); save(); }});
const match = e => side.shows(e.b);
const natural = (a, b) => String(a).localeCompare(String(b), undefined, {numeric: true});

/* initials: the first two capitalised words, past the particles names carry in many languages (al, bin, von, de...) */
const initials = t => t.replace(/\(.*?\)/g, '').split(/\s+/).filter(w => /^\p{Lu}/u.test(w) && !/^(al|el|bin|bint|ibn|bt|von|van|der|den|de|del|della|da|di|du|la|le|of|the|mac|ap)$/i.test(w)).slice(0, 2).map(w => w[0]).join('') || '?';
const mk = (f, v) => { const s = (f.vicons && f.vicons[v]) || f.svg; return s ? `<span class="dm-i g-${f.group}">${s}</span>` : ''; };
/* a card's or a row's value: a label (the right column filters) */
const term = (f, v, label, icon = true) => `<span class="dm-t" title="${esc(f.label)}">${icon ? mk(f, v) : ''}<span class="l">${esc(label || v)}</span></span>`;
function slot(e, name) {
    return F.filter(f => f.slot === name).flatMap(f => {
        const vs = vals(e, f.key), lim = f.limit || (name === 'subtitle' ? 4 : 3);
        if (!vs.length) return [];
        const out = vs.slice(0, lim).map(v => term(f, v, (f.prefix || '') + v));
        if (vs.length > lim) out.push(`<span title="${esc(vs.slice(lim).join(', '))}">+${vs.length - lim}</span>`);
        return out;
    });
}
const tone = sv => sv === 'In office' ? 'var(--dm-state)' : sv === 'Deceased' ? 'var(--muted)' : sv ? 'var(--dm-kin)' : 'var(--line)';
const avatar = e => e.img ? `<img class="dm-av" src="${esc(e.img)}" alt="" loading="lazy">` : `<span class="dm-av">${esc(initials(e.t))}</span>`;
/* B62: the rarity mark (look/rarity.py) on a card or a row: its html by level and icon, the hover (level and source) per entry */
const gem = e => e.r ? DATA.rar[e.r[0]].replace('<span ', `<span role="img" aria-label="${esc(e.r[1])}" title="${esc(e.r[1])}" `) : '';
const head = (k, by) => F.find(f => f.key === by)?.m?.[k] || esc(k);          /* a rarity group is headed by its gem, the level in its hover */
/* B92: the kind pill with the rarity gem in one fixed spot below it, right-aligned (an entry with no rarity leaves it empty) */
const kind = (e, st, sv) => `<span class="dm-k"><span class="dm-st">${sv ? term(st, sv, sv, false) : esc(e.s)}</span><span class="dm-gm">${gem(e)}</span></span>`;
function card(e) {
    const st = F.find(f => f.slot === 'pill'), sv = st ? vals(e, st.key)[0] : '';
    const sub = slot(e, 'subtitle').join(''), meta = slot(e, 'meta').join(''), foot = slot(e, 'footer').join('');
    return `<div class="dm-card" tabindex="0" data-b="${esc(e.b)}" style="--c:${tone(sv)}${e.r ? ';--rt:var(--rarity-' + parseInt(e.r[0], 10) + ')' : ''}">${avatar(e)}<h3><a href="${esc(e.href)}">${esc(e.t)}</a></h3>
      ${kind(e, st, sv)}
      ${sub ? `<div class="dm-sub">${sub}</div>` : ''}${meta ? `<div class="dm-meta">${meta}</div>` : ''}${foot ? `<div class="dm-foot">${foot}</div>` : ''}</div>`;
}
function row(e) {
    const st = F.find(f => f.slot === 'pill'), sv = st ? vals(e, st.key)[0] : '';
    return `<div class="dm-row" tabindex="0" data-b="${esc(e.b)}" style="--c:${tone(sv)}">${avatar(e)}<a class="nm" href="${esc(e.href)}">${esc(e.t)}</a>
      <div class="c">${slot(e, 'subtitle').join('')}</div><div class="c">${slot(e, 'meta').join('')}</div>
      ${kind(e, st, sv)}</div>`;
}
const first = (e, k) => vals(e, k)[0] || '￿';
const OF = Object.fromEntries(F.filter(f => f.order).map(f => [f.key, f.order]));          /* a facet with an order (Rarity) sorts and groups by it */
const rank = (v, k) => OF[k] ? OF[k].indexOf(v) : 0;
function drawMain() {
    const rows = E.filter(match).sort((a, b) => (sortBy === 'name' ? 0 : OF[sortBy] ? rank(first(a, sortBy), sortBy) - rank(first(b, sortBy), sortBy) : natural(first(a, sortBy), first(b, sortBy))) || natural(a.t, b.t));
    const bar = $('dm-bar');
    bar.replaceChildren();
    const vis = F.filter(f => f.slot !== 'hidden' || ['type', 'country', 'collection', 'rarity'].includes(f.key)), opt = (cur, none) => [none, ...vis.map(f => [f.key, f.label])]
        .map(([k, l]) => `<option value="${k}"${k === cur ? ' selected' : ''}>${esc(l)}</option>`).join('');
    const tools = document.createElement('span'); tools.className = 'dm-tools';
    tools.innerHTML = `Sort <select id="dm-sb">${opt(sortBy, ['name', 'Name'])}</select> Group <select id="dm-gb">${opt(groupBy, ['', 'None'])}</select>`;
    const v = document.createElement('span'); v.className = 'dm-view';
    v.innerHTML = `<button type="button" data-m="cards" class="${mode === 'cards' ? 'on' : ''}">Cards</button><button type="button" data-m="rows" class="${mode === 'rows' ? 'on' : ''}">Rows</button>`;
    v.onclick = ev => { const m = ev.target.dataset.m; if (m) { mode = m; drawMain(); } };
    tools.appendChild(v); bar.appendChild(tools);
    tools.querySelector('#dm-sb').onchange = ev => { sortBy = ev.target.value; drawMain(); };
    tools.querySelector('#dm-gb').onchange = ev => { groupBy = ev.target.value; shown = 90; drawMain(); };
    const box = $('dm-list'), one = mode === 'cards' ? card : row, cls = mode === 'cards' ? 'dm-cards' : 'dm-rows', cut = rows.slice(0, shown);
    if (!rows.length) box.innerHTML = '<div class="dm-empty">None.</div>';
    else if (!groupBy) box.innerHTML = `<div class="${cls}">${cut.map(one).join('')}</div>`;
    else {
        const g = new Map();
        cut.forEach(e => { const k = vals(e, groupBy)[0] || 'Other'; (g.get(k) || g.set(k, []).get(k)).push(e); });
        const size = k => rows.filter(e => (vals(e, groupBy)[0] || 'Other') === k).length;           /* the largest group first; time in order */
        const keys = [...g.keys()].sort((a, b) => a === 'Other' ? 1 : b === 'Other' ? -1 : TIME.has(groupBy) ? natural(a, b) : OF[groupBy] ? rank(a, groupBy) - rank(b, groupBy) : size(b) - size(a) || natural(a, b));
        box.innerHTML = keys.map(k => `<h2 class="dm-gh">${head(k, groupBy)}<small>${g.get(k).length}</small></h2><div class="${cls}">${g.get(k).map(one).join('')}</div>`).join('');
    }
    $('dm-more').hidden = rows.length <= shown;
    $('dm-more').textContent = 'More';
    mark();
    save();
}
function save() {
    let v = '';
    try { v = sessionStorage.getItem(KEY) || ''; } catch (e) {}
    const st = {m: mode, s: sortBy, g: groupBy, p: picked, v};
    history.replaceState(null, '', location.pathname + location.search + '#' + encodeURIComponent(JSON.stringify(st)));
}
const draw = () => drawMain();

/* a click on a card or a row selects the entry: the right column's Selected tab shows it and the action button carries it */
function mark() { document.querySelectorAll('.dm-card.on, .dm-row.on').forEach(x => x.classList.remove('on')); document.querySelectorAll('.dm-card, .dm-row').forEach(x => x.classList.toggle('on', !!picked && x.dataset.b === picked)); }
function select(b) {
    const e = BY.get(b);
    if (!e) return;
    picked = b;
    side.card({b, t: e.t, k: DATA.nodes[b].k, s: DATA.nodes[b].s, img: e.img});
    mark(); save();
}
const hit = ev => ev.target.closest('.dm-card, .dm-row');
$('dm-list').addEventListener('click', ev => {
    const el = hit(ev);
    if (!el) return;
    const e = BY.get(el.dataset.b);
    if (!e) return;
    if (ev.ctrlKey || ev.metaKey) { ev.preventDefault(); window.open(e.href, '_blank', 'noopener'); return; }
    ev.preventDefault();
    select(e.b);
});
$('dm-list').addEventListener('keydown', ev => {
    const el = hit(ev);
    if (ev.key === 'Enter' && el && ev.target === el) { ev.preventDefault(); select(el.dataset.b); }
});
$('dm-more').onclick = () => { shown += 240; drawMain(); };
draw();
if (picked) select(picked);
})();
