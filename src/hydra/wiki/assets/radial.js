/* radial.js — the radial view (wiki/radial.py builds the graph). Three layouts, one toggle: the chord (every entry
   on one circle), the radial tree (the focus or the trees' roots at the centre, rings by distance, branches kept
   together, every other link a hierarchical edge bundle through its ends' parents, names turned along the
   radius) and the grouped chord (arcs are houses, organizations, countries; ribbons count the links between
   them). d3 (vendored) draws the bundles and the grouped chord; without it the tree falls back to plain curves.
   Chips over the chart switch whole link families. #<body> centres on one entry.
   The column at the right (viewside.js, shared with the Org Chart) has two tabs: Filter (entry types and
   link types switched off, only some collections or groups, and whether a centred walk goes on through
   busy entries, a father of forty) and Selected (the entry last clicked). */
(() => {
const D = JSON.parse(document.getElementById('radial-data').textContent);
const N = D.nodes, C = D.conf, $ = id => document.getElementById(id), NS = 'http://www.w3.org/2000/svg';
const stage = $('radial-stage'), MAX = 400, SAVE = 'hydra-radial:' + location.pathname;
const adj = {}, kidsOf = {};
for (const [a, b, edge, va, vb, sp] of D.edges) {
    (adj[a] ??= []).push({o: b, edge, verb: va, sp});
    (adj[b] ??= []).push({o: a, edge, verb: vb, sp});
}
const byTitle = (a, b) => N[a].k.localeCompare(N[b].k) || N[a].t.localeCompare(N[b].t);
for (const [b, n] of Object.entries(N)) if (n.pid) (kidsOf[n.pid] ??= []).push(b);
Object.values(kidsOf).forEach(k => k.sort(byTitle));
/* a link type's colour: the archive's own (wiki.yaml link_colours), else the next categorical slot in the order Symbology lists the types (D.order),
   so a type keeps its colour whatever a filter hides; past the eighth, neutral */
const colour = t => (D.colours || {})[t] || HydraPalette.slot((D.order || []).indexOf(t));
const group = s => s === 'Person' ? 'p' : s === 'Position' ? 'pos'
    : /Company|Organization|PublicBody|LegalEntity/.test(s) ? 'org' : 'oth';

/* this view's own settings; the filter (types, links, collections, groups) is the shared column's (viewside.js) */
const fresh = () => ({hubs: false, depth: C.depth, mode: '', fmode: '', off: {}, focus: '', self: false, nat: false});
let F;
try { F = {...fresh(), ...JSON.parse(sessionStorage.getItem(SAVE) || '{}')}; } catch { F = fresh(); }
if (![1, 2, 3].includes(F.depth)) F.depth = C.depth;
const V = window.HydraView || {};                                          // the address (viewurl.js): it beats what was kept
if (V.depth) F.depth = Math.min(3, V.depth);
if (new URLSearchParams(location.search).has('rings')) F.mode = 'tree';     // /radial?rings opens the tree, not the chords
const save = () => { try { sessionStorage.setItem(SAVE, JSON.stringify({hubs: F.hubs, depth: F.depth, mode: F.mode, fmode: F.fmode, off: F.off, focus: F.focus, self: F.self, nat: F.nat})); } catch {} };
V.preset?.(SAVE + ':filter', D.sets, [...new Set(D.edges.map(e => e[2]))]);
const side = HydraSide({
    el: document.querySelector('.vside'), key: SAVE + ':filter', nodes: N, links: D.edges.map(e => e[2]),
    sets: D.sets, conf: C, colour, onchange: () => draw(), onreset: () => { F.hubs = false; F.off = {}; save(); },
    title: b => N[b]?.t, onfeature: f => { location.hash = f.b; show(f.b); }, pick: b => { location.hash = b; show(b); },
    extra: () => [],
});
const shows = b => side.shows(b);
/* edge families: the side column's link kinds (D.kinds: link type -> family); a chip switches a whole family */
const KN = D.kindNames || {}, fam = t => D.kinds?.[t] || 'other';
const famOff = new Set();                          // the families off in this view (set by draw)
const eon = (t, sp) => side.linkOn(t, sp) && !famOff.has(fam(t));
const near = b => [...new Set([...(adj[b] || []).filter(x => eon(x.edge, x.sp)).map(x => x.o),
                               ...(N[b].pid ? [N[b].pid] : []), ...(kidsOf[b] || [])])].filter(shows);

function el(tag, attrs = {}, ...kids) {
    const x = tag.startsWith('svg:') ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids);
    return x;
}
const focusOf = () => { const h = decodeURIComponent(location.hash.slice(1)); return N[h] ? h : null; };
/* a link's focus (the hash) always wins; with none, the focus last shown comes back. Either way it is the one kept */
if (V.focus && N[V.focus]) {                          // ?focus= wins; the address then keeps it as the #hash, as a click would
    const q = new URLSearchParams(location.search);
    q.delete('focus');
    history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '') + '#' + V.focus);
}
else if (!location.hash.slice(1) && N[F.focus]) history.replaceState(null, '', '#' + F.focus);
F.focus = focusOf() || ''; save();

