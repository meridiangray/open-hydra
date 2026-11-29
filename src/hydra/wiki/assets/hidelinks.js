/* hidelinks.js (B98): Settings > Content > Hyperlinks. With html[data-links=hide] every link that leaves the wiki is plain text:
   its href is set aside (data-href), so it is no anchor to click, focus or follow, and a click on it goes nowhere. It runs ahead of
   offsite.js, so a hidden link never reaches the off-site question. Links added later are covered, and Show puts the hrefs back.
   Internal links, and the zotero: / calibre: style schemes, are left alone. */
(function () {
if (window.__hydraHideLinks) return;
window.__hydraHideLinks = true;
const root = document.documentElement;
const LOCAL = /^(localhost|127\.\d+\.\d+\.\d+|\[?::1\]?)$/;
const hidden = () => root.getAttribute('data-links') === 'hide';
function leaves(a) {
    let u;
    try { u = new URL(a.getAttribute('href') || '', location.href); } catch (x) { return false; }
    return (u.protocol === 'http:' || u.protocol === 'https:') && u.host !== location.host && !LOCAL.test(u.hostname);
}
function strip(a) {
    if (a.hasAttribute('href') && leaves(a)) { a.setAttribute('data-href', a.getAttribute('href')); a.removeAttribute('href'); a.setAttribute('data-nolink', ''); }
}
function sweep(node) {
    if (node.nodeType !== 1) return;
    if (node.matches('a[href]')) strip(node);
    node.querySelectorAll('a[href]').forEach(strip);
}
function restore() {
    document.querySelectorAll('a[data-nolink]').forEach(a => { a.setAttribute('href', a.getAttribute('data-href')); a.removeAttribute('data-href'); a.removeAttribute('data-nolink'); });
}
function apply() { if (hidden()) sweep(document.documentElement); else restore(); }
new MutationObserver(rows => {
    if (!hidden()) return;
    rows.forEach(r => r.addedNodes.forEach(sweep));
}).observe(document, {childList: true, subtree: true});
new MutationObserver(apply).observe(root, {attributes: true, attributeFilter: ['data-links']});
document.addEventListener('click', ev => {                   /* capture: before offsite.js's own listener */
    const a = hidden() && ev.target.closest && ev.target.closest('a[data-nolink]');
    if (a) { ev.preventDefault(); ev.stopImmediatePropagation(); }
}, true);
document.addEventListener('auxclick', ev => {
    const a = hidden() && ev.target.closest && ev.target.closest('a[data-nolink]');
    if (a) { ev.preventDefault(); ev.stopImmediatePropagation(); }
}, true);
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', apply); else apply();
})();
