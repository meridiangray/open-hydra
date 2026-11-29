/* timelineview.js — the Timeline view (wiki/timelineview.py picks the lanes and items for the address:
   ?c=&focus=&depth=&edges=&from=&to=&lanes=). vis-timeline draws them; every item is a dated fact, coloured by its
   kind (wiki.yaml link_colours) and marked by what its dates say (timelineview.py's marks: a bar, a start diamond, an
   end square, a dot, an Events-lane dot or band), an approximate date keeping a soft edge or a hollow mark. A click selects the entry in the column,
   ctrl or middle click opens its page. Wheel scrolls the lanes, ctrl+wheel zooms, a drag pans. Lanes, fact kinds
   and focus go to the new address, which is the whole state. Colours are the wiki's CSS variables, so the
   light/dark switch restyles the drawing in place. */
(() => {
const D = JSON.parse(document.getElementById('tl-data').textContent);
const X = (() => { try { return JSON.parse(document.getElementById('vside-data').textContent); } catch { return {}; } })();
const N = D.nodes, $ = id => document.getElementById(id);
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids.filter(k => k != null));
    return x;
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const KINDS = D.kinds, ON = new Set(D.on);
/* B158: collision-free rows, one rule for the Highlights band (timelinestrip.js) and the Events icons. `list` is in priority
   order, each {id, x, w} in px at this zoom; `rows` the budget; `was` the row each held before. Each keeps its old row while
   that is clear, else takes the first clear row, else gets -1 (no room: it collapses). `taken` carries rows already filled. */
function pack(list, rows, was = {}, gap = 0, taken = Array.from({length: rows}, () => [])) {
    const out = {}, clear = (r, a, z) => taken[r].every(([p, q]) => z <= p || a >= q);
    for (const c of list) {
        const a = c.x, z = c.x + c.w + gap;
        let r = was[c.id] >= 0 && was[c.id] < rows && clear(was[c.id], a, z) ? was[c.id] : -1;
        for (let k = 0; r < 0 && k < rows; k++) if (clear(k, a, z)) r = k;
        if (r >= 0) taken[r].push([a, z]);
        out[c.id] = r;
    }
    return out;
}
const rank = b => D.strip?.rank?.[b] ?? 1e9;      /* timelineview.py priority: rarity, then facts and ties, then span */
/* a Timeline kit (timelinekit.py: the archive's own, else an installed package's) gives kinds, event classes and posts
   their colour, look (style), mark shape and icon; without one the Timeline draws as it always has */
const KIT = D.kit || {kinds: {}, events: [], posts: []};
for (const x of [...KIT.events, ...KIT.posts]) { try { x.re = new RegExp(x.match, 'i'); } catch { x.re = null; } }
const lookOf = i => {
    const base = KIT.kinds[i.k] || {};
    if (i.k === 'Event') return {...base, ...(KIT.events.find(x => x.re && x.re.test(i.t)) || {})};
    if (i.k === 'Occupancy') { const t = N[i.o]?.t || i.t; return {...base, ...(KIT.posts.find(x => x.re && x.re.test(t)) || {})}; }
    return base;
};
const colour = k => KIT.kinds[k]?.colour || (k === 'life' ? 'var(--link)' : k === 'Event' ? 'var(--accent)' : (D.colours || {})[k] || HydraPalette.slot((D.order || []).indexOf(k)));      // else the next categorical slot, in Symbology's order
const BASIS = {death: "the holder's death", dissolved: "the organisation's dissolution", successor: "the next holder's start",
               event: 'an event', ended: 'another post ending', mention: 'a date in the source text'};
const basis = b => { const [k, ...id] = String(b).split(':'); const t = D.names?.[id.join(':')] || N[id.join(':')]?.t; return (BASIS[k] || k) + (t ? ` (${t})` : ''); };
const label = k => k === 'life' ? 'Lives' : k === 'Event' ? 'Events' : k;

const here = () => new URLSearchParams(location.search);
const url = change => {
    const q = here();
    for (const [k, v] of Object.entries(change)) v == null || v === '' ? q.delete(k) : q.set(k, v);
    return location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '');
};
const go = change => { location.href = url(change); };
const page = id => (D.page || '/e/{}').replace('{}', encodeURIComponent(id));

