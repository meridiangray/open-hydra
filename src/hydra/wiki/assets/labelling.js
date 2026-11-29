/* labelling.js — the Labelling page (designs D9 and D20, wiki/labelling.py): the Filter column of the views (viewside.js) over
   a list of entries on the left (one selected at a time, by click or arrow keys); in the middle one block with tabs (Geography, Organization, Post, Tags), the active card's clicks writing `kind:value` tokens
   (hydra/labels.py) into a held string, with the preview and Apply at its foot; on the right the focused entry's card
   (its infobox and relationships, each with a remove that previews a `drop:` token). Preview lists what every entry
   would get, with the standard code of what is written; Apply writes it. */
(() => {
const D = JSON.parse(document.getElementById('lb-data').textContent);
const N = D.nodes, LIVE = !!window.LB_LIVE;
const $ = id => document.getElementById(id);
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids.filter(k => k != null && k !== false));
    return x;
};
const svg = s => { const x = mk('span', {class: 'ico', 'aria-hidden': 'true'}); x.innerHTML = s || ''; return x; };
/* the few drawings the shipped icon set lacks (lucide, ISC), in the same stroke */
const DRAW = {check: '<path d="M20 6 9 17l-5-5"/>', plus: '<path d="M5 12h14"/><path d="M12 5v14"/>', search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
    star: '<path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>', 'arrow-up': '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>', 'arrow-down': '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>'};
const ui = n => svg(D.ui[n] || D.icons[n] || (DRAW[n] && `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${DRAW[n]}</svg>`));
const post = (route, data) => fetch(route, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(data)})
    .then(r => r.json().catch(() => ({error: `The wiki answered ${r.status}`})).then(j => { if (!r.ok || j.error) throw new Error(j.error || `The wiki answered ${r.status}`); return j; }));
const byTitle = (a, b) => N[a].t.localeCompare(N[b].t);
const debounce = (fn, ms = 220) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const store = (k, v) => { try { v === undefined ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch {} };
const fetchJ = u => fetch(u).then(r => r.ok ? r.json() : null).catch(() => null);

/* ---- the selection: one entry at a time ---- */
let FOCUS = null;
try { FOCUS = sessionStorage.getItem('lb:focus'); } catch {}
if (!N[FOCUS]) FOCUS = null;
const saveSel = () => store('lb:focus', FOCUS || undefined);
const chosen = () => FOCUS ? [FOCUS] : [];
const HAS = new Set(), LACK = new Set();
const FLAG = {place: ['p', 'Place', 'map-pin'], post: ['o', 'Post', 'network'], parent: ['a', 'Parent', 'building-2'], country: ['c', 'Country', 'globe']};
const passes = b => {
    const f = N[b].f || '';
    return [...HAS].every(k => f.includes(FLAG[k][0])) && [...LACK].every(k => !f.includes(FLAG[k][0]));
};
function flagChips() {
    const row = (title, set) => mk('section', {class: 'rp-set pick'}, mk('h3', {}, title),
        mk('div', {class: 'rp-chips'}, ...Object.entries(FLAG).map(([k, [, label, ic]]) => {
            const b = mk('button', {type: 'button', 'aria-pressed': String(set.has(k)), title: label}, ui(ic), mk('span', {class: 'rp-l'}, label));
            b.onclick = () => { set.has(k) ? set.delete(k) : set.add(k); side.redraw(); drawList(); };
            return b;
        })));
    return [row('Has', HAS), row('Lacks', LACK)];
}
/* the right rail (viewside.js), as on every page: its list holds the entries the Filter (and Has / Lacks) keeps; its Find, a row or
   the list's arrows put one in hand */
const toolEntity = () => FOCUS ? {b: FOCUS, t: N[FOCUS].t, s: N[FOCUS].s} : null;
const toolFit = e => D.geoTools?.fit[e.s] || null;
const side = HydraSide({el: document.querySelector('.vside'), key: 'lb:filter', nodes: N, links: [], sets: D.sets, conf: D.conf,
    colour: () => '#888', title: b => N[b]?.t, onclose: () => deselect(), onchange: () => drawList(), onreset: () => { HAS.clear(); LACK.clear(); }, extra: flagChips,
    list: (b, shows) => shows(b) && passes(b), onfeature: f => focus(f.b, true),
    /* L6b: the geo Tools tab (geotools.js) with no map here: a tile that needs a click opens the pop-up map (openTools) */
    tools: D.geoTools && window.HydraTools ? {kinds: D.geoTools.kinds, archetypes: D.geoTools.archetypes, icons: D.geoTools.icons, roles: D.geoTools.roles, levels: D.geoTools.levels, edit: true, sketch: false,
        fit: toolFit, selected: toolEntity, launch: id => openTools(id)} : undefined});

/* ---- the list: the rail's own (viewside.js) ---- */
const drawList = () => side.list();
/* B54: what is staged belongs to the entry it was staged on: another entry in hand starts with its own (empty, or the one left there), and
   the fields, preview and Apply follow it, never writing one entry's tokens onto the next */
const STAGE = new Map();
function restage(b) {
    if (FOCUS) STAGE.set(FOCUS, cmd.value.trim().startsWith('drop:') ? '' : cmd.value);
    cmd.value = (b && STAGE.get(b)) || '';
    if (cards.tag) cards.tag.redraw();
}
function focus(b, keep) { if (b !== FOCUS) restage(b); FOCUS = b; CARDJ = NOCARD; saveSel(); side.mark(b); side.tools?.refresh(); drawCard(); drawCards(); drawTabs(); preview(); carry(); remember('focus'); }
/* nothing in hand: the card's Close and Esc leave the middle empty, with no entry's fields, sources or tab left in it */
function deselect() { if (!FOCUS) return; restage(null); FOCUS = null; CARDJ = NOCARD; CARD++;   /* an answer still on its way for the entry put down is not drawn */ saveSel(); side.tools?.refresh(); drawCard(); drawCards(); drawTabs(); preview(); carry(); remember('focus'); }
/* the action button (act.js): the entry in hand, and the place tools in its rail, each opening its panel in Geography */
function carry() {
    window.HydraAct?.carry(FOCUS ? {b: FOCUS, t: N[FOCUS].t, k: N[FOCUS].k, face: side.typeIcon(N[FOCUS].s),
                                    acts: [{ic: ui('wiki-w'), label: 'Open in the wiki', href: `/e/${encodeURIComponent(FOCUS)}`}]} : null);
}
/* AW7: Add a place, Find a place and Draw belong to the Atlas (geomap.js); Labels' rail keeps only Rename, Find an entity and the entry's links */
window.HydraAct?.tools([]);

/* ---- the entry card ---- */
const cardEl = $('lb-card'), cardBody = $('lb-cardbody'), cardHead = $('lb-cardhead');
const wide = matchMedia('(min-width: 1180px)');
wide.addEventListener('change', () => { cardEl.open = wide.matches; });
cardEl.open = wide.matches;
let CARD = 0;
const NOCARD = {places: [], at: null, affil: [], holds: [], fits: [], owns: [], evts: [], kin: {}, grand: []};
let CARDJ = NOCARD;
/* one card failing to redraw (a post held in a body this page does not list, a data row missing a field) never leaves the cards after it empty */
const redrawCards = () => { for (const [k, c] of Object.entries(cards)) { try { c.redraw && c.redraw(); } catch (e) { console.error(`card ${k}:`, e); } } };
/* AU2 (owner 2026-11-20: "we are accidentally creating two windows here ... the one in the filter/selected panel should
   remain the sole infobox with everything in it"): the entry's whole infobox and its links are drawn in the right column's
   Selected card; the middle card is left to the New entity panel's preview (labnew.js), which moves the body back there */
function drawCard() {
    cardHead.textContent = FOCUS ? N[FOCUS].t : 'Entity';
    cardEl.hidden = true;
    if (!FOCUS) { cardEl.append(cardBody); side.clear(); cardBody.replaceChildren(); CARDJ = NOCARD; redrawCards(); return; }
    cardBody.replaceChildren();
    side.card({b: FOCUS, t: N[FOCUS].t, k: N[FOCUS].k, s: N[FOCUS].s, full: true, extra: [cardBody]});
    const t = ++CARD;
    fetchJ(`/labelling/card/${encodeURIComponent(FOCUS)}.json`).then(j => {
        if (t !== CARD) return;
        CARDJ = {...NOCARD, ...(j || {})};
        redrawCards();
        if (!j) { cardBody.replaceChildren(mk('p', {class: 'lb-err'}, 'This entity has no card.')); return; }
        const info = mk('div', {class: 'lb-info'});
        info.innerHTML = j.info;
        /* the card's own head already shows the name, the picture and the type */
        info.querySelectorAll('caption, td.img, td.type').forEach(x => (x.closest('tr') || x).remove());
        info.querySelectorAll('sup').forEach(x => x.remove());
        info.querySelectorAll('tr').forEach(tr => {                       // a remove beside each value the entry's own records hold
            const th = tr.querySelector('th'), td = tr.querySelector('td');
            const rows = th && td && j.props[th.textContent.trim()];
            if (rows) rows.forEach(r => td.append(removeBtn(r.token, `Remove ${r.text}`)));
        });
        /* BD4: the relations are the Selected card's shared groups (viewside.js), each row with its remove */
        side.groups(j.groups.map(g => ({label: g.name, rows: g.rows.map(r => ({html: r.html, note: r.meta, s: r.s,
            remove: {title: 'Remove', onclick: () => { cmd.value = r.token; preview(); }}}))})));
        const gEl = name => [...document.querySelectorAll('.vs-sel .sc-group')].find(x => x.dataset.g === name);
        /* AW5: a chip for each part (Properties, then the groups), to fold it away; a long Family starts folded, the choice kept per browser */
        let hid = {};
        try { hid = JSON.parse(hydraPrefs.get('hydra-lb-fold') || '{}') || {}; } catch {}
        const parts = [['Properties', info, info.querySelectorAll('tr').length], ...j.groups.map(g => [g.name, {set hidden(v) { const e = gEl(g.name); if (e) e.hidden = v; }}, g.rows.length])];
        const chips = mk('div', {class: 'lb-fold', role: 'group', 'aria-label': 'Show'});
        for (const [name, el, n] of parts) {
            if (!n) continue;
            let off = name in hid ? !!hid[name] : (name === 'Family' && n > 6);
            const c = mk('button', {type: 'button', class: 'lb-fc'}, name);
            const apply = () => { el.hidden = off; c.setAttribute('aria-pressed', String(!off)); };
            c.onclick = () => { off = !off; apply(); try { hid[name] = off; hydraPrefs.set('hydra-lb-fold', JSON.stringify(hid)); } catch {} };
            apply();
            chips.append(c);
        }
        cardBody.replaceChildren(...[parts.filter(x => x[2]).length > 1 ? chips : null, info].filter(Boolean));
    });
}
function removeBtn(token, title) {
    const b = mk('button', {type: 'button', class: 'lb-x', title, 'aria-label': title}, ui('x'));
    b.onclick = () => { cmd.value = token; preview(); };
    return b;
}

/* ---- the staged tokens (no visible box) ---- */
const cmd = {value: ''};
const entries = chosen;
const PIECE = /[a-z]+:(?:"[^"]*"|[^\s"])+/g;
const pieces = () => cmd.value.match(PIECE) || [];
const tgt = v => v.slice(v.lastIndexOf('@') + 1);
const linkOf = v => (v.match(/link=(\w+)/) || [, ''])[1];
const sameSlot = (a, b) => {
    const [ka, va] = [a.split(':')[0], a.slice(a.indexOf(':') + 1)], [kb, vb] = [b.split(':')[0], b.slice(b.indexOf(':') + 1)];
    if (ka !== kb) return false;
    if (ka === 'tag') return va.replace(/^[a-z]+@/, '') === vb.replace(/^[a-z]+@/, '');
    if (ka === 'draw' || ka === 'drop') return va === vb;                   // a drawn shape and a removal are each their own
    if (ka === 'post') return tgt(va) === tgt(vb);                          // the same position again replaces the dates
    if (ka === 'org') return tgt(va) === tgt(vb) && linkOf(va) === linkOf(vb);
    if (ka === 'own') return tgt(va) === tgt(vb) && /dir=by/.test(va) === /dir=by/.test(vb) && (va.match(/from=([\d-]+)/) || [])[1] === (vb.match(/from=([\d-]+)/) || [])[1];
    if (ka === 'evt') return tgt(va) === 'new' ? va === vb : tgt(va) === tgt(vb);
    if (ka === 'kin') return tgt(va) === tgt(vb);
    if (ka === 'place' && /^"on=/.test(va)) return va.match(/on=([^;"]*)/)[1] === (vb.match(/on=([^;"]*)/) || [])[1];     // where a post is held: one place per position
    if (ka === 'place') {                                  // one place per one-value aspect; elsewhere only the same place is the same slot
        const r = v => (v.match(/^([a-z]+)@/) || [, ''])[1], val = v => v.replace(/^[a-z]+@/, '');
        return r(va) === r(vb) && (ONE.has(r(va)) || val(va) === val(vb));
    }
    return va === vb;
};
function put(tok, quiet) {
    const rest = pieces().filter(p => !sameSlot(p, tok));
    cmd.value = [...rest, tok].join(' ');
    if (cards.tag) cards.tag.redraw();
    if (!quiet) preview();
}
const ONE = new Set(['born', 'died', 'buried', 'seat', 'event', 'country', 'nationality']);
const q = v => /\s/.test(v) ? `"${v}"` : v;

/* ---- the preview and Apply ---- */
let SOURCE = '', tick = 0;
const prev = $('lb-prev');
function sync() { if (prev.dataset.on) preview(); }
function preview() {
    const who = entries();
    drawTabs();
    if (!cmd.value.trim() || !who.length) { prev.hidden = true; prev.dataset.on = ''; prev.replaceChildren(); APPLY.hidden = true; return; }
    const t = ++tick;
    prev.hidden = false; prev.dataset.on = '1';
    post('/labelling/preview', {entries: who, tokens: cmd.value, source: SOURCE || null, shapes: shapesFor()})
        .then(j => { if (t === tick) drawPreview(j, who); }, err => { if (t === tick) prev.replaceChildren(mk('p', {class: 'lb-err', role: 'alert'}, err.message)); });
}
/* the kept source a fact cites: any source of the archive, the ones this entry's records cite first, and a way to keep a new one by its address */
let ADDING = false, SRCURL = '', SRCERR = '';
function sourcePicker(list) {
    const mine = list.filter(s => s.cited_by.length), rest = list.filter(s => !s.cited_by.length);
    /* V3 (owner 2026-11-19): no "Pick a kept source": what a fact rests on is chosen at once. "Sourceless" and "Assumed" sit
       beside the kept sources; they are never shown with the fact, but the history step and the collection keep them */
    if (!SOURCE) { SOURCE = mine.length ? mine[0].id : '~sourceless'; setTimeout(preview); }
    /* the shared picker: states first, then the kept sources (the ones this entry cites first, as the server sorts them) */
    const sel = window.SourcePick.create({sources: list, value: SOURCE, onchange: v => { SOURCE = v; preview(); }}).el;
    const more = Object.assign(mk('button', {type: 'button', class: 'lt-ghost'}, '+ add a source'), {onclick: () => { ADDING = !ADDING; SRCERR = ''; preview(); }});
    const row = mk('div', {class: 'lb-srcrow'}, sel, ...(LIVE ? [more] : []));
    if (!ADDING || !LIVE) return row;
    const url = mk('input', {type: 'url', class: 'lb-srcurl', placeholder: 'https://…', 'aria-label': 'Address of the page', value: SRCURL});
    url.oninput = () => { SRCURL = url.value; };
    const keep = mk('button', {type: 'button', class: 'lt-addbtn'}, 'Keep');
    const go = () => {
        if (!url.value.trim()) return url.focus();
        keep.disabled = true; url.disabled = true;
        post('/labelling/source', {url: url.value.trim()}).then(j => { SOURCE = j.id; ADDING = false; SRCURL = ''; SRCERR = ''; preview(); },
            err => { SRCERR = err.message; keep.disabled = false; url.disabled = false; err$.textContent = SRCERR; });
    };
    const err$ = mk('p', {class: 'lb-err', role: 'alert'}, SRCERR);
    keep.onclick = go;
    url.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); go(); } };
    return mk('div', {class: 'lb-srcbox'}, row, mk('div', {class: 'lb-srcrow'}, url, keep), err$);
}
function drawPreview(j, who) {
    const kids = [];
    if (j.needs_source) kids.push(sourcePicker(j.sources));
    for (const e of j.entries) {
        if (j.entries.length > 1) kids.push(mk('h4', {}, e.title));
        kids.push(mk('ul', {class: 'lb-lines'}, ...e.rows.map(r => mk('li', {class: r.ok ? '' : 'bad', title: r.token + (r.ok && r.wd ? ' · ' + r.wd : '')},
            mk('span', {}, r.ok ? r.line : r.error), r.ok && r.warn ? mk('small', {class: 'lb-warn'}, r.warn) : null))));
    }
    for (const m of j.errors || []) if (!j.entries.some(e => e.rows.some(r => !r.ok))) kids.push(mk('p', {class: 'lb-err', role: 'alert'}, m));
    if (LIVE) {
        APPLY.hidden = false;
        APPLY.disabled = !j.ok;
        APPLY.onclick = () => {
            APPLY.disabled = true;
            post('/labelling/apply', {entries: who, tokens: cmd.value, source: SOURCE || null, shapes: shapesFor()})
                .then(() => { cmd.value = ''; SOURCE = ''; location.reload(); },
                      err => { APPLY.disabled = false; prev.append(mk('p', {class: 'lb-err', role: 'alert'}, err.message)); });
        };
    }
    prev.replaceChildren(...kids);
}
/* V2 (owner 2026-11-19): Apply sits at the right end of the tab row, shown while something is staged; the staged lines and
   the source stay at the foot of the block */