/* the tree to draw: {id, kids, depth, parent}; `id` null is the whole archive's unseen centre.
   A hidden entry's children hang from its nearest shown ancestor, so a filter never cuts a tree off. */
function tree(focus, depth) {
    const seen = new Set(), links = new Set();
    let cut = false, busy = 0;
    const make = (id, d, parent) => { seen.add(id); return {id, kids: [], depth: d, parent}; };
    if (!focus) {
        const up = b => { let p = N[b].pid, i = 0; while (p && !shows(p) && i++ < 64) p = N[p].pid; return p && shows(p) ? p : null; };
        const vk = {};
        const all = Object.keys(N).filter(b => N[b] && shows(b));
        for (const b of all) { const p = up(b); if (p) (vk[p] ??= []).push(b); }
        Object.values(vk).forEach(k => k.sort(byTitle));
        const root = make(null, 0, null);
        let tops = all.filter(b => !up(b) && vk[b]).sort(byTitle);
        const flat = !tops.length;                       // nothing placed: every linked entry, in one ring
        if (flat) { const linked = all.filter(b => near(b).length); tops = (linked.length ? linked : all).sort(byTitle).slice(0, MAX); }
        const walk = (node, d) => {
            for (const k of flat ? [] : vk[node.id] || []) {
                if (seen.has(k)) continue;
                const c = make(k, d, node);
                node.kids.push(c); links.add(node.id + '|' + k); walk(c, d + 1);
            }
        };
        for (const t of tops) { const c = make(t, 1, root); root.kids.push(c); walk(c, 2); }
        return {root, links, cut, flat, busy};
    }
    const root = make(focus, 0, null);                   // breadth first over relationships and the tree
    let ring = [root];
    for (let d = 1; d <= depth && ring.length && !cut; d++) {
        const next = [];
        for (const node of ring) {
            const ns = near(node.id);
            if (node.depth && !F.hubs && ns.length > C.hub) { node.busy = ns.filter(o => !seen.has(o)).length; busy++; continue; }
            for (const o of ns.sort(byTitle)) {
                if (seen.has(o)) continue;
                if (seen.size >= MAX) { cut = true; break; }
                const c = make(o, d, node);
                node.kids.push(c); next.push(c); links.add(node.id + '|' + o);
            }
        }
        ring = next;
    }
    return {root, links, cut, busy};
}

/* a tidy radial layout: leaves spaced round the circle (twice the gap between siblings of different
   parents, as d3.tree's separation), a parent midway between its first and last child */
function layout(T) {
    const leaves = [], all = [];
    const walk = n => { all.push(n); n.kids.length ? n.kids.forEach(walk) : leaves.push(n); };
    walk(T.root);
    let pos = 0, prev = null;
    for (const l of leaves) { if (prev) pos += prev.parent === l.parent ? 1 : 2; l.u = pos; prev = l; }
    const total = Math.max(1, pos + 2);
    const place = n => { if (n.kids.length) { n.kids.forEach(place); n.u = (n.kids[0].u + n.kids.at(-1).u) / 2; } };
    place(T.root);
    const maxd = Math.max(1, ...all.map(n => n.depth));
    const dmin = Math.max(1, Math.min(...leaves.map(l => l.depth || 1)));
    const gap = Math.max(110, 15 * total / (2 * Math.PI * dmin));   // a leaf's slot on its ring >= 15 units
    for (const n of all) {
        n.a = 2 * Math.PI * n.u / total; n.r = n.depth * gap;
        n.x = n.r * Math.sin(n.a); n.y = -n.r * Math.cos(n.a);
    }
    return {all, gap, maxd};
}

const P = (a, r) => `${(r * Math.sin(a)).toFixed(1)},${(-r * Math.cos(a)).toFixed(1)}`;
const xy = n => `${n.x.toFixed(1)},${n.y.toFixed(1)}`;
const HAS = typeof d3 !== 'undefined';
const XD = (() => { try { return JSON.parse(document.getElementById('vside-data').textContent); } catch { return {}; } })();
let view = null, svg = null, home = null, LABELS = [], shownK = 0, pending = 0;
/* the view that holds a circle of radius R with the names around it, however big the stage is. The names are level
   and 11 px on screen whatever the zoom, so the room they need is screen pixels: their width beside the circle, left
   and right, and a line or two above and below it. `chars`: the longest name drawn (they are cut at 24-30). */
let fitArgs = null, touched = false;
function room(R, chars) {
    fitArgs = [R, chars]; touched = false;                               // a new drawing starts fitted
    const W = stage.clientWidth || 900, H = stage.clientHeight || 700;
    const side = Math.min(30, chars) * 6.4 + 16, top = 30;
    const k = Math.max(60 / (2 * R), Math.min((W - 2 * side) / (2 * R), (H - 2 * top) / (2 * R)));
    return {x: -W / k / 2, y: -H / k / 2, w: W / k, h: H / k};
}
const longest = labels => Math.max(8, ...labels.map(L => L.len || 0));
function setView(v) {
    view = v; svg.setAttribute('viewBox', `${v.x} ${v.y} ${v.w} ${v.h}`);
    if (home && Math.abs(v.w - shownK) > v.w * 1e-3 && !pending) pending = requestAnimationFrame(() => { pending = 0; relabel(); });
}

