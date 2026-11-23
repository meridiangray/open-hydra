/* laborg.js: the Labels Organization tab (LV5-O, docs/plans/labels-v5.md). Registers window.LBTabs.org.
   One sentence of lookup slots: `Alwaleed bin Talal [holds a post at] [organization] as [position] [from] – [to] ✓`
   from a person, `[person] [holds a post at] Public Investment Fund as [position] …` from an organization (or a position).
   Under it, once complete, what the link writes on each end with that end's Wikidata code; below, the entry's links as a
   table (years editable in place, × removes by `drop:rec@<id>`). The ✓ stages a token; the page's preview shows the server's
   lines. Data: GET /labelling/org/<body>.json (wiki/laborg.py), also asked for the organization picked, for its positions. */
window.LBTabs = window.LBTabs || {};
window.LBTabs.org = LB => {
    const {D, N, mk, ui, fetchJ, put, preview, pieces, sec} = LB;
    const VERBS = {
        holds: {t: 'holds a post at', rec: 'Occupancy', pa: 'P39', side: 'Offices', other: 'Positions', col: 'Post'},
        works: {t: 'works for', rec: 'Employment', pa: 'P108', side: 'Employer', other: 'Staff', col: 'Employee'},
        member: {t: 'is a member of', rec: 'Membership', pa: 'P463', side: 'Member of', other: 'Members', col: 'Member'},
        director: {t: 'directs', rec: 'Directorship', pa: '', side: 'Directs', other: 'Directors', col: 'Director'},
        part: {t: 'is part of', rec: 'Parent', pa: 'P749', side: 'Parent organization', other: 'Parts', col: 'Part of'},
        represents: {t: 'represents', rec: 'Representation', pa: 'P1268', side: 'Represents', other: 'Represented by', col: 'Agent'},
    };
    const DIR = [['chairperson', 'P488'], ['chief executive officer', 'P169'], ['director / manager', 'P1037'], ['board member', 'P3320']];
    const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
    const clean = s => s.replace(/[;"]/g, ' ').trim();
    const short = (p, org) => org ? p.replace(new RegExp(`\\s+of\\s+(the\\s+)?${org.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`, 'i'), '') : p;
    const pid = c => null;

    let ENT = null, flip = false, lastFocus = null, tick = 0, pop = null, pq = '';
    const cache = {};
    const ob = {verb: '', org: '', role: '', person: '', from: '', to: ''};
    const blank = () => Object.assign(ob, {org: '', role: '', person: '', from: '', to: ''});

    const host = mk('div', {class: 'lo'});
    const card = sec('org', 'Organization', host);

    const orgData = b => cache[b] ? Promise.resolve(cache[b]) : fetchJ(`/labelling/org/${b}.json`).then(j => { if (j) cache[b] = j; return j; });
    const mode = () => ENT ? (flip ? 'person' : ENT.mode) : '';
    const verbs = () => !ENT ? [] : flip ? ENT.out_verbs : ENT.verbs;
    const isPos = () => !!(ENT && ENT.position);                                                    // the entry is a position
    const orgBody = () => mode() === 'org' ? (isPos() ? (ENT.at || {}).b || '' : LB.FOCUS) : ob.org;
    const whoBody = () => mode() === 'person' ? LB.FOCUS : ob.person;
    const roleLabel = () => !ob.role ? '' : ob.verb === 'holds' ? short(N[ob.role].t, orgBody() ? N[orgBody()].t : '') : ob.role;
    const positions = org => {
        if (org === LB.FOCUS && ENT && ENT.positions) return ENT.positions.map(p => ({b: p.b, name: N[p.b] ? N[p.b].t : p.name, holders: p.holders}));
        if (cache[org]) return cache[org].positions.map(p => ({b: p.b, name: N[p.b].t, holders: p.holders}));
        return D.holds.filter(h => h.o === org).map(h => ({b: h.b, name: N[h.b].t, holders: []}));
    };
    const current = p => p.holders.filter(h => !h.end).map(h => h.name).join(', ');
    const dates = () => ob.from || ob.to ? `${ob.from}..${ob.to}` : 'hold';
    const ready = () => !!(ENT && verbs().length && ob.verb && whoBody() && (orgBody() || isPos()) && (ob.verb !== 'holds' || ob.role));

    /* a staged piece: the same token slot (person, link, place, without its dates) replaces itself; the page's own put()
       keys a `post:` or `org:` by its target alone, which would drop a second person on the same post */
    const slotKey = t => t.replace(/;?(from|to)=[^;"]*/g, '');
    const putBody = tok => {
        LB.cmd.value = [...pieces().filter(p => slotKey(p) !== slotKey(tok)), tok].join(' ');
        preview();
    };
    const years = (a, z) => a || z ? `${a}..${z}` : 'hold';
    const tokenFor = (verb, who, org, pos, role, a, z) => {            // the token that states one link, from this entry's side
        if (verb === 'part') return `org:${N[org].h}`;
        const mod = [`link=${verb}`, mode() === 'org' ? `who=${N[who].h}` : '', role && verb !== 'holds' ? `role=${clean(role)}` : '', a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';');
        if (verb === 'holds') return mode() === 'org' ? `post:"${[`holder=${N[who].h}`, a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';')}"@${N[pos].h}` : `post:${years(a, z)}@${N[pos].h}`;
        return `org:"${mod}"@${N[org].h}`;
    };
    const stage = tok => mode() === 'org' ? putBody(tok) : put(tok);

    /* ---- the lookups ---- */
    const hit = (b, w) => !w || N[b].t.toLowerCase().includes(w) || (N[b].a || []).some(a => a.toLowerCase().includes(w));
    const openNew = (typed, schema, props) => {
        const ne = window.LBTabs.newEntity;
        pop = null; draw();
        if (ne) ne(LB).open({name: typed, schema, ...(props ? {props} : {}), back: LB.FOCUS});
    };
    const lookup = k => {                                                // [{t: group, rows: [{text, small, run}]}] and a New row
        const w = pq.trim().toLowerCase(), typed = pq.trim();
        const linked = new Set(ENT.linked || []);
        const close = fn => () => { fn(); pop = null; pq = ''; draw(); };
        const groups = [];
        let fresh = null;
        if (k === 'verb') {
            groups.push({t: '', rows: verbs().map(v => ({text: VERBS[v].t, small: VERBS[v].rec, run: close(() => { ob.verb = v; ob.role = ''; })}))});
        } else if (k === 'org' || k === 'person') {
            const cands = k === 'org' ? D.orgs.filter(b => b !== LB.FOCUS) : Object.keys(N).filter(b => b !== LB.FOCUS && ((ENT.who || {})[ob.verb] || []).includes(N[b].s)).sort((a, b) => N[a].t.localeCompare(N[b].t));
            const row = b => ({text: N[b].t, small: N[b].k, run: close(() => { if (k === 'org') { ob.org = b; ob.role = ''; orgData(b).then(draw); } else ob.person = b; })});
            const mine = cands.filter(b => linked.has(b) && hit(b, w)), rest = cands.filter(b => !linked.has(b) && hit(b, w));
            groups.push({t: 'Linked', rows: mine.slice(0, 40).map(row)}, {t: 'All', rows: rest.slice(0, 60).map(row)});
            if (typed && !cands.some(b => N[b].t.toLowerCase() === w) && window.LBTabs.newEntity)
                fresh = {text: typed, small: k === 'org' ? 'Organization' : 'Person', run: () => openNew(typed, k === 'org' ? 'Organization' : 'Person')};
        } else if (k === 'role' && ob.verb === 'holds') {
            const org = orgBody();
            const ps = org ? positions(org).filter(p => !w || p.name.toLowerCase().includes(w)) : [];
            groups.push({t: 'Positions', rows: ps.map(p => ({text: short(p.name, N[org].t), small: current(p), run: close(() => { ob.role = p.b; })}))});
            if (typed && org && !positions(org).some(p => short(p.name, N[org].t).toLowerCase() === w) && window.LBTabs.newEntity)
                fresh = {text: typed, small: 'Position', run: () => openNew(typed, 'Position', {organization: [N[org].h]})};
        } else if (k === 'role') {
            const used = [...(ENT.roles || {})[ob.verb] || [], ...(D.link_roles || {})[ob.verb] || []];
            const names = new Set(DIR.map(r => r[0]));
            const rows = [...new Set(used)].filter(r => !(ob.verb === 'director' && names.has(r.toLowerCase())) && (!w || r.toLowerCase().includes(w)));
            if (ob.verb === 'director') groups.push({t: 'Wikidata', rows: DIR.filter(r => !w || r[0].includes(w)).map(([r, c]) => ({text: r, run: close(() => { ob.role = r; })}))});
            groups.push({t: 'Roles', rows: rows.slice(0, 40).map(r => ({text: r, small: '', run: close(() => { ob.role = r; })}))});
            if (typed && ![...used, ...DIR.map(r => r[0])].some(r => r.toLowerCase() === w))
                fresh = {text: typed, small: 'New role', run: close(() => { ob.role = clean(typed); })};
        }
        if (fresh) groups.push({t: 'New', rows: [{...fresh, isNew: true}]});
        return groups.filter(g => g.rows.length);
    };
    const drawList = list => {
        const gs = lookup(pop);
        list.replaceChildren(...gs.flatMap(g => [g.t ? mk('div', {class: 'lo-g'}, g.t) : null, ...g.rows.map(r => {
            const b = mk('button', {type: 'button', class: 'lo-o', ...(r.isNew ? {'data-new': '1'} : {})}, mk('span', {}, r.isNew ? ui('plus') : null, r.text), r.small ? mk('small', {}, r.small) : null);
            b.onclick = ev => { ev.stopPropagation(); r.run(); };
            return b;
        })]).filter(Boolean));
    };
    const popover = k => {
        const list = mk('div', {class: 'lo-l', role: 'listbox'});
        const kids = [];
        if (k !== 'verb') {
            const inp = mk('input', {type: 'search', class: 'lo-q', placeholder: 'Find…', 'aria-label': 'Find', autocomplete: 'off', value: pq});
            inp.oninput = () => { pq = inp.value; drawList(list); };
            inp.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); list.querySelector('.lo-o')?.click(); } };
            kids.push(inp);
        }
        drawList(list);
        return mk('div', {class: 'lo-pop'}, ...kids, list);
    };
    const slot = (k, val, ph) => {
        const b = mk('button', {type: 'button', class: 'lo-sl' + (val ? '' : ' empty') + (pop === k ? ' open' : ''), 'aria-haspopup': 'listbox', 'aria-expanded': String(pop === k)}, val || ph);
        b.onclick = ev => { ev.stopPropagation(); pop = pop === k ? null : k; pq = ''; draw(); host.querySelector('.lo-q')?.focus(); };
        return mk('span', {class: 'lo-wrap'}, b, pop === k ? popover(k) : null);
    };

    /* ---- what the link writes on each end ---- */
    const lands = () => {
        const who = N[whoBody()].t, orgT = orgBody() ? N[orgBody()].t : '', v = VERBS[ob.verb];
        const role = roleLabel(), dr = ob.verb === 'director' ? DIR.find(r => r[0] === ob.role.toLowerCase()) : null;
        if (ob.verb === 'holds') {
            return [[who, 'user', v.side, `${orgT ? orgT + ', ' : ''}${role}`, v.pa],
                    [N[ob.role].t, 'network', 'Position holder', who, 'P1308'],
                    ...(orgT ? [[orgT, 'building-2', v.other, `${role}: ${who}`, '']] : [])];
        }
        if (ob.verb === 'part') return [[who, 'building-2', v.side, orgT, v.pa]];
        return [[who, 'user', v.side, `${orgT}${role ? ', ' + role : ''}`, v.pa],
                [orgT, 'building-2', dr ? cap(dr[0]) : v.other, who + (role && !dr ? ', ' + role : ''), dr ? dr[1] : '']];
    };

    /* ---- the sentence ---- */
    const sentence = () => {
        const org = mode() === 'org' ? mk('b', {}, orgBody() ? N[orgBody()].t : '') : slot('org', ob.org ? N[ob.org].t : '', 'organization');
        const dateIn = (k, ph) => {
            const i = mk('input', {type: 'text', placeholder: ph, 'aria-label': ph === 'from' ? 'From (year)' : 'To (year)', value: ob[k]});
            i.oninput = () => { ob[k] = i.value.trim(); };
            return i;
        };
        const go = mk('button', {type: 'button', class: 'lo-go', title: 'Stage', 'aria-label': 'Stage', disabled: ready() ? null : ''}, ui('check'));
        go.onclick = () => {
            if (!ready()) return;
            const pos = ob.verb === 'holds' ? (isPos() ? LB.FOCUS : ob.role) : '';
            stage(tokenFor(ob.verb, whoBody(), orgBody(), pos, ob.verb === 'holds' ? '' : ob.role, ob.from, ob.to));
            if (ob.verb === 'part') ob.org = '';
            Object.assign(ob, {role: '', from: '', to: ''});
            if (mode() === 'org') ob.person = '';
            draw();
        };
        const roleSlot = isPos() ? mk('b', {}, N[LB.FOCUS].t) : slot('role', roleLabel(), ob.verb === 'holds' ? 'position' : 'role');
        const kids = [mode() === 'person' ? mk('b', {}, N[LB.FOCUS].t) : slot('person', ob.person ? N[ob.person].t : '', 'person'),
                      slot('verb', VERBS[ob.verb].t, ''), ...(isPos() && !orgBody() ? [] : [org]),
                      mk('span', {class: 'lo-as'}, mk('span', {class: 'lo-w'}, isPos() ? '' : 'as'), roleSlot), mk('span', {class: 'lo-yrs'}, dateIn('from', 'from'), '–', dateIn('to', 'to')), go];
        const part = ob.verb === 'part';
        if (part) kids.splice(kids.indexOf(kids.find(k => k.className === 'lo-as')), 2);
        if (ENT.mode === 'org' && !ENT.position && ENT.out_verbs.length) {
            const sw = mk('button', {type: 'button', class: 'lo-flip', title: flip ? 'It belongs to…' : 'Its people', 'aria-label': flip ? 'It belongs to…' : 'Its people'}, ui(flip ? 'building-2' : 'users'));
            sw.onclick = () => { flip = !flip; blank(); ob.verb = ''; pop = null; draw(); };
            kids.unshift(sw);
        }
        const box = mk('div', {class: 'lo-sn'}, ...kids);
        if (ready()) box.append(mk('ul', {class: 'lo-lands'}, ...lands().map(([n, ic, f, val, p]) => mk('li', {}, ui(ic), mk('b', {}, n), mk('span', {class: 'lo-lf'}, f), mk('span', {}, val), pid(p)))));
        return box;
    };

    /* ---- the table ---- */
    const yrs = (a0, z0, restage) => {
        const a = mk('input', {type: 'text', value: a0 || '', 'aria-label': 'From (year)'}), z = mk('input', {type: 'text', value: z0 || '', 'aria-label': 'To (year)'});
        const on = () => { if (a.value.trim() !== (a0 || '') || z.value.trim() !== (z0 || '')) restage(a.value.trim(), z.value.trim()); };
        a.onchange = z.onchange = on;
        return mk('td', {class: 'lo-yr'}, a, ' – ', z);
    };
    const xBtn = (token, title) => {
        const b = mk('button', {type: 'button', class: 'lb-x lo-x', title, 'aria-label': title}, ui('x'));
        b.onclick = () => put(token);
        return b;
    };
    const table = () => {
        const rows = [];
        if (mode() === 'person') {
            for (const r of ENT.links) {
                const orgT = r.org ? r.org.name : r.other.name;
                const restage = (a, z) => { put(r.token, true); stage(r.link === 'holds' ? `post:${years(a, z)}@${r.pos.h}` : `org:"${[`link=${r.link}`, r.role ? `role=${clean(r.role)}` : '', a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';')}"@${r.org.h}`); };
                rows.push(mk('tr', {}, mk('td', {}, orgT), mk('td', {}, VERBS[r.link].col), mk('td', {}, r.link === 'holds' ? short(r.role, orgT) : r.role), yrs(r.start, r.end, restage), mk('td', {}, xBtn(r.token, `Remove ${r.role || orgT}`))));
            }
            return rows.length ? mk('table', {class: 'lo-t'}, mk('thead', {}, mk('tr', {}, ...['Organization', 'Link', 'Role', 'Years', ''].map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows)) : null;
        }
        const org = orgBody() ? N[orgBody()].t : '';
        for (const p of ENT.positions || []) {
            const add = mk('button', {type: 'button', class: 'lo-add', title: `Another holder of ${short(p.name, org)}`, 'aria-label': `Another holder of ${short(p.name, org)}`}, ui('plus'));
            add.onclick = ev => { ev.stopPropagation(); Object.assign(ob, {verb: 'holds', role: p.b, person: ''}); pop = 'person'; pq = ''; draw(); host.querySelector('.lo-q')?.focus(); };
            const hs = p.holders.length ? p.holders : [null];
            hs.forEach((h, i) => {
                const restage = (a, z) => { put(h.token, true); putBody(tokenFor('holds', h.b, orgBody(), p.b, '', a, z)); };
                rows.push(mk('tr', {}, mk('td', {}, i ? '' : short(p.name, org)), mk('td', {}, h ? h.name : ''), h ? yrs(h.start, h.end, restage) : mk('td', {}),
                             mk('td', {}, h ? xBtn(h.token, `Remove ${h.name}`) : null, i === hs.length - 1 ? add : null)));
            });
        }
        const listed = new Set((ENT.positions || []).flatMap(p => p.holders.map(h => h.token)));
        for (const r of (ENT.incoming || []).filter(r => !listed.has(r.token))) {      // AU1: a post's holders are listed once, under it
            const restage = (a, z) => { put(r.token, true); putBody(tokenFor(r.link, r.other.b, LB.FOCUS, '', r.role, a, z)); };
            rows.push(mk('tr', {}, mk('td', {}, [VERBS[r.link].col, r.role].filter(Boolean).join(' · ')), mk('td', {}, r.other.name), yrs(r.start, r.end, restage), mk('td', {}, xBtn(r.token, `Remove ${r.other.name}`))));
        }
        return rows.length ? mk('table', {class: 'lo-t'}, mk('thead', {}, mk('tr', {}, ...['Position', 'Holder', 'Years', ''].map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows)) : null;
    };

    function draw() {
        if (!ENT || !mode() || !verbs().length) { host.replaceChildren(); return; }
        if (!verbs().includes(ob.verb)) ob.verb = verbs()[0];
        host.replaceChildren(...[sentence(), table()].filter(Boolean));
    }
    document.addEventListener('click', ev => { if (pop && !ev.target.closest('.lo-wrap')) { pop = null; pq = ''; draw(); } });
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && pop) { pop = null; pq = ''; draw(); } });

    card.redraw = () => {
        const b = LB.FOCUS, t = ++tick;
        for (const k of Object.keys(cache)) delete cache[k];
        if (b !== lastFocus) { lastFocus = b; flip = false; blank(); ob.verb = ''; pop = null; }
        if (!b || !N[b]) { ENT = null; draw(); return; }
        fetchJ(`/labelling/org/${b}.json`).then(j => { if (t !== tick) return; ENT = j; if (j) cache[b] = j; draw(); });
    };
    card.redraw();
    return card;
};
