/* graph.js — the Graph view (wiki/graph.py picks what to draw for the address: ?c=&focus=&depth=&edges=).
   d3-force lays the entries out; every relationship is an arrow in its own direction (source -> target), coloured
   by its type (wiki.yaml link_colours). Hover lights an entry's neighbours; a click selects it in the column
   (ctrl or middle click opens its page); drag pins an entry, a double click lets it go. Four layouts (?layout=): force,
   circle (every entry on one ring, each link a straight chord to its target's place), rings (by steps from the focus)
   and columns (people, then posts and the rest, then bodies, ordered to cross less). Changing the focus, depth
   or link types goes to the new address, which is the whole state. Colours are the wiki's CSS variables, so the
   light/dark switch restyles the drawing in place.
   Motion (B115, as the Org Chart's): a switch between layouts is one GSAP timeline. Every entry tweens its x / y only
   (power3.inOut, MOVE s), one after another at most STAG apart in the layout's own order (round the circle, ring by
   ring, column by column, outward for force), the lines follow each frame, the view zooms on the same timeline and
   the circle's or rings' guides fade in as the entries land. Back to force goes to where force last left each entry,
   then the simulation settles on from there. A switch mid-flight starts from where the entries are; reduced motion,
   or no GSAP, places them at once. Review flags: ?slow=<n> (n times slower), ?hold=<0..1> (the next switch stops there). */
(() => {
const D = JSON.parse(document.getElementById('graph-data').textContent);
const N = D.nodes, E = D.edges, NS = 'http://www.w3.org/2000/svg', $ = id => document.getElementById(id);
const stage = $('graph-stage');
const X = (() => { try { return JSON.parse(document.getElementById('vside-data').textContent); } catch { return {}; } })();
const TYPES = Object.keys(D.types), ON = new Set(D.on);
/* a link type's colour is Symbology's link_colours; one it has none for takes the next categorical slot in the order Symbology lists the types */
const colour = t => (D.colours || {})[t] || HydraPalette.slot((D.order || []).indexOf(t));
/* an entry's colour is its best-fitting archetype's (Symbology); one with none keeps its group's theme tint (CSS) */
const kind = b => {
    const best = (X.arch?.fit?.[b] || []).filter(f => X.arch.defs?.[f[0]]?.c).sort((p, q) => q[1] - p[1])[0];
    return best ? X.arch.defs[best[0]].c : null;
};
const group = s => s === 'Person' ? 'p' : /Company|Organization|PublicBody|LegalEntity/.test(s) ? 'org' : 'oth';
const mk = (tag, attrs = {}, ...kids) => {
    const x = tag.startsWith('svg:') ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids.filter(k => k != null));
    return x;
};

/* the address is the state */
const here = () => new URLSearchParams(location.search);
const url = change => {
    const q = here();
    for (const [k, v] of Object.entries(change)) v == null || v === '' ? q.delete(k) : q.set(k, v);
    return location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '');
};
const go = change => { location.href = url(change); };
const {G, REDUCED, EASE, MOVE, hold} = HydraMotion;      // motion.js
const STAG = .16;

/* the bar: link-type chips, the focus, depth, find, fit. A chip never leaves none on (that would mean the default) */
$('graph-chips').replaceChildren(...TYPES.map(t => {
    const b = mk('button', {type: 'button', 'aria-pressed': String(ON.has(t)), style: `--k:${colour(t)}`}, t);
    b.onclick = () => {
        const s = new Set(ON);
        s.has(t) ? s.delete(t) : s.add(t);
        go({edges: TYPES.filter(x => s.has(x)).join(',') || t});
    };
    return b;
}));
if (D.focus && N[D.focus]) {
    $('graph-focus').replaceChildren(mk('span', {class: 'rad-focus'}, N[D.focus].t,
        Object.assign(mk('a', {href: '#', title: 'Back to the whole archive', 'aria-label': 'Back to the whole archive'}, '×'),
                      {onclick: e => { e.preventDefault(); go({focus: null, depth: null}); }})));
    $('graph-depth').parentElement.hidden = false;
    $('graph-depth').value = String(D.depth);
    $('graph-depth').onchange = e => go({depth: e.target.value});
}

