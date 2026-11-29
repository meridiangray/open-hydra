/* The portrait box (an entity page's side card with the picture) trails the page a little as it scrolls: it stays behind the scroll
   for a moment and eases into place, a spring, down and back up. Transform only, one requestAnimationFrame loop while it moves;
   will-change is set only during the motion. Reduced motion: the box scrolls with the page. */
(() => {
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else init();
    function init() {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const box = document.querySelector('.entry>.side');
    if (!box) return;
    const MAX = 44, K = 170, C = 19;                      // reach in px, spring stiffness and damping (settles in about 250 ms)
    const seen = new WeakMap();
    for (const el of [document.scrollingElement, document.body, document.querySelector('.page')]) if (el) seen.set(el, el.scrollTop);   // the first scroll counts from here
    let y = 0, v = 0, t0 = 0, run = false;
    const step = t => {
        const dt = Math.min(0.034, (t - t0) / 1000); t0 = t;
        v += (-K * y - C * v) * dt; y += v * dt;
        if (Math.abs(y) < 0.05 && Math.abs(v) < 0.5) {
            y = v = 0; run = false; box.style.transform = ''; box.style.willChange = ''; return;
        }
        box.style.transform = 'translate3d(0,' + y.toFixed(2) + 'px,0)';
        requestAnimationFrame(step);
    };
    document.addEventListener('scroll', ev => {
        const sc = ev.target === document ? document.scrollingElement : ev.target;
        if (!sc || !sc.contains || !sc.contains(box)) return;
        const now = sc.scrollTop, d = now - (seen.has(sc) ? seen.get(sc) : now);
        seen.set(sc, now);
        if (!d) return;
        y = Math.max(-MAX, Math.min(MAX, y + d));         // the box stays where it was on screen, then catches up
        if (!run) { run = true; t0 = performance.now(); box.style.willChange = 'transform'; requestAnimationFrame(step); }
    }, {passive: true, capture: true});
    }
})();
