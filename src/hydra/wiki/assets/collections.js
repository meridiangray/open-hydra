/* collections.js: the Collections page (collectionpage.py). A collection's line unrolls what it holds and selects it
   for the side panel: its title, short title, group, scope (a switch) and views, and Merge. Changes go to POST
   /collections/act (collectionact.py) and are made at once, each one history step. The selection is kept in the address (#c=<collection>). */
(function () {
const D = JSON.parse(document.getElementById('cl-data').textContent);
const byRaw = Object.fromEntries(D.cs.map(c => [c.raw, c]));
const esc = s => String(s ?? '').replace(/[&<>"']/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v === true ? '' : v);
    x.append(...kids.filter(k => k != null));
    return x;
};
async function post(body) {
    const r = await fetch('/collections/act', {method: 'POST', body: JSON.stringify(body),
                                               headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}});
    const d = await r.json().catch(() => ({error: `The wiki answered ${r.status}`}));
    if (!r.ok || !d.ok) throw new Error(d.error || `The wiki answered ${r.status}`);
    return d;
}
const reloadAt = raw => { location.hash = 'c=' + encodeURIComponent(raw); location.reload(); };

/* the list: a line unrolls its collection and selects it */
function open(item, on) {
    item.classList.toggle('open', on);
    item.querySelector('.cl-line').setAttribute('aria-expanded', String(on));
    item.querySelector('.cl-unroll').hidden = !on;
}
let cur = null;
const markEnt = b => document.querySelectorAll('.cl-list a[data-b]').forEach(a => a.classList.toggle('ent-sel', a.dataset.b === b));
/* the right rail (viewside.js), as on the charts: the collection picked is its first tab; an entity picked in a collection, or
   in the rail's list, shows its Selected card, whose close returns to the collection */
const side = HydraSide({el: document.querySelector('.vside'), key: 'cl:filter', nodes: D.nodes, links: [], sets: D.sets, conf: {hide: [], hide_links: []},
    colour: () => '#888', title: b => D.nodes[b]?.t, onchange: () => {}, onfeature: f => pick(f.b), onclose: () => markEnt(null)});
function pick(b) {
    const n = D.nodes[b];
    if (!n) return false;
    side.card({b, t: n.t, k: n.k, s: n.s});
    markEnt(b);
    return true;
}
/* a plain click on an entity's name picks it; Ctrl/Cmd-click, middle-click and the rest keep the link */
document.querySelector('.cl-list').addEventListener('click', ev => {
    const a = ev.target.closest('a[data-b]');
    if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button || !D.nodes[a.dataset.b]) return;
    ev.preventDefault(); ev.stopPropagation();
    pick(a.dataset.b);
});
function select(raw) {
    cur = raw;
    document.querySelectorAll('.cl-item').forEach(i => i.classList.toggle('sel', i.dataset.c === raw));
    history.replaceState(null, '', location.pathname + location.search + '#c=' + encodeURIComponent(raw));
    panel(byRaw[raw]);
}
document.querySelectorAll('.cl-item').forEach(item => {
    const line = item.querySelector('.cl-line');
    const go = e => {
        if (e.target.closest('a, .cl-ico')) return;            // a view's icon opens the view; the collection's own icon, its picker
        const was = item.classList.contains('open');
        open(item, !was || !item.classList.contains('sel'));
        select(item.dataset.c);
    };
    line.addEventListener('click', go);
    line.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(e); } });
});

