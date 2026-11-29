/* cardcfg.js — the quiet settings button in the title band of a wiki-style card (the entity infobox; the Documents page's
   Wikipedia card, whose Local face is the infobox). Its popover holds the card's own settings: the flag shape (hydra-flag), and which rows it shows. The rows left off are the reader's, per card kind
   (hydra-card-rows: {infobox: [labels], wpcard: [labels]}). Delegated: cards are drawn again on every pick. */
(function () {
if (window.__cardcfg) return;
window.__cardcfg = 1;
const KEY = 'hydra-card-rows', OFF = 'cc-off', TRACE = 'Trace';
const mk = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; };
const read = () => { try { const v = JSON.parse(hydraPrefs.get(KEY, '{}')); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch (x) { return {}; } };
const write = o => { try { Object.values(o).some(a => a.length) ? hydraPrefs.set(KEY, JSON.stringify(o)) : hydraPrefs.remove(KEY); } catch (x) { /* kept for this page only */ } };
const kindOf = card => card.matches('table.infobox') ? 'infobox' : 'wpcard';
const cardOf = b => b.closest('table.infobox') || b.closest('.wpc-wiki');
const inLabels = card => !!card.closest('.lb-info');

function rowsOf(card) {
    if (card.matches('table.infobox'))
        return [...card.querySelectorAll('tr')].filter(tr => tr.firstElementChild && tr.firstElementChild.tagName === 'TH' && tr.children.length === 2)
            .map(tr => ({label: tr.firstElementChild.textContent.trim(), els: [tr]}));
    return [...card.querySelectorAll('.sc-rows > dt')].map(dt => {
        const els = [dt];
        for (let n = dt.nextElementSibling; n && n.tagName === 'DD'; n = n.nextElementSibling) els.push(n);
        return {label: dt.textContent.trim(), els};
    });
}

function apply() {
    const off = read();
    document.querySelectorAll('table.infobox, .wpc-wiki').forEach(card => {
        if (inLabels(card)) return;
        const hide = new Set(off[kindOf(card)] || []);
        rowsOf(card).forEach(r => r.els.forEach(x => x.classList.toggle(OFF, hide.has(r.label))));
    });
    /* B121: the right rail's Selected card ends on a Trace line; it is one of the infobox's rows to show or hide */
    const hideTrace = (off.infobox || []).includes(TRACE);
    document.querySelectorAll('.vs-sel .sc-group[data-g=Trace]').forEach(x => x.classList.toggle(OFF, hideTrace));
}

let pop = null, owner = null;
const away = ev => { if (pop && !pop.contains(ev.target) && !(owner && owner.contains(ev.target))) close(); };
const esc = ev => { if (ev.key === 'Escape') { const b = owner; close(); if (b) b.focus(); } };
function close() {
    if (!pop) return;
    pop.remove(); pop = null;
    if (owner) owner.setAttribute('aria-expanded', 'false');
    owner = null;
    document.removeEventListener('pointerdown', away, true);
    document.removeEventListener('keydown', esc, true);
}

function seg(options, current, pick) {
    const g = mk('div', 'cc-seg');
    g.setAttribute('role', 'group');
    options.forEach(([v, lab]) => {
        const b = mk('button', '', lab);
        b.type = 'button'; b.dataset.v = v; b.setAttribute('aria-pressed', String(v === current));
        b.addEventListener('click', () => { g.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); pick(v); });
        g.appendChild(b);
    });
    return g;
}
const line = (label, ctl) => { const r = mk('div', 'cc-line'); r.append(mk('span', 'cc-k', label), ctl); return r; };

function open(btn) {
    const card = cardOf(btn);
    if (!card) return;
    close();
    pop = mk('div', 'cc-pop');
    pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', 'Card settings');
    if (card.querySelector('img.flag')) {
        const cur = document.documentElement.getAttribute('data-flag') || 'circle';
        pop.appendChild(line('Flags', seg([['circle', 'Circle'], ['rect', 'Rectangle'], ['square', 'Square'], ['none', 'None']], cur, v => {
            try { hydraPrefs.set('hydra-flag', v); } catch (x) { /* kept for this page only */ }
            document.documentElement.setAttribute('data-flag', v);
            if (window.hydraFlags) hydraFlags();
        })));
    }
    const rows = rowsOf(card), kind = kindOf(card);
    if (kind === 'infobox' && !inLabels(card)) rows.push({label: TRACE, els: []});
    if (rows.length) {
        pop.appendChild(mk('div', 'cc-h', 'Rows'));
        const list = mk('div', 'cc-rows');
        rows.forEach(r => {
            const l = mk('label', 'cc-row'), c = mk('input');
            c.type = 'checkbox'; c.checked = !(read()[kind] || []).includes(r.label);
            c.addEventListener('change', () => {
                const o = read(), set = new Set(o[kind] || []);
                c.checked ? set.delete(r.label) : set.add(r.label);
                o[kind] = [...set];
                write(o); apply();
            });
            l.append(c, mk('span', '', r.label));
            list.appendChild(l);
        });
        pop.appendChild(list);
    }
    document.body.appendChild(pop);
    const r = btn.getBoundingClientRect(), w = pop.offsetWidth;
    pop.style.top = Math.max(8, Math.min(r.bottom + 4, innerHeight - pop.offsetHeight - 8)) + 'px';
    pop.style.left = Math.max(8, Math.min(r.right - w, innerWidth - w - 8)) + 'px';
    owner = btn; btn.setAttribute('aria-expanded', 'true');
    document.addEventListener('pointerdown', away, true);
    document.addEventListener('keydown', esc, true);
    const first = pop.querySelector('button, input');
    if (first) first.focus();
}

document.addEventListener('click', ev => {
    const b = ev.target.closest && ev.target.closest('.cardcfg');
    if (!b) return;
    ev.preventDefault();
    owner === b ? close() : open(b);
});
let queued = 0;
new MutationObserver(() => { if (!queued) queued = requestAnimationFrame(() => { queued = 0; apply(); }); }).observe(document.documentElement, {childList: true, subtree: true});
document.addEventListener('DOMContentLoaded', apply);
apply();
})();
