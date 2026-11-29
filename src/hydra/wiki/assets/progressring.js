/* progressring.js (B124): one progress ring around a round icon button, for any download-like action. An SVG circle drawn
   around the button, its stroke-dasharray driven by a 0-1 value; null turns it into a quarter-arc that spins (total unknown).
   The look is CSS (.pring in wiki.css, theme variables only; reduced motion turns the spin off).

     const ring = HydraRing.attach(button);   // the button gets position: relative from the CSS
     ring.set(0.4);                           // 0-1 fills the ring; null = indeterminate
     await ring.done();                       // full ring in the done colour, a brief pause (the button's icon becomes a check if
                                              // attach(button, {check: svg}) was given), then the ring goes
     ring.fail();                             // the ring goes at once (the caller shows its own error state)
     ring.clear();
*/
(function () {
if (window.HydraRing) return;
const NS = 'http://www.w3.org/2000/svg', R = 15, C = 2 * Math.PI * R;
function attach(btn, opt) {
    const o = opt || {};
    let svg = btn.querySelector(':scope > .pring');
    if (svg) svg.remove();
    svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'pring'); svg.setAttribute('viewBox', '0 0 34 34'); svg.setAttribute('aria-hidden', 'true');
    const track = document.createElementNS(NS, 'circle'), arc = document.createElementNS(NS, 'circle');
    for (const c of [track, arc]) { c.setAttribute('cx', 17); c.setAttribute('cy', 17); c.setAttribute('r', R); c.setAttribute('fill', 'none'); }
    track.setAttribute('class', 'pring-track'); arc.setAttribute('class', 'pring-arc');
    arc.setAttribute('stroke-dasharray', `0 ${C}`);
    svg.append(track, arc);
    btn.append(svg);
    const api = {
        set(v) {
            svg.dataset.s = 'run';
            if (v == null || !isFinite(v)) { svg.dataset.spin = '1'; arc.setAttribute('stroke-dasharray', `${C / 4} ${C}`); return; }
            delete svg.dataset.spin;
            const f = Math.max(0, Math.min(1, v));
            arc.setAttribute('stroke-dasharray', `${f * C} ${C}`);
        },
        done(ms) {
            delete svg.dataset.spin;
            svg.dataset.s = 'done';
            arc.setAttribute('stroke-dasharray', `${C} ${C}`);
            const old = btn.querySelector(':scope > svg:not(.pring)');
            let chk = null;
            if (o.check && old) { chk = document.createElement('span'); chk.className = 'pring-check'; chk.innerHTML = o.check; old.style.display = 'none'; old.after(chk); }
            return new Promise(res => setTimeout(() => { if (chk) { chk.remove(); old.style.display = ''; } api.clear(); res(); }, ms == null ? 700 : ms));
        },
        fail() { api.clear(); },
        clear() { svg.remove(); },
    };
    return api;
}
window.HydraRing = {attach};
})();