/* the icon picker: Symbology's pop-up (.sym-pop) with only the icons, no names. A click sets the icon and closes it; Esc or a click outside closes it */
let pop = null;
function closePick() { if (pop) { pop.remove(); pop = null; document.removeEventListener('keydown', pickKey, true); } }
function pickKey(e) { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePick(); } }
let findSeq = 0;
function openPick(item) {
    closePick();
    const raw = item.dataset.c, now = D.pick.current[raw];
    const btn = (n, svg) => `<button type=button data-choose="${esc(n)}" aria-label="${esc(n)}"${n === now ? ' class=on' : ''}>${svg}</button>`;
    pop = mk('div', {class: 'sym-pop cl-pick', role: 'dialog', 'aria-label': 'Icon'});
    pop.innerHTML = '<div class=sym-pop-box><div class=sym-pop-h><input type=search id=cl-find placeholder=Find autocomplete=off aria-label=Find></div>'
        + `<div class=sym-pop-body><div class=sym-pop-grid id=cl-set>${D.pick.set.map(([n, svg]) => btn(n, svg)).join('')}</div></div></div>`;
    document.body.append(pop);
    document.addEventListener('keydown', pickKey, true);
    pop.addEventListener('mousedown', e => { if (e.target === pop) closePick(); });
    const grid = pop.querySelector('#cl-set'), find = pop.querySelector('#cl-find');
    find.focus();
    find.oninput = async () => {
        const q = find.value.trim(), seq = ++findSeq;
        if (q.length < 2) { grid.innerHTML = D.pick.set.map(([n, svg]) => btn(n, svg)).join(''); return; }
        try {
            const r = await fetch('/symbology/icons?q=' + encodeURIComponent(q));
            const got = r.ok ? await r.json() : [];
            if (seq === findSeq && pop) grid.innerHTML = got.map(x => btn(x.name, x.svg)).join('');
        } catch (err) { /* the library is a bonus: the first grid stays */ }
    };
    pop.addEventListener('click', async e => {
        const b = e.target.closest('[data-choose]');
        if (!b) return;
        const name = b.dataset.choose, svg = b.innerHTML;
        closePick();
        try {
            await post({op: 'icon', collection: raw, value: name});
            D.pick.current[raw] = name;
            item.querySelector('.cl-ico').innerHTML = svg.replace(/width="\d+"/, 'width="18"').replace(/height="\d+"/, 'height="18"');
        } catch (err) { say(err.message, true); }
    });
}
document.querySelectorAll('.cl-item .cl-ico').forEach(b => {
    if (b.tagName !== 'BUTTON') return;
    b.addEventListener('click', e => { e.stopPropagation(); openPick(b.closest('.cl-item')); });
    b.addEventListener('keydown', e => e.stopPropagation());
});

/* the side panel: Title, Short title (the key: a new one renames the collection), Scope (owner 2026-11-19: no Group field); the views, each opening
   that view on this collection; then icon buttons. A change is made when it is made (history keeps the step to undo);
   only Merge, which ends a collection, waits for its check mark */