/* the column: Filter and Selected (viewside.js) */
const side = HydraSide({el: document.querySelector('.vside'), key: 'hydra-graph:' + location.pathname, nodes: N, links: [],
                        sets: D.sets, conf: D.conf, colour, onchange: () => filtered(), title: b => N[b]?.t,
                        onfeature: f => byId[f.b] ? pick(f.b) : go({focus: f.b}),      // the rail's Find: in the graph, or focused on
                        pick: b => byId[b] ? pick(b) : false});

/* the graph */
const adj = {};
for (const [a, b, t, va, vb] of E) {
    (adj[a] ??= []).push({o: b, t, label: va, out: true});
    (adj[b] ??= []).push({o: a, t, label: vb, out: false});
}
const nodes = Object.keys(N).map(b => {
    const deg = (adj[b] || []).length;
    return {id: b, n: N[b], deg, r: 8 + Math.min(8, 1.8 * Math.sqrt(deg))};
});
const byId = Object.fromEntries(nodes.map(n => [n.id, n]));
const pair = {};                                           // parallel links between two entries bend apart
const links = E.map(([a, b, t, va, vb, sp]) => {
    const k = a < b ? a + '|' + b : b + '|' + a;
    const i = pair[k] = (pair[k] ?? -1) + 1;
    return {source: byId[a], target: byId[b], t, label: va, back: vb, k, i, sp};
});
for (const l of links) l.of = pair[l.k] + 1;

const svg = mk('svg:svg', {class: 'graph-svg', role: 'img', 'aria-label': 'Relationship graph'});
const defs = mk('svg:defs');
for (const t of TYPES) defs.append(mk('svg:marker', {id: 'ar-' + TYPES.indexOf(t), viewBox: '0 -5 10 10', refX: 9, refY: 0, markerWidth: 7,
    markerHeight: 7, orient: 'auto', markerUnits: 'userSpaceOnUse'}, mk('svg:path', {d: 'M0,-4L10,0L0,4z', style: `fill:${colour(t)}`})));
const zoomG = mk('svg:g'), linkG = mk('svg:g', {class: 'links'}), nodeG = mk('svg:g', {class: 'nodes'}), labG = mk('svg:g', {class: 'elabels'});
const guideG = mk('svg:g', {class: 'guides'});           // a layout's own marks: the circle, the rings
zoomG.append(guideG, linkG, labG, nodeG);
svg.append(defs, zoomG);
stage.replaceChildren(svg);

for (const l of links) {
    l.el = mk('svg:path', {class: 'lk', style: `stroke:${colour(l.t)}`, 'marker-end': `url(#ar-${TYPES.indexOf(l.t)})`},
              mk('svg:title', {}, `${l.source.n.t} → ${l.target.n.t}: ${l.label}`));
    l.txt = mk('svg:text', {class: 'et'}, l.label);
    linkG.append(l.el);
    labG.append(l.txt);
}
const iconSvg = s => X.icons?.[X.schema?.[s]] || X.icons?.['circle-dashed'] || '';
for (const d of nodes) {
    const g = mk('svg:g', {class: `nd g-${group(d.n.s)}${d.n.former ? ' former' : ''}${d.id === D.focus ? ' centre' : ''}`, tabindex: 0, style: kind(d.id) ? `--nk:${kind(d.id)}` : null},
                 mk('svg:circle', {r: d.r}));
    const ic = mk('svg:g', {class: 'ic', transform: `translate(${-d.r * .6},${-d.r * .6}) scale(${d.r * 1.2 / 24})`});
    ic.innerHTML = iconSvg(d.n.s).replace(/^\s*<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '');
    g.append(ic, mk('svg:text', {class: 'cap', x: d.r + 3, y: 4}, d.n.t));
    nodeG.append(g);
    d.el = g;
}

const W = () => stage.clientWidth || 900, H = () => stage.clientHeight || 600;
const sim = d3.forceSimulation(nodes)
    .force('link', d3.forceLink(links).id(d => d.id).distance(l => 66 + 8 * Math.sqrt(Math.min(l.source.deg, l.target.deg))).strength(.7))
    .force('charge', d3.forceManyBody().strength(nodes.length > 100 ? -420 : -260).distanceMax(700))
    .force('collide', d3.forceCollide(d => d.r + 5))
    .force('x', d3.forceX(0).strength(nodes.length > 100 ? .012 : .045)).force('y', d3.forceY(0).strength(nodes.length > 100 ? .012 : .045))
    .stop();

