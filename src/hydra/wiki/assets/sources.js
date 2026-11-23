/* sources.js — the Sources page (wiki/sourcebrowser.py builds the data). Three tabs over one search:
     Cited           every source, as a reference list grouped by publisher: its title, date, file and call
                     number; opened, the citations it supports (the entry, what the record says, where in the
                     source, the words quoted)
     Uncited         the entries with records that cite nothing, most first
     Wikipedia only  the entries whose records rest on Wikipedia alone (shown when there are any) */
(() => {
const root = document.getElementById('source-browser');
if (!root) return;
const D = JSON.parse(root.querySelector('#source-data').textContent);
const E = new Map(D.entries.map(x => [x.id, x]));
const $ = s => root.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const n = (x, one, many) => `${x.toLocaleString()} ${x === 1 ? one : many}`;
const KIND = {saved: '', link: '', unresolved: 'Not found in the archive'};
const docs = D.documents.filter(d => d.cites.length)
    .map(d => ({...d, find: [d.title, d.group, d.publisher, d.url, d.file, d.call, ...d.entries.map(b => E.get(b).title)].join(' ').toLowerCase()}));
const uncited = D.entries.filter(e => e.missing).sort((a, b) => b.missing - a.missing || a.title.localeCompare(b.title));
const wikiOnly = D.entries.filter(e => e.coverage === 'wiki').sort((a, b) => a.title.localeCompare(b.title));
const TABS = [['cited', 'Cited', docs.length], ['uncited', 'Uncited', uncited.length], ...(wikiOnly.length ? [['wiki', 'Wikipedia only', wikiOnly.length]] : [])];
const open = new Set();
let tab = docs.length ? 'cited' : 'uncited', q = '';

const date = s => {                                  // 1987-10-30 -> 30 Oct 1987; a year or year-month stays as it is
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || '');
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'}) : s || '';
};
const entry = b => { const e = E.get(b); return `<a href="${esc(e.href)}">${esc(e.title)}</a>`; };

function source(d) {
    const isOpen = open.has(d.id), title = d.href || d.url;
    const meta = [date(d.published), d.file,
                  d.call && `Call no. ${d.call}`, KIND[d.kind], d.retrieved && `retrieved ${date(d.retrieved)}`].filter(Boolean);
    const rows = isOpen ? `<table class=srcs-cites><thead><tr><th>Entry</th><th>Record</th><th>Where</th><th>Quoted</th></tr></thead><tbody>`
        + d.cites.map(c => `<tr><td data-l=Entry>${c.es.map(entry).join('<br>')}</td><td data-l=Record>${esc(c.what)}</td>`
            + `<td class="at${c.at ? '' : ' empty'}" data-l=Where>${esc(c.at)}</td>`
            + `<td class="q${c.q ? '' : ' empty'}" data-l=Quoted>${c.q ? `<span title="${esc(c.q)}">${esc(c.q.length > 160 ? c.q.slice(0, 159) + '…' : c.q)}</span>` : ''}</td></tr>`).join('')
        + '</tbody></table>' : '';
    const pinned = d.cites.filter(c => c.at).length;
    return `<article class="srcs-doc${isOpen ? ' open' : ''}">`
        + `<div class=srcs-head><div class=srcs-t>${title ? `<a href="${esc(title)}"${d.href ? '' : ' rel=noreferrer'}>${esc(d.title)}</a>` : esc(d.title)}`
        + (meta.length ? `<span class=srcs-meta>${meta.map(esc).join(' · ')}</span>` : '')
        + (d.tags ? `<span class=srcs-tags>${d.tags}</span>` : '')
        + (d.types ? `<span class=srcs-tags>${d.types}</span>` : '') + '</div>'
        + `<button type=button class=srcs-n data-open="${esc(d.id)}" aria-expanded=${isOpen}>`
        + `<span class=srcs-c><b>${d.cites.length}</b> ${d.cites.length === 1 ? 'citation' : 'citations'} <i>${isOpen ? '▾' : '▸'}</i></span>`
        + (pinned ? `<small>${pinned === d.cites.length ? 'all' : pinned} with pages</small>` : '') + '</button></div>'
        + rows + '</article>';
}
function entries(list, col, val) {
    const rows = list.filter(e => !q || e.title.toLowerCase().includes(q));
    return rows.length ? `<table class=srcs-ents><thead><tr><th>Entry</th><th>Type</th><th class=num>${col}</th></tr></thead><tbody>`
        + rows.map(e => `<tr><td><a href="${esc(e.href)}">${esc(e.title)}</a></td><td>${esc(e.kind)}</td><td class=num>${val(e)}</td></tr>`).join('')
        + '</tbody></table>' : '';
}
function draw() {
    $('#source-tabs').innerHTML = TABS.map(([k, label, c]) =>
        `<button type=button role=tab data-tab=${k} aria-selected=${k === tab} class="${k === tab ? 'on' : ''}">${label} <small>${c}</small></button>`).join('');
    let html;
    if (tab === 'cited') {
        const shown = docs.filter(d => !q || d.find.includes(q));
        const groups = new Map();
        for (const d of shown) (groups.get(d.group) || groups.set(d.group, []).get(d.group)).push(d);
        const block = ([g, ds]) => `<section class=srcs-group><h3>${esc(g)}</h3><div class="srcs-docs one">${ds.sort((a, b) => b.cites.length - a.cites.length || a.title.localeCompare(b.title)).map(source).join('')}</div></section>`;
        const sorted = [...groups].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
        // two columns of whole groups: largest first, each into the shorter column (by item count); one column when narrow
        const cols = [[], []], size = [0, 0];
        for (const g of sorted) { const i = size[1] < size[0] ? 1 : 0; cols[i].push(block(g)); size[i] += g[1].length + 1; }
        html = shown.length ? `<div class=srcs-cols>${cols.map(c => `<div class=srcs-col>${c.join('')}</div>`).join('')}</div>`
            : '';
    } else if (tab === 'uncited') html = entries(uncited, 'Records citing nothing', e => `${e.missing} <span class=of>of ${e.records}</span>`);
    else html = entries(wikiOnly, 'Records', e => e.records);
    $('#source-list').innerHTML = html;
}
root.addEventListener('click', e => {
    const t = e.target.closest('[data-tab],[data-open]');
    if (!t) return;
    if (t.dataset.tab) tab = t.dataset.tab;
    else open.has(t.dataset.open) ? open.delete(t.dataset.open) : open.add(t.dataset.open);
    draw();
});
$('#source-search').addEventListener('input', e => { q = e.target.value.trim().toLowerCase(); draw(); });
if (docs.length === 1) open.add(docs[0].id);          // one source: open it
draw();
})();
