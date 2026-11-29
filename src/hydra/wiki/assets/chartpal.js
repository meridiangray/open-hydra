/* chartpal.js — the chart palette picker in the top corner of a chart's panel, on the toolbar's line (Radial, Graph, Timeline, Org Chart).
   The reader's palette (pref hydra-chart-palette, else the archive's wiki.yaml chart_palette, kept in data-default) is set on
   <html> as data-chart-palette before a chart draws: the theme's CSS (look/themes.py) then gives --cat-1..8 their steps,
   and every mark that reads `var(--cat-N)` follows at once. Field, the default, sets no attribute, so a theme file's own
   steps stay in force. HydraPalette.slot(i) is the colour of the i-th item in a fixed order: past the eighth it is the
   neutral one (never cycled). The menu's text wears the theme's ink; only the swatches wear palette colours. */
(() => {
const KEY = 'hydra-chart-palette', root = document.documentElement, host = document.getElementById('chartpal');
const names = host ? JSON.parse(host.dataset.palettes || '{}') : {};
const base = host?.dataset.default || 'field';
const read = () => { try { return window.hydraPrefs.get(KEY, '') || ''; } catch { return ''; } };
const current = () => (read() in names ? read() : base);
const apply = k => { if (k === 'field') root.removeAttribute('data-chart-palette'); else root.setAttribute('data-chart-palette', k); };
apply(current());
window.HydraPalette = {slot: i => (i >= 0 && i < 8 ? `var(--cat-${i + 1})` : 'var(--muted)')};
if (!host) return;

const el = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) x.setAttribute(k, v);
    x.append(...kids);
    return x;
};
const strip = k => {
    const s = el('span', {class: 'cp-strip', 'aria-hidden': 'true'});
    if (k) s.dataset.chartPalette = k;
    for (let i = 1; i <= 8; i++) s.append(el('i', {style: `background:var(--cat-${i})`}));
    return s;
};
const btn = el('button', {type: 'button', class: 'cp-btn', 'aria-haspopup': 'true', 'aria-expanded': 'false', title: 'Chart palette'});
const menu = el('div', {class: 'cp-menu', role: 'menu', 'aria-label': 'Chart palette', hidden: ''});
host.append(btn, menu);

function paint() {
    const k = current();
    btn.replaceChildren(el('span', {class: 'cp-name'}, names[k] || k), strip(null));
    for (const m of menu.children) m.setAttribute('aria-checked', String(m.dataset.k === k));
}
for (const k of Object.keys(names)) {
    const item = el('button', {type: 'button', role: 'menuitemradio', class: 'cp-item'}, el('span', {class: 'cp-name'}, names[k]), strip(k));
    item.dataset.k = k;
    item.onclick = () => { window.hydraPrefs.set(KEY, k); apply(k); paint(); shut(); btn.focus(); };
    menu.append(item);
}
function shut() { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
btn.onclick = () => {
    const open = menu.hidden;
    menu.hidden = !open;
    btn.setAttribute('aria-expanded', String(open));
    if (open) menu.querySelector('[aria-checked=true]')?.focus();
};
addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { e.stopPropagation(); shut(); btn.focus(); } }, true);
addEventListener('click', e => { if (!host.contains(e.target)) shut(); });
paint();

/* The picker sits in the chart panel's corner opposite the toolbar (the toolbar is top left, or top right when the rail
   stands at the left): the panel is not the whole frame, so the offset from the frame's edge is measured. */
const wrap = host.closest('.vwrap');
let stage = null;
function place() {
    if (!wrap || !stage) return;
    const w = wrap.getBoundingClientRect(), s = stage.getBoundingClientRect(), gap = 9;
    if (wrap.classList.contains('vs-left')) { host.style.right = 'auto'; host.style.left = `${s.left - w.left + gap}px`; }
    else { host.style.left = 'auto'; host.style.right = `${w.right - s.right + gap}px`; }
}
const start = () => {     /* this script runs before the stage is parsed */
    stage = wrap?.querySelector('.vstage, .radial-stage, .org-stage, .tl-stage');
    if (!stage) return;
    const ro = new ResizeObserver(place);
    ro.observe(wrap); ro.observe(stage);
    place();
};
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