function bend(l) {                                         // a straight arrow, or a bow when several run between the pair
    const s = l.source, t = l.target, dx = t.x - s.x, dy = t.y - s.y, len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len, off = l.of > 1 ? (l.i - (l.of - 1) / 2) * 26 * (s.id < t.id ? 1 : -1) : 0;
    const mx = (s.x + t.x) / 2 - uy * off, my = (s.y + t.y) / 2 + ux * off;
    const a = Math.atan2(my - s.y, mx - s.x), z = Math.atan2(t.y - my, t.x - mx);
    const x1 = s.x + Math.cos(a) * s.r, y1 = s.y + Math.sin(a) * s.r, x2 = t.x - Math.cos(z) * (t.r + 1), y2 = t.y - Math.sin(z) * (t.r + 1);
    l.mid = [(x1 + x2) / 4 + mx / 2, (y1 + y2) / 4 + my / 2];
    return off ? `M${x1},${y1}Q${mx},${my} ${x2},${y2}` : `M${x1},${y1}L${x2},${y2}`;
}
function paint() {
    for (const l of links) { l.el.setAttribute('d', bend(l)); l.txt.setAttribute('x', l.mid[0]); l.txt.setAttribute('y', l.mid[1] - 3); }
    for (const d of nodes) d.el.setAttribute('transform', `translate(${d.x},${d.y})`);
}

/* pan and zoom; a double click is for unpinning, not for zooming */
let T = d3.zoomIdentity;
let touched = false;                                  // fit-first: refit on every stage resize until the reader pans or zooms
const setView = t => {
    T = t;
    zoomG.setAttribute('transform', T.toString());
    svg.style.setProperty('--fs', (11.5 / T.k).toFixed(2) + 'px');         // text keeps its size on screen at any zoom
};
const zoom = d3.zoom().scaleExtent([.1, 8]).on('zoom', e => {
    if (e.sourceEvent) touched = true;
    setView(e.transform);
}).on('end', () => caps());
d3.select(svg).call(zoom).on('dblclick.zoom', null);
/* the view that frames entries at places [[d, x, y]], each name on its side, clear of the toolbar along the top */
function viewFor(at) {
    /* a name keeps its size on screen (--fs), so in the drawing it takes its screen width over the zoom: the zoom is
       worked out three times, each from the room the names took at the last */
    const TOP = 52, PAD = 20, name = d => Math.min(240, 7 * d.n.t.length + 6);       // a (semibold) name's width on screen
    const y0 = Math.min(...at.map(([d, , y]) => y - d.r)), y1 = Math.max(...at.map(([d, , y]) => y + d.r));
    let k = 1, x0 = 0, x1 = 0;
    for (let i = 0; i < 3; i++) {
        x0 = Math.min(...at.map(([d, x]) => x - d.r - (d.left ? name(d) / k : 0)));
        x1 = Math.max(...at.map(([d, x]) => x + d.r + (d.left ? 0 : name(d) / k)));
        k = Math.min(1.8, (W() - 2 * PAD) / (x1 - x0), (H() - TOP - PAD) / (y1 - y0));
    }
    return d3.zoomIdentity.translate(W() / 2 - k * (x0 + x1) / 2, TOP + (H() - TOP - PAD) / 2 - k * (y0 + y1) / 2).scale(k);
}
function fit(animate) {
    const vis = nodes.filter(d => !d.off);
    if (!vis.length) return;
    touched = false;
    d3.select(svg).transition().duration(animate ? 350 : 0).call(zoom.transform, viewFor(vis.map(d => [d, d.x, d.y])));
}
$('graph-fit').onclick = () => fit(true);

