/* geodraw.js — drawing on the Atlas (wiki/geomap.py, geo/draw.py): "+ Feature" draws a new shape for an archetype
   (Airfield, Embassy or consulate, Pipeline...) or a plain point, line or area, names it, links it to an entry (one that
   exists, or a new one of the archetype's schema), previews what would be written, and saves a Feature and a GeoLink.
   "Edit shape" on a selected entry moves the vertices of a Feature that was drawn or imported as GeoJSON; saving writes
   the new geometry and keeps the old one in history. Shapes are terra-draw's (MIT), on the Atlas's own MapLibre map;
   its colours come from the theme and the archetype, and are laid again when the light/dark switch restyles the map.
   Loaded by geomap.js when one of them is pressed.

   `opts.embed = {panel, onchange}` (the Labelling page's pop-up, assets/labelling.js): the same picker (the archetypes and the
   plain point, line and area) is laid into `panel` and the shape is drawn on the map the caller gives; nothing is written here:
   `onchange({geometry, arch, kind, role})` hands the shape to the caller, who stages it. The returned handle then has
   `pick(arch, kind)` and `clear()`. */
import {TerraDraw, TerraDrawPointMode, TerraDrawLineStringMode, TerraDrawPolygonMode, TerraDrawSelectMode} from 'terra-draw';

const MODE = {point: 'point', line: 'linestring', area: 'polygon'};
const SHAPE = {point: 'Point', line: 'LineString', area: 'Polygon'};
const KIND = {Point: 'point', MultiPoint: 'point', LineString: 'line', MultiLineString: 'line', Polygon: 'area', MultiPolygon: 'area'};
const KIND_LABEL = {point: 'Point', line: 'Line', area: 'Area'};

const hex = c => {                                   /* terra-draw takes #rrggbb: any CSS colour, normalised by the browser */
    const x = document.createElement('canvas').getContext('2d');
    x.fillStyle = '#000000';
    x.fillStyle = c;
    return x.fillStyle;
};

function styles(ctx, own) {
    const C = ctx.colours(), ink = hex(own || C.ink), acc = hex(C.accent), bg = hex(C.bg);
    return {
        point: {pointColor: ink, pointWidth: 7, pointOutlineColor: bg, pointOutlineWidth: 2},
        linestring: {lineStringColor: ink, lineStringWidth: 3, closingPointColor: ink, closingPointWidth: 5,
                     closingPointOutlineColor: bg, closingPointOutlineWidth: 2},
        polygon: {fillColor: ink, fillOpacity: 0.2, outlineColor: ink, outlineWidth: 2.5, closingPointColor: ink,
                  closingPointWidth: 5, closingPointOutlineColor: bg, closingPointOutlineWidth: 2},
        select: {selectedPolygonColor: acc, selectedPolygonFillOpacity: 0.16, selectedPolygonOutlineColor: acc, selectedPolygonOutlineWidth: 3,
                 selectedLineStringColor: acc, selectedLineStringWidth: 4, selectedPointColor: acc, selectedPointWidth: 8,
                 selectedPointOutlineColor: bg, selectedPointOutlineWidth: 2, selectionPointColor: bg, selectionPointWidth: 5,
                 selectionPointOutlineColor: acc, selectionPointOutlineWidth: 2, midPointColor: acc, midPointWidth: 4,
                 midPointOutlineColor: bg, midPointOutlineWidth: 1},
    };
}

/* the shapes terra-draw holds, apart from the handles it draws on a selected one */
const shapesOf = td => td.getSnapshot().filter(f => ['point', 'linestring', 'polygon'].includes(f.properties.mode)
    && !f.properties.selectionPoint && !f.properties.midPoint);

/* several parts of one kind are one Multi*; one part is itself */
function join(parts) {
    const t = parts[0].type;
    if (parts.length === 1) return parts[0];
    return {type: 'Multi' + t, coordinates: parts.map(p => p.coordinates)};
}
const split = g => g.type.startsWith('Multi') ? g.coordinates.map(c => ({type: g.type.slice(5), coordinates: c})) : [g];
const round = c => JSON.stringify(c, (_, v) => typeof v === 'number' ? Math.round(v * 1e7) / 1e7 : v);   /* terra-draw keeps more decimals */
const uuid = () => crypto.randomUUID();
const COPY = 'copy';                                  /* Move of a place that is not the entry's own shape: the copy being moved */

