/* geotools.js — the geo Tools tab of the right rail (geo-functions.md §3): a grid of tiles, then the panel of the tool picked.
   One component for every page whose rail is given a map (`HydraSide({tools: {map, ml, vendor, icons}})`, viewside.js): the Atlas
   first. Nothing is drawn on the map but the sketch and the running measure beside its last vertex.

   Sketch   Measure   Distance · Area · Radius       units (km, mi, nmi), the running total, the numbers, Undo, Clear, Keep
            Draw      Point · Line · Polygon · Circle · Vertices · Move       shapes kept for the session; a shape can become a GeoLink
   GeoLink  Admin · Fixed · Transport · Mobile    the kinds of rules/geo.yaml `kinds:`, each placed by a click or a drawn shape and saved
   Areas    Nearby · Radius · Selection           through the card (geopick.js), which writes one history step (POST /geo/site)
   New      the archetypes of archetypes.yaml that carry a `geometry:` (`archetypes`: geo/draw.py kinds), each drawn as its shape, named and saved
            through its card (geonew.js, POST /geo/draw): a new entry of the archetype, or a shape for the entry in hand
   A page without a wiki that writes (`edit` off) has the Sketch section only: a tile that does nothing does not show.

   Distances and areas are on the sphere (haversine, spherical polygon area), as hydra/geo/shapes.py. The pointer work is
   terra-draw's (MIT, the Atlas's /geo/vendor copy). Keys: Esc drops the sketch, then the tool (the page then its selection);
   Enter finishes a sketch (terra-draw). The theme switch (data-mode / data-theme on <html>) restyles the sketch in place.
   Labels (L6b): the rail's Tools tab is this with no map (`launch(id)`: a tile hands the page the kind, which opens its pop-up map and mounts this again in
   the pop-up's side panel with `map`), `fit(entity)` narrowing the kinds and their roles to the focused entry's type, `sketch: false`, `saved(entity)`.
   `float: true` (the Atlas): the tool's panel is a card on the map's centre left, as high as its fields, never over the rail; it steps to the
   other side while a sketch is in progress under it. Without it the panel stays in the rail (Labels' pop-up).
   `window.HydraTools.mount({pane, map, ml, vendor, icons, kinds, archetypes, roles, levels, edit, selected, float})` -> {on(), off(), pick(id), refresh(), dispose()}; icons: {tool id (a kind's is
   `g:<kind>`; also close, chev, check): inline svg}; kinds: geo.yaml's, by id; selected(): the entry the page has selected, {b, t, s}. */