/* labels: busiest first, each kept only where it does not land on one already placed; the lit and selected always show */
let lit = null, picked = null;
function caps() {
    const placed = [], k = T.k, live = nodes.filter(d => !d.off);
    const order = live.slice().sort((a, b) => (b.id === picked) - (a.id === picked)
        || (b.id === D.focus) - (a.id === D.focus) || b.deg - a.deg);
    const hits = (x, y, w, h, own) => placed.some(p => x < p[0] + p[2] && x + w > p[0] && y < p[1] + p[3] && y + h > p[1])
        || live.some(o => o !== own && x < o.x + o.r && x + w > o.x - o.r && y < o.y + o.r && y + h > o.y - o.r);
    for (const d of order) {
        const w = d.n.t.length * 6.6 / k + 6 / k, h = 13 / k, x = d.left ? d.x - d.r - w : d.x + d.r, y = d.y - h / 2;
        const must = d.id === picked || d.id === D.focus || (lit && d.el.classList.contains('on'));
        const hit = hits(x, y, w, h, d);
        d.el.classList.toggle('cull', hit && !must);
        if (!hit || must) placed.push([x, y, w, h]);
    }
}

/* hover lights an entry's neighbours */
function light(id) {
    lit = id;
    svg.classList.toggle('hl', !!id);
    for (const x of svg.querySelectorAll('.on')) x.classList.remove('on');
    if (id) {
        byId[id].el.classList.add('on');
        for (const l of links) if (l.source.id === id || l.target.id === id) {
            l.el.classList.add('on');
            l.txt.classList.add('on');
            (l.source.id === id ? l.target : l.source).el.classList.add('on');
        }
    }
    caps();
}
function pick(id) {
    picked = id; window.HydraPicked = id;
    for (const d of nodes) d.el.classList.toggle('sel', d.id === id);
    if (id) show(id);
    caps();
}
/* Selected: the shared card (viewside.js), its relations the server's; a relation to an entry in the graph picks it here */
function show(id) {
    const v = N[id];
    const where = [...v.c.map(i => D.sets.collection[i]), ...v.g.map(i => D.sets.group[i])].join(' · ');
    side.card({b: id, t: v.t, k: v.k, s: v.s, img: v.img, sub: [v.former ? 'former' : '', where],
               acts: [{icon: 'crosshair', label: 'Focus here', href: url({focus: id})}]});
}
const page = id => (D.page || '/e/{}').replace('{}', encodeURIComponent(id));
d3.select(nodeG).selectAll('g.nd').data(nodes).call(d3.drag()
    .on('start', (e, d) => { if (mode === 'force' && !e.active) sim.alphaTarget(.25).restart(); d.fx = d.x; d.fy = d.y; })
    .on('drag', (e, d) => { d.fx = e.x; d.fy = e.y; d.el.classList.add('pin'); if (mode !== 'force') { d.x = e.x; d.y = e.y; paint(); } })
    .on('end', (e, d) => { if (mode === 'force' && !e.active) sim.alphaTarget(0); caps(); }))
  .on('click', (e, d) => { e.ctrlKey || e.metaKey ? window.open(page(d.id), '_blank') : pick(d.id); })
  .on('auxclick', (e, d) => { if (e.button === 1) { e.preventDefault(); window.open(page(d.id), '_blank'); } })
  .on('dblclick', (e, d) => { if (mode !== 'force') return; d.fx = d.fy = null; d.el.classList.remove('pin'); sim.alpha(.3).restart(); })
  .on('mouseenter', (e, d) => light(d.id)).on('mouseleave', () => light(null))
  .on('focus', (e, d) => light(d.id)).on('blur', () => light(null))
  .on('keydown', (e, d) => { if (e.key === 'Enter') pick(d.id); });
svg.addEventListener('click', e => { if (!e.target.closest('.nd') && picked) { pick(null); side.clear(); } });
svg.addEventListener('mousedown', e => { if (e.button === 1) e.preventDefault(); });

/* the column's filter hides entries and the links that touch them */
function filtered() {
    for (const d of nodes) { d.off = !side.shows(d.id); d.el.classList.toggle('off', d.off); }
    for (const l of links) {
        const off = l.source.off || l.target.off || !side.held(l.sp);     // a stake not held at the Years end
        l.el.classList.toggle('off', off);
        l.txt.classList.toggle('off', off);
    }
    if (mode !== 'force' && arranged) arrange(mode, true);
    caps();
}