/* a type's icon (the column's own set), drawn centred in a node */
const ICONS = {};
function icon(schema, r) {
    const raw = XD.icons?.[XD.schema?.[schema]] || XD.icons?.['circle-dashed'];
    if (!raw) return null;
    const e = (ICONS[schema] ??= document.importNode(new DOMParser().parseFromString(raw, 'image/svg+xml').documentElement, true)).cloneNode(true);
    const s = r * 1.3;
    for (const [k, v] of Object.entries({x: -s / 2, y: -s / 2, width: s, height: s, class: 'ic'})) e.setAttribute(k, v);
    e.removeAttribute('style');
    return e;
}

/* a name turned along the radius of angle `ang` (0 at the top, clockwise), read left to right: on the left half
   it is turned over and ends at its anchor. `off` is the gap from the node's centre */
function rotText(name, ang, off, cls) {
    const left = Math.sin(ang) < 0, deg = ang * 180 / Math.PI - 90 + (left ? 180 : 0);
    return el('svg:text', {class: cls, x: left ? -off : off, y: 0, dy: '.35em', 'text-anchor': left ? 'end' : 'start',
                           transform: `rotate(${deg.toFixed(1)})`}, name);
}
/* a label's box, for `cull`: a start point, the direction it runs, its length in characters */
const box = (x, y, ang, len) => ({x, y, ux: Math.sin(ang), uy: -Math.cos(ang), len});

/* a node and its name; its label box goes in `labels` so `cull` can keep the names from overlapping. With `ang` the
   name runs along that radius (the tree); without, it sits beside the node, away from the centre (the chord) */
function node(id, x, y, r, labels, pri, sub, cls = '', ang = null) {
    const v = N[id];
    const g = el('svg:g', {class: `nd g-${group(v.s)}${v.former ? ' former' : ''}${cls}`, transform: `translate(${x.toFixed(1)},${y.toFixed(1)})`,
                           'data-id': id, tabindex: 0}, el('svg:title', {}, `${v.t} · ${v.k}`));
    g.append(el('svg:circle', {r}));
    if (v.img) g.append(el('svg:image', {href: v.img, x: -r, y: -r, width: 2 * r, height: 2 * r,
                                         'clip-path': 'url(#rclip)', preserveAspectRatio: 'xMidYMid slice'}),
                        el('svg:circle', {r, class: 'ring'}));             /* a portrait's border, drawn over its edge */
    else if (r >= 5) g.append(icon(v.s, r) || '');
    const lim = ang != null ? 24 : 28, name = v.t.length > lim ? v.t.slice(0, lim - 1) + '…' : v.t;
    if (ang != null && !(x === 0 && y === 0)) {
        g.append(rotText(name, ang, r + 6, 'cap' + (sub ? '' : ' leaf')));
        labels.push({g, pri, ...box(x + Math.sin(ang) * (r + 6), y - Math.cos(ang) * (r + 6), ang, name.length), sub: false});
    } else {
        const m = Math.hypot(x, y), ux = m ? x / m : 0, uy = m ? y / m : 1;
        const ox = ux * (r + 7), oy = m ? uy * (r + 7) : r + 14;
        const anc = Math.abs(ux) < .28 ? 'middle' : ux < 0 ? 'end' : 'start';
        const above = anc === 'middle' && uy < 0;        // straight above its node: the text grows upward from it
        /* sizes in em, so the names keep one size on screen at any zoom (relabel sets the font size) */
        g.append(el('svg:text', {class: 'cap' + (sub ? '' : ' leaf'), x: ox, y: oy, dy: above ? (sub ? '-1.15em' : '-.15em') : '.35em', 'text-anchor': anc}, name));
        if (sub) g.append(el('svg:text', {class: 'tit', x: ox, y: oy, dy: above ? '-.15em' : '1.45em', 'text-anchor': anc}, v.k));
        labels.push({g, pri, x: x + ox, y: y + oy, anc, above, sub, len: name.length});
    }
    g.onclick = e => e.ctrlKey || e.metaKey ? window.open(D.page.replace('{}', encodeURIComponent(id)), '_blank') : show(id);
    g.onauxclick = e => { if (e.button === 1) { e.preventDefault(); window.open(D.page.replace('{}', encodeURIComponent(id)), '_blank'); } };
    g.onkeydown = e => { if (e.key === 'Enter') show(id); };
    g.onmouseenter = () => light(id, true);
    g.onmouseleave = () => light(id, false);
    return g;
}
/* names that would overlap a more important one wait for a hover or a closer zoom: the best-placed and
   best-linked first. The text keeps its size on screen, so zooming in frees room and shows more names */
