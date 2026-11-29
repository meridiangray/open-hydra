/* viewside.js — THE right rail: one component for every page with a side panel (the charts, Review, Labels, Rolodex,
   Collections, Sources), so every page filters, finds and shows a selection the same way (wiki/viewside.py writes its markup
   and its data, #vside-data). Its tabs:
     (page)    the page's own pane, first, while the page has something picked (Collections' collection, Sources' outlet):
               side.page(label, draw)
     Features  the entries drawn on the Atlas, with their place: a list or cards; a click selects one
     Filter    a domain preset (types, links and archetypes set in one click); entry types switched off; archetypes, collections and groups kept
               (none picked: all); link kinds and link types switched off; then what the view adds (`extra`).
               Kept for the session, per page
     Tools     the geo tools (geotools.js), for a page that has a map: `tools: {map, ml, vendor, icons}`; Esc drops the sketch, then the tool
     Selected  the entry last clicked (`card`), until it is closed
   Under Filter, Selected and the page's pane, the entity list (Entities | Favorites) with the one Find: the view's entities by
   name and aliases (accents ignored) whatever the Filter keeps, then, under a rule, the archive's other entities (/act/find).
   HydraSide(opts) -> {shows(id), linkOn(type, spans), held(spans), redraw(), card(c), select(...elements), clear(), reset(), tab(name), page(label, draw), list(), find()}
     el       the <aside class=vside>          key      the sessionStorage key the filter is kept under
     nodes    {id: {s: schema, k: kind label, c: [collection i], g: [group i]}}
     links    the link type of every link (Employment, Family...), one per link, for the counts
     sets     {collection: [name], group: [name]}             conf   {hide: [types], hide_links: [types]}
     colour   a link type's colour                             extra  () => elements under the filter
     title    an entry's name                                  features  () => the Features rows (default: the data's; false: no Features tab)
     onfeature (f, {list}) a Features row or a list row was clicked   onchange the view redraws; onreset it resets its own
     list     (b, shows) => the entity is in the list (default: shows(b), the Filter keeps it)
     pick     (b) => select b in the view (a relation row's plain click); false: follow the link   note  (b) => the row's second line (default: its type)
   aspects   the Atlas's: {edit, icon: {role: icon}, label: {role: text}, flag: {cc: html}, onchip(b, role, fill), onstar(b, role, fill),
             onadd(b)}: an entry's places drawn as chips (an entry's `asp`: [{r: role, fill: [{lt, p, cc, d, loc}]}]) in Features and Selected
   card(c, {stay}): c.full: the caller's extra holds the whole infobox, so the first rows are not fetched as facts. c.moves [{icon, label, onclick}] are labelled chips under the places; stay keeps the current tab (Features) instead of opening Selected. c = {b, t, k, s, img, sub: [line], acts: [{icon, label, href | onclick}], groups: [{label, colour,
     rows: [{b, t, s, href, onclick, off, note}]}], extra: [element]}: the Selected tab, drawn the same in every view */
/* HydraFacts — the fact list (wiki/facts.py): the Selected card's Facts and the Org Chart's bubble popover draw the same rows.
   groups: [{k: kind, rows: [{h, v, o: [{b, t}], dir, via: [post], d, pg, q}]}]. A row: icon, the label (the record's own name, verb
   first), an arrow, the other ends, the page; the quote on hover (title) and kept open by a click; Esc shuts the quotes. */
window.HydraFacts = (() => {
    const P = {
        Claims: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
        Acts: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
        Orders: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
        Clearances: '<rect x=4 y=11 width=16 height=10 rx=2 /><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
        Applications: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 15l2 2 4-4"/>',
        Probes: '<circle cx=11 cy=11 r=7 /><path d="m21 21-4.3-4.3"/>',
        facts: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 8h8M8 12h5"/>',
        post: '<rect x=4 y=3 width=16 height=18 rx=2 /><circle cx=12 cy=10 r=2.5 /><path d="M8 17a4 4 0 0 1 8 0"/>',
    };
    const COLOUR = {Claims: 'var(--red)', Acts: 'var(--accent)', Orders: 'var(--link)', Clearances: 'var(--accent2)', Applications: 'var(--muted)', Probes: 'var(--link)'};
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const svg = (k, w = 12) => `<svg viewBox="0 0 24 24" width=${w} height=${w} fill=none stroke=currentColor stroke-width=2 stroke-linecap=round stroke-linejoin=round aria-hidden=true>${P[k] || P.Acts}</svg>`;
    const count = groups => (groups || []).reduce((n, g) => n + g.rows.length, 0);
    function row(f, k, href) {
        const when = [f.d, f.pg].filter(Boolean).join(' · '), tip = [f.q, when].filter(Boolean).join(' (') + (f.q && when ? ')' : '');
        const ends = f.o.map(o => `<a href="${esc(href(o.b))}" data-b="${esc(o.b)}">${esc(o.t)}</a>`).join(', ');
        return `<div class=fx-row role=button tabindex=0 style="--c:${COLOUR[k]}" title="${esc(tip)}">`
             + `<span class=fx-ic>${svg(k)}</span><span class=fx-v>${esc(f.v)}</span>`
             + `<span class=fx-o>${f.dir ? esc(f.dir) + ' ' : ''}${ends}</span>`
             + (f.via?.length ? `<span class=fx-via title="${esc(f.via.join(', '))}">${svg('post', 11)}</span>` : '')
             + (f.d || f.pg ? `<span class=fx-p>${esc([f.d, f.pg].filter(Boolean).join(' · '))}</span>` : '') + '</div>'
             + (f.q ? `<div class=fx-q style="--c:${COLOUR[k]}">${esc(f.q)}${f.d || f.pg ? `<cite>${esc([f.d, f.pg].filter(Boolean).join(' · '))}</cite>` : ''}</div>` : '');
    }
    /* the list as one element; `href(b)` is where an entry's page is */
    function list(groups, href) {
        const el = document.createElement('div');
        el.className = 'fx-list';
        el.innerHTML = groups.map(g => `<h5 style="--c:${COLOUR[g.k]}"><span class=ico>${svg(g.k, 11)}</span>${esc(g.k)}</h5>` + g.rows.map(f => row(f, g.k, href)).join('')).join('');
        el.addEventListener('click', e => {
            const r = e.target.closest('.fx-row');
            if (!r || e.target.closest('a')) return;
            e.stopPropagation();
            r.classList.toggle('open');
        });
        el.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('fx-row')) { e.preventDefault(); e.target.click(); } });
        return el;
    }
    addEventListener('keydown', e => { if (e.key === 'Escape') document.querySelectorAll('.fx-row.open').forEach(r => r.classList.remove('open')); });
    return {list, count, svg};
})();

