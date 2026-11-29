/* geonew.js — the card of the Tools tab's New section (geotools.js): a new place entry of an archetype (archetypes.yaml `geometry:`), from a shape drawn on the
   map. Name, the entry it is for (the one in hand, or a new one of the archetype's schema), the shape, the preview of what Save writes, Save. The
   server is POST /geo/draw (geopost.py -> hydra/geo/draw.py): without `confirm` it previews, with it it writes. Same call as the card of geopick.js:
   `HydraNew.card({arch, icons, entity, post, repaint, draft, close, saved, pane})` -> {html, click, input, place, reset, dispose, placed, arch};
   geotools.js owns the pointer work and hands the card each shape drawn: place({geom}) -- one part, or another part of a Multi* where the archetype takes several. */
(() => {
    const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
    const U = () => window.HydraTools.u;
    const NONE = '<span class="gt-none">—</span>';
    const SHAPE = {point: 'Point', line: 'LineString', area: 'Polygon'};

    function card(o) {
        const arch = o.arch, C = {ent: o.entity || null, name: '', parts: [], prev: null, err: '', busy: false};
        let seq = 0, timer = null, dead = false;
        const ic = (n, cls = 'ico') => `<span class="${cls}" aria-hidden="true">${o.icons[n] || ''}</span>`;
        const geometry = () => !C.parts.length ? null : C.parts.length === 1 ? C.parts[0] : {type: 'Multi' + C.parts[0].type, coordinates: C.parts.map(g => g.coordinates)};
        const ready = () => !!C.parts.length && (C.ent || C.name.trim());
        const request = confirm => ({archetype: arch.id, geometry: geometry(), ...(C.name.trim() ? {name: C.name.trim()} : {}),
                                     ...(C.ent ? {entity: C.ent.b} : {new: {name: C.name.trim(), schema: arch.schema}}), ...(confirm ? {confirm: true} : {})});

        function refresh(wait = 220) {
            clearTimeout(timer);
            const me = ++seq;
            C.prev = null; C.err = ''; paintPrev();
            if (!ready()) return;
            timer = setTimeout(async () => {
                try { const r = await o.post('/geo/draw', request(false)); if (me === seq) { C.prev = r; C.err = ''; } }
                catch (e) { if (me === seq) { C.prev = null; C.err = e.message; } }
                if (me === seq && !dead) paintPrev();
            }, wait);
        }
        const draft = () => C.parts.map(g => ({type: 'Feature', geometry: g, properties: {label: C.name.trim() || C.ent?.t || arch.label}}));
        function place(x) {
            C.parts = arch.multi && x.geom.type === SHAPE[arch.kind] ? [...C.parts, x.geom] : [x.geom];
            paint(); o.draft(draft()); refresh(0);
        }
        function reset() { ++seq; C.parts = []; C.prev = null; C.err = ''; paint(); o.draft([]); }

        function shapeH() {
            const u = U(), g = C.parts;
            if (!g.length) return NONE;
            if (arch.kind === 'point') return `<div class="gt-place"><b>${g.length > 1 ? `${g.length} points` : u.ll(g[0].coordinates)}</b></div>`;
            if (arch.kind === 'line') return `<div class="gt-place"><b>${u.km(g.reduce((s, x) => s + u.lineKm(x.coordinates), 0))}</b></div>`;
            return `<div class="gt-place"><b>${u.km2(g.reduce((s, x) => s + u.ringArea(x.coordinates[0]), 0))}</b></div>`;
        }
        function prevH() {
            const rows = C.prev ? [...C.prev.lines.map(t => `<li><span class="op">+</span><span>${esc(t)}</span></li>`), ...C.prev.warnings.map(t => `<li class="warn"><span class="op">!</span><span>${esc(t)}</span></li>`)].join('') : '';
            return `<div class="pk-end"><div class="gt-sec"><h4>Preview</h4>${rows ? `<ul class="gt-prev">${rows}</ul>` : NONE}${C.err && ready() ? `<p class="pk-err">${esc(C.err)}</p>` : ''}</div>
                <div class="gt-foot"><button class="gt-btn" type="button" data-pk="cancel">Cancel</button>
                <button class="gt-btn save" type="button" data-pk="save" ${C.prev && !C.busy ? '' : 'disabled'}>${ic('check')}Save</button></div></div>`;
        }
        function html() {
            const who = C.ent ? `<button type="button" class="gt-chip gt-who" data-pk="clear-ent" title="Change">${esc(C.ent.t)}${ic('close', 'ico mini')}</button>`
                : `<span class="gt-place"><b>${esc(arch.schema)}</b></span>`;
            return `<div class="gt-h" title="New · ${esc(arch.label)}">${ic('n:' + arch.id)}<span class="grow">${esc(arch.label)}</span>
                <button class="gt-x" type="button" data-pk="cancel" title="Close (Esc)" aria-label="Close">${ic('close')}</button></div>
              <dl class="gt-f">
                <dt>Name</dt><dd><input class="gt-in" data-pk="name" aria-label="Name" value="${esc(C.name)}" autocomplete="off"></dd>
                <dt>Entity</dt><dd>${who}</dd>
                <dt>Shape</dt><dd>${shapeH()}</dd>
              </dl>${prevH()}`;
        }
        const root = () => o.pane().querySelector('.gt-panel');
        const paint = () => { if (!dead) o.repaint(); };
        function paintPrev() { const el = root()?.querySelector('.pk-end'); if (el) el.outerHTML = prevH(); }

        async function click(el) {
            const [verb] = (el.dataset.pk || '').split('-');
            if (verb === 'cancel') return o.close();
            if (verb === 'clear') { C.ent = null; paint(); refresh(0); return; }
            if (verb === 'save') {
                C.busy = true; paintPrev();
                try { const r = await o.post('/geo/draw', request(true)); o.saved(r.body || C.ent?.b || ''); }
                catch (e) { C.busy = false; C.err = e.message; paintPrev(); }
            }
        }
        function input(el) {
            if (el.dataset.pk !== 'name') return;
            C.name = el.value;
            refresh();
        }
        return {html, click, change: () => {}, input, place, reset, arch, draft, dispose: () => { dead = true; clearTimeout(timer); },
                get placed() { return C.parts.length > 0; }, get role() { return arch.aspect; }, get kind() { return 'n:' + arch.id; }};
    }
    window.HydraNew = {card};
})();