function cull(labels) {
    LABELS = labels.sort((a, b) => b.pri - a.pri);
    shownK = 0;
}
/* a label as an oriented rectangle: centre, unit axis, half length, half thickness */
function rect(L, fs) {
    const w = L.len * (L.sub ? .6 : .56) * fs, h = (L.sub ? 2.3 : 1.45) * fs;
    if (L.ux != null) return {cx: L.x + L.ux * w / 2, cy: L.y + L.uy * w / 2, ux: L.ux, uy: L.uy, hw: w / 2, hh: h / 2};
    const x0 = L.x - (L.anc === 'start' ? 0 : L.anc === 'end' ? w : w / 2), y0 = L.above ? L.y - h : L.y - .65 * fs;
    return {cx: x0 + w / 2, cy: y0 + h / 2, ux: 1, uy: 0, hw: w / 2, hh: h / 2};
}
function apart(a, b) {                               // separating axes of two oriented rectangles
    const dx = b.cx - a.cx, dy = b.cy - a.cy;
    if (Math.abs(dx) > a.hw + b.hw + a.hh + b.hh || Math.abs(dy) > a.hw + b.hw + a.hh + b.hh) return true;
    for (const [ux, uy] of [[a.ux, a.uy], [-a.uy, a.ux], [b.ux, b.uy], [-b.uy, b.ux]]) {
        const ra = a.hw * Math.abs(ux * a.ux + uy * a.uy) + a.hh * Math.abs(ux * -a.uy + uy * a.ux);
        const rb = b.hw * Math.abs(ux * b.ux + uy * b.uy) + b.hh * Math.abs(ux * -b.uy + uy * b.ux);
        if (Math.abs(dx * ux + dy * uy) > ra + rb) return true;
    }
    return false;
}
function relabel() {
    if (!svg || !home) return;
    const px = svg.getBoundingClientRect().width || 1000, fs = 11 * view.w / px;      // 11 screen pixels, whatever the zoom
    shownK = view.w;
    svg.style.fontSize = fs + 'px';
    const kept = [];
    for (const L of LABELS) {
        const b = rect(L, fs);
        const hit = kept.some(q => !apart(q, b));
        L.g.classList.toggle('cull', hit);
        if (!hit) kept.push(b);
    }
}

/* the whole archive as a chord diagram. Every entry the filter shows that has a link sits on one circle,
   tree by tree (a tree's members together, in its own order, a gap and a thin arc around each tree;
   entries in no tree after them, by kind). Every link is a curve inside the circle, its two control points
   on its own ends' rays, as deep as the ends are far apart: neighbours meet near the rim, opposite ends
   reach toward the middle, and no two curves are pulled to one point */
function drawChord(T, only) {      // `only`: a centred entry's own set; the chords stay among them
    const es = D.edges.filter(([a, b, edge, , , sp]) => a !== b && eon(edge, sp) && shows(a) && shows(b) && (!only || only.has(a) && only.has(b)));
    const groups = [], placed = new Set(), treeLinks = [];
    if (!T.flat) for (const top of T.root.kids) {
        const ids = [];
        const walk = n => { ids.push(n.id); placed.add(n.id); for (const k of n.kids) { treeLinks.push([n.id, k.id]); walk(k); } };
        walk(top);
        groups.push({name: N[top.id].t, ids});
    }
    const loose = new Map();
    for (const b of [...new Set(es.flatMap(([a, b]) => [a, b]))].filter(b => !placed.has(b)).sort(byTitle))
        (loose.get(N[b].k) || loose.set(N[b].k, []).get(N[b].k)).push(b);
    for (const [k, ids] of loose) groups.push({name: k, ids, loose: true});
    const n = groups.reduce((x, g) => x + g.ids.length, 0);
    if (n < 2) return null;
    const gap = groups.length > 1 ? Math.min(Math.max(1, n / 36), n / 4 / groups.length) : 0;   // the gaps: at most a quarter
    const total = n + gap * groups.length;
    const R = Math.max(230, 17 * total / (2 * Math.PI)), at = {};
    let pos = gap / 2;
    for (const g of groups) {
        g.a0 = 2 * Math.PI * pos / total;
        for (const id of g.ids) { const a = 2 * Math.PI * (pos + .5) / total; at[id] = {a, x: R * Math.sin(a), y: -R * Math.cos(a)}; pos++; }
        g.a1 = 2 * Math.PI * pos / total;
        pos += gap;
    }
    svg = el('svg:svg', {class: 'radial-svg chordv', role: 'img', 'aria-label': 'The archive as a chord diagram'});
    svg.append(el('svg:defs', {}, el('svg:clipPath', {id: 'rclip', clipPathUnits: 'objectBoundingBox'},
                                     el('svg:circle', {cx: .5, cy: .5, r: .5}))));
    const rim = el('svg:g', {class: 'rings'}), chords = el('svg:g', {class: 'chords'}), nodes = el('svg:g', {class: 'nodes'});
    rim.append(el('svg:circle', {r: R}));
    groups.forEach((g, i) => {                        // each group's arc, just outside the ring
        const r = R + 5, big = g.a1 - g.a0 > Math.PI ? 1 : 0;
        rim.append(el('svg:path', {class: `garc${g.loose ? ' loose' : ''}${i % 2 ? ' alt' : ''}`,
            d: `M${P(g.a0 + .004, r)}A${r},${r} 0 ${big} 1 ${P(g.a1 - .004, r)}`}, el('svg:title', {}, g.name)));
    });
    const curve = (a, b) => {
        const s = at[a], t = at[b];
        let d = Math.abs(s.a - t.a);
        d = Math.min(d, 2 * Math.PI - d) / Math.PI;   // 0 neighbours ... 1 opposite
        const c = R * (1 - .82 * Math.pow(d, .8));
        return `M${s.x.toFixed(1)},${s.y.toFixed(1)}C${P(s.a, c)} ${P(t.a, c)} ${t.x.toFixed(1)},${t.y.toFixed(1)}`;
    };
    const drawn = new Set();
    for (const [a, b, edge] of es) {
        const k = [a, b].sort().join('|') + '|' + edge;
        if (drawn.has(k)) continue;
        drawn.add(k);
        chords.append(el('svg:path', {'data-a': a, 'data-b': b, 'data-edge': edge, style: `stroke:${colour(edge)}`, d: curve(a, b)},
                         el('svg:title', {}, `${N[a].t} — ${N[b].t} · ${edge}`)));
    }
    const pairs = new Set(es.map(([a, b]) => [a, b].sort().join('|')));
    for (const [a, b] of treeLinks)                    // a placement no shown link explains (its link filtered, or a hidden step)
        if (!pairs.has([a, b].sort().join('|'))) chords.append(el('svg:path', {class: 'tl', 'data-a': a, 'data-b': b, d: curve(a, b)}));
    const deg = {};
    for (const p of chords.children) for (const x of [p.dataset.a, p.dataset.b]) deg[x] = (deg[x] || 0) + 1;
    const labels = [];
    for (const [id, p] of Object.entries(at)) nodes.append(node(id, p.x, p.y, 4.5, labels, deg[id] || 0, false));
    cull(labels);
    svg.append(rim, chords, nodes);
    stage.append(svg);
    home = room(R + 10, longest(labels));
    setView(home);
    relabel();
    return {n, links: chords.children.length, trees: groups.filter(g => !g.loose).length};
}