const APPLY = mk('button', {type: 'button', class: 'lb-apply lb-apply-top', hidden: ''}, 'Apply');

/* ---- the cards ---- */
const secs = $('lb-secs');
const sec = (kind, title, ...kids) => mk('section', {class: 'lb-sec', 'data-kind': kind}, mk('h2', {}, title), mk('div', {class: 'lb-sb'}, ...kids));
const field = (ph, label) => mk('input', {type: 'search', placeholder: ph, 'aria-label': label || ph, autocomplete: 'off'});
const chipBtn = (label, ic, fn, extra = {}) => { const b = mk('button', {type: 'button', class: 'lb-chip', ...extra}, ic ? ui(ic) : null, label); b.onclick = fn; return b; };
const label = t => mk('h3', {class: 'lt-label'}, t);
/* a row of chips: the wiki's own chip row (rp-chips), one pressed at a time or any number */
const chipRow = (items, pressed, pick) => mk('div', {class: 'rp-set pick lt-chips'}, mk('div', {class: 'rp-chips'}, ...items.map(([k, l, title]) => {
    const b = mk('button', {type: 'button', 'aria-pressed': String(pressed(k)), title}, mk('span', {class: 'rp-l'}, l));
    b.onclick = () => pick(k);
    return b;
})));
const holdsOf = b => CARDJ.holds.filter(h => h.b === b);
const span = (a, b) => [a, b].filter(Boolean).join(' – ');

/* Geography: the Atlas's three place tools as three panels (owner, 2026-11-19), the action button's rail opening the same:
     Add a place   the entry's aspects as the Atlas lists them; one picked opens Find a place for it
     Find a place  the aspect, one search over the register and the archive's places (/labelling/places), "From its title",
                   the register browsed (/geo/within, the Atlas picker's markup: gp-crumb, gp-list, gp-row, gp-pick, gp-in)
                   when nothing is typed, an exact point on the pop-up map, and coordinates
     Draw          the pop-up map with the Atlas's own drawing (assets/geodraw.js)
   then the entry's places with a star and a remove. What is picked is staged in the box, as everything here is. */
