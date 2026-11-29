/* motion.js — the wiki's shared GSAP motion (HydraMotion), loaded after the vendored gsap.min.js and before orgchart.js / graph.js.
   One definition of what both charts' switches share: the gsap handle, the reduced-motion switch, the eases and the MOVE time,
   T() (a time, or 0 under reduced motion), the review flags ?slow=<n> (n times slower) and ?hold=<0..1> (the first switch stops
   at that point; the chart reads and clears `hold.at`), and instant(), the stand-in timeline that applies each call as it is made
   when GSAP is absent or motion is reduced. Each chart keeps its own STAG (the delay between cards) and any times of its own. */
window.HydraMotion = (() => {
'use strict';
const G = window.gsap || null;
const REDUCED = !G || matchMedia('(prefers-reduced-motion: reduce)').matches;
const Q = new URLSearchParams(location.search);
if (G && +Q.get('slow') > 1) G.globalTimeline.timeScale(1 / +Q.get('slow'));
const hold = {at: Q.has('hold') ? Math.min(1, Math.max(0, +Q.get('hold'))) : null};
const instant = () => {                                // the timeline's few calls, applied as they are made
    const t = {
        to(x, v) {
            const {duration, ease, onComplete, clearProps, ...set} = v;
            if (x instanceof Element) { for (const [k, val] of Object.entries(set)) x.style[k] = val; if (clearProps) x.style[clearProps] = ''; }
            else Object.assign(x, set);
            onComplete?.();
            return t;
        },
        set: () => t, kill() {}, pause: () => t, progress: () => t, isActive: () => false};
    return t;
};
return {G, REDUCED, EASE: 'power3.inOut', OUT: 'power3.out', MOVE: .42, T: s => REDUCED ? 0 : s, hold, instant};
})();
