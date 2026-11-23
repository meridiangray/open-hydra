/* viewurl.js — what the address says (wiki/viewurl.py resolved it): window.HydraView = {focus, bodies, names, depth,
   edges, from, to, within, preset(key, sets, linkTypes)}. A parameter that named nothing is dropped by the server and
   noted here in the console only. `preset` writes the shared filter's stored state (viewside.js) from `c` and `edges`
   before the column reads it, so the address wins over what was kept and becomes what is kept. */
(() => {
let V = {};
try { V = JSON.parse(document.getElementById('view-url').textContent); } catch {}
for (const k of V.ignored || []) console.debug('view url: ignored', k);
const preset = (key, sets, types) => {
    const want = new Set((V.names || []).map(n => n.toLowerCase()));
    const idx = list => (list || []).map((n, i) => want.has(String(n).toLowerCase()) ? i : -1).filter(i => i >= 0);
    const c = idx(sets?.collection), g = idx(sets?.group);
    const off = V.edges && types ? types.filter(t => !V.edges.includes(t)) : null;
    if (!c.length && !g.length && !(off && off.length < types.length)) return;
    let F = {};
    try { F = JSON.parse(sessionStorage.getItem(key) || '{}'); } catch {}
    if (c.length || g.length) { F.c = c; F.g = g; F.p = ''; }
    if (off && off.length < types.length) { F.links = off; F.p = ''; }
    try { sessionStorage.setItem(key, JSON.stringify(F)); } catch {}
};
window.HydraView = {...V, preset};
})();
