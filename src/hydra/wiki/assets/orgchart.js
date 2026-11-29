/* orgchart.js — the Org Chart (wiki/orgchart.py picks what to draw for the address: ?c=&focus=&depth=&edges=, as the Graph).
   Every entry is the Org Chart's Links card (linkcards.js: its kind over its name, its role in italics, the facts bubble
   on its corner); the arrangement buttons assemble them by their relationships:
     Directed  the Links view's layers (dag), each part of the graph on its own, the parts in rows
     Radial    a wheel round the selected or busiest entry: rings by steps, each branch kept together; a tree link is one
               curve along its two rays, any other bundled through the tree; the other parts as small wheels under it
     Focus     one entry (a double click on its card): its neighbours round it, theirs beyond, the rest receded to a ring
     Groups    quiet regions by Community (Louvain), Kind or Collection; links between two bundled through their edges
   Motion: one GSAP timeline per switch. A card tweens x / y only and is never re-rendered; the cards start one after
   another (at most STAG apart) in the arrangement's own order; every arrangement is centred on one origin, so the
   view only zooms; each line is redrawn every frame from its two cards' places, its route held in its ends' own frame
   and morphed from the old to the new, cut at the card edges (past BIG cards the in-flight lines are drawn on a canvas).
   A switch mid-flight starts from where the cards are; prefers-reduced-motion places them at once. The rail's filter
   re-assembles: cards leaving fade where they stand, cards entering fade in at their places.
   Address: ?layout=directed|radial|focus|groups &by=community|kind|c (also kept per reader); #<body> picks that entry (an
   old Org Chart link), or focuses the chart on it when it is not drawn; review flags ?slow=<n>
   (n times slower) and ?hold=<0..1> (the first switch stops at that point). Lines take their type's colour
   (wiki.yaml link_colours, else the palette's slot); the wiki's CSS variables restyle everything in place. */
(() => {
'use strict';
const D = JSON.parse(document.getElementById('oc-data').textContent);
const N = D.nodes, NS = 'http://www.w3.org/2000/svg', $ = id => document.getElementById(id), Q = new URLSearchParams(location.search);
const stage = $('oc-stage');
const X = (() => { try { return JSON.parse(document.getElementById('vside-data').textContent); } catch { return {}; } })();
const TYPES = Object.keys(D.types), ON = new Set(D.on);
const {card, dag, polyline} = HydraLinkCards;
/* a link type's colour is Symbology's link_colours; one it has none for takes the next categorical slot in the order Symbology lists the types */
const colour = t => (D.colours || {})[t] || HydraPalette.slot((D.order || []).indexOf(t));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids.filter(k => k != null));
    return x;
};
const pref = {get: k => { try { return hydraPrefs.get(k); } catch { return null; } }, set: (k, v) => { try { hydraPrefs.set(k, v); } catch {} }};

/* ---- motion: GSAP when it is there, else every change lands at once (motion.js: HydraMotion) ---- */
const {G, REDUCED, EASE, OUT, MOVE, T, instant, hold} = HydraMotion;
const STAG = .18, BIG = 250;   // a whole re-assembly: .42 + .18 = .60 s

/* ---- the address is the state ---- */
const url = change => {
    const q = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(change)) v == null || v === '' ? q.delete(k) : q.set(k, v);
    return location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '');
};
const goTo = change => { location.href = url(change); };
const page = id => (D.page || '/e/{}').replace('{}', encodeURIComponent(id));

/* the bar: link-type chips, the focus, depth, fit. A chip never leaves none on (that would mean the default) */
$('oc-chips').replaceChildren(...TYPES.map(t => {
    const b = mk('button', {type: 'button', 'aria-pressed': String(ON.has(t)), style: `--k:${colour(t)}`}, t);
    b.onclick = () => {
        const s = new Set(ON);
        s.has(t) ? s.delete(t) : s.add(t);
        goTo({edges: TYPES.filter(x => s.has(x)).join(',') || t});
    };
    return b;
}));
if (D.focus && N[D.focus]) {
    $('oc-focus').replaceChildren(mk('span', {class: 'rad-focus'}, N[D.focus].t,
        Object.assign(mk('a', {href: '#', title: 'Back to the whole archive', 'aria-label': 'Back to the whole archive'}, '×'),
                      {onclick: e => { e.preventDefault(); goTo({focus: null, depth: null}); }})));
    $('oc-depth').parentElement.hidden = false;
    $('oc-depth').value = String(D.depth);
    $('oc-depth').onchange = e => goTo({depth: e.target.value});
}

/* ---- the world: cards (HTML) over one svg of lines; in flight past BIG cards the lines go on a canvas under them ---- */
stage.innerHTML = '<canvas class=gr-cv hidden></canvas><div class=ocw><svg class=oce width=1 height=1><defs></defs><g class=gr-deco></g><g class=gr-lines></g></svg></div>';
const world = stage.querySelector('.ocw'), svg = world.querySelector('svg'), decoG = svg.querySelector('.gr-deco'), lineG = svg.querySelector('.gr-lines');
const cv = stage.querySelector('canvas');
svg.querySelector('defs').innerHTML = TYPES.map((t, i) => `<marker id=gr-ar-${i} viewBox="0 0 10 10" refX=10 refY=5 markerUnits=userSpaceOnUse markerWidth=9 markerHeight=9 orient=auto-start-reverse>`
    + `<path d="M0,0L10,5L0,10z" style="fill:${colour(t)}"/></marker>`).join('');
const byTitleId = (a, b) => N[a].t.localeCompare(N[b].t);
world.style.width = '100000px';                       // so a card or label takes its own width when measured, as org.js does
world.insertAdjacentHTML('beforeend', Object.keys(N).sort(byTitleId).map(b => card(b, N[b], {t: N[b].t, former: N[b].former, href: page(b)})).join(''));
const nodes = [...world.querySelectorAll('.occ')].map(el => ({id: el.dataset.id, n: N[el.dataset.id], el, w: el.offsetWidth, h: el.offsetHeight,
                                                              x: 0, y: 0, p: 1, shown: false, on: true}));
const byId = Object.fromEntries(nodes.map(d => [d.id, d]));
/* a link as the Links view draws it: a the upper end, b the lower (graph.py `ways`); an arrow at a unless it runs sideways */
const links = D.edges.map(([src, tgt, t, va, vb, sp], i) => {
    const [top, k, l] = (D.ways || [])[i] || [0, 'side', ''], a = top ? tgt : src, b = top ? src : tgt;
    return {i, src, tgt, t, va, vb, sp, k, l, a, b, A: byId[a], B: byId[b], shown: false, on: true};
}).filter(l => l.A && l.B && l.a !== l.b);
for (const l of links) {
    l.el = document.createElementNS(NS, 'path');
    l.el.setAttribute('class', `ocl ${l.k}`);
    l.el.style.setProperty('--lc', colour(l.t));
    if (l.k !== 'side') l.el.setAttribute('marker-start', `url(#gr-ar-${TYPES.indexOf(l.t)})`);
    l.el.style.display = 'none';
    l.el.innerHTML = `<title>${esc(`${N[l.src].t} → ${N[l.tgt].t}: ${l.va}`)}</title>`;
    lineG.append(l.el);
    const text = l.l || l.va;
    if (text) {
        l.lab = mk('span', {class: 'ocel'}, text);
        world.append(l.lab);
        l.lw = l.lab.offsetWidth; l.lh = l.lab.offsetHeight;
        l.lab.style.display = 'none';
    }
}
for (const d of nodes) { d.el.style.width = d.w + 'px'; d.el.style.display = 'none'; }   // measured once: never re-wraps
world.style.width = '0px';
const deg = d => d.vdeg || 0;
const isOrg = s => /Company|Organization|PublicBody|LegalEntity/.test(s);
const kindRank = d => isOrg(d.n.s) ? 0 : d.n.s === 'Position' ? 1 : 2;
const byTitle = (a, b) => a.n.t.localeCompare(b.n.t);

