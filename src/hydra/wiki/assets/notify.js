/* notify.js — what waits for the reader (hydra-docs plans/notifications.md, designs/notifications-v2.html, designs/minirail-panels.html):
   the bell in the rail's pill carries one badge, the highest-priority type waiting (the chat only its own, Needs you and Reply);
   the bell (Needs you, Reply: live messages from people) and the work clipboard (Done, Geo, Review, Save always, the others while
   they wait) each open their own panel, one labelled line per type (B133); a line opens that type's list in the rail's window layer, and opening it marks the type read (POST
   /notifications/seen). The server says what waits (/notifications.json, wiki/notifications.py); the Suggestions line is counted
   from the entry's own pill. Asked on load, every 45 s while the page is shown, and when it is shown again. Styled by minirail.css.
     HydraNotify.panel(btn, kb)   the bell or the clipboard was pressed: open or close its panel (kb: focus its first line)
     HydraNotify.badge()          mark the bell and the chat again (the pill was rebuilt)
     HydraNotify.poll()           ask the server again */
window.HydraNotify = (() => {
    const live = location.protocol !== 'file:';
    const NAME = {err: 'Failed', ask: 'Needs you', reply: 'Reply', done: 'Done', geo: 'Geo', src: 'Source', col: 'Collection',
                  rev: 'Review', sug: 'Suggest', save: 'Save'};
    const TIP = {err: 'Rebuild failed'};
    const ICON = {err: 'x', done: 'check', geo: 'map-pin', src: 'file-text', col: 'layers', rev: 'circle-dashed', save: 'pencil', sug: 'star'};
    const CHAT = '<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1"/></svg>';
    let S = null, menuEl = null, busy = false;
    const mk = (tag, attrs = {}, html) => {
        const x = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
        if (html != null) x.innerHTML = html;
        return x;
    };
    const svg = t => (S && S.icons && S.icons[t]) || '';
    const icon = k => k === 'ask' ? '<span class="glyph" aria-hidden="true">?</span>' : k === 'reply' ? CHAT : svg(ICON[k]);
    const els = () => window.HydraAct?.chatEls?.() || null;
    const cap = n => n > 99 ? '99+' : String(n);

    /* the Suggestions pill's own counts (act.js mounts it for the entry carried): never counted twice */
    const sugDots = () => [...document.querySelectorAll('#hydra-act>.act-pill:not(.act-chatpill) .si .dot')];
    const sugCount = () => sugDots().reduce((a, d) => a + (parseInt(d.textContent, 10) || 0), 0);
    function rows() {
        const order = [...(S?.order || [])], n = sugCount();
        if (n) { const at = order.indexOf('save'); order.splice(at < 0 ? order.length : at, 0, 'sug'); }
        return order;
    }
    const count = k => k === 'sug' ? sugCount() : (S?.types?.[k]?.n || 0);

    /* the two badges (B90): the bell carries the highest-priority type waiting; the chat only what is the chat's own (Needs you, Reply) */
    /* B133: two buttons share this panel code, each with its own types: the bell holds live messages from people (Needs you, Reply),
       the work button (a clipboard, class mr-work) the rest. A group: its panel key (aria-expanded / menuOf), its standing lines. */
    const CHATK = ['ask', 'reply'];
    const GROUPS = {
        bell: {key: 'l', label: 'Messages', sel: '.mr-bell:not(.mr-work)', fixed: ['ask', 'reply'], has: k => CHATK.includes(k)},
        work: {key: 'k', label: 'Work', sel: '.mr-work', fixed: ['done', 'geo', 'rev', 'save'], has: k => !CHATK.includes(k)},
    };
    const grpOf = btn => btn?.classList.contains('mr-work') ? 'work' : 'bell';
    const btnsOf = g => document.querySelectorAll(`#hydra-taskbar ${GROUPS[g].sel}, #hydra-act ${GROUPS[g].sel}`);    // B113: the taskbar's tray (Bar: Desktop) holds both too
    let menuGrp = '', menuBtn = null;
    function mark(b, k, base, said) {
        let nb = b.querySelector(':scope>.nb');
        if (!k) { nb?.remove(); b.title = base; b.setAttribute('aria-label', base); return; }
        if (!nb) { nb = mk('span', {'aria-hidden': 'true'}); b.append(nb); }
        const n = count(k);
        nb.className = 'nb' + ({err: ' err', ask: ' ask', done: ' dotonly'}[k] || '');
        nb.textContent = k === 'err' ? '!' : k === 'ask' ? '?' : k === 'done' ? '' : cap(n);
        b.title = said ? base : TIP[k] || NAME[k];
        b.setAttribute('aria-label', `${base}: ${TIP[k] || NAME[k]}${k === 'done' || k === 'err' || k === 'ask' ? '' : ' ' + n}`);
    }
    function badge() {
        const order = S?.order || [], e = els();
        if (e) for (const b of [e.btn, e.icon, ...document.querySelectorAll('#hydra-taskbar .tb-chat')]) mark(b, order.find(k => CHATK.includes(k)) || '', 'Chat');
        for (const g of Object.keys(GROUPS)) for (const b of btnsOf(g)) mark(b, order.find(k => k !== 'save' && GROUPS[g].has(k)) || '', GROUPS[g].label, true);
    }

    /* a group's panel: a labelled line for each of its types, the standing ones always, the others while they
       wait; a count only when there is one. Its button opens it (HydraMini.menu, which places it and closes it on Esc) */
    function closeMenu(back) { if (menuEl) window.HydraMini?.menuClose(back); }
    function drawMenu() {
        const G = GROUPS[menuGrp], wait = rows().filter(G.has), sug = wait.includes('sug');
        const list = [...wait.filter(k => !G.fixed.includes(k) && k !== 'sug'),
                      ...(menuGrp === 'work' ? ['done', 'geo', 'rev', ...(sug ? ['sug'] : []), 'save'] : G.fixed)];
        menuEl.replaceChildren(...list.map(k => {
            const n = count(k), label = TIP[k] || NAME[k];
            const it = mk('button', {type: 'button', class: `mi k-${k}`, role: 'menuitem', title: label, 'aria-label': n ? `${label} ${n}` : label, 'aria-disabled': n ? null : 'true'},
                          icon(k) + `<span class="nm">${label}</span>` + (n ? `<b>${cap(n)}</b>` : ''));
            if (n) it.onclick = () => pick(k);
            return it;
        }));
        window.HydraMini?.place();
    }
    function panel(btn, kb) {
        const R = window.HydraMini;
        if (!R) return;
        const g = grpOf(btn);
        if (R.menuOf() === GROUPS[g].key) { R.menuClose(); return; }
        menuGrp = g; menuBtn = btn;
        menuEl = mk('div', {class: 'nt-menu', role: 'menu', 'aria-label': GROUPS[g].label});
        drawMenu();
        const mine = menuEl;
        R.menu(menuEl, {side: 'l', key: GROUPS[g].key, btn, kb, onclose: () => { if (menuEl === mine) menuEl = null; }});
    }

    /* a row: Suggestions opens the entry's pill; any other its list, which marks it read */
    function pick(k) {
        closeMenu();
        if (k === 'sug') { sugDots()[0]?.closest('.si')?.click(); return; }
        const t = S?.types?.[k];
        if (!t) return;
        showList(k, t.lines);
        if (k !== 'save') seen([k]);
    }
    const ago = at => {
        const t = Date.parse(at);
        if (!at || isNaN(t)) return '';
        const m = Math.max(1, Math.round((Date.now() - t) / 60000));
        return m < 60 ? m + 'm' : m < 1440 ? Math.round(m / 60) + 'h' : m < 525600 ? Math.round(m / 1440) + 'd' : Math.round(m / 525600) + 'y';
    };
    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
    function showList(k, lines) {
        const R = window.HydraMini;
        if (!R) return;
        for (const w of R.layer().querySelectorAll(':scope>.nt-win')) R.hide(w);
        const close = mk('button', {type: 'button', class: 'x', title: 'Close', 'aria-label': 'Close'}, svg('x'));
        const head = mk('div', {class: `wh k-${k}`}, icon(k) + `<span class="nm">${esc(TIP[k] || NAME[k])}</span>`);
        head.append(close);
        const body = mk('div', {class: 'nt-lines', role: 'list'});
        for (const l of lines) {
            const mini = (l.m || []).map(([t, n, add]) => `<span class="${add ? 'add' : ''}">${svg(t)}${n}</span>`).join('');
            const ln = mk(l.href ? 'a' : 'div', {class: `ln k-${k}${l.u ? ' unread' : ''}`, role: 'listitem', href: l.href || null, title: l.t},
                          `<span class="u" aria-hidden="true"></span>${icon(k)}<span class="nm">${esc(l.t)}</span>`
                          + (mini ? `<span class="mc">${mini}</span>` : '') + `<span class="ago">${ago(l.at)}</span>`);
            if (l.u) ln.setAttribute('aria-label', `${l.t}, new`);
            body.append(ln);
        }
        const w = mk('section', {class: 'nt-win', 'aria-label': TIP[k] || NAME[k]});
        w.append(head, body);
        close.onclick = () => R.hide(w);
        R.show(w, {anchor: () => menuBtn?.isConnected ? menuBtn : btnsOf(menuGrp || 'bell')[0]});
        close.focus({preventScroll: true});
    }

    async function seen(kinds) {
        try {
            const r = await fetch('/notifications/seen', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'},
                                                          body: JSON.stringify({types: kinds})});
            if (r.ok) { S = await r.json(); badge(); }
        } catch {}
    }
    async function poll() {
        if (!live || busy) return;
        busy = true;
        try {
            const r = await fetch('/notifications.json', {cache: 'no-store'});
            if (r.ok) { S = await r.json(); badge(); if (menuEl) drawMenu(); }
        } catch {}
        busy = false;
    }
    if (live) {
        const start = () => { poll(); setInterval(() => { if (document.visibilityState === 'visible') poll(); }, 45000); };
        document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') poll(); });
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
    }
    return {panel, badge, poll};
})();
