/* sourcespage.js — the Sources page (wiki/sourcespage.py): a rail of the kinds of source and the two gaps; the sources of
   the kind picked grouped by outlet, one line each that unrolls its articles (with their evidence marks), the entries they
   support and how quoted and located they are; a side panel for the outlet, or the article, picked. The rail's choice is
   kept in the address (#s=<kind>). */
(function () {
const D = JSON.parse(document.getElementById('sp-data').textContent);
const NOWP = document.documentElement.getAttribute('data-wikipedia') === 'hide';      /* B98: Settings > Wikipedia > Hide */
if (NOWP) D.docs = D.docs.filter(d => !d.iswp);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const $ = id => document.getElementById(id);
const ic = d => `<svg viewBox="0 0 24 24">${d}</svg>`;
/* a source's four evidence marks: a kept copy, a retrieval date, quotes, places in it (some: a lighter mark) */
const EV = [
    ['A local copy', ic('<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'), d => d.file ? 1 : 0],
    ['Retrieved on a date', ic('<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 10h18M8 2v4M16 2v4"/>'), d => d.retrieved ? 1 : 0],
    ['Quotes the words', ic('<path d="M10 11h-4a1 1 0 0 1 -1 -1v-3a1 1 0 0 1 1 -1h3a1 1 0 0 1 1 1v6c0 2.667 -1.333 4.333 -4 5"/><path d="M19 11h-4a1 1 0 0 1 -1 -1v-3a1 1 0 0 1 1 -1h3a1 1 0 0 1 1 1v6c0 2.667 -1.333 4.333 -4 5"/>'), d => !d.n ? 0 : d.quoted === d.n ? 1 : d.quoted ? 2 : 0],   // Tabler quote (MIT), owner 2026-11-20
    ['Says where in it', ic('<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>'), d => !d.n ? 0 : d.located === d.n ? 1 : d.located ? 2 : 0],
];
const ev = d => `<span class="sp-ev">${EV.map(([t, svg, f]) => { const s = f(d); return `<span class="${s ? '' : 'off'}" title="${esc(t)}${s === 2 ? ': some' : s ? '' : ': none'}">${svg}${s ? `<b class="${s === 2 ? 'some' : ''}"></b>` : ''}</span>`; }).join('')}</span>`;
const TINT = ['--c1', '--c2', '--c3', '--c4', '--c5'];
function outletsOf(docs) {
    const O = {};
    for (const d of docs) {
        const o = O[d.outlet] ||= {name: d.outlet, group: d.group, arts: [], n: 0, types: {}, ents: {}, authors: new Set()};
        o.arts.push(d); o.n += d.n;
        for (const [t, k] of d.types) o.types[t] = (o.types[t] || 0) + k;
        for (const [t, rows] of d.ents) for (const [name, href, b] of rows) (o.ents[t] ||= new Map()).set(name, [href, b]);
        if (d.author) o.authors.add(d.author);
    }
    return Object.values(O).sort((a, b) => b.n - a.n);
}
let outlets = [];
const typesOf = o => Object.entries(o.types).sort((a, b) => b[1] - a[1]);
const tot = o => typesOf(o).reduce((s, x) => s + x[1], 0) || 1;
const bar = (o, cls) => `<div class="${cls}">${typesOf(o).map(([t, k], i) => `<i style="width:${k / tot(o) * 100}%;background:var(${TINT[Math.min(i, 4)]})" title="${esc(t)} ${k}"></i>`).join('')}</div>`;
const initials = t => t.replace(/\.(com|org|net|gov|eu|sa|uk)$/i, '').split(/[\s.\-]+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('');
const logo = o => D.faces[o.name] ? `<span class="sp-logo img"><img src="${esc(D.faces[o.name])}" alt=""></span>`
    : `<span class="dm-av sp-av" title="${esc(o.name)}">${esc(initials(o.name))}</span>`;
const face = a => D.faces[a] ? `<span title="${esc(a)}"><img src="${esc(D.faces[a])}" alt=""></span>` : `<span title="${esc(a)}">${esc(initials(a))}</span>`;
const faces = o => `<span class="sp-faces">${[...o.authors].slice(0, 4).map(face).join('')}</span>`;
const meter = (l, n, of) => `<div class="sp-meter"><span>${l}</span><span class="bar"><i style="width:${of ? n / of * 100 : 0}%"></i></span><span class="v">${n} / ${of}</span></div>`;
const sum = (o, k) => o.arts.reduce((s, d) => s + d[k], 0);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const item = (o, i) => `<div class="sp-item" data-o="${i}"><div class="sp-line" role="button" tabindex="0" aria-expanded="false"><span class="car">▸</span>${logo(o)}<span class="tt"><b>${esc(o.name)}</b></span>
  <span class="n">${plural(o.n, 'citation', 'citations')}</span>${bar(o, 'sp-mini')}${faces(o)}</div>
  <div class="sp-unroll" hidden>
   <div class="full"><div class="lbl">Articles</div><div class="sp-arts">${o.arts.slice().sort((a, b) => String(b.published).localeCompare(String(a.published))).map(d =>
     `<div class="sp-art" data-d="${D.docs.indexOf(d)}" role="button" tabindex="0"><time>${esc(d.published || '')}</time><b title="${esc(d.t)}">${esc(d.t)}</b><small>${d.n} cit.</small>${ev(d)}</div>`).join('')}</div></div>
   <div class="full"><div class="lbl">Cited for ${plural(tot(o), 'entity', 'entities')}</div>${bar(o, 'sp-comp')}<div class="sp-legend">${typesOf(o).map(([t, k], j) => `<span style="--k:var(${TINT[Math.min(j, 4)]})">${esc(t)} <small>${k}</small></span>`).join('')}</div></div>
   <div class="full"><div class="lbl">Entities</div><div class="sp-ents">${typesOf(o).map(([t]) => { const ns = [...(o.ents[t] || new Map())]; return `<details class="ent-g"><summary><span class="ent-car">▸</span>${esc(t)}</summary>${ns.slice(0, 10).map(([x, [h, b]]) => `<a href="${esc(h)}" data-b="${esc(b)}">${esc(x)}</a>`).join('')}${ns.length > 10 ? `<span class="more">+ ${ns.length - 10} more</span>` : ''}</details>`; }).join('')}</div></div>
  </div></div>`;
/* the rail */
const n = k => D.docs.filter(d => k === 'all' || d.cls === k).length;
const KINDS = D.kinds.filter(([k]) => k !== 'database' && (k !== 'unresolved' || n(k)));   // Wikidata has its own chip after Wikipedia; no Databases kind chip (the row would wrap)
const NOTHING = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="m14.5 12.5-5 5"/><path d="m9.5 12.5 5 5"/></svg>');
const DB = D.kinds.find(k => k[0] === 'database')[2];
$('sp-rail').innerHTML = KINDS.map(([k, l, svg]) => `<button type="button" data-s="${k}" ${n(k) ? '' : 'disabled'}>${svg}${esc(l)} <small>${n(k)}</small></button>`).join('')
    + `<span class="sep"></span><button type="button" class="gap" data-s="nothing" title="Entries citing nothing">${NOTHING}Zero Citations <small>${D.gaps.nothing.length}</small></button>`
    + `<button type="button" class="gap" data-s="wikipedia"${NOWP ? ' hidden' : ''} title="Entries citing Wikipedia alone"><span class="w">W</span>Wikipedia <small>${D.gaps.wikipedia.length}</small></button>`
    + `<button type="button" class="gap" data-s="wikidata" title="Entries citing Wikidata alone">${DB}Wikidata <small>${D.gaps.wikidata.length}</small></button>`;
/* the right rail (viewside.js), as on the charts: the outlet or article picked is its first tab; an entity picked in the list, or
   in the rail's list, shows its Selected card, whose close returns to the outlet or article */
const side = HydraSide({el: document.querySelector('.vside'), key: 'sp:filter', nodes: D.nodes, links: [], sets: D.sets, conf: {hide: [], hide_links: []},
    colour: () => '#888', title: b => D.nodes[b]?.t, onchange: () => {}, onfeature: f => pick(f.b), onclose: () => markEnt(null)});
function pick(b) {
    const n = D.nodes[b];
    if (!n) return false;
    side.card({b, t: n.t, k: n.k, s: n.s});
    markEnt(b);
    return true;
}
let sel = {};
const keep = () => history.replaceState(null, '', location.pathname + location.search + (sel.s && sel.s !== 'all' || sel.o || sel.a != null
    ? '#s=' + sel.s + (sel.o ? '&o=' + encodeURIComponent(sel.o) : '') + (sel.a != null ? '&a=' + sel.a : '') : ''));
const markEnt = b => document.querySelectorAll('#sp-list a[data-b]').forEach(a => a.classList.toggle('ent-sel', a.dataset.b === b));
function outletSide(o) {
    const site = o.arts.find(d => d.url)?.url?.split('/').slice(0, 3).join('/');
    side.page('Outlet', body => { body.innerHTML = `<div class="sp-hero">${logo(o)}<div><h2>${esc(o.name)}</h2><small>${esc(o.group)}</small></div></div>
      <div class="sp-kv"><span class="k">Articles</span><span>${o.arts.length}</span><span class="k">Citations</span><span>${o.n}</span>
      ${site ? `<span class="k">Site</span><span><a href="${esc(site)}" target="_blank" rel="noopener">${esc(site.replace(/^https?:\/\//, ''))}</a></span>` : ''}</div>
      ${o.authors.size ? `<div class="lbl">Journalists</div><div class="sp-people">${[...o.authors].map(a => `<div>${face(a)}${esc(a)}</div>`).join('')}</div>` : ''}
      <div class="lbl">Evidence</div>${meter('Quoted', sum(o, 'quoted'), o.n)}${meter('Located', sum(o, 'located'), o.n)}`; });
}
function articleSide(d) {
    const kv = [['Outlet', esc(d.outlet)], ['Author', esc(d.author)], ['Published', esc(d.published)], ['Retrieved', esc(d.retrieved)]].filter(([, v]) => v).map(([k, v]) => `<span class="k">${k}</span><span>${v}</span>`).join('');
    const go = (href, icon, label, ext) => href ? `<a class="sp-ibtn" href="${esc(href)}" title="${label}" aria-label="${label}"${ext ? ' target="_blank" rel="noopener"' : ''}>${D.icons[icon] || ''}</a>` : '';
    side.page('Article', body => { body.innerHTML = `<h2>${esc(d.t)}</h2><div class="sp-kv">${kv}</div>
      <div class="lbl">Evidence</div>${meter('Quoted', d.quoted, d.n)}${meter('Located', d.located, d.n)}
      ${d.quotes.length ? `<div class="lbl">In its words</div>${d.quotes.map(q => `<div class="sp-quote">${esc(q.q)}<small>${esc(q.what)}</small></div>`).join('')}` : ''}
      <div class="sp-acts">${go(d.href, 'book-open', 'Its page')}${go(d.url, 'globe', 'The original', true)}</div>`; });
}
/* the list for the rail's choice */
const HASH = location.hash;
let start = true;
function show(sec) {
    const hash = start ? HASH : '';
    start = false;
    if (!$('sp-rail').querySelector(`[data-s="${sec}"]:not(:disabled)`)) sec = 'all';
    document.querySelectorAll('#sp-rail button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.s === sec)));
    sel = {s: sec}; keep(); side.page(null);
    const list = $('sp-list');
    if (sec === 'nothing' || sec === 'wikipedia' || sec === 'wikidata') {
        const rows = D.gaps[sec];
        list.innerHTML = `<div class="sp-group"><h3>${{nothing: 'Entries citing nothing', wikipedia: 'Entries citing Wikipedia alone', wikidata: 'Entries citing Wikidata alone'}[sec]} <small>${rows.length} of ${D.entries}</small></h3>
          <div class="sp-gap">${rows.map(([t, h, b]) => `<a href="${esc(h)}" data-b="${esc(b)}">${esc(t)}</a>`).join('')}</div></div>`;
        return;
    }
    outlets = outletsOf(D.docs.filter(d => sec === 'all' || d.cls === sec));
    list.innerHTML = ['News and web', 'Encyclopedias', 'Databases', 'Unresolved'].map(g => {
        const os = outlets.filter(o => o.group === g);
        return os.length ? `<div class="sp-group"><h3>${esc(g)} <small>${plural(os.length, 'outlet', 'outlets')}</small></h3>${os.map(o => item(o, outlets.indexOf(o))).join('')}</div>` : '';
    }).join('');
    list.querySelectorAll('.sp-item').forEach(el => {
        const line = el.querySelector('.sp-line');
        const flip = () => {
            const open = !el.classList.contains('open');
            el.classList.toggle('open', open);
            line.setAttribute('aria-expanded', String(open));
            el.querySelector('.sp-unroll').hidden = !open;
            list.querySelectorAll('.sp-item, .sp-art').forEach(x => x.classList.toggle('sel', x === el));
            sel = {s: sec, o: outlets[+el.dataset.o].name}; keep();
            outletSide(outlets[+el.dataset.o]);
        };
        line.onclick = flip;
        line.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); } };
    });
    list.querySelectorAll('.sp-art').forEach(a => {
        const pick = e => { e.stopPropagation(); list.querySelectorAll('.sp-art').forEach(x => x.classList.toggle('sel', x === a)); sel = {s: sec, a: +a.dataset.d}; keep(); articleSide(D.docs[+a.dataset.d]); };
        a.onclick = pick;
        a.onkeydown = e => { if (e.key === 'Enter') pick(e); };
    });
    /* nothing is unfolded unless the address names an outlet or an article */
    const want = () => {
        const a = (hash.match(/[&#]a=(\d+)/) || [])[1], on = (hash.match(/[&#]o=([^&]+)/) || [])[1];
        const art = a != null && list.querySelector(`.sp-art[data-d="${a}"]`);
        const item = art ? art.closest('.sp-item') : on && [...list.querySelectorAll('.sp-item')].find(i => outlets[+i.dataset.o].name === decodeURIComponent(on));
        if (!item) return;
        item.querySelector('.sp-line').click();
        if (art) art.click();
    };
    want();
}
document.querySelectorAll('#sp-rail button').forEach(b => b.onclick = () => show(b.dataset.s));
/* a plain click on an entity's name picks it; Ctrl/Cmd-click, middle-click and the rest keep the link */
$('sp-list').addEventListener('click', ev => {
    const a = ev.target.closest('a[data-b]');
    if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button || !D.nodes[a.dataset.b]) return;
    ev.preventDefault(); ev.stopPropagation();
    pick(a.dataset.b);
});
show(decodeURIComponent((location.hash.match(/s=([^&]+)/) || [])[1] || 'all'));
})();