/* ---- the column: Filter and Selected (viewside.js) ---- */
const side = HydraSide({el: document.querySelector('.vside'), key: 'hydra-orgchart:' + location.pathname, nodes: N, links: [],
                        sets: D.sets, conf: D.conf, colour, onchange: () => go(mode), title: b => N[b]?.t,
                        onfeature: f => byId[f.b] ? pick(f.b) : goTo({focus: f.b}),      // the rail's Find: in the graph, or focused on
                        pick: b => byId[b] ? pick(b) : false});

/* ---- what shows: the rail's filter; an entry left with no shown link leaves too ---- */
let vis = [], vlinks = [], nbr = new Map();
function visibility() {
    for (const d of nodes) d.vdeg = 0;
    vlinks = links.filter(l => (l.on = side.shows(l.a) && side.shows(l.b) && side.held(l.sp)));
    nbr = new Map(nodes.map(d => [d, []]));
    for (const l of vlinks) { l.A.vdeg++; l.B.vdeg++; nbr.get(l.A).push(l.B); nbr.get(l.B).push(l.A); }
    for (const d of nodes) d.on = d.vdeg > 0;
    vis = nodes.filter(d => d.on);
}
function components(list) {
    const up = new Map(list.map(d => [d, d])), find = d => { while (up.get(d) !== d) d = up.get(d); return d; };
    for (const l of vlinks) { const a = find(l.A), b = find(l.B); if (a !== b) up.set(a, b); }
    const out = new Map();
    for (const d of list) (out.get(find(d)) || out.set(find(d), []).get(find(d))).push(d);
    return [...out.values()].sort((a, b) => b.length - a.length);
}
const hub = list => [...list].sort((a, b) => deg(b) - deg(a) || byTitle(a, b))[0];

/* ---- geometry ---- */
const lerp = (a, b, t) => a + (b - a) * t;
const TAU = 2 * Math.PI, norm = a => ((a % TAU) + TAU) % TAU;
function pav(want, gap) {                              // least squares to `want`, keeping x[i+1] - x[i] >= gap[i] (pool adjacent violators)
    const off = [0], pools = [], x = [];
    for (let i = 1; i < want.length; i++) off[i] = off[i - 1] + gap[i - 1];
    want.forEach((v, i) => {
        pools.push({v: v - off[i], w: 1, n: 1});
        while (pools.length > 1 && pools.at(-2).v > pools.at(-1).v) {
            const b = pools.pop(), a = pools.at(-1);
            a.v = (a.v * a.w + b.v * b.w) / (a.w + b.w); a.w += b.w; a.n += b.n;
        }
    });
    let i = 0;
    for (const p of pools) for (let k = 0; k < p.n; k++, i++) x[i] = p.v + off[i];
    return x;
}
const perimeter = (a, b) => Math.PI * (3 * (a + b) - Math.sqrt((3 * a + b) * (a + 3 * b)));
/* cards on an ellipse, each as near its wanted angle (0 at the top, clockwise) as it can be without touching its
   neighbours: the least angle between two is what their extents along the ellipse need there. A ring too short grows */