/* layouts: force is d3's; the others place the shown entries outright and the simulation rests */
const LAYOUTS = {force: 'Force', circle: 'Circle', rings: 'Rings', columns: 'Columns'};
/* each layout as a small drawing, as the Radial page draws its modes (owner 2026-11-20: icons in both modes, never text) */
const LAYOUT_SVG = {
    force: '<svg viewBox="0 0 20 20" aria-hidden=true><path d="M5 6L10 11L15 4M10 11L4.5 15.5M10 11L15.5 15" /><circle class=c cx=5 cy=6 r=1.9 /><circle class=c cx=15 cy=4 r=1.9 /><circle class=c cx=10 cy=11 r=1.9 /><circle class=c cx=4.5 cy=15.5 r=1.9 /><circle class=c cx=15.5 cy=15 r=1.9 /></svg>',
    circle: '<svg viewBox="0 0 20 20" aria-hidden=true><circle cx=10 cy=10 r=7 /><circle class=c cx=10 cy=3 r=1.8 /><circle class=c cx=17 cy=10 r=1.8 /><circle class=c cx=10 cy=17 r=1.8 /><circle class=c cx=3 cy=10 r=1.8 /></svg>',
    rings: '<svg viewBox="0 0 20 20" aria-hidden=true><circle cx=10 cy=10 r=8.2 /><circle cx=10 cy=10 r=4.4 /><circle class=c cx=10 cy=10 r=1.8 /><circle class=c cx=14.4 cy=10 r=1.5 /><circle class=c cx=10 cy=1.8 r=1.5 /></svg>',
    columns: '<svg viewBox="0 0 20 20" aria-hidden=true><path d="M4 3.5V16.5M10 3.5V16.5M16 3.5V16.5" /><circle class=c cx=4 cy=6 r=1.7 /><circle class=c cx=4 cy=13 r=1.7 /><circle class=c cx=10 cy=10 r=1.7 /><circle class=c cx=16 cy=5 r=1.7 /><circle class=c cx=16 cy=10 r=1.7 /><circle class=c cx=16 cy=15 r=1.7 /></svg>'};
