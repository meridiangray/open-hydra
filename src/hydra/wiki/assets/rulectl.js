/* rulectl.js — the control set of the rule panes (B151): one control for each kind of key a rule file declares
   (archive/rulekeys.py KINDS), used by the Symbology page's pane (assets/symbology.js) and its Rules window's columns.

     RuleCtl.edit(key)              the key's value as it is edited (a copy; a rule's terms as groups of words)
     RuleCtl.out(key, ev)           what is sent to the writer for it (null: the key is removed)
     RuleCtl.draw(key, ev, cx)      the control, as html; every part carries data-k (the key) and data-a (its action)
     RuleCtl.act(t, ev, key)        a click or change on a part -> {ev, focus?} (the new value), or null
     RuleCtl.input(t, ev, key)      typing in a part -> {ev, redraw?}, or null
     RuleCtl.enter(t, ev, key)      Enter (or a comma) in a part that adds a word -> {ev, focus?}, or null
     RuleCtl.cell(key, v)           the value on one line, for a table
     RuleCtl.ti(name)               a Tabler icon of the page's small set
   `cx` is {M: the page's model, mode: 'light'|'dark', pane}. */
(() => {
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const PATHS = {
    'alert-triangle': '<path d="M12 9v4"/><path d="M10.363 3.591l-8.106 13.534a1.914 1.914 0 0 0 1.636 2.871h16.214a1.914 1.914 0 0 0 1.636 -2.87l-8.106 -13.536a1.914 1.914 0 0 0 -3.274 0"/><path d="M12 16h.01"/>',
    'archive': '<path d="M3 6a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-10"/><path d="M10 12l4 0"/>',
    'arrow-back-up': '<path d="M9 14l-4 -4l4 -4"/><path d="M5 10h11a4 4 0 1 1 0 8h-1"/>',
    'chevron-down': '<path d="M6 9l6 6l6 -6"/>',
    'chevron-right': '<path d="M9 6l6 6l-6 6"/>',
    'copy': '<path d="M7 9.667a2.667 2.667 0 0 1 2.667 -2.667h8.666a2.667 2.667 0 0 1 2.667 2.667v8.666a2.667 2.667 0 0 1 -2.667 2.667h-8.666a2.667 2.667 0 0 1 -2.667 -2.667l0 -8.666"/><path d="M4.012 16.737a2.005 2.005 0 0 1 -1.012 -1.737v-10c0 -1.1 .9 -2 2 -2h10c.75 0 1.158 .385 1.5 1"/>',
    'device-floppy': '<path d="M6 4h10l4 4v10a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2v-12a2 2 0 0 1 2 -2"/><path d="M10 14a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/><path d="M14 4l0 4l-6 0l0 -4"/>',
    'dots': '<path d="M4 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M11 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M18 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>',
    'file-text': '<path d="M14 3v4a1 1 0 0 0 1 1h4"/><path d="M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2"/><path d="M9 9l1 0"/><path d="M9 13l6 0"/><path d="M9 17l6 0"/>',
    'history': '<path d="M12 8l0 4l2 2"/><path d="M3.05 11a9 9 0 1 1 .5 4m-.5 5v-5h5"/>',
    'info-circle': '<path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/><path d="M12 9h.01"/><path d="M11 12h1v4h1"/>',
    'lock': '<path d="M5 13a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-6"/><path d="M11 16a1 1 0 1 0 2 0a1 1 0 0 0 -2 0"/><path d="M8 11v-4a4 4 0 1 1 8 0v4"/>',
    'minus': '<path d="M5 12l14 0"/>',
    'package': '<path d="M12 3l8 4.5l0 9l-8 4.5l-8 -4.5l0 -9l8 -4.5"/><path d="M12 12l8 -4.5"/><path d="M12 12l0 9"/><path d="M12 12l-8 -4.5"/><path d="M16 5.25l-8 4.5"/>',
    'plus': '<path d="M12 5l0 14"/><path d="M5 12l14 0"/>',
    'search': '<path d="M3 10a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"/><path d="M21 21l-6 -6"/>',
    'selector': '<path d="M8 9l4 -4l4 4"/><path d="M16 15l-4 4l-4 -4"/>',
    'table': '<path d="M3 5a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-14"/><path d="M3 10h18"/><path d="M10 3v18"/>',
    'x': '<path d="M18 6l-12 12"/><path d="M6 6l12 12"/>',
    'eye': '<path d="M10 12a2 2 0 1 0 4 0a2 2 0 0 0 -4 0"/><path d="M21 12c-2.4 4 -5.4 6 -9 6c-3.6 0 -6.6 -2 -9 -6c2.4 -4 5.4 -6 9 -6c3.6 0 6.6 2 9 6"/>',
    'point': '<path d="M8 12a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"/>',
    'map': '<path d="M3 7l6 -3l6 3l6 -3v13l-6 3l-6 -3l-6 3v-13"/><path d="M9 4v13"/><path d="M15 7v13"/>'
};
const ti = n => `<span class=ti><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=2 stroke-linecap=round stroke-linejoin=round aria-hidden=true>${PATHS[n] || ''}</svg></span>`;
const clone = v => v == null ? v : JSON.parse(JSON.stringify(v));
const round = x => Math.round(x * 100) / 100;

// ---- the terms of a badge rule: alternatives that test the same words over different places become one group
const PLACE = {title: 'Post title', occupation: 'Occupation', notes: 'Notes'};
const methodOf = c => 'open_post' in c ? 'open-post' : 'archetype' in c ? 'archetype' : 'pattern' in c ? 'pattern' : 'starts' in c ? 'title-starts' : 'has';
const wordOf = w => {
    const lead = w.startsWith('*'), trail = w.endsWith('*'), core = w.replace(/^\*+|\*+$/g, '').replace(/\*/g, '…');
    const how = lead && trail ? ['sub', 'inside', 'matches inside words'] : trail ? ['pre', 'start', 'matches the start of a word'] : lead ? ['suf', 'end', 'matches the end of a word'] : ['', '', 'matches the whole word'];
    return {core: core || w, cls: how[0], cue: how[1], tip: how[2]};
};
const fname = (f, cx) => f.startsWith('f:') ? ((cx.M.fields.find(x => x.prop === f.slice(2)) || {}).label || f.slice(2)) : PLACE[f] || f;
const fid = c => c.in === 'field' ? 'f:' + c.field : c.in;
function groupsOf(list) {
    const gs = [];
    (list || []).forEach(c => {
        const m = methodOf(c);
        if (m !== 'has' && m !== 'title-starts') { gs.push({words: [], starts: false, fields: [], other: [c], draft: ''}); return; }
        const words = c.has || c.starts, starts = m === 'title-starts', key = (starts ? 's:' : 'h:') + [...words].sort().join('\u0001');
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
const newGroup = () => ({words: [], starts: false, fields: ['title'], other: [], draft: ''});

// ---- value in, value out
function edit(k) {
    if (k.kind === 'terms') return groupsOf(k.v);
    if (k.kind === 'words' || k.kind === 'nums' || k.kind === 'multi') return clone(k.v) || [];
    return clone(k.v);
}
function out(k, ev) {
    switch (k.kind) {
    case 'terms': return ev.flatMap(condsOf);
    case 'signs': return ev.map(s => { const r = {...s.raw}; if (s.w === 1) delete r.weight; else r.weight = s.w; return r; });
    case 'words': case 'multi': case 'nums': return ev.length ? ev : null;
    case 'toggle': return ev ? true : null;
    case 'colour2': return ev && (ev.light || ev.dark) ? ev : null;
    case 'zoom': return ev && ev.length ? ev : null;
    default: return ev === '' || ev === undefined ? null : ev;
    }
}
const same = (k, a, b) => JSON.stringify(out(k, a)) === JSON.stringify(out(k, b));

// ---- drawing
const sw = c => `<span class=sa-sw style="background:${esc(c)}"></span>`;
const q = (label, a, k, more = '') => `<button type=button class=sa-q data-k="${esc(k.k)}" data-a="${a}" ${more}>${label}</button>`;
const sel = (k, a, opts, cur, blank) => `<select class=sa-sel data-k="${esc(k.k)}" data-a="${a}">${blank ? `<option value="">${esc(blank)}</option>` : ''}${opts.map(([o, l]) => `<option value="${esc(o)}"${o === cur ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
const term = (k, w, i, j, ro) => { const x = wordOf(w); return `<span class="sa-t ${x.cls}" title="${x.tip}">${esc(x.core)}${x.cue ? `<i>${x.cue}</i>` : ''}${ro ? '' : `<button type=button data-k="${esc(k.k)}" data-a="rmword" data-i="${i}" data-j="${j}" aria-label="Remove">×</button>`}</span>`; };
const plain = (k, w, j) => `<span class=sa-t>${esc(w)}<button type=button data-k="${esc(k.k)}" data-a="rmword" data-j="${j}" aria-label="Remove">×</button></span>`;
const stepper = (k, a, v, by, unit, extra = '') => `<span class=sa-step><button type=button data-k="${esc(k.k)}" data-a="${a}" data-by="${-by}" ${extra} aria-label=Less>−</button><b>${esc(v)}${unit ? `<i>${esc(unit)}</i>` : ''}</b><button type=button data-k="${esc(k.k)}" data-a="${a}" data-by="${by}" ${extra} aria-label=More>+</button></span>`;
const widthAt = (s, z) => { if (z <= s[0][0]) return s[0][1]; for (let i = 1; i < s.length; i++) if (z <= s[i][0]) { const [z0, w0] = s[i - 1], [z1, w1] = s[i]; return w0 + (w1 - w0) * (z - z0) / (z1 - z0 || 1); } return s[s.length - 1][1]; };
function ramp(stops, col) {
    const s = [...stops].sort((a, b) => a[0] - b[0]), W = 88, H = 22, zx = z => 2 + z / 16 * (W - 4), wy = w => H - 2 - Math.min(w, 4) / 4 * (H - 4);
    return `<svg class=spark viewBox="0 0 ${W} ${H}"><line x1=2 x2=${W - 2} y1=${H - 2} y2=${H - 2} stroke="var(--line)"/><polyline points="2,${wy(s[0][1])} ${s.map(([z, w]) => `${zx(z)},${wy(w)}`).join(' ')} ${W - 2},${wy(s[s.length - 1][1])}" fill=none stroke="${esc(col)}" stroke-width=1.8 /></svg>`;
}
const hexOf = c => /^#[0-9a-fA-F]{6}$/.test(c || '') ? c : '#000000';
const colourIn = (k, m, c) => `<span class=sa-pair title="${m || 'colour'}"><input type=color class=sa-col data-k="${esc(k.k)}" data-a="colour" ${m ? `data-m="${m}"` : ''} value="${hexOf(c)}"><input class=sa-hex data-k="${esc(k.k)}" data-a="hex" ${m ? `data-m="${m}"` : ''} value="${esc(c || '')}" placeholder="#rrggbb" size=7 spellcheck=false></span>`;

function draw(k, ev, cx) {
    const ro = !!cx.ro, slots = cx.slots || [];
    switch (k.kind) {
    case 'text': return `<input class=sa-in data-k="${esc(k.k)}" data-a=text value="${esc(ev ?? '')}" placeholder="${esc(k.h)}" autocomplete=off>`;
    case 'fixed': return `<span class=sa-ro>${esc(ev)}</span>`;
    case 'enum': {
        const opts = k.opts || [];
        if (opts.length > 4) return sel(k, 'pick', opts, ev, '—') + (k.sw && ev && k.sw[ev] ? sw(k.sw[ev][cx.mode]) : '');
        return `<span class=sa-cs>${opts.map(([o, l]) => `<button type=button class="sa-c${o === ev ? ' on' : ''}" data-k="${esc(k.k)}" data-a=set data-v="${esc(o)}">${k.sw && k.sw[o] ? sw(k.sw[o][cx.mode]) : ''}${esc(l)}</button>`).join('')}</span>`;
    }
    case 'select': return sel(k, 'pick', k.opts || [], ev || k.default, '') + (!ev && k.default ? '<span class=sa-n>default</span>' : '');
    case 'multi': {
        const on = ev || [], rest = (k.opts || []).filter(([o]) => !on.includes(o));
        return `<span class=sa-cs>${on.map(o => `<span class="sa-c on">${esc(o)}<button type=button class=sa-x data-k="${esc(k.k)}" data-a=untog data-v="${esc(o)}" aria-label="Remove">×</button></span>`).join('')}${rest.length ? sel(k, 'addopt', rest, '', '+') : ''}</span>`;
    }
    case 'words': return `<span class=sa-cs>${ev.map((w, j) => k.plain ? plain(k, w, j) : term(k, w, -1, j)).join('')}<input class=sa-add data-k="${esc(k.k)}" data-a=draft placeholder="+" size=6 autocomplete=off></span>`;
    case 'nums': return `<span class=sa-cs>${ev.map((w, j) => plain(k, w, j)).join('')}<input class=sa-add data-k="${esc(k.k)}" data-a=draft placeholder="+" size=3 inputmode=decimal autocomplete=off></span>`;
    case 'terms': {
        if (!ev.length) return q('+ ' + (k.k === 'except' ? 'Exception' : 'Alternative'), 'addgrp', k);
        const one = (g, i) => {
            if (g.other.length) { const c = g.other[0], m = methodOf(c); return `<span class=sa-ro>${esc(m === 'open-post' ? 'Holds a post with no end date' : m === 'archetype' ? 'Fits ' + ((cx.M.archetypes.find(a => a.id === c.archetype) || {}).label || c.archetype) : 'Pattern in ' + (PLACE[c.in] || c.in).toLowerCase() + ': ')}${m === 'pattern' ? `<code>${esc(c.pattern)}</code>` : ''}</span> <button type=button class=sa-x data-k="${esc(k.k)}" data-a=rmgrp data-i="${i}" aria-label="Remove">×</button>`; }
            const used = new Set(g.fields), opts = [...Object.keys(PLACE), ...cx.M.fields.map(x => 'f:' + x.prop)].filter(x => !used.has(x));
            return `<span class=sa-cs>${g.words.map((w, j) => term(k, w, i, j)).join('')}<input class=sa-add data-k="${esc(k.k)}" data-a=draft data-i="${i}" value="${esc(g.draft)}" placeholder="+ term" size=8 autocomplete=off></span>`
                + `<span class=sa-in2>${g.starts ? 'at the start of Post title' : 'in ' + g.fields.map(f => `<b>${esc(fname(f, cx))}${g.fields.length > 1 ? `<button type=button class=sa-x data-k="${esc(k.k)}" data-a=rmfield data-i="${i}" data-v="${esc(f)}" aria-label="Remove">×</button>` : ''}</b>`).join(', ')}`
                + `${!g.starts && opts.length ? ' ' + sel(k, 'addfield', opts.map(o => [o, fname(o, cx)]), '', '+ field').replace('class=sa-sel', `class=sa-sel data-i="${i}"`) : ''} <button type=button class=sa-x data-k="${esc(k.k)}" data-a=rmgrp data-i="${i}" aria-label="Remove alternative">×</button></span>`;
        };
        return ev.map(one).join('<span class=sa-or>or</span>') + `<div>${q('+ ' + (k.k === 'except' ? 'Exception' : 'Alternative'), 'addgrp', k)}</div>`;
    }
    case 'toggle': return `<button type=button class="sa-tog${ev ? ' on' : ''}" data-k="${esc(k.k)}" data-a=flip aria-pressed="${!!ev}"><span></span>${ev ? 'Yes' : 'No'}</button>`;
    case 'number': {
        const v = ev ?? k.default ?? 0;
        return stepper(k, 'step', k.step < 1 ? (+v).toFixed(2) : v, k.step || 1, k.unit) + (ev == null && k.default != null ? '<span class=sa-n>default</span>' : '');
    }
    case 'colour': return `<span class=sa-cs>${colourIn(k, '', ev)}${slots.length ? `<span class=sa-slots>${slots.map(c => `<button type=button class="${c === ev ? 'on' : ''}" style="background:${esc(c)}" data-k="${esc(k.k)}" data-a=set data-v="${esc(c)}" title="${esc(c)}"></button>`).join('')}</span>` : ''}</span>`;
    case 'colour2': return `<span class=sa-cs>${['light', 'dark'].map(m => colourIn(k, m, ev && ev[m])).join('')}</span>`;
    case 'pair': return `<span class=sa-cs><input class=sa-add data-k="${esc(k.k)}" data-a=pair data-p=0 value="${esc(ev ? ev[0] : '')}" placeholder="key" size=8 autocomplete=off><span class=sa-n>=</span><input class=sa-add data-k="${esc(k.k)}" data-a=pair data-p=1 value="${esc(ev ? ev[1] : '')}" placeholder="value" size=8 autocomplete=off></span>`;
    case 'level': return `<span class=sa-cs>${cx.M.rarity.filter(r => r.level).map(r => `<button type=button class="sa-c sa-gem${r.level === ev ? ' on' : ''}" data-k="${esc(k.k)}" data-a=set data-v="${r.level}" title="${esc(r.name)}" style="--rarity:var(--rarity-${r.level})"><span class=rar>${r.mark}</span></button>`).join('')}</span>`;
    case 'zoom': {
        const col = cx.col || 'var(--link)', rows = ev || [];
        return `<div class=sa-zs>${rows.map(([z, w], i) => `<div class=sa-zr>${stepper(k, 'zstep', 'z' + z, 1, '', `data-i="${i}" data-f=0`)}${stepper(k, 'zstep', (+w).toFixed(2).replace(/0$/, ''), .1, 'px', `data-i="${i}" data-f=1`)}<button type=button class=sa-x data-k="${esc(k.k)}" data-a=zrm data-i="${i}" aria-label="Remove">×</button></div>`).join('')}${q('+ Stop', 'zadd', k)}</div>${rows.length ? ramp(rows, col) : ''}`;
    }
    case 'signs': return `<div class=sa-signs>${ev.map((s, i) => `<span class=sa-sk>${esc(s.k)}</span><span class=sa-sv title="${esc(s.v)}">${s.k === 'name' ? `<code>${esc(s.v)}</code>` : esc(s.v)}${s.more ? ` <span class=sa-n>${esc(s.more)}</span>` : ''}</span>`
        + `<span class=sa-sw8>${stepper(k, 'sstep', '×' + s.w, 1, '', `data-i="${i}"`)}<button type=button class=sa-x data-k="${esc(k.k)}" data-a=srm data-i="${i}" aria-label="Remove">×</button></span>`).join('')}</div>`
        + `<span class=sa-cs>${sel(k, 'skind', ['name', 'prop', 'link', 'key'].map(x => [x, x]), 'name', '').replace('class=sa-sel', 'class="sa-sel sa-sk-in"')}<input class=sa-add data-k="${esc(k.k)}" data-a=sign placeholder="+ sign" size=14 autocomplete=off></span>`;
    case 'token': return `<span class=sa-cs>${sw(`var(${ev})`)}<span class=sa-ro>${esc(k.tone || '')}</span><span class=sa-hex>var(${esc(ev)})</span></span>`;
    case 'reasons': {
        const n = 3;
        return `<div class=sa-list>${ev.slice(0, n).map(r => `<div title="${esc(r.reason)}"><b>${r.name ? esc(r.name) : `<code>${esc(r.key)}</code>`}</b> ${esc(r.reason)}</div>`).join('')}${ev.length > n ? `<span class=sa-n>+${ev.length - n} more in .hydra/rarity.yaml</span>` : ''}</div>`;
    }
    case 'rows': return ev.length ? `<div class=sa-list>${ev.map(([a, b]) => `<div><b>${esc(a)}</b> ${esc(b || '')}</div>`).join('')}</div>` : '<span class=sa-n>none</span>';
    }
    return '';
}

// ---- acting
const touch = (ev, f) => { const n = clone(ev); return f(n) ?? n; };
function act(t, ev, k) {
    const a = t.dataset.a, v = t.dataset.v, i = +t.dataset.i, j = +t.dataset.j;
    switch (a) {
    case 'set': return {ev: k.kind === 'level' ? (+v === ev ? null : +v) : (v === ev && !k.always ? null : v)};
    case 'pick': return {ev: t.value || null};
    case 'untog': return {ev: ev.filter(x => x !== v)};
    case 'addopt': return t.value ? {ev: [...ev, t.value]} : null;
    case 'flip': return {ev: !ev};
    case 'step': return {ev: round((ev ?? k.default ?? 0) + +t.dataset.by)};
    case 'zstep': return {ev: touch(ev, n => { const f = +t.dataset.f; n[i][f] = round(Math.max(0, n[i][f] + +t.dataset.by)); })};
    case 'zadd': return {ev: [...(ev || []), [ev && ev.length ? ev[ev.length - 1][0] + 2 : 4, ev && ev.length ? ev[ev.length - 1][1] : 1]]};
    case 'zrm': return {ev: touch(ev, n => { n.splice(i, 1); })};
    case 'colour': case 'hex': {
        const val = t.value.trim();
        if (a === 'hex' && val && !/^#[0-9a-fA-F]{6}$/.test(val)) return null;
        const m = t.dataset.m;
        return {ev: m ? {...(ev || {light: '', dark: ''}), [m]: val} : val};
    }
    case 'rmword':
        if (k.kind === 'terms') return {ev: touch(ev, n => { n[i].words.splice(j, 1); })};
        return {ev: touch(ev, n => { n.splice(j, 1); })};
    case 'rmfield': return {ev: touch(ev, n => { n[i].fields = n[i].fields.filter(x => x !== v); if (!n[i].fields.length) n[i].fields = ['title']; })};
    case 'rmgrp': return {ev: touch(ev, n => { n.splice(i, 1); })};
    case 'addgrp': return {ev: [...ev, newGroup()], focus: `${k.k}:${ev.length}`};
    case 'addfield': return t.value ? {ev: touch(ev, n => { n[+t.dataset.i].fields.push(t.value); })} : null;
    case 'sstep': return {ev: touch(ev, n => { n[i].w = Math.max(1, n[i].w + +t.dataset.by); })};
    case 'srm': return {ev: touch(ev, n => { n.splice(i, 1); })};
    }
    return null;
}
function input(t, ev, k) {
    const a = t.dataset.a;
    if (a === 'text') return {ev: t.value};
    if (a === 'draft' && k.kind === 'terms') { const n = clone(ev); n[+t.dataset.i].draft = t.value; return {ev: n}; }
    if (a === 'pair') { const p = ev ? [...ev] : ['', '']; p[+t.dataset.p] = t.value; return {ev: p[0] ? p : null}; }
    return null;
}
function enter(t, ev, k) {
    const a = t.dataset.a, w = t.value.trim().replace(/,$/, '');
    if (!w) return null;
    if (a === 'draft' && k.kind === 'terms') { const n = clone(ev), g = n[+t.dataset.i]; if (!g.words.includes(w)) g.words.push(w); g.draft = ''; return {ev: n, focus: `${k.k}:${t.dataset.i}`}; }
    if (a === 'draft' && k.kind === 'nums') { const x = parseFloat(w); return isFinite(x) ? {ev: [...ev, x], focus: k.k} : null; }
    if (a === 'draft') return ev.includes(w) ? null : {ev: [...ev, w], focus: k.k};
    if (a === 'sign') {
        const kind = t.parentNode.querySelector('.sa-sk-in').value, raw = {[kind]: w};
        return {ev: [...ev, {k: kind, v: w, more: '', w: 1, raw}], focus: k.k};
    }
    return null;
}

// ---- one line, for a table
const dash = '<span class=sa-n>—</span>';
function cell(k, v) {
    if (v == null || (Array.isArray(v) && !v.length)) return dash;
    switch (k.kind) {
    case 'colour': return sw(v);
    case 'colour2': return ['light', 'dark'].map(m => v[m] ? sw(v[m]) : '').join(' ');
    case 'toggle': return v ? 'yes' : dash;
    case 'zoom': return ramp(v, 'currentColor');
    case 'terms': return v.map(c => (c.has || c.starts || [c.archetype || c.pattern || 'open post']).map(w => { const x = wordOf(String(w)); return `<span class="sa-t ${x.cls}">${esc(x.core)}</span>`; }).join('')).join(' <span class=sa-n>or</span> ');
    case 'words': case 'nums': case 'multi': return v.map(w => `<span class=sa-t>${esc(w)}</span>`).join('');
    case 'signs': return String(v.length);
    case 'pair': return `${esc(v[0])}=${esc(v[1])}`;
    case 'level': return esc(String(v));
    default: return esc(String(v));
    }
}

window.RuleCtl = {ti, esc, edit, out, same, draw, act, input, enter, cell, ramp, widthAt, wordOf, newGroup};
})();
