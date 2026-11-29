/* labgeo.js: the Labels Geography tab (LV5-G, docs/plans/labels-v5.md; mock-up hydra-docs/previews/redesigns/labelling-geo-v5).
   Registers window.LBTabs.geo = LB => card. The card has two parts:
     fields   the place fields the entry HAS filled (its geo links by role, its country-type properties), one active row,
              with an exact point and a draw button on the active one, and "+ Field" for the rest
     lists    Sources (places named in the entry's kept sources and notes, matched exactly against the local register),
              Links (places other entries bring onto this one), Browse (the register, country down)
   A "+" stages `place:<role>@<key>`, `country:<prop>@<CC>` or (a drawn shape) `draw:`; what is staged shows in the field row and
   in the entry card on the right. The data is GET /labelling/geo/<body>.json (wiki/labgeo.py). */
window.LBTabs = window.LBTabs || {};
window.LBTabs.geo = LB => {
const {mk, ui, fetchJ, sec} = LB;
const LV = {adm0: 'Country', adm1: 'Adm1', adm2: 'Adm2', adm3: 'Adm3', settlement: 'City', site: 'Site', address: 'Address', point: 'Point'};
const takes = f => f.fits.map(l => LV[l]).join(', ');
const q = v => /\s/.test(v) ? `"${v}"` : v;
const flag = cc => cc && /^[a-z]{2}$/.test(cc) ? Object.assign(mk('img', {class: 'flag', 'data-cc': cc, src: `/flag/circle/${cc}.svg`, alt: '', loading: 'lazy', decoding: 'async'}), {onerror() { this.remove(); }}) : null;
const ccOf = (key, lead) => (/^iso3166:([A-Z]{2})$/.exec(key || '') || [, ''])[1].toLowerCase() || (lead && lead.cc) || '';

let J = null, BODY = null, SEQ = 0, TIMER = 0, LOADING = null, MISS = {};
const ADDED = {};                      // body -> [field keys the person added empty]
let chose = false, active = '', list = '', menu = false, mq = '', drilled = '';
const PICK = {};                       // lead name -> the level chosen
const STAGED = new Map();              // token -> {name, level, cc}
const DRAWF = new Map();               // draw token -> {k, level}
let pendingDraw = null;
let browse = null, browseKey = '', browseSeq = 0;
let alt = '';

const fieldsEl = mk('div', {class: 'lg-fields'});
const tabsEl = mk('div', {class: 'px-seg', role: 'tablist', 'aria-label': 'Places'});
const listEl = mk('div', {class: 'lg-list'});
const wrap = mk('div', {class: 'lg'}, fieldsEl, tabsEl, listEl);
const card = sec('geo', 'Geography', wrap);

const defs = () => (J ? J.catalog : []);
const byKey = k => defs().find(f => f.k === k);
const shownKeys = () => {
    const have = new Set([...(J ? J.fields.map(f => f.k) : []), ...(ADDED[BODY] || []), ...stagedList().map(x => x.k)]);
    return defs().filter(f => have.has(f.k)).map(f => f.k);
};
const valuesOf = k => (J && J.fields.find(f => f.k === k) || {values: []}).values;

/* ---- what is staged, by field ---- */
function parse(tok) {
    let m;
    if ((m = /^place:(?:([a-z]\w*)@)?(.+)$/i.exec(tok))) {
        let role = m[1] || '';
        const val = m[2].replace(/^"|"$/g, '');
        if (role === 'country' || role === 'nationality') return {k: byKey('prop:' + role) ? 'prop:' + role : 'prop:nationality', val};
        return {k: role ? 'role:' + role : '', val};
    }
    if ((m = /^country:(?:([A-Za-z]\w*)@)?(.+)$/.exec(tok))) return {k: 'prop:' + (m[1] || 'country'), val: m[2]};
    if ((m = /^draw:(\w+)$/.exec(tok))) { const d = DRAWF.get(tok); return {k: d ? d.k : '', val: m[1], draw: d}; }
    return null;
}
function stagedList() {
    const out = [];
    for (const tok of LB.pieces()) {
        const p = parse(tok);
        if (!p) continue;
        const s = STAGED.get(tok) || (p.draw ? {name: 'Drawn', level: p.draw.level} : {name: p.val, level: /^-?[\d.]+,-?[\d.]+$/.test(p.val) ? 'point' : ''});
        out.push({tok, k: p.k, ...s});
    }
    return out;
}
const stagedIn = k => stagedList().filter(x => x.k === k);
function claimDraws() {                // a drawn shape belongs to the field that was active when its pop-up opened
    for (const tok of LB.pieces()) {
        if (!tok.startsWith('draw:') || DRAWF.has(tok)) continue;
        const k = pendingDraw ? pendingDraw.k : active;
        DRAWF.set(tok, {k, level: pendingDraw ? pendingDraw.level : 'site'});
        const f = byKey(k);
        if (f && f.one) dropStaged(k, tok);
    }
    pendingDraw = null;
}
function dropStaged(k, except) {                                   // a one-value field keeps one staged value
    const mine = new Set(stagedIn(k).map(x => x.tok));
    LB.cmd.value = LB.pieces().filter(t => t === except || !mine.has(t)).join(' ');
}

/* ---- staging ---- */
function tokenFor(f, lv) {
    if (f.kind === 'prop') { const cc = ccOf(lv.key); return cc ? `country:${f.id}@${cc.toUpperCase()}` : ''; }
    return `place:${f.id}@${q(lv.key)}`;
}
function fitting(f, lead) {
    const want = PICK[lead.name];
    return lead.levels.find(l => l.level === want && f.fits.includes(l.level)) || lead.levels.find(l => l.level === 'settlement' && f.fits.includes(l.level))
        || lead.levels.find(l => f.fits.includes(l.level)) || null;
}
function stage(f, lv, lead, name) { POPEN = false; HI = -1;
    const tok = tokenFor(f, lv);
    if (!tok) return;
    if (LB.pieces().includes(tok)) { LB.unput(tok); paint(); return; }
    if (f.one) dropStaged(f.k, '');
    STAGED.set(tok, {name: name || lv.name, level: lv.level, cc: ccOf(lv.key, lv), src: lead && lead.src});
    LB.put(tok);
    if (f.kind === 'prop' && lead && lead.src) LB.setSource(lead.src);
    paint();
}

/* ---- the fields ---- */
function chip(v, staged) {
    const c = mk('span', {class: 'fv' + (staged ? ' new' : '')}, v.primary ? Object.assign(ui('star'), {title: 'Primary place', class: 'ico star'}) : null, flag(v.cc), v.name,
                 v.level ? mk('span', {class: 'lv'}, LV[v.level] || v.level) : null);
    if (staged) {
        const x = mk('button', {type: 'button', class: 'lb-x', title: 'Unstage', 'aria-label': 'Unstage'}, ui('x'));
        x.onclick = ev => { ev.stopPropagation(); LB.unput(staged); paint(); };
        c.append(x);
    }
    return c;
}
function fieldRow(f) {
    const on = f.k === active, have = valuesOf(f.k), st = stagedIn(f.k);
    const replaced = f.one && st.length;
    const vals = [...have.map(v => { const c = chip(v); if (replaced) c.classList.add('gone'); return c; }), ...st.map(x => chip(x, x.tok))];
    const tool = (kind, ic, text) => {
        const b = mk('button', {type: 'button', class: 'fd-t', title: text, 'aria-label': text}, ui(ic));
        b.onclick = ev => { ev.stopPropagation(); openMap(f, kind); };
        return b;
    };
    const act = mk('span', {class: 'fd-a'});
    if (on && f.kind === 'role' && LB.LIVE && LB.D.map && LB.D.draw) act.append(tool('point', 'crosshair', `An exact point, into ${f.label}`), tool(null, 'target', `Draw a feature, into ${f.label}`));
    if (!have.length && !st.length) {
        const x = mk('button', {type: 'button', class: 'fd-t', title: `Take ${f.label} off`, 'aria-label': `Take ${f.label} off`}, ui('x'));
        x.onclick = ev => { ev.stopPropagation(); ADDED[BODY] = (ADDED[BODY] || []).filter(k => k !== f.k); if (active === f.k) active = shownKeys()[0] || ''; paint(); };
        act.append(x);
    }
    const row = mk('div', {class: 'fd' + (on ? ' on' : ''), role: 'radio', 'aria-checked': String(on), tabindex: '0', 'data-f': f.k, title: `${f.label} takes ${takes(f)}${f.one ? ', one place' : ''}`},
                   mk('span', {class: 'fd-k'}, ui(f.icon), f.label),
                   mk('span', {class: 'fd-v'}, ...(vals.length ? vals : [mk('span', {class: 'fd-empty'}, '—')])), act);
    row.onclick = () => { active = f.k; paint(); setTimeout(() => wrap.querySelector('.fd.on')?.focus({preventScroll: true}), 0); };
    row.onkeydown = ev => {
        if (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp') return;
        ev.preventDefault();
        const ks = shownKeys(), i = ks.indexOf(f.k);
        active = ks[(i + (ev.key === 'ArrowDown' ? 1 : ks.length - 1)) % ks.length];
        paint();
        wrap.querySelector('.fd.on')?.focus({preventScroll: true});
    };
    return row;
}
function fieldMenu() {
    const w = mq.trim().toLowerCase();
    const hit = f => !w || f.label.toLowerCase().includes(w) || (f.code || '').toLowerCase() === w || (f.code || '').toLowerCase().startsWith(w);
    const shown = new Set(shownKeys());
    const roleLabels = new Set(defs().filter(f => f.kind === 'role').map(f => f.label.toLowerCase()));
    const twin = f => f.kind === 'prop' && roleLabels.has(f.label.toLowerCase()) && !shown.has(f.k);      // one label, one entry: the place role says it all
    const groups = ['Suggested', 'Places', 'Schema', 'Wikidata'].map(g => {
        const fs = defs().filter(f => f.group === g && hit(f) && !twin(f));
        return fs.length ? [mk('div', {class: 'cb-g'}, g), ...fs.map(f => {
            const b = mk('button', {type: 'button', class: 'cb-o', disabled: shown.has(f.k) ? '' : null}, mk('span', {}, ui(f.icon), ' ', f.label));
            b.title = `${f.label}: ${takes(f)}${f.code ? ' · ' + f.code : ''}`;
            b.onclick = ev => {
                ev.stopPropagation();
                ADDED[BODY] = [...(ADDED[BODY] || []), f.k];
                active = f.k; menu = false; mq = '';
                paint();
            };
            return b;
        })] : [];
    }).flat();
    const input = mk('input', {class: 'cb-q', type: 'search', placeholder: 'Field…', 'aria-label': 'Field', autocomplete: 'off', value: mq});
    input.oninput = () => { mq = input.value; const pos = input.selectionStart; paint(); const n = wrap.querySelector('.cb-q'); if (n) { n.focus(); n.setSelectionRange(pos, pos); } };
    input.onclick = ev => ev.stopPropagation();
    input.onkeydown = ev => { if (ev.key === 'Escape') { ev.stopPropagation(); menu = false; paint(); } };
    return mk('div', {class: 'cb'}, input, mk('div', {class: 'cb-l'}, ...groups));
}
function drawFields() {
    const rows = shownKeys().map(k => fieldRow(byKey(k)));
    const plus = mk('button', {type: 'button', class: 'fd-plus', title: 'Add a field', 'aria-label': 'Add a field', 'aria-expanded': String(menu)}, ui('plus'), ' Field');
    plus.onclick = ev => { ev.stopPropagation(); menu = !menu; mq = ''; paint(); if (menu) wrap.querySelector('.cb-q')?.focus(); };
    fieldsEl.replaceChildren(mk('div', {class: 'fd-list'}, ...rows, mk('div', {class: 'fd-add'}, mk('span', {class: 'pop-wrap'}, plus, menu ? fieldMenu() : null))));
}

/* ---- the lists ---- */
const activeField = () => byKey(active);
function levelChips(f, lead) {
    const lvs = lead.levels, pick = fitting(f, lead) || lvs[0];
    if (lvs.length === 1) return [mk('span', {class: 'lv', title: `${lvs[0].name}${lvs[0].chain ? ' · ' + lvs[0].chain : ''}`}, LV[lvs[0].level] || lvs[0].level), pick];
    const box = mk('span', {class: 'lvs'}, ...lvs.map(l => {
        const ok = f.fits.includes(l.level);
        const b = mk('button', {type: 'button', class: 'lv', 'aria-pressed': String(l === pick), disabled: ok ? null : '', title: ok ? `${l.name}${l.chain ? ' · ' + l.chain : ''}` : `${f.label} takes ${takes(f)}`}, LV[l.level] || l.level);
        b.onclick = ev => { ev.stopPropagation(); PICK[lead.name] = l.level; paint(); };
        return b;
    }));
    return [box, pick];
}
function placeRow(lead, o = {}) {
    const f = activeField();
    if (!f) return null;
    const [lvEl, pick] = levelChips(f, lead);
    const ok = f.fits.includes(pick.level);
    const tok = ok ? tokenFor(f, pick) : '';
    const inF = !!tok && LB.pieces().includes(tok);
    const lvs = lvEl instanceof HTMLElement && lvEl.classList.contains('lvs') ? lvEl : mk('span', {class: 'lvs'}, lvEl);
    const more = pick.alt ? Object.assign(mk('button', {type: 'button', class: 'pr-more', title: `Other places named ${lead.name}`, 'aria-label': `Other places named ${lead.name}`}, `+${pick.alt}`),
                                          {onclick: ev => { ev.stopPropagation(); alt = alt === lead.name + pick.level ? '' : lead.name + pick.level; paint(); }}) : null;
    const desc = mk('span', {class: 'pr-d' + (o.via ? ' via' : ''), title: lead.srcTitle || ''}, o.via ? o.via : lead.quote ? `“…${lead.quote}…”` : (o.crumb || ''));
    const add = mk('button', {type: 'button', class: 'pr-add', disabled: ok ? null : '', 'aria-label': `Into ${f.label}`,
                              title: ok ? `${inF ? 'Take out of' : 'Into'} ${f.label}: ${LV[pick.level]}${f.code ? ' · ' + f.code : ''}` : `${f.label} takes ${takes(f)}`}, ui(inF ? 'check' : 'plus'));
    const row = mk('li', {class: 'pr' + (ok ? '' : ' off') + (inF ? ' in' : '') + (o.drill ? ' drill' : ''), title: ok ? '' : `${f.label} takes ${takes(f)}`},
                   mk('span', {class: 'pr-n'}, flag(ccOf(pick.key, pick)), lead.name, more), lvs, desc, add);
    const go = () => ok && stage(f, pick, lead);
    add.onclick = ev => { ev.stopPropagation(); go(); };
    row.onclick = o.drill ? () => o.drill() : go;
    const rows = [row];
    if (more && alt === lead.name + pick.level) {
        for (const a of pick.others || []) {
            const lv = {level: a.level, key: a.key, name: a.name, cc: a.cc};
            const aok = f.fits.includes(a.level);
            const ab = mk('button', {type: 'button', class: 'pr-add', disabled: aok ? null : '', title: aok ? `Into ${f.label}` : `${f.label} takes ${takes(f)}`, 'aria-label': `Into ${f.label}`}, ui('plus'));
            ab.onclick = ev => { ev.stopPropagation(); if (aok) stage(f, lv, lead, a.name); };
            rows.push(mk('li', {class: 'pr alt' + (aok ? '' : ' off')}, mk('span', {class: 'pr-n'}, flag(a.cc), a.name), mk('span', {class: 'lvs'}, mk('span', {class: 'lv'}, LV[a.level] || a.level)),
                         mk('span', {class: 'pr-d via'}, a.chain || ''), ab));
        }
    }
    return rows;
}
function newRow(n) {
    const ne = window.LBTabs.newEntity;
    const open = () => ne(LB).open({name: n.name, schema: 'RealEstate', source: n.src || '', back: LB.FOCUS});
    const add = Object.assign(mk('button', {type: 'button', class: 'pr-add', title: `Make ${n.name}`, 'aria-label': `Make ${n.name}`}, ui('plus')), {onclick: ev => { ev.stopPropagation(); open(); }});
    const row = mk('li', {class: 'pr', title: 'Not in the register or the archive: make it'},
                   mk('span', {class: 'pr-n lg-newname'}, n.name), mk('span', {class: 'lvs'}, mk('span', {class: 'lv newk'}, 'New')),
                   mk('span', {class: 'pr-d', title: n.srcTitle || ''}, `“…${n.quote}…”`), add);
    row.onclick = open;
    return row;
}
function lists() {
    const f = activeField();
    const hasSources = J && (J.sources.length || (window.LBTabs.newEntity && J.news.length));
    const have = {sources: !!hasSources, links: !!(J && J.links.length), browse: true};
    const tabs = [['sources', 'Sources'], ['links', 'Links'], ['browse', 'Browse']].filter(([k]) => have[k]);
    if (!chose || !tabs.some(([k]) => k === list)) list = tabs[0][0];
    tabsEl.replaceChildren(...tabs.map(([k, t]) => Object.assign(mk('button', {type: 'button', role: 'tab', 'aria-pressed': String(list === k)}, t), {onclick: () => { list = k; chose = true; paint(); if (k === 'browse') loadBrowse(); }})));
    tabsEl.hidden = !f;
    if (!f) { listEl.replaceChildren(); return; }
    const typing = document.activeElement === bfIn, at = typing ? [bfIn.selectionStart, bfIn.selectionEnd] : null;
    let rows = [];
    if (list === 'sources') {
        rows = [...J.sources.flatMap(l => placeRow(l) || []), ...(window.LBTabs.newEntity ? J.news.map(newRow) : [])];
    } else if (list === 'links') {
        rows = J.links.flatMap(l => placeRow(l, {via: l.via}) || []);
    } else {
        rows = browseRows(f);
    }
    listEl.replaceChildren(mk('ul', {class: 'pr-list'}, ...rows));
    if (typing) { bfIn.focus({preventScroll: true}); bfIn.setSelectionRange(...at); }
}

/* ---- Browse: the register, a place at a time, with a filter ----
   Opens at the country the entry is tied to (else the world). The list is the places one level inside the current place; a
   click on a name goes in, the + stages it. The filter narrows what is loaded at once, and from two letters asks the register
   inside the current place (GET /geo/find: exact name, prefix, contains; alternate names count; an ISO code jumps). */
const CHILD = {adm0: 'adm1', adm1: 'adm2', adm2: 'settlement'};
const PAGE = 60, FIND = 2;
let bf = '', bres = null, bextra = [], bshow = PAGE, bscoped = '', BT = 0;
const norm = t => String(t || '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[\W_]+/gu, ' ').trim();
const bfIn = mk('input', {class: 'bf-in', type: 'search', placeholder: 'Filter', 'aria-label': 'Filter', autocomplete: 'off', spellcheck: 'false'});
function homeScope() {                 // the country the entry is tied to: a country property, else any filled place
    if (!J) return '';
    const fs = [...J.fields].sort((x, y) => (y.kind === 'prop') - (x.kind === 'prop'));
    for (const f of fs) for (const v of f.values) { const cc = ccOf(v.key, v); if (cc) return 'iso3166:' + cc.toUpperCase(); }
    return '';
}
const bGo = key => { HI = -1; browseKey = key; bf = ''; bfIn.value = ''; bres = null; bextra = []; bshow = PAGE; clearTimeout(BT); paint(); };
function worldAt() {                   // the countries are already here: no round trip
    if (browseKey || !J || !J.world || !J.world.length) return false;
    browse = {key: '', name: 'World', level: '', up: [], places: J.world, child: 'adm0', asked: ''};
    return true;
}
async function loadBrowse() {
    if (J && bscoped !== BODY) { bscoped = BODY; browseKey = homeScope(); }
    const t = ++browseSeq, key = browseKey;
    if (!key && worldAt()) { paint(); return; }
    const j = await fetchJ(`/geo/within?key=${encodeURIComponent(key)}`);
    if (t !== browseSeq) return;
    browse = j ? {...j, asked: key} : {error: true, asked: key};
    paint();
}
function ask() {                       // the register, inside the current place, for what is typed
    clearTimeout(BT);
    const q = norm(bf), key = browseKey;
    if (q.length < FIND && !/^[a-z]{2,3}( ?[a-z0-9]{1,3})?$/i.test(bf.trim())) { bres = null; return; }
    BT = setTimeout(async () => {
        const j = await fetchJ(`/geo/find?key=${encodeURIComponent(key)}&q=${encodeURIComponent(bf.trim())}`);
        if (key !== browseKey || norm(bf) !== q || !j) return;
        bres = {...j, key, q}; paint();
    }, 180);
}
async function bMore(d, filtering) {
    const key = browseKey, have = filtering ? bres.places : [...d.places, ...bextra];
    const url = `/geo/find?key=${encodeURIComponent(key)}&q=${encodeURIComponent(filtering ? bf.trim() : '')}&skip=${filtering ? bres.places.filter(p => !p.jump).length : have.length}` + (filtering ? '' : `&level=${d.child}`);
    const j = await fetchJ(url);
    if (key !== browseKey || !j) return;
    const keys = new Set(have.map(p => p.key)), fresh = j.places.filter(p => !keys.has(p.key));
    if (filtering) bres = {...bres, places: [...bres.places, ...fresh], more: j.more};
    else { bextra = [...bextra, ...fresh]; browse = {...browse, more: j.more}; }
    paint();
}
/* AW2: the places one level in are a picker, not an always-open list: the Filter field opens a short dropdown (up/down to move,
   Enter to take the highlighted row, Escape to close); a click outside closes it */
let POPEN = false, HI = -1;
const popRows = () => [...listEl.querySelectorAll('.bf-pop > ul > li.pr')];
const hilite = i => {
    const r = popRows();
    HI = r.length ? (i + r.length) % r.length : -1;
    r.forEach((x, n) => x.classList.toggle('hi', n === HI));
    r[HI]?.scrollIntoView({block: 'nearest'});
};
bfIn.onfocus = () => { if (!POPEN) { POPEN = true; paint(); } };
document.addEventListener('mousedown', ev => { if (POPEN && !ev.target.closest('.bf-wrap')) { POPEN = false; HI = -1; paint(); } });
bfIn.oninput = () => { bf = bfIn.value; bres = null; bshow = PAGE; POPEN = true; HI = -1; ask(); paint(); };
bfIn.onkeydown = ev => {
    if (ev.key === 'Escape') { ev.stopPropagation(); if (bf) bGo(browseKey); else if (POPEN) { POPEN = false; HI = -1; paint(); } }
    else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); if (!POPEN) { POPEN = true; paint(); } hilite(HI + (ev.key === 'ArrowDown' ? 1 : -1)); }
    else if (ev.key === 'Enter') {
        const r = popRows()[HI];
        if (r) { ev.preventDefault(); r.click(); return; }
        const j = bres && bres.places[0]; if (j && j.jump) bGo(j.key);
    }
};
function browseRows(f) {
    if ((!browse || browse.asked !== browseKey) && !worldAt()) { loadBrowse(); return []; }
    if (browse.error) return [];
    const d = browse;
    const cc = (d.up || []).map(u => ccOf(u.key)).find(Boolean) || (d.level === 'adm0' ? ccOf(d.key) : '');
    const crumbs = [{key: '', name: 'World'}, ...(d.up || []), ...(d.key ? [{key: d.key, name: d.name, here: true}] : [])];
    const nav = mk('li', {class: 'pr-crumb'}, ...crumbs.flatMap((c, i) => [i ? mk('span', {}, '›') : null,
        c.here ? mk('b', {}, c.name) : Object.assign(mk('button', {type: 'button'}, c.name), {onclick: () => bGo(c.key)})]));
    const find = mk('li', {class: 'pr-find bf-wrap'}, bfIn);
    const pop = items => POPEN ? mk('li', {class: 'bf-wrap bf-pop-li'}, mk('div', {class: 'bf-pop', role: 'listbox'}, mk('ul', {class: 'pr-list'}, ...items))) : mk('li', {class: 'bf-wrap bf-pop-li', hidden: ''});
    const row = (p, level) => {
        const lead = {name: p.name, levels: [{level, key: p.key, name: p.name, chain: '', cc: ccOf(p.key) || cc}]};
        const drill = ['adm0', 'adm1', 'adm2'].includes(level) ? () => bGo(p.key) : null;
        return placeRow(lead, {drill, crumb: p.via ? p.via : p.in || ''}) || [];
    };
    const q = norm(bf);
    const quiet = (n, fn) => mk('li', {class: 'pr-more-row'}, Object.assign(mk('button', {type: 'button', class: 'bf-more'}, '+ more'), {onclick: fn}));
    if (!q) {
        const world = !d.key, all = world ? d.places : [...d.places, ...bextra];
        const items = world ? all.slice(0, bshow) : all;
        const more = world ? all.length > bshow : d.more;
        const here = d.key ? row({key: d.key, name: d.name}, d.level) : [];
        return [nav, find, pop([...here, ...items.flatMap(p => row(p, p.level || d.child)),
                ...(more ? [quiet(0, () => world ? (bshow += PAGE, paint()) : bMore(d, false))] : [])])];
    }
    const ready = bres && bres.key === browseKey && bres.q === q;
    const items = ready ? bres.places : d.places.filter(p => norm(p.name).includes(q)).slice(0, PAGE);
    return [nav, find, pop([...items.flatMap(p => row(p, p.level || d.child)), ...(ready && bres.more ? [quiet(0, () => bMore(d, true))] : [])])];
}

/* ---- the pop-up map ---- */
async function where() {
    const c = LB.CARDJ && LB.CARDJ.at;
    return c ? {box: [c[0], c[1], c[0], c[1]], name: ''} : {box: null, name: ''};
}
async function openMap(f, kind) {
    pendingDraw = {k: f.k, level: kind === 'point' ? 'point' : 'site'};
    LB.openMap({kind, role: f.id, aspect: f.label, ...(await where())});
}

/* ---- the entry card on the right: the row a staged value lands in ---- */
let marks = [];
function applyCard() {
    for (const m of marks) m();
    marks = [];
    if (document.getElementById('lb-secs').style.display === 'none') return;      // the New entity panel owns the card now
    const tb = document.querySelector('#lb-cardbody .infobox tbody');
    if (!tb || !J || !LB.FOCUS) return;
    const f = activeField();
    if (!f) return;
    const names = [f.label.toLowerCase(), ...(f.id === 'born' ? ['born'] : []), ...(f.id === 'nationality' ? ['citizenship'] : [])];
    const rowOf = () => [...tb.querySelectorAll('tr')].find(r => { const th = r.querySelector('th'); return th && names.includes(th.textContent.trim().toLowerCase()); });
    const st = stagedIn(f.k);
    let tr = rowOf();
    if (!tr) {
        if (!st.length) return;                  // only filled fields show: the row appears once a value is staged into it
        tr = mk('tr', {class: 'lg-ins'}, mk('th', {}, f.label), mk('td', {}, mk('span', {class: 'lg-nil'}, '—')));
        tb.append(tr);
        marks.push(() => tr.remove());
    }
    tr.classList.add('lg-target');
    marks.push(() => tr.classList.remove('lg-target'));
    const td = tr.querySelector('td');
    if (st.length && td) {
        const nil = td.querySelector('.lg-nil');
        if (nil) nil.hidden = true;
        const had = valuesOf(f.k).length || (!nil && td.textContent.trim());
        if (f.one && had) { td.classList.add('lg-old'); marks.push(() => td.classList.remove('lg-old')); }
        const adds = st.map(x => mk('span', {class: 'lg-new'}, flag(x.cc), x.name));
        td.append(...adds.flatMap((a, i) => [i || (!f.one && had) ? ', ' : ' ', a]));
        marks.push(() => { adds.forEach(a => a.remove()); if (nil) nil.hidden = false; });
    }
}
new MutationObserver(() => applyCard()).observe(document.getElementById('lb-cardbody'), {childList: true});

/* ---- drawing it all ---- */
function paint() {
    if (!J) { fieldsEl.replaceChildren(); tabsEl.replaceChildren(); listEl.replaceChildren(); return; }
    claimDraws();
    const ks = shownKeys();
    if (!ks.includes(active)) active = ks[0] || (defs().find(f => f.group === 'Suggested') || defs()[0] || {k: ''}).k;      // nothing filled: the first suggested field takes the picks, with no empty row
    drawFields();
    lists();
    applyCard();
}
async function load() {
    const b = LB.FOCUS;
    if (!b) { J = null; BODY = null; LOADING = null; ++SEQ; clearTimeout(TIMER); menu = false; paint(); return; }   // nothing in hand: an answer still coming is dropped, and the next entry asks afresh
    if (b !== BODY) { BODY = b; J = null; active = ''; list = ''; chose = false; menu = false; alt = ''; browse = null; browseKey = ''; bscoped = ''; bf = ''; bfIn.value = ''; bres = null; bextra = []; bshow = PAGE; paint(); }
    if (LOADING === b) return;
    LOADING = b;
    const t = ++SEQ;
    clearTimeout(TIMER);
    const j = await fetchJ(`/labelling/geo/${encodeURIComponent(b)}.json`);
    if (LOADING === b) LOADING = null;
    if (t !== SEQ || b !== LB.FOCUS) return;
    J = j && j.catalog ? j : null;
    paint();
    if (!J && (MISS[b] = (MISS[b] || 0) + 1) < 4) TIMER = setTimeout(() => { if (LB.FOCUS === b && !J) load(); }, 1200 * MISS[b]);      // a failed ask is asked again, not left blank
    if (J) delete MISS[b];
    if (J && J.pending) TIMER = setTimeout(() => { if (LB.FOCUS === b) load(); }, 1500);
}
document.addEventListener('click', ev => { if (menu && !ev.target.closest('.cb')) { menu = false; paint(); } });
/* Esc closes the open "+ Field" menu first, wherever the focus sits; the entry is put down only when nothing here is open */
document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && menu && !ev.defaultPrevented) { ev.preventDefault(); menu = false; paint(); wrap.querySelector('.fd-plus')?.focus(); } });
new MutationObserver(() => { if (J) paint(); }).observe(document.getElementById('lb-prev'), {childList: true});