(() => {
    const root = document.documentElement;
    const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

    /* the tools: a tile each, one row per group (Measure, Draw); its icon is the page's `icons[id]` (views/geomap.py TOOL_ICONS) */
    const TOOLS = {
        distance: {word: 'Distance', td: 'linestring'},
        area: {word: 'Area', td: 'polygon'},
        radius: {word: 'Radius', td: 'circle'},
        point: {word: 'Point', td: 'point', kind: 'Point'},
        line: {word: 'Line', td: 'linestring', kind: 'Line'},
        polygon: {word: 'Polygon', td: 'polygon', kind: 'Polygon'},
        circle: {word: 'Circle', td: 'circle', kind: 'Circle'},
        vertices: {word: 'Vertices', td: 'select', edit: true},
        move: {word: 'Move', td: 'select', edit: true},
    };
    const GROUPS = [{word: 'Measure', show: ['distance', 'area', 'radius']},
                    {word: 'Draw', show: ['point', 'line', 'polygon', 'circle', 'vertices', 'move']}];
    const isMeasure = id => ['distance', 'area', 'radius'].includes(id);
    const UNITS = [['km', 'km'], ['mi', 'mi'], ['nmi', 'nmi']];

    /* ---------- geometry on the sphere (as hydra/geo/shapes.py) ---------- */
    const R = 6371.0088, rad = d => d * Math.PI / 180;
    const hav = (a, b) => {
        const dl = rad(b[1] - a[1]), dn = rad(b[0] - a[0]);
        const h = Math.sin(dl / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(dn / 2) ** 2;
        return 2 * R * Math.asin(Math.sqrt(h));
    };
    const ringArea = r => { let s = 0; for (let i = 0; i < r.length - 1; i++) s += rad(r[i + 1][0] - r[i][0]) * (2 + Math.sin(rad(r[i][1])) + Math.sin(rad(r[i + 1][1]))); return Math.abs(s * R * R / 2); };
    const lineKm = c => c.slice(1).reduce((s, p, i) => s + hav(c[i], p), 0);
    const centroid = r => { const n = r.length - 1; return [r.slice(0, n).reduce((s, p) => s + p[0], 0) / n, r.slice(0, n).reduce((s, p) => s + p[1], 0) / n]; };
    const circleOf = g => { const r = g.coordinates[0], c = centroid(r); return {c, km: hav(c, r[0])}; };
    const km = x => x >= 100 ? `${Math.round(x).toLocaleString('en-GB')} km` : x >= 1 ? `${x.toFixed(1)} km` : `${Math.round(x * 1000)} m`;
    const km2 = x => x >= 1 ? `${x >= 100 ? Math.round(x).toLocaleString('en-GB') : x.toFixed(1)} km²` : `${(x * 100).toFixed(x * 100 >= 10 ? 0 : 1)} ha`;
    const ll = p => `${p[1].toFixed(4)}, ${p[0].toFixed(4)}`;
    const num = v => v >= 100 ? Math.round(v).toLocaleString('en-GB') : v >= 10 ? v.toFixed(1) : v.toFixed(2);

    const fc = fs => ({type: 'FeatureCollection', features: fs});
    const F = (g, p = {}) => ({type: 'Feature', geometry: g, properties: p});
    const EMPTY = fc([]);
    const round = g => JSON.parse(JSON.stringify(g, (_, v) => typeof v === 'number' ? Math.round(v * 1e7) / 1e7 : v));
    const circleRing = (c, km, n = 72) => {                              /* a circle of `km` round `c`, as a polygon */
        const out = [];
        for (let i = 0; i <= n; i++) { const t = 2 * Math.PI * i / n; out.push([c[0] + km / (111.32 * Math.cos(rad(c[1]))) * Math.cos(t), c[1] + km / 110.574 * Math.sin(t)]); }
        return {type: 'Polygon', coordinates: [out]};
    };
    const centroidOf = g => g.type === 'Point' ? g.coordinates : g.type === 'LineString' ? g.coordinates[Math.floor(g.coordinates.length / 2)] : centroid(g.coordinates[0]);
    const hex = c => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = '#000000'; x.fillStyle = c; return x.fillStyle; };
    const cv = () => {                                   /* the theme's variables as they are now */
        const css = getComputedStyle(root), v = (n, d) => css.getPropertyValue('--' + n).trim() || d;
        return {link: v('link', '#1b5e52'), accent: v('accent', '#c87a4f'), bg: v('bg', '#f6ede7')};
    };

    /* the GeoLink grid: sections of groups, a group's tiles in the order of geo.yaml kinds; `more` ones wait behind "More" */
    const SECTIONS = [{id: 'sketch', word: 'Sketch', groups: ['measure', 'draw']},
                      {id: 'geolink', word: 'GeoLink', groups: ['admin', 'fixed', 'transport', 'mobile']},
                      {id: 'areas', word: 'Areas', groups: ['areas']},
                      {id: 'new', word: 'New', groups: ['new']}];
    const GROUP_WORD = {admin: 'Admin', fixed: 'Fixed', transport: 'Transport', mobile: 'Mobile', areas: 'Areas', new: 'New'};
    const ARCH_TD = {point: 'point', line: 'linestring', area: 'polygon'};          /* the archetypes of archetypes.yaml `geometry:`, each drawn as its shape (geonew.js) */
    const TD_OF = {circle: 'circle', polygon: 'polygon', line: 'linestring'};      /* a kind placed by drawing; the rest by a click */
    const CLICK = ['unit', 'town', 'point', 'near', 'vehicle'];

    function mount({pane, map, ml, vendor = '/geo/vendor', icons = {}, kinds = {}, archetypes = [], roles = {}, levels = {}, edit = false, selected = () => null, float = false,
                    sketch: sketchOn = true, fit = null, launch = null, saved: onSaved = null}) {
        const S = {tool: null, unit: 'km', measure: null, mgeom: null, shapes: [], cur: null, edit: null, editFid: null, seq: {},
                   card: null, open: new Set(), shut: new Set(float ? ['new'] : []), more: false};
        const cardEl = float && map ? Object.assign(document.createElement('div'), {className: 'gt-card', hidden: true}) : null;
        if (cardEl) map.getContainer().append(cardEl);
        const host = cardEl || pane;                         /* where the tool's panel (and its card) is drawn */
        const K = edit ? kinds : {};
        const T = {...TOOLS};
        for (const [id, d] of Object.entries(K)) T['g:' + id] = {word: d.label, td: TD_OF[d.form] || null, geo: d};
        const NEW = edit ? archetypes : [];
        for (const a of NEW) T['n:' + a.id] = {word: a.label, td: ARCH_TD[a.kind], arch: a};
        /* Labels (geo-functions.md §4.1): `fit(entity)` -> {kind id: its roles for that entity} narrows the tiles and each card's roles to the focused entry's type;
           `sketch: false` leaves Measure and Draw out; `launch(id)` (a page with no map: Labels' rail) hands a picked tile to the page, which opens its pop-up map
           and mounts this again there; `saved(entity)` replaces the Atlas's reload */
        const fitNow = () => { const e = fit && selected(); return e ? fit(e) || null : null; };
        const kindOf = id => { const d = T[id]?.geo, r = d && fitNow()?.[id.slice(2)]; return d && r?.length ? {...d, roles: r} : d || null; };
        const json = url => fetch(url).then(r => r.json().then(j => r.ok ? j : Promise.reject(new Error(j.error || r.status))));
        const post = (route, data) => fetch(route, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(data)})
            .then(r => r.json().catch(() => ({})).then(j => r.ok ? j : Promise.reject(new Error(j.error || r.status))));
        let td = null, starting = null, marker = null;
        const ic = (n, cls = 'ico') => `<span class="${cls}" aria-hidden="true">${icons[n] || ''}</span>`;
        const unitD = x => S.unit === 'mi' ? `${num(x * 0.621371)} mi` : S.unit === 'nmi' ? `${num(x / 1.852)} nmi` : km(x);
        const unitA = x => S.unit === 'mi' ? `${num(x * 0.386102)} sq mi` : S.unit === 'nmi' ? `${num(x / 3.429904)} sq nmi` : km2(x);

        /* ---------- the sketch on the map: two sources, the kept shapes and the measure ---------- */
        const SRC = {saved: 'gt-saved', draft: 'gt-draft'};
        const paint = () => { const C = cv(); return {
            'gt-saved-line': {'line-color': C.link}, 'gt-saved-pt': {'circle-color': C.link, 'circle-stroke-color': C.bg},
            'gt-draft-line': {'line-color': C.accent}, 'gt-draft-pt': {'circle-color': C.accent, 'circle-stroke-color': C.bg}}; };
        function lay() {                                 /* added when first wanted; brought to the top again whenever drawn */
            if (!map.getSource(SRC.saved)) {
                const P = paint(), NOTPT = ['!=', ['geometry-type'], 'Point'], PT = ['==', ['geometry-type'], 'Point'];
                for (const [k, id] of Object.entries(SRC)) map.addSource(id, {type: 'geojson', data: EMPTY});
                map.addLayer({id: 'gt-saved-line', type: 'line', source: SRC.saved, filter: NOTPT, layout: {'line-join': 'round'}, paint: {...P['gt-saved-line'], 'line-width': 2.5}});
                map.addLayer({id: 'gt-saved-pt', type: 'circle', source: SRC.saved, filter: PT, paint: {...P['gt-saved-pt'], 'circle-radius': 6, 'circle-stroke-width': 2}});
                map.addLayer({id: 'gt-draft-line', type: 'line', source: SRC.draft, filter: NOTPT, layout: {'line-join': 'round'}, paint: {...P['gt-draft-line'], 'line-width': 2.8}});
                map.addLayer({id: 'gt-draft-pt', type: 'circle', source: SRC.draft, filter: PT, paint: {...P['gt-draft-pt'], 'circle-radius': 5.5, 'circle-stroke-width': 2}});
            }
            for (const id of ['gt-saved-line', 'gt-saved-pt', 'gt-draft-line', 'gt-draft-pt']) map.moveLayer(id);
        }
        const whenReady = f => map.isStyleLoaded() ? f() : map.once('idle', f);
        function drawSaved() {
            whenReady(() => {
                lay();
                map.getSource(SRC.saved).setData(fc(S.shapes.filter((_, i) => i !== S.edit).map(s => F(s.g, {i: S.shapes.indexOf(s)}))));
            });
        }
        const setDraft = fs => whenReady(() => { lay(); map.getSource(SRC.draft).setData(fc(fs)); });
        function mlabel(p, text) {                       /* the running measure beside the last vertex */
            if (!p) { marker?.remove(); marker = null; return; }
            if (!marker) { const el = document.createElement('div'); el.className = 'gt-mlabel'; marker = new ml.Marker({element: el, anchor: 'left', offset: [12, 0]}); }
            marker.getElement().textContent = text;
            marker.setLngLat(p).addTo(map);
        }
        function restyle() {                             /* the theme switch: every colour set again in place */
            for (const [id, props] of Object.entries(paint())) if (map.getLayer(id)) for (const [k, v] of Object.entries(props)) map.setPaintProperty(id, k, v);
            if (td) for (const [m, st] of Object.entries(tdStyles())) try { td.updateModeOptions(m, {styles: st}); } catch {}
        }

        /* ---------- terra-draw: the pointer work ---------- */
        function tdStyles() {
            const C = cv(), a = hex(C.accent), b = hex(C.bg);
            return {point: {pointColor: a, pointWidth: 6, pointOutlineColor: b, pointOutlineWidth: 2},
                    linestring: {lineStringColor: a, lineStringWidth: 3, closingPointColor: a, closingPointWidth: 5, closingPointOutlineColor: b, closingPointOutlineWidth: 2},
                    polygon: {fillColor: a, fillOpacity: 0, outlineColor: a, outlineWidth: 2.5, closingPointColor: a, closingPointWidth: 5, closingPointOutlineColor: b, closingPointOutlineWidth: 2},
                    circle: {fillColor: a, fillOpacity: 0, outlineColor: a, outlineWidth: 2.5},
                    select: {selectedPolygonColor: a, selectedPolygonFillOpacity: 0, selectedPolygonOutlineColor: a, selectedPolygonOutlineWidth: 3,
                             selectedLineStringColor: a, selectedLineStringWidth: 3, selectedPointColor: a, selectedPointWidth: 7, selectedPointOutlineColor: b,
                             selectedPointOutlineWidth: 2, selectionPointColor: b, selectionPointWidth: 5, selectionPointOutlineColor: a, selectionPointOutlineWidth: 2,
                             midPointColor: a, midPointWidth: 4, midPointOutlineColor: b, midPointOutlineWidth: 1}};
        }
        async function startTD() {
            if (td) return;
            starting ??= (async () => {
                const T = await import('terra-draw'), A = await import(vendor + '/terra-draw-maplibre-gl-adapter.mjs'), st = tdStyles();
                const drag = {feature: {draggable: true, coordinates: {draggable: true, midpoints: true, deletable: true}}};
                const t = new T.TerraDraw({adapter: new A.TerraDrawMapLibreGLAdapter({map, minPixelDragDistance: 8, minPixelDragDistanceDrawing: 8}), modes: [
                    new T.TerraDrawPointMode({styles: st.point}), new T.TerraDrawLineStringMode({styles: st.linestring}),
                    new T.TerraDrawPolygonMode({styles: st.polygon}), new T.TerraDrawCircleMode({styles: st.circle}),
                    new T.TerraDrawSelectMode({styles: st.select, flags: {polygon: drag, linestring: drag, point: {feature: {draggable: true}}}})]});
                t.start();
                t.on('change', (ids, type) => changed(ids, type));
                t.on('finish', id => finished(id));
                td = t;
            })();
            await starting;
        }
        function stopTD() { try { td?.clear(); td?.stop(); } catch {} td = null; starting = null; }
        const sketch = () => (td?.getSnapshot() || []).filter(f => !f.properties.selectionPoint && !f.properties.midPoint)[0];

        /* ---------- measuring ---------- */
        /* a segment is named by the towns it joins: the nearest of the Atlas's own town tiles (loaded, so offline) to each end; a number where there are none or both ends share one */
        function townAt(p) {
            let best = null, bd = 1e9;
            try { for (const f of map.querySourceFeatures('atlas', {sourceLayer: 'towns'})) { const d = hav(p, f.geometry.coordinates); if (d < bd && f.properties.n) { bd = d; best = f.properties.n; } } } catch {}
            return best;
        }
        function segName([a, b], i) {
            const x = townAt(a), y = townAt(b);
            return x && y && x !== y ? `${x} – ${y}` : `Segment ${i + 1}`;
        }
        function measureOf(g, tool) {
            if (tool === 'distance') { const c = g.coordinates; const pairs = c.slice(1).map((p, i) => [c[i], p]).filter(([a, b]) => hav(a, b) > .001); return {tool, segs: pairs.map(([a, b]) => hav(a, b)), ends: pairs, tot: lineKm(c), big: unitD(lineKm(c))}; }
            if (tool === 'radius') { const {c, km: r} = circleOf(g); return {tool, c, r, area: Math.PI * r * r, big: unitD(r)}; }
            const r = g.coordinates[0];
            return {tool, area: ringArea(r), per: lineKm(r), n: Math.max(0, r.length - 1), big: unitA(ringArea(r))};
        }
        const endOf = (g, tool) => g.type === 'LineString' ? g.coordinates.at(-1) : tool === 'radius' ? g.coordinates[0][0] : g.coordinates[0].at(-2);
        function live(f) {                               /* the running measure while the pointer draws */
            const g = f.geometry;
            if (S.mgeom) { S.mgeom = null; setDraft([]); }
            if ((g.type === 'LineString' && g.coordinates.length < 2) || (g.type === 'Polygon' && g.coordinates[0].length < 3)) return;
            S.measure = measureOf(g, S.tool);
            paintPanel();
            mlabel(endOf(g, S.tool), S.measure.big);
        }
        function setMeasure(g) {                         /* a finished measure: kept on the map, read in the panel */
            S.mgeom = g;
            S.measure = g ? measureOf(g, S.tool) : null;
            if (!g) { setDraft([]); mlabel(null); paintPanel(); return; }
            const verts = g.type === 'LineString' ? g.coordinates : S.tool === 'radius' ? [circleOf(g).c] : g.coordinates[0].slice(0, -1);
            setDraft([F(g), ...verts.map(p => F({type: 'Point', coordinates: p}))]);
            mlabel(endOf(g, S.tool), S.measure.big);
            paintPanel();
        }
        const canUndo = () => { const g = S.mgeom; return !!g && (g.type === 'LineString' ? g.coordinates.length > 2 : S.tool === 'area' && g.coordinates[0].length > 4); };
        function undo() {
            if (!canUndo()) return;
            const g = S.mgeom;
            if (g.type === 'LineString') setMeasure({type: 'LineString', coordinates: g.coordinates.slice(0, -1)});
            else { const r = g.coordinates[0]; setMeasure({type: 'Polygon', coordinates: [[...r.slice(0, -2), r[0]]]}); }
        }
        function keep() {                                /* a measure becomes a Draw shape */
            const g = S.mgeom, t = S.tool;
            if (!g) return;
            const kind = g.type === 'LineString' ? 'Line' : t === 'radius' ? 'Circle' : 'Polygon';
            const id = {Line: 'line', Circle: 'circle', Polygon: 'polygon'}[kind];
            drop(true);
            add(kind, g, t === 'radius' ? circleOf(g) : null);
            pick(id);
            S.cur = S.shapes.length - 1;
            paintPanel();
        }

        /* ---------- drawing ---------- */
        function add(kind, g, circ) {
            S.seq[kind] = (S.seq[kind] || 0) + 1;
            S.shapes.push({kind, g: round(g), circle: circ, name: `${kind} ${S.seq[kind]}`});
            drawSaved();
        }
        function changed(ids, type) {
            const t = S.tool, f = sketch();
            if (!t) return;
            if (isMeasure(t)) { if (f && type !== 'delete') live(f); return; }
            if (T[t].edit && S.edit != null && type === 'update') {
                const e = td.getSnapshot().find(x => x.id === S.editFid);
                if (e) { S.shapes[S.edit].g = round(e.geometry); S.shapes[S.edit].circle = null; paintPanel(); setDraftEdit(); }
            }
        }
        const setDraftEdit = () => whenReady(() => { lay(); map.getSource(SRC.saved).setData(fc(S.shapes.map((s, i) => i === S.edit ? null : F(s.g, {i})).filter(Boolean))); });
        function finished(id) {
            const f = td.getSnapshot().find(x => x.id === id), t = S.tool;
            if (!f || !t || T[t].edit) return;
            const g = f.geometry;
            td.clear();
            if (isMeasure(t)) { setMeasure(g); return; }
            if (S.card) {                                                /* a kind placed by drawing: the card has the shape */
                try { td.setMode(T[t].td); } catch {}
                S.card.place(kindOf(t)?.form === 'circle' ? {circle: circleOf(g)} : {geom: round(g)});
                return;
            }
            add(T[t].kind, g, t === 'circle' ? circleOf(g) : null);
            S.cur = S.shapes.length - 1;
            try { td.setMode(T[t].td); } catch {}
            paintPanel();
        }
        function editPick(i) {
            S.edit = i >= 0 ? i : null; S.editFid = null;
            try { td.clear(); } catch {}
            drawSaved();
            if (S.edit == null) return;
            const s = S.shapes[S.edit], mode = s.g.type === 'Polygon' ? 'polygon' : s.g.type === 'LineString' ? 'linestring' : 'point';
            const got = td.addFeatures([{type: 'Feature', geometry: s.g, properties: {mode}}])[0];
            if (got?.id) { S.editFid = got.id; td.selectFeature(got.id); }
            setDraftEdit();
        }

        /* ---------- choosing and dropping ---------- */
        async function pick(id) {
            if (launch) { launch(id); return; }
            const again = S.tool === id;
            drop(true);
            dropCard();
            S.tool = id;
            S.cur = null;
            S.open = new Set([sectionOf(id)]);
            if (again) { S.tool = null; stopTD(); S.edit = null; drawSaved(); paintAll(); return; }
            const k = kindOf(id);
            if (T[id].arch) S.card = window.HydraNew.card({arch: T[id].arch, icons, entity: selected(), pane: () => host, post, repaint: paintPanel, draft: setDraft, close: off, saved});
            if (k) {
                S.card = window.HydraPick.card({id: id.slice(2), def: k, icons, roles, levels, entity: selected(), pane: () => host, json, post,
                                                repaint: paintPanel, draft: setDraft, close: off, saved});
                if (k.more) S.more = true;
            }
            paintAll();
            map.getCanvas().style.cursor = k && CLICK.includes(k.form) ? 'crosshair' : '';
            if (k && !TD_OF[k.form]) { stopTD(); return; }               /* a click places it: no sketch */
            await startTD();
            if (S.tool !== id) return;
            td.setMode(T[id].td);
            if (T[id].edit) editPick(S.shapes.findLastIndex(() => true));
            paintAll();
        }
        function dropCard() { S.card?.dispose(); S.card = null; map.getCanvas().style.cursor = ''; }
        const saved = onSaved || (b => { try { history.replaceState(null, '', '#' + b); } catch {} location.reload(); });   /* the page opens on the entry: Selected */
        const groupOf = id => T[id]?.arch ? 'new' : kindOf(id) ? kindOf(id).group : GROUPS.find(g => g.show.includes(id))?.word.toLowerCase();
        const sectionOf = id => SECTIONS.find(s => s.groups.includes(groupOf(id)))?.id;
        function drop(keepTool) {                        /* the sketch and the measure go; the kept shapes stay */
            S.mgeom = null; S.measure = null; S.cur = null;
            try { td?.clear(); if (td && S.tool && !T[S.tool].edit && T[S.tool].td) td.setMode(T[S.tool].td); } catch {}
            setDraft([]); mlabel(null);
            if (!keepTool) paintPanel();
        }
        function off() {
            if (!S.tool) return;
            S.tool = null; S.edit = null; S.editFid = null;
            dropCard();
            drop(true); stopTD(); drawSaved(); paintAll();
        }
        function esc_() {                                /* Esc: the sketch, then the tool; false when there is nothing to drop */
            if (!S.tool) return false;
            if (S.card?.placed) { S.card.reset(); return true; }
            if (!T[S.tool].edit && (sketch() || S.mgeom || S.measure || S.cur != null)) { drop(false); paintPanel(); return true; }
            off();
            return true;
        }

        /* ---------- the tab ---------- */
        const seg = (key, opts, cur) => `<div class="gt-seg" role="group">${opts.map(([v, l]) => `<button type="button" data-${key}="${v}" aria-pressed="${cur === v}">${l}</button>`).join('')}</div>`;
        const head = (id, extra = '') => `<div class="gt-h">${ic(id)}<span class="grow">${esc(T[id].word)}</span>${extra}<button class="gt-x" type="button" data-act="close" title="Close (Esc)" aria-label="Close">${ic('close')}</button></div>`;
        const tile = id => {
            const k = kindOf(id), tip = k ? `GeoLink · ${k.tip ? k.tip + ' · ' : ''}${k.label}` : T[id].arch ? `New · ${T[id].word}` : T[id].word;
            return `<button type="button" class="gt-t" data-tool="${id}" aria-pressed="${S.tool === id}" title="${esc(tip)}">
                <span class="bi">${icons[id] || ''}</span><span class="bl">${esc(T[id].word)}</span></button>`;
        };
        const kindGroup = g => { const f = fitNow(), ids = Object.keys(K).filter(i => K[i].group === g && (!f || f[i])).map(i => 'g:' + i); return {id: g, word: GROUP_WORD[g], show: ids.filter(i => !K[i.slice(2)].more), more: ids.filter(i => K[i.slice(2)].more)}; };
        const newGroup = {id: 'new', word: GROUP_WORD.new, show: NEW.map(a => 'n:' + a.id), more: []};
        const groups = () => [...(sketchOn ? GROUPS.map(g => ({...g, id: g.word.toLowerCase()})) : []), ...['admin', 'fixed', 'transport', 'mobile', 'areas'].map(kindGroup), newGroup].filter(g => g.show.length);
        const moreTile = g => `<button type="button" class="gt-t more" data-more="${g.id}" aria-expanded="${S.more}" title="${S.more ? 'Fewer' : 'More'} · ${g.word}">
            <span class="bi">${icons.chev || ''}</span><span class="bl">${S.more ? 'Less' : 'More'}</span></button>`;
        const gridHTML = () => SECTIONS.map(sec => {
            const GR = groups(), gs = sec.groups.map(id => GR.find(g => g.id === id)).filter(Boolean);
            if (!gs.length) return '';
            const open = float ? !S.shut.has(sec.id) : !S.tool || S.open.has(sec.id), solo = gs.length === 1;
            const rows = gs.map(g => `<div class="gt-row2${solo ? ' solo' : ''}" role="group" aria-label="${g.word}">${solo ? '' : `<span class="gt-gl">${g.word}</span>`}
                <div class="gt-tiles">${g.show.map(tile).join('')}${g.more?.length ? (S.more ? g.more.map(tile).join('') : '') + moreTile(g) : ''}</div></div>`).join('');
            return `<section class="gt-sec2${open ? ' open' : ''}"><button type="button" class="gt-sh" data-sec="${sec.id}" aria-expanded="${open}">
                <span class="grow">${sec.word}</span><span class="chev" aria-hidden="true">${icons.chev || ''}</span></button>${open ? `<div class="gt-rows">${rows}</div>` : ''}</section>`;
        }).join('');
        const row = (k, v) => `<tr><td>${k}</td><td>${v ?? '—'}</td></tr>`;
        function measureHTML() {
            const t = T[S.tool], M = S.measure, kept = !!S.mgeom;
            let rows = '';
            if (S.tool === 'distance') rows = (M?.segs.length ? M.segs.map((x, i) => row(esc(segName(M.ends[i], i)), unitD(x))) : [row('Segment 1')]).join('');
            else if (S.tool === 'area') rows = row('Perimeter', M && unitD(M.per)) + row('Vertices', M && M.n);
            else rows = row('Centre', M && ll(M.c)) + row('Circumference', M && unitD(2 * Math.PI * M.r)) + row('Area', M && unitA(M.area));
            return `${head(S.tool, seg('unit', UNITS, S.unit))}
                <div class="gt-big">${M ? M.big : '—'}</div>
                <div class="gt-mt"><table>${rows}</table></div>
                <div class="gt-acts"><button class="gt-btn" type="button" data-act="undo" ${canUndo() ? '' : 'disabled'}>Undo</button>
                    <button class="gt-btn" type="button" data-act="clear" ${kept ? '' : 'disabled'}>Clear</button><span class="grow"></span>
                    <button class="gt-btn keep" type="button" data-act="keep" ${kept ? '' : 'disabled'}>Keep</button></div>`;
        }
        function shapeRows(s) {
            if (!s) return row('Shape');
            const g = s.g;
            if (s.circle) return row('Radius', km(s.circle.km)) + row('Area', km2(Math.PI * s.circle.km ** 2));
            if (g.type === 'Point') return row('Point', ll(g.coordinates));
            if (g.type === 'LineString') return row('Length', km(lineKm(g.coordinates))) + row('Points', g.coordinates.length);
            return row('Area', km2(ringArea(g.coordinates[0]))) + row('Perimeter', km(lineKm(g.coordinates[0])));
        }
        /* the kinds that take the shape drawn: geo.yaml `draw:` lists the shapes (point, line, area, circle) each is saved from */
        function linkH(s) {
            if (!s) return '';
            const shape = s.circle ? 'circle' : s.g.type === 'Point' ? 'point' : s.g.type === 'LineString' ? 'line' : 'area';
            const ids = Object.keys(K).filter(i => (K[i].draw || []).includes(shape)).map(i => 'g:' + i);
            return ids.length ? `<div class="gt-sec"><h4>GeoLink</h4><div class="gt-tiles">${ids.map(id => `<button type="button" class="gt-t" data-link="${id}" title="GeoLink · ${esc(kindOf(id).label)}">
                <span class="bi">${icons[id] || ''}</span><span class="bl">${esc(T[id].word)}</span></button>`).join('')}</div></div>` : '';
        }
        async function linkShape(id) {
            const s = S.shapes[S.cur];
            if (!s) return;
            const preset = s.circle ? {circle: s.circle} : s.g.type === 'Point' ? {p: s.g.coordinates} : {geom: s.g};
            await pick(id);
            S.card?.place(preset);
        }
        function drawHTML() {
            const t = T[S.tool];
            if (t.edit) {
                const opts = S.shapes.map((s, i) => `<option value="${i}" ${i === S.edit ? 'selected' : ''}>${esc(s.name)}</option>`).join('');
                return `${head(S.tool)}<div class="gt-pick">${S.shapes.length ? `<select class="gt-sel" data-in="edit" aria-label="Shape">${opts}</select>` : '<span class="gt-none">—</span>'}</div>
                    <div class="gt-mt"><table>${shapeRows(S.shapes[S.edit])}</table></div>
                    <div class="gt-acts"><button class="gt-btn" type="button" data-act="delete" ${S.edit != null ? '' : 'disabled'}>Delete</button></div>`;
            }
            const s = S.cur != null ? S.shapes[S.cur] : null;
            return `${head(S.tool)}<div class="gt-mt"><table>${shapeRows(s)}</table></div>${linkH(s)}
                <div class="gt-acts"><button class="gt-btn" type="button" data-act="delete" ${s ? '' : 'disabled'}>Delete</button></div>`;
        }
        function paintPanel() {
            const p = host.querySelector('.gt-panel');
            if (p) p.innerHTML = !S.tool ? '' : S.card ? S.card.html() : isMeasure(S.tool) ? measureHTML() : drawHTML();
            if (cardEl) cardEl.hidden = !p.innerHTML.trim();
        }
        /* the card steps to the map's other side while a sketch is in progress next to it */
        const near = (pt, r) => pt.x > r.left - 28 && pt.x < r.right + 28 && pt.y > r.top - 28 && pt.y < r.bottom + 28;
        function dodge(ev) {
            if (!cardEl || cardEl.hidden || !sketch()) return;
            const r = cardEl.getBoundingClientRect(), at = ev.originalEvent;
            if (near({x: at.clientX, y: at.clientY}, r)) cardEl.classList.toggle('away');
        }
        function paintAll() {
            pane.querySelector('.gt-grid').innerHTML = gridHTML();
            paintPanel();
        }
        pane.classList.add('gt-tp');
        pane.innerHTML = '<div class="gt-grid" role="toolbar" aria-label="Geo tools"></div>' + (cardEl ? '' : '<div class="gt-panel" aria-live="polite"></div>');
        if (cardEl) cardEl.innerHTML = '<div class="gt-panel" aria-live="polite"></div>';
        paintAll();

        const onClick = e => {
            const c = s => e.target.closest(s);
            let t;
            if ((t = c('[data-pk]'))) { S.card?.click(t); return; }
            if ((t = c('[data-sec]'))) {
                const id = t.dataset.sec;
                if (float) S.shut.has(id) ? S.shut.delete(id) : S.shut.add(id);
                else if (!S.tool) return;
                else S.open.has(id) ? S.open.delete(id) : S.open.add(id);
                paintAll();
                return;
            }
            if ((t = c('[data-more]'))) { S.more = !S.more; paintAll(); return; }
            if ((t = c('[data-link]'))) { linkShape(t.dataset.link); return; }
            if ((t = c('[data-tool]'))) { pick(t.dataset.tool); return; }
            if ((t = c('[data-unit]'))) { S.unit = t.dataset.unit; if (S.mgeom) setMeasure(S.mgeom); else if (S.measure) { paintPanel(); } else paintPanel(); return; }
            if (!(t = c('[data-act]'))) return;
            const a = t.dataset.act;
            if (a === 'close') off();
            else if (a === 'undo') undo();
            else if (a === 'clear') { drop(false); try { td?.setMode(T[S.tool].td); } catch {} }
            else if (a === 'keep') keep();
            else if (a === 'delete') {
                const i = T[S.tool].edit ? S.edit : S.cur;
                if (i == null) return;
                S.shapes.splice(i, 1);
                S.cur = null;
                if (T[S.tool].edit) editPick(S.shapes.length - 1); else drawSaved();
                paintPanel();
            }
        };
        const onChange = e => { if (e.target.dataset.in === 'edit') { editPick(+e.target.value); paintPanel(); } else if (e.target.dataset.pk) S.card?.change(e.target); };
        const onInput = e => { if (e.target.dataset.pk) S.card?.input(e.target); };
        for (const el of [pane, cardEl].filter(Boolean)) {
            el.addEventListener('click', onClick);
            el.addEventListener('change', onChange);
            el.addEventListener('input', onInput);
        }
        if (cardEl) map.on('mousemove', dodge);
        if (map) map.on('click', e => {                                  /* a kind placed by a click: the card has the point */
            const k = S.card && kindOf(S.tool);
            if (!k || !CLICK.includes(k.form) || S.card.role === 'aboard') return;
            S.card.place({p: [+e.lngLat.lng.toFixed(6), +e.lngLat.lat.toFixed(6)]});
        });
        /* before the page's own Esc: the sketch, then the tool */
        const onEsc = e => { if (e.key === 'Escape' && esc_()) { e.stopPropagation(); e.preventDefault(); } };
        addEventListener('keydown', onEsc, true);
        const mo = new MutationObserver(restyle), mq = matchMedia('(prefers-color-scheme: dark)');
        if (map) { mo.observe(root, {attributes: true, attributeFilter: ['data-mode', 'data-theme']}); mq.addEventListener('change', restyle); }
        const dispose = () => { removeEventListener('keydown', onEsc, true); cardEl?.remove(); mo.disconnect(); mq.removeEventListener('change', restyle); try { dropCard(); } catch {} stopTD(); marker?.remove(); };
        return {on: () => !!S.tool, off, shapes: () => S.shapes.length, pick, refresh: paintAll, dispose};
    }
    window.HydraTools = {mount, TOOLS, u: {km, km2, ll, ringArea, lineKm, circle: circleRing, centroidOf}};
})();
