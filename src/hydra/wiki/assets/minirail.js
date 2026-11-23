/* minirail.js — the mini rail (owner 2026-11-20, BG2): one component, styled only by minirail.css. A circle (the action
   button) floats over every page at the same place, bottom left of the content (beside the wiki's side menu); a drag carries
   it anywhere (kept per browser, brought back inside on resize; a drag never presses). Pressed, the entry's actions bloom
   round it in a quarter ring and the page's tools unfold in a column. A pill (Suggestions, or the chat's own) sits beside it.
   Every window it opens goes into ONE layer over the page (#hydra-act-layer, a child of <body>), one window at a time,
   placed by one rule next to the rail: above it, below it when there is no room, beside it when neither fits, always
   inside the window. act.js says what is carried and builds the windows' content; this file owns where everything sits.
   Two variants of the same component (Settings > Rail, `hydra-minirail`): Floating, the default, and Embedded (owner BJ2):
   the button is the profile circle at the right of the desktop's window bar (its portrait or initials; Profile is then an
   item of its ring), the pill and tools extend to its left and below, its windows open below it, right-aligned; in a plain
   browser the same at the top right of the window. Embedded does not drag.
     HydraMini.draw({face, label, acts, tools, cap})   the button's face, the ring [{ic, label, href | onclick}],
                                                       the tools [{ic, label, off, onclick}], the caption {t, k}
     HydraMini.show(w, {anchor, keep, free, onclose})  a window in the layer (replacing the one shown); anchor() an element
                                                       to place it by instead of the rail; free() true: leave it where it is
     HydraMini.hide(w), shown(), place()               slide one away; the windows shown; place again
     HydraMini.pill(x), unpill(x), layer(), root(), side(), close(), mode() (the Settings choice read again) */