/* the layout toggle: the chord, the radial tree, the grouped chord */
const MODES = [
    ['chord', 'Chord: every entity on one circle',
     '<svg viewBox="0 0 20 20" aria-hidden=true><circle cx=10 cy=10 r=8.6 /><path d="M3.2 6.5C8 8.5 12 8.5 16.8 6.5M5 16.4C7 11 13 11 15 16.4M10 1.4C9 6 11 14 10 18.6" /></svg>'],
    ['tree', 'Tree: rings by distance, branches together',
     '<svg viewBox="0 0 20 20" aria-hidden=true><circle cx=10 cy=10 r=8.6 /><circle cx=10 cy=10 r=5.2 /><circle class=c cx=10 cy=10 r=1.9 /></svg>'],
    ['group', 'Groups: arcs are houses, organizations and countries',
     '<svg viewBox="0 0 20 20" aria-hidden=true><path class=w d="M10 1.8A8.2 8.2 0 0 1 17.4 6.4M18.2 10A8.2 8.2 0 0 1 14 17.2M10 18.2A8.2 8.2 0 0 1 3.6 15M2.2 11A8.2 8.2 0 0 1 4 4" /><path d="M6 6.5C9 9 11 9 14 6.5M6.5 14C9 11 11 11 13.5 14" /></svg>']];
const modeOf = focus => focus ? F.fmode || 'tree' : F.mode || 'chord';
function modes(focus, mode) {
    $('radial-modes').replaceChildren(...MODES.filter(([m]) => m !== 'group' || HAS).map(([m, title, svgs]) => {
        const b = el('button', {type: 'button', class: 'rad-mode', 'aria-pressed': String(m === mode), title, 'aria-label': title});
        b.innerHTML = svgs;
        b.onclick = () => { if (focus) F.fmode = m; else F.mode = m; save(); draw(); };
        return b;
    }));
}

/* the chips over the chart: one per edge family in view. With no say from the address or the reader, Family starts
   off when it is more than half of the links in view (as the Graph does), and only for the whole archive */
let addressed = false;
function chips(focus) {
    const k = focus ? 'f' : 'w';
    const counts = {};
    for (const [a, b, edge, , , sp] of D.edges) if (a !== b && shows(a) && shows(b) && side.linkOn(edge, sp)) counts[fam(edge)] = (counts[fam(edge)] || 0) + 1;
    if (V.edges && !addressed) {                          // ?edges= names the link types on; a family with none of them is off
        addressed = true;
        const off = Object.keys(KN).filter(f => !Object.entries(D.kinds || {}).some(([t, g]) => g === f && V.edges.includes(t)));
        F.off = {w: off, f: off}; save();
    }
    const total = Object.values(counts).reduce((x, y) => x + y, 0);
    const dflt = !focus && Object.keys(counts).length > 1 && (counts.family || 0) * 2 > total ? ['family'] : [];
    famOff.clear();
    for (const f of F.off[k] ?? dflt) famOff.add(f);
    const flip = f => { const s = new Set(famOff); s.has(f) ? s.delete(f) : s.add(f); F.off[k] = [...s]; save(); draw(); };
    const fams = Object.keys(KN).filter(f => counts[f]);
    $('radial-chips').replaceChildren(...(fams.length > 1 ? fams : []).map(f => {
        const t = Object.entries(D.kinds || {}).find(([, g]) => g === f)?.[0];
        return Object.assign(el('button', {type: 'button', 'aria-pressed': String(!famOff.has(f)), style: t && D.colours?.[t] ? `--k:${D.colours[t]}` : null}, KN[f]),
                             {onclick: () => flip(f)});
    }));
}