/* the bar: what a lane is, which fact kinds, the focus, zoom */
/* the toolbar's small menu: what a lane is, then the category shown (every schema type the archive has dated facts for) */
(() => {
    const btn = $('tl-menu');
    let pop = null;
    const close = () => {
        if (!pop) return;
        pop.remove(); pop = null; btn.setAttribute('aria-expanded', 'false');
        document.removeEventListener('pointerdown', away, true); document.removeEventListener('keydown', esc, true);
    };
    const away = e => { if (pop && !pop.contains(e.target) && !btn.contains(e.target)) close(); };
    const esc = e => { if (e.key === 'Escape') { close(); btn.focus(); } };
    /* both lists take several at once (owner, 2026-11-21): a fact then shows once per lane set */
    const row = (t, on, role = 'menuitemcheckbox') => mk('button', {type: 'button', role, 'aria-checked': String(on), class: 'tm-row'}, mk('span', {class: 'tm-dot'}), t);
    const pick = (b, change) => { b.onclick = () => { close(); go(change); }; return b; };
    const flip = (list, k) => list.includes(k) ? list.filter(x => x !== k) : [...list, k];
    const modes = D.modes || [D.mode], picked = D.picked || [];
    btn.setAttribute('aria-haspopup', 'menu'); btn.setAttribute('aria-expanded', 'false');
    btn.onclick = () => {
        if (pop) { close(); return; }
        pop = mk('div', {class: 'tl-menu', role: 'menu'},
            mk('div', {class: 'tm-head'}, 'Lanes'),
            ...Object.entries(D.lanes).map(([k, t]) => {
                const next = Object.keys(D.lanes).filter(x => flip(modes, k).includes(x));      /* kept in the menu's order */
                return pick(row(t, modes.includes(k)), {lanes: !next.length || next.join(',') === 'entry' ? null : next.join(',')});
            }),
            mk('div', {class: 'tm-head'}, 'Show'),
            pick(row('All', !picked.length), {type: null}),
            ...D.cats.map(c => pick(row(c.t, picked.includes(c.s)), {type: flip(picked, c.s).join(',') || null})));
        btn.parentNode.append(pop);
        btn.setAttribute('aria-expanded', 'true');
        document.addEventListener('pointerdown', away, true); document.addEventListener('keydown', esc, true);
    };
})();
/* B143: the collection picker, the button at the left end of the bar: a small list of the archive's collections (and groups) */
(() => {
    const btn = $('tl-coll');
    if (!btn) return;
    let pop = null;
    const close = () => {
        if (!pop) return;
        pop.remove(); pop = null; btn.setAttribute('aria-expanded', 'false');
        document.removeEventListener('pointerdown', away, true); document.removeEventListener('keydown', key, true);
    };
    const away = e => { if (pop && !pop.contains(e.target) && !btn.contains(e.target)) close(); };
    const key = e => { if (e.key === 'Escape') { close(); btn.focus(); } };
    const cur = (D.colls || []).find(c => c.k === D.c);
    const tip = 'Collection: ' + (cur ? cur.t : D.c || 'All');
    btn.title = tip; btn.setAttribute('aria-label', tip);
    btn.setAttribute('aria-haspopup', 'menu'); btn.setAttribute('aria-expanded', 'false');
    btn.onclick = () => {
        if (pop) { close(); return; }
        const row = (t, on, c) => Object.assign(mk('button', {type: 'button', role: 'menuitemradio', 'aria-checked': String(on), class: 'tm-row'}, mk('span', {class: 'tm-dot'}), t),
                                                {onclick: () => { close(); go({c, focus: null, depth: null, pin: null, band: null}); }});
        pop = mk('div', {class: 'tl-menu', role: 'menu'}, row('All', !D.c, null), ...(D.colls || []).map(c => row(c.t, c.k === D.c, c.k)));
        btn.parentNode.append(pop);
        btn.setAttribute('aria-expanded', 'true');
        document.addEventListener('pointerdown', away, true); document.addEventListener('keydown', key, true);
    };
})();
$('tl-kinds').replaceChildren(...KINDS.map(k => {
    const b = mk('button', {type: 'button', 'aria-pressed': String(ON.has(k)), style: `--k:${colour(k)}`}, label(k));
    b.onclick = () => {
        const s = new Set(ON);
        s.has(k) ? s.delete(k) : s.add(k);
        go({edges: KINDS.filter(x => s.has(x)).join(',') || k});
    };
    return b;
}));
if (D.focus && N[D.focus]) {
    $('tl-focus').replaceChildren(mk('span', {class: 'rad-focus'}, N[D.focus].t,
        Object.assign(mk('a', {href: '#', title: 'Back to the whole archive', 'aria-label': 'Back to the whole archive'}, '×'),
                      {onclick: e => { e.preventDefault(); go({focus: null, depth: null}); }})));
}

const side = HydraSide({el: document.querySelector('.vside'), key: 'hydra-timeline:' + location.pathname, nodes: N, links: [],
                        sets: D.sets, conf: D.conf, colour, onchange: () => draw(), title: b => N[b]?.t,
                        onfeature: f => entry(f.b, true), pick: b => entry(b) ? undefined : false});
/* an entry's card, from the list, a lane's name or a relation: the shared relations; an item adds its Dated */
function entry(b, show = false) {
    if (!N[b]) return false;
    if (show) try {                                                    /* the rail's Find: the timeline moves to its items */
        const ids = D.items.filter(x => x.b === b).map(x => x.id);
        if (ids.length) tl.focus(ids, {animation: true});
    } catch {}
    side.card({b, t: N[b].t, k: N[b].k, s: N[b].s, img: N[b].img, acts: [{icon: 'crosshair', label: 'Focus here', href: url({focus: b})}]});
    return true;
}