export async function open(ctx, opts = {}) {
    const {map, D, side} = ctx, mk = side.mk, enc = encodeURIComponent;
    const adapter = (await import(D.vendor + '/terra-draw-maplibre-gl-adapter.mjs')).TerraDrawMapLibreGLAdapter;
    const stage = document.getElementById('geomap-stage');
    const embed = opts.embed || null;
    const S = {step: opts.edit ? 'edit' : 'kind', arch: null, kind: null, multi: false, role: '', name: '',
               link: opts.add && D.entities[opts.add] ? {b: opts.add, t: D.entities[opts.add].t} : null, q: '', found: [],
               prev: null, err: null, busy: false, ids: new Map()};
    let td = null, mode = null, panel = null, typing, seq = 0, closed = false;

    /* ---- the terra-draw instance, laid on the map; again after a restyle (the style's layers are gone) ---- */
    function start(keep) {
        try { td?.stop(); } catch {}                         /* after a restyle its layers are already gone */
        const st = styles(ctx, S.arch?.colour);
        td = new TerraDraw({
            adapter: new adapter({map, minPixelDragDistance: 8, minPixelDragDistanceDrawing: 8}),
            modes: [new TerraDrawPointMode({styles: st.point}), new TerraDrawLineStringMode({styles: st.linestring}),
                    new TerraDrawPolygonMode({styles: st.polygon}),
                    new TerraDrawSelectMode({styles: st.select, flags: opts.move ? {          /* Move: the whole shape drags */
                        point: {feature: {draggable: true}},
                        linestring: {feature: {draggable: true}},
                        polygon: {feature: {draggable: true}}} : {
                        point: {feature: {draggable: true}},
                        linestring: {feature: {draggable: false, coordinates: {midpoints: true, draggable: true, deletable: true}}},
                        polygon: {feature: {draggable: false, coordinates: {midpoints: true, draggable: true, deletable: true}}}}})],
        });
        td.start();
        if (keep?.length) td.addFeatures(keep);
        remember();
        td.on('finish', () => { if (S.step === 'draw' && !S.multi) setMode('select'); S.prev = null; render(); });
        td.on('change', (ids, type) => { if (opts.move && type === 'update') together(ids); remember(); if (panel) render(); });
        if (mode) td.setMode(mode);
    }
    /* Move: the parts of a Multi* shape go together, so a dragged part carries the others by the same step */
    let last = new Map(), syncing = false;
    const remember = () => { last = new Map(shapesOf(td).map(f => [f.id, f.geometry])); };
    const shift = (c, dx, dy) => typeof c[0] === 'number' ? [c[0] + dx, c[1] + dy] : c.map(x => shift(x, dx, dy));
    const first = c => typeof c[0] === 'number' ? c : first(c[0]);
    function together(ids) {
        if (syncing) return;
        const now = new Map(shapesOf(td).map(f => [f.id, f]));
        const moved = ids.find(id => last.has(id) && now.has(id) && round(now.get(id).geometry.coordinates) !== round(last.get(id).coordinates));
        if (!moved) return;
        const a = first(last.get(moved).coordinates), b = first(now.get(moved).geometry.coordinates), key = now.get(moved).properties.f;
        syncing = true;
        try {
            for (const [id, f] of now)
                if (id !== moved && f.properties.f === key)
                    td.updateFeatureGeometry(id, {...f.geometry, coordinates: shift(f.geometry.coordinates, b[0] - a[0], b[1] - a[1])});
        } finally { syncing = false; }
    }
    function setMode(m) {
        mode = m;
        td.setMode(m);
    }
    const restyle = () => setTimeout(() => {                 /* after the Atlas has laid its own layers again */
        if (closed || !td) return;
        const keep = td.getSnapshot().filter(f => ['point', 'linestring', 'polygon'].includes(f.properties.mode));
        const was = mode;
        start(keep.map(f => ({...f, properties: {...f.properties}})));
        if (was) td.setMode(was);
        if (opts.edit) ctx.hide(S.hidden, opts.copy ? opts.edit : null);
    }, 0);
    map.on('style.load', restyle);

    /* ---- the shape drawn, as GeoJSON ---- */
    const drawn = () => {
        const fs = shapesOf(td).filter(f => f.geometry.type === SHAPE[S.kind]);
        return fs.length ? join(fs.map(f => f.geometry)) : null;
    };

    function close(reload) {
        if (closed) return;
        closed = true;
        map.off('style.load', restyle);
        try { td?.stop(); } catch {}
        panel?.remove();
        ctx.done();
        if (reload) location.reload();
    }

    /* ---- the panel ---- */
    panel = mk('section', {class: 'gpick gdraw' + (embed ? ' gd-embed' : '')});
    if (embed) embed.panel.append(panel);
    else if (window.HydraAct) window.HydraAct.dock(panel);         /* beside the action button, at the bottom left */
    else stage.append(panel);
    const head = (title, icon) => mk('div', {class: 'gp-head'}, icon ? side.icon(icon) : null, mk('b', {}, title), mk('span', {class: 'grow'}),
        Object.assign(mk('button', {type: 'button', class: 'sc-act', 'aria-label': 'Close', title: 'Close'}, side.icon('x')), {onclick: () => close(false)}));
    const btn = (label, cls, onclick, disabled) => Object.assign(mk('button', {type: 'button', class: cls || '', disabled: disabled ? '' : null}, label), {onclick});
    const roleLabel = r => D.roles[r] || r;

    function chooseKind() {
        const K = D.draw;
        const row = (a, kind) => mk('li', {class: 'gp-row'}, Object.assign(
            mk('button', {type: 'button', class: 'gp-pick', 'aria-pressed': embed && S.step === 'draw' && (S.arch?.id || '') === a.id && S.kind === kind ? 'true' : null},
               a.icon ? side.icon(a.icon) : side.icon({point: 'map-pin', line: 'network', area: 'map'}[kind]),
               mk('span', {class: 'gp-n'}, a.label), mk('small', {}, a.id ? KIND_LABEL[kind] + (a.multi ? 's' : '') : '')),
            {onclick: () => begin(a.id ? a : null, kind)}));
        return [embed ? null : head('Feature'), mk('h5', {class: 'gp-label'}, 'Archetype'),
                mk('ul', {class: 'gp-list'}, ...K.archetypes.map(a => row(a, a.kind))),
                mk('h5', {class: 'gp-label'}, 'Plain'),
                mk('ul', {class: 'gp-list'}, ...K.plain.map(p => row(p, p.kind)))];
    }
    function begin(arch, kind) {
        S.arch = arch;
        S.kind = kind;
        S.multi = arch ? arch.multi : !(embed && kind === 'point');      /* a plain point in the pop-up is one point */
        S.role = arch?.aspect || (kind === 'line' ? 'route' : 'location');      /* a plain shape: where it is, or a route */
        S.step = 'draw';
        start();
        setMode(MODE[kind]);
        render();
    }
    function drawing() {
        const g = drawn(), a = S.arch;
        const label = a ? a.label : KIND_LABEL[S.kind];
        return [head(label, a?.icon),
                mk('div', {class: 'gp-foot'},
                   btn('Clear', '', () => { td.clear(); mode = MODE[S.kind]; td.setMode(mode); render(); }, !g),
                   btn('Next', 'gp-save', () => { S.step = 'name'; setMode('select'); render(); }, !g))];
    }

    async function find() {
        const mine = ++seq, q = S.q.trim();
        if (!q) { S.found = []; return render(true); }
        try {
            const r = await ctx.J('/geo/entries?q=' + enc(q));
            if (mine === seq) { S.found = r; render(true); }
        } catch (e) { S.err = e.message; render(true); }
    }
    function naming() {
        const a = S.arch, roles = Object.entries(D.roles).filter(([r]) => r !== 'label').sort((x, y) => x[1].localeCompare(y[1]));
        const input = Object.assign(mk('input', {type: 'text', class: 'gp-q gd-name', placeholder: 'Name', 'aria-label': 'Name', value: S.name}),
                                    {oninput: ev => { S.name = ev.target.value; S.prev = null; render(true); }});
        const aspect = mk('select', {class: 'gd-aspect', 'aria-label': 'Aspect'}, ...roles.map(([r, l]) => mk('option', {value: r, ...(r === S.role ? {selected: ''} : {})}, l)));
        aspect.onchange = () => { S.role = aspect.value; S.prev = null; };
        const search = Object.assign(mk('input', {type: 'search', class: 'gp-q', placeholder: 'Link to an entity…', 'aria-label': 'Find an entity', value: S.q}),
                                     {oninput: ev => { S.q = ev.target.value; clearTimeout(typing); typing = setTimeout(find, 180); }});
        const chosen = S.link ? mk('div', {class: 'gd-link'}, side.icon(S.link.new ? 'circle-dashed' : 'link'),
            mk('span', {class: 'gp-n'}, S.link.new ? `New ${S.link.schema}` : S.link.t),
            Object.assign(mk('button', {type: 'button', class: 'sc-act', 'aria-label': 'Unlink', title: 'Unlink'}, side.icon('x')), {onclick: () => { S.link = null; S.prev = null; render(); }})) : null;
        const pickEntry = r => { S.link = {b: r.b, t: r.t}; S.prev = null; S.q = ''; S.found = []; render(); };
        const rows = S.link ? [] : [
            ...(S.name.trim() ? [mk('li', {class: 'gp-row gp-self'}, Object.assign(mk('button', {type: 'button', class: 'gp-pick'},
                mk('span', {class: 'gp-n'}, `New: ${S.name.trim()}`), mk('small', {}, (a?.schema || (S.kind === 'line' ? 'Asset' : 'RealEstate')))),
                {onclick: () => { S.link = {new: true, schema: a?.schema || (S.kind === 'line' ? 'Asset' : 'RealEstate')}; S.prev = null; render(); }}))] : []),
            ...S.found.map(r => mk('li', {class: 'gp-row'}, Object.assign(mk('button', {type: 'button', class: 'gp-pick'},
                mk('span', {class: 'gp-n'}, r.t), mk('small', {}, r.k)), {onclick: () => pickEntry(r)})))];
        const ready = S.link && S.role && (S.link.new ? S.name.trim() : true);
        return [head(a ? a.label : KIND_LABEL[S.kind], a?.icon), input, aspect, chosen || search, rows.length ? mk('ul', {class: 'gp-list'}, ...rows) : null,
                S.err ? mk('p', {class: 'gp-err'}, S.err) : null,
                mk('div', {class: 'gp-foot'}, btn('Preview', 'gp-save', preview, !ready || S.busy),
                   btn('Back', 'gp-back', () => { S.step = 'draw'; setMode(S.multi ? MODE[S.kind] : 'select'); S.err = null; render(); }))];
    }
    const body = confirm => {
        const b = {geometry: drawn(), name: S.name.trim() || undefined, aspect: S.role || undefined, confirm};
        if (S.arch) b.archetype = S.arch.id; else b.kind = S.kind;
        if (S.link.new) b.new = {name: S.name.trim(), schema: S.link.schema}; else b.entity = S.link.b;
        return b;
    };
    function preview() {
        S.busy = true;
        S.err = null;
        ctx.post('/geo/draw', body(false)).then(p => { S.prev = p; S.step = 'preview'; }).catch(e => { S.err = e.message; }).finally(() => { S.busy = false; render(); });
    }
    function save() {
        S.busy = true;
        S.err = null;
        render();
        ctx.post('/geo/draw', body(true)).then(p => {
            if (S.link.b) history.replaceState(null, '', '#' + S.link.b);
            close(true);
        }).catch(e => { S.busy = false; S.err = e.message; render(); });
    }
    function previewing() {
        const p = S.prev, a = S.arch;
        return [head(a ? a.label : KIND_LABEL[S.kind], a?.icon),
                mk('ul', {class: 'gp-lines'}, ...p.lines.map(t => mk('li', {}, t)), ...p.warnings.map(t => mk('li', {class: 'warn'}, t))),
                S.err ? mk('p', {class: 'gp-err'}, S.err) : null,
                mk('div', {class: 'gp-foot'}, btn('Save', 'gp-save', save, S.busy), btn('Back', 'gp-back', () => { S.step = 'name'; S.err = null; render(); }))];
    }

    /* ---- editing the vertices of what is drawn already ---- */
    const feats = () => opts.copy ? [{properties: {f: COPY}, geometry: join(opts.copy.geoms.map(g => split(g)).flat().filter(g => g.type === split(opts.copy.geoms[0])[0].type))}]
        : ctx.D.features.features.filter(f => f.properties.e === opts.edit && f.properties.f && f.properties.mv === 'own');
    function edits() {
        const by = {};
        for (const f of shapesOf(td)) (by[f.properties.f] ??= []).push(f.geometry);
        return Object.entries(by).map(([fb, parts]) => [fb, join(parts)])
            .filter(([fb, g]) => round(g.coordinates) !== round(S.orig[fb]));
    }
    function editing() {
        const changed = edits().length;
        return [head(ctx.D.entities[opts.edit]?.t || 'Shape', opts.move ? 'move' : 'target'),
                mk('div', {class: 'gp-foot'}, btn('Preview', 'gp-save', previewEdit, !changed || S.busy),
                   btn('Cancel', 'gp-back', () => close(false)))];
    }
    const copyBody = confirm => {                            /* the entry's own point or shape at the new spot, in the same role */
        const g = edits()[0][1], c = opts.copy;
        return {entity: opts.edit, kind: KIND[g.type], geometry: g, aspect: c.role, move: true, from: c.loc, replace: c.rec || undefined, confirm};
    };
    function previewEdit() {
        S.busy = true;
        S.err = null;
        (opts.copy ? ctx.post('/geo/draw', copyBody(false)).then(p => ({copy: p})) : Promise.all(edits().map(([fb, g]) => ctx.post('/geo/redraw', {feature: fb, geometry: g}))).then(ps => ({ps})))
            .then(p => { S.prev = p; S.step = 'editpreview'; }).catch(e => { S.err = e.message; }).finally(() => { S.busy = false; render(); });
    }
    const sizeOf = x => `${x.points} point${x.points === 1 ? '' : 's'}` + (x.area_text ? `, ${x.area_text}` : '');
    const centre = c => { let x = 0, y = 0, n = 0; const w = a => typeof a[0] === 'number' ? (x += a[0], y += a[1], n++) : a.forEach(w); w(c); return [x / n, y / n]; };
    const metres = (a, b) => {
        const k = Math.PI / 180, dy = (b[1] - a[1]) * k * 6371000, dx = (b[0] - a[0]) * k * 6371000 * Math.cos((a[1] + b[1]) / 2 * k);
        return Math.hypot(dx, dy);
    };
    const far = m => m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(m < 10000 ? 1 : 0)} km`;
    function editPreview() {
        const moved = (p, g) => `moved ${far(metres(centre(S.orig[p.feature.body]), centre(g.coordinates)))}`;
        const gs = Object.fromEntries(edits());
        if (S.prev.copy) return [head(ctx.D.entities[opts.edit]?.t || 'Shape', 'move'),
                mk('ul', {class: 'gp-lines'}, ...S.prev.copy.lines.map(t => mk('li', {}, t)), ...S.prev.copy.warnings.map(t => mk('li', {class: 'warn'}, t))),
                S.err ? mk('p', {class: 'gp-err'}, S.err) : null,
                mk('div', {class: 'gp-foot'}, btn('Save', 'gp-save', saveEdit, S.busy), btn('Back', 'gp-back', () => { S.step = 'edit'; S.err = null; render(); }))];
        return [head(ctx.D.entities[opts.edit]?.t || 'Shape', opts.move ? 'move' : 'target'),
                mk('ul', {class: 'gp-lines'}, ...S.prev.ps.map(p => mk('li', {}, opts.move && gs[p.feature.body]
                    ? `${p.feature.title}: ${moved(p, gs[p.feature.body])}` : `${p.feature.title}: ${sizeOf(p.before)} → ${sizeOf(p.after)}`))),
                S.err ? mk('p', {class: 'gp-err'}, S.err) : null,
                mk('div', {class: 'gp-foot'}, btn('Save', 'gp-save', saveEdit, S.busy), btn('Back', 'gp-back', () => { S.step = 'edit'; S.err = null; render(); }))];
    }
    function saveEdit() {
        S.busy = true;
        S.err = null;
        render();
        (opts.copy ? ctx.post('/geo/draw', copyBody(true)) : (async () => { for (const [fb, g] of edits()) await ctx.post('/geo/redraw', {feature: fb, geometry: g, confirm: true}); })())
            .then(() => close(true)).catch(e => { S.busy = false; S.err = e.message; render(); });
    }

    function render(keepFocus) {
        if (closed || !panel) return;
        const active = document.activeElement, was = keepFocus && panel.contains(active) ? [active.className, active.selectionStart] : null;
        const kids = embed ? chooseKind() : {kind: chooseKind, draw: drawing, name: naming, preview: previewing, edit: editing, editpreview: editPreview}[S.step]();
        panel.replaceChildren(...kids.filter(Boolean));
        if (embed) embed.onchange?.({geometry: S.step === 'draw' && td ? drawn() : null, arch: S.arch, kind: S.kind, role: S.role});
        if (was) {
            const el = [...panel.querySelectorAll('input')].find(i => i.className === was[0]);
            if (el) { el.focus(); try { el.setSelectionRange(was[1], was[1]); } catch {} }
        }
    }

    if (opts.edit) {
        S.orig = {};
        const parts = [];
        for (const f of feats()) {
            S.orig[f.properties.f] = f.geometry.coordinates;
            for (const g of split(f.geometry))
                parts.push({id: uuid(), type: 'Feature', geometry: g, properties: {mode: MODE[KIND[g.type]], f: f.properties.f}});
        }
        if (!parts.length) { close(false); return null; }
        S.hidden = [...new Set(parts.map(p => p.properties.f))];
        ctx.hide(S.hidden, opts.copy ? opts.edit : null);
        start(parts);
        setMode('select');
        td.selectFeature(parts[0].id);
    }
    render();
    return {close, pick: (arch, kind) => begin(arch, kind),
            clear: () => { if (td && S.step === 'draw') { td.clear(); mode = MODE[S.kind]; td.setMode(mode); render(); } }};
}
