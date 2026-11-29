/* symbology.js — the Symbology page (wiki/look/symbology.py builds the data; wiki/look/symrules.py the panes). The list of
   marks on the left; on the right one pane for whichever is chosen, drawn for every group from the same description: the
   keys its rule file declares, a control for each by its kind (assets/rulectl.js), the rule's source, what it reaches and
   what is wrong with it. Save writes the changed keys at once (POST /symbology/set), the page is redrawn from what the
   rebuilt archive says. Table opens the Rules window: a group's rules in one table, with bulk changes. */
(() => {
let M = JSON.parse(document.getElementById('sym-data').textContent);
const LIVE = !!window.SYM_LIVE, root = document.getElementById('sym'), R = window.RuleCtl;
const esc = R.esc, ti = R.ti;
const n = (x, one, many) => `${x.toLocaleString()} ${x === 1 ? one : many}`;
let busy = false, err = '', pick = null;            // pick: {file, key, current, bulk?} while the icon picker is open
const extra = {};            // icons found in this machine's library by the picker's search: {name: svg}
const icon = t => t && extra[t] ? `<span class=sym-ic title="${esc(t)}">${extra[t]}</span>` : t && M.library[t] ? `<span class=sym-ic title="${esc(t)}">${M.library[t].svg}</span>` : '<span class="sym-ic none" title="No icon"></span>';

// ---- the Atlas's classes: each drawn as the map draws it, the style's colours for the mode shown, on its land.
// The Atlas is one standard style, so the page's theme never colours these; only the light / dark mode picks a variant.
const ATLAS = [['p', 'points'], ['l', 'lines'], ['a', 'areas']];
const mode = () => {
    const r = document.documentElement, v = getComputedStyle(r).getPropertyValue('--theme-mode').trim();
    return (v ? v === 'dark' : r.dataset.mode === 'dark' || (r.dataset.mode !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)) ? 'dark' : 'light';
};
const widthMax = w => Array.isArray(w) ? Math.max(...w.map(s => s[1])) : w;
function atlasMark(t, a, m = mode()) {
    const bg = `background:${esc(M.atlas.land[m].fill)}`;
    if (t === 'p') return `<span class=sym-ic style="${bg}${a.colour ? `;color:${esc(a.colour[m])}` : ''}">${a.svg}</span>`;
    if (t === 'l') {
        const w = Math.min(4.5, Math.max(1.4, widthMax(a.width) * 1.2)), d = 'M2 15C8 15 11 5 18 5', dash = a.dash ? ` stroke-dasharray="${a.dash.map(x => x * w).join(' ')}"` : '';
        return `<span class=sym-ic style="${bg}"><svg viewBox="0 0 20 20" fill=none stroke-linecap=round>`
            + (a.casing ? `<path d="${d}" stroke="${esc(a.casing[m])}" stroke-width="${w + 1.6}"/>` : '')
            + `<path d="${d}" stroke="${esc(a[m])}" stroke-width="${w}" opacity="${a.opacity ?? 1}"${dash}/></svg></span>`;
    }
    const s = a[m];
    return `<span class=sym-ic style="${bg}"><svg viewBox="0 0 20 20"><rect x=3 y=3 width=14 height=14 rx=2 fill="${esc(s.fill)}" stroke="${esc(s.outline || 'currentColor')}" ${s.outline ? '' : 'stroke-opacity=".3" '}stroke-width="1.2"/></svg></span>`;
}
const archIc = a => `<span class=sym-ic${a.colour ? ` style="color:${esc(a.colour)}"` : ''}>${a.icon}</span>`;

// ---- the list
const GROUP_LABEL = {role: 'Role', service: 'Service', industry: 'Industry'};
function items() {
    const out = [];
    M.types.forEach(t => out.push({id: 't:' + t.key, group: 'types', name: t.label, ic: icon(t.icon), n: t.n, idle: !t.icon}));
    M.badges.forEach(b => out.push({id: 'b:' + b.key, group: b.group, name: b.label, ic: icon(b.icon), n: b.pages, idle: !b.pages}));
    M.positions.forEach(p => out.push({id: 'p:' + p.key, group: 'positions', name: p.key, ic: p.img ? `<span class=sym-ic>${p.img}</span>` : icon(''), n: p.n, idle: !p.img, depth: p.depth}));
    M.rarity.forEach(r => out.push({id: 'r:' + r.level, group: 'rarity', name: r.name, ic: r.mark ? `<span class=sym-ic>${r.mark}</span>` : icon(''), n: r.n, idle: !r.n}));
    M.archetypeMarks.forEach(a => out.push({id: 'a:' + a.id, group: 'archetypes', name: a.label, ic: archIc(a)}));
    for (const [t, list] of ATLAS) M.atlas[list].forEach(a => out.push({id: `x:${t}/${a.id}`, group: 'atlas-' + list, name: a.label, ic: atlasMark(t, a)}));
    return out;
}
const GROUPS = [['types', 'Types'], ...M.groups.map(g => [g, GROUP_LABEL[g] || g]), ['positions', 'Positions'], ['rarity', 'Rarity'], ['archetypes', 'Archetypes'], ['atlas-points', 'Atlas points'], ['atlas-lines', 'Atlas lines'], ['atlas-areas', 'Atlas areas']];
const TAB_LABEL = {'atlas-points': 'Points', 'atlas-lines': 'Lines', 'atlas-areas': 'Areas'};
let sel = '', view = 'grid', size = 1;
try { const z = hydraPrefs.get('hydra-sym-size'); if (z !== null && z !== undefined && z !== '') size = Math.max(0, Math.min(2, +z || 0)); } catch (e) { /* remembered only when storage works */ }
try { view = hydraPrefs.get('hydra-sym-view') === 'list' ? 'list' : 'grid'; } catch (e) { /* remembered only when storage works */ }
function cell(it) {
    const on = it.id === sel && !draft ? ' on' : '', idle = it.idle ? ' idle' : '';
    return view === 'grid'
        ? `<button type=button class="sx-cell${on}${idle}" data-sel="${esc(it.id)}" title="${esc(it.n == null ? it.name : it.name + ' · ' + it.n.toLocaleString())}">${it.ic}</button>`
        : `<button type=button class="sx-row${on}${idle}" data-sel="${esc(it.id)}"><span class=sx-rn style="padding-left:${(it.depth || 0) * .9}rem">${it.ic}<b>${esc(it.name)}</b></span><span class=num>${it.n == null ? '' : it.n.toLocaleString()}</span></button>`;
}
function menu() {
    const all = items();
    return `<div class=sx-menu><div class=sx-bar><span class=sx-size><button type=button data-size=-1 aria-label="Smaller"${size === 0 ? ' disabled' : ''}>−</button><button type=button data-size=1 aria-label="Larger"${size === 2 ? ' disabled' : ''}>+</button></span><span class=dm-view><button type=button data-view=grid class="${view === 'grid' ? 'on' : ''}">Grid</button>`
        + `<button type=button data-view=list class="${view === 'list' ? 'on' : ''}">List</button></span></div>`
        + GROUPS.map(([g, label]) => {
            const rows = all.filter(x => x.group === g), add = LIVE && M.groups.includes(g);
            if (!rows.length && !add) return '';
            return `<section class=sx-g><h3>${esc(label)}${add ? `<button type=button class=sx-add data-act=new data-g="${g}" title="Add" aria-label="Add">+</button>` : ''}</h3>`
                + `<div class="sx-${view}">${rows.map(cell).join('')}</div></section>`;
        }).join('') + '</div>';
}

// ---- the pane: state kept per selection, so a change in one place keeps what is half-edited in another
const ed = {};                      // {pane id: {key: edited value}}
const shown = {};                   // {pane id: Set of keys added with "+ Key"}
let ui = {menu: false, reach: false, open: new Set(), shut: new Set(), win: false, tab: '', chk: new Set(), find: ''};
let draft = null;                   // a badge being made: {group, name, icon, ed, key list}
const slug = t => t.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'badge';
const slots = () => [...new Set(M.archetypeMarks.map(a => a.colour).filter(Boolean))];
const paneOf = id => M.panes[id];
const nameKey = P => ({k: 'label', kind: 'text', h: 'Name', v: P.name});

// the keys a pane draws: the declared ones, and the facts the page adds to a group (what a type is, what sets a rarity level)
function keysOf(P) {
    const ks = P.keys.map(k => P.group === 'atlas-points' && k.k === 'group' ? {...k, sw: P.groups} : k);
    if (P.id[0] === 't') ks.push({k: 'schema', h: 'Schema', kind: 'fixed', sec: 'Entry', always: true, v: P.schemaKey});
    if (P.id[0] === 'p' && !ks.some(k => k.k === 'icon')) { /* a position's icon is its box */ }
    if (P.group === 'atlas-points') ks.push({k: 'binds', h: 'Binds', kind: 'fixed', sec: 'Paints', always: true, v: P.binds});
    if (P.id[0] === 'r') {
        if (P.colour) ks.push({k: 'colour', h: 'Colour', kind: 'token', sec: 'Scale', always: true, v: P.colour, tone: P.tone});
        ks.push({k: 'rows', h: 'Entries', kind: 'reasons', sec: 'Set by', always: true, v: P.rows},
                {k: 'arch', h: 'Archetypes', kind: 'rows', sec: 'Set by', always: true, v: P.byArchetype},
                {k: 'pos', h: 'Positions', kind: 'rows', sec: 'Set by', always: true, v: P.byPosition});
    }
    return ks;
}
const baseOf = P => P._e || (P._e = Object.fromEntries([['label', P.name], ...keysOf(P).map(k => [k.k, R.edit(k)])]));
const E = P => ed[P.id] || (ed[P.id] = {});
const keyById = (P, id) => id === 'label' ? nameKey(P) : keysOf(P).find(k => k.k === id);
const evOf = (P, k) => k.k in E(P) ? E(P)[k.k] : baseOf(P)[k.k];
const changed = P => Object.keys(E(P)).filter(id => { const k = keyById(P, id); return k && !R.same(k, E(P)[id], baseOf(P)[id]); });
const dirty = P => !!P && changed(P).length > 0;
const filled = (P, k) => {
    if (k.always || (shown[P.id] && shown[P.id].has(k.k))) return true;
    const v = evOf(P, k);
    return k.kind === 'toggle' ? !!v : Array.isArray(v) ? v.length > 0 : v != null && v !== '' && (typeof v !== 'object' || Object.values(v).some(Boolean));
};
const ctxOf = P => ({M, mode: mode(), slots: slots(), ro: P.locked, col: atlasCol(P)});
function atlasCol(P) { return P.id[0] === 'x' && P.id[2] === 'l' ? (R.out(keyById(P, 'colour'), evOf(P, keyById(P, 'colour'))) || {})[mode()] || 'var(--link)' : 'var(--link)'; }

// the Atlas class as the page's marks draw it, from the values being edited
function atlasOf(P) {
    const g = k => { const key = keyById(P, k); return key ? evOf(P, key) : null; };
    const t = P.id[2], base = M.atlas[ATLAS.find(x => x[0] === t)[1]].find(x => x.id === P.key);
    if (t === 'l') { const c = g('colour') || {}, cs = g('casing'), w = g('width') || (Array.isArray(base.width) ? base.width : [[0, base.width]]); return {...base, light: c.light || base.light, dark: c.dark || base.dark, width: w.length === 1 ? w[0][1] : w, dash: g('dash') && g('dash').length ? g('dash') : null, opacity: g('opacity') ?? base.opacity, casing: cs && cs.light ? cs : null}; }
    if (t === 'a') { const f = g('fill') || {}, o = g('outline') || {}; return {...base, light: {fill: f.light || base.light.fill, outline: o.light}, dark: {fill: f.dark || base.dark.fill, outline: o.dark}}; }
    const grp = g('group');
    return {...base, colour: grp && P.groups[grp] ? P.groups[grp] : base.colour};
}
const zoomsOf = l => { const w = Array.isArray(l.width) ? [...l.width].sort((a, b) => a[0] - b[0]).map(s => s[0]) : [6]; return [w[0], w[Math.floor(w.length / 2)], w[w.length - 1]].filter((z, i, a) => a.indexOf(z) === i); };
function mapLine(l, z, W, H, m = mode()) {
    const land = M.atlas.land[m].fill, water = (M.atlas.areas.find(a => a.id === 'water') || {})[m], w = (Array.isArray(l.width) ? R.widthAt([...l.width].sort((a, b) => a[0] - b[0]), z) : l.width) * 1.6;
    const d = `M-4 ${H * .72} C ${W * .3} ${H * .74}, ${W * .45} ${H * .2}, ${W + 4} ${H * .26}`, dash = l.dash ? ` stroke-dasharray="${l.dash.map(x => x * w).join(' ')}"` : '';
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice"><rect width=${W} height=${H} fill="${esc(land)}"/>`
        + (water ? `<path d="M${W * .62} ${H} C ${W * .7} ${H * .7}, ${W * .9} ${H * .62}, ${W} ${H * .55} L${W} ${H}Z" fill="${esc(water.fill)}"/>` : '')
        + (l.casing ? `<path d="${d}" fill=none stroke="${esc(l.casing[m])}" stroke-width="${w + 1.6}" stroke-linecap=round />` : '')
        + `<path d="${d}" fill=none stroke="${esc(l[m])}" stroke-width="${w}" opacity="${l.opacity ?? 1}" stroke-linecap=round${dash}/></svg>`;
}
function mapPoint(p, m, W, H) {
    const land = M.atlas.land[m].fill, col = p.colour ? p.colour[m] : 'var(--ink)', inner = p.svg.replace(/<svg[^>]*>/, '').replace('</svg>', '');
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice"><rect width=${W} height=${H} fill="${esc(land)}"/>`
        + `<g transform="translate(${W / 2 - 11} ${H / 2 - 11}) scale(.9167)" color="${esc(col)}" fill=none stroke="currentColor" stroke-width=2 stroke-linecap=round stroke-linejoin=round>${inner}</g></svg>`;
}
function mapArea(a, m, W, H) {
    const s = a[m], land = M.atlas.land[m].fill;
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice"><rect width=${W} height=${H} fill="${esc(land)}"/><path d="M${W * .2} ${H * .25} L${W * .75} ${H * .15} L${W * .85} ${H * .7} L${W * .3} ${H * .85}Z" fill="${esc(s.fill)}" stroke="${esc(s.outline || 'none')}" stroke-width=1.4 /></svg>`;
}
const chipOf = (ic, label, cls = '', col = '') => `<span class="bchip${cls}"${col ? ` style="color:${esc(col)}"` : ''}>${ic}<span>${esc(label)}</span></span>`;
function strip(P) {
    const g = P.id[0], t = g === 'x' ? P.id[2] : '';
    if (g === 'b') {                                            // the badge among the others of its group, as the entry pages draw them
        const mine = evOf(P, keyById(P, 'group')), name = evOf(P, nameKey(P));
        return `<div class=qchips>${M.badges.filter(x => x.group === mine).map(x => x.key === P.key ? chipOf(M.library[P.token] ? M.library[P.token].svg : '', name, ' hl') : chipOf(M.library[x.icon] ? M.library[x.icon].svg : '', x.label, x.pages ? '' : ' dim')).join('')}</div>`;
    }
    if (g === 'p') return `<div class=ladder>${M.positions.filter(x => !x.outside).map(x => `<div class="qlv${x.key === P.key ? ' on' : ''}" style="margin-left:${x.depth * 1.1}rem">${x.img ? `<span class=sym-ic>${x.img}</span>` : '<span class="sym-ic none"></span>'}${esc(x.key)}<span class=sa-n>${n(x.n, 'holder', 'holders')}</span></div>`).join('')}</div>`;
    if (g === 'r') return `<div class=gems>${M.rarity.filter(r => r.level).map(r => `<span class="${'r:' + r.level === P.id ? 'qbig' : ''}" style="color:var(--rarity-${r.level})" title="${esc(r.name)}">${r.mark}</span>`).join('')}</div>`;
    if (g === 'a') { const a = M.archetypeMarks.find(x => x.id === P.key); return a ? `<div class=qchips>${chipOf(a.icon, evOf(P, nameKey(P)), ' hl', evOf(P, keyById(P, 'colour')) || a.colour)}</div>` : ''; }
    if (!t) return '';
    const a = atlasOf(P);
    if (t === 'l') return `<div class=qstrip>${zoomsOf(a).map(z => `<figure>${mapLine(a, z, 140, 50)}<figcaption>zoom ${z}</figcaption></figure>`).join('')}</div>`;
    if (t === 'p') return `<div class=qstrip>${['light', 'dark'].map(m => `<figure>${mapPoint(a, m, 140, 50)}<figcaption>${m}</figcaption></figure>`).join('')}</div>`;
    return `<div class=qstrip>${['light', 'dark'].map(m => `<figure>${mapArea(a, m, 140, 50)}<figcaption>${m}</figcaption></figure>`).join('')}</div>`;
}

// ---- header, sections, reach
const mark = (fs, id) => fs.length ? `<button type=button class="sa-mark${fs.some(f => f.lv !== 'info') ? ' warn' : ''}" data-open="${esc(id)}" title="${esc(fs.map(f => f.text).join(' '))}">${ti(fs.some(f => f.lv !== 'info') ? 'alert-triangle' : 'info-circle')}</button>` : '';
const fline = (fs, id) => fs.filter(f => (f.lv !== 'info' && !ui.shut.has(id)) || ui.open.has(id)).map(f => `<div class="sa-fl${f.lv === 'info' ? ' sa-info' : ''}">${esc(f.text)}</div>`).join('');
const findsOf = (P, k) => P.find.filter(f => (f.k || '') === k);
function iconBox(P) {
    const html = P.id[0] === 'x' && P.id[2] !== 'p' ? atlasMark(P.id[2], atlasOf(P)) : P.id[0] === 'r' ? (M.rarity.find(r => 'r:' + r.level === P.id) || {}).mark ? `<span class=sym-ic>${M.rarity.find(r => 'r:' + r.level === P.id).mark}</span>` : icon('')
        : P.id[0] === 'p' ? (M.positions.find(p => p.key === P.key) || {}).img ? `<span class=sym-ic>${M.positions.find(p => p.key === P.key).img}</span>` : icon('')
        : P.id[0] === 'a' ? archIc(M.archetypeMarks.find(a => a.id === P.key) || {icon: ''}) : P.id[0] === 'x' ? atlasMark('p', atlasOf(P)) : icon(P.token);
    const can = LIVE && !P.locked && ['t', 'b', 'p', 'a'].includes(P.id[0]) || (LIVE && P.group === 'atlas-points');
    const file = P.iconFile || P.file;
    return can ? `<button type=button class="sx-big sa-ic pick" data-pick="${esc(file)}" data-key="${esc(P.key)}" data-cur="${esc(P.token || '')}" data-up="${esc(file)}" data-ukey="${esc(P.key)}" title="${esc(P.token ? P.token + ' · ' : '')}Choose an icon, or drop an .svg or .png here">${html}</button>`
        : `<span class="sx-big sa-ic">${html}</span>`;
}
function menuHtml(P) {
    const s = P.src, h = P.hist, it = [];
    if (LIVE && !P.locked && s.act === 'override') it.push(['copy', `Override in ${P.to}`, 'override']);
    if (LIVE && !P.locked && s.act === 'reset') it.push(['arrow-back-up', s.actText || 'Reset to default', 'reset']);
    if (P.file) it.push(['file-text', `Open ${P.to}`, 'file']);
    if (LIVE && h) it.push(['history', `Undo “${h.said}” · ${h.at}`, 'revert']);
    return `<div class=sa-menu role=menu>${it.map(([i, l, a]) => `<button type=button role=menuitem data-act="${a}">${ti(i)}<span>${esc(l)}</span></button>`).join('')}</div>`;
}
function head(P) {
    const s = P.src, d = dirty(P), nm = evOf(P, nameKey(P)), fs = P.find.filter(f => !f.k || f.k === 'icon');
    const srcName = s.tag === 'Package' ? (s.who || '').replace(/^hydra\//, '') : s.tag;
    const lock = s.lock ? ti('lock') : s.tag === 'Package' ? ti('package') : s.tag === 'Archive' ? ti('archive') : '';
    const btn = (a, i, t, dis, hot) => `<button type=button class="sa-b${hot ? ' hot' : ''}" data-act="${a}" ${dis ? 'disabled' : ''} title="${t}">${ti(i)}</button>`;
    return `<div class=sa-head>${iconBox(P)}<div class=sa-title>${P.fixedName || P.locked ? `<b>${esc(P.name)}</b>` : `<input value="${esc(nm)}" data-k=label data-a=text aria-label=Name autocomplete=off>`}`
        + `<span class=sa-sub>${esc(P.kind)}<span class="sa-src ${s.tag.toLowerCase().replace('.', '')}" title="${esc((s.who ? s.who + ' · ' : '') + s.file)}">${lock}${esc(srcName)}</span>${mark(fs, 'icon')}</span></div>`
        + `<div class=sa-acts>${LIVE ? btn('save', 'device-floppy', 'Save', !d, d) + btn('revert-edits', 'arrow-back-up', 'Revert', !d) : ''}${btn('table', 'table', 'All of them in a table')}${LIVE ? `<button type=button class="sa-b${ui.menu ? ' on' : ''}" data-act=menu title="More" aria-haspopup=menu>${ti('dots')}</button>` : ''}</div>${ui.menu ? menuHtml(P) : ''}</div>` + fline(fs, 'icon');
}
function sectionsHtml(P) {
    const all = keysOf(P), ks = all.filter(k => filled(P, k)), more = all.filter(k => !filled(P, k) && !['fixed', 'reasons', 'rows', 'token'].includes(k.kind));
    const order = [...new Set(all.map(k => k.sec))].filter(Boolean), cx = ctxOf(P);
    const secs = order.map(sec => {
        const rows = ks.filter(k => k.sec === sec);
        if (!rows.length) return '';
        return `<section class=sa-sec><h4>${esc(sec)}</h4><div class=sa-grid>${rows.map(k => {
            const fs = findsOf(P, k.k);
            return `<div class=sa-k>${esc(k.h)}${mark(fs, k.k)}</div><div class=sa-v data-key="${esc(k.k)}">${R.draw(k, evOf(P, k), cx)}${fline(fs, k.k)}</div>`;
        }).join('')}</div></section>`;
    }).join('');
    const add = LIVE && !P.locked && more.length ? `<div class=sa-more><select class="sa-sel sa-addkey" data-addkey><option value="">+ Key</option>${more.map(k => `<option value="${esc(k.k)}">${esc(k.h)}</option>`).join('')}</select></div>` : '';
    return secs + add;
}
const href = b => LIVE ? `/e/${b}` : `e-${b}.html`;
function reachHtml(P) {
    const r = P.reach || {}, parts = [];
    if (r.n != null) parts.push(`<b>${r.n.toLocaleString()}</b> ${esc(r.n === 1 ? r.unit[0] : r.unit[1])}`);
    if (r.paints && r.paints.length) parts.push(esc(r.paints.join(', ')));
    if (r.tools && r.tools.length) parts.push(esc(r.tools.join(', ')));
    parts.push(`<span class=sa-n>${esc(P.on.join(', '))}</span>`);
    const names = r.names || [], can = names.length || 'xbpra'.includes(P.id[0]), open = can && ui.reach;
    const list = names.length ? `<div class=sa-list>${names.slice(0, 6).map(x => `<div>${x.b ? `<a href="${href(x.b)}">${esc(x.name)}</a>` : esc(x.name)}${x.note ? ` <span class=sa-n>${esc(x.note)}</span>` : ''}</div>`).join('')}${r.n > names.length ? `<span class=sa-n>+${(r.n - names.length).toLocaleString()} more</span>` : ''}</div>` : '';
    return `<section class=sa-sec><h4>Reach</h4><button type=button class="sa-reach${open ? ' open' : ''}" ${can ? 'data-act=reach' : 'disabled'}>${parts.join('<span class=sa-dot>·</span>')}${can ? ti('chevron-right') : ''}</button>${open ? list + strip(P) : ''}</section>`;
}
function paneHtml(P) {
    return `<div class="sa${P.locked ? ' locked' : ''}" data-pane="${esc(P.id)}">${head(P)}<fieldset ${P.locked ? 'disabled' : ''}>${sectionsHtml(P)}</fieldset>${reachHtml(P)}</div>`;
}

// ---- a badge being made: the same pane, from the declared keys
function draftPane() {
    const decl = M.decl.badges.map(k => k.k === 'group' ? {...k, always: true} : k);
    const P = {id: 'new', group: draft.group, kind: `New ${GROUP_LABEL[draft.group] || draft.group} badge`, name: draft.name, file: 'badges', key: '', to: '.hydra/rules/badges.yaml',
               token: draft.icon, src: {tag: 'Archive', file: '.hydra/rules/badges.yaml'}, keys: decl.map(k => ({...k, v: k.k === 'group' ? draft.group : k.kind === 'terms' ? [] : null})),
               reach: {}, on: [], find: [], hist: null, isNew: true};
    P._e = Object.fromEntries([['label', ''], ...keysOf(P).map(k => [k.k, R.edit(k)])]);
    return P;
}
function draftHtml() {
    const P = draftPane(), cx = ctxOf(P), nm = evOf(P, nameKey(P));
    const ic = LIVE ? `<button type=button class="sx-big sa-ic pick" data-pick=badges data-key="" data-cur="${esc(draft.icon)}" data-up=badges data-ukey="${esc(slug(nm || 'badge'))}" title="Choose an icon, or drop an .svg or .png here">${icon(draft.icon)}</button>` : '';
    const ok = nm.trim() && evOf(P, keyById(P, 'when')).flatMap(g => R.out({kind: 'terms'}, [g])).length;
    return `<div class=sa data-pane=new><div class=sa-head>${ic}<div class=sa-title><input value="${esc(nm)}" placeholder="Name" data-k=label data-a=text aria-label=Name autocomplete=off data-focus=label><span class=sa-sub>${esc(P.kind)}</span></div>`
        + `<div class=sa-acts><button type=button class="sa-b${ok ? ' hot' : ''}" data-act=save-new ${ok ? '' : 'disabled'} title=Save>${ti('device-floppy')}</button><button type=button class=sa-b data-act=cancel title=Cancel>${ti('x')}</button></div></div>`
        + sectionsHtml(P) + '</div>';
}

// ---- Rules window (C): a group's rules in one table, columns from the same declared keys
const winGroups = () => GROUPS.filter(([g]) => Object.values(M.panes).some(P => P.group === g)).map(([g, l]) => [g, TAB_LABEL[g] || l]);
function windowHtml() {
    const cur = paneOf(sel), tab = ui.tab || (cur && cur.group) || 'types', Ps = Object.values(M.panes).filter(P => P.group === tab);
    const f = ui.find.toLowerCase(), rows = Ps.filter(P => !f || P.name.toLowerCase().includes(f));
    const ex = Ps[0], cols = ex ? keysOf(ex).filter(k => !['fixed', 'reasons', 'rows', 'token'].includes(k.kind) && k.kind !== 'signs').slice(0, 6) : [];
    const nsel = ui.chk.size, label = (winGroups().find(x => x[0] === tab) || [0, tab])[1];
    const findN = P => P.find.filter(x => x.lv !== 'info').length;
    const bulk = nsel ? `<div class=rw-bulk><b>${nsel} selected</b>${cols.some(k => k.k === 'group') ? `<select class=sa-sel data-bulk=group><option value="">Group</option>${(cols.find(k => k.k === 'group').opts || []).map(([o, l]) => `<option value="${esc(o)}">${esc(l)}</option>`).join('')}</select>` : ''}`
        + `<button type=button class=sym-btn data-bulk=icon>Icon</button>${tab === 'atlas-lines' ? '<button type=button class=sym-btn data-bulk=wide>Width ×1.25</button><button type=button class=sym-btn data-bulk=narrow>Width ×0.8</button>' : ''}<button type=button class=sym-btn data-bulk=reset>Reset</button><button type=button class=sym-btn data-act=unchk>Clear</button></div>` : '';
    return `<div class=rw role=dialog aria-label="Rules"><div class=rw-h><h2>${esc(label)}</h2><span class=qsp></span><label class=qfind>${ti('search')}<input data-find placeholder="Find" aria-label=Find value="${esc(ui.find)}"></label><button type=button class=pn-tool data-act=close title="Close (Esc)">${ti('x')}</button></div>`
        + `<div class=rw-tabs>${winGroups().map(([g, l]) => `<button type=button class="${g === tab ? 'on' : ''}" data-tab="${g}">${esc(l)}</button>`).join('')}</div>${bulk}`
        + `<div class=rw-t><table><thead><tr><th><input type=checkbox data-chkall aria-label=All${rows.length && rows.every(P => ui.chk.has(P.id)) ? ' checked' : ''}></th><th></th><th>Name</th>${cols.map(k => `<th>${esc(k.h)}</th>`).join('')}<th>Source</th><th>Reach</th><th></th></tr></thead><tbody>`
        + rows.map(P => `<tr class="${ui.chk.has(P.id) ? 'on' : ''}${P.id === sel ? ' qcur' : ''}" data-row="${esc(P.id)}"><td><input type=checkbox data-chk="${esc(P.id)}" ${ui.chk.has(P.id) ? 'checked' : ''}></td><td class=qic>${rowIcon(P)}</td><td><b>${esc(P.name)}</b></td>`
            + cols.map(k => { const kk = keyById(P, k.k); return `<td>${kk ? R.cell(kk, kk.v) : ''}</td>`; }).join('')
            + `<td><span class="sa-src ${P.src.tag.toLowerCase().replace('.', '')}">${esc(P.src.tag === 'Package' ? (P.src.who || '').replace(/^hydra\//, '') : P.src.tag)}</span></td><td class=qnum>${P.reach.n != null ? P.reach.n.toLocaleString() : esc((P.reach.paints || []).join(', '))}</td>`
            + `<td>${findN(P) ? `<span class=fdc title="${esc(P.find.map(x => x.text).join(' '))}">${ti('alert-triangle')}${findN(P)}</span>` : ''}</td></tr>`).join('')
        + `</tbody></table></div><div class=rw-f><span class=qsp></span><span class=def>${esc(ex ? ex.to : '')}</span></div></div>`;
}
function rowIcon(P) {
    const it = items().find(x => x.id === P.id);
    return it ? it.ic : icon(P.token);
}

// ---- icon picker (unchanged: the archive's own and hydra's icons, then this machine's library)
function picker() {
    if (!pick) return '';
    const ts = Object.keys(M.library);
    return `<div class=sym-pop role=dialog aria-label="Choose an icon"><div class=sym-pop-box>`
        + `<div class=sym-pop-h><b>${esc(pick.bulk ? `${ui.chk.size} selected` : pick.key || 'New badge')}</b><input type=search placeholder="Find an icon" id=sym-find autocomplete=off><button type=button class=sym-x data-close>×</button></div>`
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

// ---- drawing
let focusNext = '';
function draw() {
    root.classList.toggle('busy', busy);
    if (!draft && !items().some(x => x.id === sel)) sel = (items()[0] || {}).id || '';
    const keep = ['.sx-menu', '.sx-detail', '.rw-t'].map(s => { const e = root.querySelector(s); return [s, e ? e.scrollTop : 0]; });
    const P = draft ? null : paneOf(sel);
    root.innerHTML = (err ? `<p class=sym-err>${esc(err)}</p>` : '')
        + `<div class=sx data-sz="${size}">${menu()}<div class=sx-detail>${draft ? draftHtml() : P ? paneHtml(P) : ''}</div></div>` + (ui.win ? windowHtml() : '') + picker();
    keep.forEach(([s, y]) => { const e = root.querySelector(s); if (e) e.scrollTop = y; });
    const w = root.querySelector('.rw');
    if (w) { const r = root.querySelector('.sx').getBoundingClientRect(); w.style.setProperty('--rw-left', Math.max(8, r.left - 8) + 'px'); }
    if (focusNext) { const [k, i] = focusNext.split(':'), el = root.querySelector(`input[data-k="${k}"]${i !== undefined ? `[data-i="${i}"]` : ''}`) || root.querySelector(`[data-focus="${k}"]`); if (el) { el.focus(); el.setSelectionRange?.(el.value.length, el.value.length); } focusNext = ''; }
    const f = document.getElementById('sym-find');
    if (f) {
        f.focus();
        f.oninput = () => {
            root.querySelectorAll('.sym-pop-grid:not(#sym-found) [data-choose]').forEach(b => b.hidden = !b.dataset.choose.includes(f.value.trim().toLowerCase()));
            findLibrary(f.value);
        };
    }
}
function syncSave() {
    const P = draft ? draftPane() : paneOf(sel), s = root.querySelector('[data-act=save],[data-act=save-new]'), r = root.querySelector('[data-act=revert-edits]');
    if (!s || !P) return;
    const d = draft ? !!(evOf(P, nameKey(P)).trim() && evOf(P, keyById(P, 'when')).flatMap(g => R.out({kind: 'terms'}, [g])).length) : dirty(P);
    s.disabled = !d; s.classList.toggle('hot', d);
    if (r) r.disabled = !d;
}

// ---- writing
async function post(path, body) {
    const r = await fetch(path, {method: 'POST', body: JSON.stringify(body), headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}});
    const d = await r.json().catch(() => ({error: `The wiki answered ${r.status}`}));
    if (!r.ok || !d.ok) throw new Error(d.error || `The wiki answered ${r.status}`);
    return d;
}
async function write(body, after) {
    if (busy || !LIVE) return false;
    busy = true; err = ''; pick = null; ui.menu = false; draw();
    try {
        const d = await post('/symbology/set', body);
        M = d.model;
        if (after) after(d);
        busy = false; draw();
        return true;
    } catch (e) { err = String(e.message || e); }
    busy = false; draw();
    return false;
}
async function save() {
    const P = paneOf(sel);
    if (!dirty(P)) return;
    const path = {};
    changed(P).forEach(id => { path[id] = id === 'label' ? E(P).label.trim() : R.out(keyById(P, id), E(P)[id]); });
    const id = P.id;
    if (await write({file: P.file, key: P.key, path}, () => { delete ed[id]; })) sel = id;
}
async function saveNew() {
    const P = draftPane(), path = {label: evOf(P, nameKey(P)).trim(), icon: draft.icon || null};
    keysOf(P).forEach(k => { if (k.k in E(P) && k.k !== 'label') path[k.k] = R.out(k, E(P)[k.k]); });
    path.group = evOf(P, keyById(P, 'group'));
    let key = slug(path.label); const base = key;
    for (let i = 2; M.badges.some(b => b.key === key); i++) key = `${base}-${i}`;
    if (await write({file: 'badges', key, path}, () => { draft = null; delete ed.new; sel = 'b:' + key; })) draw();
}
async function each(list, f) {            // the Rules window's bulk changes: one write each, the page from the last
    for (const P of list) if (!(await write(f(P)))) return;
}

// ---- events
function actPane(t, P) {
    const id = t.dataset.k, k = keyById(P, id);
    if (!k) return null;
    const r = t.matches('input.sa-add[data-a=draft]') ? null : R.act(t, evOf(P, k), k);
    if (!r) return null;
    E(P)[id] = r.ev; focusNext = r.focus || '';
    return r;
}
root.addEventListener('click', e => {
    const t = e.target.closest('button,[data-sel],[data-row],input[type=checkbox],[data-tab]');
    if (!t) { if (pick && e.target.classList.contains('sym-pop')) { pick = null; draw(); } return; }
    const d = t.dataset;
    if (d.size) { size = Math.max(0, Math.min(2, size + +d.size)); try { hydraPrefs.set('hydra-sym-size', String(size)); } catch (x) { /* optional */ } return draw(); }
    if (d.view) { view = d.view; try { hydraPrefs.set('hydra-sym-view', view); } catch (x) { /* optional */ } return draw(); }
    if (d.sel) { if (sel !== d.sel || draft) { draft = null; ui = {...ui, menu: false, reach: false, open: new Set(), shut: new Set()}; } sel = d.sel; return draw(); }
    if (d.open) { const warn = t.classList.contains('warn'), s = warn ? ui.shut : ui.open; s.has(d.open) ? s.delete(d.open) : s.add(d.open); return draw(); }
    if (d.tab) { ui.tab = d.tab; ui.chk.clear(); return draw(); }
    if (d.row && e.target.tagName !== 'INPUT') { sel = d.row; draft = null; return draw(); }
    if (d.chk) { ui.chk.has(d.chk) ? ui.chk.delete(d.chk) : ui.chk.add(d.chk); return draw(); }
    if (d.chkall !== undefined) { const ps = Object.values(M.panes).filter(P => P.group === (ui.tab || paneOf(sel).group)); const all = ps.every(P => ui.chk.has(P.id)); ps.forEach(P => all ? ui.chk.delete(P.id) : ui.chk.add(P.id)); return draw(); }
    if (d.bulk) return bulk(d.bulk);
    if (d.act) return act(t);
    if (d.close !== undefined) { pick = null; return draw(); }
    if (d.choose) {
        if (pick.bulk) { const v = d.choose, ps = [...ui.chk].map(paneOf); pick = null; return each(ps, P => ({file: P.iconFile || P.file, key: P.key, path: 'icon', value: v})); }
        if (!pick.key && draft) { draft.icon = d.choose; pick = null; return draw(); }
        const v = d.choose; return write({file: pick.file, key: pick.key, path: 'icon', value: v});
    }
    if (d.pick !== undefined) { pick = {file: d.pick, key: d.key, current: d.cur}; return draw(); }
    const P = draft ? draftPane() : paneOf(sel);
    if (P && d.k && d.a) { if (actPane(t, P)) { draw(); syncSave(); } }
});
function act(t) {
    const a = t.dataset.act, P = paneOf(sel);
    if (a === 'new') { draft = {group: t.dataset.g, name: '', icon: ''}; ed.new = {when: [R.newGroup()]}; sel = ''; return draw(); }
    if (a === 'cancel') { draft = null; delete ed.new; return draw(); }
    if (a === 'save') return save();
    if (a === 'save-new') return saveNew();
    if (a === 'revert-edits') { delete ed[P.id]; return draw(); }
    if (a === 'table') { ui.win = true; ui.tab = ''; return draw(); }
    if (a === 'menu') { ui.menu = !ui.menu; return draw(); }
    if (a === 'reach') { ui.reach = !ui.reach; return draw(); }
    if (a === 'close') { ui.win = false; return draw(); }
    if (a === 'unchk') { ui.chk.clear(); return draw(); }
    if (a === 'override') return write({act: 'override', file: P.file, key: P.key});
    if (a === 'reset') return write({file: P.file, key: P.key, path: '', value: null});
    if (a === 'revert') return write({act: 'revert', file: P.file});
    if (a === 'file') { ui.menu = false; draw(); window.open('/symbology/file?f=' + encodeURIComponent(P.file), '_blank', 'noopener'); }
}
function bulk(a) {
    const ps = [...ui.chk].map(paneOf);
    if (a === 'icon') { pick = {bulk: true, current: ''}; return draw(); }
    if (a === 'reset') return each(ps.filter(P => P.src.act === 'reset'), P => ({file: P.file, key: P.key, path: '', value: null}));
    if (a === 'wide' || a === 'narrow') {
        const f = a === 'wide' ? 1.25 : .8;
        return each(ps.filter(P => P.file === 'atlas-lines'), P => ({file: P.file, key: P.key, path: 'width', value: keysOf(P).find(k => k.k === 'width').v.map(([z, w]) => [z, Math.round(w * f * 100) / 100])}));
    }
}
root.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.bulk === 'group') { if (t.value) { const ps = [...ui.chk].map(paneOf), v = t.value; each(ps, P => ({file: P.file, key: P.key, path: 'group', value: v})); } return; }
    if (t.dataset.addkey !== undefined) { if (t.value) { const P = draft ? draftPane() : paneOf(sel); (shown[P.id] = shown[P.id] || new Set()).add(t.value); draw(); } return; }
    const P = draft ? draftPane() : paneOf(sel);
    if (P && t.dataset.k && t.dataset.a && actPane(t, P)) { draw(); syncSave(); }
});
root.addEventListener('input', e => {
    const t = e.target;
    if (t.dataset.find !== undefined) { ui.find = t.value; draw(); const i = root.querySelector('[data-find]'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } return; }
    const P = draft ? draftPane() : paneOf(sel);
    if (!P || !t.dataset.k) return;
    if (t.dataset.a === 'colour') { if (actPane(t, P)) { syncSave(); const k = keyById(P, t.dataset.k); const hx = t.parentNode.querySelector('.sa-hex'); if (hx) hx.value = t.value; } return; }
    const k = keyById(P, t.dataset.k);
    if (!k) return;
    const r = R.input(t, evOf(P, k), k);
    if (r) { E(P)[t.dataset.k] = r.ev; if (draft && t.dataset.k === 'label') draft.name = r.ev; syncSave(); }
});
root.addEventListener('keydown', e => {
    const t = e.target;
    if (!t.dataset || !t.dataset.k || (e.key !== 'Enter' && e.key !== ',') || t.tagName !== 'INPUT' || t.dataset.a === 'text' || t.dataset.a === 'hex' || t.dataset.a === 'pair') return;
    const P = draft ? draftPane() : paneOf(sel), k = P && keyById(P, t.dataset.k);
    if (!k) return;
    e.preventDefault();
    const r = R.enter(t, evOf(P, k), k);
    if (r) { E(P)[t.dataset.k] = r.ev; focusNext = r.focus || ''; draw(); syncSave(); }
});
addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    root.querySelectorAll('.over').forEach(x => x.classList.remove('over'));
    if (pick) pick = null; else if (ui.menu) ui.menu = false; else if (ui.win) ui.win = false; else if (ui.chk.size) ui.chk.clear(); else if (draft) { draft = null; delete ed.new; } else return;
    draw();
});
// a dropped .svg / .png becomes the entry's own icon (POST /symbology/upload: sanitised and kept in the archive's icons)
async function upload(file, kind, key) {
    if (busy || !LIVE) return;
    if (!/\.(svg|png)$/i.test(file.name)) { err = 'Drop an .svg or .png file'; return draw(); }
    if (file.size > (/\.svg$/i.test(file.name) ? 100000 : 200000)) { err = `That file is too big (${/\.svg$/i.test(file.name) ? '100 KB' : '200 KB'} at most)`; return draw(); }
    busy = true; err = ''; draw();
    try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let bin = ''; for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
        const P = draft ? null : paneOf(sel), body = {file: kind, key, name: file.name, data: btoa(bin)};
        if (P) body.path = 'icon';
        const d = await post('/symbology/upload', body);
        M = d.model;
        if (draft) draft.icon = d.icon;
    } catch (e) { err = String(e.message || e); }
    busy = false; draw();
}
const hasFiles = e => e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files');
['dragenter', 'dragover'].forEach(t => addEventListener(t, e => {
    if (!hasFiles(e)) return;
    e.preventDefault();                                    // a file dropped off the box must not open in the tab
    const b = LIVE && e.target.closest ? e.target.closest('[data-up]') : null;
    root.querySelectorAll('.over').forEach(x => { if (x !== b) x.classList.remove('over'); });
    if (b) { b.classList.add('over'); e.dataTransfer.dropEffect = 'copy'; }
}));
addEventListener('dragleave', e => { const b = e.target.closest && e.target.closest('[data-up]'); if (b && !b.contains(e.relatedTarget)) b.classList.remove('over'); });
addEventListener('dragend', () => root.querySelectorAll('.over').forEach(x => x.classList.remove('over')));
addEventListener('drop', e => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    root.querySelectorAll('.over').forEach(x => x.classList.remove('over'));
    const b = LIVE && e.target.closest ? e.target.closest('[data-up]') : null, f = e.dataTransfer.files[0];
    if (b && f) upload(f, b.dataset.up, b.dataset.ukey);
});
// a selection and the table from the address (?sel=b:security&table=1), so a view can be linked and shot
const fromAddress = () => { const q = new URLSearchParams(location.search), h = q.get('sel'); if (h && M.panes[h]) sel = h; if (q.get('table')) { ui.win = true; ui.tab = q.get('table') === '1' ? '' : q.get('table'); } };
fromAddress();
draw();
new MutationObserver(draw).observe(document.documentElement, {attributes: true, attributeFilter: ['data-mode', 'data-theme']});
})();