function ring(items, rx, ry, pad = 16) {
    const at = (it, a) => { it.a = a; it.x = rx * Math.sin(a); it.y = -ry * Math.cos(a); };
    if (items.length < 2) { items.forEach(it => at(it, it.a0)); return {rx, ry}; }
    for (let tries = 0; tries < 60; tries++) {
        const its = items.map(it => ({it, a0: norm(it.a0)})).sort((p, q) => p.a0 - q.a0), n = its.length;
        const speed = a => Math.hypot(rx * Math.cos(a), ry * Math.sin(a)) || 1;
        const ext = (d, a) => { const tx = rx * Math.cos(a), ty = ry * Math.sin(a), s = Math.hypot(tx, ty) || 1; return (d.w / 2 * Math.abs(tx) + d.h / 2 * Math.abs(ty)) / s; };
        const need = its.map((p, i) => {
            const q = its[(i + 1) % n], gapA = (q.a0 - p.a0 + TAU) % TAU || TAU, mid = p.a0 + gapA / 2;
            return (ext(p.it.d, p.a0) + ext(q.it.d, q.a0) + pad) / speed(mid);
        });
        if (need.reduce((s, v) => s + v, 0) > TAU * .97) { rx *= 1.07; ry *= 1.07; continue; }
        let cut = 0, best = -Infinity;                 // unroll the circle after the gap with the most room to spare
        its.forEach((p, i) => { const g = (its[(i + 1) % n].a0 - p.a0 + TAU) % TAU - need[i]; if (g > best) { best = g; cut = i; } });
        const seq = [...its.slice(cut + 1), ...its.slice(0, cut + 1)], gaps = [...need.slice(cut + 1), ...need.slice(0, cut + 1)];
        const base = seq[0].a0, want = seq.map(p => base + (p.a0 - base + TAU) % TAU);
        const x = pav(want, gaps.slice(0, n - 1));
        if (x[n - 1] - x[0] > TAU - gaps[n - 1] + 1e-6) { rx *= 1.05; ry *= 1.05; continue; }
        seq.forEach((p, i) => at(p.it, x[i]));
        return {rx, ry};
    }
    items.forEach(it => at(it, it.a0));
    return {rx, ry};
}
function sample(f, K = 28) { const out = []; for (let i = 0; i <= K; i++) out.push(f(i / K)); return out; }
const cubic = (p0, p1, p2, p3) => sample(t => {
    const u = 1 - t;
    return [u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0], u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]];
});
/* a bundle: a cubic B-spline through the control points, straightened by beta (as d3.curveBundle), clamped at its ends */
function bundle(P, beta = .85, K = 32) {
    const n = P.length - 1;
    if (n < 2) return P;
    const S = P.map((p, i) => [beta * p[0] + (1 - beta) * (P[0][0] + (P[n][0] - P[0][0]) * i / n), beta * p[1] + (1 - beta) * (P[0][1] + (P[n][1] - P[0][1]) * i / n)]);
    const C = [S[0], S[0], ...S, S[n], S[n]], segs = C.length - 3;
    return sample(t => {
        const s = Math.min(segs - 1e-9, t * segs), i = Math.floor(s), u = s - i;
        const b = [(1 - u) ** 3 / 6, (3 * u ** 3 - 6 * u * u + 4) / 6, (-3 * u ** 3 + 3 * u * u + 3 * u + 1) / 6, u ** 3 / 6];
        return [0, 1].map(k => b[0] * C[i][k] + b[1] * C[i + 1][k] + b[2] * C[i + 2][k] + b[3] * C[i + 3][k]);
    }, K);
}
function resample(pts, K = 24) {                       // K + 1 points evenly along the route, for the morph
    const len = [0];
    for (let i = 1; i < pts.length; i++) len[i] = len[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    const total = len.at(-1) || 1, out = [];
    for (let k = 0, j = 1; k <= K; k++) {
        const s = total * k / K;
        while (j < pts.length - 1 && len[j] < s) j++;
        const t = (s - len[j - 1]) / ((len[j] - len[j - 1]) || 1);
        out.push([lerp(pts[j - 1][0], pts[j][0], Math.min(1, t)), lerp(pts[j - 1][1], pts[j][1], Math.min(1, t))]);
    }
    return out;
}
/* a route in its own ends' frame: u along a -> b, v across it, in units of the distance a -> b. A card moving carries its
   lines' shapes with it, so a line never leaves its cards whatever the stagger */
const rel = (pts, S, E) => {
    const dx = E.x - S.x, dy = E.y - S.y, L2 = dx * dx + dy * dy || 1;
    return pts.map(([x, y]) => { const px = x - S.x, py = y - S.y; return [(px * dx + py * dy) / L2, (-px * dy + py * dx) / L2]; });
};
const abs = (uv, S, E) => { const dx = E.x - S.x, dy = E.y - S.y; return uv.map(([u, v]) => [S.x + u * dx - v * dy, S.y + u * dy + v * dx]); };
/* the route cut where it leaves its cards (intersectRect, along a polyline) */
function clip(pts, a, b) {
    const inside = (p, d) => Math.abs(p[0] - d.x) < d.w / 2 && Math.abs(p[1] - d.y) < d.h / 2;
    const exit = (P, R, d) => {
        const dx = R[0] - P[0], dy = R[1] - P[1];
        const tx = dx > 0 ? (d.x + d.w / 2 - P[0]) / dx : dx < 0 ? (d.x - d.w / 2 - P[0]) / dx : Infinity;
        const ty = dy > 0 ? (d.y + d.h / 2 - P[1]) / dy : dy < 0 ? (d.y - d.h / 2 - P[1]) / dy : Infinity;
        const t = Math.max(0, Math.min(1, tx, ty));
        return [P[0] + dx * t, P[1] + dy * t];
    };
    let i = 0, j = pts.length - 1;
    while (i < pts.length && inside(pts[i], a)) i++;
    while (j >= 0 && inside(pts[j], b)) j--;
    if (i > j) return null;
    return [i ? exit(pts[i - 1], pts[i], a) : pts[0], ...pts.slice(i, j + 1), j < pts.length - 1 ? exit(pts[j + 1], pts[j], b) : pts.at(-1)];
}

/* ======== the arrangements: each returns {pos, route, rank, deco, labels?, far?, fit?, exact?} ======== */

/* ---- Directed: the Links view's layers (dag), each part on its own, the parts in rows the stage's shape allows. Top
   down, as the Links view reads; a drawing far wider than the stage is laid left to right instead (as Mermaid's LR:
   the same layers, turned), whichever is nearer the stage's shape. Turned, a label would widen its whole gap, so the
   gaps are a fixed width and the labels show on their lines while a card is hovered ---- */
function directed() {
    const comps = components(vis), es = vlinks.map(l => ({a: l.a, b: l.b, i: l.i, l: l.l, k: l.k}));
    const hasUp = new Set(vlinks.filter(l => l.k !== 'side').map(l => l.b));
    const ordered = comps.map(c => c.sort((a, b) => hasUp.has(a.id) - hasUp.has(b.id) || deg(b) - deg(a) || byTitle(a, b)).map(d => d.id));
    const r = stage.getBoundingClientRect(), ratio = r.height ? Math.max(.3, (r.width - 48) / Math.max(1, r.height - 76)) : 1.6;
    const lay = lr => {
        const turn = s => lr ? {w: s.h, h: s.w} : s;
        const size = Object.fromEntries(vis.map(d => [d.id, turn({w: d.w, h: d.h})])), lsize = {};
        for (const l of vlinks) if (l.lab) lsize[l.i] = turn({w: l.lw, h: l.lh});
        const laid = ordered.map(ids => {
            const g = dag(ids, lr ? es.map(e => ({...e, l: ''})) : es, size, lsize), pos = new Map(), routes = new Map(), labels = new Map();
            /* a card's line ends spread along the edge they leave by, in the order of where they head (as org.js) */
            const ends = {};
            for (const c of g.chains) for (const [n, to, k] of [[c.way[0], c.way[1], 0], [c.way.at(-1), c.way.at(-2), 1]])
                (ends[n.key + (to.y < n.y ? '^' : 'v')] ??= []).push({c, k, n, to});
            for (const list of Object.values(ends)) {
                list.sort((a, b) => a.to.x - b.to.x);
                list.forEach(({c, k, n, to}, i) => {
                    const at = list.length < 2 || Math.abs(to.y - n.y) < n.h / 2 ? null
                        : {x: n.x + n.w * .7 * ((i + .5) / list.length - .5), y: n.y + (to.y < n.y ? -n.h / 2 : n.h / 2)};
                    (c.at ??= [])[k] = at;
                });
            }
            const WIDE = 26;                             // turned: each layer's gap this much wider
            const xy = lr ? (n, x, y) => [y + n.layer * WIDE, x] : (n, x, y) => [x, y];
            for (const n of Object.values(g.node)) if (n.id) { const [x, y] = xy(n, n.x, n.y); pos.set(byId[n.id], {x, y}); }
            for (const {e, way, at} of g.chains) {
                const p = [xy(way[0], way[0].x, way[0].y)];
                if (at?.[0]) p.push(xy(way[0], at[0].x, at[0].y));
                for (const n of way.slice(1, -1)) p.push(xy(n, n.x, n.y));
                if (at?.[1]) p.push(xy(way.at(-1), at[1].x, at[1].y));
                p.push(xy(way.at(-1), way.at(-1).x, way.at(-1).y));
                routes.set(e.i, p);
                const lab = way.find(n => n.lab);
                if (lab) { const [x, y] = xy(lab, lab.x, lab.y); labels.set(e.i, {x, y}); }
            }
            const layers = Math.max(0, ...Object.values(g.node).map(n => n.layer));
            return {pos, routes, labels, w: lr ? g.h + layers * WIDE : g.w, h: lr ? g.w : g.h};
        });
        const area = laid.reduce((n, g) => n + (g.w + 80) * (g.h + 80), 0);
        const lim = Math.max(...laid.map(g => g.w), Math.sqrt(area * ratio));
        const rows = [];
        for (const g of laid) {
            const row = rows.at(-1), w = row ? row.w + 80 + g.w : Infinity;
            if (row && w <= lim) { row.gs.push(g); row.w = w; row.h = Math.max(row.h, g.h); }
            else rows.push({gs: [g], w: g.w, h: g.h});
        }
        const full = Math.max(...rows.map(x => x.w)), pos = new Map(), routes = new Map(), labels = new Map();
        let y = 0;
        for (const row of rows) {
            let x = (full - row.w) / 2;
            for (const g of row.gs) {
                for (const [d, p] of g.pos) pos.set(d, {x: p.x + x, y: p.y + y});
                for (const [i, p] of g.routes) routes.set(i, p.map(([px, py]) => [px + x, py + y]));
                for (const [i, p] of g.labels) labels.set(i, {x: p.x + x, y: p.y + y});
                x += g.w + 80;
            }
            y += row.h + 80;
        }
        return {pos, routes, labels, lr, off: Math.abs(Math.log(full / Math.max(1, y - 80) / ratio))};
    };
    let L = lay(false);
    if (L.off > Math.log(1.6)) { const turned = lay(true); if (turned.off < L.off) L = turned; }
    const along = [...L.pos.values()].map(p => L.lr ? p.x : p.y), a0 = Math.min(...along), a1 = Math.max(...along);
    return {pos: L.pos, exact: true, route: l => L.routes.get(l.i), labels: L.labels, deco: '',
            rank: new Map([...L.pos].map(([d, p]) => [d, ((L.lr ? p.x : p.y) - a0) / ((a1 - a0) || 1)]))};
}

/* ---- the wheel: a centre, rings by steps from it, each branch kept together (the Radial page's tidy layout) ---- */
function wheel(comp, centre, maxDepth = Infinity) {
    /* the rings take the stage's shape (cards are wider than tall, so never narrower than a circle less a little) */
    const r = stage.getBoundingClientRect(), aspect = r.height ? Math.min(1.6, Math.max(.9, (r.width - 48) / Math.max(1, r.height - 76))) : 1.45;
    const inComp = new Set(comp), depth = new Map([[centre, 0]]), parent = new Map(), kids = new Map([[centre, []]]);
    const order = (a, b) => kindRank(a) - kindRank(b) || deg(b) - deg(a) || byTitle(a, b);
    const q = [centre];
    while (q.length) {
        const d = q.shift();
        if (depth.get(d) >= maxDepth) continue;
        for (const o of [...new Set(nbr.get(d))].filter(o => inComp.has(o)).sort(order)) if (!depth.has(o)) {
            depth.set(o, depth.get(d) + 1); parent.set(o, d); kids.get(d).push(o); kids.set(o, []); q.push(o);
        }
    }
    const leaves = [], all = [];
    const walk = d => { all.push(d); kids.get(d).length ? kids.get(d).forEach(walk) : leaves.push(d); };
    walk(centre);
    const u = new Map();
    let p = 0, prev = null;
    for (const l of leaves) { if (prev) p += parent.get(prev) === parent.get(l) ? 1 : 2; u.set(l, p); prev = l; }
    const total = Math.max(1, p + 2);
    const place = d => { const k = kids.get(d); if (k.length) { k.forEach(place); u.set(d, (u.get(k[0]) + u.get(k.at(-1))) / 2); } };
    place(centre);
    const maxd = Math.max(0, ...depth.values()), rings = [{rx: 0, ry: 0}], pos = new Map([[centre, {x: 0, y: 0}]]);
    /* each ring as close in as it can be: it grows only until none of its cards touches a card already placed. A step
       with more cards than its ring holds side by side is staggered over up to four tracks, in turn by angle, so a
       wide family keeps its order without one vast ring (rx, ry: the middle track's; ox, oy: the outermost's) */
    const placed = [[0, 0, centre.w, centre.h]], hits = (it, pad) => placed.some(([x, y, w, h]) =>
        Math.abs(it.x - x) < (w + it.d.w) / 2 + pad && Math.abs(it.y - y) < (h + it.d.h) / 2 + pad);
    for (let k = 1; k <= maxd; k++) {
        const items = all.filter(d => depth.get(d) === k).map(d => ({d, a0: TAU * u.get(d) / total}));
        const hm = Math.max(...items.map(i => i.d.h)), prev = rings[k - 1];
        let ry = (prev.oy ?? prev.ry) + hm + 40, rx = Math.max((prev.ox ?? prev.rx) + 60, ry * aspect);
        const tracks = Math.max(1, Math.min(4, Math.ceil(items.reduce((s, it) => s + it.d.w + 16, 0) / perimeter(rx, ry))));
        const byAngle = [...items].sort((p, q) => p.a0 - q.a0), got = [];
        for (let j = 0; j < tracks; j++) {
            const its = byAngle.filter((_, i) => i % tracks === j);
            let g;
            for (let tries = 0; tries < 80; tries++) {
                g = ring(its, rx, ry);
                if (!its.some(it => hits(it, 22))) break;
                rx = g.rx * 1.05; ry = g.ry * 1.05;
            }
            for (const it of its) { pos.set(it.d, {x: it.x, y: it.y, a: it.a}); placed.push([it.x, it.y, it.d.w, it.d.h]); }
            got.push(g);
            ry = g.ry + hm + 14; rx = Math.max(g.rx + 40, ry * aspect);
        }
        const mid = got[(got.length - 1) >> 1];
        rings.push({rx: mid.rx, ry: mid.ry, ox: got.at(-1).rx, oy: got.at(-1).ry, n: items.length});
    }
    return {pos, depth, parent, rings, maxd};
}
function wheelRoute(W, l) {
    const P = d => W.pos.get(d), a = l.A, b = l.B;
    if (W.parent.get(b) === a || W.parent.get(a) === b) {               // a tree link: one gentle curve along the two rays
        const [s, t] = W.parent.get(b) === a ? [a, b] : [b, a];
        const ks = W.depth.get(s), kt = W.depth.get(t);
        let pts;
        if (!ks) pts = [[P(s).x, P(s).y], [P(t).x, P(t).y]];
        else {
            const rs = W.rings[ks], rt = W.rings[kt], rx = (rs.rx + rt.rx) / 2, ry = (rs.ry + rt.ry) / 2, as = P(s).a, at = P(t).a;
            const cx = W.cx || 0, cy = W.cy || 0;
            pts = cubic([P(s).x, P(s).y], [cx + rx * Math.sin(as), cy - ry * Math.cos(as)], [cx + rx * Math.sin(at), cy - ry * Math.cos(at)], [P(t).x, P(t).y]);
        }
        return s === a ? pts : pts.reverse();
    }
    const up = d => { const c = []; for (let x = d; x; x = W.parent.get(x)) c.push(x); return c; };   // any other link: bundled through the tree
    const ua = up(a), ub = up(b), inb = new Set(ub), i = ua.findIndex(x => inb.has(x));
    if (i < 0) return [[P(a).x, P(a).y], [P(b).x, P(b).y]];
    const top = ua[i], path = [...ua.slice(0, i + 1), ...ub.slice(0, ub.indexOf(top)).reverse()];
    return bundle(path.map(d => [P(d).x, P(d).y]), .85);
}
const drawn = W => W.rings.slice(1).filter(r => r.n > 2);                     // a ring of one or two cards is not drawn
const ringDeco = W => drawn(W).map(r => `<ellipse class=gr-ring cx=0 cy=0 rx="${r.rx.toFixed(1)}" ry="${r.ry.toFixed(1)}"/>`).join('');
const ringBox = W => drawn(W).map(r => [-r.ox, -r.oy, r.ox, r.oy]);
const centreOf = () => [picked, focusId, D.focus].map(b => byId[b]).find(d => d && d.on);
function radial() {
    const comps = components(vis), want = centreOf();
    const main = want ? comps.find(c => c.includes(want)) : comps[0];
    const W = wheel(main, want || hub(main));
    const pos = new Map(W.pos), rank = new Map([...W.depth].map(([d, k]) => [d, k / (W.maxd || 1)])), of = new Map(main.map(d => [d, W]));
    /* the other parts: each its own small wheel round its own hub, in a row under the main one */
    const small = comps.filter(c => c !== main).map(c => wheel(c, hub(c)));
    const box = w => {
        const ps = [...w.pos].map(([d, p]) => [p.x - d.w / 2, p.y - d.h / 2, p.x + d.w / 2, p.y + d.h / 2]);
        return [Math.min(...ps.map(p => p[0])), Math.min(...ps.map(p => p[1])), Math.max(...ps.map(p => p[2])), Math.max(...ps.map(p => p[3]))];
    };
    const mb = box(W), boxes = small.map(box), rowW = boxes.reduce((s, b) => s + b[2] - b[0] + 70, -70);
    let x = -rowW / 2;
    small.forEach((w, i) => {
        const b = boxes[i], dx = x - b[0], dy = mb[3] + 90 - b[1];
        for (const [d, p] of w.pos) { p.x += dx; p.y += dy; pos.set(d, p); rank.set(d, 1); of.set(d, w); }
        w.cx = dx; w.cy = dy;
        x += b[2] - b[0] + 70;
    });
    return {pos, rank, deco: ringDeco(W), regions: ringBox(W), route: l => wheelRoute(of.get(l.A), l)};
}

/* ---- Focus: one entry, its neighbours unfold round it, theirs beyond; the rest recede to a faint outer ring ---- */
function focus() {
    const c = centreOf() || hub(vis), comp = components(vis).find(x => x.includes(c));
    const W = wheel(comp, c, 2), pos = new Map(W.pos), far = new Set(vis.filter(d => !W.pos.has(d)));
    const rank = new Map([...W.depth].map(([d, k]) => [d, k / 2]));
    const last = W.rings.at(-1), items = [...far].map(d => ({d, a0: Math.atan2(d.x - c.x, -(d.y - c.y)) || 0}));
    ring(items, last.rx + 300, last.ry + 170, 10);
    for (const it of items) { pos.set(it.d, {x: it.x, y: it.y}); rank.set(it.d, 1); }
    return {pos, rank, far, fit: [...W.pos.keys()], deco: ringDeco(W), regions: ringBox(W),
            route: l => W.pos.has(l.A) && W.pos.has(l.B) ? wheelRoute(W, l) : [[pos.get(l.A).x, pos.get(l.A).y], [pos.get(l.B).x, pos.get(l.B).y]]};
}

/* ---- Groups: clusters as quiet regions; a link between two clusters bundled through the regions' facing edges ---- */
function louvain(list) {                                // one level of local moves, then a lone entry joins its best-linked group
    const com = new Map(list.map((d, i) => [d, i])), tot = new Map(list.map((d, i) => [i, deg(d)])), m2 = vlinks.length * 2 || 1;
    const order = [...list].sort((a, b) => deg(b) - deg(a) || byTitle(a, b));
    for (let pass = 0, moved = true; moved && pass < 30; pass++) {
        moved = false;
        for (const d of order) {
            const own = com.get(d), k = deg(d), w = new Map();
            for (const o of nbr.get(d)) w.set(com.get(o), (w.get(com.get(o)) || 0) + 1);
            tot.set(own, tot.get(own) - k);
            let best = own, gain = (w.get(own) || 0) - tot.get(own) * k / m2;
            for (const [c, kin] of w) { const g = kin - tot.get(c) * k / m2; if (g > gain + 1e-9) { gain = g; best = c; } }
            tot.set(best, tot.get(best) + k);
            if (best !== own) { com.set(d, best); moved = true; }
        }
    }
    const size = new Map();
    for (const c of com.values()) size.set(c, (size.get(c) || 0) + 1);
    for (const d of order) if (size.get(com.get(d)) === 1 && nbr.get(d).length) {
        const o = [...nbr.get(d)].sort((a, b) => size.get(com.get(b)) - size.get(com.get(a)))[0];
        size.set(com.get(d), 0); com.set(d, com.get(o)); size.set(com.get(o), size.get(com.get(o)) + 1);
    }
    return com;
}
const BY = ['community', 'kind', 'c'];
let groupBy = BY.includes(Q.get('by')) ? Q.get('by') : BY.includes(pref.get('hydra-org-by')) ? pref.get('hydra-org-by') : 'community';
function cluster(list) {                                // a hub in the middle, the rest round it, inner rings first
    const inner = new Set(list), within = new Map(list.map(d => [d, nbr.get(d).filter(o => inner.has(o)).length]));
    const h = [...list].sort((a, b) => within.get(a) - within.get(b) || deg(a) - deg(b) || byTitle(b, a)).at(-1), near = new Set(nbr.get(h));
    const rest = list.filter(d => d !== h).sort((a, b) => near.has(b) - near.has(a) || deg(b) - deg(a) || byTitle(a, b));
    const pos = new Map([[h, {x: 0, y: 0}]]);
    if (rest.length <= 2) {
        rest.forEach((d, i) => pos.set(d, {x: (i ? 1 : -1) * ((h.w + d.w) / 2 + 26), y: 0}));
        return {pos, hub: h};
    }
    let rx = (h.w + Math.max(...rest.map(d => d.w))) / 2 + 26, ry = (h.h + Math.max(...rest.map(d => d.h))) / 2 + 30, i = 0;
    const avg = rest.reduce((s, d) => s + .64 * (d.w + d.h) + 16, 0) / rest.length;
    while (i < rest.length) {
        const cap = Math.max(3, Math.floor(perimeter(rx, ry) / avg)), take = rest.slice(i, i + cap);
        const items = take.map((d, j) => ({d, a0: TAU * (j + .5) / take.length}));
        const got = ring(items, rx, ry, 12);
        for (const it of items) pos.set(it.d, {x: it.x, y: it.y});
        i += take.length;
        rx = got.rx + Math.max(...take.map(d => d.w)) + 30; ry = got.ry + Math.max(...take.map(d => d.h)) + 30;
    }
    return {pos, hub: h};
}
const collection = d => (D.sets?.collection || [])[d.n.c?.[0]] || '';
function groups() {
    const key = groupBy === 'community' ? (c => d => 'g' + c.get(d))(louvain(vis)) : groupBy === 'kind' ? d => d.n.k : collection;
    const by = new Map();
    for (const d of vis) (by.get(key(d)) || by.set(key(d), []).get(key(d))).push(d);
    const gs = [...by.entries()].map(([k, list]) => {
        const c = cluster(list), ps = [...c.pos].map(([d, p]) => [p.x - d.w / 2, p.y - d.h / 2, p.x + d.w / 2, p.y + d.h / 2]);
        const b = [Math.min(...ps.map(p => p[0])) - 24, Math.min(...ps.map(p => p[1])) - 40, Math.max(...ps.map(p => p[2])) + 24, Math.max(...ps.map(p => p[3])) + 24];
        return {k, list, c, b, name: groupBy === 'community' ? c.hub.n.t : k};
    }).sort((a, b) => b.list.length - a.list.length || a.name.localeCompare(b.name));
    /* order: the largest first, then whichever is most linked to those already placed */
    const of = new Map(gs.flatMap(g => g.list.map(d => [d, g]))), placed = [gs[0]], left = new Set(gs.slice(1)), tie = new Map(gs.map(g => [g, 0]));
    const bump = g => { for (const l of vlinks) { const a = of.get(l.A), b = of.get(l.B); if (a === g && b !== g) tie.set(b, tie.get(b) + 1); if (b === g && a !== g) tie.set(a, tie.get(a) + 1); } };
    bump(gs[0]);
    while (left.size) {
        const nx = [...left].sort((a, b) => tie.get(b) - tie.get(a) || b.list.length - a.list.length)[0];
        placed.push(nx); left.delete(nx); bump(nx);
    }
    const r = stage.getBoundingClientRect(), ratio = r.height ? r.width / r.height : 1.6, GAP = 56;
    const area = placed.reduce((n, g) => n + (g.b[2] - g.b[0] + GAP) * (g.b[3] - g.b[1] + GAP), 0);
    const lim = Math.max(...placed.map(g => g.b[2] - g.b[0]), Math.sqrt(area * ratio) * 1.2);
    const rows = [];
    for (const g of placed) {
        const w = g.b[2] - g.b[0], h = g.b[3] - g.b[1], row = rows.at(-1);
        if (row && row.w + GAP + w <= lim) { row.gs.push(g); row.w += GAP + w; row.h = Math.max(row.h, h); }
        else rows.push({gs: [g], w, h});
    }
    const full = Math.max(...rows.map(x => x.w)), pos = new Map(), rank = new Map();
    let y = 0;
    rows.forEach(row => {
        let x = (full - row.w) / 2;
        for (const g of row.gs) {
            const dx = x - g.b[0], dy = y + (row.h - (g.b[3] - g.b[1])) / 2 - g.b[1];
            for (const [d, p] of g.c.pos) pos.set(d, {x: p.x + dx, y: p.y + dy});
            g.R = [g.b[0] + dx, g.b[1] + dy, g.b[2] + dx, g.b[3] + dy];
            x += g.b[2] - g.b[0] + GAP;
        }
        y += row.h + GAP;
    });
    placed.forEach((g, i) => g.list.forEach(d => rank.set(d, i / Math.max(1, placed.length - 1))));
    const middle = g => [(g.R[0] + g.R[2]) / 2, (g.R[1] + g.R[3]) / 2];
    const gate = (g, o) => {                            // where the line between two regions' middles leaves this one
        const [cx, cy] = middle(g), [ox, oy] = middle(o), dx = ox - cx, dy = oy - cy;
        const tx = dx ? ((dx > 0 ? g.R[2] : g.R[0]) - cx) / dx : Infinity, ty = dy ? ((dy > 0 ? g.R[3] : g.R[1]) - cy) / dy : Infinity;
        const t = Math.min(tx, ty);
        return [cx + dx * t, cy + dy * t];
    };
    const deco = placed.map(g => `<rect class=gr-region x="${g.R[0].toFixed(1)}" y="${g.R[1].toFixed(1)}" width="${(g.R[2] - g.R[0]).toFixed(1)}" height="${(g.R[3] - g.R[1]).toFixed(1)}" rx=14 />`
        + (g.name ? `<text class=gr-gname x="${(g.R[0] + 16).toFixed(1)}" y="${(g.R[1] + 22).toFixed(1)}">${esc((g.name.length > 34 ? g.name.slice(0, 33) + '…' : g.name).toUpperCase())}</text>` : '')).join('');
    return {pos, rank, deco, regions: placed.map(g => g.R),
            route: l => {
                const ga = of.get(l.A), gb = of.get(l.B), a = pos.get(l.A), b = pos.get(l.B);
                if (ga === gb) return [[a.x, a.y], [b.x, b.y]];
                return bundle([[a.x, a.y], gate(ga, gb), gate(gb, ga), [b.x, b.y]], .92);
            }};
}

const ARR = {directed, radial, focus, groups};
const LABEL = {directed: 'Directed', radial: 'Radial', focus: 'Focus', groups: 'Groups'};
/* each as a small drawing, as the toolbar draws its modes (icons, never text); the cards are small rectangles */
const ICON = {
    directed: '<svg viewBox="0 0 20 20" aria-hidden=true><path d="M8.5 5.5L5.5 9M11.5 5.5L14.5 9M5.5 12L8.5 15.5M14.5 12L11.5 15.5"/><rect class=c x=7 y=2.3 width=6 height=3.2 rx=.9 /><rect class=c x=2.2 y=8.6 width=6.2 height=3.2 rx=.9 /><rect class=c x=11.6 y=8.6 width=6.2 height=3.2 rx=.9 /><rect class=c x=7 y=14.6 width=6 height=3.2 rx=.9 /></svg>',
    radial: '<svg viewBox="0 0 20 20" aria-hidden=true><ellipse cx=10 cy=10 rx=7.6 ry=6.4 /><rect class=c x=7 y=8.4 width=6 height=3.2 rx=.9 /><rect class=c x=8 y=2.4 width=4 height=2.4 rx=.7 /><rect class=c x=8 y=15.2 width=4 height=2.4 rx=.7 /><rect class=c x=0.8 y=8.8 width=4 height=2.4 rx=.7 /><rect class=c x=15.2 y=8.8 width=4 height=2.4 rx=.7 /></svg>',
    focus: '<svg viewBox="0 0 20 20" aria-hidden=true><ellipse cx=10 cy=10 rx=8.4 ry=7.6 stroke-dasharray="1.6 1.9" /><path d="M10 8.2V6M10 11.8V14M7 10H5.6M13 10H14.4"/><rect class=c x=7 y=8.4 width=6 height=3.2 rx=.9 /><rect class=c x=8.2 y=3.2 width=3.6 height=2.4 rx=.7 /><rect class=c x=8.2 y=14.4 width=3.6 height=2.4 rx=.7 /><rect class=c x=2 y=8.8 width=3.6 height=2.4 rx=.7 /><rect class=c x=14.4 y=8.8 width=3.6 height=2.4 rx=.7 /></svg>',
    groups: '<svg viewBox="0 0 20 20" aria-hidden=true><rect x=1.4 y=2 width=7.8 height=7.2 rx=2 /><rect x=10.8 y=2 width=7.8 height=7.2 rx=2 /><rect x=5.6 y=11.4 width=8.8 height=6.8 rx=2 /><rect class=c x=3.2 y=3.8 width=4.2 height=1.6 rx=.5 /><rect class=c x=3.2 y=6.2 width=4.2 height=1.6 rx=.5 /><rect class=c x=12.6 y=4.8 width=4.2 height=1.6 rx=.5 /><rect class=c x=7.9 y=13.4 width=4.2 height=1.6 rx=.5 /><rect class=c x=7.9 y=15.6 width=4.2 height=1.4 rx=.5 /></svg>'};
/* the retired layouts open as what took their place */
const OLD = {force: 'directed', columns: 'directed', circle: 'radial', rings: 'radial'};
const asked = Q.get('layout'), kept = pref.get('hydra-org-layout');
let mode = ARR[asked] ? asked : OLD[asked] || (ARR[kept] ? kept : 'directed');
let focusId = D.focus && byId[D.focus] ? D.focus : null, picked = null;

/* ======== motion ======== */
let tl = null, cur = null, view = {k: 1, x: 0, y: 0}, touched = false, canvasOn = false, zooming = false;
const stats = {layoutMs: {}, frames: 0, frameMs: 0, frameMax: 0};
const applyView = () => { world.style.transform = `translate(${view.x.toFixed(2)}px,${view.y.toFixed(2)}px) scale(${view.k.toFixed(4)})`; };
function bounds(L) {
    const list = L.fit || [...L.pos.keys()].filter(d => !L.far?.has(d));
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const d of list) { const p = L.pos.get(d); x0 = Math.min(x0, p.x - d.w / 2); x1 = Math.max(x1, p.x + d.w / 2); y0 = Math.min(y0, p.y - d.h / 2); y1 = Math.max(y1, p.y + d.h / 2); }
    for (const R of L.regions || []) { x0 = Math.min(x0, R[0]); y0 = Math.min(y0, R[1]); x1 = Math.max(x1, R[2]); y1 = Math.max(y1, R[3]); }
    return [x0, y0, x1, y1];
}
function fitTo(L) {
    const W = stage.clientWidth || 900, H = stage.clientHeight || 600, TOP = 52, PAD = 24, [x0, y0, x1, y1] = L.box || bounds(L);
    const k = Math.min(1.25, (W - 2 * PAD) / (x1 - x0 || 1), (H - TOP - PAD) / (y1 - y0 || 1));
    return {k, x: W / 2 - k * (x0 + x1) / 2, y: TOP + (H - TOP - PAD) / 2 - k * (y0 + y1) / 2};
}
/* every arrangement is centred on the world's origin, so a switch is one zoom about the middle of the stage while the
   cards move between two places (a pan on top of the moves bunched them mid-flight) */
