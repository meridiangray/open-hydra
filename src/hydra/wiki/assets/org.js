/* org.js — the org chart (wiki/org.py builds the data). After medusa's rank canvas: cards on a pannable,
   zoomable world, wheel zooms to the cursor, drag pans, Fit (or a double click) refits. Here a card is a
   body with its posts and their holders, top down along the read's placement; a parent's childless
   children stack in columns so a ministry list stays readable. #<body> opens the tree that holds it.
   View: Links draws the record graph instead (`hydra-ctl tree --format mermaid`, as data), laid out in
   layers the way Mermaid's dagre lays it out (`dag` below): every line, labelled, on the same pannable
   world; hovering a card brings out its lines. The column at the right (viewside.js, shared with the
   Radial) filters the Links view by the Radial's logic, and clicking a card shows it under Selected. */
(() => {
const D = JSON.parse(document.getElementById('org-data').textContent);
const U = D.units, E = D.ents, $ = id => document.getElementById(id);
const stage = $('org-stage'), W = 270, GX = 34, GY = 54, POSTS = 6, CHIPS = 18;
const kids = {};
for (const [b, u] of Object.entries(U)) if (u.pid) (kids[u.pid] ??= []).push(b);
const byTitle = (a, b) => E[a].t.localeCompare(E[b].t);
Object.values(kids).forEach(k => k.sort((a, b) => (kids[b]?.length || 0) - (kids[a]?.length || 0) || byTitle(a, b)));
const size = {};
const sz = b => size[b] ??= 1 + U[b].members.length + U[b].posts.length + (kids[b] || []).reduce((n, k) => n + sz(k), 0);
const V = window.HydraView || {};                    // the address (viewurl.js): it beats what was kept
const only = V.bodies ? new Set(V.bodies) : null;     // ?c=: the entries of those collections
const rootOf = b => { while (U[b]?.pid) b = U[b].pid; return b; };
const held = new Set();                               // the trees holding any of them (a tree is kept whole)
if (only) {
    for (const b of only) if (U[b]) held.add(rootOf(b));
    for (const [b, u] of Object.entries(U)) if ([...u.members, ...u.posts.flatMap(q => q.h.map(h => h.b))].some(m => only.has(m))) held.add(rootOf(b));
}
const roots = Object.keys(U).filter(b => !U[b].pid && (!held.size || held.has(b))).sort((a, b) => sz(b) - sz(a) || byTitle(a, b));
const where = {};                                    // a person -> the first card that names them
for (const [b, u] of Object.entries(U)) {
    for (const m of u.members) where[m] ??= b;
    for (const q of u.posts) for (const h of q.h) where[h.b] ??= b;
}
const open = new Set(), wide = new Set();            // expanded cards; cards showing all their posts
let tree = null, OCV = null, OCL = null, hit = null;

/* ---- the Links view's model: the record graph (every line the filter keeps), in groups joined by any
   line; each group is named by the top of its largest tree of primary parents. `regroup` reruns it ---- */
const G = D.links || {nodes: {}, edges: [], sets: {collection: [], group: []}, conf: {hide: [], hide_links: []}, types: []};
const GN = G.nodes, GE = G.edges.map((e, i) => ({...e, i}));
const hue = t => Math.round(Math.max(0, G.types.indexOf(t)) * 360 / Math.max(1, G.types.length) + 200) % 360;
const colour = t => (G.colours || {})[t] || `hsl(${hue(t)} 55% 55%)`;  // as the Radial colours a link type
let VE = GE, gpid = {}, gkids = {}, gsize = {}, linked = new Set(), groups = [];
const gsz = b => gsize[b] ??= 1 + (gkids[b] || []).reduce((n, k) => n + gsz(k), 0);
function regroup() {
    VE = GE.filter(e => side.linkOn(e.t) && side.shows(e.a) && side.shows(e.b));
    gpid = {}; gkids = {}; gsize = {};
    const above = (a, b) => { for (let x = a; x; x = gpid[x]) if (x === b) return true; return false; };
    for (const e of VE) if (e.k === 'parent' && !(e.b in gpid) && !above(e.a, e.b)) gpid[e.b] = e.a;
    for (const [b, a] of Object.entries(gpid)) (gkids[a] ??= []).push(b);
    Object.values(gkids).forEach(k => k.sort((a, b) => (gkids[b]?.length || 0) - (gkids[a]?.length || 0) || byTitle(a, b)));
    linked = new Set(VE.flatMap(e => [e.a, e.b]));
    const up = {}, find = i => { while (up[i] && up[i] !== i) i = up[i]; return i; };
    for (const e of VE) { const a = find(e.a), b = find(e.b); if (a !== b) up[a < b ? b : a] = a < b ? a : b; }
    const comps = {};                                // groups: the entries any line joins
    for (const b of linked) (comps[find(b)] ??= []).push(b);
    groups = Object.values(comps).map(ids => {
        const set = new Set(ids);
        return {ids: set, tops: ids.filter(b => !set.has(gpid[b])).sort((a, b) => gsz(b) - gsz(a) || byTitle(a, b))};
    }).sort((a, b) => b.ids.size - a.ids.size || byTitle(a.tops[0], b.tops[0]));
    if (gtree !== null && gtree >= groups.length) gtree = groups.length ? 0 : null;
}
const groupOf = b => groups.findIndex(g => g.ids.has(b));
let view = 'bodies', gtree = null, picked = null;    // the Links view's group: an index, or null for all
let wanted = null;                                   // the view last used, or /org?view=links
try { wanted = hydraPrefs.get('hydra-org-view'); } catch (e) {}
wanted = new URLSearchParams(location.search).get('view') || wanted;

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const page = b => D.page.replace('{}', b);
const initials = t => t.split(/\s+/).filter(w => /^[A-Z]/.test(w)).slice(0, 2).map(w => w[0]).join('') || t[0] || '?';
const yrs = h => h.from || h.to ? `${h.from || '?'}–${h.to || (h.now ? '' : '?')}` : '';
const chip = (b, extra = '', tip = '') => {
    const e = E[b];
    return `<a class="ocav${e.former ? ' former' : ''}${extra}" href="${page(b)}" data-b="${b}" title="${esc(e.t + (tip ? ' · ' + tip : ''))}">`
         + (e.img ? `<img src="${esc(e.img)}" alt="" loading=lazy>` : `<i>${esc(initials(e.t))}</i>`) + '</a>';
};
const icon = k => k && D.icons[k] ? `<span class=ocg title="${esc(D.icons[k].label)}">${D.icons[k].svg}</span>` : '';

/* Years (the Filter's Years card, viewside.js): a holder shows when their term overlaps the range; a post with no holder
   in it is left out of the card */
let span = {from: null, to: null};
const num = v => v === null || v === undefined || v === '' ? null : +v;
const within = h => {
    if (span.from == null && span.to == null) return true;
    const a = num(h.from), z = num(h.to) ?? (h.now ? Infinity : a);
    if (a == null && z == null) return false;
    return (span.to == null || (a ?? -Infinity) <= span.to) && (span.from == null || (z ?? Infinity) >= span.from);
};
const postsOf = u => u.posts.map(q => {
    const seen = new Set(), hs = q.h.filter(h => within(h) && !seen.has(h.b) && seen.add(h.b));
    return {...q, hs, people: seen.size};
}).filter(q => q.hs.length || (span.from == null && span.to == null));

function card(b) {
    const u = U[b], e = E[b], n = (kids[b] || []).length, all = wide.has(b), ps = postsOf(u);
    const posts = ps.slice(0, all ? undefined : POSTS).map(q => {
        const [last, ...rest] = q.hs;
        const extra = q.people - 1 - Math.min(2, rest.length);
        const who = last ? `<div class=och>${chip(last.b, last.now ? ' now' : '', yrs(last))}`
            + `<span class=ocnm><a href="${page(last.b)}" data-b="${last.b}">${esc(E[last.b].t)}</a><small>${esc(yrs(last))}${last.now ? ' · in office' : ''}</small></span>`
            + (rest.length ? `<span class=ocr>${rest.slice(0, 2).map(h => chip(h.b, ' sm', yrs(h))).join('')}`
               + (extra > 0 ? `<span class=ocmore>+${extra}</span>` : '') + '</span>' : '') + '</div>'
            : '<div class="och meta">no holder recorded</div>';
        return `<li>${icon(q.role) || '<span class="ocg none"></span>'}<div><a class=pt href="${page(q.b)}" data-b="${q.b}">${esc(q.t)}</a>${who}</div></li>`;
    }).join('');
    const more = ps.length > POSTS ? `<button type=button class=ocx data-wide="${b}">${all ? 'Fewer posts' : `+${ps.length - POSTS} more posts`}</button>` : '';
    const mem = u.members.length ? `<div class=ocm>${u.members.slice(0, CHIPS).map(m => chip(m)).join('')}`
        + (u.members.length > CHIPS ? `<span class=ocmore>+${u.members.length - CHIPS}</span>` : '') + '</div>' : '';
    const sub = [u.k, ps.length && `${ps.length} post${ps.length > 1 ? 's' : ''}`,
                 u.members.length && `${u.members.length} ${u.members.length > 1 ? 'people' : 'person'}`].filter(Boolean).join(' · ');
    const nfx = HydraFacts.count(u.fx);
    return `<div class="occ g-${u.s === 'Person' ? 'p' : 'org'}${e.former ? ' former' : ''}${b === hit ? ' hit' : ''}${b === picked ? ' picked' : ''}${nfx ? ' hasfx' : ''}" data-id="${b}">`
        + (nfx ? `<button type=button class=fx-b data-fx="${b}" aria-expanded=false title="Facts" aria-label="Facts">${HydraFacts.svg('facts')}${nfx}</button>` : '')
        + `<div class=oct>${icon(u.icon)}<div class=ocn><a href="${page(b)}" data-b="${b}">${esc(e.t)}</a><span class=ocs>${esc(sub)}</span></div></div>`
        + (posts ? `<ul class=ocp>${posts}</ul>${more}` : '') + mem
        + (n ? `<button type=button class=octg data-tg="${b}" aria-expanded=${open.has(b)}>${open.has(b) ? '▾' : '▸'} ${n} more</button>` : '')
        + '</div>';
}

/* a Links card, as a Mermaid box reads: its kind small over its name, its title in italics under */
function gcard(b) {
    const n = GN[b], e = E[b], nfx = HydraFacts.count(n.fx);
    return `<div class="occ ocgn g-${n.s === 'Person' ? 'p' : 'org'}${e.former ? ' former' : ''}${b === hit ? ' hit' : ''}${b === picked ? ' picked' : ''}${nfx ? ' hasfx' : ''}" data-id="${b}">`
        + (nfx ? `<button type=button class=fx-b data-fx="${b}" aria-expanded=false title="Facts" aria-label="Facts">${HydraFacts.svg('facts')}${nfx}</button>` : '')
        + `<span class=ocgk>${esc(n.k)}</span><a class=ocgt href="${page(b)}" data-b="${b}">${esc(e.t)}</a>`
        + (n.sub ? `<i class=ocgs>${esc(n.sub)}</i>` : '') + '</div>';
}

/* top down: a card over its children; childless children stack in balanced columns under one bus */
function layout(H, vis, tops) {
    const box = {};
    const measure = b => {
        const ks = vis(b), leaves = ks.filter(k => !vis(k).length), branches = ks.filter(k => vis(k).length);
        const items = [];
        if (leaves.length) {
            const C = leaves.length < 4 ? leaves.length : Math.min(6, Math.ceil(leaves.length / 4));
            const cols = Array.from({length: C}, () => ({h: 0, ids: []}));
            for (const k of leaves) {
                const c = cols.reduce((a, x) => x.h < a.h ? x : a);
                c.ids.push(k); c.h += H[k] + 14;
            }
            items.push({cols, w: C * W + (C - 1) * GX, h: Math.max(...cols.map(c => c.h)) - 14});
        }
        for (const k of branches) items.push({id: k, ...measure(k)});
        const rw = items.reduce((n, x) => n + x.w, 0) + Math.max(0, items.length - 1) * GX;
        return box[b] = {items, rw, w: Math.max(W, rw), h: H[b] + (items.length ? GY + Math.max(...items.map(x => x.h)) : 0)};
    };
    const xy = {}, lines = [];
    const place = (b, x, y) => {
        const m = box[b], cx = x + m.w / 2;
        xy[b] = {x: cx - W / 2, y};
        if (!m.items.length) return;
        const top = y + H[b] + GY, bus = y + H[b] + GY / 2, drops = [];
        let ix = x + (m.w - m.rw) / 2;
        for (const it of m.items) {
            if (it.cols) {
                it.cols.forEach((c, j) => {
                    const colx = ix + j * (W + GX);
                    let cy = top;
                    const spine = colx - GX / 2 + 6;
                    drops.push(spine);
                    for (const k of c.ids) {
                        xy[k] = {x: colx, y: cy};
                        lines.push(`M${spine},${cy + 22}H${colx}`);
                        cy += H[k] + 14;
                    }
                    lines.push(`M${spine},${bus}V${cy - 14 - H[c.ids.at(-1)] + 22}`);
                });
            } else {
                place(it.id, ix, top);
                drops.push(ix + it.w / 2);
                lines.push(`M${ix + it.w / 2},${bus}V${top}`);
            }
            ix += it.w + GX;
        }
        lines.push(`M${cx},${y + H[b]}V${bus}`, `M${Math.min(cx, ...drops)},${bus}H${Math.max(cx, ...drops)}`);
    };
    let x = 40, h = 0;
    for (const r of tops) { measure(r); place(r, x, 40); x += box[r].w + GX * 2; h = Math.max(h, box[r].h); }
    return {xy, lines, w: x + 40 - GX * 2, h: h + 80};
}

/* ---- Links: the record graph in layers, as dagre lays out a Mermaid flowchart (no library) ----
   1 rank: every line puts its far end a layer or more below its near end, as the Mermaid source reads
     (a loop's closing line is turned round to rank it); an entry with lines only downward sits just
     above the nearest of them
   2 a line through several layers gets a waypoint in each; its label is the waypoint in the gap between
     two layers of cards, sized to the label, so a label never sits on a card or another label
   3 each layer ordered to cross as few lines as it can: barycentre sweeps down and up, the best kept
   4 x: every card and waypoint as near the weighted mean of its neighbours as the order and the widths
     allow (pool-adjacent-violators per layer); waypoints weigh more, so long lines run straight
   5 lines are straight runs through their waypoints, rounded only at a bend (owner: a spline through 4+ fanned lines
     swung into wide arcs), cut at the card's edge */
const SEP = {card: 40, way: 12, y: 22};
function dag(ids, edges, size, lsize) {
    const V = new Set(ids), es = edges.filter(e => V.has(e.a) && V.has(e.b) && e.a !== e.b);
    const outOf = {}, state = {}, back = new Set();
    for (const v of ids) outOf[v] = [];
    for (const e of es) outOf[e.a].push(e);
    const dfs = v => {
        state[v] = 1;
        for (const e of outOf[v]) if (state[e.b] === 1) back.add(e); else if (!state[e.b]) dfs(e.b);
        state[v] = 2;
    };
    for (const v of ids) if (!state[v]) dfs(v);
    const S = e => back.has(e) ? e.b : e.a, T = e => back.has(e) ? e.a : e.b;
    const down = {}, up = {}, deg = {};
    for (const v of ids) { down[v] = []; up[v] = []; }
    for (const e of es) { down[S(e)].push(e); up[T(e)].push(e); }
    const topo = [], q = ids.filter(v => !up[v].length);
    for (const v of ids) deg[v] = up[v].length;
    while (q.length) { const v = q.shift(); topo.push(v); for (const e of down[v]) if (!--deg[T(e)]) q.push(T(e)); }
    const rank = {};
    for (const v of topo) rank[v] = Math.max(0, ...up[v].map(e => rank[S(e)] + 1));
    for (const v of [...topo].reverse()) if (!up[v].length && down[v].length) rank[v] = Math.min(...down[v].map(e => rank[T(e)])) - 1;
    const r0 = Math.min(...ids.map(v => rank[v]));

    const L = [], node = {}, chains = [];
    const add = (key, layer, w, h, more) => { const n = node[key] = {key, layer, w, h, up: [], down: [], ...more}; (L[layer] ??= []).push(n); return n; };
    const link = (a, b) => { a.down.push(b); b.up.push(a); };
    for (const v of ids) add(v, 2 * (rank[v] - r0), size[v].w, size[v].h, {id: v});
    for (const e of es) {
        const s = node[S(e)], t = node[T(e)], span = (t.layer - s.layer) / 2;
        const at = s.layer + 1 + 2 * Math.floor((span - 1) / 2);         // the label's gap: the middle one
        const way = [s];
        for (let l = s.layer + 1; l < t.layer; l++) {
            const lab = l === at && e.l, d = add(`${e.i}@${l}`, l, lab ? lsize[e.i].w : 4, lab ? lsize[e.i].h : 0, {dummy: true, lab});
            link(way.at(-1), d); way.push(d);
        }
        link(way.at(-1), t); way.push(t);
        chains.push({e, way: back.has(e) ? way.reverse() : way});
    }
    for (let l = 0; l < L.length; l++) L[l] ??= [];

    // 3 order: first as a depth-first walk from the given order reaches them, then barycentre sweeps
    const seen = new Map();
    const visit = n => { if (seen.has(n)) return; seen.set(n, seen.size); n.down.forEach(visit); };
    ids.forEach(v => visit(node[v]));
    const number = () => L.forEach(l => l.forEach((n, i) => n.p = i));
    L.forEach(l => l.sort((a, b) => seen.get(a) - seen.get(b)));
    number();
    const crossings = () => {
        let c = 0;
        for (const l of L) {
            const segs = l.flatMap(u => u.down.map(v => [u.p, v.p]));
            for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++)
                if ((segs[i][0] - segs[j][0]) * (segs[i][1] - segs[j][1]) < 0) c++;
        }
        return c;
    };
    const pairCross = (u, v) => {                    // crossings between u's lines and v's, u left of v
        let c = 0;
        for (const side of ['up', 'down']) for (const a of u[side]) for (const b of v[side]) if (a.p > b.p) c++;
        return c;
    };
    const transpose = () => {                        // swap neighbours while that crosses fewer lines
        for (let pass = 0, swapped = true; swapped && pass < 8; pass++) {
            swapped = false;
            for (const l of L) for (let i = 0; i + 1 < l.length; i++) {
                const u = l[i], v = l[i + 1];
                if (pairCross(u, v) > pairCross(v, u)) { l[i] = v; l[i + 1] = u; v.p = i; u.p = i + 1; swapped = true; }
            }
        }
    };
    transpose();
    let best = L.map(l => [...l]), fewest = crossings();
    for (let it = 0; it < 24 && fewest; it++) {
        const goingDown = it % 2 === 0, seq = L.map((_, i) => i);
        for (const l of goingDown ? seq.slice(1) : seq.reverse().slice(1)) {
            for (const n of L[l]) {
                const m = goingDown ? n.up : n.down;
                n.bc = m.length ? m.reduce((s, x) => s + x.p, 0) / m.length : n.p;
            }
            L[l].sort((a, b) => a.bc - b.bc || a.p - b.p);
            L[l].forEach((n, i) => n.p = i);
        }
        transpose();
        const c = crossings();
        if (c < fewest) { fewest = c; best = L.map(l => [...l]); }
    }
    best.forEach((l, i) => L[i] = l);
    number();

    // 4 x: least squares to what each node wants, keeping the order and the gaps (pool adjacent violators)
    const gap = (a, b) => (a.w + b.w) / 2 + (a.dummy && b.dummy ? SEP.way : a.dummy || b.dummy ? SEP.way + 10 : SEP.card);
    const settle = (l, want) => {
        const off = [0];
        for (let i = 1; i < l.length; i++) off[i] = off[i - 1] + gap(l[i - 1], l[i]);
        const pools = [];
        l.forEach((n, i) => {
            pools.push({v: want(n) - off[i], w: n.dummy ? 2 : 1, n: 1});
            while (pools.length > 1 && pools.at(-2).v > pools.at(-1).v) {
                const b = pools.pop(), a = pools.at(-1);
                a.v = (a.v * a.w + b.v * b.w) / (a.w + b.w); a.w += b.w; a.n += b.n;
            }
        });
        let i = 0;
        for (const p of pools) for (let k = 0; k < p.n; k++, i++) l[i].x = p.v + off[i];
    };
    const pull = (u, v) => u.dummy && v.dummy ? 8 : u.dummy || v.dummy ? 2 : 1;
    const mean = (n, ms) => {
        let s = 0, w = 0;
        for (const m of ms) { const k = pull(n, m); s += m.x * k; w += k; }
        return w ? s / w : n.x;
    };
    L.forEach(l => settle(l, () => 0));
    for (let it = 0; it < 8; it++) {
        const goingDown = it % 2 === 0;
        for (const l of goingDown ? L.slice(1) : L.slice(0, -1).reverse()) settle(l, n => mean(n, goingDown ? n.up : n.down));
    }
    for (let it = 0; it < 4; it++) for (const l of L) settle(l, n => mean(n, [...n.up, ...n.down]));

    // y: each layer as tall as its tallest card or label, cards centred on its middle
    let y = 0;
    L.forEach((l, i) => {
        const h = Math.max(i % 2 ? 0 : 24, ...l.map(n => n.h));
        l.forEach(n => n.y = y + h / 2);
        y += h + SEP.y;
    });
    const all = Object.values(node).filter(n => !n.dummy || n.lab);
    const x0 = Math.min(...all.map(n => n.x - n.w / 2)), x1 = Math.max(...all.map(n => n.x + n.w / 2));
    for (const n of Object.values(node)) n.x -= x0;
    return {node, chains, w: x1 - x0, h: y - SEP.y};
}

/* where the line from a card's centre toward p leaves the card (dagre's intersectRect) */
function edgeOf(n, p) {
    const dx = p.x - n.x, dy = p.y - n.y;
    let w = n.w / 2, h = n.h / 2;
    if (!dx && !dy) return {x: n.x, y: n.y + h};
    if (Math.abs(dy) * w > Math.abs(dx) * h) { if (dy < 0) h = -h; return {x: n.x + h * dx / dy, y: n.y + h}; }
    if (dx < 0) w = -w;
    return {x: n.x + w, y: n.y + w * dy / dx};
}
/* straight runs through the points; a bend is rounded by at most R, a run that hardly turns keeps no curve at all */
const R = 8;
function polyline(p) {
    const f = v => +v.toFixed(1);
    p = p.filter((q, i) => !i || Math.hypot(q.x - p[i - 1].x, q.y - p[i - 1].y) > .5);
    let d = `M${f(p[0].x)},${f(p[0].y)}`;
    for (let i = 1; i + 1 < p.length; i++) {
        const a = p[i - 1], b = p[i], c = p[i + 1];
        const l1 = Math.hypot(b.x - a.x, b.y - a.y), l2 = Math.hypot(c.x - b.x, c.y - b.y);
        const turn = Math.abs((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)) / (l1 * l2);
        if (turn < .05) continue;                        // nearly straight on: no bend to round
        const r = Math.min(R, l1 / 2, l2 / 2);
        d += `L${f(b.x - (b.x - a.x) * r / l1)},${f(b.y - (b.y - a.y) * r / l1)}Q${f(b.x)},${f(b.y)} ${f(b.x + (c.x - b.x) * r / l2)},${f(b.y + (c.y - b.y) * r / l2)}`;
    }
    return d + `L${f(p.at(-1).x)},${f(p.at(-1).y)}`;
}

/* the Links view: each group laid out on its own, the groups in rows about the stage's shape */
function drawLinks(world, svg) {
    const chosen = gtree === null ? groups : [groups[gtree]];
    const ids = chosen.flatMap(g => [...g.tops, ...[...g.ids].filter(b => !g.tops.includes(b)).sort(byTitle)]);
    const inView = new Set(ids), es = VE.filter(e => inView.has(e.a) && inView.has(e.b));
    world.style.width = '100000px';                  // so a card or label takes its own width when measured
    world.insertAdjacentHTML('beforeend', ids.map(gcard).join('')
        + es.filter(e => e.l).map(e => `<span class=ocel data-i="${e.i}" data-a="${e.a}" data-b="${e.b}">${esc(e.l)}</span>`).join(''));
    const size = {}, lsize = {};
    world.querySelectorAll('.occ').forEach(c => size[c.dataset.id] = {w: c.offsetWidth, h: c.offsetHeight});
    world.querySelectorAll('.ocel').forEach(c => lsize[c.dataset.i] = {w: c.offsetWidth, h: c.offsetHeight});
    const laid = chosen.map(g => dag(ids.filter(b => g.ids.has(b)), es, size, lsize));
    const r = stage.getBoundingClientRect(), ratio = r.height ? r.width / r.height : 1.6;
    const area = laid.reduce((n, g) => n + (g.w + 80) * (g.h + 80), 0);
    const lim = Math.max(...laid.map(g => g.w), Math.sqrt(area * ratio));
    const rows = [];
    for (const g of laid) {
        const row = rows.at(-1), w = row ? row.w + 80 + g.w : Infinity;
        if (row && w <= lim) { row.gs.push(g); row.w = w; row.h = Math.max(row.h, g.h); }
        else rows.push({gs: [g], w: g.w, h: g.h});
    }
    const full = Math.max(...rows.map(x => x.w)), xy = {}, ww = {}, paths = [], labels = {};
    let y = 40;
    for (const row of rows) {
        let x = 40 + (full - row.w) / 2;
        for (const g of row.gs) {
            for (const n of Object.values(g.node)) { n.x += x; n.y += y; }
            for (const n of Object.values(g.node)) if (n.id) { xy[n.id] = {x: n.x - n.w / 2, y: n.y - n.h / 2}; ww[n.id] = n.w; }
            /* a card's line ends spread along the edge they leave by, in the order of where they head, so a fan does not meet in one point */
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
            for (const {e, way, at} of g.chains) {
                const p = way.map(n => ({x: n.x, y: n.y}));
                p[0] = at?.[0] || edgeOf(way[0], p[1]); p[p.length - 1] = at?.[1] || edgeOf(way.at(-1), p.at(-2));
                paths.push(`<path class="ocl ${e.k}" data-a="${e.a}" data-b="${e.b}" d="${polyline(p)}"`
                           + (e.k === 'side' ? '' : ' marker-start="url(#ocarrow)"')
                           + `><title>${esc((e.k === "side" ? `${E[e.a].t} — ${E[e.b].t}` : `${E[e.b].t} → ${E[e.a].t}`) + (e.l ? ": " + e.l : ""))}</title></path>`);
                const lab = way.find(n => n.lab);
                if (lab) labels[e.i] = {x: lab.x - lab.w / 2, y: lab.y - lab.h / 2};
            }
            x += g.w + 80;
        }
        y += row.h + 80;
    }
    world.querySelectorAll('.occ').forEach(c => { const p = xy[c.dataset.id]; c.style.left = p.x + 'px'; c.style.top = p.y + 'px'; });
    world.querySelectorAll('.ocel').forEach(c => { const p = labels[c.dataset.i]; if (p) { c.style.left = p.x + 'px'; c.style.top = p.y + 'px'; } else c.remove(); });
    svg.innerHTML = '<defs><marker id=ocarrow viewBox="0 0 10 10" refX=10 refY=5 markerUnits=userSpaceOnUse markerWidth=9 markerHeight=9 orient=auto-start-reverse>'
                  + '<path d="M0,0L10,5L0,10z"/></marker></defs>' + paths.join('');
    world.querySelectorAll('.occ').forEach(c => {                       // a card's own lines stand out while hovered
        const b = c.dataset.id, mine = x => x.dataset.a === b || x.dataset.b === b;
        c.onmouseenter = () => world.querySelectorAll('.ocl,.ocel').forEach(x => x.classList.add(mine(x) ? 'on' : 'dim'));
        c.onmouseleave = () => world.querySelectorAll('.ocl,.ocel').forEach(x => x.classList.remove('on', 'dim'));
    });
    return {xy, ww, w: full + 80, h: y - 80 + 40};
}

function draw() {
    if (view === 'links' && !groups.length) {
        stage.innerHTML = '<p class="meta pad"><a href="#" id=org-none>Reset them</a></p>';
        $('org-none').onclick = e => { e.preventDefault(); side.reset(); };
        OCL = null;
        return;
    }
    if (view === 'links') {
        stage.innerHTML = '<div class=ocw><svg class=oce></svg></div>';
        const world = stage.querySelector('.ocw'), svg = world.querySelector('svg');
        const L = drawLinks(world, svg);
        svg.setAttribute('width', L.w); svg.setAttribute('height', L.h);
        world.style.width = L.w + 'px'; world.style.height = L.h + 'px';
        OCL = {W: L.w, H: L.h, xy: L.xy, ww: L.ww};
        apply();
        return;
    }
    const shown = [];
    const vis = b => open.has(b) ? kids[b] || [] : [];
    const tops = tree ? [tree] : roots;
    const walk = b => { shown.push(b); vis(b).forEach(walk); };
    tops.forEach(walk);
    closeFacts();
    stage.innerHTML = `<div class=ocw><svg class=oce></svg>${shown.map(card).join('')}</div>`;
    const world = stage.querySelector('.ocw'), H = {};
    world.querySelectorAll('.occ').forEach(c => H[c.dataset.id] = c.offsetHeight);
    const L = layout(H, vis, tops);
    world.querySelectorAll('.occ').forEach(c => { const p = L.xy[c.dataset.id]; c.style.left = p.x + 'px'; c.style.top = p.y + 'px'; });
    const svg = world.querySelector(':scope>svg.oce');                 // not the cards' icons
    svg.setAttribute('width', L.w); svg.setAttribute('height', L.h);
    svg.innerHTML = `<path d="${L.lines.join('')}"/>`;
    world.style.width = L.w + 'px'; world.style.height = L.h + 'px';
    OCL = {W: L.w, H: L.h, xy: L.xy};
    world.querySelectorAll('[data-tg]').forEach(x => x.onclick = () => {
        const b = x.dataset.tg; open.has(b) ? open.delete(b) : open.add(b); keep(b);
    });
    world.querySelectorAll('[data-wide]').forEach(x => x.onclick = () => {
        const b = x.dataset.wide; wide.has(b) ? wide.delete(b) : wide.add(b); keep(b);
    });
    apply();
}
/* redraw without the clicked card jumping: keep its screen position */
function keep(b) {
    const before = OCL.xy[b];
    draw();
    const after = OCL.xy[b];
    if (before && after && OCV) { OCV.x -= (after.x - before.x) * OCV.k; OCV.y -= (after.y - before.y) * OCV.k; apply(); }
}
const world = () => stage.querySelector('.ocw');
const apply = () => { if (!OCV) fit(); else world().style.transform = `translate(${OCV.x}px,${OCV.y}px) scale(${OCV.k})`; };
const lo = r => Math.min(1, Math.max(.08, Math.min((r.width - 24) / OCL.W, (r.height - 24) / OCL.H)));
function fit() {
    const r = stage.getBoundingClientRect();
    if (!OCL || !r.width) return;
    const k = lo(r);
    OCV = {k, x: (r.width - OCL.W * k) / 2, y: 10};
    touched = false;
    world().style.transform = `translate(${OCV.x}px,${OCV.y}px) scale(${OCV.k})`;
}
/* fit-first: the stage settles after the first draw (the desktop shell styles the frame once the page is in, fonts land):
   until the reader pans or zooms, every change of the stage's size refits, and the chart shows once the size holds */
let orz, touched = false;
new ResizeObserver(() => { clearTimeout(orz); orz = setTimeout(() => { if (OCL && !touched) fit(); stage.classList.add('fitted'); }, 120); }).observe(stage);
setTimeout(() => stage.classList.add('fitted'), 900);
function centre(b) {
    const r = stage.getBoundingClientRect(), p = OCL.xy[b];
    if (!p) return;
    const k = Math.max(OCV?.k || 0, .85);
    OCV = {k, x: r.width / 2 - (p.x + (OCL.ww?.[b] ?? W) / 2) * k, y: 60 - p.y * k};
    touched = true;
    apply();
}

/* the fact bubble on a card's corner: its list opens beside it (the Selected card's list, facts.py), over the stage and not on the world */
function closeFacts() {
    stage.querySelector('.fx-pop')?.remove();
    stage.querySelectorAll('.fx-b[aria-expanded=true]').forEach(x => x.setAttribute('aria-expanded', 'false'));
}
function openFacts(btn) {
    const b = btn.dataset.fx, was = stage.querySelector('.fx-pop')?.dataset.b;
    closeFacts();
    const fx = U[b]?.fx || GN[b]?.fx;
    if (was === b || !fx) return;
    const pop = document.createElement('div');
    pop.className = 'fx-pop'; pop.dataset.b = b;
    pop.append(HydraFacts.list(fx, page));
    stage.append(pop);
    btn.setAttribute('aria-expanded', 'true');
    const br = btn.getBoundingClientRect(), sr = stage.getBoundingClientRect();
    let left = br.left - sr.left - 8, top = br.bottom - sr.top + 6;
    left = Math.max(8, Math.min(left, sr.width - pop.offsetWidth - 8));
    if (top + pop.offsetHeight > sr.height - 8) top = Math.max(8, sr.height - pop.offsetHeight - 8);
    pop.style.left = left + 'px'; pop.style.top = top + 'px';
}
addEventListener('keydown', e => { if (e.key === 'Escape') closeFacts(); });

stage.addEventListener('wheel', e => {
    if (!OCV || e.target.closest('.fx-pop')) return;
    closeFacts();
    e.preventDefault();
    const r = stage.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    const k2 = Math.min(2.5, Math.max(lo(r), OCV.k * Math.exp(-e.deltaY * .0015)));
    touched = true;
    OCV = {k: k2, x: px - (px - OCV.x) * (k2 / OCV.k), y: py - (py - OCV.y) * (k2 / OCV.k)};
    apply();
}, {passive: false});
stage.addEventListener('pointerdown', e => {
    if (e.button !== 0 || e.target.closest('a,button,.fx-pop') || !OCV) return;
    closeFacts();
    const sx = e.clientX - OCV.x, sy = e.clientY - OCV.y;
    let moved = false;
    dragged = false;
    const move = ev => {
        if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 4) return;
        moved = dragged = touched = true; stage.classList.add('panning');
        OCV.x = ev.clientX - sx; OCV.y = ev.clientY - sy; apply();
    };
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); stage.classList.remove('panning'); };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
});
stage.addEventListener('dblclick', e => { if (!e.target.closest('a,button')) fit(); });
let dragged = false;                                 // the last press panned: its click selects nothing
/* a plain click on a name shows it under Selected; a ctrl, shift or middle click still opens its page */
const plain = e => e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey;
stage.addEventListener('click', e => {
    const fb = e.target.closest('.fx-b');
    if (fb) { openFacts(fb); return; }
    if (e.target.closest('.fx-pop')) { const l = e.target.closest('a[data-b]'); if (!(l && E[l.dataset.b] && plain(e))) return; }
    else closeFacts();
    const a = e.target.closest('a[data-b]');
    if (a && E[a.dataset.b] && plain(e)) { e.preventDefault(); pick(a.dataset.b); return; }
    const c = e.target.closest('.occ');
    if (dragged || !c || e.target.closest('a,button')) return;
    pick(c.dataset.id);
});

