/* Settings > Scroll line (key hydra-scrollline). A line along the foot of the window bar (top of the window in a browser): full on
   every page; on a page with a long list, a dim track with the scroll position drawn over it. */
(() => {
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else init();
    function init() {
    const root = document.documentElement;
    const tracks = /^(on|panel)$/.test(root.getAttribute('data-scrollline'));     // on = Canvas, panel = Panel
    if (!tracks && !root.hasAttribute('data-barline')) return;                     // Bar line alone: the same line, full, never tracking
    const $ = s => document.querySelector(s);
    /* the page's one main scroller, as [selector, canvas]: a list panel (canvas: Canvas takes its box off) or a form/column panel (only its
       scrollbar goes). Any other page reads in the page or the document. Only once it overflows: no overflow, the full line. Charts (.vwrap)
       and Review (.rv) have no scroller here. */
    const SCROLLERS = [['.cl-wrap>.cl-list', 1], ['.sp-wrap>.sp-list', 1], ['.dm-wrap>.dm-main', 1], ['.lb>.lb-mid', 0], ['.ac-wrap .panel', 0]];
    /* a page with two scrollers that read as one (Documents: the list and the workbench text): both lose their bars together, the line follows the one scrolled last */
    const GROUPS = [['.dc-wrap .dc-rows', '.dc-wrap .dc-scroll']];
    const OUT = '.vwrap,.rv';
    let last = null;
    const room = el => el ? el.scrollHeight - el.clientHeight : 0;
    const pick = () => {
        if (!tracks) return null;
        for (const g of GROUPS) {
            const els = g.map(sel => $(sel)).filter(x => room(x) > 1);
            if (els.length) return {el: els.includes(last) ? last : els.sort((x, y) => room(y) - room(x))[0], els, kind: 'canvas'};
        }
        for (const [sel, canvas] of SCROLLERS) {
            const el = [...document.querySelectorAll(sel)].filter(x => room(x) > 1).sort((x, y) => room(y) - room(x))[0];
            if (el) return {el, kind: canvas ? 'canvas' : 'panel'};
        }
        if ($(OUT)) return null;
        const el = [$('.page'), document.body, document.scrollingElement].find(x => x && room(x) > 1 && getComputedStyle(x).overflowY !== 'hidden');
        return el ? {el, kind: 'page'} : null;
    };
    const line = document.createElement('div'), fill = document.createElement('i'), edge = document.createElement('b');
    line.id = 'scrollline'; line.setAttribute('aria-hidden', 'true'); fill.appendChild(edge); line.appendChild(fill);
    let bar = null, tries = 0, marked = [];
    const place = () => {
        if (!bar) return;
        /* the bar's own outer shape, so the line lies on the bar's border and shares its curve at both corners: one curve, not
           the border's plus a second just inside it (owner 2026-11-21) (wiki.css #scrollline.in-bar) */
        const b = bar.getBoundingClientRect(), r = parseFloat(getComputedStyle(bar).borderBottomLeftRadius) || 0;
        line.classList.add('in-bar');
        line.style.left = b.left + 'px'; line.style.top = b.top + 'px';
        line.style.width = b.width + 'px'; line.style.height = b.height + 'px';
        line.style.borderRadius = r + 'px';
    };
    const draw = () => {
        const hit = pick(), el = hit && hit.el, f = el ? Math.min(1, Math.max(0, el.scrollTop / room(el))) : 1;
        const now = hit ? hit.els || [el] : [];
        marked.forEach(x => { if (!now.includes(x)) x.removeAttribute('data-sl'); });
        marked = now;
        now.forEach(x => { if (hit.kind === 'page') x.removeAttribute('data-sl'); else x.setAttribute('data-sl', hit.kind); });      // CSS hides a marked scroller's bar
        line.classList.toggle('scrolling', !!el);
        fill.style.width = (100 * f).toFixed(2) + '%';
        line.style.setProperty('--f', f.toFixed(4));
        root.toggleAttribute('data-sl-scroll', !!hit && hit.kind === 'page');
        place();
    };
    const soon = () => requestAnimationFrame(draw);
    const host = () => {
        const desktop = root.hasAttribute('data-hydra-desktop');
        bar = desktop && document.getElementById('hydra-windowbar');
        if (desktop && !bar && tries++ < 60) { setTimeout(host, 50); return; }   // the shell injects the bar a moment after load
        if (!tracks && !bar) return;                                               // Bar line is the window bar's: nothing in a browser
        document.body.appendChild(line);
        draw();
    };
    document.addEventListener('scroll', ev => { last = ev.target; soon(); }, {passive: true, capture: true});
    addEventListener('resize', soon);
    addEventListener('load', soon);
    new MutationObserver(soon).observe($('main') || document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ['hidden']});
    /* B161: while a page navigation is in flight the line runs a short segment along itself, looping, until the new page shows (the
       new page draws its own line at rest; the old one is gone with the old page). CSS: #scrollline.loading */
    let loadTimer = 0;
    const loadOn = () => { line.classList.add('loading'); clearTimeout(loadTimer); loadTimer = setTimeout(() => line.classList.remove('loading'), 10000); };
    if (window.navigation) {
        navigation.addEventListener('navigate', ev => {
            if (ev.hashChange || ev.downloadRequest !== null || new URL(ev.destination.url).origin !== location.origin) return;
            setTimeout(() => { if (!ev.defaultPrevented) loadOn(); }, 0);
        });
    } else addEventListener('beforeunload', loadOn);
    addEventListener('pageshow', () => line.classList.remove('loading'));
    host();
    }
})();