let SHAPES = {}, SEQ = 0;
const shapesFor = () => Object.fromEntries(pieces().filter(p => p.startsWith('draw:')).map(p => p.slice(5)).filter(k => SHAPES[k]).map(k => [k, SHAPES[k]]));
function geoCard() {
    const roleOf = r => D.roles.find(x => x.id === r) || {id: r, label: r};
    const aspects = () => [...new Set([...(FOCUS ? D.aspects[N[FOCUS].s] || [] : []), 'country'])];
    const linked = mk('ul', {class: 'lb-linked'});
    const chips = mk('div', {});
    let role = '', cur = '', data = null, picked = null, mode = 'find';
    const find = field('Find a place…', 'Find a place');
    const list = mk('div', {class: 'lb-geo'});
    const lat = mk('input', {type: 'text', placeholder: 'Latitude', inputmode: 'decimal', 'aria-label': 'Latitude'});
    const lon = mk('input', {type: 'text', placeholder: 'Longitude', inputmode: 'decimal', 'aria-label': 'Longitude'});
    const tok = v => `place:${role ? role + '@' : ''}${q(v)}`;
    const country = () => role === 'country';
    const lv = l => ({adm0: 'Country', adm1: 'Region', adm2: 'District', settlement: 'Town'}[l] || '');
    const aspLabel = r => r === 'country' && FOCUS && N[FOCUS].s === 'Person' ? 'Nationality' : roleOf(r).label;
    const tool = (m, ic, text) => Object.assign(mk('button', {type: 'button', class: 'lt-tool', 'data-m': m, title: text, 'aria-label': text}, ui(ic)),
                                                {onclick: () => m === 'draw' ? drawMap() : m === 'point' ? pointMap() : setMode(m)});
    const tools = mk('div', {class: 'lt-tools', role: 'toolbar', 'aria-label': 'Place tools'},
                     tool('add', 'map-pin', 'Add a place'), tool('find', 'search', 'Find a place'), tool('draw', 'target', 'Draw a feature'),
                     tool('point', 'crosshair', 'An exact point'));
    const addPane = mk('div', {class: 'lt-pane'}), findPane = mk('div', {class: 'lt-pane'});
    function setMode(m, quiet) {
        mode = m;
        tools.querySelectorAll('.lt-tool').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.m === mode)));
        addPane.hidden = mode !== 'add';
        findPane.hidden = mode !== 'find';
        if (mode === 'find' && !quiet) find.focus({preventScroll: true});
    }
    function draw() {
        const had = role;
        if (!aspects().includes(role)) role = aspects()[0];
        const ri = r => ui(roleOf(r).icon || 'map-pin');
        const have = new Set(CARDJ.places.map(s => s.role));
        addPane.replaceChildren(mk('ul', {class: 'gp-roles'}, ...aspects().map(r => mk('li', {}, Object.assign(
            mk('button', {type: 'button', class: 'gp-role' + (have.has(r) ? ' have' : '') + (r === role ? ' on' : '')}, ri(r), aspLabel(r)),
            {onclick: () => { if (r !== role) { role = r; picked = null; cur = ''; draw(); load(); } setMode('find'); }})))));
        chips.replaceChildren(mk('div', {class: 'gp-head'}, ri(role), mk('b', {}, aspLabel(role)), mk('span', {class: 'grow'}),
            Object.assign(mk('button', {type: 'button', class: 'lt-ghost'}, 'Another aspect…'), {onclick: () => setMode('add')})));
        linked.replaceChildren(...(CARDJ.places.length ? [label('Where it is')] : []), ...CARDJ.places.map(s => {
            const li = mk('li', {}, mk('span', {class: 'lb-sn'}, s.primary ? Object.assign(ui('star'), {title: 'Primary place'}) : null, s.name), mk('small', {}, s.label));
            li.append(removeBtn(s.token, `Remove ${s.name}`));
            return li;
        }));
        mapBtns.hidden = !(D.map && D.draw && LIVE && FOCUS) || country();
        tools.querySelector('[data-m=draw]').disabled = !(D.map && D.draw && LIVE && FOCUS);
        tools.querySelector('[data-m=point]').disabled = !(D.map && D.draw && LIVE && FOCUS) || country();
        if (had !== role) { cur = ''; if (list.children.length) load(); }
    }
    const row = c => mk('li', {class: 'gp-row'},
        Object.assign(mk('button', {type: 'button', class: 'gp-pick', title: c.chain || c.name}, mk('span', {class: 'gp-n'}, c.name), mk('small', {}, c.chain && c.chain !== c.name ? c.chain.replace(c.name + ' · ', '') : lv(c.level))),
                      {onclick: () => { picked = c; put(tok(country() && c.reg ? c.reg : c.key)); }}),
        c.level === 'settlement' || c.level === '' || country() || !c.key.includes(':') ? null
            : Object.assign(mk('button', {type: 'button', class: 'gp-in', 'aria-label': `Places inside ${c.name}`, title: `Inside ${c.name}`}, '›'),
                            {onclick: () => { find.value = ''; cur = c.key; load(); }}));
    let n = 0;
    async function load() {
        const t = ++n, w = find.value.trim();
        if (w.length >= 2) {
            list.replaceChildren(mk('span', {class: 'lb-wait', role: 'status', 'aria-label': 'Searching'}));
            const j = (await fetchJ(`/labelling/places?q=${encodeURIComponent(w)}`)) || [];
            if (t !== n) return;
            const rows = j.filter(p => !country() || p.level === 'adm0');
            list.replaceChildren(rows.length ? mk('ul', {class: 'gp-list'}, ...rows.map(row)) : mk('p', {class: 'lb-none'}, 'No place of that name.'));
            return;
        }
        data = await fetchJ(`/geo/within?key=${encodeURIComponent(country() ? '' : cur)}`);
        if (t !== n) return;
        if (!data) { list.replaceChildren(mk('p', {class: 'lb-err'}, 'The place register is not installed.')); return; }
        if (!cur && data.level === 'settlement' && data.up.length) { cur = data.up[data.up.length - 1].key; return load(); }
        const above = [...(data.key ? [data.name] : []), ...data.up.map(u => u.name).reverse()];
        const crumbs = [{key: '', name: 'World'}, ...(country() ? [] : data.up), ...(data.key && !country() ? [{key: data.key, name: data.name, here: true}] : [])];
        list.replaceChildren(
            mk('nav', {class: 'gp-crumb', 'aria-label': 'Where you are'}, ...crumbs.flatMap((c, i) => [i ? mk('span', {class: 'gp-sep'}, '›') : null,
                c.here ? mk('b', {}, c.name) : Object.assign(mk('button', {type: 'button'}, c.name), {onclick: () => { cur = c.key; load(); }})])),
            mk('ul', {class: 'gp-list'}, ...(data.key && !country() ? [row({key: data.key, name: data.name, level: data.level, chain: [data.name, ...data.up.map(u => u.name).reverse()].join(' · ')})] : []), ...data.places.map(p => row({...p, chain: [p.name, ...above].join(' · ')}))));
    }
    find.oninput = debounce(load);
    const addPt = chipBtn('A point here', null, () => { if (lat.value && lon.value) put(tok(`${lat.value.trim()},${lon.value.trim()}`)); });
    const auto = chipBtn('From its title', null, () => put(`place:${role}@auto`), {title: 'The register\'s candidate for each title'});
    /* the two pop-ups, centred on the place picked, else on the entry's own place */
    const where = async () => {
        const key = picked && picked.key.includes(':') ? (picked.reg || picked.key) : picked && picked.reg;
        const g = key ? await fetchJ(`/geo/shape?key=${encodeURIComponent(key)}`) : null;
        return g ? {box: bbox(g), name: picked.chain} : CARDJ.at ? {box: [CARDJ.at[0], CARDJ.at[1], CARDJ.at[0], CARDJ.at[1]], name: ''} : {box: null, name: ''};
    };
    const drawMap = async () => openMap({kind: null, role, aspect: aspLabel(role), ...(await where())});
    const pointMap = async () => openMap({kind: 'point', role, aspect: aspLabel(role), ...(await where())});
    const mapBtns = mk('div', {class: 'lt-maps', hidden: ''});
    const coords = mk('details', {class: 'lb-lad'}, mk('summary', {}, 'Coordinates'), mk('div', {class: 'lb-row2'}, lat, lon, addPt));
    findPane.append(chips, mk('div', {class: 'lt-search'}, find, auto), list, mapBtns, coords);
    const card = sec('geo', 'Geography', tools, addPane, findPane, linked);
    card.redraw = draw;
    card.tool = m => m === 'draw' ? drawMap() : m === 'point' ? pointMap() : setMode(m);
    draw();
    setMode('find', true);
    load();
    return card;
}
const bbox = g => {
    let w = 180, s = 90, e = -180, n = -90;
    const walk = c => typeof c[0] === 'number' ? (w = Math.min(w, c[0]), e = Math.max(e, c[0]), s = Math.min(s, c[1]), n = Math.max(n, c[1])) : c.forEach(walk);
    walk(g.coordinates || []);
    return e < w ? null : [w, s, e, n];
};

/* ---- the pop-up map: the Atlas's basemap and the Atlas's drawing (geodraw.js, terra-draw), staging what is drawn ---- */
const rad = Math.PI / 180;
function readout(g) {
    if (!g) return '';
    const pts = [];
    const walk = c => typeof c[0] === 'number' ? pts.push(c) : c.forEach(walk);
    walk(g.coordinates);
    if (g.type.endsWith('Point')) return g.type === 'Point' ? `${pts[0][1].toFixed(4)}, ${pts[0][0].toFixed(4)}` : `${pts.length} points`;
    const leg = (a, b) => Math.hypot((b[0] - a[0]) * rad * Math.cos((a[1] + b[1]) / 2 * rad), (b[1] - a[1]) * rad) * 6371;
    if (g.type.endsWith('LineString')) {
        const parts = g.type === 'LineString' ? [g.coordinates] : g.coordinates;
        const km = parts.reduce((t, l) => t + l.slice(1).reduce((u, c, i) => u + leg(l[i], c), 0), 0);
        return km < 1 ? `${Math.round(km * 1000)} m` : `${km.toFixed(km < 10 ? 2 : 1)} km`;
    }
    const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates;
    const km2 = polys.reduce((t, rings) => t + rings.reduce((u, ring, k) => {
        const lat0 = ring[0][1] * rad;
        const a = Math.abs(ring.slice(1).reduce((v, c, i) => v + (ring[i][0] * rad * Math.cos(lat0)) * (c[1] * rad) - (c[0] * rad * Math.cos(lat0)) * (ring[i][1] * rad), 0) / 2) * 6371 * 6371;
        return u + (k ? -a : a);
    }, 0), 0);
    return km2 < 1 ? `${Math.round(km2 * 1e6).toLocaleString()} m²` : `${km2.toFixed(km2 < 100 ? 2 : 0)} km²`;
}
/* the pop-up's map: the Atlas's basemap, the reader's own choice of it (Atlas, Streets, Satellite, Hybrid, None; satellite tiles are the Atlas's /geo/imagery),
   restyled by the light/dark switch while open. `up` is filled as it goes (map, stop) so the window's close can always take it down; false when closed meanwhile */