/* ---- the column at the right (viewside.js, shared with the Radial): Filter, and Selected ---- */
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids);
    return x;
};
V.preset?.('hydra-org:' + location.pathname + ':filter', G.sets);
const side = HydraSide({
    el: document.querySelector('.vside'), key: 'hydra-org:' + location.pathname + ':filter',
    nodes: GN, links: GE.map(e => e.t), sets: G.sets, conf: G.conf, colour,
    extra: () => [],
    onchange: () => { span = side.years(); regroup(); hit = null; options(); OCV = null; draw(); },
    title: b => E[b]?.t, onfeature: f => { location.hash = f.b; pick(f.b); },
    pick: b => { if (!E[b]) return false; location.hash = b; pick(b); },
});
span = side.years();
/* Selected: the entry clicked, its kind and title, where its records came from; its relations are the shared card's (the
   server's, a row on the chart picks it here), then its Posts with their holders */
function pick(b) {
    picked = b;
    stage.querySelectorAll('.occ').forEach(c => c.classList.toggle('picked', c.dataset.id === b));
    const e = E[b], n = GN[b], u = U[b];
    const schemaOf = o => GN[o]?.s || U[o]?.s || E[o]?.s;
    const choose = o => ({b: o, t: E[o]?.t || o, s: schemaOf(o), href: D.page.replace('{}', o),
                          onclick: ev => { if (E[o] && plain(ev)) { ev.preventDefault(); pick(o); } }});
    const groups = {};
    for (const q of u?.posts || []) (groups.Posts ??= {label: 'Posts', rows: []}).rows.push(
        {...choose(q.b), t: q.t, note: q.h.map(h => E[h.b].t).join(', ')});
    const where = n ? [...(n.c || []).map(i => G.sets.collection[i]), ...(n.g || []).map(i => G.sets.group[i])].join(' · ') : '';
    side.card({b, t: e.t, k: n?.k || u?.k, s: schemaOf(b), img: e.img, sub: [n?.sub, e.former ? 'former' : '', where],
               groups: Object.values(groups)});
}

