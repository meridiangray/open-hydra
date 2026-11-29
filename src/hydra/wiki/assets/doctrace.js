/* doctrace.js — the Documents page's Trace: the rail's first tab while a document is picked (wiki/pages/doctrace.py gives
   the rows, GET /documents/found?b=). A ledger of what the document gave the archive, one line per row: its category's icon
   in the category's accent, the record's name (a link opens its card), one word for its kind, the quote it keeps; in the
   order of the text, of the records' own dates, or of when they were added, with a chip for each category the document holds.

   Events (on document):
     hydra:doc-locate {b, record, at}   fired by a click on a placed row: the Text step scrolls to `at` (documents.js)
     hydra:doc-mark   {b, record}       heard: the person touched a mark in the text; its row is lit and scrolled into view
   Loaded before documents.js: it takes the rail's HydraSide as documents.js makes it, and follows the pick through the
   address (#d=<entry>) that documents.js keeps. Esc: the Selected card, then the lit row, then the category; the rest is the page's. */
(function () {
const dataEl = document.getElementById('dc-data');
let D = {};
try { D = JSON.parse(dataEl.textContent); } catch { return; }
if (!D.trace || !window.HydraSide) return;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
let side = null, shown = null, box = null, got = null, filt = '', order = 'text', lit = null;
const loaded = new Map();                                              /* body -> the found list, once per document */
const Make = window.HydraSide;
window.HydraSide = opts => (side = Make(opts));

const cut = (s, n = 170) => {
    s = String(s || '').replace(/\s+/g, ' ').trim();
    if (s.length <= n) return s;
    const k = s.lastIndexOf(' ', n);
    return s.slice(0, k > n * 0.6 ? k : n).replace(/[\s,;:.]+$/, '') + '…';
};
const day = iso => new Date(iso).toLocaleDateString('en-GB', {day: 'numeric', month: 'short'});
const stamp = (iso, prev) => {
    const t = new Date(iso), p = prev && new Date(prev);
    const same = p && p.toDateString() === t.toDateString();
    return `${same ? '' : `<b>${day(iso)}</b>`}${t.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'})}`;
};
const name = (x, r) => x && x.n ? (x.b ? `<a data-b="${esc(x.b)}" data-t="${esc(x.n)}" data-s="${esc(x.s)}" data-k="${esc(x.k)}">${esc(x.n)}</a>` : `<span>${esc(x.n)}</span>`) : `<span>${esc(r?.record || '?')}</span>`;

function head(r) {
    const who = r.ends.length ? `${name(r.ends[0])}${r.ends[1] ? `<span class=ar>→</span>${name(r.ends[1])}` : ''}` : name({n: r.n, b: r.b, s: r.s, k: r.k}, r);
    const when = r.saved ? new Date(r.saved).toLocaleString('en-GB') : '';
    return `<span class=tc-hl><b>${esc(r.k)}</b>${who}</span>${r.d && order === 'text' ? `<span class=tc-when title="${esc(when)}">${esc(r.d)}</span>` : ''}`;
}
function line(r, left) {
    const ico = r.cat === 'ent' ? got.icons[r.ic] : got.icons[(got.cats.find(c => c[0] === r.cat) || [])[2]];
    return `<li class="tc-li${r.placed ? '' : ' none'}" data-r="${esc(r.record)}" style="--c:var(--tc-${esc(r.cat)})"${r.placed ? ' tabindex=0' : ''}>` +
        `<span class=tc-loc>${left}</span><span class=tc-dot>${ico || ''}</span>` +
        `<div class=tc-what><div class=tc-head>${head(r)}</div>${r.quote ? `<q class=tc-q>${esc(cut(r.quote))}</q>` : ''}</div></li>`;
}
function ledger() {
    const rows = got.rows.filter(r => !filt || r.cat === filt);
    if (order === 'date') {
        const at = new Map(got.by_date.map((id, i) => [id, i]));
        rows.sort((a, b) => (at.get(a.record) ?? 1e9) - (at.get(b.record) ?? 1e9));
        return rows.map(r => line(r, r.d ? `<time>${esc(r.d)}</time>` : '')).join('');
    }
    if (order === 'time') {
        const at = new Map(got.by_time.map((id, i) => [id, i]));
        rows.sort((a, b) => (at.get(a.record) ?? 1e9) - (at.get(b.record) ?? 1e9));
        return rows.map((r, i) => line(r, r.saved ? `<time>${stamp(r.saved, i && rows[i - 1].saved)}</time>` : '')).join('');
    }
    const placed = rows.filter(r => r.placed), rest = rows.filter(r => !r.placed);
    return placed.map(r => line(r, r.page ? `<b>p. ${esc(r.page)}</b>` : '')).join('') +
        (rest.length && placed.length ? '<li class=tc-div>Not in the text</li>' : '') + rest.map(r => line(r, '')).join('');
}
function draw() {
    if (!box || !got) return;
    const n = id => got.rows.filter(r => r.cat === id).length;
    box.innerHTML = `<div class=tc-bar role=group aria-label=Show><button type=button class=tc-f data-f="" aria-pressed="${!filt}">All</button>` +
        got.cats.map(([k, w]) => `<button type=button class=tc-f data-f="${esc(k)}" style="--c:var(--tc-${esc(k)})" aria-pressed="${filt === k}" title="${esc(w)}" aria-label="${esc(w)}">` +
            `${got.icons[(got.cats.find(c => c[0] === k) || [])[2]] || ''}<span>${n(k)}</span></button>`).join('') +
        `<span class=sp></span><span class=tc-seg role=group aria-label=Order><button type=button data-o=text aria-pressed="${order === 'text'}">Text</button><button type=button data-o=date aria-pressed="${order === 'date'}">Date</button><button type=button data-o=time aria-pressed="${order === 'time'}">Added</button></span></div>` +
        `<ol class="tc-ledger${got.rows.some(r => r.page) || order !== 'text' ? '' : ' nol'}">${ledger()}</ol>`;
    if (lit) box.querySelector(`.tc-li[data-r="${CSS.escape(lit)}"]`)?.classList.add('on');
}
function light(record, scroll) {
    lit = record;
    box?.querySelectorAll('.tc-li.on').forEach(x => x.classList.remove('on'));
    if (!record || !box) return;
    let li = box.querySelector(`.tc-li[data-r="${CSS.escape(record)}"]`);
    if (!li && got?.rows.some(r => r.record === record)) { filt = ''; draw(); li = box.querySelector(`.tc-li[data-r="${CSS.escape(record)}"]`); }
    li?.classList.add('on');
    if (scroll) li?.scrollIntoView({block: 'nearest'});
}

function open(b) {
    got = loaded.get(b);
    side.page('Trace', pane => { box = pane; pane.classList.add('vs-trace'); draw(); });
}
async function load(b) {
    if (!loaded.has(b)) {
        try {
            const res = await fetch('/documents/found?b=' + encodeURIComponent(b), {headers: {'X-Hydra-Review': '1'}});
            if (!res.ok) throw new Error(res.status);
            loaded.set(b, await res.json());
        } catch { loaded.set(b, null); }
    }
    if (shown === b && loaded.get(b)?.rows.length) open(b);
}
const docOf = () => { const m = /#d=([^&]+)/.exec(location.hash); const b = m && decodeURIComponent(m[1]); return D.docs.some(d => d.b === b) ? b : null; };
function sync() {
    const b = docOf();
    if (b === shown || !side) return;
    shown = b; box = null; got = null; lit = null; filt = '';
    side.page(null);
    if (b) load(b);
}
const replace = history.replaceState;
history.replaceState = function () { const r = replace.apply(this, arguments); try { sync(); } catch {} return r; };
addEventListener('hashchange', sync);

document.addEventListener('click', ev => {
    const li = ev.target.closest && ev.target.closest('.tc-li[data-r]');
    if (!li || !box || !box.contains(li)) return;
    const a = ev.target.closest('a[data-b]');
    if (a) { ev.preventDefault(); side.card({b: a.dataset.b, t: a.dataset.t, k: a.dataset.k, s: a.dataset.s}); return; }
    const r = got.rows.find(x => x.record === li.dataset.r);
    if (!r || !r.placed) return;
    light(r.record, false);
    document.dispatchEvent(new CustomEvent('hydra:doc-locate', {detail: {b: shown, record: r.record, at: r.at}}));
});
document.addEventListener('click', ev => {
    if (!box || !box.contains(ev.target)) return;
    const f = ev.target.closest('[data-f]'), o = ev.target.closest('[data-o]');
    if (f) { filt = f.dataset.f; draw(); } else if (o) { order = o.dataset.o; draw(); }
});
document.addEventListener('keydown', ev => {
    if (!box || ev.defaultPrevented || !/^(Enter| )$/.test(ev.key) || ev.target.tagName === 'A') return;
    const li = ev.target.closest && ev.target.closest('.tc-li[data-r]');
    if (li && box.contains(li)) { ev.preventDefault(); li.click(); }
});
document.addEventListener('hydra:doc-mark', ev => {
    const {b, record} = ev.detail || {};
    if (b === shown && box) light(record || null, true);
});
document.addEventListener('keydown', ev => {                           /* innermost first: the card, the lit row, the category; then the page's own Esc */
    if (ev.key !== 'Escape' || ev.defaultPrevented || !side || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '')) return;
    if (document.querySelector('.vs-tabs [data-tab=sel][aria-selected=true]')) { ev.preventDefault(); side.clear(); }
    else if (box && lit) { ev.preventDefault(); light(null); }
    else if (box && filt) { ev.preventDefault(); filt = ''; draw(); }
});
})();