async function mapUp(mapEl, box, up, closed) {
    const cfg = D.map;
    const [ml, bm, gm, gd] = await Promise.all([import(cfg.vendor + '/maplibre-gl.mjs'), import(cfg.vendor + '/basemaps.mjs'), import('hydra-asset:geomap.js'), import('hydra-asset:geodraw.js')]);
    if (closed()) return false;
    const look3 = cfg;                                   // cfg.imagery comes from the server (geomap.imagery), as the Atlas's does
    const map = up.map = new ml.Map({container: mapEl, style: gm.style(look3, bm), attributionControl: {compact: true}, center: box ? [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] : [20, 25],
                                     zoom: box ? 6 : 1.6, maxZoom: 19, dragRotate: false, pitchWithRotate: false});
    /* the light/dark switch (data-mode or data-theme on <html>, or the system's) restyles the map while it is open, as the Atlas's does; geodraw puts its layers back on style.load */
    const root = document.documentElement, look = () => `${root.dataset.mode || ''}|${root.dataset.theme || ''}|${matchMedia('(prefers-color-scheme: dark)').matches}`;
    let seen = look();
    const swap = () => { if (look() === seen || closed() || !map) return; seen = look(); map.setStyle(gm.style(look3, bm), {diff: false}); map.once('style.load', () => gm.basemap(map, look3, bm)); };
    const mo = new MutationObserver(swap), mq = matchMedia('(prefers-color-scheme: dark)');
    mo.observe(root, {attributes: true, attributeFilter: ['data-mode', 'data-theme']});
    mq.addEventListener('change', swap);
    up.stop = () => { mo.disconnect(); mq.removeEventListener('change', swap); };
    map.addControl(new ml.NavigationControl({showCompass: false}), 'top-right');
    map.addControl(new ml.ScaleControl({unit: 'metric'}), 'bottom-left');
    map.touchZoomRotate.disableRotation();
    if (box) gm.fit(map, [[box[0], box[1]], [box[2], box[3]]], 9);
    await new Promise(r => map.loaded() ? r() : map.once('load', r));
    if (closed()) return false;
    gm.basemap(map, look3, bm);
    return {ml, gm, gd, map, look3};
}
/* L6b (geo-functions.md §4.1 #10): a Tools-tab tile that needs a click opens the pop-up map with the same grid in its side panel (geotools.js, mounted again here
   with the map). The entry is the one in hand; the click places the point or shape; the card (geopick.js) is in the side panel with its Save; Save reads the page again (as Apply does), the entry still in hand,
   Geography's fields then showing the new place. Esc: the card, then the tool, then the window. */
async function openTools(id) {
    const G = D.geoTools;
    if (MAPOPEN || !G || (!FOCUS && !id.startsWith('n:'))) return;           // a new place needs no entry in hand
    const title = FOCUS ? N[FOCUS].t : 'New';
    const opener = document.activeElement;
    let tools = null, closed = false;
    const up = {};
    const mapEl = mk('div', {class: 'lb-mm-map'});
    const pane = mk('div', {class: 'lb-mm-pick'});
    const dlg = mk('div', {class: 'lb-mm tools', role: 'dialog', 'aria-modal': 'true', 'aria-label': title, tabindex: '-1'},
        mk('div', {class: 'lb-mm-hd'}, mk('b', {}, title),
           Object.assign(mk('button', {type: 'button', class: 'lb-x lb-mm-x', 'aria-label': 'Close', title: 'Close'}, ui('x')), {onclick: () => close()})),
        mk('div', {class: 'lb-mm-body'}, pane, mapEl));
    const scrim = mk('div', {class: 'lb-scrim'});
    document.body.append(scrim, dlg);
    MAPOPEN = dlg;
    const onkey = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); close(); } };
    document.addEventListener('keydown', onkey, true);
    function close() {
        if (closed) return;
        closed = true;
        document.removeEventListener('keydown', onkey, true);
        try { tools?.dispose(); } catch {}
        try { up.stop?.(); } catch {}
        try { up.map?.remove(); } catch {}
        scrim.remove(); dlg.remove();
        MAPOPEN = null;
        try { opener?.focus(); } catch {}
    }
    scrim.onclick = () => close();
    dlg.focus();
    try {
        const at = CARDJ.at;
        const g = await mapUp(mapEl, at ? [at[0], at[1], at[0], at[1]] : null, up, () => closed);
        if (!g) return;
        tools = window.HydraTools.mount({pane, map: g.map, ml: g.ml, vendor: D.map.vendor, icons: G.icons, kinds: G.kinds, archetypes: G.archetypes, roles: G.roles, levels: G.levels, edit: true,
                                         sketch: false, fit: toolFit, selected: toolEntity, saved: () => location.reload()});   // as Apply: the page is a snapshot of the build, so it is read again, the entry still in hand
        await tools.pick(id);
    } catch (err) {
        console.warn('pop-up map:', err);
        if (!closed) mapEl.replaceChildren(mk('p', {class: 'lb-err'}, 'The map could not be drawn.'));
    }
}
let MAPOPEN = null;
async function openMap({kind, role, aspect, box, name}) {
    if (MAPOPEN) return;
    const opener = document.activeElement;
    const cfg = D.map;
    let handle = null, shape = null, closed = false;
    const up = {};
    const hdTitle = mk('b', {}, `${aspect} · ${kind === 'point' ? 'exact point' : 'draw a feature'}`);
    const pick = mk('div', {class: 'lb-mm-pick'});
    const mapEl = mk('div', {class: 'lb-mm-map'});
    const nameIn = mk('input', {type: 'text', class: 'lb-mm-name', placeholder: 'Name', 'aria-label': 'Name'});
    const read = mk('span', {class: 'lb-mm-read'});
    const use = mk('button', {type: 'button', class: 'lb-apply', disabled: ''}, 'Use this');
    const cancel = mk('button', {type: 'button', class: 'lt-ghost'}, 'Cancel');
    const dlg = mk('div', {class: 'lb-mm', role: 'dialog', 'aria-modal': 'true', 'aria-label': hdTitle.textContent, tabindex: '-1'},
        mk('div', {class: 'lb-mm-hd'}, hdTitle, name ? mk('span', {class: 'lb-mm-near'}, `near ${name}`) : null,
           Object.assign(mk('button', {type: 'button', class: 'lb-x lb-mm-x', 'aria-label': 'Close', title: 'Close'}, ui('x')), {onclick: () => close()})),
        mk('div', {class: 'lb-mm-body'}, pick, mapEl),
        mk('div', {class: 'lb-mm-ft'}, nameIn, read, mk('span', {class: 'grow'}), cancel, use));
    const scrim = mk('div', {class: 'lb-scrim'});
    document.body.append(scrim, dlg);
    MAPOPEN = dlg;
    const onkey = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); close(); } };
    document.addEventListener('keydown', onkey, true);
    function close() {
        if (closed) return;
        closed = true;
        document.removeEventListener('keydown', onkey, true);
        try { handle?.close(false); } catch {}
        try { up.stop?.(); } catch {}
        try { up.map?.remove(); } catch {}
        scrim.remove(); dlg.remove();
        MAPOPEN = null;
        try { opener?.focus(); } catch {}
    }
    scrim.onclick = () => close();
    cancel.onclick = () => close();
    dlg.focus();
    try {
        const g = await mapUp(mapEl, box, up, () => closed);
        if (!g) return;
        const {ml, gm, gd, map, look3} = g;
        const ctx = {map, ml, D: {vendor: cfg.vendor, draw: D.draw, roles: {}, entities: {}, features: {features: []}}, side: {mk, icon: ui},
                     J: fetchJ, post, colours: gm.colours, done() {}, hide() {}};
        handle = await gd.open(ctx, {embed: {panel: pick, onchange: s => {
            shape = s.geometry ? s : null;
            read.textContent = shape ? readout(s.geometry) : '';
            if (shape) use.removeAttribute('disabled'); else use.setAttribute('disabled', '');
        }}});
        if (closed) { handle?.close(false); return; }
        if (kind === 'point') handle.pick(null, 'point');
    } catch (err) {
        console.warn('pop-up map:', err);
        if (!closed) mapEl.replaceChildren(mk('p', {class: 'lb-err'}, 'The map could not be drawn.'));
    }
    use.onclick = () => {
        if (!shape) return;
        const id = `d${++SEQ}`;
        SHAPES[id] = {geometry: shape.geometry, ...(shape.arch ? {archetype: shape.arch.id} : {kind: shape.kind}),
                      ...(nameIn.value.trim() ? {name: nameIn.value.trim()} : {}), ...(role && role !== 'country' ? {aspect: role} : {})};
        close();
        put(`draw:${id}`);
    };
}

/* Organization: the organizations to pick from beside a small form (link type, role or position, years, Add); the entry's
   own affiliations above, each with a remove */
