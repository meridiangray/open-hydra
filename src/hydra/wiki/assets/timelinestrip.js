/* timelinestrip.js — the strip of small cards above (or below) the Timeline: what the timeline's window holds, as the
   Sources page's rich cards, smaller. Events first (their date, icon and title), then organisations (logo or kind icon),
   people (portrait circle) and places (a name and a tiny static locator drawn from the entry's coordinates, no tiles).
   timelineview.js hands over its drawing (stage.strip); timelineview.py says each entry's kind and place (D.strip).
   The window is the timeline's own and it follows when that pans or zooms (debounced). A card selects its item in the
   timeline and opens it in the rail's Selected. The strip is Band (the same cards inside the timeline, below), Top, Bottom or Off (the toolbar's #tl-pos), kept per
   reader in the browser. */
(() => {
const stage = document.getElementById('tl-stage'), bar = document.getElementById('tl-strip'), col = document.getElementById('tl-col');
const api = stage && stage.strip;
if (!api || !bar || !col) return;
const {D, N, tl, items, groups, shown, face, typeIcon, lookOf, when, topLike, pack, rank} = api;
const S = D.strip || {kind: {}, at: {}};
const wrap = col.closest('.vwrap'), KEY = 'hydra-timeline-strip', POS = ['band', 'top', 'bottom', 'off'];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const CAP = {event: 40, org: 16, person: 16, place: 12};
const ic = s => typeIcon(s).replace('class="tl-ic"', 'class="ts-ic"');

/* what the window holds: the events by date, each entity by how many of the window's items name it */
function held() {
    const w = tl.getWindow(), a = +w.start, z = +w.end;
    const seen = new Set(), items = [];
    for (const i of shown()) {
        const k = [i.b, i.k, i.o || '', i.s, i.e].join('|');
        if (seen.has(k)) continue;
        seen.add(k);
        if (+new Date(i.s) <= z && +new Date(i.e) >= a) items.push(i);
    }
    const events = items.filter(i => i.g === 'events' && topLike(i)).sort((x, y) => x.s.localeCompare(y.s) || x.t.localeCompare(y.t));
    const count = {}, first = {};
    const add = (b, i) => {
        if (!b || !N[b] || !S.kind[b] || S.kind[b] === 'event') return;
        const key = i.id + '|' + b;
        if (count[key]) return;
        count[key] = 1;
        count[b] = (count[b] || 0) + 1;
        first[b] ??= i.id;
        const p = S.at[b]?.p;
        if (p && p !== b && N[p]) { const pk = i.id + '|' + p; if (!count[pk]) { count[pk] = 1; count[p] = (count[p] || 0) + 1; first[p] ??= i.id; } }
    };
    for (const i of items) {
        const evt = i.g === 'events' && topLike(i);
        if (!evt) add(i.b, i);
        add(i.o, i); add(i.lead, i);
        const p = S.at[i.b]?.p;
        if (evt && p && N[p]) add(p, i);
    }
    const by = kind => Object.keys(count).filter(b => S.kind[b] === kind && N[b])
        .sort((x, y) => count[y] - count[x] || N[x].t.localeCompare(N[y].t)).slice(0, CAP[kind]);
    return {events: events.slice(0, CAP.event), org: by('org'), person: by('person'), place: by('place'), first};
}

/* a place's locator: a plate of the world (equirectangular) with its graticule and one dot; nothing is fetched */
const locator = ([lon, lat]) => {
    const x = (lon + 180) / 360 * 72, y = (90 - lat) / 180 * 36, r = 36;
    const g = [-120, -60, 0, 60, 120].map(v => `M${(v + 180) / 360 * 72} 0V${r}`).join('') + [-60, -30, 0, 30, 60].map(v => `M0 ${(90 - v) / 180 * 36}H72`).join('');
    return `<svg class="ts-loc" viewBox="0 0 72 36" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><path class="g" d="${g}"/>` +
           `<circle class="ring" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5.5"/><circle class="dot" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.4"/></svg>`;
};

const gemOf = b => S.r?.[b] ? `<span class="ts-gem">${S.r[b]}</span>` : '';
const initials = t => t.split(/\s+/).filter(w => /^[A-Z]/.test(w)).slice(0, 2).map(w => w[0]).join('') || t[0] || '?';
const pic = b =>N[b].img ? `<img src="${esc(N[b].img)}" alt="" loading="lazy" draggable="false">` : ic(N[b].s);
const card = {
    /* an event: its date and the gem of its rarity; where it cites a quote, the portrait of who it is about, a line to the quote
       (italic, clipped, whole in the hover) and the name; else the title alone */
    event: i => {
        const look = lookOf(i), icon = look.svg ? look.svg.replace(/^\s*<svg/, '<svg class="ts-ic"') : ic(N[i.b]?.s);
        const q = S.q?.[i.b], who = [i.lead, i.o].find(b => b && N[b]);
        const top = `<span class="ts-top">${icon}<time>${esc(when(i))}</time></span>${gemOf(i.b)}`;
        if (!q) return `<button type="button" role="listitem" class="ts-card ts-ev" data-i="${i.id}">${top}<span class="ts-name">${esc(i.t)}</span></button>`;
        const name = who ? N[who].t : i.t;
        const face = !who ? icon : N[who].img ? pic(who) : S.kind[who] === 'person' ? `<i class="ts-ini">${esc(initials(N[who].t))}</i>` : pic(who);
        return `<button type="button" role="listitem" class="ts-card ts-ev ts-rich" data-i="${i.id}" title="${esc(i.t + ' — ' + q)}">${top}` +
               `<span class="ts-qrow"><span class="ts-pic">${face}</span><i class="ts-line" aria-hidden="true"></i><q class="ts-quote">${esc(q)}</q></span>` +
               `<span class="ts-name">${esc(name)}</span></button>`;
    },
    org: b => `<button type="button" role="listitem" class="ts-card ts-org" data-b="${esc(b)}"><span class="ts-pic ts-tile">${pic(b)}</span><span class="ts-name">${esc(N[b].t)}</span>${gemOf(b)}</button>`,
    person: b => `<button type="button" role="listitem" class="ts-card ts-person" data-b="${esc(b)}"><span class="ts-pic">${pic(b)}</span><span class="ts-name">${esc(N[b].t)}</span>${gemOf(b)}</button>`,
    place: b => {
        const at = S.at[b];
        return `<button type="button" role="listitem" class="ts-card ts-place" data-b="${esc(b)}">${at ? locator(at.ll) : `<span class="ts-loc ts-none">${ic(N[b].s)}</span>`}` +
               `<span class="ts-name">${esc(N[b].t)}</span>${at?.c && at.c !== N[b].t ? `<span class="ts-sub">${esc(at.c)}</span>` : ''}${gemOf(b)}</button>`;
    },
};
let first = {}, lit = null;
function render() {
    if (col.dataset.strip === 'off' || col.dataset.strip === 'band') return;
    const h = held();
    first = h.first;
    const parts = [];
    for (const kind of ['event', 'org', 'person', 'place']) {
        const list = kind === 'event' ? h.events : h[kind];
        if (!list.length) continue;
        if (parts.length) parts.push('<i class="ts-sep" aria-hidden="true"></i>');
        for (const x of list) parts.push(card[kind](x));
    }
    const left = bar.scrollLeft;
    bar.innerHTML = parts.join('');
    bar.scrollLeft = left;
    if (lit) for (const c of bar.querySelectorAll('.ts-card')) if ((c.dataset.i ?? c.dataset.b) === lit) c.classList.add('on');
}

function open(c, host) {
    lit = c.dataset.i ?? c.dataset.b;
    for (const x of host.querySelectorAll('.ts-card.on, .tl-hm.on')) x.classList.remove('on');
    c.classList.add('on');
    if (c.dataset.i != null) api.event(+c.dataset.i); else api.entity(c.dataset.b, first[c.dataset.b]);
}
bar.addEventListener('click', e => {
    if (moved) { moved = false; return; }
    const c = e.target.closest('.ts-card');
    if (c) open(c, bar);
});

/* The Highlights band: the same cards as items inside the timeline, in a pinned group that sorts last, so they sit at
   their dates and pan and zoom with it: a group (`order` 1e6 so it sorts last, under the lanes (owner, B162); never nested with them), `point` items whose `template`
   (set in timelineview.js) draws the card for their `kind`, and the group label's minimum height as the band's height.
   `kind` is what a card switches on: event, org, person, place; mark and tick (a card collapsed); dot (the band folded).
   B158: no card ever sits on another. The rows are dealt here, never by vis-timeline's stacking (which ignored them and set
   cards on one another): each lane's cards (events: two rows, entities: one) are packed (stage.strip.pack) in priority
   order (S.rank: rarity, then facts and ties, then span; then date) at their measured width at this zoom, each keeping its
   row while that stays clear; a card with no room collapses to a mark (its icon) in the band's last row, a mark with no
   room to a tick, and a tick where another stands is not drawn, so zooming in reveals the cards in priority order. The
   rows are fixed offsets in one subgroup (wiki.css hr0..hr3), so a card never moves when a row above it empties; the
   packing follows the zoom as it moves. A card starts just left of its date, shifted inward at the chart's
   edges (xOf); keep() draws each where layout() packed it. */
const BAND = {event: 60, entity: 30}, ROWS = {e: 2, p: 1}, MARKS = ROWS.e + ROWS.p, GAP = 8;
const BKEY = 'hydra-timeline-band', byI = Object.fromEntries(D.items.map(i => [i.id, i]));
const base = {group: 'hl', type: 'point', selectable: false, subgroup: 'c'};
let shut = (() => { try { return localStorage.getItem(BKEY) === 'shut'; } catch { return false; } })(), made = new Map(), cand = [];
const was = {e: {}, p: {}};
/* `z` holds no item: a subgroup that stacks makes vis-timeline keep to the rows given (its inner-stack path) instead of stacking the group itself */
groups.add({id: 'hl', order: 1e6, content: '', className: 'tl-hl', visible: false, subgroupStack: {c: false, z: true}});
const evIcon = x => { const look = lookOf(x); return look.svg ? look.svg.replace(/^\s*<svg/, '<svg class="ts-ic"') : ic(N[x.b]?.s); };
const markOf = (i, tick) => {
    const x = i.lane === 'e' ? byI[i.ref] : null, who = x && [x.lead, x.o].find(b => b && N[b]?.img), t = esc(x ? x.t : N[i.ref].t);
    return `<button type="button" class="tl-hm${tick ? ' tk' : ''}" ${x ? `data-i="${x.id}"` : `data-b="${esc(i.ref)}"`} title="${t}" aria-label="${t}">` +
           `${tick ? '' : who ? pic(who) : x ? evIcon(x) : pic(i.ref)}</button>`;
};
const kindHtml = {
    dot: i => `<i class="tl-hl-dot" data-i="${i.ref}" title="${esc(byI[i.ref]?.t)}"></i>`,
    mark: i => markOf(i, false), tick: i => markOf(i, true),
    event: i => card.event(byI[i.ref]),
    org: i => card.org(i.ref), person: i => card.person(i.ref), place: i => card.place(i.ref),
};
stage.band = {html: i => (kindHtml[i.kind] || (() => ''))(i).replace(/^<(button|i)/, `<$1 data-t="${+new Date(i.start)}"`)};
const centre = () => stage.querySelector('.vis-panel.vis-center');
const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
const isCard = kind => !['mark', 'tick', 'dot'].includes(kind);
/* where a card is drawn, in px from the chart's left edge: a card starts just left of its date, a mark is centred on it; one
   that would cross the left or right edge is shifted inward to stay whole */
const xOf = (t, w, card, ws, px, W) => {
    const at = (t - ws) * px + (card ? -.45 * rem() : -w / 2);
    return at > -w && at < W ? Math.min(Math.max(at, 4), W - w - 4) : at;
};
/* each card's width in each form, measured once in the band's own styles (again when the root font size changes) */
let wide = {}, wideR = 0;
function sizes(list) {
    const R = rem();
    if (R !== wideR) { wide = {}; wideR = R; }
    const need = [];
    for (const c of list) for (const k of [c.kind, 'mark', 'tick', 'dot']) if (wide[c.id + '|' + k] == null) need.push([c, k]);
    if (!need.length) return;
    const host = stage.querySelector('.vis-foreground .vis-group.tl-hl') || stage.querySelector('.vis-foreground') || stage;
    const box = document.createElement('div');
    box.className = 'tl-measure';
    box.innerHTML = need.map(([c, k]) => `<div class="vis-item vis-point tl-hc"><div class="vis-item-content">${stage.band.html({...c, kind: k})}</div></div>`).join('');
    host.append(box);
    need.forEach(([c, k], n) => { const el = box.children[n].querySelector('[data-t]'); wide[c.id + '|' + k] = el ? el.offsetWidth : 0; });
    box.remove();
}
/* pack the candidates at the current zoom, then change only what changed: an unchanged card keeps its element, so nothing flickers */
function layout() {
    const el = centre();
    if (!el) return;
    const W = el.clientWidth, w = tl.getWindow(), ws = +w.start, px = W / (+w.end - ws);
    sizes(cand);
    const want = new Map(), put = (c, kind, row) => want.set(c.id, {...c, kind, className: `tl-hc hr${row}${kind === 'dot' ? ' tl-hd' : ''}`});
    const at = (c, kind) => { const cw = wide[c.id + '|' + kind]; return {id: c.id, x: xOf(+new Date(c.start), cw, isCard(kind), ws, px, W), w: cw, c}; };
    if (shut) {
        const dots = cand.filter(c => c.lane === 'e').map(c => at(c, 'dot')), r = pack(dots, 1, {}, 3);
        for (const d of dots) if (r[d.id] >= 0) put(d.c, 'dot', 0);
    } else {
        const left = [];
        for (const l of ['e', 'p']) {
            const list = cand.filter(c => c.lane === l).map(c => at(c, c.kind)), r = pack(list, ROWS[l], was[l], GAP);
            for (const x of list) {
                if (r[x.id] >= 0) { was[l][x.id] = r[x.id]; put(x.c, x.c.kind, (l === 'p' ? ROWS.e : 0) + r[x.id]); }
                else { delete was[l][x.id]; left.push(x.c); }
            }
        }
        left.sort((a, b) => a.pri - b.pri || a.start.localeCompare(b.start));
        const taken = [[]], marks = left.map(c => at(c, 'mark')), m = pack(marks, 1, {}, 3, taken);
        const ticks = marks.filter(x => m[x.id] < 0).map(x => at(x.c, 'tick')), t = pack(ticks, 1, {}, 2, taken);
        for (const x of marks) if (m[x.id] >= 0) put(x.c, 'mark', MARKS);
        for (const x of ticks) if (t[x.id] >= 0) put(x.c, 'tick', MARKS);
    }
    const gone = [...made.keys()].filter(id => !want.has(id)), add = [], up = [];
    for (const [id, x] of want) {
        const o = made.get(id);
        if (!o || !items.get(id)) add.push(x); else if          /* not there: new, or cleared by a redraw of the lanes (draw) */ (o.kind !== x.kind || o.className !== x.className) up.push(x);
    }
    if (gone.length) items.remove(gone);
    if (up.length) items.update(up);
    if (add.length) items.add(add);
    made = want;
}
function band() {
    const seen = new Set(), evs = [];
    for (const i of shown()) {
        const k = [i.b, i.k, i.o || '', i.s, i.e].join('|');
        if (i.g !== 'events' || !topLike(i) || seen.has(k)) continue;
        seen.add(k);
        evs.push(i);
    }
    evs.sort((x, y) => rank(x.b) - rank(y.b) || x.s.localeCompare(y.s) || x.t.localeCompare(y.t));
    evs.splice(BAND.event);
    const who = new Map();                                  /* each entity the events name, at the first event that names it */
    for (const i of [...evs].sort((x, y) => x.s.localeCompare(y.s))) for (const b of [i.lead, i.o, S.at[i.b]?.p]) {
        if (b && N[b] && S.kind[b] && S.kind[b] !== 'event' && !who.has(b)) who.set(b, i);
    }
    const ents = [...who].sort((x, y) => rank(x[0]) - rank(y[0])).slice(0, BAND.entity);
    cand = evs.map(i => ({...base, id: 'hl:e' + i.id, lane: 'e', start: i.s, kind: 'event', ref: i.id, pri: rank(i.b)}));
    for (const [b, i] of ents) {
        first[b] = i.id;
        cand.push({...base, id: 'hl:p' + b, lane: 'p', start: i.s, kind: S.kind[b], ref: b, pri: rank(b)});
    }
    stage.dataset.hl = shut ? 'shut' : 'open';
    groups.update({id: 'hl', visible: evs.length > 0, content: `<span class="tl-hl-lab"><button type="button" class="tl-hl-tg" aria-expanded="${!shut}" title="Highlights" aria-label="Highlights"></button></span>`});
    layout();
}
/* packed in the zoom's own event, before vis-timeline redraws, so no frame draws the new scale with the old rows */
const relayout = () => { if (stage.dataset.hl) layout(); };
tl.on('rangechange', relayout);
tl.on('rangechanged', relayout);
/* each card where layout() packed it: from where vis-timeline put it (its item's box and the card's offset in it, so a fade or a
   scale under way does not skew it) to xOf */
function keep() {
    const c = centre();
    if (!c) return;
    const r = c.getBoundingClientRect(), line = stage.querySelector('.vis-custom-time'), hl = stage.querySelector('.vis-foreground .vis-group.tl-hl');
    if (line) {                                             /* the pin lines skip the band's box */
        const L = line.getBoundingClientRect(), B = hl && stage.dataset.hl ? hl.getBoundingClientRect() : null;
        stage.style.setProperty('--hla', B ? B.top - L.top + 'px' : '0px');
        stage.style.setProperty('--hlb', B ? B.bottom - L.top + 'px' : '0px');
    }
    const els = [...stage.querySelectorAll('.tl-hc [data-t]')], W = c.clientWidth, w = tl.getWindow(), ws = +w.start, px = W / (+w.end - ws), x0 = r.left + c.clientLeft;
    const at = els.map(k => [k.closest('.vis-item').getBoundingClientRect().left + k.offsetLeft, k.offsetWidth]);
    els.forEach((k, n) => {
        const [left, width] = at[n], d = x0 + xOf(+k.dataset.t, width, k.classList.contains('ts-card'), ws, px, W) - left;
        k.style.transform = Math.abs(d) > .5 ? `translateX(${d}px)` : '';
    });
}
tl.on('changed', keep);
tl.on('rangechanged', () => setTimeout(keep, 60));
function unband() { items.remove([...made.keys()]); made = new Map(); cand = []; groups.update({id: 'hl', visible: false}); delete stage.dataset.hl; }
stage.addEventListener('click', e => {
    if (e.target.closest('.tl-hl-tg')) {
        shut = !shut;
        try { localStorage.setItem(BKEY, shut ? 'shut' : 'open'); } catch {}
        band();
        setTimeout(() => tl.redraw(), 30);
        return;
    }
    const c = e.target.closest('.tl-hc .ts-card, .tl-hc .tl-hm'), d = e.target.closest('.tl-hd .tl-hl-dot');
    if (pan > 4) return;
    if (c) open(c, stage);
    else if (d) api.event(+d.dataset.i);
});
let pan = 0, from = 0;
stage.addEventListener('pointerdown', e => { from = e.clientX; pan = 0; });
stage.addEventListener('pointermove', e => { if (e.buttons) pan = Math.max(pan, Math.abs(e.clientX - from)); });
/* the strip scrolls sideways with no scrollbar: the wheel and a drag move it */
bar.addEventListener('wheel', e => {
    if (bar.scrollWidth <= bar.clientWidth) return;
    e.preventDefault();
    bar.scrollLeft += Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
}, {passive: false});
let moved = false, drag = null;
bar.addEventListener('pointerdown', e => { if (e.button === 0) { drag = {x: e.clientX, left: bar.scrollLeft}; moved = false; } });
addEventListener('pointermove', e => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    if (Math.abs(dx) > 4) { moved = true; bar.classList.add('drag'); }
    if (moved) bar.scrollLeft = drag.left - dx;
});
addEventListener('pointerup', () => { drag = null; bar.classList.remove('drag'); setTimeout(() => { moved = false; }, 0); });

let wait;
const later = () => { clearTimeout(wait); wait = setTimeout(render, 150); };
tl.on('rangechange', later);
tl.on('rangechanged', later);
stage.addEventListener('tl-drawn', () => { clearTimeout(wait); wait = setTimeout(() => col.dataset.strip === 'band' ? band() : render(), 150); });

/* Band, Top, Bottom or Off: one button cycles; kept per reader */
const btn = document.getElementById('tl-pos');
const kept = () => { try { const v = localStorage.getItem(KEY); return POS.includes(v) ? v : 'band'; } catch { return 'band'; } };
function place(pos, save) {
    col.dataset.strip = pos;
    if (wrap) wrap.dataset.strip = pos;
    if (btn) {
        btn.dataset.pos = pos;
        const t = {band: 'Highlights in the timeline', top: 'Strip on top', bottom: 'Strip at the bottom', off: 'Strip off'}[pos];
        btn.title = t; btn.setAttribute('aria-label', t);
    }
    if (save) try { localStorage.setItem(KEY, pos); } catch {}
    pos === 'band' ? band() : unband();
    if (pos !== 'off') render();
    setTimeout(() => { tl.redraw(); }, 30);
}
if (btn) btn.onclick = () => place(POS[(POS.indexOf(col.dataset.strip) + 1) % POS.length], true);
place(kept(), false);
setTimeout(render, 80);         /* the opening window is set once the chart has its size */
})();