/* the grouped chord: arcs are the groups of D.grouping (houses, organizations, countries, types), a ribbon is
   the links between two groups (a ribbon from a group to itself: the links inside it). d3.chord lays it out */
const arcHue = i => (i * 137.5 + 20) % 360;
function drawGroups(only) {
    const G = D.grouping, key = b => G.of[b];
    const NAT = /nationality|citizenship/i;                                    /* a person's link to a country: off until the chip asks */
    const seen = D.edges.filter(([a, b, edge, , , sp]) => a !== b && eon(edge, sp) && shows(a) && shows(b) && (!only || only.has(a) && only.has(b)));
    const nats = seen.filter(e => NAT.test(e[2])).length;
    const all = F.nat ? seen : seen.filter(e => !NAT.test(e[2]));
    const within = all.filter(([a, b]) => key(a) === key(b)).length;
    const es = F.self ? all : all.filter(([a, b]) => key(a) !== key(b));        /* links inside one group are off until the chip asks */
    const ORDER = {group: 0, org: 1, country: 2, other: 3, type: 4}, size = {};
    for (const [a, b] of es) for (const x of [a, b]) size[key(x)] = (size[key(x)] || 0) + 1;
    const keys = Object.keys(size).sort((p, q) => ORDER[G.arcs[p].kind] - ORDER[G.arcs[q].kind] || size[q] - size[p] || G.arcs[p].t.localeCompare(G.arcs[q].t));
    if (keys.length < 2) return null;
    const at = Object.fromEntries(keys.map((k, i) => [k, i])), M = keys.map(() => keys.map(() => 0));
    for (const [a, b] of es) { const i = at[key(a)], j = at[key(b)]; M[i][j]++; if (i !== j) M[j][i]++; }
    const chord = d3.chord().padAngle(.035).sortSubgroups(d3.descending)(M);
    const R = 300, arc = d3.arc().innerRadius(R + 3).outerRadius(R + 15), rib = d3.ribbon().radius(R);
    svg = el('svg:svg', {class: 'radial-svg groupv', role: 'img', 'aria-label': 'The archive as a chord of groups'});
    const ribs = el('svg:g', {class: 'ribbons'}), arcs = el('svg:g', {class: 'arcs'}), labels = [];
    for (const c of chord) {
        const a = keys[c.source.index], b = keys[c.target.index];
        const n = M[c.source.index][c.target.index];
        const quiet = G.arcs[a].kind === 'type' || G.arcs[b].kind === 'type';     /* the type fallback is the least informative arc */
        ribs.append(el('svg:path', {class: quiet ? 'rb quiet' : 'rb', 'data-a': a, 'data-b': b, d: rib(c), style: quiet ? null : `fill:hsl(${arcHue(c.source.index)} 50% 55%)`},
                       el('svg:title', {}, a === b ? `${G.arcs[a].t} · ${n} link${n === 1 ? '' : 's'} within` : `${G.arcs[a].t} — ${G.arcs[b].t} · ${n} link${n === 1 ? '' : 's'}`)));
    }
    for (const g of chord.groups) {
        const k = keys[g.index], mid = (g.startAngle + g.endAngle) / 2;
        const gg = el('svg:g', {class: G.arcs[k].kind === 'type' ? 'nd arc quiet' : 'nd arc', 'data-id': k, tabindex: 0}, el('svg:title', {}, G.arcs[k].t),
                      el('svg:path', {d: arc(g), style: G.arcs[k].kind === 'type' ? null : `fill:hsl(${arcHue(g.index)} 55% 48%)`}));
        const name = G.arcs[k].t.length > 30 ? G.arcs[k].t.slice(0, 29) + '…' : G.arcs[k].t;
        gg.append(rotText(name, mid, R + 24, 'cap'));
        labels.push({g: gg, pri: g.value, ...box(Math.sin(mid) * (R + 24), -Math.cos(mid) * (R + 24), mid, name.length), sub: false});
        gg.onclick = () => pickGroup(k);
        gg.onkeydown = e => { if (e.key === 'Enter') pickGroup(k); };
        gg.onmouseenter = () => light(k, true);
        gg.onmouseleave = () => light(k, false);
        arcs.append(gg);
    }
    cull(labels);
    svg.append(ribs, arcs);
    stage.append(svg);
    if (nats) $('radial-chips').append(Object.assign(el('button', {type: 'button', 'aria-pressed': String(F.nat)}, 'Nationality'),
                                                     {onclick: () => { F.nat = !F.nat; save(); draw(); }}));
    if (within) $('radial-chips').append(Object.assign(el('button', {type: 'button', 'aria-pressed': String(F.self)}, 'Within groups'),
                                                       {onclick: () => { F.self = !F.self; save(); draw(); }}));
    home = room(R + 24, longest(labels));
    setView(home);
    relabel();
    return true;
}
function pickGroup(k) {                                // an arc: its members in the column, its ribbons lit
    const G = D.grouping, a = G.arcs[k];
    const on = svg.dataset.sel !== k;
    svg.dataset.sel = on ? k : '';
    svg.classList.toggle('picked', on);
    for (const r of svg.querySelectorAll('.rb')) r.classList.toggle('mine', on && (r.dataset.a === k || r.dataset.b === k));
    for (const g of svg.querySelectorAll('.arc')) g.classList.toggle('sel', on && g.dataset.id === k);
    if (!on) return side.clear();
    const KIND = {group: 'House or branch', org: 'Organization', country: 'Country', type: 'Type', other: ''};
    const rows = Object.keys(N).filter(b => G.of[b] === k && shows(b)).sort(byTitle)
        .map(b => ({b, t: N[b].t, s: N[b].s, href: '#' + b, title: 'Centre here'}));
    side.card({t: a.t, k: KIND[a.kind], sub: [], acts: [], groups: [{label: 'Members', rows}]});
}

