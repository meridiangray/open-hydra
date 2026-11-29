/* sourcepick.js: the one source picker (Selected "+ Property", Labels box, New entity).
   SourcePick.create({sources: [{id, title, publisher, date, n}], value, states, empty, label, onchange}) -> {el, btn, value(), set(v), add(source), close()}
     states   [[value, label, title]] shown first as one-word rows (default: Sourceless, Assumed, Inferred, Reported, Recalled, Estimated, Disputed)
     empty    the button's text when nothing is chosen (default "Source")
   A compact button names the choice on one line; a click opens a small pop-up (.gpick.sp-pop) over the page: a search over publisher, title and date,
   the states, then the kept sources. Keys: Up and Down move, Enter picks, Esc closes. The value is a source id or a ~state, as the servers take it. */
(() => {
const STATES = [['~sourceless', 'Sourceless', 'No source; kept with the step'], ['~assumed', 'Assumed', 'Assumed, not stated by a source; kept with the step'],
    ['~inferred', 'Inferred', 'Reasoned from other facts'], ['~reported', 'Reported', 'Said by others, not shown in a local source'],
    ['~recalled', 'Recalled', 'From your own knowledge'], ['~estimated', 'Estimated', 'An approximate value'], ['~disputed', 'Disputed', 'Sources disagree']];
const mk = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
    x.append(...kids.filter(k => k != null));
    return x;
};
const fold = t => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLocaleLowerCase();
let OPEN = null;

function create(o = {}) {
    const states = o.states || STATES;
    const list = [...(o.sources || [])];
    let val = o.value ?? '', at = 0, pop = null, rows = [];
    const label = () => {
        const st = states.find(s => s[0] === val);
        if (st) return st[1];
        const s = list.find(x => x.id === val);
        return s ? (s.title || s.publisher || s.id) : (o.empty || 'Source');
    };
    const btn = mk('button', {type: 'button', class: 'sp-pick', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', 'aria-label': o.label || 'What it rests on'});
    const el = mk('span', {class: 'spk-wrap'}, btn);
    const paint = () => { const t = label(); btn.replaceChildren(mk('span', {class: 'sp-cur'}, t), mk('span', {class: 'sp-car', 'aria-hidden': 'true'}, '▾')); btn.title = t; };
    const away = ev => { if (pop && !pop.contains(ev.target) && !btn.contains(ev.target)) close(); };
    function close() {
        if (!pop) return;
        pop.remove(); pop = null; btn.setAttribute('aria-expanded', 'false');
        document.removeEventListener('mousedown', away, true); window.removeEventListener('resize', close);
        if (OPEN === close) OPEN = null;
    }
    const pick = v => { val = v; paint(); close(); o.onchange?.(v); };
    const row = (v, a, b, c, why) => {
        const r = mk('li', {role: 'option', 'data-v': v, title: why || null, class: 'sp-row' + (b ? ' two' : '')}, mk('span', {class: 'sp-a'}, a),
                     c ? mk('span', {class: 'sp-d'}, c) : null, b ? mk('span', {class: 'sp-b'}, b) : null);
        r.onmousedown = ev => { ev.preventDefault(); pick(v); };
        return r;
    };
    function mark(i, scroll = true) {
        at = Math.min(Math.max(i, 0), rows.length - 1);
        rows.forEach((r, k) => { r.setAttribute('aria-selected', String(k === at)); r.classList.toggle('on', k === at); });
        if (scroll) rows[at]?.scrollIntoView({block: 'nearest'});
    }
    function fill(q) {
        const s = fold(q.trim());
        const ss = states.filter(x => !s || fold(x[1]).includes(s));
        const src = list.filter(x => !s || fold([x.publisher, x.title, x.date].join(' ')).includes(s));
        const ul = pop.querySelector('.gp-list');
        ul.replaceChildren(...ss.map(x => row(x[0], x[1], '', '', x[2])),
            ...(ss.length && src.length ? [mk('li', {class: 'sp-sep', role: 'presentation'})] : []),
            ...src.slice(0, 200).map(x => row(x.id, x.publisher || x.title || x.id, x.publisher ? x.title : '', x.date, x.title)));
        rows = [...ul.querySelectorAll('.sp-row')];
        if (!rows.length) ul.append(mk('li', {class: 'sp-none'}, '—'));
        mark(Math.max(0, rows.findIndex(r => r.dataset.v === val && !s)), false);
    }
    function place() {
        const r = btn.getBoundingClientRect(), w = Math.min(Math.max(r.width, 320), window.innerWidth - 16), h = pop.scrollHeight;
        const left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
        const below = window.innerHeight - r.bottom, up = below < Math.min(h, 280) && r.top > below;
        pop.style.cssText = `left:${left}px;width:${w}px;${up ? `bottom:${window.innerHeight - r.top + 4}px;max-height:${Math.max(r.top - 12, 160)}px` : `top:${r.bottom + 4}px;max-height:${Math.max(below - 12, 160)}px`}`;
    }
    function open() {
        OPEN?.();
        btn.scrollIntoView({block: 'nearest'});
        const q = mk('input', {type: 'search', class: 'gp-q', placeholder: 'Find…', 'aria-label': 'Find a source', autocomplete: 'off'});
        pop = mk('section', {class: 'gpick sp-pop'}, q, mk('ul', {class: 'gp-list', role: 'listbox'}));
        document.body.append(pop);
        btn.setAttribute('aria-expanded', 'true');
        fill('');
        place();
        q.oninput = () => { fill(q.value); place(); };
        q.onkeydown = ev => {
            if (ev.key === 'ArrowDown') { ev.preventDefault(); mark(at + 1); }
            else if (ev.key === 'ArrowUp') { ev.preventDefault(); mark(at - 1); }
            else if (ev.key === 'Enter') { ev.preventDefault(); if (rows[at]) pick(rows[at].dataset.v); }
            else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); close(); btn.focus(); }
            else if (ev.key === 'Tab') close();
        };
        document.addEventListener('mousedown', away, true); window.addEventListener('resize', close);
        OPEN = close;
        q.focus();
    }
    btn.onclick = () => pop ? close() : open();
    btn.onkeydown = ev => { if (ev.key === 'ArrowDown' && !pop) { ev.preventDefault(); open(); } };
    paint();
    return {el, btn, value: () => val, set: v => { val = v ?? ''; paint(); }, add: s => { if (!list.some(x => x.id === s.id)) list.unshift(s); paint(); }, close};
}
window.SourcePick = {create, STATES};
})();