window.HydraMini = (() => {
    const EDGE = 8, GAP = 10, POSK = 'hydra-act-pos', MK = 'hydra-minirail';
    const readMode = () => { try { return hydraPrefs.get(MK) === 'embedded' ? 'embedded' : ''; } catch { return ''; } };
    let MODE = readMode();
    const USER = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/></svg>';
    const PLUS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12h14M12 5v14"/></svg>';
    let side = 'left';
    try { if (hydraPrefs.get('hydra-act-side') === 'right') side = 'right'; } catch {}
    let POS = null;
    try { const v = JSON.parse(hydraPrefs.get(POSK) || 'null'); if (Array.isArray(v) && v.length === 2 && v.every(Number.isFinite)) POS = v; } catch {}
    let el = null, open = false, hover = '', model = {}, cur = null;
    const opts = new WeakMap();
    const mk = (tag, attrs = {}, ...kids) => {
        const x = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
        x.append(...kids.filter(k => k != null));
        return x;
    };
    const ic = i => {
        if (i instanceof Element) return i.cloneNode(true);
        const s = mk('span', {class: 'ico', 'aria-hidden': 'true'});
        s.innerHTML = i || PLUS;
        return s;
    };
    const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, Math.max(lo, hi)));
    /* the desktop's window bar lies over the page's top: nothing is placed under it */
    const topEdge = () => (document.getElementById('hydra-windowbar')?.getBoundingClientRect().bottom || 0) + EDGE;
    const size = () => el?.btn.offsetWidth || 56;
    /* Embedded: the window bar's profile circle (desktop_chrome.js), which the rail stands in for while it holds it */
    const profile = () => document.querySelector('#hydra-windowbar .window-profile');
    const profileLink = () => profile()?.querySelector('a[href]') || null;
    function profileFace() {
        const a = profileLink();
        if (!a) return null;
        const im = a.querySelector('img');
        if (im) return mk('img', {src: im.src, alt: '', draggable: 'false'});
        if (!a.textContent.trim()) return null;
        return mk('span', {class: 'mr-initials', style: `background:${a.style.background || 'var(--link)'}`}, a.textContent.trim());
    }
    let barWatch = null;
    function watchBar() {
        barWatch?.disconnect(); barWatch = null;
        if (!MODE) { for (const h of document.querySelectorAll('#hydra-windowbar .window-profile[data-rail]')) h.removeAttribute('data-rail'); return; }
        profile()?.setAttribute('data-rail', '');
        if (!window.MutationObserver) return;
        let last = '';
        const key = () => { const a = profileLink(); return (document.getElementById('hydra-windowbar') ? 'b' : '') + (a ? 'p' + a.innerHTML + a.style.background : ''); };
        last = key();
        barWatch = new MutationObserver(() => {                                     // the bar, the circle and its portrait arrive late
            const k = key();
            if (k === last) return;
            last = k;
            profile()?.setAttribute('data-rail', '');
            draw(model);
        });
        barWatch.observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'src']});
    }

    /* the ring: bubbles on one arc round the button, from a little above its side upward, as close as they fit; with tools
       above the button the arc stops short of them. Too many for one arc of the widest radius: a second, outside it */
    const FROM = 20, STEP = 46, R0 = 84, WIDE = 190, RAD = Math.PI / 180;
    const upTo = (r, tools) => tools ? Math.acos(Math.min(1, 46 / r)) / RAD : 86;
    const holds = (r, t) => Math.floor(r * (upTo(r, t) - FROM) * RAD / STEP) + 1;
    const fit = (n, r, t) => { while (holds(r, t) < n && r < 400) r += 4; return r; };
    function arc(k, r, t, out) {
        const to = upTo(r, t);
        for (let i = 0; i < k; i++) {
            const a = (k === 1 ? FROM + 18 : FROM + (to - FROM) * i / (k - 1)) * RAD;
            out.push([Math.round(r * Math.cos(a)), Math.round(-r * Math.sin(a))]);      // mirrored by CSS on the right or near the top
        }
    }
    function spots(n, t) {
        const out = [];
        if (!n) return out;
        const r = fit(n, R0, t);
        if (r <= WIDE) { arc(n, r, t, out); return out; }
        const inner = holds(110, t);
        arc(inner, 110, t, out);
        arc(n - inner, fit(n - inner, 166, t), t, out);
        return out;
    }

    function build() {
        if (el) return el;
        el = {root: mk('div', {id: 'hydra-act'}),
              btn: mk('button', {type: 'button', class: 'act-btn', 'aria-expanded': 'false', 'aria-haspopup': 'menu', 'aria-label': 'Actions'}),
              ring: mk('div', {class: 'act-ring', role: 'menu'}), tools: mk('div', {class: 'act-rail', role: 'toolbar'}),
              cap: mk('div', {class: 'act-cap', 'aria-live': 'polite', hidden: ''}),
              layer: mk('div', {id: 'hydra-act-layer'})};
        el.btn.append(ic(PLUS));
        el.root.append(el.tools, el.ring, el.cap, el.btn);
        document.body.append(el.root, el.layer);
        let drag = null, dragged = false;
        el.btn.addEventListener('pointerdown', ev => {
            if (ev.button !== 0 || MODE) return;
            const r = el.root.getBoundingClientRect();
            drag = {x: ev.clientX, y: ev.clientY, ox: r.left, oy: r.top, moved: false};
            try { el.btn.setPointerCapture(ev.pointerId); } catch {}
        });
        el.btn.addEventListener('pointermove', ev => {
            if (!drag) return;
            if (!drag.moved && Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < 6) return;
            if (!drag.moved) { drag.moved = true; toggle(false); el.root.classList.add('dragging'); }
            POS = [drag.ox + ev.clientX - drag.x, drag.oy + ev.clientY - drag.y];
            place();
        });
        const drop = () => {
            if (!drag) return;
            const moved = drag.moved;
            drag = null;
            el.root.classList.remove('dragging');
            if (!moved) return;
            dragged = true;
            setTimeout(() => { dragged = false; }, 0);
            try { hydraPrefs.set(POSK, JSON.stringify(POS)); } catch {}
        };
        el.btn.addEventListener('pointerup', drop);
        el.btn.addEventListener('pointercancel', drop);
        el.btn.addEventListener('click', () => {
            if (dragged) { dragged = false; return; }
            if (model.fold) { unroll(!pinned, true); return; }                      // nothing carried: the press unrolls the pill's tools
            toggle(!open);
        });
        /* the unroll (CE3): hovering the circle (a mouse) shows the pill's folded tools; a press keeps them out until Esc or a click away */
        el.btn.addEventListener('pointerenter', ev => { if (model.fold && ev.pointerType === 'mouse' && !el.root.classList.contains('dragging')) { clearTimeout(rollT); fold(true); } });
        el.root.addEventListener('pointerleave', ev => { if (ev.pointerType === 'mouse' && !pinned) { clearTimeout(rollT); rollT = setTimeout(() => fold(false), 280); } });
        el.root.addEventListener('pointerenter', () => clearTimeout(rollT));
        el.root.addEventListener('click', ev => { if (pinned && ev.target.closest('.mr-fold .si')) unroll(false); });
        document.addEventListener('pointerdown', ev => { if (open && !el.root.contains(ev.target)) toggle(false); if (pinned && !el.root.contains(ev.target)) unroll(false); });
        document.addEventListener('keydown', ev => {
            if (ev.key !== 'Escape') return;
            if (open) { toggle(false); el.btn.focus(); }
            else if (pinned || el.root.classList.contains('unrolled')) { unroll(false); el.btn.focus(); }
        });
        addEventListener('resize', () => place());
        const nav = document.querySelector('header.site');
        if (window.ResizeObserver) {
            if (nav) new ResizeObserver(() => place()).observe(nav);
            el.watch = new ResizeObserver(() => placeWin());
            el.watch.observe(el.root);
        }
        el.root.classList.toggle('embedded', !!MODE);
        watchBar();
        place();
        return el;
    }

    /* the button's spot: the one kept, else bottom left of the content (right of the wiki's side menu when it is a column) */
    function home() {
        const nb = document.querySelector('header.site')?.getBoundingClientRect();
        const x = nb && nb.width && nb.right < innerWidth * .4 && nb.height > innerHeight * .5 ? Math.round(nb.right) + 16 : 16;
        return [side === 'right' ? innerWidth - size() - 16 : x, innerHeight - size() - 30];
    }
    /* Embedded: centred on the profile circle, else just left of the window controls, else at the window's top right */
    function embeddedAt() {
        const s = size(), a = profileLink(), bar = document.getElementById('hydra-windowbar');
        let cx, cy;
        if (a) { const r = a.getBoundingClientRect(); cx = r.left + r.width / 2; cy = r.top + r.height / 2; }
        else if (bar) { const b = bar.getBoundingClientRect(), c = bar.querySelector('.window-controls')?.getBoundingClientRect(); cx = (c ? c.left : b.right) - 20; cy = b.top + b.height / 2; }
        else { cx = innerWidth - 16 - s / 2; cy = 12 + s / 2; }
        return [cx - s / 2, cy - s / 2];
    }
    function place() {
        if (!el) return;
        const S = size();
        if (MODE) {
            const [x, y] = embeddedAt();
            el.root.style.left = Math.round(x) + 'px';
            el.root.style.top = Math.round(y) + 'px';
            el.root.classList.add('right', 'below');
            placeWin();
            return;
        }
        let [x, y] = POS || home();
        x = Math.round(clamp(x, EDGE, innerWidth - S - EDGE));
        y = Math.round(clamp(y, topEdge(), innerHeight - S - EDGE));
        if (POS) POS = [x, y];
        el.root.style.left = x + 'px';
        el.root.style.top = y + 'px';
        /* the pill and the ring open toward the middle of the window; the ring and tools below the button near the top */
        const cx = x + S / 2, cy = y + S / 2;
        el.root.classList.toggle('right', cx > innerWidth / 2);
        el.root.classList.toggle('below', cy < 480 && innerHeight - cy > cy);
        placeWin();
    }

    /* the rail's own rect: the button and its pill */
    function railRect() {
        const rs = [el.btn, ...el.root.querySelectorAll(':scope>.act-pill')].map(x => x.getBoundingClientRect()).filter(r => r.width);
        if (!rs.length) { const x = parseFloat(el.root.style.left) || 0, y = parseFloat(el.root.style.top) || 0, S = size(); return {left: x, top: y, right: x + S, bottom: y + S, width: S, height: S}; }
        const l = Math.min(...rs.map(r => r.left)), t = Math.min(...rs.map(r => r.top));
        const r = Math.max(...rs.map(r => r.right)), b = Math.max(...rs.map(r => r.bottom));
        return {left: l, top: t, right: r, bottom: b, width: r - l, height: b - t};
    }
    /* THE placement rule: next to the anchor (the rail, or what the window names), above it, else below it, else beside it,
       else on the roomier side with its height capped to the room; aligned to the anchor's edge toward the middle; inside the window */
    function placeWin() {
        if (!el || !cur) return;
        const w = cur, o = opts.get(w) || {};
        if (o.free?.()) return;
        const a = o.anchor?.()?.getBoundingClientRect() || railRect();
        const top = topEdge(), bot = innerHeight - EDGE, lft = EDGE, rgt = innerWidth - EDGE;
        w.style.maxHeight = '';
        const W = w.offsetWidth;
        let H = w.offsetHeight;
        const up = a.top - GAP - top, down = bot - a.bottom - GAP;
        const inward = a.left + a.width / 2 <= innerWidth / 2;
        let x = inward ? a.left : a.right - W, y;
        if (H <= up) y = a.top - GAP - H;
        else if (H <= down) y = a.bottom + GAP;
        else {
            const roomR = rgt - a.right - GAP, roomL = a.left - GAP - lft;
            if (W <= roomR || W <= roomL) {
                x = (inward ? W <= roomR : W > roomL) ? a.right + GAP : a.left - GAP - W;
                if (H > bot - top) { w.style.maxHeight = (bot - top) + 'px'; H = w.offsetHeight; }
                y = a.bottom - H;
            } else {
                const room = Math.max(up, down);
                w.style.maxHeight = Math.max(80, room) + 'px';
                H = w.offsetHeight;
                y = up >= down ? a.top - GAP - H : a.bottom + GAP;
            }
        }
        w.style.left = Math.round(clamp(x, lft, rgt - W)) + 'px';
        w.style.top = Math.round(clamp(y, top, bot - H)) + 'px';
    }

    function caption() {
        const c = model.cap;
        el.cap.replaceChildren(...(hover ? [mk('b', {}, hover)] : c ? [mk('b', {}, c.t), c.k ? mk('small', {}, c.k) : null] : []));
        el.cap.hidden = !open || !(hover || c);
    }
    const tip = (x, label) => {
        x.addEventListener('pointerenter', () => { hover = label; caption(); });
        x.addEventListener('pointerleave', () => { hover = ''; caption(); });
        x.addEventListener('focus', () => { hover = label; caption(); });
        x.addEventListener('blur', () => { hover = ''; caption(); });
    };
    function draw(m) {
        model = m || {};
        build();
        el.root.hidden = !!model.hidden;
        if (model.hidden) { toggle(false); return; }
        el.root.classList.toggle('can-fold', !!model.fold);
        if (!model.fold) { pinned = false; fold(false); }
        const face = (MODE ? profileFace() : null) || model.face;
        el.btn.replaceChildren(ic(face || PLUS));
        el.btn.classList.toggle('has-face', !!face && face.tagName === 'IMG');
        el.btn.setAttribute('aria-label', model.label || 'Actions');
        const me = MODE && profileLink() ? [{ic: USER, label: 'Profile', href: profileLink().getAttribute('href')}] : [];
        const acts = [...(model.acts || []), ...me], tools = model.tools || [], at = spots(acts.length, tools.length > 0);
        el.ring.replaceChildren(...acts.map((a, i) => {
            const [x, y] = at[i];
            const it = mk(a.href ? 'a' : 'button', {class: 'act-it', role: 'menuitem', 'aria-label': a.label, title: a.label,
                                                    ...(a.href ? {href: a.href} : {type: 'button'}), style: `--x:${x}px;--y:${y}px;--i:${i}`}, ic(a.ic));
            it.onclick = ev => { toggle(false); if (a.onclick) { ev.preventDefault(); a.onclick(ev); } };
            tip(it, a.label);
            return it;
        }));
        el.tools.replaceChildren(...tools.map((t, i) => {
            const it = mk('button', {type: 'button', class: 'act-tool', 'aria-label': t.label, title: t.off ? `${t.label}: select an entity first` : t.label,
                                     'aria-disabled': t.off ? 'true' : null, style: `--i:${i}`}, ic(t.ic));
            it.onclick = () => { if (t.off) return; toggle(false); t.onclick(); };
            tip(it, t.label);
            return it;
        }));
        for (const im of el.root.querySelectorAll('img')) im.draggable = false;       // a portrait never takes the drag from the rail
        caption();
        place();
    }
    let pinned = false, rollT = 0;
    function fold(on) {
        if (!el) return;
        el.root.classList.toggle('unrolled', !!on && !!model.fold);
        el.btn.setAttribute('aria-expanded', String(el.root.classList.contains('unrolled')));
        placeWin();
    }
    function unroll(on, press) { pinned = !!on; clearTimeout(rollT); fold(on); if (press && on) el.btn.focus({preventScroll: true}); }
    function toggle(on) {
        if (!el) return;
        open = !!on;
        el.root.classList.toggle('open', open);
        el.layer.classList.toggle('hush', open);                                     // the ring over the window: the window waits
        el.btn.setAttribute('aria-expanded', String(open));
        hover = '';
        caption();
    }

    /* the pill: kept beside the button, toward the middle of the window */
    function pill(x) {
        build();
        x.classList.add('act-pill');
        el.root.append(x);
        for (const im of x.querySelectorAll('img')) im.draggable = false;
        el.root.classList.add('has-pill');
        el.watch?.observe(x);
        placeWin();
    }
    function unpill(x) {
        if (!el || !x) return;
        el.watch?.unobserve(x);
        x.remove();
        el.root.classList.toggle('has-pill', !!el.root.querySelector(':scope>.act-pill'));
        placeWin();
    }

    /* one window at a time: showing one sends the one shown away */
    function show(w, o = {}) {
        build();
        toggle(false);
        opts.set(w, o);
        if (cur && cur !== w) hide(cur);
        for (const x of [...el.layer.children]) if (x !== w && x.classList.contains('down') && !opts.get(x)?.keep) x.remove();  // one leaving goes now
        w.classList.add('act-win');
        w.classList.remove('down');
        if (w.parentNode !== el.layer) el.layer.append(w);
        cur = w;
        el.watch?.observe(w);
        placeWin();
        void w.offsetWidth;                                                          // its start, so it slides in
        w.classList.add('up');
        return w;
    }
    function hide(w) {
        if (!el || !w || w.parentNode !== el.layer || w.classList.contains('down')) return;
        const o = opts.get(w) || {};
        if (cur === w) cur = null;
        el.watch?.unobserve(w);
        w.classList.add('down');
        w.classList.remove('up');
        if (!o.keep) setTimeout(() => { if (w.classList.contains('down') && w !== cur) w.remove(); }, 200);
        o.onclose?.();
    }
    const shown = () => el ? [...el.layer.children].filter(w => w.classList.contains('act-win') && !w.classList.contains('down')) : [];

    return {
        draw, show, hide, shown, pill, unpill, place: () => { place(); },
        close: () => toggle(false),
        mode() {
            MODE = readMode();
            if (!el) return;
            toggle(false);
            el.root.classList.toggle('embedded', !!MODE);
            el.root.classList.remove('right', 'below');
            watchBar();
            draw(model);
        },
        layer: () => build().layer, root: () => build().root, side: () => side,
    };
})();