let mode = LAYOUTS[here().get('layout')] ? here().get('layout') : 'force', arranged = false;
const nbrs = d => (adj[d.id] || []).map(x => byId[x.o]).filter(o => o && !o.off);
/* an order that keeps linked entries side by side: depth-first from the busiest, busiest neighbours first */
function chain(vis) {
    const seen = new Set(), out = [];
    for (const s of [...vis].sort((a, b) => b.deg - a.deg)) {
        if (seen.has(s)) continue;
        const stack = [s];
        while (stack.length) {
            const d = stack.pop();
            if (seen.has(d)) continue;
            seen.add(d); out.push(d);
            stack.push(...nbrs(d).filter(o => !seen.has(o)).sort((a, b) => a.deg - b.deg));
        }
    }
    return out;
}
function targets(m, vis) {
    const at = new Map();
    const place = (d, R, a) => at.set(d, [R * Math.cos(a), R * Math.sin(a), Math.cos(a) < -1e-6]);
    if (m === 'circle') {
        const ring = chain(vis), R = Math.max(150, ring.reduce((s, d) => s + 2 * d.r + 10, 0) / (2 * Math.PI));
        ring.forEach((d, i) => place(d, R, 2 * Math.PI * i / ring.length - Math.PI / 2));
    } else if (m === 'rings') {
        const root = byId[D.focus] && !byId[D.focus].off ? byId[D.focus] : [...vis].sort((a, b) => b.deg - a.deg)[0];
        const dist = new Map([[root, 0]]), parent = new Map(), q = [root];
        while (q.length) {
            const d = q.shift();
            for (const o of nbrs(d)) if (!dist.has(o)) { dist.set(o, dist.get(d) + 1); parent.set(o, d); q.push(o); }
        }
        const far = Math.max(0, ...dist.values()) + 1;
        for (const d of vis) if (!dist.has(d)) dist.set(d, far);
        const rings = [], ang = new Map([[root, 0]]);
        for (const [d, k] of dist) (rings[k] ??= []).push(d);
        let R = 0;
        rings.forEach((ring, k) => {
            if (!k) { at.set(root, [0, 0, false]); return; }
            ring.sort((a, b) => (ang.get(parent.get(a)) ?? 9) - (ang.get(parent.get(b)) ?? 9));
            R = Math.max(R + 110, ring.reduce((s, d) => s + 2 * d.r + 8, 0) / (2 * Math.PI));
            ring.forEach((d, i) => { const a = 2 * Math.PI * i / ring.length - Math.PI / 2; ang.set(d, a); place(d, R, a); });
        });
    } else {
        const COLS = ['p', 'oth', 'org'], cols = COLS.map(g => vis.filter(d => group(d.n.s) === g)).filter(c => c.length);
        const pos = new Map();
        cols.forEach(c => c.sort((a, b) => b.deg - a.deg).forEach((d, i) => pos.set(d, i)));
        for (let sweep = 0; sweep < 4; sweep++) for (const c of cols) {          // each entry beside the mean place of its links
            const bary = d => {
                const o = nbrs(d).filter(x => pos.has(x) && group(x.n.s) !== group(d.n.s));
                return o.length ? o.reduce((s, x) => s + pos.get(x), 0) / o.length : pos.get(d);
            };
            c.sort((a, b) => bary(a) - bary(b)).forEach((d, i) => pos.set(d, i));
        }
        /* a group longer than the stage is tall wraps into side-by-side columns, in its order, so the whole keeps the
           stage's shape instead of one sliver: rows per column from the count and the stage's proportions */
        const rows = Math.max(10, Math.round(Math.sqrt(vis.length * 250 * H() / (34 * W()))));   // rows*34 : (n/rows)*250 = H : W
        let x = 0;
        const placed = cols.map(c => {
            const n = Math.ceil(c.length / rows), xs = [];
            for (let k = 0; k < n; k++) {
                const part = c.slice(k * rows, (k + 1) * rows);
                part.forEach((d, i) => at.set(d, [x, (i - (part.length - 1) / 2) * 34, false]));
                xs.push(x); x += 250;
            }
            x += 170;                                    // a wider gap between the groups than inside one
            return xs;
        });
        const mid = (x - 420) / 2;
        for (const [d, v] of at) v[0] -= mid;
    }
    return at;
}
const outward = (d, left) => {                         // a name on the ring's left half reads away from it
    const cap = d.el.querySelector('text.cap');
    d.left = left;
    cap.setAttribute('x', left ? -(d.r + 3) : d.r + 3);
    cap.setAttribute('text-anchor', left ? 'end' : 'start');
};
/* where force last left each entry: a switch back to force goes there, and the simulation settles on from it */
const forcePos = new Map(), keepForce = () => { for (const d of nodes) forcePos.set(d, [d.x, d.y]); };
let laidAs = 'force', tl = null, guides = null;
/* the order the entries start in: round the circle, ring by ring (and outward for force), column by column */
function ranks(m, at) {
    const v = [...at].map(([d, [x, y]]) => [d, m === 'circle' ? (Math.atan2(y, x) + Math.PI / 2 + 2 * Math.PI) % (2 * Math.PI) : m === 'columns' ? x : Math.hypot(x, y)]);
    const lo = Math.min(...v.map(p => p[1])), hi = Math.max(...v.map(p => p[1]));
    return new Map(v.map(([d, r]) => [d, (r - lo) / ((hi - lo) || 1)]));
}
function marks(m, at) {                                // the circle's ring, the rings' circles: faint, under the links
    const g = mk('svg:g');
    if (m === 'circle' || m === 'rings')
        for (const r of new Set([...at.values()].map(([x, y]) => Math.round(Math.hypot(x, y))).filter(r => r > 1)))
            g.append(mk('svg:circle', {class: 'gx-guide', r}));
    return g;
}
/* `quick`: the filter changed (the view stays where the reader put it); `now`: the first draw, no motion */
function arrange(m, quick, now) {
    tl?.kill();
    sim.stop();
    if (laidAs === 'force') keepForce();
    laidAs = m;
    for (const d of nodes) outward(d, false);
    const vis = nodes.filter(d => !d.off);
    if (!vis.length) return;
    const at = m === 'force' ? new Map(vis.map(d => [d, [...(forcePos.get(d) || [d.x, d.y]), false]])) : targets(m, vis);
    for (const [d, v] of at) outward(d, v[2]);
    const t1 = !quick || !touched ? viewFor([...at].map(([d, [x, y]]) => [d, x, y])) : T;
    const rank = ranks(m, at), old = guides;
    guides = marks(m, at);
    guideG.append(guides);
    const land = () => {
        for (const [d, [x, y]] of at) {
            d.x = x; d.y = y;
            if (m !== 'force') { d.fx = x; d.fy = y; } else if (!d.el.classList.contains('pin')) d.fx = d.fy = null;
        }
        paint();
        setView(t1); svg.__zoom = t1;                  // d3's own record of the view, so the next wheel starts from here
        old?.remove(); guides.style.opacity = '';
        caps();
        if (m === 'force') sim.alpha(.04).restart();
    };
    arranged = true;
    if (now || REDUCED) { land(); return; }
    const v = {k: T.k, x: T.x, y: T.y};
    guides.style.opacity = '0';
    tl = G.timeline({onUpdate: () => { paint(); setView(d3.zoomIdentity.translate(v.x, v.y).scale(v.k)); }, onComplete: land});
    for (const [d, [x, y]] of at) tl.to(d, {x, y, duration: MOVE, ease: EASE}, STAG * rank.get(d));
    tl.to(v, {k: t1.k, x: t1.x, y: t1.y, duration: MOVE + STAG, ease: EASE}, 0);
    if (old) tl.to(old, {opacity: 0, duration: .16, ease: 'power3.out'}, 0);
    tl.to(guides, {opacity: 1, duration: .22, ease: 'power3.out'}, MOVE + STAG - .14);
    tl.set({}, {}, MOVE + STAG);
    if (hold.at != null) { tl.pause(); tl.progress(hold.at); hold.at = null; }
}
function layoutBar() {
    $('graph-layout').replaceChildren(...Object.entries(LAYOUTS).map(([k, label]) => {
        const b = mk('button', {type: 'button', class: 'rad-mode', 'aria-pressed': String(k === mode), title: label, 'aria-label': label});
        b.innerHTML = LAYOUT_SVG[k];
        b.onclick = () => {
            if (k === mode) return;
            mode = k;
            const q = here();
            if (k === 'force') q.delete('layout'); else q.set('layout', k);
            history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '') + location.hash);
            layoutBar();
            arrange(k, false);
        };
        return b;
    }));
}
layoutBar();

