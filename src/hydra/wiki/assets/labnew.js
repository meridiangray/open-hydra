/* labnew.js: the Labels New entity panel (LV5-N, docs/plans/labels-v5.md). Registers window.LBTabs.newEntity(LB) -> {open(pre), close()}.
   The panel takes the tab block's place (tabs, cards, preview hidden) and the entry card on the right previews the new entity's infobox.
   Facts only from a kept source: with no source the entity holds its name and type only (listed under Zero Citations on Sources).
   Data: GET /labelling/types.json (hydra/propgroups.py via wiki/labnew.py); writes: POST /labelling/new (labnew.create). */
(() => {
window.LBTabs = window.LBTabs || {};
let inst = null;
window.LBTabs.newEntity = LB => inst || (inst = build(LB));

function build(LB) {
    const {mk, ui, N} = LB;
    const $ = id => document.getElementById(id);
    const fold = t => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLocaleLowerCase();
    let DATA = null, T = null;                 // the types, and the one chosen
    let S = null;                              // the form: {name, schema, vals, extra, drop, links, src, shown, more, pop, pq, pg, err, adding}
    let panel = null, head = null, obs = null, busy = false;
    const STATES = [['assumed', 'Assumed', 'Taken as so, not stated'], ['inferred', 'Inferred', 'Reasoned from other facts'],
                    ['reported', 'Reported', 'Said by others, not shown in a local source'], ['recalled', 'Recalled', 'From your own knowledge'],
                    ['estimated', 'Estimated', 'An approximate value'], ['disputed', 'Disputed', 'Sources disagree']];
    const fresh = () => ({name: '', schema: 'Person', vals: {}, basis: {}, extra: [], drop: [], links: [], src: '', shown: 'wiki', more: false, pop: null, pq: '', pg: '',
                          err: '', adding: false, url: '', back: ''});
    const tyOf = n => DATA.types.find(t => t.name === n);
    const icon = n => { const s = DATA.icons[n]; return s ? LB.svg(s) : ui('circle-dot'); };
    const pc = p => null;
    const prop = n => { const r = T.props.find(x => x[0] === n); return r && {n: r[0], label: r[1], type: r[2], group: r[3], code: r[4], range: r[5]}; };
    const startOf = () => T.start.filter(p => !S.drop.includes(p));
    const shown = () => [...new Set([...startOf(), ...S.extra])].map(prop).filter(Boolean);

    /* ---- the card: the infobox the entity would have ---- */
    function drawCard() {
        const cardEl = LB.cardEl, body = LB.cardBody;          // AU2: the body may be in the right column's Selected card
        if (body.parentNode !== cardEl) cardEl.append(body);
        cardEl.hidden = false;
        if (window.matchMedia('(min-width: 1180px)').matches) cardEl.open = true;
        $('lb-cardhead').textContent = S.name.trim() || 'New entity';
        const rows = shown().filter(p => (S.vals[p.n] || '').trim()).map(p => mk('tr', {}, mk('th', {}, p.label), mk('td', {}, valueText(p))));
        for (const l of S.links) if (l.other) rows.push(mk('tr', {}, mk('th', {}, l.label), mk('td', {}, N[l.other]?.t || '')));
        const bg = S.shown === 'bg';
        const vis = mk('button', {type: 'button', class: 'ne-vis' + (bg ? ' bg' : ''), title: bg ? 'Background' : 'On the wiki', 'aria-label': bg ? 'Background' : 'On the wiki'}, ui(bg ? 'circle-dashed' : 'globe'));
        vis.onclick = () => { S.shown = bg ? 'wiki' : 'bg'; draw(); };
        const info = mk('div', {class: 'lb-info'}, vis, mk('table', {class: 'infobox'}, mk('caption', {}, S.name.trim() || 'New entity'),
            mk('tbody', {}, mk('tr', {}, mk('td', {colspan: '2', class: 'type'}, T.label)), ...rows)));
        body.replaceChildren(info);
        obs && obs.takeRecords();
    }
    const valueText = p => p.type === 'entity' && N[S.vals[p.n]] ? N[S.vals[p.n]].t : S.vals[p.n];

    /* ---- pieces of the form ---- */
    const row = (lab, ...kids) => [mk('span', {}, lab), mk('div', {class: 'ne-row'}, ...kids)];
    const typeChip = t => {
        const b = mk('button', {type: 'button', class: 'gp-role', 'aria-pressed': String(t.name === S.schema), title: t.label}, icon(t.icon), t.label);
        b.onclick = () => { S.schema = t.name; T = t; S.extra = S.extra.filter(p => prop(p)); S.drop = []; S.links = []; S.pop = null; draw(); };
        return b;
    };
    function typePicker() {
        const ghost = mk('button', {type: 'button', class: 'lt-ghost'}, S.more ? 'Fewer' : 'More…');
        ghost.onclick = () => { S.more = !S.more; draw(); };
        if (!S.more) return mk('div', {}, mk('div', {class: 'ne-chips'}, ...DATA.common.map(tyOf).map(typeChip), ghost));
        const by = {};
        for (const t of DATA.types) (by[t.group] = by[t.group] || []).push(t);
        return mk('div', {}, mk('div', {class: 'ne-chips'}, ghost), mk('div', {class: 'ne-groups'},
            ...DATA.groups.concat(Object.keys(by).filter(g => !DATA.groups.includes(g))).filter(g => by[g]).map(g =>
                mk('div', {}, mk('div', {class: 'ne-g'}, g), mk('div', {class: 'ne-chips'}, ...by[g].map(typeChip))))));
    }
    /* a lookup over the entries (LB.N) of a range: the input, and what matches beneath it */
    function lookup(range, value, pick, ph) {
        const ok = range && DATA.ranges[range] ? new Set(DATA.ranges[range]) : null;
        const inp = mk('input', {type: 'text', class: 'ne-in', placeholder: ph || 'Find…', autocomplete: 'off', value: value ? N[value]?.t || value : ''});
        const list = mk('div', {class: 'ne-menu ne-look', hidden: ''});
        const show = () => {
            const q = fold(inp.value.trim());
            const hits = q ? Object.keys(N).filter(b => (!ok || ok.has(N[b].s)) && (fold(N[b].t).includes(q) || (N[b].a || []).some(a => fold(a).includes(q)))).slice(0, 8) : [];
            list.replaceChildren(...hits.map(b => {
                const o = mk('button', {type: 'button', class: 'ne-o'}, mk('span', {}, N[b].t), mk('small', {}, N[b].k));
                o.onmousedown = ev => ev.preventDefault();
                o.onclick = () => { inp.value = N[b].t; list.hidden = true; pick(b); };
                return o;
            }));
            list.hidden = !hits.length;
        };
        inp.oninput = () => { pick(''); show(); };            // typed text is kept as the name until an entry is picked
        inp.onblur = () => setTimeout(() => { list.hidden = true; }, 120);
        return {inp, el: mk('span', {class: 'ne-wrap'}, inp, list)};
    }
    function fieldRow(p) {
        const ph = p.type === 'date' ? 'YYYY-MM-DD' : p.type === 'country' ? 'Country' : '';
        let box;
        if (p.type === 'entity') {
            const L = lookup(p.range, S.vals[p.n], b => { S.vals[p.n] = b || L.inp.value; drawCard(); });
            box = L.el;
        } else {
            box = mk('input', {type: 'text', class: 'ne-in', placeholder: ph, value: S.vals[p.n] || '', autocomplete: 'off', 'data-prop': p.n});
            box.oninput = () => { S.vals[p.n] = box.value; drawCard(); };
        }
        const x = mk('button', {type: 'button', class: 'lb-x ne-x', title: `Take ${p.label} off`, 'aria-label': `Take ${p.label} off`}, ui('x'));
        x.onclick = () => { delete S.vals[p.n]; delete S.basis[p.n]; S.extra = S.extra.filter(e => e !== p.n); if (!S.drop.includes(p.n)) S.drop.push(p.n); draw(); };
        /* W1 (owner 2026-11-19): what this value rests on, when not the source: kept with it (`_meta.basis`), never shown */
        const st = mk('select', {class: 'ne-state', 'aria-label': `What ${p.label} rests on`, title: 'What it rests on'},
            mk('option', {value: ''}, S.src ? 'Source' : '—'),
            ...STATES.map(([k, t, why]) => mk('option', {value: k, title: why}, t)));
        st.value = S.basis[p.n] || '';
        st.onchange = () => { if (st.value) S.basis[p.n] = st.value; else delete S.basis[p.n]; };
        return [mk('span', {}, p.label, pc(p)), mk('div', {class: 'ne-row'}, box, st, x)];
    }
    function linkRow(l, i) {
        const L = lookup(l.range, l.other, b => { l.other = b; drawCard(); }, 'Find…');
        const x = mk('button', {type: 'button', class: 'lb-x ne-x', title: `Take ${l.label} off`, 'aria-label': `Take ${l.label} off`}, ui('x'));
        x.onclick = () => { S.links.splice(i, 1); draw(); };
        return [mk('span', {}, l.label), mk('div', {class: 'ne-row'}, L.el, x)];
    }
    /* + Property: every property of the type by group, a search over names and P-numbers across them all */
    function propMenu() {
        const have = new Set(shown().map(p => p.n));
        const free = T.props.filter(r => !have.has(r[0])).map(r => ({n: r[0], label: r[1], type: r[2], group: r[3], code: r[4]}));
        const inG = g => g === 'Common' ? T.common.filter(p => !have.has(p)).map(prop).filter(Boolean)
            : g === 'Wikidata' ? free.filter(p => p.code) : free.filter(p => p.group === g);
        const gs = DATA.prop_groups.filter(g => inG(g).length);
        const menu = mk('div', {class: 'ne-menu ne-wide'});
        const q = mk('input', {type: 'search', class: 'ne-q', placeholder: 'Property…', value: S.pq, autocomplete: 'off', 'aria-label': 'Find a property'});
        const tabs = mk('div', {class: 'ne-pg'}), list = mk('div', {class: 'ne-l'});
        const fill = () => {
            const s = fold(S.pq.trim());
            const g = gs.includes(S.pg) ? S.pg : gs[0];
            tabs.replaceChildren(...(s ? [] : gs.map(x => { const b = mk('button', {type: 'button', 'aria-pressed': String(x === g)}, x); b.onclick = () => { S.pg = x; fill(); }; return b; })));
            const rows = s ? free.filter(p => fold(p.label).includes(s) || (p.code || '').toLowerCase().startsWith(s)) : inG(g);
            list.replaceChildren(...(rows.length ? rows : [mk('div', {class: 'ne-g'}, '—')]).map(p => {
                if (!p.n) return p;
                const o = mk('button', {type: 'button', class: 'ne-o'}, mk('span', {}, p.label), mk('small', {}, s ? p.group : ''));
                o.onclick = () => { S.drop = S.drop.filter(x => x !== p.n); if (!T.start.includes(p.n)) S.extra.push(p.n); S.pop = null; S.pq = ''; draw(); panel.querySelector(`[data-prop="${p.n}"]`)?.focus(); };
                return o;
            }));
        };
        q.oninput = () => { S.pq = q.value; fill(); };
        menu.append(q, tabs, list);
        fill();
        setTimeout(() => q.focus(), 0);
        return menu;
    }
    function linkMenu() {
        const rels = T.links;
        const menu = mk('div', {class: 'ne-menu ne-wide'});
        if (!rels.length) menu.append(mk('div', {class: 'ne-g'}, '—'));
        for (const [label, edge, range, code, side] of rels) {
            const o = mk('button', {type: 'button', class: 'ne-o'}, mk('span', {}, label), mk('small', {}, range || ''));
            o.onclick = () => { S.links.push({label, edge, side, range, code, other: ''}); S.pop = null; draw(); };
            menu.append(o);
        }
        return menu;
    }
    const popBtn = (key, ic, text, menu) => {
        const b = mk('button', {type: 'button', class: 'ne-plus'}, ui(ic), text);
        b.onclick = ev => { ev.stopPropagation(); S.pop = S.pop === key ? null : key; S.pq = ''; draw(); };
        return mk('span', {class: 'ne-pop'}, b, S.pop === key ? menu() : null);
    };
    function sourceRow() {
        const P = window.SourcePick.create({sources: DATA.sources, value: S.src, label: 'Source',   // V3: what it rests on, never shown
            states: [['', 'Sourceless', 'No source; kept with the step'], ['~assumed', 'Assumed', 'Assumed, not stated by a source; kept with the step']],
            onchange: v => { S.src = v; S.err = ''; draw(); }});
        const sel = P.el;
        const add = mk('button', {type: 'button', class: 'lt-ghost'}, 'Add by URL');
        add.onclick = () => { S.adding = !S.adding; draw(); };
        const kids = [mk('div', {class: 'ne-row'}, sel, add)];
        if (S.adding) {
            const url = mk('input', {type: 'url', class: 'lb-srcurl ne-in', placeholder: 'https://…', 'aria-label': 'Address of the page', value: S.url});
            url.oninput = () => { S.url = url.value; };
            const keep = mk('button', {type: 'button', class: 'lt-addbtn'}, 'Keep');
            const err = mk('p', {class: 'lb-err', role: 'alert'});
            const go = () => {
                if (!url.value.trim()) return url.focus();
                keep.disabled = url.disabled = true;
                LB.post('/labelling/source', {url: url.value.trim()}).then(j => {
                    if (!DATA.sources.some(s => s.id === j.id)) DATA.sources.unshift({id: j.id, title: j.title, publisher: j.publisher || ''});
                    S.src = j.id; S.adding = false; S.url = ''; draw();
                }, e => { keep.disabled = url.disabled = false; err.textContent = e.message; });
            };
            keep.onclick = go;
            url.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); go(); } };
            kids.push(mk('div', {class: 'ne-row'}, url, keep), err);
        }
        return mk('div', {class: 'ne-col'}, ...kids);
    }
    function shownSwitch() {
        const b = (k, ic, title) => {
            const x = mk('button', {type: 'button', 'aria-pressed': String(S.shown === k), title, 'aria-label': title}, ui(ic));
            x.onclick = () => { S.shown = k; draw(); };
            return x;
        };
        return mk('div', {class: 'ne-sw'}, b('wiki', 'globe', 'On the wiki'), b('bg', 'circle-dashed', 'Background'));
    }

    /* ---- the panel ---- */
    function draw() {
        if (!panel) return;
        const hadName = panel.querySelector('.ne-name');
        const name = mk('input', {type: 'text', class: 'ne-name', placeholder: 'Name', value: S.name, autocomplete: 'off', 'aria-label': 'Name'});
        const create = mk('button', {type: 'button', class: 'lt-addbtn ne-create'}, 'Create');
        const err = mk('p', {class: 'lb-err', role: 'alert'}, S.err);
        create.disabled = busy || !S.name.trim();
        name.oninput = () => { S.name = name.value; create.disabled = busy || !S.name.trim(); drawCard(); };
        name.onkeydown = ev => { if (ev.key === 'Enter' && !create.disabled) create.click(); };
        create.onclick = () => submit(create, err);
        const form = mk('div', {class: 'lb-sb ne-form'},
            mk('span', {}, 'Name'), name,
            mk('span', {}, 'Type'), typePicker(),
            ...shown().flatMap(fieldRow),
            mk('span', {}), mk('div', {class: 'ne-row'}, popBtn('prop', 'plus', 'Property', propMenu), popBtn('link', 'link', 'Link', linkMenu)),
            ...S.links.flatMap(linkRow),
            mk('span', {}, 'Source'), sourceRow(),
            mk('span', {}, 'Shown'), shownSwitch(),
            mk('span', {}), mk('div', {}, create, err));
        panel.replaceChildren(form);
        if (!hadName && !S.name) name.focus();
        else if (hadName && document.activeElement === document.body && !S.pop && !S.adding && !S.name) name.focus();
        drawCard();
    }
    function submit(create, err) {
        const props = {};
        for (const p of shown()) { const v = (S.vals[p.n] || '').trim(); if (v) props[p.n] = [v]; }
        for (const [k, v] of Object.entries(props)) props[k] = [p_value(k, v[0])];
        const links = S.links.filter(l => l.other).map(l => ({edge: l.edge, side: l.side, other: N[l.other]?.h || l.other}));
        busy = true; create.disabled = true; err.textContent = '';
        LB.post('/labelling/new', {name: S.name.trim(), schema: S.schema, props, links, source: S.src || null, shown: S.shown,
                                   basis: Object.fromEntries(Object.entries(S.basis).filter(([k]) => props[k]))}).then(j => {
            const sel = S.back || j.body;                          // a decision with no page yet (j.body null) leaves the selection as it was
            if (sel) { try { sessionStorage.setItem('lb:focus', sel); } catch {} location.hash = 'sel=' + encodeURIComponent(sel); }
            location.reload();
        }, e => { busy = false; S.err = e.message; draw(); });
    }
    /* an entity-typed value picked from the entries goes as that entry's H; typed text goes as typed */
    const p_value = (k, v) => { const r = prop(k); return r && r.type === 'entity' && N[v] ? N[v].h || v : v; };

    /* ---- open and close ---- */
    const hideable = () => [$('lb-tabs'), $('lb-secs'), $('lb-prev')].filter(Boolean);
    function mount() {
        const mid = document.querySelector('.lb-mid');
        head = mk('div', {class: 'ne-head'}, mk('span', {class: 'ne-t'}, 'New entity'), mk('span', {class: 'ne-grow'}),
            Object.assign(mk('button', {type: 'button', class: 'lb-x ne-close', title: 'Close', 'aria-label': 'Close'}, ui('x')), {onclick: close}));
        panel = mk('section', {class: 'lb-sec ne-panel', 'data-kind': 'new'});
        return () => {                                 // called once the form is drawn: nothing shows before its data is in
            mid.prepend(head);
            $('lb-secs').before(panel);
            hideable().forEach(e => { e.dataset.neShow = e.style.display; e.style.display = 'none'; });
        };
        obs = new MutationObserver(() => { if (panel) drawCard(); });                 // the page's own card redraw must not replace the preview
        obs.observe($('lb-card'), {childList: true, subtree: true, attributes: true, attributeFilter: ['hidden']});
    }
    function close() {
        if (!panel) return;
        obs && obs.disconnect(); obs = null;
        panel.remove(); head.remove(); panel = head = null;
        hideable().forEach(e => { e.style.display = e.dataset.neShow || ''; delete e.dataset.neShow; });
        LB.panel = '';
        const f = LB.FOCUS;
        if (f) LB.focus(f); else { LB.cardEl.hidden = true; LB.cardBody.replaceChildren(); }
        LB.remember?.();                             // U2: closing is a step Back can undo
    }
    function open(pre = {}) {
        const go = () => {
            S = fresh();
            const t = tyOf(pre.schema) || tyOf('Person');
            T = t; S.schema = t.name; S.name = pre.name || ''; S.src = pre.source || ''; S.back = pre.back || '';
            for (const [p, vals] of Object.entries(pre.props || {})) {
                const v = (Array.isArray(vals) ? vals : [vals]).filter(Boolean)[0];
                if (v == null || !prop(p)) continue;
                S.vals[p] = String(v);
                if (!T.start.includes(p)) S.extra.push(p);
            }
            const attach = panel ? null : mount();
            LB.panel = 'new'; LB.remember?.();      // U2: opening is a step Back closes
            draw();
            if (attach) attach();
        };
        if (DATA) return go();
        LB.fetchJ('/labelling/types.json').then(j => { if (j && j.types) { DATA = j; go(); } });
    }
    document.addEventListener('click', ev => {
        if (!panel || !S.pop || ev.target.closest('.ne-pop')) return;
        S.pop = null; draw();
    });
    /* Esc closes the open menu (+ Property) first; with none open it closes the form (no drafts are kept) */
    document.addEventListener('keydown', ev => {
        if (ev.key !== 'Escape' || !panel || ev.defaultPrevented) return;
        ev.preventDefault();
        if (S.pop) { S.pop = null; draw(); } else close();
    });
    return {open, close};
}
})();
