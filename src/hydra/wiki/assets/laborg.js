/* laborg.js: the Labels Organization tab (LV5-O, docs/plans/labels-v5.md; Organization B). Registers window.LBTabs.org.
   Left: a find box over the organizations (the people, from an organization), each with its Type, the ones the entry is
   already linked to marked. Right, once one is picked: a small form headed by both names: a link type (only those the two
   types allow), a role or position list, from - to, and Add, which stages the token. Under the form, what the link writes
   on each end. Below, the entry's links as a table (years editable in place, x removes by `drop:rec@<id>`). The page's
   preview shows the server's lines. Data: GET /labelling/org/<body>.json (wiki/labels/laborg.py), also asked for the
   organization picked, for its positions. */
window.LBTabs = window.LBTabs || {};
window.LBTabs.org = LB => {
    const {D, N, mk, ui, fetchJ, put, preview, pieces, sec} = LB;
    const VERBS = {
        holds: {t: 'Holds', rec: 'Occupancy', pa: 'P39', side: 'Offices', other: 'Positions', col: 'Post'},
        works: {t: 'Works for', rec: 'Employment', pa: 'P108', side: 'Employer', other: 'Staff', col: 'Employee'},
        member: {t: 'Member of', rec: 'Membership', pa: 'P463', side: 'Member of', other: 'Members', col: 'Member'},
        director: {t: 'Directs', rec: 'Directorship', pa: '', side: 'Directs', other: 'Directors', col: 'Director'},
        part: {t: 'Part of', rec: 'Parent', pa: 'P749', side: 'Parent organization', other: 'Parts', col: 'Part of'},
        represents: {t: 'Represents', rec: 'Representation', pa: 'P1268', side: 'Represents', other: 'Represented by', col: 'Agent'},
        owns: {t: 'Owns', rec: 'Ownership', pa: 'P1830', side: 'Owns', other: 'Owned by', col: 'Owns'},
    };
    const extra = r => r.role && r.role.toLowerCase() !== VERBS[r.link].col.toLowerCase() ? r.role : '';      // a role that only repeats the link's word is said once
    const SEGS = ['member', 'works', 'part', 'owns', 'represents'];         // the form's link types; a position is picked in the list under Works for or Member of
    const clean = s => s.replace(/[;"]/g, ' ').trim();
    const short = (p, org) => org ? p.replace(new RegExp(`\\s+of\\s+(the\\s+)?${org.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`, 'i'), '') : p;
    const DATE = /^\d{4}(-\d\d){0,2}$/, SHARE = /^\d{1,3}(\.\d+)?$/;

    let ENT = null, flip = false, lastFocus = null, tick = 0, pq = '', typing = false, placing = false;
    const cache = {};
    const ob = {verb: '', other: '', pos: '', role: '', from: '', to: '', share: '', place: null};
    const blank = () => { placing = false; return Object.assign(ob, {other: '', pos: '', role: '', from: '', to: '', share: '', place: null}); };

    const host = mk('div', {class: 'lo'});
    const card = sec('org', 'Organization', host);

    const orgData = b => cache[b] ? Promise.resolve(cache[b]) : fetchJ(`/labelling/org/${b}.json`).then(j => { if (j) cache[b] = j; return j; });
    const mode = () => ENT ? (flip ? 'person' : ENT.mode) : '';          // 'person': the entry does the verb; 'org': the other end does it
    const verbs = () => !ENT ? [] : flip ? ENT.out_verbs : ENT.verbs;
    const isPos = () => !!(ENT && ENT.position);                                                    // the entry is a position
    const orgBody = () => mode() === 'org' ? (isPos() ? (ENT.at || {}).b || '' : LB.FOCUS) : ob.other;
    const whoBody = () => mode() === 'person' ? LB.FOCUS : ob.other;
    const posBody = () => isPos() ? LB.FOCUS : ob.pos;
    const eff = () => isPos() || ob.pos ? 'holds' : ob.verb;                                         // a picked position writes an Occupancy
    const roleLabel = () => !posBody() && !ob.role ? '' : posBody() ? short(N[posBody()].t, orgBody() ? N[orgBody()].t : '') : ob.role;
    const positions = org => {
        if (org === LB.FOCUS && ENT && ENT.positions) return ENT.positions.map(p => ({b: p.b, name: N[p.b] ? N[p.b].t : p.name, holders: p.holders}));
        if (cache[org]) return cache[org].positions.map(p => ({b: p.b, name: N[p.b].t, holders: p.holders}));
        return D.holds.filter(h => h.o === org).map(h => ({b: h.b, name: N[h.b].t, holders: []}));
    };
    const current = p => p.holders.filter(h => !h.end).map(h => h.name).join(', ');
    const fits = (v, b) => ((mode() === 'person' ? (ENT.with || {}) : (ENT.who || {}))[v] || []).includes(N[b].s);
    const segs = b => isPos() ? (!b || fits('holds', b) ? ['holds'] : []) : SEGS.filter(v => verbs().includes(v) && (!b || fits(v, b)));
    const linkedSet = () => new Set(ENT.linked || []);
    const dated = () => (!ob.from || DATE.test(ob.from)) && (!ob.to || DATE.test(ob.to));
    const ready = () => !!(ENT && ob.other && whoBody() && (orgBody() || isPos()) && eff() && dated() && (!ob.share || SHARE.test(ob.share) && +ob.share <= 100));

    /* a staged piece: the same token slot (person, link, place, without its dates) replaces itself; the page's own put()
       keys a `post:` or `org:` by its target alone, which would drop a second person on the same post */
    const slotKey = t => t.replace(/;?(from|to)=[^;"]*/g, '');
    const putBody = tok => {
        LB.cmd.value = [...pieces().filter(p => slotKey(p) !== slotKey(tok)), tok].join(' ');
        preview();
    };
    const years = (a, z) => a || z ? `${a}..${z}` : 'hold';
    const tokenFor = (verb, who, org, pos, role, a, z, share) => {            // the token that states one link, from this entry's side
        if (verb === 'part') return `org:${N[org].h}`;
        if (verb === 'owns') {                                                 // an Ownership: the entry owns the other, or (dir=by) is owned by it
            const mod = [mode() === 'org' ? 'dir=by' : '', share ? `share=${share}` : '', a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';');
            return `own:${mod ? `"${mod}"@` : ''}${N[mode() === 'org' ? who : org].h}`;
        }
        const mod = [`link=${verb}`, mode() === 'org' ? `who=${N[who].h}` : '', role && verb !== 'holds' ? `role=${clean(role)}` : '', a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';');
        if (verb === 'holds') return mode() === 'org' ? `post:"${[`holder=${N[who].h}`, a ? `from=${a}` : '', z ? `to=${z}` : ''].filter(Boolean).join(';')}"@${N[pos].h}` : `post:${years(a, z)}@${N[pos].h}`;
        return `org:"${mod}"@${N[org].h}`;
    };
    const placeToken = (pos, pl) => `place:"on=${N[pos].h};role=posting"@${LB.q(pl.key)}`;       // where a post is held, written on the position
    const stage = tok => mode() === 'org' && !tok.startsWith('own:') ? putBody(tok) : put(tok);

    const openNew = (typed, schema, props) => {
        const ne = window.LBTabs.newEntity;
        if (ne) ne(LB).open({name: typed, schema, ...(props ? {props} : {}), back: LB.FOCUS});
    };

    /* ---- the list: the other end ---- */
    const candidates = () => {
        if (mode() === 'person') return D.orgs.filter(b => b !== LB.FOCUS && segs(b).length);
        return Object.keys(N).filter(b => b !== LB.FOCUS && segs(b).length).sort((a, b) => N[a].t.localeCompare(N[b].t));
    };
    const pickable = () => {
        const w = pq.trim().toLowerCase(), linked = linkedSet();
        const hit = b => !w || N[b].t.toLowerCase().includes(w) || (N[b].a || []).some(a => a.toLowerCase().includes(w));
        const all = candidates().filter(hit);
        return [...all.filter(b => linked.has(b)), ...all.filter(b => !linked.has(b))].slice(0, 80);
    };
    const pick = b => {
        ob.other = ob.other === b ? '' : b;
        Object.assign(ob, {role: '', share: ''});
        if (mode() === 'person') ob.pos = '';                              // from an organization the position stays: it is the organization's own
        if (ob.other) {
            if (!segs(ob.other).includes(ob.verb)) ob.verb = segs(ob.other).includes('works') ? 'works' : segs(ob.other)[0];
            if (mode() === 'person') orgData(ob.other).then(() => { if (ob.other === b) draw(); });
        }
        draw();
    };
    const drawList = list => {
        const linked = linkedSet(), typed = pq.trim();
        const rows = pickable().map(b => {
            const r = mk('button', {type: 'button', class: 'lo-o' + (b === ob.other ? ' on' : '') + (linked.has(b) ? ' linked' : ''), role: 'option', 'aria-selected': String(b === ob.other),
                                   ...(linked.has(b) ? {title: 'Already linked'} : {})},
                         mk('span', {}, N[b].t, linked.has(b) ? ui('check') : null), mk('small', {}, N[b].k));
            r.onclick = () => pick(b);
            return r;
        });
        const exact = candidates().some(b => N[b].t.toLowerCase() === typed.toLowerCase());
        const kind = mode() === 'person' ? 'Organization' : 'Person';
        if (typed && !exact && window.LBTabs.newEntity) {
            const n = mk('button', {type: 'button', class: 'lo-o', 'data-new': '1'}, mk('span', {}, ui('plus'), typed), mk('small', {}, kind));
            n.onclick = () => openNew(typed, kind);
            rows.push(n);
        }
        list.replaceChildren(...rows);
    };
    const finder = () => {
        const inp = mk('input', {type: 'search', class: 'lo-q', placeholder: mode() === 'person' ? 'Find an organization…' : 'Find a person…', 'aria-label': 'Find', autocomplete: 'off', value: pq});
        const list = mk('div', {class: 'lo-l', role: 'listbox'});
        inp.oninput = () => { pq = inp.value; drawList(list); };
        inp.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); list.querySelector('.lo-o')?.click(); } };
        drawList(list);
        const kids = [inp];
        if (ENT.mode === 'org' && !ENT.position && ENT.out_verbs.length) {
            const sw = mk('button', {type: 'button', class: 'lo-flip', title: flip ? 'It belongs to…' : 'Its people', 'aria-label': flip ? 'It belongs to…' : 'Its people'}, ui(flip ? 'building-2' : 'users'));
            sw.onclick = () => { flip = !flip; blank(); ob.verb = ''; pq = ''; draw(); };
            kids.push(sw);
        }
        return mk('div', {class: 'lo-lc'}, mk('div', {class: 'lo-fb'}, ...kids), list);
    };

    /* ---- the role or position list ---- */
    const roleRows = () => {
        const org = orgBody(), orgT = org ? N[org].t : '', rows = [];
        if (mode() === 'org' || !flip) {
            for (const p of positions(org)) rows.push({text: short(p.name, orgT), small: 'position', on: ob.pos === p.b, run: () => { ob.pos = ob.pos === p.b ? '' : p.b; ob.role = ''; }});
        }
        const used = [...new Set([...((ENT.roles || {})[ob.verb] || []), ...((D.link_roles || {})[ob.verb] || [])])];
        const mine = ob.role && !used.some(r => r.toLowerCase() === ob.role.toLowerCase()) ? [ob.role] : [];
        for (const r of [...mine, ...used.slice(0, 40)]) rows.push({text: r, small: mine.includes(r) ? 'new role' : 'role in use', on: ob.role === r && !ob.pos, run: () => { ob.role = ob.role === r ? '' : r; ob.pos = ''; }});
        return rows;
    };
    const roles = () => {
        const list = mk('div', {class: 'lo-l lo-rl', role: 'listbox', 'aria-label': 'Role or position'});
        for (const r of roleRows()) {
            const b = mk('button', {type: 'button', class: 'lo-o' + (r.on ? ' on' : ''), role: 'option', 'aria-selected': String(!!r.on)}, mk('span', {}, r.text), mk('small', {}, r.small));
            b.onclick = () => { r.run(); typing = false; draw(); };
            list.append(b);
        }
        if (typing) {
            const i = mk('input', {type: 'text', class: 'lo-nr', placeholder: 'New role', 'aria-label': 'New role', autocomplete: 'off'});
            const done = () => { const t = clean(i.value); typing = false; if (t) { ob.role = t; ob.pos = ''; } draw(); };
            i.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); done(); } else if (ev.key === 'Escape') { ev.stopPropagation(); typing = false; draw(); } };
            i.onblur = () => { if (typing) done(); };
            list.append(i);
            setTimeout(() => i.focus());
        } else {
            const n = mk('button', {type: 'button', class: 'lo-o', 'data-new': '1'}, mk('span', {}, ui('plus'), 'new role'));
            n.onclick = () => { typing = true; draw(); };
            list.append(n);
        }
        return list;
    };

    /* ---- what the link writes on each end ---- */
    const lands = () => {
        const who = N[whoBody()].t, orgT = orgBody() ? N[orgBody()].t : '', k = eff(), v = VERBS[k], role = roleLabel();
        if (k === 'holds') {
            return [[who, 'user', v.side, `${orgT ? orgT + ', ' : ''}${role}`, v.pa],
                    [N[posBody()].t, 'network', 'Position holder', who, 'P1308'],
                    ...(orgT ? [[orgT, 'building-2', v.other, `${role}: ${who}`, '']] : []),
                    ...(ob.place ? [[N[posBody()].t, 'map-pin', 'Posting', ob.place.name, '']] : [])];
        }
        if (k === 'part') return [[who, 'building-2', v.side, orgT, v.pa]];
        if (k === 'owns') {
            const part = ob.share ? ` (${ob.share}%)` : '';
            return [[who, 'landmark', v.side, orgT + part, v.pa], [orgT, 'building-2', v.other, who + part, 'P127']];
        }
        return [[who, 'user', v.side, `${orgT}${role ? ', ' + role : ''}`, v.pa],
                [orgT, 'building-2', v.other, who + (role ? ', ' + role : ''), '']];
    };

    /* ---- the form ---- */
    const form = () => {
        const k = ob.verb, seg = segs(ob.other);
        const bar = mk('div', {class: 'lo-seg', role: 'group', 'aria-label': 'Link'}, ...seg.map(v => {
            const b = mk('button', {type: 'button', 'aria-pressed': String(v === k)}, VERBS[v].t);
            b.onclick = () => { ob.verb = v; Object.assign(ob, {pos: '', role: '', share: ''}); typing = false; draw(); };
            return b;
        }));
        const out = mk('ul', {class: 'lo-lands'});
        const go = mk('button', {type: 'button', class: 'lo-ad'}, 'Add');
        const upd = () => {
            go.disabled = !ready();
            out.replaceChildren(...(ready() ? lands().map(([n, ic, f, val, p]) => mk('li', {...(p ? {title: p} : {})}, ui(ic), mk('b', {}, n), mk('span', {class: 'lo-lf'}, f), mk('span', {}, val))) : []));
        };
        const inp = (key, ph, label, cls) => {
            const i = mk('input', {type: 'text', class: cls || '', placeholder: ph, 'aria-label': label, value: ob[key], autocomplete: 'off'});
            i.oninput = () => { ob[key] = i.value.trim(); i.classList.toggle('bad', !!ob[key] && !(key === 'share' ? SHARE.test(ob[key]) && +ob[key] <= 100 : DATE.test(ob[key]))); upd(); };
            return i;
        };
        go.onclick = () => {
            if (!ready()) return;
            stage(tokenFor(eff(), whoBody(), orgBody(), posBody(), ob.pos ? '' : ob.role, ob.from, ob.to, ob.share));
            if (ob.place && eff() === 'holds' && posBody()) putBody(placeToken(posBody(), ob.place));
            if (k === 'part') ob.other = '';
            Object.assign(ob, {pos: '', role: '', from: '', to: '', share: '', place: null});
            draw();
        };
        /* where the post is held: a place for the position, picked from the register as Geography picks one */
        const pin = () => {
            const b = mk('button', {type: 'button', class: 'lo-pin', title: 'Holds at', 'aria-label': 'Holds at', 'aria-pressed': String(placing)},
                         ui('map-pin'), ob.place ? ob.place.name : 'Holds at');
            b.onclick = () => { placing = !placing; draw(); };
            const clear = ob.place ? Object.assign(mk('button', {type: 'button', class: 'lb-x', title: 'No place', 'aria-label': 'No place'}, ui('x')), {onclick: () => { ob.place = null; draw(); }}) : null;
            return mk('div', {class: 'lo-at'}, b, clear);
        };
        const picker = () => {
            const host = mk('div', {class: 'lo-pp'});
            window.LBTabs.placePick(LB).open(host, {head: `${N[posBody()].t}: Posting, written on the position`,
                onpick: pl => { ob.place = pl; placing = false; draw(); }, onclose: () => { placing = false; draw(); }});
            return host;
        };
        const hasPlace = k === 'holds' || eff() === 'holds';
        const hasRoles = !isPos() && (k === 'works' || k === 'member' || k === 'represents');
        const dates = k !== 'part';
        const row = mk('div', {class: 'lo-yrs'}, ...(k === 'owns' ? [mk('span', {class: 'lo-pc'}, inp('share', 'share', 'Share (percent)', 'lo-sh'), '%')] : []),
                       ...(dates ? [inp('from', 'from', 'From (year)'), '–', inp('to', 'to', 'To (year)')] : []), go);
        const el = mk('div', {class: 'lo-form'},
                      mk('div', {class: 'lo-h'}, mk('b', {}, N[LB.FOCUS].t), ' and ', mk('b', {}, N[ob.other].t)),
                      ...(isPos() ? [] : [bar]), ...(hasRoles ? [roles()] : []), ...(hasPlace && posBody() ? [pin(), ...(placing ? [picker()] : [])] : []), row, out);
        upd();
        return el;
    };

    /* ---- the table ---- */
    const yrs = (a0, z0, restage) => mk('td', {class: 'lo-yr'}, LB.yearsCell(a0, z0, restage));      // a click edits: Enter stages, Esc cancels
    const at = place => place ? mk('small', {class: 'lo-at-n'}, place) : null;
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
                rows.push(mk('tr', {}, mk('td', {}, orgT), mk('td', {}, VERBS[r.link].col), mk('td', {}, r.link === 'holds' ? short(r.role, orgT) : extra(r), r.link === 'holds' ? at(r.pos.place) : null), yrs(r.start, r.end, restage), mk('td', {}, xBtn(r.token, `Remove ${r.role || orgT}`))));
            }
            return rows.length ? mk('table', {class: 'lo-t'}, mk('thead', {}, mk('tr', {}, ...['Organization', 'Link', 'Role', 'Years', ''].map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows)) : null;
        }
        const org = orgBody() ? N[orgBody()].t : '';
        for (const p of ENT.positions || []) {
            const add = mk('button', {type: 'button', class: 'lo-add', title: `Another holder of ${short(p.name, org)}`, 'aria-label': `Another holder of ${short(p.name, org)}`}, ui('plus'));
            add.onclick = ev => { ev.stopPropagation(); Object.assign(ob, {verb: 'works', pos: p.b, role: '', other: ''}); pq = ''; draw(); host.querySelector('.lo-q')?.focus(); };
            const hs = p.holders.length ? p.holders : [null];
            hs.forEach((h, i) => {
                const restage = (a, z) => { put(h.token, true); putBody(tokenFor('holds', h.b, orgBody(), p.b, '', a, z)); };
                rows.push(mk('tr', {}, mk('td', {}, i ? '' : short(p.name, org), i ? null : at(p.place)), mk('td', {}, h ? h.name : ''), h ? yrs(h.start, h.end, restage) : mk('td', {}),
                             mk('td', {}, h ? xBtn(h.token, `Remove ${h.name}`) : null, i === hs.length - 1 ? add : null)));
            });
        }
        const listed = new Set((ENT.positions || []).flatMap(p => p.holders.map(h => h.token)));
        for (const r of (ENT.incoming || []).filter(r => !listed.has(r.token))) {      // AU1: a post's holders are listed once, under it
            const restage = (a, z) => { put(r.token, true); putBody(tokenFor(r.link, r.other.b, LB.FOCUS, '', r.role, a, z)); };
            rows.push(mk('tr', {}, mk('td', {}, [VERBS[r.link].col, extra(r)].filter(Boolean).join(' · ')), mk('td', {}, r.other.name), yrs(r.start, r.end, restage), mk('td', {}, xBtn(r.token, `Remove ${r.other.name}`))));
        }
        return rows.length ? mk('table', {class: 'lo-t'}, mk('thead', {}, mk('tr', {}, ...['Position', 'Holder', 'Years', ''].map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows)) : null;
    };

    /* B190 (owner 2026-11-27: keep the right pane open before a pick, as Post does): the form's place is always taken; with no
       organization or person picked it is the Post rail's idle look (.idle: empty name line, dimmed, disabled) and a pick fills it in place */
    const idle = () => {
        const off = ph => Object.assign(mk('input', {type: 'text', placeholder: ph, 'aria-label': ph}), {disabled: true});
        return mk('div', {class: 'lo-form idle', 'aria-label': 'Link'}, mk('div', {class: 'lt-pr-name'}),
                  mk('div', {class: 'lo-yrs'}, off('from'), '–', off('to'), Object.assign(mk('button', {type: 'button', class: 'lo-ad'}, 'Add'), {disabled: true})));
    };
    function draw() {
        if (!LB.FOCUS) { host.replaceChildren(mk('div', {class: 'lo-two on'}, mk('div', {class: 'lo-lc gap'}), idle())); return; }
        if (!ENT || !mode() || !verbs().length) { host.replaceChildren(); return; }
        if (ob.other && !segs(ob.other).length) ob.other = '';
        host.replaceChildren(...[mk('div', {class: 'lo-two on'}, finder(), ob.other ? form() : idle()), table()].filter(Boolean));
    }
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && ob.other && ENT && !typing && host.isConnected && host.contains(document.activeElement)) { ob.other = ''; draw(); } });

    card.redraw = () => {
        const b = LB.FOCUS, t = ++tick;
        for (const k of Object.keys(cache)) delete cache[k];
        if (b !== lastFocus) { lastFocus = b; flip = false; blank(); ob.verb = ''; pq = ''; typing = false; }
        if (!b || !N[b]) { ENT = null; draw(); return; }
        fetchJ(`/labelling/org/${b}.json`).then(j => { if (t !== tick) return; ENT = j; if (j) cache[b] = j; draw(); });
    };
    card.redraw();
    return card;
};
