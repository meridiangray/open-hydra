/* offsite.js (B77): a link to another site does not navigate on its own. A small popover by the link names the host and asks
   Open or Cancel; only Open sends the person on (a new tab in a browser; the system's own browser in the desktop app, whose shell
   hands an outside http(s) address to it, hydra-desktop shell/main.cpp). Event delegation: links added later are covered. Loopback
   addresses and other schemes (zotero:, calibre:) are not off-site. Esc and a click outside cancel. */
(function () {
if (window.__hydraOffsite) return;
window.__hydraOffsite = true;
const LOCAL = /^(localhost|127\.\d+\.\d+\.\d+|\[?::1\]?)$/;
let pop = null, from = null;
function host(a) {
    let u;
    try { u = new URL(a.getAttribute('href') || '', location.href); } catch (x) { return ''; }
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
    if (!document.getElementById('dc-work') && !a.closest('.infobox, .wpc, .vs-sel')) return '';     /* off the Documents page: the links in a card (B97) */
    if (u.host === location.host || LOCAL.test(u.hostname)) return '';
    return u.hostname.replace(/^www\./, '');
}
function close(back) {
    if (!pop) return;
    pop.remove(); pop = null;
    if (back && from && from.isConnected) from.focus();
    from = null;
}
function ask(a, name) {
    close(false);
    from = a;
    const desktop = document.documentElement.hasAttribute('data-hydra-desktop');
    pop = document.createElement('div');
    pop.className = 'offsite'; pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', 'Leave');
    const t = document.createElement('p');
    t.append('Leave for ');
    const b = document.createElement('b'); b.textContent = name; t.append(b, '?');
    const open = document.createElement('a');
    open.className = 'offsite-open'; open.textContent = 'Open'; open.href = new URL(a.getAttribute('href'), location.href).href;
    if (desktop) open.target = '_self';                       /* the shell blocks the move and hands the address to the system browser */
    else { open.target = '_blank'; open.rel = 'noopener noreferrer'; }
    open.addEventListener('click', () => setTimeout(() => close(false), 0));
    const no = document.createElement('button');
    no.type = 'button'; no.className = 'offsite-no'; no.textContent = 'Cancel';
    no.onclick = () => close(true);
    const row = document.createElement('div'); row.className = 'offsite-row'; row.append(open, no);
    pop.append(t, row);
    document.body.appendChild(pop);
    const r = a.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
    const left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    const top = r.bottom + 8 + h > innerHeight ? Math.max(8, r.top - h - 8) : r.bottom + 8;
    pop.style.left = left + 'px'; pop.style.top = top + 'px';
    open.focus();
}
function hit(ev) {
    if (ev.defaultPrevented || (ev.type === 'auxclick' ? ev.button !== 1 : ev.button !== 0)) return;
    const a = ev.target.closest && ev.target.closest('a[href]');
    if (!a || (pop && pop.contains(a))) return;
    const name = host(a);
    if (!name) return;
    ev.preventDefault();
    ask(a, name);
}
document.addEventListener('click', hit);
document.addEventListener('auxclick', hit);
document.addEventListener('mousedown', ev => { if (pop && !pop.contains(ev.target)) close(false); }, true);
document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || !pop) return;
    ev.preventDefault(); ev.stopPropagation();               /* the page behind never sees this Esc */
    close(true);
}, true);
})();