function centre(L) {
    const routes = new Map(vlinks.map(l => [l, L.route(l)]));
    const [x0, y0, x1, y1] = bounds(L), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    for (const p of L.pos.values()) { p.x -= cx; p.y -= cy; }
    for (const r of routes.values()) for (const p of r) { p[0] -= cx; p[1] -= cy; }
    for (const p of L.labels?.values() || []) { p.x -= cx; p.y -= cy; }
    L.route = l => routes.get(l);
    L.deco = L.deco ? `<g transform="translate(${(-cx).toFixed(1)},${(-cy).toFixed(1)})">${L.deco}</g>` : '';
    L.box = [x0 - cx, y0 - cy, x1 - cx, y1 - cy];
    return L;
}
const ctx = cv.getContext('2d');
function paintCanvas(list) {                           // the in-flight lines of a big graph: one canvas under the cards
    const dpr = devicePixelRatio || 1, w = stage.clientWidth, h = stage.clientHeight;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.setTransform(dpr * view.k, 0, 0, dpr * view.k, dpr * view.x, dpr * view.y);
    ctx.lineWidth = 1.35;
    for (const [l, c] of list) {
        ctx.strokeStyle = l.rgb; ctx.globalAlpha = l.alpha;
        ctx.setLineDash(l.k === 'parent' ? [] : [2.5, 3.5]);
        ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]);
        for (let i = 1; i < c.length; i++) ctx.lineTo(c[i][0], c[i][1]);
        ctx.stroke();
    }
}
function draw() {
    const t0 = performance.now(), flat = [];
    for (const d of nodes) if (d.shown) d.el.style.transform = `translate(${(d.x - d.w / 2).toFixed(1)}px,${(d.y - d.h / 2).toFixed(1)}px)`;
    for (const l of links) {
        if (!l.shown) continue;
        const q = (l.A.p + l.B.p) / 2;
        let pts;
        if (q >= .999 && l.exact) pts = abs(l.exact, l.A, l.B);
        else {
            const from = l.from || l.to;
            l.cur = l.to.map((p, i) => [lerp(from[i][0], p[0], q), lerp(from[i][1], p[1], q)]);
            pts = abs(l.cur, l.A, l.B);
        }
        const c = clip(pts, l.A, l.B);
        l.mid = pts[Math.floor(pts.length / 2)];
        if (canvasOn) { if (c) flat.push([l, c]); continue; }
        /* in flight a route is straight runs between its samples; the rounded bends are drawn once it lands */
        l.el.setAttribute('d', !c ? '' : q >= .999 ? polyline(c.map(([x, y]) => ({x, y}))) : 'M' + c.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join('L'));
    }
    if (canvasOn) paintCanvas(flat);
    applyView();
    const ms = performance.now() - t0;
    stats.frames++; stats.frameMs += ms; stats.frameMax = Math.max(stats.frameMax, ms);
}
let decoNow = null;
function go(m, {intro = false} = {}) {
    mode = m; started = true;
    $('oc-layout').querySelectorAll('.rad-mode').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.m === m)));
    $('oc-by').hidden = m !== 'groups';
    const q = new URLSearchParams(location.search);
    q.set('layout', m); q.delete('open');                 // open=1 (the menu's Graph link) has done its work
    m === 'groups' && groupBy !== 'community' ? q.set('by', groupBy) : q.delete('by');
    history.replaceState(null, '', location.pathname + '?' + q.toString().replace(/%2C/g, ',') + location.hash);
    visibility();
    tl?.kill();                                        // a switch mid-flight: where the cards are now is where the next one starts
    closeFacts();
    for (const l of links) if (l.lab) l.lab.style.display = 'none';
    const t0 = performance.now(), L = vis.length ? centre(ARR[m]()) : {pos: new Map(), rank: new Map(), route: () => [], deco: '', box: [-1, -1, 1, 1]};
    stats.layoutMs[m] = +(performance.now() - t0).toFixed(1);
    cur = L;
    for (const d of nodes) if (!d.shown) { d.el.style.display = 'none'; d.el.style.opacity = ''; }
    stage.classList.add('gr-moving');
    const nv = fitTo(L);
    touched = false;
    for (const l of links) l.from = l.shown && l.cur ? l.cur : null;
    for (const l of vlinks) {
        const a = L.pos.get(l.A), b = L.pos.get(l.B), r = L.route(l);
        l.to = rel(resample(r, 24), a, b);
        l.exact = L.exact ? rel(r, a, b) : rel(resample(r, 40), a, b);
    }
    stats.frames = 0; stats.frameMs = 0; stats.frameMax = 0;
    /* a big graph draws its in-flight lines on the canvas, in their own colours at their own strength */
    canvasOn = !REDUCED && vis.length > BIG;
    if (canvasOn) {
        for (const l of links) if (l.shown || l.on) {
            const s = getComputedStyle(l.el);
            l.rgb = s.stroke; l.alpha = l.el.classList.contains('gr-far') ? .14 : +s.strokeOpacity || 1;
        }
        lineG.style.display = 'none'; cv.hidden = false;
    }
    tl = G && !REDUCED ? G.timeline({onUpdate: draw, onComplete: settle}) : instant();
    if (intro) {                                       // first draw: the cards gather from the middle of where they go
        for (const d of vis) { d.x = 0; d.y = 0; d.p = 0; d.shown = true; d.el.style.display = ''; d.el.style.opacity = '0'; }
        Object.assign(view, nv);
    }
    for (const d of nodes) {
        const to = d.on && L.pos.get(d), delay = T(STAG * (L.rank.get(d) ?? 0));
        d.el.classList.toggle('gr-far', !!L.far?.has(d));
        if (to && d.shown) {
            d.p = 0;
            tl.to(d, {x: to.x, y: to.y, p: 1, duration: T(MOVE), ease: EASE}, delay);
            if (intro || d.el.style.opacity) tl.to(d.el, {opacity: 1, duration: T(.24), ease: OUT, clearProps: 'opacity'}, delay);
        } else if (to) {                               // entering: in its place, faded in as the others arrive
            Object.assign(d, {x: to.x, y: to.y, p: 1, shown: true});
            d.el.style.display = ''; d.el.style.opacity = '0';
            tl.to(d.el, {opacity: 1, duration: T(.24), ease: OUT, clearProps: 'opacity'}, T(MOVE * .55) + delay);
        } else if (d.shown) {                          // leaving: faded where it stands
            d.shown = false;
            tl.to(d.el, {opacity: 0, duration: T(.2), ease: OUT, onComplete: () => { if (!d.shown) d.el.style.display = 'none'; d.el.style.opacity = ''; }}, 0);
        }
    }
    for (const l of links) {
        const want = l.on;
        l.el.classList.toggle('gr-far', !!(L.far && (L.far.has(l.A) || L.far.has(l.B))));
        if (want && l.shown && l.el.style.opacity) tl.to(l.el, {opacity: 1, duration: T(.2), ease: OUT, clearProps: 'opacity'}, 0);
        if (want && !l.shown) {
            l.shown = true; l.from = null; l.el.style.display = ''; l.el.style.opacity = '0';
            tl.to(l.el, {opacity: 1, duration: T(.24), ease: OUT, clearProps: 'opacity'}, intro ? T(STAG + MOVE * .5) : T(MOVE * .6));
        } else if (!want && l.shown) {
            l.shown = false;
            tl.to(l.el, {opacity: 0, duration: T(.18), ease: OUT, onComplete: () => { if (!l.shown) l.el.style.display = 'none'; l.el.style.opacity = ''; }}, 0);
        }
    }
    /* the arrangement's own marks (rings, regions): the old fade as the move starts, the new as it lands */
    const old = decoNow, g = document.createElementNS(NS, 'g');
    g.innerHTML = L.deco || ''; g.style.opacity = '0'; decoG.append(g); decoNow = g;
    if (old) tl.to(old, {opacity: 0, duration: T(.16), ease: OUT, onComplete: () => old.remove()}, 0);
    tl.to(g, {opacity: 1, duration: T(.22), ease: OUT}, T(MOVE + STAG - .14));
    zooming = !intro;                                  // the view zooms on the timeline; a first draw only refits
    if (!intro) tl.to(view, {k: nv.k, x: nv.x, y: nv.y, duration: T(MOVE + STAG), ease: EASE}, 0);
    tl.set({}, {}, T(MOVE + STAG));                    // the timeline is the whole re-assembly, whatever moved
    if (!G || REDUCED) { draw(); settle(); }
    else if (hold.at != null && !intro) { tl.pause(); tl.progress(hold.at); hold.at = null; }
    return tl;
}
function settle() {
    stage.classList.remove('gr-moving');
    canvasOn = false; cv.hidden = true; lineG.style.display = '';
    zooming = false;
    if (!touched) Object.assign(view, fitTo(cur));     // the stage may have changed size while the cards moved
    for (const d of nodes) d.p = 1;
    for (const l of links) if (l.shown) l.cur = l.to;
    draw();
    for (const l of links) if (l.lab) {
        const p = l.on && cur.labels?.get(l.i);
        l.lab.dataset.fixed = p ? '1' : '';
        l.lab.style.display = p ? '' : 'none';
        if (p) { l.lab.style.left = (p.x - l.lw / 2) + 'px'; l.lab.style.top = (p.y - l.lh / 2) + 'px'; }
    }
    lightUp(null);
}