/* a layout worked out before for this same graph (this browser; the 20 latest kept): start from it and skip the long
   first settle, the second of work a big graph costs before it can draw */
const layoutKey = (() => {
    let h = 5381;
    for (const c of nodes.map(d => d.id).join(',') + '|' + links.length) h = (h * 33 + c.charCodeAt(0)) >>> 0;
    return 'hydra-graph-layout:' + location.port + ':' + h.toString(36);
})();
let laid = null;
try { laid = JSON.parse(localStorage.getItem(layoutKey) || 'null'); } catch {}
if (laid) for (const d of nodes) if (laid[d.id]) [d.x, d.y] = laid[d.id];
const keepLayout = () => {
    try {
        localStorage.setItem(layoutKey, JSON.stringify(Object.fromEntries(nodes.map(d => [d.id, [Math.round(d.x), Math.round(d.y)]]))));
        const order = JSON.parse(localStorage.getItem('hydra-graph-layouts') || '[]').filter(k => k !== layoutKey).concat(layoutKey);
        while (order.length > 20) localStorage.removeItem(order.shift());
        localStorage.setItem('hydra-graph-layouts', JSON.stringify(order));
    } catch {}
};
sim.on('tick', () => { paint(); });
sim.on('end', () => { caps(); keepLayout(); if (laidAs === 'force') keepForce(); });
const settle = laid && nodes.every(d => laid[d.id]) ? 0 : Math.min(400, 120 + 2 * nodes.length);
for (let i = 0; i < settle; i++) sim.tick();
if (settle) keepLayout();
paint();
keepForce();
filtered();
fit(false);
if (mode === 'force') sim.alpha(.02).restart(); else arrange(mode, true, true);
let rz;
new ResizeObserver(() => { clearTimeout(rz); rz = setTimeout(() => { if (!touched) fit(false); stage.classList.add('fitted'); }, 120); }).observe(stage);
setTimeout(() => stage.classList.add('fitted'), 900);
window.HydraGraph = {arrange: m => { mode = m; layoutBar(); arrange(m, false); }, get tl() { return tl; }, hold: f => { hold.at = f; }};
})();