window.HydraSide = opts => {
    const {el: root, key, nodes: N, sets, conf: C} = opts;
    const X = (() => { try { return JSON.parse(document.getElementById('vside-data').textContent); } catch { return {}; } })();
    X.icons ??= {}; X.schema ??= {}; X.domains ??= []; X.arch ??= {defs: {}, fit: {}};
    X.on ??= {}; X.go ??= {}; X.linkKinds ??= {}; X.linkKindNames ??= {};
    const q = s => root.querySelector(s);
    const mk = (tag, attrs = {}, ...kids) => {
        const x = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
        x.append(...kids.filter(k => k != null));
        return x;
    };
    /* an icon by name, inline so it takes the text's colour; a type without one gets the placeholder */
    const icon = (t, cls = 'ico') => {
        const svg = X.icons[t] || X.icons['circle-dashed'];
        if (!svg) return mk('span', {class: cls});
        const s = mk('span', {class: cls, 'aria-hidden': 'true'});
        s.innerHTML = svg;
        return s;
    };
    const typeIcon = s => icon(X.schema[s] || 'circle-dashed');
    /* Tools: a page that has a map turns on the geo tools tab (geotools.js) with `tools: {map, ml, vendor, icons}` */
    let tools = null;
    if (opts.tools) {
        const tb = mk('button', {type: 'button', role: 'tab', 'data-tab': 'tools', 'aria-selected': 'false'}, 'Tools');
        const tp = mk('div', {class: 'vs-pane vs-tools', 'data-pane': 'tools', role: 'tabpanel', hidden: ''});
        q('.vs-tabs [data-tab=sel]').before(tb);
        q('.vs-pane[data-pane=sel]').before(tp);
        tools = window.HydraTools?.mount({pane: tp, ...opts.tools});
    }

    /* the filter: types and links switched off; archetypes, collections and groups kept (none kept: all); a name */
    const fresh = () => ({types: [...new Set(Object.values(N).filter(n => C.hide.includes(n.s) || C.hide.includes(n.k)).map(n => n.s))],
                          links: [...C.hide_links], c: [], g: [], a: [], p: '', f: {}, y: {from: null, to: null}});
    let F;
    try { F = {...fresh(), ...JSON.parse(sessionStorage.getItem(key) || '{}')}; } catch { F = fresh(); }
    const S = {types: new Set(F.types), links: new Set(F.links), c: new Set(F.c), g: new Set(F.g), a: new Set(F.a), p: F.p || '',
               f: Object.fromEntries(Object.entries(F.f || {}).map(([k, v]) => [k, new Set(v)])), y: {from: F.y?.from ?? null, to: F.y?.to ?? null}};
    const save = () => {
        try { sessionStorage.setItem(key, JSON.stringify({types: [...S.types], links: [...S.links], c: [...S.c], g: [...S.g], a: [...S.a], p: S.p, y: S.y,
                                                          f: Object.fromEntries(Object.entries(S.f).filter(([, v]) => v.size).map(([k, v]) => [k, [...v]]))})); } catch {}
    };
    /* the Domains facets (facets.py): any of a facet's chosen values, and every facet with a choice */
    const FX = X.facets || {list: [], v: {}};
    const faceted = b => Object.entries(S.f).every(([k, set]) => !set.size || (FX.v[b]?.[k] || []).some(v => set.has(v)));
    const fchosen = () => Object.values(S.f).reduce((n, s) => n + s.size, 0);
    const fitOf = b => (X.arch.fit[b] || []).map(x => x[0]);
    const kept = (set, ids) => !set.size || (ids || []).some(i => set.has(i));
    /* the one Find: a name or an alias, case and accents ignored */
    const plain = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase();
    const AL = X.al || {};
    const found = (b, qq) => plain(opts.title?.(b) || N[b]?.t || '').includes(qq) || (AL[b] || N[b]?.a || []).some(a => plain(a).includes(qq));
    /* Years: an entry shows when its span (viewside.py `years`: birth to death, founding to end, first term to last) meets the
       range; an entry with no dates stays */
    const Y = X.years || {};
    const inYears = b => {
        const {from, to} = S.y, sp = Y[b];
        if ((from == null && to == null) || !sp) return true;
        return (to == null || sp[0] == null || sp[0] <= to) && (from == null || sp[1] == null || sp[1] >= from);
    };
    const shows = b => !!N[b] && !S.types.has(N[b].s) && kept(S.c, N[b].c) && kept(S.g, N[b].g) && kept(S.a, fitOf(b)) && faceted(b) && inYears(b);
    /* a stake (a link with spans, radial.py) is drawn while it is held at the end of the Years range, or, with no end
       year set, while it has not ended: begun by that year and not ended by it. A sold stake is not carried past its end */
    const held = sp => !sp || sp.some(([a, b]) => S.y.to == null ? b == null : (a == null || a <= S.y.to) && (b == null || b > S.y.to));
    const linkOn = (t, sp) => !S.links.has(t) && held(sp);

    const KINDS = {}, LINKS = {}, ARCH = {}, LKINDS = {};
    for (const n of Object.values(N)) (KINDS[n.s] ??= {k: n.k, n: 0}).n++;
    for (const b of Object.keys(N)) for (const a of fitOf(b)) ARCH[a] = (ARCH[a] || 0) + 1;
    const COUNT = {c: sets.collection.map(() => 0), g: sets.group.map(() => 0)};
    for (const n of Object.values(N)) { (n.c || []).forEach(i => COUNT.c[i]++); (n.g || []).forEach(i => COUNT.g[i]++); }
    for (const t of opts.links) LINKS[t] = (LINKS[t] || 0) + 1;
    const TYPES = Object.keys(LINKS).sort();
    for (const t of TYPES) ((LKINDS[X.linkKinds[t] || 'other'] ??= {n: 0, t: []}).n += LINKS[t], LKINDS[X.linkKinds[t] || 'other'].t.push(t));
    const opened = new Set();
    const toggle = (set, id) => set.has(id) ? set.delete(id) : set.add(id);
    /* a change of the filter by hand leaves the preset; a preset's own change (and the name) keeps it */
    let keep = false;
    const changed = () => { if (!keep) S.p = ''; keep = false; save(); redraw(); opts.onchange(); };
    /* a preset: switch off the schemas and link types it leaves out, keep its archetypes; picked again, back to all */
    function preset(id) {
        const f = fresh(), d = X.domains.find(x => x.id === id);
        keep = true;
        if (!d || S.p === id) { S.types = new Set(f.types); S.links = new Set(f.links); S.a.clear(); S.p = ''; return; }
        S.types = new Set(d.t ? Object.keys(KINDS).filter(s => !d.t.includes(s)) : []);
        S.links = new Set(d.links ? TYPES.filter(t => !d.links.includes(t)) : []);
        S.a = new Set((d.a || []).filter(a => ARCH[a]));
        S.p = id;
    }
    /* a block of chips: items are [id, label, count, style, icon, mark]; a mark (the rarity gem, html) stands for the label: the label is its hover and aria-label */
    function block(title, items, on, flip, k, pick = false) {
        const many = items.length > 10 && !opened.has(k);
        const shown = many ? items.slice(0, 10) : items;
        return mk('section', {class: 'rp-set' + (pick ? ' pick' : '')}, mk('h3', {}, title),
            mk('div', {class: 'rp-chips'}, ...shown.map(([id, label, n, style, ic, gem]) => {
                const m = gem ? Object.assign(mk('span', {class: 'rp-gem'}), {innerHTML: gem}) : null;
                const b = mk('button', {type: 'button', 'aria-pressed': String(on(id)), style, title: label, ...(m ? {'aria-label': label} : {})}, ic ? icon(ic) : null, m, m ? null : mk('span', {class: 'rp-l'}, label), mk('small', {}, n.toLocaleString()));
                b.onclick = () => { flip(id); changed(); };
                return b;
            }), ...(items.length > 10 ? [Object.assign(mk('button', {type: 'button', class: 'rp-more'},
                many ? `${items.length - 10} more…` : 'fewer'), {onclick: () => { opened.has(k) ? opened.delete(k) : opened.add(k); redraw(); }})] : [])));
    }
    /* a group chip switches all its members: off when any is on, else on */
    const flipAll = (set, members) => { const any = members.some(m => !set.has(m)); members.forEach(m => any ? set.add(m) : set.delete(m)); };
    /* every part of the filter is one card, as on the Domains page: folded until opened or chosen from; its icon, its name,
       what is chosen (or how many there are); its chips inside */
    const FR = fresh();
    const same = (set, list) => set.size === list.length && list.every(x => set.has(x));
    function fac(k, label, ic, group, chosen, count, body) {
        const d = mk('details', {class: 'rp-fac g-' + group, ...(chosen || opened.has('f:' + k) ? {open: ''} : {})});
        const fi = mk('span', {class: 'rp-fi'});
        if (ic.startsWith('<')) fi.innerHTML = ic; else fi.append(icon(ic));
        d.append(mk('summary', {}, fi, mk('span', {}, label), mk('small', {}, chosen || String(count ?? ''))), body);
        d.addEventListener('toggle', () => d.open ? opened.add('f:' + k) : opened.delete('f:' + k));
        return d;
    }
    /* the chart's own filters (its markup's `.vs-own` blocks: data-key, data-label, data-icon), first and open; the elements
       move into their cards once and keep their own handlers */
    const OWN = [...document.querySelectorAll('.vs-own')].map(x => ({el: x, key: 'own:' + x.dataset.key, label: x.dataset.label, icon: x.dataset.icon || 'layers'}));
    OWN.forEach(o => { o.el.hidden = false; opened.add('f:' + o.key); });
    const yspan = Object.values(Y).reduce((m, s) => [Math.min(m[0], s[0] ?? Infinity), Math.max(m[1], s[1] ?? -Infinity)], [Infinity, -Infinity]);
    let years = null;
    function yearsCard() {
        if (!years) {
            const box = (k, label) => {
                const x = mk('input', {type: 'number', inputmode: 'numeric', step: '1', class: 'rp-year', 'aria-label': label,
                                       placeholder: isFinite(yspan[k === 'from' ? 0 : 1]) ? String(yspan[k === 'from' ? 0 : 1]) : ''});
                if (S.y[k] != null) x.value = S.y[k];
                let t;
                x.oninput = () => { clearTimeout(t); t = setTimeout(() => { S.y[k] = x.value === '' ? null : Math.trunc(+x.value); changed(); }, 250); };
                x.addEventListener('wheel', ev => {                 /* the wheel over the box steps the year */
                    if (document.activeElement !== x && !x.matches(':hover')) return;
                    ev.preventDefault();
                    x.value = String((x.value === '' ? +(x.placeholder || 0) : +x.value) + (ev.deltaY < 0 ? 1 : -1));
                    x.oninput();
                }, {passive: false});
                return x;
            };
            years = {from: box('from', 'From year'), to: box('to', 'To year')};
            years.el = mk('div', {class: 'rp-years'}, years.from, mk('i', {}, '–'), years.to);
        }
        years.from.value = S.y.from ?? ''; years.to.value = S.y.to ?? '';
        const chosen = S.y.from != null || S.y.to != null ? `${S.y.from ?? '…'}–${S.y.to ?? '…'}` : '';
        return fac('years', 'Years', 'hourglass', 'time', chosen, isFinite(yspan[0]) ? `${yspan[0]}–${yspan[1]}` : '', years.el);
    }
    function redraw() {
        const parts = OWN.map(o => fac(o.key, o.label, o.icon, 'state', '', '', o.el));
        if (Object.keys(Y).length) parts.push(yearsCard());
        if (X.domains.length) parts.push(fac('dom', 'Domains', 'crown', 'role', X.domains.find(d => d.id === S.p)?.l || '', X.domains.length,
            block('', X.domains.map(d => [d.id, d.l, d.n, null, d.i || null]), id => S.p === id, preset, 'dom', true)));
        const kinds = Object.entries(KINDS).sort((a, b) => b[1].n - a[1].n);
        const off = kinds.filter(([s]) => S.types.has(s)).length;
        parts.push(fac('types', 'Types', 'layout-grid', 'state', !same(S.types, FR.types) && off ? `${off} hidden` : '', kinds.length,
            block('', kinds.map(([s, x]) => [s, x.k, x.n, null, X.schema[s] || 'circle-dashed']), s => !S.types.has(s), s => toggle(S.types, s), 'types')));
        const arch = Object.keys(ARCH).filter(a => X.arch.defs[a]).sort((a, b) => ARCH[b] - ARCH[a]);
        if (arch.length) parts.push(fac('arch', 'Archetypes', 'star', 'role', S.a.size ? `${S.a.size} chosen` : '', arch.length,
            block('', arch.map(a => [a, X.arch.defs[a].l, ARCH[a], X.arch.defs[a].c ? `--k:${X.arch.defs[a].c}` : null, X.arch.defs[a].i || null]),
                  a => S.a.has(a), a => toggle(S.a, a), 'arch', true)));
        const pick = (k, title, ic, group) => {
            const names = sets[k === 'c' ? 'collection' : 'group'];
            /* two sets that read the same (a source document sharing its collection's key) are one chip */
            const by = new Map();
            names.forEach((name, i) => { if (!by.has(name)) by.set(name, []); by.get(name).push(i); });
            const items = [...by].map(([name, ids]) => [ids[0], name,
                Object.values(N).filter(n => (n[k] || []).some(i => ids.includes(i))).length, ids])
                .filter(x => x[2] || x[3].some(i => S[k].has(i))).sort((a, b) => b[2] - a[2]);
            if (items.length < 2) return;                 /* one collection holding them all: nothing to pick */
            const idsOf = id => items.find(x => x[0] === id)[3];
            const n = items.filter(x => x[3].some(j => S[k].has(j))).length;
            parts.push(fac(k, title, ic, group, n ? `${n} chosen` : '', items.length,
                block('', items.map(x => x.slice(0, 3)), i => idsOf(i).some(j => S[k].has(j)),
                      i => { const ids = idsOf(i), any = ids.some(j => S[k].has(j)); ids.forEach(j => any ? S[k].delete(j) : S[k].add(j)); }, k, true)));
        };
        pick('c', 'Collections', 'stack-2', 'evidence');
        pick('g', 'Groups', 'users', 'kin');
        /* the Domains facets: their values, with the view's counts */
        for (const f of FX.list) {
            const n = {};
            for (const b of Object.keys(N)) for (const v of FX.v[b]?.[f.key] || []) n[v] = (n[v] || 0) + 1;
            const at = v => f.order.indexOf(v);                      /* a facet with an order (Rarity: rarest first) keeps it */
            const vals = Object.entries(n).sort((a, b) => f.order ? at(a[0]) - at(b[0]) : f.key === 'decade' ? a[0].localeCompare(b[0], undefined, {numeric: true}) : b[1] - a[1]);
            if (!vals.length) continue;
            const set = (S.f[f.key] ??= new Set());
            parts.push(fac(f.key, f.label, f.svg, f.group, set.size ? `${set.size} chosen` : '', vals.length,
                block('', vals.map(([v, k]) => [v, v, k, f.k?.[v] ? `--k:${f.k[v]}` : null, null, f.m?.[v] || null]), v => set.has(v), v => toggle(set, v), 'fv:' + f.key, true)));
        }
        const lk = Object.keys(LKINDS).sort((a, b) => LKINDS[b].n - LKINDS[a].n);
        const lkOff = lk.filter(k => LKINDS[k].t.every(t => S.links.has(t))).length;
        if (lk.length > 1) parts.push(fac('lk', 'Link kinds', 'git-fork', 'org', lkOff && !same(S.links, FR.links) ? `${lkOff} hidden` : '', lk.length,
            block('', lk.map(k => [k, X.linkKindNames[k] || k, LKINDS[k].n]), k => LKINDS[k].t.some(t => !S.links.has(t)), k => flipAll(S.links, LKINDS[k].t), 'lk')));
        const lOff = TYPES.filter(t => S.links.has(t)).length;
        if (TYPES.length) parts.push(fac('links', 'Links', 'link', 'org', lOff && !same(S.links, FR.links) ? `${lOff} hidden` : '', TYPES.length,
            block('', TYPES.map(t => [t, t, LINKS[t], `--k:${opts.colour(t)}`]), t => !S.links.has(t), t => toggle(S.links, t), 'links')));
        q('[data-pane=filter] .vs-body').replaceChildren(...parts, ...(opts.extra ? opts.extra() : []));
        hits();
        q('[data-tab=filter] small').textContent = S.types.size + S.links.size + S.c.size + S.g.size + S.a.size + fchosen() + (S.y.from != null || S.y.to != null ? 1 : 0) ? '•' : '';
        feats();
    }
    /* the entries the filter keeps, at the bottom of the Filter: a click selects one in the view (opts.onfeature) */
    /* the list's divider: dragged (or arrowed) up and down; its height kept per browser */
    const split = q('.vs-split'), hitsBox = q('.vs-hits');
    /* B105: Selected always keeps at least half the column: the list's height, saved or dragged, is clamped to what is left of it */
    const hitsMax = () => Math.max(80, Math.floor((root.getBoundingClientRect().height - q('.vs-tabs').getBoundingClientRect().height) / 2) - 9);
    let hitsWant = 0;
    const showHits = () => { if (hitsWant && root.getBoundingClientRect().height) hitsBox.style.flexBasis = Math.round(Math.max(80, Math.min(hitsWant, hitsMax()))) + 'px'; };
    const sizeHits = h => {
        hitsWant = Math.round(Math.max(80, Math.min(h, hitsMax())));
        showHits();
        try { hydraPrefs.set('hydra-hits-h', String(hitsWant)); } catch {}
    };
    try { hitsWant = +hydraPrefs.get('hydra-hits-h') || 0; } catch {}
    showHits();
    addEventListener('resize', showHits);
    if (window.ResizeObserver) new ResizeObserver(showHits).observe(root);
    split.addEventListener('pointerdown', ev => {
        if (ev.button) return;
        ev.preventDefault();
        split.setPointerCapture(ev.pointerId);
        split.classList.add('on');
        const move = e => sizeHits(root.getBoundingClientRect().bottom - e.clientY);
        const up = () => { split.classList.remove('on'); split.removeEventListener('pointermove', move); split.removeEventListener('pointerup', up); };
        split.addEventListener('pointermove', move);
        split.addEventListener('pointerup', up);
    });
    split.addEventListener('keydown', ev => {
        if (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown') return;
        ev.preventDefault();
        sizeHits(hitsBox.getBoundingClientRect().height + (ev.key === 'ArrowUp' ? 24 : -24));
    });
    const HITS = 200;
    let hitsAll = false, hitOn = null;
    /* Favorites (wiki/favorites.py): the entities a reader keeps close, in order, kept in the archive (and mirrored in this
       browser for a wiki opened from a file). Entities and Favorites are the two tabs of the list's header */
    let FAV = [], list = 'ents';
    try { FAV = JSON.parse(hydraPrefs.get('hydra-favs') || '[]').filter(b => typeof b === 'string'); list = ['favs', 'colls'].includes(hydraPrefs.get('hydra-list')) ? hydraPrefs.get('hydra-list') : 'ents'; } catch {}
    const favOn = b => FAV.includes(b);
    const subs = [];                                /* a view with a list of its own (Labels) follows the favourites */
    const keepFav = () => { try { hydraPrefs.set('hydra-favs', JSON.stringify(FAV)); } catch {} subs.forEach(f => f()); };
    const took = j => { if (j?.ids) { FAV = j.ids; keepFav(); hits(); markCard(); } };
    const post = body => fetch('/favorites/act', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(body)})
        .then(r => r.ok ? r.json() : null).then(took).catch(() => {});
    function setFav(b, before) {                   /* add (or move) b, before another; the page shows it at once, the server confirms */
        FAV = FAV.filter(x => x !== b);
        FAV.splice(before && FAV.includes(before) ? FAV.indexOf(before) : FAV.length, 0, b);
        keepFav(); hits(); markCard();
        post({op: 'add', id: b, ...(before ? {before} : {})});
    }
    function unFav(b) { FAV = FAV.filter(x => x !== b); keepFav(); hits(); markCard(); post({op: 'remove', id: b}); }
    const toggleFav = b => favOn(b) ? unFav(b) : setFav(b);
    if (location.protocol !== 'file:') fetch('/favorites.json').then(r => r.ok ? r.json() : null).then(took).catch(() => {});
    const MIME = 'text/x-hydra-entity';
    const heads = {ents: mk('button', {type: 'button', class: 'vs-ht'}), favs: mk('button', {type: 'button', class: 'vs-ht'}), colls: mk('button', {type: 'button', class: 'vs-ht'})};
    for (const [k, h] of Object.entries(heads)) h.onclick = () => { list = k; try { hydraPrefs.set('hydra-list', k); } catch {} hits(); };
    heads.favs.addEventListener('dragover', ev => { if (ev.dataTransfer.types.includes(MIME)) { ev.preventDefault(); heads.favs.classList.add('drop'); } });
    heads.favs.addEventListener('dragleave', () => heads.favs.classList.remove('drop'));
    heads.favs.addEventListener('drop', ev => { ev.preventDefault(); heads.favs.classList.remove('drop'); const b = ev.dataTransfer.getData(MIME); if (N[b]) setFav(b); });
    const findBox = q('.vs-find');
    q('.vs-hits-h').replaceChildren(heads.ents, heads.favs, heads.colls, findBox);
    const inList = b => opts.list ? opts.list(b, shows) : shows(b);
    const name = b => opts.title?.(b) || N[b]?.t || b;
    /* the archive's other entities for the Find (/act/find: the strict lookup's search over the listed entries), kept per query */
    let FQ = '', ELSE = [], elseFor = '', elseT;
    const fq = () => plain(findBox.value.trim());
    function elsewhere() {
        clearTimeout(elseT);
        const raw = findBox.value.trim();
        if (raw.length < 2 || location.protocol === 'file:') { ELSE = []; elseFor = ''; return; }
        if (elseFor === raw) return;
        elseT = setTimeout(() => fetch('/act/find?q=' + encodeURIComponent(raw)).then(r => r.ok ? r.json() : []).then(rows => {
            if (findBox.value.trim() !== raw) return;
            elseFor = raw; ELSE = (Array.isArray(rows) ? rows : rows?.hits || []).filter(r => r && r.b && !N[r.b]);
            hits();
        }).catch(() => {}), 160);
    }
    const row = (b, t, s, o = {}) => mk('button', {type: 'button', class: 'frow' + (b === hitOn ? ' on' : '') + (o.off ? ' off' : ''), 'data-h': b,
                                                  draggable: N[b] ? 'true' : null, title: o.off ? 'Filtered out' : null},
                                       typeIcon(s), mk('span', {class: 'fr-t'}, t), o.note ? mk('small', {}, o.note) : null);
    /* rows are never cut: the entity list ends on a whole row (and scrolls by whole rows, see wiki.css); the Selected card ends on the
       row its bottom edge would cut, while it is unscrolled */
    function wholeRows(box) {
        if (!box || !box.isConnected) return;
        box.style.maxHeight = '';
        const r = box.querySelector('.frow'), h = r ? r.getBoundingClientRect().height : 0;
        if (h && box.clientHeight) box.style.maxHeight = Math.floor(box.clientHeight / h) * h + 'px';
    }
    function wholeCard(pane = q('.vs-sel'), rows = '.sc-group h4, .sc-group li, .infobox tr, dt, dd') {
        pane.style.maxHeight = '';
        if (pane.hidden || pane.scrollTop || !pane.clientHeight) return;
        const box = pane.getBoundingClientRect();
        for (const r of pane.querySelectorAll(rows)) {
            const b = r.getBoundingClientRect();
            if (b.top < box.bottom - 1 && b.bottom > box.bottom + 1) {
                const first = r.matches('li') && !r.previousElementSibling ? r.closest('.sc-group')?.querySelector('h4') : null;     // a group's first row takes its heading along
                const top = (first || r).getBoundingClientRect().top - box.top;
                if (top > 80) pane.style.maxHeight = Math.floor(top) + 'px';
                return;
            }
        }
    }
    /* the Collections tab: the view's collections (the Collections page's icon and title), a click keeps only that one in the
       Filter and returns to Entities, as the Filter's Collections chips do; picked again, back to all */
    function collRows() {
        const by = new Map();
        (sets.collection || []).forEach((name, i) => { if (!by.has(name)) by.set(name, []); by.get(name).push(i); });
        return [...by].map(([name, ids]) => ({name, ids, n: Object.values(N).filter(x => (x.c || []).some(i => ids.includes(i))).length}))
            .filter(r => r.n).sort((a, b) => b.n - a.n || a.name.localeCompare(b.name));
    }
    function collList(box, cols) {
        const f = fq();
        box.replaceChildren(...cols.filter(r => !f || plain(r.name).includes(f)).map(r => {
            const on = r.ids.some(i => S.c.has(i));
            const b = mk('button', {type: 'button', class: 'frow' + (on ? ' on' : '')}, icon(X.collIcons?.[r.name] || 'tabler:folder'),
                         mk('span', {class: 'fr-t'}, r.name), mk('small', {}, r.n.toLocaleString()));
            b.onclick = () => { S.c.clear(); if (!on) r.ids.forEach(i => S.c.add(i)); list = 'ents'; try { hydraPrefs.set('hydra-list', list); } catch {} changed(); };
            return b;
        }));
        wholeRows(box);
    }
    function hits() {
        const box = q('.vs-hitlist');
        if (!box) return;
        FQ = fq();
        const kept = Object.keys(N).filter(inList).sort((a, b) => name(a).localeCompare(name(b)));
        const favs = FAV.filter(b => N[b]);
        heads.ents.replaceChildren('Entities', mk('small', {}, kept.length.toLocaleString()));
        heads.favs.replaceChildren(...['Favorites', favs.length ? mk('small', {}, String(favs.length)) : null].filter(x => x));
        const cols = collRows();
        heads.colls.replaceChildren('Collections', cols.length ? mk('small', {}, String(cols.length)) : null);
        heads.colls.hidden = !cols.length;
        if (!cols.length && list === 'colls') list = 'ents';
        for (const [k, h] of Object.entries(heads)) h.setAttribute('aria-selected', String(k === list));
        const inFavs = list === 'favs';
        box.classList.toggle('favs', inFavs);
        if (list === 'colls') { collList(box, cols); return; }
        /* a Find looks past the Filter: every entity of the view it matches, those the Filter leaves out dimmed */
        const shown = FQ ? (inFavs ? favs : Object.keys(N).sort((a, b) => name(a).localeCompare(name(b)))).filter(b => found(b, FQ)) : inFavs ? favs : kept;
        const rows = shown.slice(0, hitsAll || inFavs ? shown.length : HITS).map(b => {
            const r = row(b, name(b), N[b].s, {off: !inList(b), note: opts.note ? opts.note(b) : N[b].k});
            const label = inFavs || favOn(b) ? 'Remove from Favorites' : 'Add to Favorites';
            const star = mk('span', {class: 'fr-fav', role: 'button', tabindex: '0', 'aria-label': label, title: label, 'aria-pressed': String(favOn(b))}, icon(inFavs ? 'x' : 'star'));
            const flip = ev => { ev.stopPropagation(); ev.preventDefault(); inFavs ? unFav(b) : toggleFav(b); };
            star.onclick = flip;
            star.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') flip(ev); };
            r.append(star);
            r.onclick = () => { mark(b); opts.onfeature?.({b, t: name(b), s: N[b].s, k: N[b].k}, {list: true}); };
            r.ondragstart = ev => { ev.dataTransfer.setData(MIME, b); ev.dataTransfer.setData('text/plain', name(b)); ev.dataTransfer.effectAllowed = 'copyMove'; };
            r.ondragend = () => box.querySelectorAll('.drop').forEach(x => x.classList.remove('drop'));
            if (inFavs) {                                       /* a row dropped on a row goes before it */
                r.ondragover = ev => { if (ev.dataTransfer.types.includes(MIME)) { ev.preventDefault(); ev.stopPropagation(); box.querySelectorAll('.drop').forEach(x => x !== r && x.classList.remove('drop')); r.classList.add('drop'); } };
                r.ondrop = ev => { ev.preventDefault(); ev.stopPropagation(); r.classList.remove('drop'); const d = ev.dataTransfer.getData(MIME); if (N[d] && d !== b) setFav(d, b); };
            }
            return r;
        });
        if (shown.length > rows.length) rows.push(Object.assign(mk('button', {type: 'button', class: 'rp-more'}, `${(shown.length - rows.length).toLocaleString()} more…`),
                                                     {onclick: () => { hitsAll = true; hits(); }}));
        /* then the archive's other entities, under a rule */
        const other = FQ && !inFavs ? ELSE.filter(x => !N[x.b]) : [];
        if (other.length) rows.push(mk('hr', {class: 'vs-else'}), ...other.map(x => {
            const r = row(x.b, x.t, x.s, {note: x.k});
            r.onclick = () => { mark(x.b); (opts.onelse || (c => card(c)))({b: x.b, t: x.t, s: x.s, k: x.k, on: x.on || ''}); };
            return r;
        }));
        box.replaceChildren(...rows);
        wholeRows(box);
        const on = box.querySelector('.frow.on');
        if (on) on.scrollIntoView({block: 'nearest'});
    }
    /* the row of the entity in hand, marked in the list */
    function mark(b) {
        hitOn = b || null;
        const box = q('.vs-hitlist');
        box.querySelectorAll('.frow').forEach(x => x.classList.toggle('on', !!hitOn && x.dataset.h === hitOn));
        const on = box.querySelector('.frow.on');
        if (on) on.scrollIntoView({block: 'nearest'});
    }
    let findT;
    findBox.oninput = () => { clearTimeout(findT); findT = setTimeout(() => { hitsAll = false; elsewhere(); hits(); feats(); }, 120); };
    findBox.onkeydown = ev => {
        if (ev.key === 'Escape') { ev.preventDefault(); findBox.value = ''; hits(); feats(); }
        else if (ev.key === 'Enter') { ev.preventDefault(); q('.vs-hitlist .frow')?.click(); }
        else if (ev.key === 'ArrowDown') { ev.preventDefault(); q('.vs-hitlist').focus(); step(1); }
    };
    /* the list's arrows move the entity in hand */
    function step(d) {
        const rs = [...q('.vs-hitlist').querySelectorAll('.frow')];
        if (!rs.length) return;
        const i = rs.findIndex(x => x.classList.contains('on'));
        rs[i < 0 ? 0 : Math.max(0, Math.min(rs.length - 1, i + d))].click();
    }
    q('.vs-hitlist').addEventListener('keydown', ev => {
        if (ev.target !== q('.vs-hitlist') || (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp')) return;
        ev.preventDefault();
        step(ev.key === 'ArrowDown' ? 1 : -1);
        q('.vs-hitlist').focus({preventScroll: true});
    });
    /* the Favorites list itself takes a drop too (an entity from Entities, at the end) */
    q('.vs-hitlist').addEventListener('dragover', ev => { if (list === 'favs' && ev.dataTransfer.types.includes(MIME)) ev.preventDefault(); });
    q('.vs-hitlist').addEventListener('drop', ev => { if (list !== 'favs') return; ev.preventDefault(); const d = ev.dataTransfer.getData(MIME); if (N[d]) setFav(d); });
    /* the Selected card's star follows the list */
    function markCard() {
        const s = q('.vs-sel .sc-fav');
        if (!s) return;
        const on = favOn(s.dataset.b), label = on ? 'Remove from Favorites' : 'Add to Favorites';
        s.setAttribute('aria-pressed', String(on)); s.title = label; s.setAttribute('aria-label', label);
    }
    function reset() {
        const f = fresh();
        S.types = new Set(f.types); S.links = new Set(f.links); S.c.clear(); S.g.clear(); S.a.clear(); S.f = {}; S.p = ''; S.y = {from: null, to: null};
        opts.onreset?.();
        changed();
    }

    /* an entry's places as chips: role icon + the place's short name; the primary one starred; an empty aspect a quiet "+ role" */
    const A = opts.aspects || null;
    const dates = f => f.f || f.to ? ` (${f.f || '…'}–${f.to || ''})` : '';
    const flag = cc => {
        const h = A?.flag?.[cc];
        if (!h) return null;
        const s = mk('span', {class: 'gc-flag'});
        s.innerHTML = h;
        return s;
    };
    const first = (asp, r) => (asp.find(a => a.r === r)?.fill || [])[0];
    /* home flag -> posting flag */
    function route(asp) {
        const h = first(asp, 'home'), p = first(asp, 'posting');
        const fl = [flag(h?.cc), flag(p?.cc)].filter(Boolean);
        if (!fl.length) return null;
        const names = [h?.lt, p?.lt].filter(Boolean).join(' → ');
        return mk('span', {class: 'gc-route', title: names}, ...(fl.length > 1 ? [fl[0], mk('span', {class: 'gc-arrow'}, '→'), fl[1]] : fl));
    }
    function chips(b, asp, o = {}) {
        const wrap = mk('div', {class: 'gchips'});
        const bare = o.list && !asp.some(a => a.fill.length);          /* the list: an entry with no place shows no chips */
        for (const a of asp) {
            if (bare) break;
            const label = A.label[a.r] || a.r, ic = () => icon(A.icon[a.r] || 'map-pin');
            if (!a.fill.length) {
                if (!A.edit || o.list) continue;               /* the list: the filled chips only */
                const x = mk('button', {type: 'button', class: 'gchip empty', 'data-r': a.r, title: `Add the ${label.toLocaleLowerCase()}`}, mk('span', {class: 'gc-plus'}, '+'), label.toLocaleLowerCase());
                x.onclick = ev => { ev.stopPropagation(); A.onchip(b, a.r, null); };
                wrap.append(x);
                continue;
            }
            for (const f of a.fill) {
                const main = mk('button', {type: 'button', class: 'gc-main', title: `${label}: ${f.lt}${dates(f)}`}, ic(), mk('span', {class: 'gc-t'}, f.lt));
                main.onclick = ev => { ev.stopPropagation(); A.onchip(b, a.r, f); };
                const kids = [main];
                if (A.edit && f.loc && !f.self && !f.d) {
                    const st = mk('button', {type: 'button', class: 'gc-star', 'aria-pressed': String(!!f.p), title: f.p ? 'Main place: click to leave it to the default' : 'Make this its main place'}, icon('star'));
                    st.onclick = ev => { ev.stopPropagation(); A.onstar(b, a.r, f); };
                    kids.push(st);
                } else if (f.p) kids.push(mk('span', {class: 'gc-star on', title: 'Main place'}, icon('star')));
                wrap.append(mk('span', {class: 'gchip' + (f.p ? ' primary' : '') + (f.d ? ' derived' : ''), 'data-r': a.r}, ...kids));
            }
        }
        if (A.edit && !o.list) {                           /* the list adds nothing per row: the action button adds a place */
            const add = mk('button', {type: 'button', class: 'gchip add', title: 'Add an aspect'}, mk('span', {class: 'gc-plus'}, '+'), 'aspect');
            add.onclick = ev => { ev.stopPropagation(); A.onadd(b); };
            wrap.append(add);
            if (A.onnew) {                                 /* a Feature: drawn for this entry */
                const nf = mk('button', {type: 'button', class: 'gchip add gc-feature', title: 'Draw a feature for it'}, mk('span', {class: 'gc-plus'}, '+'), 'feature');
                nf.onclick = ev => { ev.stopPropagation(); A.onnew(b); };
                wrap.append(nf);
            }
        }
        return wrap;
    }

    /* Features: the entries drawn on the Atlas, as a list or as cards */
    let as = 'list';
    try { as = hydraPrefs.get('hydra-feat-as') || 'list'; } catch {}
    const featRows = () => (opts.features ? opts.features() : X.features || []).filter(f => !f.b || !N[f.b] || shows(f.b));
    const place = f => [f.r, f.at].filter(Boolean).join(' · ') + (f.n > 1 ? ` +${f.n - 1}` : '');
    const span = f => f.f || f.to ? `${f.f || '…'}–${f.to || ''}` : '';
    function feats() {
        const all = featRows(), ff = plain(q('.vs-find')?.value.trim() || '');
        q('[data-tab=feat]').hidden = opts.features === false || !(opts.features || (X.features || []).length);
        const rows = ff ? all.filter(f => plain(f.t + ' ' + (f.at || '')).includes(ff) || (f.b && N[f.b] && found(f.b, ff))) : all;
        for (const b of q('.vs-feat .seg').children) b.setAttribute('aria-pressed', String(b.dataset.as === as));
        const go = f => () => { opts.onfeature?.(f); };
        const list = q('.vs-feats');
        list.className = 'vs-feats as-' + as;
        list.replaceChildren(...rows.map(f => {
            const ic = typeIcon(f.s);
            if (A && f.asp) {                       /* the Atlas: type icon, name, route; then one chip per aspect */
                const head = mk('button', {type: 'button', class: 'fr-head'}, mk('span', {class: 'fr-ico'}, ic), mk('span', {class: 'fr-t'}, f.t), route(f.asp));
                head.onclick = go(f);
                return mk('div', {class: as === 'cards' ? 'fcard' : 'frow', 'data-b': f.b}, head, chips(f.b, f.asp, {list: true}));
            }
            const b = as === 'cards'
                ? mk('button', {type: 'button', class: 'fcard', title: f.k || ''},            /* icon and name, then where and when */
                     mk('span', {class: 'fc-h'}, mk('span', {class: 'fc-ico'}, ic), mk('span', {class: 'fc-t'}, f.t)),
                     mk('span', {class: 'fc-at'}, [place(f), span(f)].filter(Boolean).join(' · ')))
                : mk('button', {type: 'button', class: 'frow'}, ic, mk('span', {class: 'fr-t'}, f.t), mk('small', {}, place(f)));
            b.onclick = go(f);
            return b;
        }));
    }
    for (const b of q('.vs-feat .seg').children) {
        b.append(icon(b.dataset.as === 'list' ? 'list' : 'layout-grid'));
        b.onclick = () => { as = b.dataset.as; try { hydraPrefs.set('hydra-feat-as', as); } catch {} feats(); };
    }

    /* the tabs, and folding the column away */
    function tab(name) {
        for (const b of root.querySelectorAll('.vs-tabs [data-tab]')) b.setAttribute('aria-selected', String(b.dataset.tab === name));
        for (const p of root.querySelectorAll('.vs-pane')) p.hidden = p.dataset.pane !== name;
        const listed = name === 'filter' || name === 'sel' || name === 'page';     /* the list stays under Filter, Selected and the page's pane */
        q('.vs-hits').hidden = !listed; q('.vs-split').hidden = !listed;
        if (name !== 'tools') tools?.off();
        if (root.classList.contains('shut')) fold(false, true);
        if (name !== 'sel' && name !== 'page') try { sessionStorage.setItem(key + ':tab', name); } catch {}
        const chat = q('.vs-chat');                                        /* BD8: the Chat tab's body is the chat's own (act.js) */
        if (name === 'chat' && !chat.dataset.on) { chat.dataset.on = '1'; try { window.HydraChat?.mount(chat); } catch {} }
        else if (name !== 'chat' && chat.dataset.on) { delete chat.dataset.on; try { window.HydraChat?.unmount(chat); } catch {} }
        opts.ontab?.(name);
        try { fit(); } catch {}                                            /* the panes end on whole rows (fit, below; not yet defined while the column is built) */
    }
    /* the column folds to its tab bar, and stands on either side of the view; both kept for every view */
    const left = () => !!root.closest('.vwrap')?.classList.contains('vs-left');
    const SHUT = document.documentElement.getAttribute('data-bar') === 'desktop' ? 'hydra-side-shut-d' : 'hydra-side-shut';   // B113: Bar: Desktop has no left rail, so the right one starts open unless it was folded in that mode
    function foldIcon(shut = root.classList.contains('shut')) {
        q('.vs-fold').replaceChildren(icon(`panel-${left() ? 'left' : 'right'}-${shut ? 'open' : 'close'}`));
    }
    /* B189: the fold glides: the rail's width runs from where it stands to where the class puts it (a width of `auto` cannot be
       transitioned, so it is measured), its content fades and keeps its width meanwhile; reduced motion is instant */
    let glide = null;
    function fold(shut, anim) {
        const was = root.classList.contains('shut');
        q('.vs-fold').setAttribute('aria-expanded', String(!shut));
        try { hydraPrefs.set(SHUT, shut ? '1' : ''); } catch {}
        glide?.cancel();
        if (!anim || was === shut || !root.animate || matchMedia('(prefers-reduced-motion: reduce)').matches) {
            root.classList.toggle('shut', shut);
            foldIcon(shut);
            dispatchEvent(new Event('resize'));
            return;
        }
        const a = root.getBoundingClientRect().width;
        root.classList.toggle('shut', shut);
        const b = root.getBoundingClientRect().width;
        const full = Math.max(a, b);
        if (shut) root.classList.remove('shut');              // folding: stays open until the width has run
        foldIcon(shut);
        const kids = [...root.children];
        root.style.setProperty('--vs-w', full + 'px');
        root.classList.add('gliding');
        const opt = {duration: 300, easing: 'cubic-bezier(.22,1,.36,1)', fill: 'both'};
        const w = root.animate([{width: a + 'px'}, {width: b + 'px'}], opt);
        const fades = kids.map(k => k.animate(shut ? [{opacity: 1}, {opacity: 0, offset: .55}, {opacity: 0}] : [{opacity: 0}, {opacity: 0, offset: .35}, {opacity: 1}], opt));
        const end = () => {
            if (glide !== w) return;
            glide = null;
            fades.forEach(f => f.cancel()); w.cancel();
            root.classList.remove('gliding');
            root.style.removeProperty('--vs-w');
            root.classList.toggle('shut', shut);
            foldIcon(shut);
            dispatchEvent(new Event('resize'));
        };
        glide = w;
        w.onfinish = end;
        w.oncancel = () => { fades.forEach(f => f.cancel()); root.classList.remove('gliding'); root.style.removeProperty('--vs-w'); };
    }
    function sideTo(l) {
        root.closest('.vwrap')?.classList.toggle('vs-left', l);
        foldIcon();
        try { hydraPrefs.set('hydra-side-left', l ? '1' : ''); } catch {}
        dispatchEvent(new Event('resize'));
    }
    let stay = false;                /* a Features click fills Selected without leaving the list */
    function select(...kids) {
        q('.vs-sel').replaceChildren(...kids.filter(k => k != null && k !== false));
        q('[data-tab=sel]').disabled = false;
        if (!stay) tab('sel');
    }
    const pageOn = () => { const p = q('[data-tab=page]'); return !!p && !p.hidden; };
    function back() {                /* the tab to return to: the page's pane while it has one, else the one last opened */
        if (pageOn()) return tab('page');
        const first = tools ? 'tools' : 'filter';        /* a page with the geo tools (the Atlas) opens on them until a tab was chosen */
        let t = first;
        try { t = sessionStorage.getItem(key + ':tab') || first; } catch {}
        tab((t === 'feat' && q('[data-tab=feat]').hidden) || t === 'sel' || !q(`.vs-tabs [data-tab=${t}]`) ? first : t);
    }
    function clear() {
        want++;
        q('.vs-sel').replaceChildren();
        window.HydraAct?.carry(null);
        q('[data-tab=sel]').disabled = true;
        mark(null);
        back();
    }
    /* the page's own pane (Collections, Sources): its one-word tab first, shown while the page has something picked; null hides it */
    function page(label, draw) {
        const t = q('[data-tab=page]'), pane = q('.vs-page');
        if (!t) return;
        t.hidden = !label; t.textContent = label || '';
        pane.replaceChildren();
        if (label) { draw?.(pane); tab('page'); }
        else if (t.getAttribute('aria-selected') === 'true') back();
    }

    /* Selected: one card in every view */
    const cards = new Map();
    const href = (k, b) => X.go[k] ? X.go[k].replace('{}', encodeURIComponent(b)) : null;
    const act = (ic, label, h, onclick) => {
        const a = mk(h ? 'a' : 'button', {class: 'sc-act', ...(h ? {href: h} : {type: 'button'}), title: label, 'aria-label': label}, icon(ic));
        if (onclick) a.onclick = onclick;
        return a;
    };
    /* + Property (live wikis): the valid properties of the entity's type, a value, a kept source; one POST to /entity/act */
    let TY = null;
    const types = () => TY ??= fetch('/labelling/types.json').then(r => r.ok ? r.json() : null).catch(() => null);
    function addProp(c) {
        /* BQ1: one icon in the card's toolbar (box.btn) opens the form under the facts; no row of its own until then */
        const box = mk('div', {class: 'sc-addprop', hidden: ''});        // the types are fetched when the form first opens, not with the page
        const open = act('plus', 'Property', null);
        open.setAttribute('aria-pressed', 'false');
        const form = mk('div', {class: 'sp-form', hidden: ''});
        const err = mk('p', {class: 'gp-err', hidden: ''});
        box.append(form, err);
        box.btn = open;
        let built = false;
        open.onclick = async () => {
            form.hidden = !form.hidden;
            box.hidden = form.hidden && err.hidden;
            open.setAttribute('aria-pressed', String(!form.hidden));
            if (form.hidden || built) return;
            built = true;
            const T = await types();
            const t = T?.types.find(x => x.name === c.s);
            if (!t) { box.hidden = true; open.hidden = true; return; }       // a schema with no property list: nothing to add here
            const first = [...t.start, ...t.common];
            const rows = t.props.filter(p => p[2] !== 'entity');
            const rank = p => first.includes(p[0]) ? 0 : p[2] === 'identifier' || p[2] === 'iban' ? 2 : 1;
            rows.sort((a, b) => rank(a) - rank(b) || (rank(a) ? a[1].localeCompare(b[1]) : first.indexOf(a[0]) - first.indexOf(b[0])));
            const sel = mk('select', {'aria-label': 'Property'}, ...rows.map(p => mk('option', {value: p[0], title: p[4] || null}, p[1])));   // owner 2026-11-21: no visible P-numbers; the code stays in the tooltip
            const val = mk('input', {type: 'text', 'aria-label': 'Value', autocomplete: 'off'});
            const hint = () => { const p = rows.find(r => r[0] === sel.value); val.placeholder = p[2] === 'date' ? 'YYYY-MM-DD' : p[2] === 'country' ? 'Country (e.g. de)' : 'Value'; };
            sel.onchange = hint; hint();
            const SP = window.SourcePick.create({sources: T.sources || [], value: '', empty: 'Source'});
            const src = {get value() { return SP.value(); }, focus: () => SP.btn.focus()};
            const go = mk('button', {type: 'button', class: 'sc-act', title: 'Add', 'aria-label': 'Add'}, icon('check'));
            const send = async () => {
                err.hidden = true;
                if (!val.value.trim()) { val.focus(); return; }
                if (!src.value) { err.hidden = false; err.textContent = 'A value needs a source.'; src.focus(); return; }
                go.disabled = true;
                try {
                    const r = await fetch('/entity/act', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'},
                                                          body: JSON.stringify({op: 'prop', body: c.b, prop: sel.value, value: val.value.trim(), source: src.value})});
                    const j = await r.json().catch(() => ({}));
                    if (!r.ok || !j.ok) throw new Error(j.error || `The wiki answered ${r.status}`);
                    location.reload();
                } catch (e) { go.disabled = false; err.hidden = false; err.textContent = e.message; }
            };
            go.onclick = send;
            val.addEventListener('keydown', ev => { if (ev.key === 'Enter') send(); });
            form.append(sel, val, SP.el, go);
            val.focus();
        };
        return box;
    }
    let drawGroups = () => {};
    function drawCard(c, o = {}) {
        stay = !!o.stay;
        mark(c.b);
        const on = X.on[c.b] || c.on || '';
        const pic = c.img ? mk('img', {src: c.img, alt: ''}) : mk('span', {class: 'sc-type'}, typeIcon(c.s));
        const head = mk('div', {class: 'sc-head'},
            mk('div', {class: 'sc-id'}, mk('h2', {title: c.t}, c.t),     /* two lines, cut after (CSS); the tooltip holds the whole name */
               mk('p', {class: 'sc-kind'}, typeIcon(c.s), c.k || '',     // the type only (owner 2026-11-20: post, former, collections were too much)
                  A && c.asp ? route(c.asp) : null)),
            mk('figure', {class: 'sc-pic'}, pic));
        /* what can be done with it: the card's toolbar, and the action button's ring (act.js) */
        const list = [...(c.b ? [{icon: 'wiki-w', label: 'Open in the wiki', href: href('wiki', c.b)}] : []),
            ...(on.includes('r') && X.view !== 'radial' && X.view !== 'graph' && X.go.chart ? [{icon: 'affiliate', label: 'In the Graph', href: href('chart', c.b)}] : []),
            ...(on.includes('o') && X.view !== 'org' ? [{icon: 'sitemap', label: 'In the Org Chart', href: href('org', c.b)}] : []),
            ...(on.includes('m') && X.view !== 'map' ? [{icon: 'map-pin', label: 'In the Atlas', href: href('map', c.b)}] : []),
            ...(c.acts || [])];
        const carry = img => window.HydraAct?.carry({b: c.b, t: c.t, k: c.k, face: img ? mk('img', {src: img, alt: ''}) : typeIcon(c.s),
                                                     acts: (c.acts || []).map(a => ({ic: icon(a.icon), label: a.label, href: a.href, onclick: a.onclick}))});
        carry(c.img);
        const acts = mk('div', {class: 'sc-acts', role: 'toolbar', 'aria-label': 'Open it elsewhere'},
            ...list.map(a => act(a.icon, a.label, a.href, a.onclick)),
            ...(c.b && N[c.b] ? [act('star', 'Add to Favorites', null, () => toggleFav(c.b))] : []),
            mk('span', {class: 'grow'}),
            act('x', 'Close', null, () => { clear(); opts.onclose?.(); }));
        const star = acts.querySelector('[aria-label="Add to Favorites"]');
        if (star) { star.classList.add('sc-fav'); star.dataset.b = c.b; markCard(); }
        const facts = mk('dl', {class: 'sc-facts'});
        const fits = (X.arch.fit[c.b] || []).filter(([a]) => X.arch.defs[a]);
        const arch = fits.length ? mk('div', {class: 'sc-arch'}, ...fits.map(([a, n, said]) => {
            const d = X.arch.defs[a];
            return mk('span', {class: 'chip', style: d.c ? `--k:${d.c}` : null, title: said === 'yes' ? 'Confirmed' : `Fits ${n}%`},
                      d.i ? icon(d.i) : null, d.l, mk('small', {}, said === 'yes' ? '✓' : `${n}%`));
        })) : null;
        const places = A && c.asp ? mk('section', {class: 'sc-group gc-places'}, mk('h4', {}, 'Places'), chips(c.b, c.asp)) : null;
        /* BD4: the relations (Owner, Mother, Father, Position occupied...), the same in every view: the groups /card/<b>.json
           sends, then the view's own extra `groups` (Dated, Places, Posts...). A row is {b, t, s, href | onclick, off, note, html,
           remove: {title, onclick}}. In a view with `pick`, a plain click on a row it holds selects it there, and a row the
           Filter leaves out is dimmed; Ctrl or middle click opens the page. A view that draws all its own (Labels: c.full) calls groups() */
        const groupsBox = mk('div', {class: 'sc-groups'});
        const factsBox = mk('div', {class: 'sc-facts-box'});                   // the Facts: what the records say was done, after the Links
        const traceBox = mk('div', {class: 'sc-trace-box'});                   // B121: the Trace, the card's last section: one line per source the entity is found in
        drawGroups = list => groupsBox.replaceChildren(...(list || []).filter(g => g.rows.length).map(g => {
            const k = g.colour || (g.t && opts.colour ? opts.colour(g.t) : null);
            return mk('section', {class: 'sc-group', 'data-g': g.label, style: k ? `--k:${k}` : null},
                mk('h4', {}, g.label, g.rows.length > 1 ? mk('small', {}, String(g.rows.length)) : null),
                mk('ul', {}, ...g.rows.map(r => {
                    let name;
                    if (r.html) { name = mk('span', {class: 'sc-rt'}); name.innerHTML = r.html; }
                    else {
                        name = r.href || r.onclick ? mk('a', {href: r.href || '#', class: r.off ? 'off' : null, title: r.title || null}, r.t) : mk('span', {}, r.t);
                        if (r.onclick) name.onclick = r.onclick;
                    }
                    const rm = r.remove ? Object.assign(mk('button', {type: 'button', class: 'sc-rm', title: r.remove.title, 'aria-label': r.remove.title}, icon('x')), {onclick: r.remove.onclick}) : null;
                    return mk('li', r.off ? {class: 'off', title: 'Filtered out'} : {}, r.html && !r.s ? mk('span', {class: 'ico'}) : typeIcon(r.s || N[r.b]?.s), name,
                              r.note ? mk('small', {}, r.note) : null, rm);
                })));
        }));
        const extras = c.groups || [];
        const here = rows => !opts.pick ? rows : rows.map(r => !r.b || !N[r.b] || r.onclick ? r : {...r, off: r.off ?? !shows(r.b),
            onclick: ev => { if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return; if (opts.pick(r.b) !== false) ev.preventDefault(); }});
        drawGroups(extras);
        const moves = c.moves?.length ? mk('div', {class: 'gchips gc-moves'}, ...c.moves.map(a => {
            const x = mk('button', {type: 'button', class: 'gchip add gc-move', title: a.title || a.label}, icon(a.icon), a.label);
            x.onclick = ev => { ev.stopPropagation(); a.onclick(); };
            return x;
        })) : null;
        const prop = X.live && c.b && location.protocol !== 'file:' && X.schema[c.s] !== undefined ? addProp(c) : null;
        if (prop) acts.insertBefore(prop.btn, acts.querySelector('.grow'));
        if (c.full) select(head, acts, ...(c.extra || []), prop, arch, places, moves, groupsBox);     // AU2: the whole infobox, then + Property
        else select(head, acts, facts, prop, arch, places, moves, groupsBox, factsBox, ...(c.extra || []), traceBox);
        stay = false;
        if (!X.go.card || !c.b) return;
        const fill = got => {
            if (!got || q('.vs-sel .sc-head h2')?.textContent !== c.t) return;
            if (got.img && !c.img) { q('.vs-sel .sc-pic').replaceChildren(mk('img', {src: got.img, alt: ''})); carry(got.img); }
            if (got.rar && !q('.vs-sel .sc-rar')) {                /* B62: the rarity mark, and its portrait line (look/rarity.py) */
                /* B84: the gem sits in the kind row, after the kind; the portrait line goes into its hover; .sc-rank is the reserved spot for a rank */
                const r = mk('span', {class: 'sc-rar'}); r.innerHTML = got.rar;
                const g = r.firstElementChild, said = mk('span'); said.innerHTML = got.rline || '';
                if (g && said.textContent) { const t = g.getAttribute('title') + ' · ' + said.textContent; g.title = t; g.setAttribute('aria-label', t); }
                const kind = q('.vs-sel .sc-kind'), route = kind?.querySelector('.gc-route');
                if (kind) kind.insertBefore(r, route || null);
                if (kind) r.after(mk('span', {class: 'sc-rank'}));
            }
            /* a value is [text, body | null, html | null]: html is a country's flag and name, drawn by the server */
            const val = ([t, b, h]) => {
                if (h) { const s = mk('span', {class: 'sc-val'}); s.innerHTML = h; return s; }
                return b ? mk('a', {href: href('wiki', b)}, t) : t;
            };
            if (!c.full && got.groups) drawGroups([...got.groups.map(g => ({...g, rows: here(g.rows)})), ...extras]);
            if (c.full) return;                      // AU2: the caller draws the whole infobox itself (Labels)
            if (got.fx?.length && window.HydraFacts) {
                factsBox.replaceChildren(mk('section', {class: 'sc-group', 'data-g': 'Facts', style: '--k:var(--accent)'}, mk('h4', {}, 'Facts'),
                                            HydraFacts.list(got.fx, b => href('wiki', b))));
            } else factsBox.replaceChildren();
            /* the source's name, its page(s) and the category's mark of doctrace.js; a click opens the Documents Text step there */
            traceBox.replaceChildren(...(got.trace?.length ? [mk('section', {class: 'sc-group sc-trace', 'data-g': 'Trace', style: '--k:var(--accent)'}, mk('h4', {}, 'Trace'),
                mk('ul', {}, ...got.trace.map(t => {
                    const ic = mk('span', {class: 'ico tc-mark', style: `--c:var(--tc-${t.cat})`}); ic.innerHTML = t.ic || '';
                    const a = mk('a', {href: `/documents#d=${encodeURIComponent(t.b)}`, title: t.t}, t.t);
                    a.onclick = ev => {
                        if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
                        if (!/^\/documents\/?$/.test(location.pathname)) return;           // elsewhere the link opens the Documents page on that source
                        ev.preventDefault();
                        document.dispatchEvent(new CustomEvent('hydra:doc-locate', {detail: {b: t.b, record: t.record, at: t.at}}));
                    };
                    return mk('li', {}, ic, a, t.pages.length ? mk('small', {}, (t.pages.length > 1 ? 'pp. ' : 'p. ') + t.pages.join(', ')) : null);
                })))] : []));
            /* B148: every filled property; the long text of a description or notes is cut to two lines (the full text in its tooltip);
               past 8 rows the rest folds behind a caret */
            const LONG = /^(description|notes?|summary)$/i, SHOW = 8;
            const rows = (got.facts || []).filter(([label, vals]) => label && (vals || []).some(v => v && v[0])).map(([label, vals]) => {
                const dd = mk('dd', {}, ...vals.filter(v => v && v[0]).flatMap((v, i) => [i ? ', ' : '', val(v)]));
                if (LONG.test(label)) { dd.classList.add('sc-long'); dd.title = dd.textContent; }
                return [mk('dt', {}, label), dd];
            });
            const more = rows.slice(SHOW).flat();
            more.forEach(n => n.classList.add('sc-more-row'));
            const caret = more.length ? mk('button', {type: 'button', class: 'sc-more', 'aria-expanded': 'false', 'aria-label': 'More properties', title: 'More properties'}) : null;
            if (caret) caret.onclick = () => { const o = facts.classList.toggle('open'); caret.setAttribute('aria-expanded', String(o)); fit(); };
            facts.classList.remove('open');
            facts.replaceChildren(...rows.flat(), ...(caret ? [caret] : []));
        };
        if (cards.has(c.b)) return fill(cards.get(c.b));
        fetch(href('card', c.b)).then(r => r.ok ? r.json() : null).then(got => { cards.set(c.b, got); fill(got); }).catch(() => {});
    }
    /* B105: a card not yet fetched is drawn once, with its facts, groups and rarity in place: the previous card stays on screen
       until the data is in (or 350 ms pass), so a new selection never shows a bare header that then grows */
    let want = 0;
    function card(c, o = {}) {
        const me = ++want;
        if (!c.b || !X.go.card || c.full || cards.has(c.b)) return drawCard(c, o);
        mark(c.b);
        let done = false;
        const draw = () => { if (done || me !== want) return; done = true; drawCard(c, o); };
        const t = setTimeout(draw, 350);
        fetch(href('card', c.b)).then(r => r.ok ? r.json() : null).then(got => { cards.set(c.b, got); clearTimeout(t); draw(); }).catch(() => { clearTimeout(t); draw(); });
    }

    for (const b of root.querySelectorAll('.vs-tabs [data-tab]')) b.onclick = () => tab(b.dataset.tab);
    /* BD8: the rail's chat opens its conversation here: HydraRail.show('chat' | 'filter' | 'selected' | 'features') opens the rail and the tab */
    window.HydraRail = {show(name) {
        const k = {features: 'feat', selected: 'sel'}[name] || name, b = q(`.vs-tabs [data-tab=${k}]`);
        if (!b || b.disabled || b.hidden) return false;
        if (root.classList.contains('shut')) fold(false, true);
        tab(k);
        return true;
    }};
    q('.vs-fold').onclick = () => fold(!root.classList.contains('shut'), true);
    q('.vs-side').replaceChildren(icon('arrow-left-right'));
    q('.vs-side').hidden = !root.closest('.vwrap');
    q('.vs-side').onclick = () => sideTo(!left());
    try { if (hydraPrefs.get('hydra-side-left') === '1') root.closest('.vwrap')?.classList.add('vs-left'); } catch {}
    q('.vs-reset').onclick = reset;
    let fitT = 0;
    const fit = () => { cancelAnimationFrame(fitT); fitT = requestAnimationFrame(() => { wholeRows(q('.vs-hitlist')); wholeCard(); wholeCard(q('.vs-pane[data-pane=filter]'), '.vs-body > *'); }); };
    new MutationObserver(fit).observe(q('.vs-sel'), {childList: true, subtree: true});
    new MutationObserver(fit).observe(q('[data-pane=filter] .vs-body'), {childList: true, attributes: true, attributeFilter: ['open'], subtree: true});
    if (window.ResizeObserver) new ResizeObserver(fit).observe(hitsBox);
    addEventListener('resize', fit);
    let shut = false;
    try { shut = hydraPrefs.get(SHUT) === '1'; } catch {}
    redraw();
    clear();
    fold(shut);
    return {tools, shows, linkOn, held, redraw, select, card, groups: list => drawGroups(list), clear, reset, tab, page, list: hits, mark, fold: plain, icon, typeIcon, mk, feats, years: () => ({...S.y}),
            fav: {list: () => [...FAV], on: favOn, toggle: toggleFav, add: setFav, remove: unFav, follow: f => subs.push(f), mime: MIME}};
};