/* ---- the toolbar: the arrangement row, the Groups picker, Fit ---- */
$('oc-layout').replaceChildren(...Object.keys(ARR).map(k => {
    const b = mk('button', {type: 'button', class: 'rad-mode', title: LABEL[k], 'aria-label': LABEL[k], 'aria-pressed': 'false', 'data-m': k});
    b.innerHTML = ICON[k];
    b.onclick = () => {
        if (k === 'focus' && picked) focusId = picked;
        if (k === mode && k === 'directed') return;
        pref.set('hydra-org-layout', k);
        go(k);
    };
    return b;
}));
const bySel = $('oc-by');
bySel.value = groupBy;
bySel.onchange = () => { groupBy = bySel.value; pref.set('hydra-org-by', groupBy); go('groups'); };
$('oc-fit').onclick = () => {
    const nv = fitTo(cur);
    touched = false;
    if (G && !REDUCED) G.to(view, {...nv, duration: .35, ease: EASE, onUpdate: applyView}); else { Object.assign(view, nv); applyView(); }
};

/* ---- hover, pick, the facts bubble ---- */
function lightUp(d) {
    for (const l of links) {
        const mine = !!d && (l.A === d || l.B === d);
        l.el.classList.toggle('on', mine);
        l.el.classList.toggle('dim', !!d && !mine);
        if (!l.lab) continue;
        l.lab.classList.toggle('on', mine);
        l.lab.classList.toggle('dim', !!d && !mine);
        if (!l.lab.dataset.fixed && l.shown && l.mid) {       // a label with no place of its own sits on its line's middle while hovered
            l.lab.style.display = mine ? '' : 'none';
            if (mine) { l.lab.style.left = (l.mid[0] - l.lw / 2) + 'px'; l.lab.style.top = (l.mid[1] - l.lh / 2) + 'px'; }
        }
    }
}
world.addEventListener('mouseover', e => { const c = e.target.closest('.occ'); if (c && !stage.classList.contains('gr-moving')) lightUp(byId[c.dataset.id]); });
world.addEventListener('mouseout', e => { const c = e.target.closest('.occ'); if (c && !c.contains(e.relatedTarget)) lightUp(null); });
function closeFacts() {
    stage.querySelector('.fx-pop')?.remove();
    stage.querySelectorAll('.fx-b[aria-expanded=true]').forEach(x => x.setAttribute('aria-expanded', 'false'));
}
function openFacts(btn) {
    const b = btn.dataset.fx, was = stage.querySelector('.fx-pop')?.dataset.b;
    closeFacts();
    if (was === b || !N[b]?.fx?.length) return;
    const pop = mk('div', {class: 'fx-pop', 'data-b': b});
    pop.append(HydraFacts.list(N[b].fx, page));
    stage.append(pop);
    btn.setAttribute('aria-expanded', 'true');
    const br = btn.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    let left = br.left - sr.left - 8, top = br.bottom - sr.top + 6;
    left = Math.max(8, Math.min(left, sr.width - pop.offsetWidth - 8));
    if (top + pop.offsetHeight > sr.height - 8) top = Math.max(8, sr.height - pop.offsetHeight - 8);
    pop.style.left = left + 'px'; pop.style.top = top + 'px';
}
function pick(id) {
    picked = id || null; window.HydraPicked = picked;
    for (const d of nodes) d.el.classList.toggle('picked', d.id === picked);
    if (picked) show(picked);
}
/* Selected: the shared card (viewside.js), its relations the server's; a relation to an entry in the graph picks it here */
function show(id) {
    const v = N[id];
    const where = [...v.c.map(i => D.sets.collection[i]), ...v.g.map(i => D.sets.group[i])].join(' · ');
    side.card({b: id, t: v.t, k: v.k, s: v.s, img: v.img, sub: [v.former ? 'former' : '', where],
               acts: [{icon: 'crosshair', label: 'Focus here', href: url({focus: id})}]});
}
addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (stage.querySelector('.fx-pop')) closeFacts();
    else if (picked) { pick(null); side.clear(); }
});
const plain = e => e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey;
let dragged = false;                                   // the last press panned: its click selects nothing
stage.addEventListener('click', e => {
    const fb = e.target.closest('.fx-b');
    if (fb) { openFacts(fb); return; }
    if (e.target.closest('.fx-pop')) {
        const a = e.target.closest('a[data-b]');
        if (a && byId[a.dataset.b] && plain(e)) { e.preventDefault(); pick(a.dataset.b); }
        return;
    }
    closeFacts();
    const c = e.target.closest('.occ');
    if (c && !plain(e)) { if (!e.target.closest('a')) window.open(page(c.dataset.id), '_blank'); return; }   // ctrl or shift: its page
    if (e.target.closest('a')) e.preventDefault();
    if (dragged) return;
    if (c) pick(c.dataset.id);
    else if (picked) { pick(null); side.clear(); }
});
stage.addEventListener('auxclick', e => {
    const c = e.target.closest('.occ');
    if (c && e.button === 1 && !e.target.closest('a')) { e.preventDefault(); window.open(page(c.dataset.id), '_blank'); }
});
stage.addEventListener('dblclick', e => {
    if (e.target.closest('.fx-b,.fx-pop')) return;
    const c = e.target.closest('.occ');
    if (c) { focusId = c.dataset.id; pick(focusId); go('focus'); }
    else $('oc-fit').click();
});
stage.addEventListener('keydown', e => { const c = e.target.closest('.occ'); if (c && e.key === 'Enter' && e.target === c) pick(c.dataset.id); });

