/* notify.js — what waits for the reader (hydra-docs plans/notifications.md, designs/notifications-v2.html): one badge on the
   chat bubble (attached in the rail's pill, or its own circle), the highest-priority type waiting; pressed, a small menu
   above it, one row per waiting type (icon and number), the chat last; a row opens that type's list in the rail's window
   layer, and opening it marks the type read (POST /notifications/seen). The server says what waits (/notifications.json,
   wiki/notifications.py); the Suggestions row is counted from the entry's own pill. Asked on load, every 45 s while the
   page is shown, and when it is shown again. Styled by minirail.css (the rail's component).
     HydraNotify.menu()   the bubble was pressed: true when the menu opened or closed instead of the chat
     HydraNotify.poll()   ask the server again */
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
    const bubble = () => { const e = els(); return e ? (e.docked ? e.icon : e.btn) : null; };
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

    /* the one badge, on both of the bubble's forms */
    function badge() {
        const e = els();
        if (!e) return;
        const k = S?.top || '';
        for (const b of [e.btn, e.icon]) {
            let nb = b.querySelector(':scope>.nb');
            if (!k) { nb?.remove(); b.title = 'Chat'; b.setAttribute('aria-label', 'Chat'); continue; }
            if (!nb) { nb = mk('span', {'aria-hidden': 'true'}); b.append(nb); }
            const n = count(k);
            nb.className = 'nb' + ({err: ' err', ask: ' ask', done: ' dotonly'}[k] || '');
            nb.textContent = k === 'err' ? '!' : k === 'ask' ? '?' : k === 'done' ? '' : cap(n);
            b.title = TIP[k] || NAME[k];
            b.setAttribute('aria-label', `Chat: ${TIP[k] || NAME[k]}${k === 'done' || k === 'err' || k === 'ask' ? '' : ' ' + n}`);
        }
    }

    /* the menu: above the bubble (below it when there is no room), inside the window */
    function place() {
        const b = bubble();
        if (!menuEl || !b) return;
        const r = b.getBoundingClientRect(), W = menuEl.offsetWidth, H = menuEl.offsetHeight;
        const top = (document.getElementById('hydra-windowbar')?.getBoundingClientRect().bottom || 0) + 8;
        let y = r.top - 10 - H;
        if (y < top) y = r.bottom + 10;
        const x = Math.max(8, Math.min(r.left + r.width / 2 - W / 2, innerWidth - W - 8));
        menuEl.style.left = Math.round(x) + 'px';
        menuEl.style.top = Math.round(Math.max(top, Math.min(y, innerHeight - H - 8))) + 'px';
    }
    function closeMenu(focus) {
        if (!menuEl) return;
        menuEl.remove();
        menuEl = null;
        const e = els();
        if (e) for (const b of [e.btn, e.icon]) { b.classList.remove('on'); b.setAttribute('aria-expanded', 'false'); }
        if (focus) bubble()?.focus();
    }
    function drawMenu() {
        const list = rows();
        const items = list.map(k => {
            const n = count(k);
            const it = mk('button', {type: 'button', class: `mi k-${k}`, role: 'menuitem', title: TIP[k] || NAME[k], 'aria-label': `${TIP[k] || NAME[k]} ${n}`},
                          icon(k) + `<b>${cap(n)}</b>`);
            it.onclick = () => pick(k);
            return it;
        });
        const chat = mk('button', {type: 'button', class: 'mi k-chat', role: 'menuitem', title: 'Chat', 'aria-label': 'Chat'}, CHAT);
        chat.onclick = () => { closeMenu(); window.HydraAct?.chat(true); };
        menuEl.replaceChildren(...items, mk('span', {class: 'sep', 'aria-hidden': 'true'}), chat);
        place();
    }
    function openMenu() {
        const R = window.HydraMini;
        if (!R) return false;
        menuEl = mk('div', {class: 'nt-menu', role: 'menu', 'aria-label': 'Notifications'});
        R.layer().append(menuEl);
        drawMenu();
        const e = els();
        for (const b of [e.btn, e.icon]) { b.classList.add('on'); b.setAttribute('aria-expanded', 'true'); }
        menuEl.querySelector('.mi')?.focus({preventScroll: true});
        menuEl.addEventListener('keydown', ev => {
            const all = [...menuEl.querySelectorAll('.mi')], i = all.indexOf(document.activeElement);
            if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
                ev.preventDefault();
                all[(i + (ev.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus();
            }
        });
        return true;
    }
    function menu() {
        if (menuEl) { closeMenu(); return true; }
        if (!live || !S || !S.top) return false;
        return openMenu();
    }
    document.addEventListener('pointerdown', ev => {
        if (!menuEl || menuEl.contains(ev.target)) return;
        const e = els();
        if (e && (e.btn.contains(ev.target) || e.icon.contains(ev.target))) return;     // the bubble's own click closes it
        closeMenu();
    }, true);
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && menuEl) closeMenu(true); });
    addEventListener('resize', () => place());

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
        R.show(w, {anchor: () => bubble()});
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
    return {menu, poll};
})();
