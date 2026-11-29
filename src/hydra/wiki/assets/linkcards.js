/* linkcards.js — the Links card and its layered layout, shared by the Org Chart's Links view (org.js) and the Graph
   (graph.js): one card, one layout. window.HydraLinkCards = {card, dag, edgeOf, polyline}.

   card(b, n, o)   a card as a Mermaid box reads: its kind small over its name, its role in italics under, the facts
                   bubble on its corner. n = {s, k, sub, fx}; o = {t: title, former, hit, picked, href}
   dag(ids, edges, size, lsize)   the record graph in layers, as dagre lays out a Mermaid flowchart (no library):
     1 rank: every line puts its far end a layer or more below its near end, as the Mermaid source reads
       (a loop's closing line is turned round to rank it); an entry with lines only downward sits just
       above the nearest of them
     2 a line through several layers gets a waypoint in each; its label is the waypoint in the gap between
       two layers of cards, sized to the label, so a label never sits on a card or another label
     3 each layer ordered to cross as few lines as it can: barycentre sweeps down and up, the best kept
     4 x: every card and waypoint as near the weighted mean of its neighbours as the order and the widths
       allow (pool-adjacent-violators per layer); waypoints weigh more, so long lines run straight
     edges are {a, b, i, l}: a above b, i the line's key, l its label (lsize[i] its measured box)
   edgeOf(n, p)    where the line from a card's centre toward p leaves the card (dagre's intersectRect)
   polyline(p)     straight runs through the points ({x, y}), rounded only at a bend (owner: a spline through 4+ fanned
                   lines swung into wide arcs) */
(() => {
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function card(b, n, o = {}) {
    const nfx = HydraFacts.count(n.fx);
    return `<div class="occ ocgn g-${n.s === 'Person' ? 'p' : 'org'}${o.former ? ' former' : ''}${o.hit ? ' hit' : ''}${o.picked ? ' picked' : ''}${nfx ? ' hasfx' : ''}" data-id="${esc(b)}">`
        + (nfx ? `<button type=button class=fx-b data-fx="${esc(b)}" aria-expanded=false title="Facts" aria-label="Facts">${HydraFacts.svg('facts')}${nfx}</button>` : '')
        + `<span class=ocgk>${esc(n.k)}</span><a class=ocgt href="${esc(o.href)}" data-b="${esc(b)}">${esc(o.t)}</a>`
        + (n.sub ? `<i class=ocgs>${esc(n.sub)}</i>` : '') + '</div>';
}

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

function edgeOf(n, p) {
    const dx = p.x - n.x, dy = p.y - n.y;
    let w = n.w / 2, h = n.h / 2;
    if (!dx && !dy) return {x: n.x, y: n.y + h};
    if (Math.abs(dy) * w > Math.abs(dx) * h) { if (dy < 0) h = -h; return {x: n.x + h * dx / dy, y: n.y + h}; }
    if (dx < 0) w = -w;
    return {x: n.x + w, y: n.y + w * dy / dx};
}

const R = 8;                                          // a bend is rounded by at most R; a run that hardly turns keeps no curve
function polyline(p) {
    const f = v => +v.toFixed(1);
    p = p.filter((q, i) => !i || Math.hypot(q.x - p[i - 1].x, q.y - p[i - 1].y) > .5);
    if (!p.length) return '';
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

window.HydraLinkCards = {card, dag, edgeOf, polyline};
})();