const ICON = k => { const s = mk('span', {class: 'cl-ic', 'aria-hidden': 'true'}); s.innerHTML = D.icons[k] || ''; return s; };
const iconBtn = (k, label, attrs = {}) => {
    const b = mk(attrs.href ? 'a' : 'button', {class: 'cl-ibtn', title: label, 'aria-label': label, ...(attrs.href ? {} : {type: 'button'}), ...attrs});
    b.append(ICON(k));
    return b;
};
async function apply(body, to) {
    try { const r = await post({...body, confirm: true}); reloadAt(to || r.collection || body.collection); return true; }
    catch (err) { say(err.message, true); return false; }
}
function panel(c) {
    if (!c) { side.page(null); return; }
    side.page('Collection', body => draw(body, c));
}
function draw(body, c) {
    const live = D.live && !c.generated;
    const kv = mk('div', {class: 'cl-kv'});
    const field = (value, label, save) => {
        const x = mk('input', {class: 'cl-in', value, 'aria-label': label, ...(live ? {} : {readonly: true})});
        if (live) {
            const go = () => { if (x.value.trim() !== value) save(x.value.trim()); };
            x.addEventListener('keydown', e => { if (e.key === 'Enter') go(); if (e.key === 'Escape') x.value = value; });
            x.addEventListener('change', go);
        }
        return x;
    };
    kv.append(mk('span', {class: 'k'}, 'Title'), field(c.title, 'Title', v => apply({op: 'title', collection: c.raw, value: v})),
              mk('span', {class: 'k'}, 'Short title'), field(c.raw, 'Short title', v => v && apply({op: 'rename', collection: c.raw, value: v}, v)));
    /* scope: one icon toggle in the header, pressed (globe) when the collection is on the wiki, unpressed (dashed circle) when background.
       Hidden when the archive has one collection (it could never change); the last collection on the wiki cannot go to Background
       (the server refuses), so then it is disabled. */
    let tog = null;
    const all = D.cs || [];
    if (!c.generated && all.length > 1) {
        const on = c.scope === 'in scope';
        const last = on && all.filter(x => x.scope === 'in scope').length <= 1;
        const tip = on ? 'Shown' : 'Hidden';
        tog = mk('button', {type: 'button', class: 'cl-tog', 'aria-pressed': String(on), 'aria-label': tip,
                            title: last ? 'Shown (the last collection on the wiki cannot be hidden)' : tip, ...(live && !last ? {} : {disabled: true})});
        tog.innerHTML = D.icons[on ? 'globe' : 'circle-dashed'] || '';
        if (live) tog.onclick = async () => {
            try { const r = await post({op: 'scope', collection: c.raw, on: !on, confirm: true}); reloadAt(r.collection || c.raw); }
            catch (err) { say(err.message, true); }
        };
    }
    const rows = mk('div', {class: 'cl-views'});
    for (const v of c.views) {
        const row = mk('div', {class: 'cl-vrow ' + v.state});
        const go = mk('a', {class: 'cl-vgo', href: v.href, title: `${v.label} of this collection`});
        go.innerHTML = D.icons[v.id] || '';
        go.append(mk('span', {}, v.label));
        row.append(go);
        if (live && v.state !== 'off') row.append(Object.assign(mk('button', {type: 'button', class: 'cl-x', title: `Turn the ${v.label} off for this collection`, 'aria-label': `Turn the ${v.label} off`}, '×'),
                                                  {onclick: () => toggleView(c, v.id, false)}));
        rows.append(row);
    }
    const acts = mk('div', {class: 'cl-acts'}, iconBtn('book-open', 'Open the collection', {href: c.href}));
    if (live) acts.append(Object.assign(iconBtn('merge', 'Merge into another collection'), {onclick: () => mergeInto(c)}));
    body.replaceChildren(mk('div', {class: 'cl-head'}, mk('h2', {}, c.title || c.raw), ...(tog ? [tog] : [])), kv, mk('div', {class: 'cl-lbl'}, 'Views'), rows, acts, mk('div', {class: 'cl-ask', id: 'cl-ask'}));
}
async function toggleView(c, view, on) {
    try { await post({op: 'views', collection: c.raw, view, on}); reloadAt(c.raw); } catch (err) { say(err.message, true); }
}
function say(text, bad) {
    const box = document.getElementById('cl-ask');
    if (box) box.replaceChildren(mk('p', {class: bad ? 'cl-bad' : 'cl-said'}, text));
}
/* Merge: which collection, then its check mark */
function mergeInto(c) {
    const box = document.getElementById('cl-ask');
    const sel = mk('select', {class: 'cl-in', 'aria-label': 'Merge into'}, mk('option', {value: ''}, ''),
                   ...D.cs.filter(x => x.raw !== c.raw && !x.generated).map(x => mk('option', {value: x.raw}, x.title || x.raw)));
    const yes = Object.assign(iconBtn('check', 'Merge', {disabled: ''}), {onclick: () => sel.value && apply({op: 'merge', collection: c.raw, value: sel.value}, sel.value)});
    sel.addEventListener('change', () => { yes.disabled = !sel.value; });
    box.replaceChildren(mk('div', {class: 'cl-row'}, ICON('merge'), sel, yes));
    sel.focus();
}
const add = document.getElementById('cl-new');
if (add) add.onclick = () => {
    const name = mk('input', {class: 'cl-in', placeholder: 'Short title', 'aria-label': 'Short title'});
    name.addEventListener('keydown', e => { if (e.key === 'Enter' && name.value.trim()) apply({op: 'create', value: name.value.trim()}); });
    side.page('Collection', body => body.replaceChildren(mk('h2', {}, 'New collection'), name, mk('div', {class: 'cl-ask', id: 'cl-ask'})));
    name.focus();
};

/* nothing is unfolded unless the address names a collection */
const want = decodeURIComponent((location.hash.match(/c=([^&]+)/) || [])[1] || '');
const first = byRaw[want] ? want : null;
const item = first && document.querySelector(`.cl-item[data-c="${CSS.escape(first)}"]`);
/* The list is its own scroller (a frame the stylesheet sizes), so the page is never scrolled for the line: the list is, and only
   when the line is not clear of both edges. The line lands one list-padding below the top, with its group's heading above it when
   it is the group's first, so the first open looks like every later one. It is done again once the frame has its size. */
function reveal(it) {
    const list = it.closest('.cl-list'), grp = it.parentElement;
    const lead = grp.classList.contains('cl-group') && grp.querySelector('.cl-item') === it ? grp : it;
    const box = list.getBoundingClientRect(), pad = parseFloat(getComputedStyle(list).paddingTop) || 16;
    const line = it.querySelector('.cl-line').getBoundingClientRect();
    if (list.scrollHeight <= list.clientHeight) return;
    if (line.top >= box.top + pad && line.bottom <= box.bottom - pad) return;
    list.scrollTop += lead.getBoundingClientRect().top - box.top - pad;
}
if (item) {
    open(item, true); select(first);
    reveal(item);
    requestAnimationFrame(() => reveal(item));
    addEventListener('load', () => reveal(item));
}
})();