function orgCard() {
    const LINKS = {member: 'Member of', works: 'Works for', part: 'Part of', owns: 'Owns', represents: 'Represents', director: 'Director of'};
    const links = () => Object.keys(LINKS).filter(k => k === 'part' || (FOCUS && (D.links[N[FOCUS].s] || []).includes(k)));
    let link = 'member', org = null, role = '', fresh = false;
    const affil = mk('ul', {class: 'lb-linked lt-affil'});
    const find = field('Find an organization…', 'Find an organization');
    const list = mk('ul', {class: 'lt-plain lt-orgs'});
    const form = mk('div', {class: 'lt-form'});
    const from = mk('input', {type: 'text', placeholder: 'from', 'aria-label': 'From (year)'});
    const to = mk('input', {type: 'text', placeholder: 'to', 'aria-label': 'To (year)'});
    const newRole = mk('input', {type: 'text', placeholder: 'New role', 'aria-label': 'New role'});
    const takesRole = () => ['member', 'works', 'director', 'represents'].includes(link);
    const drawAffil = () => affil.replaceChildren(...(CARDJ.affil.length ? [label('Linked to')] : []), ...CARDJ.affil.map(a => {
        const li = mk('li', {}, mk('span', {class: 'lb-sn'}, a.name), mk('small', {}, [a.verb, a.role, a.when].filter(Boolean).join(' · ')));
        li.append(removeBtn(a.token, `Remove ${a.name}`));
        return li;
    }));
    const drawList = () => {
        const w = find.value.trim().toLowerCase();
        const mine = new Set(CARDJ.affil.map(a => a.name));
        list.replaceChildren(...D.orgs.filter(b => b !== FOCUS && (!w || N[b].t.toLowerCase().includes(w))).slice(0, 60).map(b => {
            const li = mk('li', {class: b === org ? 'on' : '', tabindex: '0', role: 'button'}, mk('span', {}, N[b].t), mk('small', {}, N[b].k + (mine.has(N[b].t) ? ' · linked' : '')));
            li.onclick = () => { org = b; role = ''; fresh = false; drawList(); drawForm(); };
            li.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); li.onclick(); } };
            return li;
        }));
        if (!list.children.length) list.replaceChildren(mk('li', {class: 'lb-none'}, 'No organization of that name.'));
    };
    const roleRows = () => {
        const pos = D.holds.filter(h => h.o === org).map(h => N[h.b].t);
        const have = new Set(pos.map(x => x.toLowerCase()));
        return [...pos.map(r => [r, 'position']), ...(D.link_roles[link] || []).filter(r => !have.has(r.toLowerCase())).slice(0, 12).map(r => [r, 'role in use'])];
    };
    function drawForm() {
        if (!org) { form.replaceChildren(); form.hidden = true; return; }
        form.hidden = false;
        const kids = [mk('h3', {class: 'lt-label'}, `${FOCUS ? N[FOCUS].t : 'Entity'} and ${N[org].t}`),
                      chipRow(links().map(k => [k, LINKS[k]]), k => k === link, k => { link = k; role = ''; fresh = false; drawForm(); })];
        if (takesRole()) {
            kids.push(label('Role or position'), mk('ul', {class: 'lt-plain'},
                ...roleRows().map(([r, kind]) => {
                    const li = mk('li', {class: !fresh && r === role ? 'on' : '', tabindex: '0', role: 'button'}, mk('span', {}, r), mk('small', {}, kind));
                    li.onclick = () => { role = role === r && !fresh ? '' : r; fresh = false; drawForm(); };
                    li.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); li.onclick(); } };
                    return li;
                }),
                mk('li', {class: fresh ? 'on' : '', tabindex: '0', role: 'button'}, mk('span', {class: 'lt-new'}, '+ new role…'))));
            kids[kids.length - 1].lastChild.onclick = () => { fresh = true; role = ''; drawForm(); newRole.focus(); };
            if (fresh) kids.push(newRole);
        }
        if (link !== 'part') kids.push(mk('div', {class: 'lt-years'}, from, mk('span', {}, '–'), to));
        const add = mk('button', {type: 'button', class: 'lt-addbtn'}, 'Add');
        add.onclick = () => {
            const r = (fresh ? newRole.value : role).trim();
            if (link === 'part') return put(`org:${N[org].h}`);
            const mod = [`link=${link === 'works' ? 'works' : link}`, r && takesRole() ? `role=${r.replace(/[;"]/g, ' ')}` : '', from.value.trim() ? `from=${from.value.trim()}` : '', to.value.trim() ? `to=${to.value.trim()}` : ''].filter(Boolean).join(';');
            put(`org:"${mod}"@${N[org].h}`);
        };
        kids.push(mk('div', {class: 'lb-actions'}, add));
        form.replaceChildren(...kids);
    }
    find.oninput = debounce(drawList, 120);
    const card = sec('org', 'Organization', affil, mk('div', {class: 'lt-two'}, mk('div', {class: 'lt-left'}, find, list), form));
    card.redraw = () => {
        if (org === FOCUS) org = null;
        if (!links().includes(link)) link = links()[0];
        drawAffil(); drawList(); drawForm();
    };
    card.redraw();
    return card;
}

/* a years cell: the years as text; a click turns them into from and to, Enter stages them (stage(from, to)), Esc puts the text back */
function yearsCell(start, end, stage) {
    const cell = mk('span', {class: 'lt-when'});
    const show = () => { const b = mk('button', {type: 'button', class: 'lt-yr', title: 'Years', 'aria-label': 'Edit years'}, span(start, end) || ''); b.onclick = edit; cell.replaceChildren(b); };
    const edit = () => {
        const a = mk('input', {type: 'text', placeholder: 'from', 'aria-label': 'From (year)', value: start || ''});
        const z = mk('input', {type: 'text', placeholder: 'to', 'aria-label': 'To (year)', value: end || ''});
        const done = () => { const x = a.value.trim(), y = z.value.trim(); if (x !== (start || '') || y !== (end || '')) { stage(x, y); start = x; end = y; } show(); };
        for (const i of [a, z]) i.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); done(); } else if (ev.key === 'Escape') { ev.stopPropagation(); show(); } };
        cell.replaceChildren(mk('span', {class: 'lt-yrs'}, a, '–', z));
        a.focus();
    };
    show();
    return cell;
}
/* where a post is held: a place picked as Geography's Browse picks it (labgeo.js placePick), staged on the position as `place:"on=<H>;role=posting"@<place>` */
const PLACED = {};                                           // position body -> the name staged for it
const placeTok = b => pieces().find(p => p.startsWith('place:"on=') && p.includes(`on=${N[b]?.h || b};`));
const placeOf = (b, saved) => (placeTok(b) && PLACED[b]) || saved || '';

/* Post: what it holds, a search and the ladder by body on the left; on the right the post's own rail (B165, owner 2026-11-27: "the
   internal right rail to stay there awaiting selection instead of appearing there"): Position, Years, Where and Add, always in place,
   empty and dimmed until a position is picked on the left. A held one fills it with its years and place, and Save restages them. */
function postCard() {
    const find = field('Find a position…', 'Find a position');
    const held = mk('ul', {class: 'lb-linked lt-affil'});
    const list = mk('div', {class: 'lb-pick lt-ladder'});
    let sel = null, where = null, picking = false;            // the position in the rail, the place picked there, the picker open
    const bodyOf = b => (D.holds.find(h => h.b === b) || {}).g || '';
    const cal = (title, on) => Object.assign(mk('button', {type: 'button', class: 'lt-cal', title, 'aria-label': title}, ui('calendar')), {onclick: on});
    const stagePlace = (b, pl) => { PLACED[b] = pl.name; put(`place:"on=${N[b]?.h || b};role=posting"@${q(pl.key)}`); };

    /* the rail */
    const rName = mk('div', {class: 'lt-pr-name'});
    const ra = mk('input', {type: 'text', placeholder: 'from', 'aria-label': 'From (year)'});
    const rz = mk('input', {type: 'text', placeholder: 'to', 'aria-label': 'To (year)'});
    const rPlace = mk('span', {class: 'lt-pr-pl'});
    const rWhere = mk('button', {type: 'button', class: 'lt-pr-where', 'aria-label': 'Where it is held', 'aria-expanded': 'false'}, ui('map-pin'), rPlace);
    const rPick = mk('div', {class: 'lt-pr-pick'});
    const rGo = mk('button', {type: 'button', class: 'lt-addbtn'}, 'Add');
    const canPlace = !!window.LBTabs?.placePick;
    const rail = mk('aside', {class: 'lt-prail', 'aria-label': 'Post'},
        label('Position'), rName, label('Years'), mk('span', {class: 'lt-yrs'}, ra, '–', rz),
        ...(canPlace ? [label('Where'), rWhere, rPick] : []), mk('div', {class: 'lt-pr-go'}, rGo));
    const mineOf = b => b ? holdsOf(b)[0] : null;
    const closePick = () => { picking = false; rPick.replaceChildren(); rWhere.setAttribute('aria-expanded', 'false'); };
    const drawRail = () => {
        const on = !!(FOCUS && sel), mine = on ? mineOf(sel) : null;
        rail.classList.toggle('idle', !on);
        rName.replaceChildren(...(on ? [N[sel]?.t || (mine && mine.name) || sel, bodyOf(sel) ? mk('small', {}, bodyOf(sel)) : null] : []));
        for (const x of [ra, rz, rWhere, rGo]) x.disabled = !on;
        rPlace.textContent = on ? (where ? where.name : placeOf(sel, mine && mine.place)) : '';
        rGo.textContent = mine ? 'Save' : 'Add';
        if (!on) closePick();
    };
    const choose = b => {
        if (b === sel) return;
        const mine = mineOf(b);
        sel = b; where = null; closePick();
        ra.value = mine ? mine.start || '' : ''; rz.value = mine ? mine.end || '' : '';
        drawRail(); drawHeld(); draw();
    };
    rWhere.onclick = () => {
        if (picking) return closePick();
        picking = true; rWhere.setAttribute('aria-expanded', 'true');
        window.LBTabs.placePick(window.LB).open(rPick, {head: '', onpick: pl => { where = pl; closePick(); drawRail(); }, onclose: () => closePick()});
    };
    const go = () => {
        if (!sel) return;
        const a = ra.value.trim(), z = rz.value.trim(), mine = mineOf(sel);
        if (mine) {
            if (a !== (mine.start || '') || z !== (mine.end || '')) { put(mine.token, true); put(`post:${a || z ? `${a}..${z}` : 'hold'}@${N[sel]?.h || sel}`); }
        } else put(`post:${a || z ? `${a}..${z}` : 'hold'}@${N[sel]?.h || sel}`);
        if (where) stagePlace(sel, where);
        drawHeld(); draw();
    };
    rGo.onclick = go;
    for (const i of [ra, rz]) i.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); go(); } };

    /* the left: held, the search, the ladder */
    const pick = (el, b) => {
        el.tabIndex = 0;
        el.onclick = ev => { if (!ev.target.closest('.lb-x')) choose(b); };
        el.onkeydown = ev => { if (ev.key === 'Enter' && ev.target === el) { ev.preventDefault(); choose(b); } };
        return el;
    };
    const drawHeld = () => held.replaceChildren(...(FOCUS ? CARDJ.holds : []).map(h => {
        const li = pick(mk('li', {class: 'lt-held' + (h.b === sel ? ' on' : '')}, mk('span', {class: 'lb-sn'}, h.name, mk('small', {}, [bodyOf(h.b), placeOf(h.b, h.place)].filter(Boolean).join(' · '))),
                              mk('span', {class: 'lt-when'}, span(h.start, h.end))), h.b);
        li.append(removeBtn(h.token, `Remove ${h.name}`));
        return li;
    }));
    const draw = () => {
        if (!FOCUS) { list.replaceChildren(); return; }
        const w = find.value.trim().toLowerCase();
        const kids = [];
        let g = null, shown = 0;
        for (const h of D.holds) {
            if (w && !N[h.b].t.toLowerCase().includes(w) && !h.g.toLowerCase().includes(w)) continue;
            if (shown++ > 200) break;
            if (h.g !== g) { g = h.g; kids.push(mk('h3', {}, g)); }
            const mine = holdsOf(h.b)[0];
            const side = mine ? mk('span', {class: 'lt-when'}, span(mine.start, mine.end)) : cal('Add from – to', () => {});
            kids.push(pick(mk('div', {class: 'lt-pos' + (mine ? ' held' : '') + (h.b === sel ? ' on' : ''), 'aria-pressed': String(h.b === sel)}, mk('span', {class: 'lt-pn'}, N[h.b].t), side), h.b));
        }
        list.replaceChildren(...(kids.length ? kids : [mk('p', {class: 'lb-none'}, 'No position of that name.')]));
    };
    find.oninput = debounce(draw, 120);
    const rung = mk('input', {type: 'text', placeholder: 'Rung of the ladder', list: 'lb-rungs', 'aria-label': 'Rung'});
    const dl = mk('datalist', {id: 'lb-rungs'}, ...D.positions.map(p => mk('option', {value: p})));
    const goRung = pre => () => { if (rung.value.trim()) put(`post:${pre}${q(rung.value.trim())}`); };
    const ladder = mk('details', {class: 'lb-lad'}, mk('summary', {}, 'Ranks'), rung, dl, mk('div', {class: 'lb-row2'},
        chipBtn('Joins', null, goRung('')), chipBtn('Above', null, goRung('above@')), chipBtn('Below', null, goRung('below@'))));
    const left = mk('div', {class: 'lt-post-l'}, held, find, list, ladder);
    const card = sec('post', 'Post', mk('div', {class: 'lt-post'}, left, rail));
    card.redraw = () => { sel = null; where = null; left.hidden = !FOCUS; drawRail(); drawHeld(); draw(); };
    /* Esc empties the rail first (true when it did) */
    card.unselect = () => { if (!sel) return false; sel = null; where = null; drawRail(); drawHeld(); draw(); return true; };
    card.redraw();
    return card;
}