/* the radial tree: the focus (or the archive's trees' roots) at the centre, rings by distance, each branch kept
   together. Every link the tree does not carry is bundled: it runs up its end's parents to their meeting point
   and down again (d3.curveBundle), so links between branches share paths and read as flows between branches */
function drawTree(T, focus) {
    const {all, gap, maxd} = layout(T);
    if (all.length < 2 && !focus) {
        stage.append(el('p', {class: 'meta pad'}, el('a', {href: '#', id: 'radial-none'}, 'Reset them')));
        $('radial-none').onclick = e => { e.preventDefault(); side.reset(); };
        return;
    }
    const R = maxd * gap + 14;                                          // the outer ring; room() keeps the names' space around it
    svg = el('svg:svg', {class: 'radial-svg treev', role: 'img', 'aria-label': focus ? `Links of ${N[focus].t}` : 'The archive as a radial tree'});
    svg.append(el('svg:defs', {}, el('svg:clipPath', {id: 'rclip', clipPathUnits: 'objectBoundingBox'},
                                     el('svg:circle', {cx: .5, cy: .5, r: .5}))));
    const rings = el('svg:g', {class: 'rings'}), links = el('svg:g', {class: 'links'}),
          chords = el('svg:g', {class: 'chords'}), nodes = el('svg:g', {class: 'nodes'});
    for (let d = 1; d <= maxd; d++) rings.append(el('svg:circle', {r: d * gap}));
    const at = {};
    for (const n of all) {
        if (n.id == null) continue;
        at[n.id] = n;
        if (n.parent && n.parent.id != null) {
            const s = n.parent, m = (s.r + n.r) / 2;
            links.append(el('svg:path', {'data-a': s.id, 'data-b': n.id,
                d: s.r ? `M${P(s.a, s.r)}C${P(s.a, m)} ${P(n.a, m)} ${P(n.a, n.r)}` : `M0,0L${xy(n)}`}));
        }
    }
    const up = n => { const c = []; for (let x = n; x; x = x.parent) c.push(x); return c; };
    const line = HAS ? d3.lineRadial().curve(d3.curveBundle.beta(.85)).angle(p => p.a).radius(p => p.r) : null;
    let nchords = 0;
    for (const [a, b, edge, , , sp] of D.edges) {
        if (!at[a] || !at[b] || !eon(edge, sp) || T.links.has(a + '|' + b) || T.links.has(b + '|' + a)) continue;
        const s = at[a], t = at[b];
        let d;
        if (line) {                                    // up from a to the meeting point, down to b
            const ua = up(s), ub = up(t), inb = new Set(ub);
            const i = ua.findIndex(x => inb.has(x)), top = ua[i];
            d = line([...ua.slice(0, i + 1), ...ub.slice(0, ub.indexOf(top)).reverse()]);
        } else d = `M${xy(s)}Q${((s.x + t.x) / 2 * .32).toFixed(1)},${((s.y + t.y) / 2 * .32).toFixed(1)} ${xy(t)}`;
        chords.append(el('svg:path', {'data-a': a, 'data-b': b, 'data-edge': edge, style: `stroke:${colour(edge)}`, d},
                         el('svg:title', {}, `${N[a].t} — ${N[b].t} · ${edge}`)));
        nchords++;
    }
    const labels = [];
    for (const n of Object.values(at)) {
        const v = N[n.id], centre = n.depth === 0, leaf = !n.kids.length;
        const r = centre ? 16 : v.img ? 10 : 7.5;
        const g = node(n.id, n.x, n.y, r, labels, centre ? 1e9 : n.kids.length * 100 + (adj[n.id] || []).length,
                       !leaf || centre, `${centre ? ' centre' : ''}${n.busy ? ' busy' : ''}`, centre ? null : n.a);
        if (n.busy) {
            g.prepend(el('svg:circle', {class: 'halo', r: r + 4}));
            g.querySelector('.cap').textContent += ` +${n.busy}`;
        }
        nodes.append(g);
    }
    cull(labels);
    svg.append(rings, chords, links, nodes);
    stage.append(svg);
    home = room(R, longest(labels));
    setView(home);
    relabel();
}

