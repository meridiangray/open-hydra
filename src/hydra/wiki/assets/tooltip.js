/* The hover text: one styled hint in place of the browser's own tooltip. On hover or keyboard focus, an element's `title`
   (or an SVG shape's <title>) moves to data-hint, so the browser draws nothing, and after a short wait the hint shows below
   it, above when the window's foot is near, kept inside the window. [data-tip] keeps its own CSS hint (wiki.css). */
(() => {
    if (window.__hydraHint) return;
    window.__hydraHint = true;
    const WAIT = 400, GAP = 6, EDGE = 8;
    let tip = null, on = null, timer = 0;
    const box = () => tip ??= document.body.appendChild(Object.assign(document.createElement('div'), {id: 'hydra-hint', role: 'tooltip'}));
    /* the element whose hint applies, taking its text over from title / <title> */
    function owner(t) {
        for (let el = t; el && el.nodeType === 1; el = el.parentNode) {
            if (el.hasAttribute('data-tip')) return null;
            const a = el.getAttribute('title');
            if (a !== null) { el.removeAttribute('title'); if (a.trim()) el.dataset.hint = a; else delete el.dataset.hint; }
            const s = el instanceof SVGElement && [...el.children].find(k => k.localName === 'title');
            if (s) { el.dataset.hint = s.textContent; s.remove(); }
            if (el.dataset.hint) return el;
        }
        return null;
    }
    function place() {
        if (!on || !on.isConnected) return hide();
        const t = box(), r = on.getBoundingClientRect();
        t.textContent = on.dataset.hint;
        t.style.left = t.style.top = '0px';
        t.classList.add('on');
        const w = t.offsetWidth, h = t.offsetHeight;
        const below = r.bottom + GAP + h <= innerHeight - EDGE || r.top - GAP - h < EDGE;
        t.dataset.side = below ? 'below' : 'above';
        t.style.left = Math.round(Math.min(Math.max(EDGE, r.left + r.width / 2 - w / 2), innerWidth - w - EDGE)) + 'px';
        t.style.top = Math.round(below ? r.bottom + GAP : r.top - GAP - h) + 'px';
    }
    function hide() { clearTimeout(timer); on = null; tip?.classList.remove('on'); }
    function enter(e) {
        const el = owner(e.target);
        if (el === on) return;
        hide();
        if (!el) return;
        on = el;
        timer = setTimeout(place, e.type === 'focusin' ? 0 : WAIT);
    }
    document.addEventListener('pointerover', e => { if (e.pointerType !== 'touch') enter(e); }, true);
    document.addEventListener('focusin', e => { if (e.target.matches?.(':focus-visible')) enter(e); }, true);
    document.addEventListener('pointerout', e => { if (on && !on.contains(e.relatedTarget)) hide(); }, true);
    document.addEventListener('focusout', hide, true);
    document.addEventListener('pointerdown', hide, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); }, true);
    addEventListener('scroll', hide, true);
    addEventListener('blur', hide);
})();