/* Tags: the ones that fit this entry as a checklist with the signs it met, best first; the rest as chips */
function tagCard() {
    const def = Object.fromEntries(D.tags.map(a => [a.id, a]));
    const staged = id => {
        const mine = pieces().filter(p => p.startsWith('tag:') && p.slice(4).replace(/^[a-z]+@/, '') === id).pop();
        return !mine ? null : /^tag:clear@/.test(mine) ? 'clear' : /^tag:no@/.test(mine) ? 'no' : 'yes';
    };
    const isOn = id => { const s = staged(id); return s ? s === 'yes' : !!FOCUS && (D.decisions[FOCUS] || {})[id] === 'yes'; };
    const flip = id => put(isOn(id) ? `tag:clear@${id}` : `tag:${id}`);
    const fits = mk('div', {class: 'lt-fits'}), rest = mk('div', {});
    const draw = () => {
        const fit = CARDJ.fits.filter(f => def[f.id]);
        const ids = new Set(fit.map(f => f.id));
        fits.replaceChildren(...(fit.length ? [label('Fits')] : []), ...fit.map(f => {
            const box = mk('input', {type: 'checkbox', id: `lt-${f.id}`, checked: isOn(f.id) ? '' : null});
            box.checked = isOn(f.id);
            box.onchange = () => flip(f.id);
            return mk('label', {class: 'lt-check', for: `lt-${f.id}`}, box, mk('span', {class: 'lt-tn'}, def[f.id].label),
                      mk('span', {class: 'lt-fit', 'aria-hidden': 'true', title: `${f.score}`}, mk('i', {style: `width:${Math.max(3, Math.min(100, f.score))}%`})),
                      mk('span', {class: 'lt-why'}, f.why));
        }));
        const fitsKind = FOCUS && D.tagsFor && D.tagsFor[N[FOCUS].s];       // the tags whose archetype lists this kind of entry
        const others = D.tags.filter(a => !ids.has(a.id) && (!fitsKind || fitsKind.includes(a.id)));
        rest.replaceChildren(...(others.length ? [label(fit.length ? 'Other' : 'Tags')] : []),
            ...(others.length ? [chipRow(others.map(a => [a.id, a.label]), isOn, flip)] : [mk('p', {class: 'lb-none'}, 'No tags in this archive.')]));
    };
    const card = sec('tag', 'Tags', fits, rest);
    card.redraw = draw;
    draw();
    return card;
}

/* ---- L7: Holdings, Events, Family ---- */
/* a search over a list of entries: type, pick one; get() is the picked entry's body */
function finder(ph, pool, hint) {
    let on = null;
    const inp = field(ph, ph.replace(/…$/, ''));
    const list = mk('ul', {class: 'lt-plain lt-finds', hidden: ''});
    const draw = () => {
        const w = inp.value.trim().toLowerCase();
        if (on && N[on] && N[on].t === inp.value) { list.hidden = true; return; }
        on = null;
        const rows = pool().filter(b => b !== FOCUS && (!w || N[b].t.toLowerCase().includes(w))).slice(0, 24);
        list.replaceChildren(...(rows.length ? rows.map(b => {
            const li = mk('li', {tabindex: '0', role: 'button'}, mk('span', {}, N[b].t), mk('small', {}, (hint ? hint(b) : '') || N[b].k));
            li.onclick = () => { on = b; inp.value = N[b].t; list.hidden = true; inp.dispatchEvent(new Event('pick')); };
            li.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); li.onclick(); } };
            return li;
        }) : [mk('li', {class: 'lb-none'}, 'Nothing of that name.')]));
        list.hidden = false;
    };
    inp.oninput = debounce(draw, 100);
    inp.onfocus = draw;
    const el = mk('div', {class: 'lt-find'}, inp, list);
    return {el, get: () => on, clear: () => { on = null; inp.value = ''; list.hidden = true; }, set: b => { on = b; inp.value = N[b].t; list.hidden = true; }, input: inp};
}
const small = (ph, w, aria) => { const i = mk('input', {type: 'text', placeholder: ph, 'aria-label': aria || ph}); if (w) i.style.width = w; return i; };
const when = (a, b) => a || b ? `${a || ''} –${b ? ' ' + b : ''}` : '';
const dateOf = s => /^\d{4}(-\d\d){0,2}$/.test(s.trim());
const cell = (...k) => mk('td', {}, ...k);
const delCell = tok => mk('td', {class: 'lt-del'}, Object.assign(removeBtn(tok, 'Remove'), {className: 'lb-x lo-x'}));
/* AP-std: Holdings, Events and Family share Organization's look: the same table (lo-t, one-word heads, no title above it),
   a check to stage (lo-go) and a plus to open a form (lo-add); a form on top, the table under it, nothing shown when empty */