/* which view and tree, and where in it: #<body> picks the tree holding it and opens the way down to it;
   an entry only the Links view draws opens that view */
/* the focus is kept for the visit after (as the Radial keeps its own); an address that names one wins */
const FOCUS = 'hydra-org:' + location.pathname + ':focus';
const remember = () => { try { sessionStorage.setItem(FOCUS, decodeURIComponent(location.hash.slice(1))); } catch {} };
function route() {
    remember();
    const h = decodeURIComponent(location.hash.slice(1)), depth = h === V.focus ? V.depth : 0;
    const inBodies = U[h] ? h : where[h], inLinks = linked.has(h) ? h : null;
    if (h && (view === 'links' ? !inLinks && inBodies : !inBodies && inLinks)) setView(view === 'links' ? 'bodies' : 'links', false);
    const at = view === 'links' ? inLinks : inBodies;
    hit = at || null;
    if (at && view === 'links') gtree = groupOf(at);
    else if (at) {
        tree = rootOf(at);
        for (let b = U[at].pid; b; b = U[b].pid) open.add(b);
        open.add(at);
        if (depth && U[at]) {                        // ?depth=: the levels shown below it, and no more
            const down = (b, d) => { if (d < depth) for (const k of kids[b] || []) { open.add(k); down(k, d + 1); } };
            down(at, 1);
        }
    }
    sel.value = (view === 'links' ? gtree : tree) ?? '';
    OCV = null; draw();
    if (at) centre(at);
}
const sel = $('org-tree'), vbox = $('org-view');
const vbtn = v => vbox.querySelector('[data-v=' + v + ']');
const vsel = {set value(v) { vbox.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === v ? 'true' : 'false')); }};
function options() {
    sel.innerHTML = view === 'links'
        ? groups.slice(0, 60).map((g, i) => `<option value="${i}">${esc(E[g.tops[0]].t)} (${g.ids.size})</option>`).join('')
          + (groups.length > 1 ? `<option value="">All ${groups.length} groups</option>` : '')
        : roots.slice(0, 60).map(r => `<option value="${r}">${esc(E[r].t)} (${sz(r)})</option>`).join('')
          + (roots.length > 1 ? `<option value="">All ${roots.length} trees</option>` : '');
    sel.value = (view === 'links' ? gtree : tree) ?? '';
    $('org-open').hidden = $('org-shut').hidden = view === 'links';     // the Links view is always open
}
function setView(v, redraw = true) {
    view = v; vsel.value = v; hit = null;
    try { hydraPrefs.set('hydra-org-view', v); } catch (e) {}
    options();
    side.redraw();
    if (redraw) { history.replaceState(null, '', '#'); remember(); OCV = null; draw(); }
}
vbox.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { if (!b.disabled) setView(b.dataset.v); });
sel.onchange = () => {
    hit = null;
    if (view === 'links') gtree = sel.value === '' ? null : +sel.value;
    else { tree = sel.value || null; if (tree) open.add(tree); }
    history.replaceState(null, '', '#'); remember(); OCV = null; draw();
};
$('org-open').onclick = () => { (tree ? [tree] : roots).forEach(function all(b) { if (kids[b]) { open.add(b); kids[b].forEach(all); } }); OCV = null; draw(); };
$('org-shut').onclick = () => { open.clear(); if (tree) open.add(tree); OCV = null; draw(); };
$('org-fit').onclick = fit;
const names = () => {
    const out = {};
    for (const b of view === 'links' ? linked : [...Object.keys(U), ...Object.keys(where)]) out[E[b].t] ??= b;
    return out;
};
if (V.focus && (U[V.focus] || where[V.focus] || G.nodes[V.focus])) {    // ?focus= wins; the address then keeps it as the #hash, as a click would
    const q = new URLSearchParams(location.search);
    q.delete('focus');
    history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '') + '#' + V.focus);
}
else if (!location.hash.slice(1)) {
    let kept = ''; try { kept = sessionStorage.getItem(FOCUS) || ''; } catch {}
    if (kept && (U[kept] || where[kept] || G.nodes[kept])) history.replaceState(null, '', location.pathname + location.search + '#' + kept);
}
addEventListener('hashchange', route);
regroup();
if (wanted === 'links' && groups.length || wanted !== 'bodies' && !roots.length && GE.length) view = 'links';
if (!roots.length && !GE.length) { stage.innerHTML = ''; return; }
vbtn('links').disabled = !GE.length;
vsel.value = view;
tree = roots[0] ?? null; if (tree) open.add(tree);
gtree = groups.length ? 0 : null;
options();
route();
})();
