/* symbology.js — the Symbology page (wiki/symbology.py builds the data). One section per kind of mark: entry
   types, badges, positions, links, the image rules, and the icon library they draw from. An empty mark is
   marked as such and can be filled from the library; on the live wiki every choice is written at once
   (POST /symbology/set) and the page redrawn from what the rebuilt archive says. */
(() => {
let M = JSON.parse(document.getElementById('sym-data').textContent);
const LIVE = !!window.SYM_LIVE, root = document.getElementById('sym');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const n = (x, one, many) => `${x.toLocaleString()} ${x === 1 ? one : many}`;
let busy = false, err = '', pick = null;            // pick: {kind, key, current} while the icon picker is open
const hue = t => Math.round(Math.max(0, M.linkTypes.indexOf(t)) * 360 / Math.max(1, M.linkTypes.length) + 200) % 360;
const hsl2hex = h => {                               // the Radial's own colour for a link type, as #rrggbb
    const f = k => { const a = .55 * Math.min(.55, .45), c = (k + h / 30) % 12; return .55 - a * Math.max(-1, Math.min(c - 3, 9 - c, 1)); };
    return '#' + [f(0), f(8), f(4)].map(x => Math.round(x * 255).toString(16).padStart(2, '0')).join('');
};
const extra = {};            // icons found in this machine's library by the picker's search: {name: svg}
const icon = t => t && extra[t] ? `<span class=sym-ic title="${esc(t)}">${extra[t]}</span>` : t && M.library[t] ? `<span class=sym-ic title="${esc(t)}">${M.library[t].svg}</span>` : '<span class="sym-ic none" title="No icon"></span>';
const btn = (label, kind, key, current, cls = '') => LIVE
    ? `<button type=button class="sym-btn ${cls}" data-pick="${esc(kind)}" data-key="${esc(key)}" data-cur="${esc(current || '')}">${label}</button>` : '';
const head = title => `<div class=sym-h><h2>${title}</h2></div>`;
const LOCK = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>';

// ---- AX: the rulesets as a grid or a list on the left; the right panel is the rule editor for the selected one
let dr = null, focus = '';           // dr: the rule being edited {key, isNew, label, group, icon, tip, when: [grp], except: [grp], orig}; grp: {words, starts, fields, other: [cond], draft}
const GROUP_LABEL = {role: 'Role', service: 'Service', industry: 'Industry'};
const methodOf = c => 'open_post' in c ? 'open-post' : 'archetype' in c ? 'archetype' : 'pattern' in c ? 'pattern'
    : 'starts' in c ? 'title-starts' : ({title: 'title-has', occupation: 'occupation-has', notes: 'notes-has', field: 'field-has'})[c.in];
const mlabel = m => (M.methods.find(x => x.id === m) || {}).label || m;
const aLabel = id => (M.archetypes.find(a => a.id === id) || {}).label || id;
const fLabel = p => (M.fields.find(f => f.prop === p) || {}).label || p;
// a word as written: `*` stands for any letters. Shown without the asterisks; a cue and a tooltip say where it matches.
const chip = w => {
    const lead = w.startsWith('*'), trail = w.endsWith('*'), core = w.replace(/^\*+|\*+$/g, '').replace(/\*/g, '…');
    const how = lead && trail ? ['sub', 'matches inside words'] : trail ? ['pre', 'matches the start of a word'] : lead ? ['suf', 'matches the end of a word'] : ['', 'matches the whole word'];
    return `<span class="bd-w ${how[0]}" title="${how[1]}">${esc(core || w)}</span>`;
};
function condHtml(c) {
    const m = methodOf(c), l = `<span class=bd-m>${esc(mlabel(m))}</span>`;
    if (m === 'open-post') return `<span class=bd-line>${l}</span>`;
    if (m === 'archetype') return `<span class=bd-line>${l}<span class=bd-w>${esc(aLabel(c.archetype))}</span></span>`;
    if (m === 'pattern') {
        const where = {title: 'post titles', occupation: 'occupations', notes: 'notes'}[c.in];
        return `<span class=bd-line><span class=bd-m>Pattern in ${esc(where)}</span><details class=bd-pat-d><summary class="bd-w pat" title="Pattern in ${esc(where)}: click to show">pattern</summary><code class=bd-rx>${esc(c.pattern)}</code></details></span>`;
    }
    return `<span class=bd-line>${l}<span class=bd-chs>${m === 'field-has' ? `<span class=bd-f>${esc(fLabel(c.field))}</span>` : ''}${(c.has || c.starts).map(chip).join('')}</span></span>`;
}
const PLACE = {title: 'Post title', occupation: 'Occupation', notes: 'Notes'};
const fid = c => c.in === 'field' ? 'f:' + c.field : c.in;
const fname = id => id.startsWith('f:') ? fLabel(id.slice(2)) : PLACE[id] || id;
// alternatives that test the same terms over different fields become one group, the fields listed on it; archetype, pattern and open-post ones ride along unchanged
function groupsOf(list) {
    const gs = [];
    list.forEach(c => {
        const m = methodOf(c);
        if (m === 'open-post' || m === 'archetype' || m === 'pattern') { gs.push({words: [], starts: false, fields: [], other: [c], draft: ''}); return; }
        const words = c.has || c.starts, starts = 'starts' in c, key = (starts ? 's:' : 'h:') + [...words].sort().join('\u0001');
        let g = gs.find(x => x.key === key);
        if (!g) { g = {key, words: [...words], starts, fields: [], other: [], draft: ''}; gs.push(g); }
        if (!g.fields.includes(fid(c))) g.fields.push(fid(c));
    });
    return gs;
}
function condsOf(g) {
    if (g.other.length) return g.other;
    const words = [...g.words, ...(g.draft.trim() ? [g.draft.trim()] : [])];
    if (!words.length) return [];
    if (g.starts) return [{in: 'title', starts: words}];
    return g.fields.map(f => f.startsWith('f:') ? {in: 'field', field: f.slice(2), has: words} : {in: f, has: words});
}
const specOf = d => {
    const s = {label: d.label.trim(), group: d.group, icon: d.icon, tip: d.tip.trim(), when: d.when.flatMap(condsOf)};
    const ex = d.except.flatMap(condsOf);
    if (ex.length) s.except = ex;
    return s;
};
function openDraft(b, group) {
    const d = b ? {key: b.key, isNew: false, label: b.label, group: b.group, icon: b.icon, tip: b.tip || '', when: groupsOf(b.when), except: groupsOf(b.except)}
                : {key: '', isNew: true, label: '', group, icon: '', tip: '', when: [{words: [], starts: false, fields: ['title'], other: [], draft: ''}], except: []};
    d.orig = b ? JSON.stringify(specOf(d)) : '';
    dr = d;
}
const dirty = () => !!dr && JSON.stringify(specOf(dr)) !== dr.orig;
const canSave = () => dirty() && dr.label.trim() && dr.when.flatMap(condsOf).length;
function groupHtml(g, list, i, ro) {
    const rm = ro ? '' : `<button type=button class=bd-rm data-act=rmgrp data-l="${list}" data-i="${i}" title="Remove">×</button>`;
    if (g.other.length) return `<div class="sx-grp other">${g.other.map(condHtml).join('')}${rm}</div>`;
    const f = `${list}${i}`, used = new Set(g.fields);
    const opts = [...Object.keys(PLACE), ...M.fields.map(x => 'f:' + x.prop)].filter(x => !used.has(x));
    const fields = g.starts ? '<span class=sx-in>start of Post title</span>'
        : `<span class=sx-in>in</span>${g.fields.map(x => `<span class="bd-w fld">${esc(fname(x))}${ro ? '' : `<button type=button data-act=rmfield data-l="${list}" data-i="${i}" data-v="${esc(x)}" title="Remove">×</button>`}</span>`).join('')}`
            + (!ro && opts.length ? `<select class="bd-sel sx-add-f" data-addfield data-l="${list}" data-i="${i}"><option value="">+ field</option>${opts.map(x => `<option value="${esc(x)}">${esc(fname(x))}</option>`).join('')}</select>` : '');
    return `<div class=sx-grp><div class=bd-chips>${g.words.map((w, j) => `<span class="bd-w on">${esc(w)}${ro ? '' : `<button type=button data-act=rmword data-l="${list}" data-i="${i}" data-j="${j}" title="Remove">×</button>`}</span>`).join('')}`
        + (ro ? '' : `<input class=bd-in placeholder="Add a term" value="${esc(g.draft)}" data-bind=draft data-l="${list}" data-i="${i}" data-f="${f}" autocomplete=off>`) + `</div>`
        + `<div class=sx-fs>${fields}</div>${rm}</div>`;
}
function sectionHtml(title, list) {
    return `<div class=sx-sec><h4>${title}</h4>${dr[list].map((g, i) => groupHtml(g, list, i)).join('<span class=bd-or>or</span>')}`
        + `<button type=button class="sym-btn sx-more" data-act=addgrp data-l="${list}">+ ${list === 'when' ? 'Alternative' : 'Exception'}</button></div>`;
}
const lock = '<span class=bd-lock title="Set in wiki.yaml (badge_rules), which wins over this page: change it there">' + LOCK + '</span>';
function items() {
    const out = [];
    M.types.forEach(t => out.push({id: 't:' + t.key, group: 'types', name: t.label, ic: icon(t.icon), n: t.n, idle: !t.icon}));
    M.badges.forEach(b => out.push({id: 'b:' + b.key, group: b.group, name: b.label, ic: icon(b.icon), n: b.pages, idle: !b.pages}));
    M.positions.forEach(p => out.push({id: 'p:' + p.key, group: 'positions', name: p.key, ic: p.img ? `<span class=sym-ic>${p.img}</span>` : icon(''), n: p.n, idle: !p.img, depth: p.depth}));
    return out;
}
const GROUPS = [['types', 'Types'], ...M.groups.map(g => [g, GROUP_LABEL[g] || g]), ['positions', 'Positions']];
let sel = '', view = 'grid';
try { view = hydraPrefs.get('hydra-sym-view') === 'list' ? 'list' : 'grid'; } catch (e) { /* remembered only when storage works */ }
function cell(it) {
    const on = it.id === sel && !(dr && dr.isNew) ? ' on' : '', idle = it.idle ? ' idle' : '';
    return view === 'grid'
        ? `<button type=button class="sx-cell${on}${idle}" data-sel="${esc(it.id)}" title="${esc(it.name + ' · ' + it.n.toLocaleString())}">${it.ic}</button>`
        : `<button type=button class="sx-row${on}${idle}" data-sel="${esc(it.id)}"><span class=sx-rn style="padding-left:${(it.depth || 0) * .9}rem">${it.ic}<b>${esc(it.name)}</b></span><span class=num>${it.n.toLocaleString()}</span></button>`;
}
function menu() {
    const all = items();
    return `<div class=sx-menu><div class=sx-bar><span class=dm-view><button type=button data-view=grid class="${view === 'grid' ? 'on' : ''}">Grid</button>`
        + `<button type=button data-view=list class="${view === 'list' ? 'on' : ''}">List</button></span></div>`
        + GROUPS.map(([g, label]) => {
            const rows = all.filter(x => x.group === g), add = LIVE && M.groups.includes(g);
            if (!rows.length && !add) return '';
            return `<section class=sx-g><h3>${esc(label)}${add ? `<button type=button class=sx-add data-act=new data-g="${g}" title="Add" aria-label="Add">+</button>` : ''}</h3>`
                + `<div class="sx-${view}">${rows.map(cell).join('')}</div></section>`;
        }).join('') + '</div>';
}
const btnIcon = (kind, key, cur, html) => LIVE ? `<button type=button class="sx-big pick" data-pick="${esc(kind)}" data-key="${esc(key)}" data-cur="${esc(cur || '')}" title="Choose an icon">${html}</button>` : `<span class=sx-big>${html}</span>`;
function ruleHtml(b) {
    const d = dr;
    if (b && b.source === 'wiki.yaml') return `<div class=sx-top><span class=sx-big>${icon(b.icon)}</span><div><h2>${esc(b.label)}</h2><span class=meta>${n(b.pages, 'page', 'pages')}</span></div>${lock}</div>`
        + (b.tip ? `<p class=sx-tip>${esc(b.tip)}</p>` : '')
        + `<div class=sx-sec><h4>When</h4>${groupsOf(b.when).map((g, i) => groupHtml(g, 'ro', i, true)).join('<span class=bd-or>or</span>')}</div>`;
    const ex = b && b.examples && b.examples.length ? b.examples : [];
    return `<div class=sx-top>${LIVE ? `<button type=button class="sx-big pick" data-act=pickicon title="Choose an icon">${icon(d.icon)}</button>` : `<span class=sx-big>${icon(d.icon)}</span>`}`
        + `<div class=sx-name><input class="bd-in name" placeholder="Name" value="${esc(d.label)}" data-bind=label data-f=label autocomplete=off>`
        + (b ? `<span class=meta>${n(b.pages, 'page', 'pages')}</span>` : '') + `</div></div>`
        + `<input class="bd-in tip" placeholder="Tooltip" value="${esc(d.tip)}" data-bind=tip autocomplete=off>`
        + sectionHtml('When', 'when') + sectionHtml('Except', 'except')
        + (ex.length ? `<div class=sx-sec><h4>Reach</h4><p class=sx-ex>${ex.map(esc).join(' · ')}${b.pages > ex.length ? ` · +${(b.pages - ex.length).toLocaleString()}` : ''}</p></div>` : '')
        + (LIVE ? `<div class=sx-go><button type=button class="sym-btn add" id=sx-save data-act=save ${canSave() ? '' : 'disabled'}>Save</button>`
            + (b && b.source === 'archive' ? `<button type=button class="sym-btn clear" data-act=reset data-key="${esc(b.key)}">${b.builtin ? 'Default' : 'Remove'}</button>` : '')
            + (d.isNew ? '<button type=button class=sym-btn data-act=cancel>Cancel</button>' : '') + '</div>' : '');
}
function detail() {
    if (dr && dr.isNew) return `<div class=sx-detail>${ruleHtml(null)}</div>`;
    const it = items().find(x => x.id === sel);
    if (!it) return '<div class=sx-detail></div>';
    const k = sel.slice(2);
    let body = '';
    if (sel[0] === 't') {
        const t = M.types.find(x => x.key === k);
        body = `<div class=sx-top>${btnIcon('type-icon', k, t.icon, icon(t.icon))}<div><h2>${esc(t.label)}</h2><span class=meta>${t.label.replace(/\s/g, '').toLowerCase() === t.key.toLowerCase() ? '' : esc(t.key) + ' · '}${n(t.n, 'entry', 'entries')}</span></div></div>`
            + (LIVE && t.set ? `<div class=sx-go>${btn('Default', 'type-icon', k, '', 'clear')}</div>` : '');
    } else if (sel[0] === 'p') {
        const p = M.positions.find(x => x.key === k);
        body = `<div class=sx-top>${p.img ? `<span class=sx-big><span class=sym-ic>${p.img}</span></span>` : btnIcon('position-icon', k, '', icon(''))}<div><h2>${esc(p.key)}</h2><span class=meta>${p.outside ? 'outside the rank ladder · ' : ''}${n(p.n, 'holder', 'holders')}</span></div></div>`;
    } else {
        const b = M.badges.find(x => x.key === k);
        if (b.source !== 'wiki.yaml' && (!dr || dr.key !== k)) openDraft(b);
        body = ruleHtml(b);
    }
    return `<div class=sx-detail>${body}</div>`;
}
/* AS3 (owner 2026-11-20): no Links or Image rules sections here (link colours and the Timeline's no-end mark stay settable
   through the archive's rules and the MCP; image rules still apply). AX2: the icon library is reached only through the icon picker */
function picker() {
    if (!pick) return '';
    const ts = Object.keys(M.library);
    return `<div class=sym-pop role=dialog aria-label="Choose an icon"><div class=sym-pop-box>`
        + `<div class=sym-pop-h><b>${esc(pick.key)}</b><input type=search placeholder="Find an icon" id=sym-find autocomplete=off><button type=button class=sym-x data-close>×</button></div>`
        + `<div class=sym-pop-body><div class=sym-pop-grid>${ts.map(t => `<button type=button data-choose="${esc(t)}" class="${t === pick.current ? 'on' : ''}" title="${esc(t)}">${M.library[t].svg}<span>${esc(t)}</span></button>`).join('')}</div>`
        + (LIVE ? '<div class="sym-pop-grid" id=sym-found></div>' : '') + `</div></div></div>`;
}
let findTimer = 0, findSeq = 0;
function findLibrary(q) {
    clearTimeout(findTimer);
    const box = document.getElementById('sym-found');
    if (!box) return;
    q = q.trim();
    if (q.length < 2) { box.innerHTML = ''; return; }
    findTimer = setTimeout(async () => {
        const seq = ++findSeq;
        try {
            const r = await fetch('/symbology/icons?q=' + encodeURIComponent(q));
            const got = r.ok ? await r.json() : [];
            if (seq !== findSeq || !document.getElementById('sym-found')) return;
            got.forEach(x => { extra[x.name] = x.svg; });
            document.getElementById('sym-found').innerHTML = got.map(x => `<button type=button data-choose="${esc(x.name)}" title="${esc(x.name + (x.by ? ' · ' + x.by : ''))}">${x.svg}<span>${esc(x.name)}</span></button>`).join('');
        } catch (e) { /* the library is a bonus: the archive's own icons are still listed */ }
    }, 250);
}
function draw() {
    root.classList.toggle('busy', busy);
    if (!items().some(x => x.id === sel)) sel = (items()[0] || {}).id || '';
    root.innerHTML = (err ? `<p class=sym-err>${esc(err)}</p>` : '') + ''
        + `<div class=sx>${menu()}${detail()}</div>` + picker();
    if (focus) { const el = root.querySelector(`[data-f="${focus}"]`); if (el) { el.focus(); el.setSelectionRange?.(el.value.length, el.value.length); } }
    const f = document.getElementById('sym-find');
    if (f) {
        f.focus();
        f.oninput = () => {
            root.querySelectorAll('.sym-pop-grid:not(#sym-found) [data-choose]').forEach(b => b.hidden = !b.dataset.choose.includes(f.value.trim().toLowerCase()));
            findLibrary(f.value);
        };
    }
}
async function set(kind, key, value) {
    if (busy || !LIVE) return false;
    busy = true; err = ''; pick = null; draw();
    try {
        const r = await fetch('/symbology/set', {method: 'POST', body: JSON.stringify({kind, key, value}),
                                                 headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}});
        const d = await r.json().catch(() => ({error: `The wiki answered ${r.status}`}));
        if (!r.ok || !d.ok) throw new Error(d.error || `The wiki answered ${r.status}`);
        M = d.model; dr = null;
        busy = false; draw();
        return true;
    } catch (e) { err = String(e.message || e); }
    busy = false; draw();
    return false;
}
const slug = t => t.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'badge';
async function saveEdit() {
    if (!canSave()) return;
    const spec = specOf(dr);
    let key = dr.key;
    if (dr.isNew) {
        key = slug(spec.label); const base = key;
        for (let i = 2; M.badges.some(b => b.key === key); i++) key = `${base}-${i}`;
    }
    if (await set('badge-rule', key, JSON.stringify(spec))) { sel = 'b:' + key; draw(); }
}
const listOf = t => dr[t.dataset.l], grpOf = t => listOf(t)[+t.dataset.i];
const addWord = (g, w) => { w = w.trim().replace(/,$/, ''); if (w && !g.words.includes(w)) g.words.push(w); g.draft = ''; };
function act(t) {
    const a = t.dataset.act;
    if (a === 'new') { openDraft(null, t.dataset.g); focus = 'label'; draw(); }
    else if (a === 'cancel') { dr = null; draw(); }
    else if (a === 'save') saveEdit();
    else if (a === 'reset') set('badge-rule', t.dataset.key, '');
    else if (a === 'pickicon') { pick = {kind: 'edit-icon', key: dr.label || 'New rule', current: dr.icon}; draw(); }
    else if (a === 'rmword') { const g = grpOf(t); g.words.splice(+t.dataset.j, 1); focus = t.dataset.l + t.dataset.i; draw(); }
    else if (a === 'rmfield') { const g = grpOf(t); g.fields = g.fields.filter(x => x !== t.dataset.v); if (!g.fields.length) g.fields = ['title']; draw(); }
    else if (a === 'rmgrp') { listOf(t).splice(+t.dataset.i, 1); if (t.dataset.l === 'when' && !dr.when.length) dr.when.push({words: [], starts: false, fields: ['title'], other: [], draft: ''}); draw(); }
    else if (a === 'addgrp') { dr[t.dataset.l].push({words: [], starts: false, fields: ['title'], other: [], draft: ''}); focus = t.dataset.l + (dr[t.dataset.l].length - 1); draw(); }
}
root.addEventListener('click', e => {
    const sv = e.target.closest('[data-view]');
    if (sv) { view = sv.dataset.view; try { hydraPrefs.set('hydra-sym-view', view); } catch (x) { /* optional */ } return draw(); }
    const sl = e.target.closest('[data-sel]');
    if (sl) { if (sel !== sl.dataset.sel || (dr && dr.isNew)) dr = null; sel = sl.dataset.sel; return draw(); }
    const ac = e.target.closest('[data-act]');
    if (ac) return act(ac);
    const t = e.target.closest('[data-pick],[data-choose],[data-close]');
    if (!t) { if (pick && e.target.classList.contains('sym-pop')) { pick = null; draw(); } return; }
    if (t.dataset.close !== undefined) { pick = null; draw(); }
    else if (t.dataset.choose && pick.kind === 'edit-icon') { dr.icon = t.dataset.choose; pick = null; draw(); }
    else if (t.dataset.choose) set(pick.kind, pick.key, t.dataset.choose);
    else if (t.classList.contains('clear')) set(t.dataset.pick, t.dataset.key, '');
    else { pick = {kind: t.dataset.pick, key: t.dataset.key, current: t.dataset.cur}; draw(); }
});
root.addEventListener('input', e => {
    const t = e.target, b = t.dataset.bind;
    if (!b || !dr) return;
    if (t.dataset.l) grpOf(t)[b] = t.value; else dr[b] = t.value;
    const sv = document.getElementById('sx-save');
    if (sv) sv.disabled = !canSave();
});
root.addEventListener('keydown', e => {
    const t = e.target;
    if (t.dataset.bind !== 'draft' || !dr || (e.key !== 'Enter' && e.key !== ',')) return;
    e.preventDefault();
    addWord(grpOf(t), grpOf(t).draft); focus = t.dataset.f; draw();
});
root.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.addfield !== undefined && dr) { if (t.value) { const g = grpOf(t); g.fields.push(t.value); } draw(); }
});
addEventListener('keydown', e => { if (e.key === 'Escape' && pick) { pick = null; draw(); } });
draw();
})();