const otbl = (heads, rows) => mk('table', {class: 'lo-t'}, mk('thead', {}, mk('tr', {}, ...heads.map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows));
const goBtn = (title = 'Stage') => mk('button', {type: 'button', class: 'lo-go', title, 'aria-label': title}, ui('check'));
const plusBtn = (title, fn, extra = {}) => Object.assign(mk('button', {type: 'button', class: 'lo-add', title, 'aria-label': title, ...extra}, ui('plus')), {onclick: fn});
const tbl = (heads, rows) => mk('div', {class: 'lt-scroll'}, mk('table', {class: 'lt-tbl'}, mk('thead', {}, mk('tr', {}, ...heads.map(h => mk('th', {}, h)))), mk('tbody', {}, ...rows)));
const nameLink = (b, text) => mk('a', {href: `/e/${encodeURIComponent(b)}`, class: 'lt-nm'}, text || N[b].t);
const bad = (s, el) => { el.classList.toggle('bad', !!s); return !s; };

/* Holdings: the Ownership records of the entry, as the owner ("Owns") and as the asset ("Owned by"); each with an add */
function ownCard() {
    const dirs = () => FOCUS ? (D.ownDirs[N[FOCUS].s] || []) : [];
    const mine = dir => CARDJ.owns.filter(o => o.dir === dir);
    const blocks = {};
    const block = (dir, title, pool, ph) => {
        const holder = mk('div', {class: 'lt-holds'});
        const f = finder(ph, pool), via = finder('Find a deal or event…', () => D.events.map(e => e.b), b => (D.events.find(e => e.b === b) || {}).d);
        const count = small('number of shares', '8rem', 'Number of shares'), cur = small('currency', '5rem', 'Currency'), kind = mk('select', {class: 'lt-sel', 'aria-label': 'Kind of ownership'}, mk('option', {value: ''}, 'kind of ownership'), ...['beneficial', 'direct', 'indirect', 'ultimate'].map(k => mk('option', {value: k}, k)));
        const share = small('share %', '5.5rem', 'Share (percent)'), from = small('from', '5rem', 'From'), to = small('to', '5rem', 'To');
        const add = goBtn('Add');
        add.onclick = () => {
            const b = f.get();
            if (!b || !bad(share.value.trim() && !/^\d{1,3}(\.\d+)?$/.test(share.value.trim()) ? 1 : 0, share) || !bad(from.value.trim() && !dateOf(from.value) ? 1 : 0, from) || !bad(to.value.trim() && !dateOf(to.value) ? 1 : 0, to)) { if (!b) f.input.focus(); return; }
            const mod = [dir === 'by' ? 'dir=by' : '', share.value.trim() ? `share=${share.value.trim()}` : '', from.value.trim() ? `from=${from.value.trim()}` : '', to.value.trim() ? `to=${to.value.trim()}` : '', via.get() ? `via=${N[via.get()].h}` : '',
                count.value.trim() ? `count=${count.value.trim()}` : '', cur.value.trim() ? `currency=${cur.value.trim()}` : '', kind.value ? `type=${kind.value}` : ''].filter(Boolean).join(';');
            put(`own:${mod ? `"${mod}"@` : ''}${N[b].h}`);
            f.clear(); via.clear(); share.value = from.value = to.value = count.value = cur.value = kind.value = '';
        };
        const form = mk('div', {class: 'lt-formcard'}, mk('div', {class: 'lt-row'}, f.el, share, from, to, add), mk('div', {class: 'lt-row'}, via.el),
            mk('details', {class: 'lb-lad'}, mk('summary', {}, 'More'), mk('div', {class: 'lt-row'}, count, cur, kind)));
        /* a column shows only when some row of it has something */
        const draw = () => {
            const rows = mine(dir);
            const cols = [[dir === 'by' ? 'Owner' : 'Owns', true, o => cell(nameLink(o.b, o.name))],
                ['Share', rows.some(o => o.share), o => cell(...(o.share ? [mk('span', {class: 'lt-share', 'aria-hidden': 'true'}, mk('i', {style: `width:${Math.max(2, Math.min(100, parseFloat(o.share) || 0))}%`})), `${o.share}%`] : []))],
                ['Years', rows.some(o => o.start || o.end), o => cell(when(o.start, o.end))],
                ['Through', rows.some(o => o.via.length), o => cell(...o.via.map(v => nameLink(v.b, v.name)))],
                ['', true, o => delCell(o.token)]].filter(c => c[1]);
            holder.replaceChildren(...(rows.length ? [otbl(cols.map(c => c[0]), rows.map(o => mk('tr', {}, ...cols.map(c => c[2](o)))))] : []));
        };
        blocks[dir] = {draw, holder, form};
        return holder;
    };
    /* one add form, for the direction picked when the entry can be both an owner and an asset */
    let dirNow = '';
    const which = mk('select', {class: 'lt-sel', 'aria-label': 'Direction'}, mk('option', {value: 'owns'}, 'Owns'), mk('option', {value: 'by'}, 'Owned by'));
    which.onchange = () => { dirNow = which.value; card.redraw(); };
    const wrap = mk('div', {});
    const card = sec('own', 'Holdings', wrap);
    card.redraw = () => {
        const ds = dirs();
        for (const d of ds) if (!blocks[d]) block(d, d === 'by' ? 'Owned by' : 'Owns', () => d === 'by' ? D.owners : D.assets, d === 'by' ? 'Find an owner…' : 'Find a company or asset…');
        if (!ds.includes(dirNow)) dirNow = ds[0] || '';
        which.value = dirNow;
        wrap.replaceChildren(...(ds.length > 1 ? [which] : []), ...(dirNow ? [blocks[dirNow].form] : []), ...ds.map(d => blocks[d].holder));
        ds.forEach(d => blocks[d].draw());
    };
    card.redraw();
    return card;
}

/* Events: the events and deals the entry takes part in, a search to add another with a role, and "+ new event…" */
function evtCard() {
    const holder = mk('div', {});
    const f = finder('Find a deal or event…', () => D.events.map(e => e.b), b => (D.events.find(e => e.b === b) || {}).d);
    const role = mk('select', {class: 'lt-sel', 'aria-label': 'Role'}, ...D.evt_roles.map(r => mk('option', {value: r.id}, r.label)));
    const add = goBtn('Add');
    add.onclick = () => { const b = f.get(); if (!b) return f.input.focus(); put(`evt:${role.value === 'involved' ? '' : `"role=${role.value}"@`}${N[b].h}`); f.clear(); };
    const nName = field('Name of the event…', 'Name of the event'), nDate = small('date', '7rem', 'Date'), nPlace = field('Place…', 'Place of the event');
    const nRole = mk('select', {class: 'lt-sel', 'aria-label': 'Role in it'}, ...D.evt_roles.filter(r => r.id === 'involved' || r.id === 'organizer').map(r => mk('option', {value: r.id}, r.label)));
    const nAmt = small('amount', '7rem', 'Amount'), nCur = small('currency', '5rem', 'Currency');
    const hits = mk('ul', {class: 'lt-plain lt-finds', hidden: ''});
    let place = null, open = false;
    const showHits = debounce(async () => {
        const w = nPlace.value.trim();
        place = null;
        if (w.length < 2) { hits.hidden = true; return; }
        const rows = ((await fetchJ(`/labelling/places?q=${encodeURIComponent(w)}`)) || []).slice(0, 8);
        hits.replaceChildren(...rows.map(c => {
            const li = mk('li', {tabindex: '0', role: 'button'}, mk('span', {}, c.name), mk('small', {}, c.chain && c.chain !== c.name ? c.chain.replace(c.name + ' · ', '') : ''));
            li.onclick = () => { place = c.key; nPlace.value = c.name; hits.hidden = true; };
            li.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); li.onclick(); } };
            return li;
        }));
        hits.hidden = !rows.length;
    }, 200);
    nPlace.oninput = showHits;
    const make = goBtn('Add event');
    make.onclick = () => {
        const name = nName.value.trim().replace(/[;"]/g, ' ');
        if (!name) return nName.focus();
        if (nDate.value.trim() && !dateOf(nDate.value)) return bad(1, nDate);
        const mod = [`role=${nRole.value}`, `name=${name}`, nDate.value.trim() ? `date=${nDate.value.trim()}` : '', place ? `place=${place}` : '', nAmt.value.trim() ? `amount=${nAmt.value.trim()}` : '', nCur.value.trim() ? `currency=${nCur.value.trim()}` : ''].filter(Boolean).join(';');
        put(`evt:"${mod}"@new`);
        nName.value = nDate.value = nPlace.value = nAmt.value = nCur.value = ''; place = null; open = false; draw();
    };
    const fresh = mk('div', {class: 'lt-formcard', hidden: ''}, mk('div', {class: 'lt-row'}, nName, nDate, nRole), mk('div', {class: 'lt-row'}, mk('div', {class: 'lt-find'}, nPlace, hits), nAmt, nCur, make));
    const toggle = plusBtn('New event', () => { open = !open; fresh.hidden = !open; if (open) nName.focus(); });
    const draw = () => {
        const rows = CARDJ.evts;
        holder.replaceChildren(...(rows.length ? [otbl(['Event', 'Role', 'Date', ''], rows.map(v =>
            mk('tr', {}, cell(nameLink(v.b, v.name)), cell(v.role), cell(v.date), delCell(v.token))))] : []));
        fresh.hidden = !open;
    };
    const card = sec('evt', 'Events', mk('div', {class: 'lt-formcard'}, mk('div', {class: 'lt-row'}, f.el, role, add, toggle)), fresh, holder);
    card.redraw = draw;
    draw();
    return card;
}

/* Family: a small tree (grandparents, parents, the entry with siblings and spouses, children) over Parents, Spouses, Children, Siblings */
function famCard() {
    const KINDS = [['parent', 'Parents', 'parent'], ['spouse', 'Spouses', 'spouse'], ['child', 'Children', 'child'], ['sibling', 'Siblings', 'sibling'], ['other', 'Other relatives', 'other']];
    const wordsOf = kind => kind === 'parent' ? [...(D.kin.parent || []), ...(D.kin.other || []).filter(w => /(father|mother)$/.test(w))] : kind === 'other' ? (D.kin.other || []) : D.kin[kind] || [];
    const people = () => D.bodies.filter(b => N[b].s === 'Person' || (D.can[N[b].s] || []).includes('fam'));
    const tree = mk('div', {class: 'lt-tree'}), boxes = mk('div', {class: 'lt-kin'});
    let at = null;                                           // {kind, word}: the box whose form is open
    const f = finder('Find a person…', people);
    const from = small('from', '5rem', 'From'), to = small('to', '5rem', 'To');
    const form = (kind) => {
        const words = wordsOf(kind);
        const add = goBtn('Add');
        add.onclick = () => {
            const b = f.get();
            if (!b) return f.input.focus();
            const mod = [at.word, kind === 'spouse' && from.value.trim() ? `from=${from.value.trim()}` : '', kind === 'spouse' && to.value.trim() ? `to=${to.value.trim()}` : ''].filter(Boolean).join(';');
            put(`kin:${/;/.test(mod) ? `"${mod}"` : mod}@${N[b].h}`);
            f.clear(); from.value = to.value = ''; at = null; draw();
        };
        return mk('div', {class: 'lt-kinform'}, chipRow(words.map(w => [w, w]), w => at.word === w, w => { at.word = w; draw(); }), f.el,
                  ...(kind === 'spouse' ? [mk('div', {class: 'lt-years'}, from, mk('span', {}, '–'), to)] : []), add);
    };
    const open = (kind, word) => { at = {kind, word: word || wordsOf(kind)[0] || ''}; f.clear(); draw(); };
    const slot = (kind, word) => Object.assign(mk('button', {type: 'button', class: 'lt-p add', title: `Add ${word}`}, ui('plus'), word), {onclick: () => open(kind, word)});
    const solid = (x, me) => mk('span', {class: 'lt-p' + (me ? ' me' : ''), title: x.word || ''}, x.name);
    const draw = () => {
        const k = CARDJ.kin || {}, say = kind => k[kind] || [];
        const has = (kind, w) => say(kind).some(x => x.word === w);
        const gens = [];
        if ((CARDJ.grand || []).length) gens.push([...new Map(CARDJ.grand.map(g => [g.b, g])).values()].map(g => solid(g)));
        gens.push([...say('parent').map(x => solid(x)), ...(['father', 'mother'].filter(w => !has('parent', w) && (D.kin.parent || []).includes(w)).map(w => slot('parent', w)))]);
        gens.push([...say('sibling').map(x => solid(x)), mk('span', {class: 'lt-p me'}, FOCUS ? N[FOCUS].t : ''), ...say('spouse').map(x => solid(x)), ...(say('spouse').length ? [] : [slot('spouse', 'spouse')]), ...(say('sibling').length ? [] : [slot('sibling', 'sibling')])]);
        gens.push([...say('child').map(x => solid(x)), slot('child', 'child')]);
        tree.replaceChildren(...gens.map(g => mk('div', {class: 'lt-gen'}, ...g)));
        boxes.replaceChildren(...KINDS.filter(([kind]) => kind !== 'other' || say('other').length || at?.kind === 'other').map(([kind, title]) => mk('section', {class: 'lt-box'},
            mk('h4', {}, title, plusBtn(`Add to ${title}`, () => at && at.kind === kind ? (at = null, draw()) : open(kind), {'aria-expanded': String(at && at.kind === kind)})),
            ...(say(kind).length ? [mk('ul', {class: 'lb-linked'}, ...say(kind).map(x => { const li = mk('li', {}, mk('span', {class: 'lb-sn'}, nameLink(x.b, x.name)), mk('small', {}, x.word)); li.append(removeBtn(x.token, `Remove ${x.name}`)); return li; }))] : []),
            ...(at && at.kind === kind ? [form(kind)] : []))));
    };
    const card = sec('fam', 'Family', tree, boxes);
    card.redraw = () => { at = null; draw(); };
    draw();
    return card;
}

const ALL_TABS = [['geo', 'Geography'], ['org', 'Organization'], ['post', 'Post'], ['tag', 'Tags'], ['own', 'Holdings'], ['evt', 'Events'], ['fam', 'Family']];
/* Organization, Holdings, Events and Family show for the kinds of entry that can have them (AU1: an event or a place had an empty Organization) */
const TABS = ALL_TABS;      // B91: every tab is always in the row (Organization vanished whenever the page opened on an event or a document); the ones the entry cannot have are dimmed and do nothing
/* B103: Tags dims too when no tag of the archive applies to this kind of entry (an Event, a Position): the panel never says "No tags in this archive" while the archive has them */
const tabOff = k => {
    if (!FOCUS) return false;
    if (k === 'tag') { const t = D.tagsFor && D.tagsFor[N[FOCUS].s]; return !!t && !t.length; }
    return ['org', 'own', 'evt', 'fam', 'post'].includes(k) && !(D.can[N[FOCUS].s] || []).includes(k);
};
const syncTabs = () => {};
/* CZ641: the next entry in the right column's list (after the one in hand, wrapping) that can have tab k */
function nextWith(k) {
    const rows = [...document.querySelectorAll('.vs-hitlist .frow')].map(r => r.dataset.h).filter(b => N[b]);
    const ok = b => { const f = FOCUS; FOCUS = b; const off = tabOff(k); FOCUS = f; return !off; };
    const i = rows.indexOf(FOCUS);
    return [...rows.slice(i + 1), ...rows.slice(0, i + 1)].find(ok) || null;
}
const KIND_TAB = {place: 'geo', org: 'org', post: 'post', tag: 'tag', badge: 'tag', own: 'own', evt: 'evt', kin: 'fam', drop: null};
let TAB = 'geo';
try { const t = hydraPrefs.get('lb:tab'); if (ALL_TABS.some(x => x[0] === t)) TAB = t; } catch {}
const tabsEl = $('lb-tabs');
function drawTabs() {
    syncTabs();
    if (tabOff(TAB) && cards.geo) TAB = 'geo';
    const want = cards[TAB] && (FOCUS || TAB === 'post' || TAB === 'org') ? [cards[TAB]] : [];      // B165 / B190: Post and Organization keep their right pane in place with nothing in hand
    if (secs.childElementCount !== want.length || secs.firstElementChild !== (want[0] || null)) secs.replaceChildren(...want);
    const staged = new Set(pieces().map(p => KIND_TAB[p.split(':')[0]]));
    tabsEl.replaceChildren(...TABS.map(([k, label], i) => {
        const b = mk('button', {type: 'button', role: 'tab', 'data-tab': k, 'aria-selected': String(k === TAB), title: `${label} (${i + 1})`}, label, staged.has(k) ? mk('small', {'aria-label': 'staged'}, '●') : null);
        if (tabOff(k)) b.classList.add('off');      // CZ641: a tab the entry cannot have stays clickable: it moves to the next entry that has it
        b.onclick = () => { if (tabOff(k)) { const nb = nextWith(k); if (nb) focus(nb); } showTab(k); };
        return b;
    }), mk('span', {class: 'lb-tabs-grow'}), APPLY);
}
function showTab(k) {
    TAB = k;
    try { hydraPrefs.set('lb:tab', k); } catch {}
    secs.replaceChildren(cards[k]);
    drawTabs();
    remember('tab');
}
/* U2 (owner 2026-11-19: "makes it impossible to go back"): each step here is a history entry, so Back and Forward (the
   browser's or the desktop bar's) walk the entity focused, the tab and the New entity panel instead of leaving the page.
   Entities focused one after another within 0.8 s (arrowing down the list) make one entry; a tab or the panel is always its own. */
let RESTORING = false, LASTPUSH = 0, LASTKIND = '', STARTED = false;
const stepNow = () => ({lb: {b: FOCUS || '', tab: TAB, panel: (window.LB && window.LB.panel) || ''}});
function remember(kind = 'panel') {
    if (RESTORING || !STARTED) return;
    const st = stepNow(), cur = history.state && history.state.lb;
    if (cur && cur.b === st.lb.b && cur.tab === st.lb.tab && cur.panel === st.lb.panel) return;
    const merge = cur && kind === 'focus' && LASTKIND === 'focus' && Date.now() - LASTPUSH < 800;
    LASTPUSH = Date.now(); LASTKIND = kind;
    if (merge || !cur) history.replaceState(st, ''); else history.pushState(st, '');
}
addEventListener('popstate', ev => {
    const s = ev.state && ev.state.lb;
    if (!s) return;
    RESTORING = true;
    try {
        const ne = window.LBTabs?.newEntity ? window.LBTabs.newEntity(window.LB) : null;
        if (s.panel !== 'new' && window.LB.panel === 'new') ne?.close();
        if (s.b && N[s.b] && s.b !== FOCUS) focus(s.b, true);
        if (s.tab && s.tab !== TAB && cards[s.tab]) showTab(s.tab);
        if (s.panel === 'new' && window.LB.panel !== 'new') ne?.open({});
    } finally { RESTORING = false; }
});
/* Esc closes a window first (the pop-up map and the action windows each take their own); with none open it puts the entry down */
let WINOPEN = false;
const windowsOpen = () => !!MAPOPEN || !!(window.HydraAct && (window.HydraAct.docked().length || window.HydraAct.chatOn()));
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') WINOPEN = windowsOpen(); }, true);
document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || ev.defaultPrevented || WINOPEN || windowsOpen() || window.LB.panel === 'new') return;
    const t = ev.target;       /* Esc in a text, search or choice field only leaves that field (its typed value stays); the next Esc puts the entry down */
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) { t.blur(); return; }
    if (TAB === 'post' && cards.post?.unselect?.()) return;      // B165: the Post rail empties first, then the entry is put down
    deselect();
});
/* Up / Down on a focused row of the entity list step to the previous / next row, as they do from the search field */
document.addEventListener('keydown', ev => {
    if ((ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp') || ev.ctrlKey || ev.metaKey || ev.altKey || ev.defaultPrevented) return;
    const row = ev.target && ev.target.closest && ev.target.closest('.vs-hitlist .frow');
    if (!row) return;
    const list = row.closest('.vs-hitlist'), rs = [...list.querySelectorAll('.frow')], i = rs.indexOf(row);
    const to = rs[Math.max(0, Math.min(rs.length - 1, i + (ev.key === 'ArrowDown' ? 1 : -1)))];
    ev.preventDefault();
    if (!to || to === row) return;
    to.click();
    const now = [...list.querySelectorAll('.frow')].find(x => x.dataset.h === to.dataset.h) || to;
    if (!now.hasAttribute('tabindex')) now.tabIndex = -1;
    now.focus();
});
document.addEventListener('keydown', ev => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey || !/^[1-7]$/.test(ev.key) || !TABS[+ev.key - 1]) return;
    const t = ev.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    const k = TABS[+ev.key - 1][0];
    if (tabOff(k)) { const nb = nextWith(k); if (nb) focus(nb); }      // CZ641: like a click, a key for a tab this entry cannot have moves to the next entry that has it
    showTab(k);
});