function draw() {
    const focus = focusOf(), depth = F.depth;
    stage.replaceChildren(); svg = null; home = null; LABELS = [];
    $('radial-depth').value = depth;
    $('radial-depth').parentElement.hidden = !focus;
    if (!Object.keys(N).length) { return; }
    chips(focus);
    const T = tree(focus, depth);
    $('radial-mode').replaceChildren(...(focus                         // centred: the entry, and the way back
        ? [el('span', {class: 'rad-focus'}, N[focus].t, el('a', {href: '#', title: 'Back to the whole archive', 'aria-label': 'Back to the whole archive'}, '×'))]
        : []));
    let mode = modeOf(focus);
    if (mode === 'group' && !HAS) mode = focus ? 'tree' : 'chord';
    const set = new Set();
    if (focus) { const walk = n => { set.add(n.id); n.kids.forEach(walk); }; walk(T.root); }
    if (mode === 'group' && drawGroups(focus ? set : null)) return modes(focus, mode);
    if (mode === 'chord' && (focus ? drawChord({root: {kids: [T.root]}}, set) : drawChord(T))) return modes(focus, mode);
    drawTree(T, focus);
    modes(focus, 'tree');
}

function light(id, on) {
    if (!svg) return;
    svg.classList.toggle('hl', on);
    for (const x of svg.querySelectorAll(`[data-a="${id}"],[data-b="${id}"]`)) {
        x.classList.toggle('on', on);
        svg.querySelector(`.nd[data-id="${x.dataset.a === id ? x.dataset.b : x.dataset.a}"]`)?.classList.toggle('on', on);
    }
    svg.querySelector(`.nd[data-id="${id}"]`)?.classList.toggle('on', on);
}

function show(id) {
    window.HydraPicked = id;
    const v = N[id];
    const go = o => ({b: o, t: N[o].t, s: N[o].s, href: '#' + o, title: 'Centre here', off: !shows(o)});
    const groups = [];
    if (v.pid) groups.push({label: 'Placed under', rows: [go(v.pid)]});
    if (kidsOf[id]) groups.push({label: 'Placed under it', rows: kidsOf[id].map(go)});
    /* the relations are the shared card's (the server's); the tree's own two groups follow them */
    const where = [...v.c.map(i => D.sets.collection[i]), ...v.g.map(i => D.sets.group[i])].join(' · ');
    side.card({b: id, t: v.t, k: v.k, s: v.s, img: v.img, sub: [v.former ? 'former' : '', where],
               acts: [focusOf() === id ? {icon: 'target', label: 'Whole archive', href: '#'} : {icon: 'crosshair', label: 'Centre here', href: '#' + id}],
               groups});
}

/* pan and zoom: the viewBox follows the wheel (about the pointer) and a drag */
stage.addEventListener('wheel', e => {
    if (!svg) return;
    e.preventDefault();
    touched = true;
    const b = svg.getBoundingClientRect(), f = Math.exp(e.deltaY * .0015);
    const w = Math.min(home.w * 3, Math.max(home.w / 40, view.w * f)), k = w / view.w;
    const px = view.x + (e.clientX - b.left) / b.width * view.w, py = view.y + (e.clientY - b.top) / b.height * view.h;
    setView({x: px - (px - view.x) * k, y: py - (py - view.y) * k, w, h: view.h * k});
}, {passive: false});
let drag = null;
stage.addEventListener('pointerdown', e => {
    if (!svg || e.target.closest('.nd,button')) return;
    drag = {x: e.clientX, y: e.clientY, v: view};
    stage.setPointerCapture(e.pointerId);
});
stage.addEventListener('pointermove', e => {
    if (!drag) return;
    if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) > 3) touched = true;
    const s = view.w / svg.getBoundingClientRect().width;
    setView({...drag.v, x: drag.v.x - (e.clientX - drag.x) * s, y: drag.v.y - (e.clientY - drag.y) * s});
});
stage.addEventListener('pointerup', () => { drag = null; });

$('radial-depth').onchange = e => { F.depth = +e.target.value; save(); draw(); };
$('radial-fit').onclick = () => { if (fitArgs) { home = room(...fitArgs); setView(home); } };
/* fit-first: the desktop shell styles the frame after the page is in, so the stage changes size after the first fit;
   until the reader zooms or pans, a change of size fits the drawing again, and it shows once the size holds */
let rz;
new ResizeObserver(() => { clearTimeout(rz); rz = setTimeout(() => {
    if (svg && fitArgs && !touched) { home = room(...fitArgs); setView(home); }
    stage.classList.add('fitted');
}, 120); }).observe(stage);
setTimeout(() => stage.classList.add('fitted'), 900);
addEventListener('hashchange', () => { F.focus = focusOf() || ''; save(); draw(); });
draw();
})();