/* items and lanes */
const when = i => {
    const y = d => d.slice(0, 4).replace(/^0+(?=\d)/, '');
    if (i.coarse) return i.s.slice(0, 7) === i.e.slice(0, 7)    /* a month or a year the source gave, as it gave it */
        ? new Date(i.s + 'T00:00').toLocaleDateString(undefined, {month: 'short', year: 'numeric'}) : y(i.s);
    return i.open ? y(i.s) + '–' : (y(i.s) === y(i.e) && i.s.slice(5) !== '01-01' || i.s === i.e) ? y(i.s) : y(i.s) + '–' + y(i.e);
};
const text = i => i.k === 'life' ? i.t : (D.mode === 'post' ? N[i.b]?.t : i.t) || i.t;
const byId = Object.fromEntries(D.items.map(i => [i.id, i]));
/* icons: an entry's face (its portrait or logo) or its type's icon, from the column's own set */
const typeIcon = s => (X.icons?.[X.schema?.[s]] || '').replace(/^\s*<svg/, '<svg class="tl-ic"');
const face = b => N[b]?.img ? `<img class="tl-face" src="${esc(N[b].img)}" alt="" loading="lazy">` : typeIcon(N[b]?.s);
/* B143: the Events group collapses to its header row; kept per reader */
const evKey = 'hydra-timeline-events-shut';
let evShut = (() => { try { return hydraPrefs.get(evKey) === 'shut'; } catch { return false; } })();
const caret = g => g.events ? `<button type="button" class="tl-caret" aria-expanded="${!evShut}" aria-label="Events" title="${evShut ? 'Show events' : 'Hide events'}"></button>` : '';
const groups = new vis.DataSet(D.groups.map((g, n) => ({id: g.id, order: n, content: `<span data-g="${esc(g.b)}">${caret(g)}${g.b ? face(g.b) : ''}${esc(g.t)}</span>`,
    title: g.t, ...(g.events ? {className: 'tl-events', subgroupStack: {ev0: false, ev1: false, ev2: false, evt: false, x: true}, subgroupOrder: 'so'} : {}),
    ...(g.kids ? {nestedGroups: g.kids, showNested: true, className: g.head ? 'tl-head' : 'tl-body'} : {})})));
const topLike = i => i.k === 'Event' || i.own;          /* an Event or an entry dated in its own right: pinnable, drawn as an event */
const items = new vis.DataSet();
/* pins: Events clicked open as a line across every lane; kept in the address (pin=a,b) and, per reader, in the browser */
const pinKey = 'hydra-timeline-pins';
const pins = new Set((here().get('pin') ?? (() => { try { return hydraPrefs.get(pinKey) || ''; } catch { return ''; } })()).split(',').filter(Boolean));
const byPk = {};
for (const i of D.items) if (i.g === 'events') byPk[i.pk] = i;
function savePins() {
    const v = [...pins].join(',');
    try { hydraPrefs.set(pinKey, v); } catch {}
    const q = here();
    v ? q.set('pin', v) : q.delete('pin');
    history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : ''));
}
/* bands: a bar shown as a band (its card's "Show as band") shades its years behind every lane; kept in the address
   (band=) and, per reader, in the browser */
const keyOf = i => [i.b, i.k, i.o || '', i.s].join('|');
const byKey = Object.fromEntries(D.items.map(i => [keyOf(i), i]));
const bandKey = 'hydra-timeline-bands';
const bands = new Set((here().get('band') ?? (() => { try { return hydraPrefs.get(bandKey) || ''; } catch { return ''; } })()).split('~').filter(k => byKey[k]));
function saveBands() {
    const v = [...bands].join('~');
    try { hydraPrefs.set(bandKey, v); } catch {}
    const q = here();
    v ? q.set('band', v) : q.delete('band');
    history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : ''));
}
function toggleBand(i) {
    const k = keyOf(i);
    bands.has(k) ? bands.delete(k) : bands.add(k);
    saveBands();
    draw();
    pick(i.id);
}
const form = new Map(), PAD = 20;      /* a range in the Events group; a pill's padding and border (px), added to its icon and name */
/* B121: a range is a pill only while its name fits inside it at this zoom; the name is measured once per item, in the pill's own font */
let ruler = null;
function inkOf(f, font) {
    if (f.ink != null && f.font === font) return f.ink;     /* cached until the font changes (a theme, the first pill drawn) */
    ruler ??= document.createElement('canvas').getContext('2d');
    ruler.font = font;
    f.font = font;
    return f.ink = Math.ceil(ruler.measureText(f.label).width) + PAD + (f.icon ? 16 : 0) + (f.pct ? 34 : 0);
}
/* the pills' font: read from a drawn pill; when every range is an icon there is none, so the last one read is kept, or a hidden
   probe pill in the Events group gives it (CZ633: reading the stage's own, larger font left every range an icon at every zoom) */