/* ---- pan and zoom, as org.js: the wheel zooms about the pointer, a drag pans ---- */
stage.addEventListener('wheel', e => {
    if (e.target.closest('.fx-pop')) return;
    e.preventDefault(); closeFacts();
    const r = stage.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    const k2 = Math.min(2.5, Math.max(.04, view.k * Math.exp(-e.deltaY * .0015)));
    touched = true;
    Object.assign(view, {x: px - (px - view.x) * (k2 / view.k), y: py - (py - view.y) * (k2 / view.k), k: k2});
    applyView();
}, {passive: false});
stage.addEventListener('pointerdown', e => {
    if (e.button !== 0 || e.target.closest('a,button,.fx-pop,select')) return;
    const sx = e.clientX - view.x, sy = e.clientY - view.y;
    let moved = false;
    dragged = false;
    const move = ev => {
        if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 4) return;
        moved = dragged = touched = true; stage.classList.add('panning'); closeFacts();
        view.x = ev.clientX - sx; view.y = ev.clientY - sy; applyView();
    };
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); stage.classList.remove('panning'); setTimeout(() => dragged = false, 0); };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
});
stage.addEventListener('mousedown', e => { if (e.button === 1) e.preventDefault(); });

/* fit-first: the first assembly waits until the stage's size holds (the arrangements take the stage's shape; the desktop
   shell styles the frame once the page is in); after it, until the reader pans or zooms, every change of size refits */
let rz, started = false;
const hashed = decodeURIComponent(location.hash.slice(1));
if (hashed && !byId[hashed] && D.names?.[hashed]) location.replace(url({focus: hashed}));      // not drawn: the chart round it
const start = () => {
    if (!started) { go(mode, {intro: true}); if (byId[hashed]) pick(hashed); else if (focusId) pick(focusId); }
    stage.classList.add('fitted');
};
new ResizeObserver(() => { clearTimeout(rz); rz = setTimeout(() => {
    if (!started) start();
    else if (cur && !touched && !zooming) { Object.assign(view, fitTo(cur)); applyView(); }
}, 120); }).observe(stage);
setTimeout(start, 900);
window.HydraOrgChart = {go, pick, get tl() { return tl; }, get view() { return {...view}; }, hold: f => { hold.at = f; },
                     stats: () => ({cards: vis.length, links: vlinks.length, ...stats, frameAvg: +(stats.frameMs / Math.max(1, stats.frames)).toFixed(2), frameMax: +stats.frameMax.toFixed(2)})};
})();
