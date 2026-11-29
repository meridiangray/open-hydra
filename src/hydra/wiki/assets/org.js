/* org.js — the org chart (wiki/org.py builds the data). After medusa's rank canvas: cards on a pannable,
   zoomable world, wheel zooms to the cursor, drag pans, Fit (or a double click) refits. Here a card is a
   body with its posts and their holders, top down along the read's placement; a parent's childless
   children stack in columns so a ministry list stays readable. #<body> opens the tree that holds it.
   View: Links draws the record graph instead (`hydra-ctl tree --format mermaid`, as data), laid out in
   layers the way Mermaid's dagre lays it out (`dag`, linkcards.js): every line, labelled, on the same pannable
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
const colour = t => (G.colours || {})[t] || HydraPalette.slot((G.order || []).indexOf(t));  // as the Radial colours a link type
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

const {dag, edgeOf, polyline} = HydraLinkCards;      // the Links card and its layout (linkcards.js, shared with the Graph)
const gcard = b => HydraLinkCards.card(b, GN[b], {t: E[b].t, former: E[b].former, hit: b === hit, picked: b === picked, href: page(b)});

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
