/* graphmode.js — the Radial | Directed toggle at the head of both the Radial and the Graph page. The mode last used is
   kept per browser; /graph?open=1 (the sidebar and every Graph shortcut) opens that mode, centred on ?focus=. */
(() => {
const KEY = 'hydra-graph-mode', box = document.getElementById('graph-mode');
if (!box) return;
const cur = box.dataset.mode;
const get = () => { try { return hydraPrefs.get(KEY); } catch { return null; } };
const q = new URLSearchParams(location.search);
const remembered = get();
try { hydraPrefs.set(KEY, cur); } catch {}
const data = document.getElementById('graph-data');
const centre = () => {
    if (window.HydraPicked) return window.HydraPicked;
    if (cur === 'radial') return decodeURIComponent(location.hash.slice(1));
    try { return JSON.parse(data.textContent).focus || ''; } catch { return ''; }
};
/* the collection, link types and years go with it; the centre goes as #body (Radial) or ?focus= (Directed) */
const carry = (to, b) => {
    const o = new URLSearchParams();
    for (const k of ['c', 'edges', 'from', 'to', 'within']) if (q.get(k)) o.set(k, q.get(k));
    if (b && q.get('depth')) o.set('depth', q.get('depth'));
    if (to === 'directed' && b) o.set('focus', b);
    const s = o.toString().replace(/%2C/g, ',');
    return (to === 'radial' ? '/radial' : '/graph') + (s ? '?' + s : '') + (to === 'radial' && b ? '#' + b : '');
};
if (q.has('open') && cur === 'directed') {
    const f = q.get('focus') || '';
    q.delete('open');
    if (remembered === 'radial') { try { hydraPrefs.set(KEY, 'radial'); } catch {} location.replace(carry('radial', f)); }
    else history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '') + location.hash);
}
for (const b of box.querySelectorAll('button')) b.onclick = () => { if (b.dataset.m !== cur) location.href = carry(b.dataset.m, centre()); };
})();