card.redraw = () => { if (LB.FOCUS !== BODY || !J) load(); else paint(); };
card.tool = m => {
    const f = activeField();
    if (m === 'add') { menu = true; mq = ''; paint(); wrap.querySelector('.cb-q')?.focus(); }
    else if (m === 'find') { list = 'browse'; chose = true; paint(); loadBrowse(); }
    else if (f && f.kind === 'role') openMap(f, m === 'point' ? 'point' : null);
};
card.redraw();
return card;
};

/* PL1: where a post is held. The register picked from as Geography's Browse picks it (the same /geo/within and /geo/find, the same
   rows: name, level tag, what holds it, a + to take it), shown in the Post and Organization tabs under a line that says what the pick
   writes. window.LBTabs.placePick(LB).open(host, {head, onpick(place), onclose}) puts the picker in `host`; Esc or the x closes it. */
window.LBTabs.placePick = LB => {
    const {mk, ui, fetchJ, debounce} = LB;
    const LV = {adm0: 'Country', adm1: 'Adm1', adm2: 'Adm2', adm3: 'Adm3', settlement: 'City', site: 'Site'};
    const DEEP = ['adm0', 'adm1', 'adm2'];
    return {open(host, {head, onpick, onclose}) {
        let key = '', n = 0;
        const find = mk('input', {type: 'search', class: 'bf-in', placeholder: 'Filter', 'aria-label': 'Filter', autocomplete: 'off', spellcheck: 'false'});
        const close = mk('button', {type: 'button', class: 'lb-x', title: 'Close', 'aria-label': 'Close'}, ui('x'));
        const crumb = mk('nav', {class: 'pp-crumb', 'aria-label': 'Where you are'});
        const list = mk('ul', {class: 'pp-list'});
        const el = mk('div', {class: 'pp'}, mk('div', {class: 'pp-h'}, mk('span', {}, head), close), find, crumb, list);
        const shut = () => { el.remove(); onclose && onclose(); };
        close.onclick = shut;
        el.onkeydown = ev => { if (ev.key === 'Escape') { ev.stopPropagation(); shut(); } };
        const row = p => {
            const level = p.level || '';
            const add = Object.assign(mk('button', {type: 'button', class: 'pr-add', title: `Take ${p.name}`, 'aria-label': `Take ${p.name}`}, ui('plus')),
                                      {onclick: ev => { ev.stopPropagation(); onpick({key: p.key, name: p.name, level}); el.remove(); }});
            const li = mk('li', {class: 'pp-r'}, mk('span', {class: 'pp-n'}, p.name), mk('span', {class: 'lv'}, LV[level] || level),
                          mk('span', {class: 'pp-d'}, p.in || p.via || ''), add);
            li.onclick = DEEP.includes(level) ? () => go(p.key) : () => add.click();
            return li;
        };
        async function load() {
            const t = ++n, w = find.value.trim();
            const j = await fetchJ(w.length >= 2 ? `/geo/find?key=${encodeURIComponent(key)}&q=${encodeURIComponent(w)}` : `/geo/within?key=${encodeURIComponent(key)}`);
            if (t !== n) return;
            if (!j) { list.replaceChildren(); return; }
            if (w.length < 2) {
                const up = [{key: '', name: 'World'}, ...(j.up || []), ...(j.key ? [{key: j.key, name: j.name, here: true}] : [])];
                crumb.replaceChildren(...up.flatMap((c, i) => [i ? mk('span', {}, '›') : null,
                    c.here ? mk('b', {}, c.name) : Object.assign(mk('button', {type: 'button'}, c.name), {onclick: () => go(c.key)})]));
            } else crumb.replaceChildren();
            list.replaceChildren(...(j.places || []).map(p => row({...p, level: p.level || j.child || ''})));
        }
        const go = k => { key = k; find.value = ''; load(); };
        find.oninput = debounce(load, 180);
        host.append(el);
        load();
        find.focus({preventScroll: true});
        return el;
    }};
};