let pillFont = null;
function fontOfPills() {
    const css = el => { const cs = getComputedStyle(el); return `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; };
    const drawnPill = stage.querySelector('.vis-item.vis-range .vis-item-content');
    if (drawnPill) return pillFont = css(drawnPill);
    if (pillFont) return pillFont;
    const host = stage.querySelector('.vis-foreground .vis-group.tl-events') || stage.querySelector('.vis-foreground') || stage;
    const probe = document.createElement('div'), inner = document.createElement('div');
    probe.className = 'vis-item vis-range'; probe.style.cssText = 'position:absolute;visibility:hidden;left:-9999px';
    inner.className = 'vis-item-content'; probe.append(inner); host.append(probe);
    pillFont = css(inner);
    probe.remove();
    return pillFont;
}
function adapt() {
    if (typeof tl === 'undefined') return;
    const w = tl.getWindow(), px = (stage.querySelector('.vis-panel.vis-center')?.clientWidth || 600) / (+w.end - +w.start), up = new Map();
    const font = fontOfPills();
    for (const [id, f] of form) {
        /* the name must fit in what is on screen of the range: a long range cut by the window edge shows only its tail */
        const seen = Math.min(f.z, +w.end) - Math.max(f.a, +w.start);
        const short = seen * px < inkOf(f, font);
        const at = short && f.a < +w.start && f.z > +w.start ? +w.start + 14 / px : null;     /* its icon stays in view while its tail is */
        if (short !== f.short || at !== f.at) {
            f.short = short; f.at = at;
            up.set(id, {id, ...(short ? {...f.dot, start: at ?? f.a} : f.full)});
            if (!short) Object.assign(icons.get(id), {sg: 'x', cl: f.full.className});
        }
    }
    for (const u of iconRows()) up.set(u.id, Object.assign(up.get(u.id) || {}, u));
    if (up.size) items.update([...up.values()]);
}
/* B158: the Events group's icons never sit on one another. At each zoom they are packed into ICONS rows by priority (a pinned
   event first, then its entry's rank, then its date), each keeping its row while that stays clear; an icon with no room is a
   tick in the row under them, and a tick where another stands is not drawn. Sizes and offsets are read from drawn icons. */
const ICONS = 3, icons = new Map(), iconRow = {};
let geo = {};
const iconAt = c => c.f ? c.f.at ?? c.f.a : c.t;
function iconRows() {
    const box = stage.querySelector('.vis-panel.vis-center'), w = tl.getWindow(), ws = +w.start, px = (box?.clientWidth || 600) / (+w.end - ws);
    const list = [];
    for (const [id, c] of icons) {
        if (c.f && !c.f.short) continue;                    // a pill: vis-timeline stacks those itself (subgroup x)
        const g = geo[c.lead ? 'lead' : 'dot'] || {off: -9, w: 18}, d = (iconAt(c) - ws) * px;
        list.push({id, x: d + g.off, w: g.w, d, c});
    }
    list.sort((a, b) => a.c.pri - b.c.pri || a.c.t - b.c.t);
    const row = pack(list, ICONS, iconRow, 3);
    const ticks = list.filter(x => row[x.id] < 0).map(x => ({...x, x: x.d - 1.5, w: 3})), tick = pack(ticks, 1, {}, 2);
    const up = [];
    for (const x of list) {
        const r = row[x.id], c = x.c;
        r >= 0 ? iconRow[x.id] = r : delete iconRow[x.id];
        const sg = r >= 0 ? 'ev' + r : 'evt', cl = c.cls + (r >= 0 ? '' : tick[x.id] >= 0 ? ' tick' : ' tick gone');
        if (sg !== c.sg || cl !== c.cl) { c.sg = sg; c.cl = cl; up.push({id: x.id, subgroup: sg, so: r >= 0 ? r + 1 : ICONS + 1, className: cl}); }
    }
    return up;
}
/* an icon's drawn width and where it starts against its date, from the first drawn one of its kind (a face or a dot); offsets, not
   rects, so a fade or a scale under way does not skew them */
function measureIcons() {
    const box = stage.querySelector('.vis-panel.vis-center');
    if (!box) return;
    const w = tl.getWindow(), ws = +w.start, px = box.clientWidth / (+w.end - ws), left = box.getBoundingClientRect().left + box.clientLeft;
    let fresh = false;
    for (const kind of ['lead', 'dot']) {
        if (geo[kind]) continue;
        const el = stage.querySelector(`.vis-foreground .vis-group.tl-events .vis-item.vis-point.k-event${kind === 'lead' ? '.lead' : ':not(.lead)'}:not(.tick):not(.k-cap)`);
        const c = el && icons.get(byId[el.querySelector('[data-i]')?.dataset.i]?.id);
        if (!c) continue;
        const at = el.getBoundingClientRect().left, parts = [el.querySelector('.vis-item-content'), el.querySelector('.vis-dot')].filter(x => x && x.offsetWidth);
        if (!parts.length) continue;
        const a = Math.min(...parts.map(x => x.offsetLeft)), z = Math.max(...parts.map(x => x.offsetLeft + x.offsetWidth));
        geo[kind] = {off: at + a - (left + (iconAt(c) - ws) * px), w: z - a};
        fresh = true;
    }
    if (fresh) soon();
}
let frame = 0;
const soon = () => { frame ||= requestAnimationFrame(() => { frame = 0; adapt(); }); };
const drawn = [];
function lines() {
    for (const id of drawn) tl.removeCustomTime(id);
    drawn.length = 0;
    for (const pk of pins) {
        const i = byPk[pk];
        if (!i) continue;
        drawn.push('pin:' + pk);
        tl.addCustomTime(i.s, 'pin:' + pk);
        tl.setCustomTimeMarker(i.k === 'Event' ? i.t : `${N[i.b]?.t || ''}: ${i.t}`, 'pin:' + pk, false);
    }
}
/* a pin label runs right of its line; near the right edge of the lanes it flips to the left of the line */
function keepIn() {
    const box = stage.querySelector('.vis-panel.vis-center')?.getBoundingClientRect();
    if (!box) return;
    const top = stage.querySelector('.vis-foreground .vis-group.tl-events')?.getBoundingClientRect();   /* where pin lines fade (wiki.css) */
    const line = stage.querySelector('.vis-custom-time')?.getBoundingClientRect();
    if (top && line) stage.style.setProperty('--tltop', Math.max(0, top.bottom - line.top) + 'px');
    for (const m of stage.querySelectorAll('.vis-custom-time-marker')) {
        m.classList.remove('flip');
        if (m.getBoundingClientRect().right > box.right - 4) m.classList.add('flip');
    }
}
function toggle(i) {
    const pk = i.pk;
    pins.has(pk) ? pins.delete(pk) : pins.add(pk);
    savePins();
    lines();
    draw();
    keepIn();
}
function draw() {
    const shown = D.items.filter(i => side.shows(i.b) && !(evShut && i.g === 'events'));
    items.clear();
    const out = [];
    /* the Events group: the pill lane on top (ranges, stacked by vis-timeline) and three icon rows under it (points, and the
       ranges too short to read as a pill at this zoom, which become icons; see adapt), packed at each zoom (iconRows) */
    form.clear(); icons.clear(); geo = {};
    for (const i of shown) {
        const top = i.g === 'events', ev = top && topLike(i);
        const point = ['start', 'end', 'point', 'event'].includes(i.m) || (i.s === i.e && !i.open), band = top && !point;
        const look = lookOf(i), kitIc = look.svg ? look.svg.replace(/^\s*<svg/, '<svg class="tl-ic"') : '';
        const lead = ev ? kitIc || typeIcon(N[i.b]?.s) : '';     /* an event's dot is its own icon (Symbology's, else its type's, as on its strip card), not its company's face */
        const c = [ev ? 'k-event' : i.k === 'life' ? 'k-life' : 'k-fact', i.m ? 'm-' + i.m : '', i.ap[0] ? 'ap-s' : '', i.ap[1] ? 'ap-e' : '', i.coarse ? 'coarse' : '', i.open && !i.holds ? 'open' : '',
                   i.q ? 'unk' : '', i.inf ? 'inf' : '', i.spill ? 'spill' : '', lead && point ? 'lead' : '', pins.has(i.pk) ? 'pinned' : ''].filter(Boolean).join(' ');
        const ic = ev ? lead : i.k === 'life' ? '' : kitIc || (!i.o ? '' : i.k === 'Occupancy' ? (N[i.o]?.img ? face(i.o) : '') : face(i.o));   /* a post: its own picture only */
        const name = i.spill && N[i.b]?.t ? N[i.b].t + ': ' : '';   /* a fact whose lane did not fit says whose it is */
        const pct = i.pct != null ? i.pct : null;
        const said = i.q ? (i.unk ? ' — end unknown' : ' — no end date recorded') : i.m === 'start' ? ' — no end date recorded' : i.m === 'end' ? ' — no start date recorded' : '';
        const tip = `${i.k === 'life' || ev ? '' : label(i.k) + ': '}${text(i)}${pct != null ? ' ' + pct + '%' : ''} (${when(i)})${said}${i.inf ? ' — end inferred from ' + basis(i.inf) : ''}${i.holds ? ' — still holds' : ''}${i.k !== 'life' && D.mode !== 'entry' ? ' — ' + (N[i.b]?.t || '') : ''}`;
        const cls = c + (pct != null && !point ? ' has-pct' : '') + (look.style ? ' st-' + look.style : '') + (look.shape ? ' sh-' + look.shape : '') + (look.colour ? ' kit' : '');
        const pill = `<span data-i="${i.id}">${top && point ? (lead || '&nbsp;') : ic + esc(name + text(i)) + (pct != null ? `<small class="tl-pct">${pct}%</small>` : '')}</span>`;    /* an event is a dot: its label shows on its pin and in the tooltip */
        const rec = {id: i.id, group: i.g, ...(top ? {subgroup: band ? 'x' : 'ev0', so: band ? 0 : 1} : {}), start: i.s, ...(point ? {} : {end: i.e}), type: point ? 'point' : 'range',
                     className: cls, content: pill, style: `--k:${look.colour || colour(i.k)}${pct != null ? `;--pct:${pct}%` : ''}`, title: (look.label ? look.label + ' · ' : '') + tip};
        const pri = pins.has(i.pk) ? -1 : rank(i.b);
        if (band) {                                         /* a range in the Events group: a pill, or an icon when too short */
            const dot = {type: 'point', className: cls + ' m-point collapsed' + (lead ? ' lead' : ''), content: `<span data-i="${i.id}">${lead || ic || '&nbsp;'}</span>`};
            const full = {type: rec.type, subgroup: rec.subgroup, so: rec.so, className: rec.className, content: rec.content};
            const f = {dot, full: {...full, start: i.s}, a: +new Date(i.s), z: +new Date(i.e), at: null, short: false, label: name + text(i), icon: !!ic, pct: pct != null};
            form.set(i.id, f);
            icons.set(i.id, {f, t: f.a, lead: !!lead, cls: dot.className, pri, sg: 'x', cl: cls});
        } else if (top) icons.set(i.id, {t: +new Date(i.s), lead: !!(lead && point), cls, pri, sg: 'ev0', cl: cls});
        out.push(rec);
        if (i.q) out.push({id: 'q' + i.id, group: i.g, start: i.e, type: 'point', className: 'k-cap', selectable: false,
            content: `<a class="tl-cap" href="/review#end/${encodeURIComponent('end-' + (i.rec || ''))}" data-q data-rec="${esc(i.rec || '')}" data-body="${esc(i.b)}" data-other="${esc(i.o || '')}" data-kind="${esc(i.k)}" data-start="${esc(i.s)}" title="${i.unk ? 'End unknown' : 'No end date recorded'}">?</a>`,
            style: `--k:${colour(i.k)}`});
    }
    const life = D.focus && D.items.find(i => i.b === D.focus && i.k === 'life');
    if (life) out.push({id: 'band:life', type: 'background', start: life.s, end: life.e, className: 'tl-band life', content: ''});
    for (const key of bands) {
        const i = byKey[key];
        if (i && i.s !== i.e) out.push({id: 'band:' + key, type: 'background', start: i.s, end: i.e, className: 'tl-band', style: `--k:${colour(i.k)}`,
            content: `<span>${esc(i.k === 'life' ? i.t : (N[i.b]?.t ? N[i.b].t + ': ' : '') + text(i))}</span>`});
    }
    items.add(out);
    adapt();
    stage.dispatchEvent(new Event('tl-drawn'));         /* the strip above follows the rail's filters */
}
let picked = null;
const stage = $('tl-stage');
const tl = new vis.Timeline(stage, items, groups, {
    height: '100%', stack: true, stackSubgroups: true, orientation: {axis: 'top', item: 'top'}, verticalScroll: true, zoomKey: 'ctrlKey', horizontalScroll: false,
    selectable: true, multiselect: false, showTooltips: true, tooltip: {followMouse: true, overflowMethod: 'cap'},
    margin: {item: {horizontal: 2, vertical: 9}, axis: 18}, zoomMin: 1000 * 3600 * 24 * 30, groupOrder: 'order',
    xss: {disabled: true}, locale: 'en',
    template: i => i.kind && stage.band ? stage.band.html(i) : (i.content ?? ''),    /* the Highlights band's cards (timelinestrip.js) switch on `kind`; every other item keeps its content */
});
/* crowded Events collapse into a count until zoomed in (double click zooms to one); set after the timeline is made:
   given to the constructor, vis-timeline 8.5 drops it */
const CLUSTER = {cluster: {maxItems: 3, titleTemplate: '{count} events', showStipes: false, fitOnDoubleClick: true,
                           clusterCriteria: () => false}};   /* B109d: a count pill has no lane of its own and covered the pill lane; icons are dealt into their rows instead */
tl.setOptions(CLUSTER);
stage.timeline = tl;
/* what the strip above the timeline (timelinestrip.js) reads and calls: the items the rail's filters leave, a card, a selection */
stage.strip = {D, N, tl, items, groups, shown: () => D.items.filter(i => side.shows(i.b)), face, typeIcon, lookOf, when, topLike, pack, rank,
               event: id => pick(id),
               entity: (b, id) => { entry(b); tl.setSelection(id != null ? [id] : []); picked = id; }};
draw();
lines();

function pick(id) {
    picked = id;
    tl.setSelection(id == null ? [] : [id]);
    if (id == null) return;
    const i = byId[id], n = N[i.b];
    if (!n) return;
    const mine = D.items.filter(x => x.b === i.b).sort((a, b) => a.s.localeCompare(b.s));
    const where = [...n.c.map(x => D.sets.collection[x]), ...n.g.map(x => D.sets.group[x])].join(' · ');
    const ranged = i.s !== i.e && (i.g !== 'events' || i.spill);
    side.card({b: i.b, t: n.t, k: n.k, s: n.s, img: n.img, sub: [n.former ? 'former' : '', where],
               acts: [{icon: 'crosshair', label: 'Focus here', href: url({focus: i.b})},
                      ...(ranged ? [{icon: 'layers', label: bands.has(keyOf(i)) ? 'Remove the band' : 'Show as band', onclick: () => toggleBand(i)}] : [])],
               groups: [{label: 'Dated', colour: 'var(--link)', rows: mine.map(x => ({
                   b: x.o || x.b, t: `${x.k === 'life' ? 'Life' : x.t}  ${when(x)}`, s: N[x.o]?.s || n.s, href: '#' + x.id,
                   onclick: e => { e.preventDefault(); pick(x.id); }}))}]});
}
const entryOf = ev => {
    const t = ev.target.closest?.('[data-i],[data-g]');
    if (!t) return null;
    return t.dataset.i != null ? byId[t.dataset.i]?.b : t.dataset.g;
};
/* B129, B162: icons that sit on or near one another (the same date) cannot each be hit; a click on one opens a short list of
   that stack: the clicked one first and marked, then the others (icon, name, date); a choice acts as clicking that item; a
   lone icon keeps its one click; Esc or a click away closes it. Event icons, collapsed pills, and the band's cards and marks. */
let stackPop = null;
const closeStack = () => { stackPop?.remove(); stackPop = null; document.removeEventListener('pointerdown', stackAway, true); document.removeEventListener('keydown', stackKey, true); };
const stackAway = e => { if (stackPop && !stackPop.contains(e.target)) closeStack(); };
const stackKey = e => { if (e.key === 'Escape') { e.stopPropagation(); closeStack(); } };
const stackNodes = () => [...stage.querySelectorAll('.vis-item.vis-point:not(.k-cap), .vis-item.vis-range.collapsed')].map(el => {
    const k = el.classList.contains('tl-hc') ? el.querySelector('[data-t]') : el.querySelector('[data-i]');
    const i = k?.dataset.i, b = k?.dataset.b, key = i != null ? 'i' + i : b != null ? 'b' + b : null;
    if (!key || (i != null && !byId[i]) || (b != null && !N[b])) return null;
    const r = (k || el).getBoundingClientRect();
    return r.width ? {key, i: i != null ? byId[i] : null, b, r, g: el.closest('.vis-group'), cx: (r.left + r.right) / 2, cy: (r.top + r.bottom) / 2} : null;
}).filter(Boolean);
function stackAt(x, y) {                                    // what is under the pointer (3px of slack) and what shares its date in that lane (6px)
    const all = stackNodes(), seeds = all.filter(n => x >= n.r.left - 3 && x <= n.r.right + 3 && y >= n.r.top - 3 && y <= n.r.bottom + 3);
    const near = all.filter(n => seeds.some(s => s.g === n.g && Math.abs(s.cx - n.cx) <= 6));
    const out = [];
    for (const n of near.sort((a, b) => Math.hypot(a.cx - x, a.cy - y) - Math.hypot(b.cx - x, b.cy - y))) if (!out.some(o => o.key === n.key)) out.push(n);
    return seeds.length ? out : [];
}
function stackPicker(list, x, y) {
    closeStack();
    const act = n => { closeStack(); if (!n.i) return stage.strip.entity(n.b); if (n.i.g === 'events' && topLike(n.i)) toggle(n.i); pick(n.i.id); };
    stackPop = mk('div', {class: 'tl-stack', role: 'menu', 'aria-label': 'Items here'},
        ...list.map((n, k) => {
            const i = n.i, b = mk('button', {type: 'button', role: 'menuitem', class: 'sk-row' + (k ? '' : ' on'), style: `--k:${i ? lookOf(i).colour || colour(i.k) : 'var(--line)'}`});
            if (!k) b.setAttribute('aria-current', 'true');
            b.innerHTML = `<span class="sk-ico">${i ? (i.lead && face(i.lead)) || face(i.o || i.b) || '' : face(n.b)}</span><span class="sk-t">${esc(i ? text(i) : N[n.b].t)}</span>${i ? `<span class="sk-d">${esc(when(i))}</span>` : ''}`;
            b.onclick = () => act(n);
            return b;
        }));
    document.body.append(stackPop);
    const w = stackPop.offsetWidth, h = stackPop.offsetHeight;
    stackPop.style.left = Math.max(4, Math.min(x + 8, innerWidth - w - 4)) + 'px';
    stackPop.style.top = Math.max(4, Math.min(y + 8, innerHeight - h - 4)) + 'px';
    stackPop.querySelector('button')?.focus();
    document.addEventListener('pointerdown', stackAway, true); document.addEventListener('keydown', stackKey, true);
}
/* the band's cards and marks are not vis-timeline's to click: the stack is read before timelinestrip.js sees the click */
stage.addEventListener('click', e => {
    if (e.ctrlKey || e.metaKey || !e.target.closest('.tl-hc .ts-card, .tl-hc .tl-hm')) return;
    const list = stackAt(e.clientX, e.clientY);
    if (list.length > 1) { e.stopPropagation(); stackPicker(list, e.clientX, e.clientY); }
}, true);
tl.on('click', p => {
    const e = p.event?.srcEvent || p.event || {};
    if (typeof p.item === 'string' && p.item.startsWith('hl:')) return;           // the band's own
    if (p.what === 'item' && !(e.ctrlKey || e.metaKey)) {
        const cx = e.clientX ?? p.event?.center?.x, cy = e.clientY ?? p.event?.center?.y;
        const list = cx == null ? [] : stackAt(cx, cy);
        if (list.length > 1) { stackPicker(list, cx, cy); return; }
    }
    if (typeof p.item === 'string' && p.item[0] === 'q') return;
    if (p.what === 'item' && !byId[p.item]) return;                    // a cluster or a band: vis zooms a cluster itself
    if (p.what === 'item') {
        if (e.ctrlKey || e.metaKey) { window.open(page(byId[p.item].b), '_blank'); tl.setSelection([]); }
        else { const it = byId[p.item]; if (it?.g === 'events' && topLike(it)) toggle(it); pick(p.item); }
    } else if (p.what === 'group-label' && e.target?.closest?.('.tl-caret')) {
        evShut = !evShut;
        try { hydraPrefs.set(evKey, evShut ? 'shut' : ''); } catch {}
        groups.update({id: 'events', content: `<span data-g="">${caret({events: true})}Events</span>`});
        draw();
        setTimeout(() => { tl.redraw(); trim(); }, 30);
    } else if (p.what === 'group-label') {
        const g = D.groups.find(x => x.id === p.group);
        if (g?.b) { e.ctrlKey || e.metaKey ? window.open(page(g.b), '_blank') : entry(g.b); }
    } else if (picked != null && p.what !== 'axis') { picked = null; tl.setSelection([]); side.clear(); }
});
stage.addEventListener('click', e => {      // the ? cap opens that link's card on the Review page; without a record id it does nothing
    const cap = e.target.closest?.('.tl-cap');
    if (cap && !cap.dataset.rec) e.preventDefault();
});
stage.addEventListener('auxclick', e => {
    if (e.button !== 1) return;
    const b = entryOf(e);
    if (b) { e.preventDefault(); window.open(page(b), '_blank'); }
});
stage.addEventListener('mousedown', e => { if (e.button === 1) e.preventDefault(); });

/* zoom, fit, and the window kept in the address */
const years = d => new Date(d).getUTCFullYear();
const fit = () => D.from != null || D.to != null
    ? tl.setWindow(`${D.from ?? years(Math.min(...D.items.map(i => +new Date(i.s))))}-01-01`, `${(D.to ?? new Date().getFullYear()) + 1}-01-01`, {animation: false})
    : D.span ? tl.setWindow(`${String(D.span[0]).padStart(4, '0')}-01-01`, `${String(D.span[1] + 1).padStart(4, '0')}-01-01`, {animation: false})   /* the default: the years holding most items (timelineview.py default_span) */
    : tl.fit({animation: false});
$('tl-fit').onclick = () => { D.from = D.to = null; tl.fit(); };
$('tl-in').onclick = () => tl.zoomIn(.5);
$('tl-out').onclick = () => tl.zoomOut(.5);
/* B143: with Events folded the lanes end above the stage's bottom; the stage is then cut to the last lane, so it rests on the edge */
function trim() {
    const labels = [...stage.querySelectorAll('.vis-panel.vis-left .vis-label')], box = stage.getBoundingClientRect();
    const last = labels.at(-1)?.getBoundingClientRect();
    if (!stage.style.height) stage.dataset.full = stage.offsetHeight;      // the height the column gives it, kept while it is cut
    const need = evShut && last && last.bottom > box.top && stage.querySelector('.vis-time-axis') ? Math.ceil(last.bottom - box.top) + 1 : 0;
    const want = need > 200 && need < +stage.dataset.full - 4 ? need : 0;
    if (want ? Math.abs(stage.offsetHeight - want) > 2 : stage.style.height) {
        stage.style.height = want ? want + 'px' : ''; stage.style.flex = want ? 'none' : '';
        tl.redraw();
    }
}
/* B160: with Events open the last icon row rests inside the stage: when the lanes run past its foot, each lane gives up its share of the
   overrun (never below LANE_MIN), and gets it back when there is room again. */
const LANE_MIN = 1.7;
function fitLanes() {
    const cen = stage.querySelector('.vis-panel.vis-center'), groups = stage.querySelectorAll('.vis-foreground .vis-group'), last = groups[groups.length - 1];
    if (!cen || !last) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16, def = 2.6 * rem, min = LANE_MIN * rem;
    const lanes = stage.querySelectorAll('.vis-panel.vis-left .vis-label:not(.tl-hl):not(.tl-events):not(.tl-head):not(.tl-body)').length;
    const cur = parseFloat(stage.dataset.lane || def), slack = cen.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom - 2;
    if (!lanes || evShut) { if (stage.dataset.lane) { delete stage.dataset.lane; stage.style.removeProperty('--lane-h'); tl.redraw(); } return; }
    const next = slack < 0 ? Math.max(min, cur + slack / lanes) : slack > lanes * (def - cur) + 2 && cur < def ? def : cur;
    if (Math.abs(next - cur) < .5) return;
    stage.dataset.lane = next;
    next >= def ? stage.style.removeProperty('--lane-h') : stage.style.setProperty('--lane-h', next + 'px');
    if (next >= def) delete stage.dataset.lane;
    tl.redraw();
}
let keep;
tl.on('changed', fitLanes);
tl.on('changed', trim);
tl.on('changed', keepIn);
tl.on('rangechange', adapt);                 /* B158: the pills and the icon rows follow the zoom as it moves, before vis-timeline redraws */
tl.on('rangechanged', adapt);
tl.on('changed', measureIcons);
tl.on('rangechanged', p => {
    clearTimeout(keep);
    keep = setTimeout(() => {
        const q = here();
        q.set('from', new Date(p.start).getFullYear()); q.set('to', new Date(+p.end - 1).getFullYear());       // the window ends on 1 Jan of the year after `to`
        history.replaceState(null, '', location.pathname + '?' + q.toString().replace(/%2C/g, ','));
    }, 200);
});
if (D.items.length) fit();
const want = D.from != null || D.to != null || !!D.span;      // the address's window: set again once the chart has its size, or the first redraw refits it
setTimeout(() => { tl.redraw(); tl.setOptions(CLUSTER); if (want && D.items.length) fit(); keepIn(); trim(); }, 50);
})();
