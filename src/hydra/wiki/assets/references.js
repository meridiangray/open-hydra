/* references.js — the three toggles of an entry's References (Notes, Direct, Indirect). Several can be on; the
   choice is kept per reader. A footnote mark whose target is in a hidden group turns that group on.
   hydraRefs() binds the list now on the page: it runs once on load, and the Documents page runs it again when it draws
   an entity's Local view into the page. */
(() => {
const KEY = 'hydra-refs';
let list = null, seg = null, have = [], on = [];
function apply() {
    list.dataset.on = on.join(' ');
    for (const li of list.children) li.hidden = !li.dataset.g.split(' ').some(g => on.includes(g));
    if (seg) for (const b of seg.children) b.setAttribute('aria-pressed', String(on.includes(b.dataset.g)));
}
function toggle(g, to) {
    on = to === undefined ? (on.includes(g) ? on.filter(x => x !== g) : [...on, g]) : to ? [...new Set([...on, g])] : on.filter(x => x !== g);
    try { hydraPrefs.set(KEY, on.join(',')); } catch (e) {}
    apply();
}
function reveal(id) {
    const li = id && document.getElementById(id);
    if (!li || !list || !list.contains(li) || !li.hidden) return false;
    toggle(li.dataset.g.split(' ')[0], true);
    return true;
}
document.addEventListener('click', e => {
    const a = e.target.closest && e.target.closest('a[href^="#cite-"]');
    if (a) reveal(a.getAttribute('href').slice(1));
}, true);
function init() {
    list = document.querySelector('ol.refs[data-have]');
    if (!list) return;
    have = list.dataset.have.split(' ');
    seg = list.previousElementSibling && list.previousElementSibling.classList.contains('refs-seg') ? list.previousElementSibling : null;
    on = list.dataset.on.split(' ');
    try {
        const saved = (hydraPrefs.get(KEY) || '').split(',').filter(g => have.includes(g));
        if (saved.length) on = saved;
    } catch (e) {}
    if (seg) seg.addEventListener('click', e => { const b = e.target.closest('button[data-g]'); if (b) toggle(b.dataset.g); });
    apply();
    reveal(decodeURIComponent(location.hash.slice(1)));
}
window.hydraRefs = init;
init();
})();