/* LV5 (2026-11-19, plan docs/plans/labels-v5.md): a tab may come from its own module (labgeo.js, laborg.js, labnew.js),
   loaded before this file, which registers `window.LBTabs[kind] = LB => card`. The card is a `sec(...)` element with
   an optional `redraw()` (called when the focused entry or its card data change) and, for Geography, `tool(m)`.
   `window.LB` is what a module may use; anything else in this file stays private. */
window.LB = {
    D, N, LIVE, mk, svg, ui, post, fetchJ, debounce, store, sec, field, chipBtn, label, chipRow, removeBtn, put, pieces, preview, q, yearsCell,
    get FOCUS() { return FOCUS; }, get CARDJ() { return CARDJ; }, get cmd() { return cmd; }, ONE,
    cardEl, cardBody,
    focus: b => N[b] && focus(b, true), showTab: k => showTab(k), redraw: () => redrawCards(),
    unput: tok => { cmd.value = pieces().filter(p => p !== tok).join(' '); preview(); },
    openMap: o => openMap(o), bbox, setSource: id => { SOURCE = id || ''; preview(); },
    panel: '', remember: () => remember('panel'),
};
let cards = {};
const fromModule = (k, own) => { try { return window.LBTabs && window.LBTabs[k] ? window.LBTabs[k](window.LB) : own(); } catch (e) { console.error(`tab ${k}:`, e); return own(); } };
function drawCards() {
    if (!cards.geo) {
        cards = {geo: fromModule('geo', geoCard), org: fromModule('org', orgCard), post: postCard(), tag: tagCard(), own: ownCard(), evt: evtCard(), fam: famCard()};
        showTab(TAB); return;
    }
    redrawCards();
}
/* the + after the page title opens the New entity panel (labnew.js) */
if (LIVE && window.LBTabs?.newEntity) {
    const plus = mk('button', {type: 'button', class: 'vs-new', title: 'New entity', 'aria-label': 'New entity'}, ui('plus'));
    plus.onclick = () => window.LBTabs.newEntity(window.LB).open({});
    const h1 = document.querySelector('h1');
    if (h1) { const row = mk('div', {class: 'lb-title'}); h1.before(row); row.append(h1, plus); }
}

/* an address may preselect entries (Review's Tags) and fill the box: #sel=<body>,<body>&cmd=<text> */
{
    const h = new URLSearchParams(location.hash.slice(1));
    const want = (h.get('sel') || '').split(',').filter(b => N[b]);
    if (want.length) { FOCUS = want[want.length - 1]; saveSel(); }
    if (h.get('cmd')) cmd.value = h.get('cmd');
    if (location.hash) history.replaceState(null, '', location.pathname);
}
drawList();
/* a page with nothing in hand shows nothing: the last entry in hand if it is still here, else the first in the right column's list that the tab applies to */
if (!FOCUS) {
    const applies = (b, tab) => !['org', 'own', 'evt', 'fam', 'post'].includes(tab) || (D.can[N[b].s] || []).includes(tab);
    const rows = [...document.querySelectorAll('.vs-hitlist .frow')].map(r => r.dataset.h).filter(b => N[b]);
    const rich = b => (D.can[N[b].s] || []).length > 0;      // CZ641: open on an entry the most tabs apply to, not the first event in the list
    FOCUS = rows.find(b => applies(b, TAB) && rich(b)) || rows.find(b => applies(b, TAB)) || rows[0] || null;
    if (FOCUS) { saveSel(); side.mark(FOCUS); }
}
drawCards();
drawCard();
drawTabs();
carry();
history.replaceState(stepNow(), '');               // U2: the page's first step
STARTED = true;
if (cmd.value && FOCUS) preview();
})();
