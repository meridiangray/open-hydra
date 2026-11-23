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
const hue = k => Math.round(KINDS.indexOf(k) * 360 / Math.max(1, KINDS.length) + 200) % 360;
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
const colour = k => KIT.kinds[k]?.colour || (k === 'life' ? 'var(--link)' : k === 'Event' ? 'var(--accent)' : (D.colours || {})[k] || `hsl(${hue(k)} 50% 50%)`);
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
const groups = new vis.DataSet(D.groups.map((g, n) => ({id: g.id, order: n, content: `<span data-g="${esc(g.b)}">${g.b ? face(g.b) : ''}${esc(g.t)}</span>`,
    title: g.t, ...(g.events ? {className: 'tl-events', subgroupStack: {ev0: false, ev1: false, ev2: false, x: true}, subgroupOrder: 'so'} : {}),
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
    const shown = D.items.filter(i => side.shows(i.b));
    items.clear();
    const out = [];
    /* the top area's dots run in three rows, dealt in date order, so neighbours never sit on one another (owner,
       2026-11-21: "open another 3 lanes"); its bands stack below them */
    const ROWS = 3, row = {};
    shown.filter(i => i.g === 'events' && (['start', 'end', 'point', 'event'].includes(i.m) || (i.s === i.e && !i.open)))
        .sort((a, b) => a.s.localeCompare(b.s)).forEach((i, n) => { row[i.id] = n % ROWS; });
    for (const i of shown) {
        const top = i.g === 'events', ev = top && topLike(i);
        const point = ['start', 'end', 'point', 'event'].includes(i.m) || (i.s === i.e && !i.open), band = top && !point;
        const lead = ev && i.lead && N[i.lead] ? face(i.lead) : '';     /* the dot carries the face of whom the event is about */
        const c = [ev ? 'k-event' : i.k === 'life' ? 'k-life' : 'k-fact', i.m ? 'm-' + i.m : '', i.ap[0] ? 'ap-s' : '', i.ap[1] ? 'ap-e' : '', i.coarse ? 'coarse' : '', i.open && !i.holds ? 'open' : '',
                   i.q ? 'unk' : '', i.inf ? 'inf' : '', i.spill ? 'spill' : '', lead && point ? 'lead' : '', pins.has(i.pk) ? 'pinned' : ''].filter(Boolean).join(' ');
        const look = lookOf(i), kitIc = look.svg ? look.svg.replace(/^\s*<svg/, '<svg class="tl-ic"') : '';
        const ic = ev ? lead : i.k === 'life' ? '' : kitIc || (!i.o ? '' : i.k === 'Occupancy' ? (N[i.o]?.img ? face(i.o) : '') : face(i.o));   /* a post: its own picture only */
        const name = i.spill && N[i.b]?.t ? N[i.b].t + ': ' : '';   /* a fact whose lane did not fit says whose it is */
        const pct = i.pct != null ? i.pct : null;
        const said = i.q ? (i.unk ? ' — end unknown' : ' — no end date recorded') : i.m === 'start' ? ' — no end date recorded' : i.m === 'end' ? ' — no start date recorded' : '';
        const tip = `${i.k === 'life' || ev ? '' : label(i.k) + ': '}${text(i)}${pct != null ? ' ' + pct + '%' : ''} (${when(i)})${said}${i.inf ? ' — end inferred from ' + basis(i.inf) : ''}${i.holds ? ' — still holds' : ''}${i.k !== 'life' && D.mode !== 'entry' ? ' — ' + (N[i.b]?.t || '') : ''}`;
        out.push({id: i.id, group: i.g, ...(top ? {subgroup: band ? 'x' : 'ev' + row[i.id], so: band ? ROWS : row[i.id]} : {}), start: i.s, ...(point ? {} : {end: i.e}), type: point ? 'point' : 'range',
                  className: c + (pct != null && !point ? ' has-pct' : '') + (look.style ? ' st-' + look.style : '') + (look.shape ? ' sh-' + look.shape : '') + (look.colour ? ' kit' : ''),
                  content: `<span data-i="${i.id}">${top && point ? (lead || '&nbsp;') : ic + esc(name + text(i)) + (pct != null ? `<small class="tl-pct">${pct}%</small>` : '')}</span>`,    /* an event is a dot: its label shows on its pin and in the tooltip */
                  style: `--k:${look.colour || colour(i.k)}${pct != null ? `;--pct:${pct}%` : ''}`, title: (look.label ? look.label + ' · ' : '') + tip});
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
}
let picked = null;
const stage = $('tl-stage');
const tl = new vis.Timeline(stage, items, groups, {
    height: '100%', stack: true, stackSubgroups: true, orientation: {axis: 'top', item: 'top'}, verticalScroll: true, zoomKey: 'ctrlKey', horizontalScroll: false,
    selectable: true, multiselect: false, showTooltips: true, tooltip: {followMouse: true, overflowMethod: 'cap'},
    margin: {item: {horizontal: 2, vertical: 5}, axis: 14}, zoomMin: 1000 * 3600 * 24 * 30, groupOrder: 'order',
    xss: {disabled: true}, locale: 'en',
});
/* crowded Events collapse into a count until zoomed in (double click zooms to one); set after the timeline is made:
   given to the constructor, vis-timeline 8.5 drops it */
const CLUSTER = {cluster: {maxItems: 3, titleTemplate: '{count} events', showStipes: false, fitOnDoubleClick: true,
                           clusterCriteria: (a, b) => a.group === 'events' && b.group === 'events'}};   // every setOptions carries it: one without clears it
tl.setOptions(CLUSTER);
stage.timeline = tl;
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
tl.on('click', p => {
    const e = p.event?.srcEvent || p.event || {};
    if (typeof p.item === 'string' && p.item[0] === 'q') return;
    if (p.what === 'item' && !byId[p.item]) return;                    // a cluster or a band: vis zooms a cluster itself
    if (p.what === 'item') {
        if (e.ctrlKey || e.metaKey) { window.open(page(byId[p.item].b), '_blank'); tl.setSelection([]); }
        else { const it = byId[p.item]; if (it?.g === 'events' && topLike(it)) toggle(it); pick(p.item); }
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
    : tl.fit({animation: false});
$('tl-fit').onclick = () => { D.from = D.to = null; tl.fit(); };
$('tl-in').onclick = () => tl.zoomIn(.5);
$('tl-out').onclick = () => tl.zoomOut(.5);
let keep;
tl.on('changed', keepIn);
tl.on('rangechanged', p => {
    clearTimeout(keep);
    keep = setTimeout(() => {
        const q = here();
        q.set('from', new Date(p.start).getFullYear()); q.set('to', new Date(+p.end - 1).getFullYear());       // the window ends on 1 Jan of the year after `to`
        history.replaceState(null, '', location.pathname + '?' + q.toString().replace(/%2C/g, ','));
    }, 200);
});
if (D.items.length) fit();
const want = D.from != null || D.to != null;      // the address's window: set again once the chart has its size, or the first redraw refits it
setTimeout(() => { tl.redraw(); tl.setOptions(CLUSTER); if (want && D.items.length) fit(); keepIn(); }, 50);
})();
