/* geomap.js — the Map (wiki/geomap.py): Protomaps vector tiles from this machine's basemap store, drawn quiet in
   the wiki's colours, and over them where the archive's entries are, in hydra's own ink.

   An entry with a place: an area filled lightly in the link colour (its primary place more), outlined; a line;
   a point as a ring; an approximate place as the circle it stands for, dashed. An entry known only by its
   country: the country's outline (the register's, /geo/register/adm0.json), filled as a sited area is, or a point at its label point when there is no outline. The selection is drawn in the accent.
   An entry known only by its country is drawn there when it is a national body (geomap.py `nat`); the others
   start hidden ("Known only by a country" in the column). The basemap's layers switch on and off there too.
   Each entry's places are chips by aspect (home, posting, seat, jurisdiction...): a chip flies the map there and opens a picker
   over the local register (country, region, district, town), or a point clicked on the map; a pick is written as a GeoLink
   (previewed first), a star makes a place the main one.
   The Layers tab (L1) lists everything drawn, top to bottom as it is drawn: the entries, the countries, the archive's context
   layers, the register's fine levels (fetched for the view, from a zoom), the GeoJSON layers added to the archive, then the
   basemap. Each row shows or hides, sets its opacity and moves up or down among its section's (kept per browser). The light/dark switch (data-mode on <html>, or the system's) restyles the map in place. */
const root = document.documentElement;
const themeMode = () => getComputedStyle(root).getPropertyValue('--theme-mode').trim();     /* a one-mode theme (VS Code) */
const isDark = () => themeMode() ? themeMode() === 'dark'
    : root.dataset.mode === 'dark' || (root.dataset.mode !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
/* a theme's own basemap colours (wiki/themes.py: --map-light-<key>, --map-dark-<key>) over hydra's */
const themed = (keys, dark) => {
    const css = getComputedStyle(root), out = {};
    for (const k of keys) {
        const v = css.getPropertyValue(`--map-${dark ? 'dark' : 'light'}-${k.replace(/_/g, '-')}`).trim();
        if (v) out[k] = v;
    }
    return out;
};
const colours = () => {
    const css = getComputedStyle(root), v = (n, d) => css.getPropertyValue('--' + n).trim() || d;
    return {ink: v('link', '#1b5e52'), accent: v('accent', v('warnline', '#c87a4f')), text: v('ink', '#22201d'), bg: v('bg', '#f6ede7')};
};

/* the basemap, quieter than the overlay: warm paper in light, near black in dark. In light, land is a shade
   darker than the page and roads, rail and borders are drawn darker than the land, so every line reads */
const LIGHT = {
    background: '#efe7de', earth: '#f3ece4', park_a: '#e2e8d3', park_b: '#e2e8d3', wood_a: '#dde4cd', wood_b: '#dde4cd',
    scrub_a: '#e8e8d8', scrub_b: '#e8e8d8', glacier: '#f8f6f3', sand: '#ede2d1', beach: '#ebdfcc', hospital: '#efe2da',
    school: '#efe2da', industrial: '#e9e1d8', military: '#e9e1d8', zoo: '#e2e8d3', aerodrome: '#e8e1d8', pedestrian: '#f6f0e9',
    water: '#b9cfcf', buildings: '#ddd1c4', pier: '#ddd1c4', runway: '#cfc3b6',
    other: '#ffffff', minor_service: '#ffffff', minor_a: '#ffffff', minor_b: '#ffffff', link: '#fffaf3', major: '#fff6e8',
    highway: '#f7e3c4', railway: '#9c8f84', boundaries: '#8f7f73',
    minor_service_casing: '#ddd2c6', minor_casing: '#d3c6b8', link_casing: '#cbbcad', major_casing_early: '#c4b3a2',
    major_casing_late: '#c4b3a2', highway_casing_early: '#c2a584', highway_casing_late: '#c2a584',
    tunnel_other_casing: '#d3c6b8', tunnel_minor_casing: '#d3c6b8', tunnel_link_casing: '#cbbcad',
    tunnel_major_casing: '#c4b3a2', tunnel_highway_casing: '#c2a584', bridges_other_casing: '#d3c6b8',
    bridges_minor_casing: '#d3c6b8', bridges_link_casing: '#cbbcad', bridges_major_casing: '#c4b3a2',
    bridges_highway_casing: '#c2a584',
    roads_label_minor: '#7d7066', roads_label_major: '#6b5e55', ocean_label: '#6f8a89', subplace_label: '#6f6158',
    city_label: '#3f3631', state_label: '#7d6d62', country_label: '#6f5f54', address_label: '#7d7066',
    roads_label_minor_halo: '#f8f3ee', roads_label_major_halo: '#f8f3ee', subplace_label_halo: '#f8f3ee',
    city_label_halo: '#f8f3ee', state_label_halo: '#f8f3ee', address_label_halo: '#f8f3ee',
};
const DARK = {
    background: '#16191b', earth: '#16191b', park_a: '#1a201c', park_b: '#1a201c', wood_a: '#1a1f1b', wood_b: '#1a1f1b',
    water: '#0e1416', buildings: '#202528', pier: '#202528', other: '#24292c', minor_a: '#24292c', minor_b: '#24292c',
    link: '#2a3034', major: '#2e3438', highway: '#343a3e', boundaries: '#4a5257',
    city_label: '#a3a9ad', subplace_label: '#80878b', state_label: '#6f777b', country_label: '#7a8287',
    city_label_halo: '#16191b', subplace_label_halo: '#16191b', state_label_halo: '#16191b',
};

function style(D, bm) {
    const o = location.origin, dark = isDark();
    return {
        version: 8,
        glyphs: o + D.assets + '/fonts/{fontstack}/{range}.pbf',
        sprite: o + D.assets + '/sprites/v4/' + (dark ? 'black' : 'white'),
        sources: {protomaps: {type: 'vector', tiles: [o + D.tiles], maxzoom: D.maxzoom, attribution: D.attribution}},
        layers: bm.layers('protomaps', (f => ({...f, ...themed(Object.keys(f), dark)}))({...bm.namedFlavor(dark ? 'black' : 'white'), ...(dark ? DARK : LIGHT)}), {lang: D.lang})
            .map(l => basemapLayers.on(l.id) ? l : {...l, layout: {...l.layout, visibility: 'none'}}),
    };
}

/* the basemap's layers, switched in the column; kept per browser. All of them come in the same tiles */
const BASE = [
    ['roads', 'Roads', /^roads_(?!rail|labels|shields|runway|taxiway|pier)/, true],
    ['rail', 'Rail', /^roads_rail/, true],
    ['air', 'Airports', /aerodrome|runway|taxiway/, true],
    ['buildings', 'Buildings', /^buildings/, true],
    ['land', 'Land use', /^landuse_(?!aerodrome|runway)|^landcover/, true],
    ['labels', 'Labels', /label|^places_|shields/, true],
    ['pois', 'Points of interest', /^pois/, false],
];
const basemapLayers = (() => {
    let on = {};
    try { on = JSON.parse(hydraPrefs.get('hydra-map-base') || '{}'); } catch {}
    const state = k => on[k] ?? BASE.find(b => b[0] === k)[3];
    return {
        state, groups: BASE,
        on: id => BASE.every(([k, , re]) => !re.test(id) || state(k)),
        flip: k => { on[k] = !state(k); try { hydraPrefs.set('hydra-map-base', JSON.stringify(on)); } catch {} },
        reset: () => { on = {}; try { hydraPrefs.remove('hydra-map-base'); } catch {} },
    };
})();

const AREA = ['match', ['geometry-type'], ['Polygon', 'MultiPolygon'], true, false];
const LINE = ['match', ['geometry-type'], ['LineString', 'MultiLineString'], true, false];
const POINT = ['match', ['geometry-type'], ['Point', 'MultiPoint'], true, false];
const NONE = ['==', ['get', 'e'], ''];
const NONE_CC = ['==', ['get', 'cc'], ''];
let peekFc = {type: 'FeatureCollection', features: []};      /* the picker's place, drawn by overlay() */
const outline = {};          /* iso code -> the country's outline, from the register */
const disputed = {type: 'FeatureCollection', features: []};     /* areas more than one state claims: drawn apart, neutral */
const arData = {};           /* L1: archive layer id -> its features (GeoJSON the person added, hydra/geo/layers.py) */
const refData = {};          /* L1: register level -> what lies in the view, fetched while its row is on */
const EMPTY = {type: 'FeatureCollection', features: []};
const NO_ID = ['==', ['id'], -1];
const ctxData = {};          /* B4: geographic-context layer name -> its features (a package's boundaries, per archive) */

/* hydra's layers, in the theme's colours as they are now; -> the ids that can be clicked */
function overlay(map, D, countryData) {
    const C = colours();
    const approx = ['==', ['get', 'prec'], 'approximate'];
    map.addSource('hydra', {type: 'geojson', data: D.features});
    map.addSource('hydra-labels', {type: 'geojson', data: D.labels});
    map.addSource('hydra-countries', {type: 'geojson', data: countryData});
    map.addSource('hydra-disputed', {type: 'geojson', data: disputed});
    const held = ['>', ['get', 'n'], 0];
    /* one rule for "this holds something": a country with an entry known only by it and a country that holds a sited
       entry (drawn as its own area, below) get the same wash and edge, whatever the count */
    const prim = ['==', ['get', 'p'], 1];
    const wash = ['interpolate', ['linear'], ['zoom'], 4, 0.12, 10, 0.2];
    map.addLayer({id: 'h-country', type: 'fill', source: 'hydra-countries', filter: ['all', AREA, held],
        paint: {'fill-color': C.ink, 'fill-opacity': wash}});
    map.addLayer({id: 'h-country-edge', type: 'line', source: 'hydra-countries', filter: ['all', AREA, held],
        paint: {'line-color': C.ink, 'line-opacity': ['interpolate', ['linear'], ['zoom'], 4, 0.65, 10, 1],
                'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.7, 10, 2]}});
    /* a disputed area is its own place: neutral (the text colour, never a side's), dashed, under the entries */
    map.addLayer({id: 'h-disputed', type: 'fill', source: 'hydra-disputed', paint: {'fill-color': C.text, 'fill-opacity': 0.05}});
    map.addLayer({id: 'h-disputed-edge', type: 'line', source: 'hydra-disputed',
        paint: {'line-color': C.text, 'line-opacity': 0.55, 'line-width': 0.75, 'line-dasharray': [3, 2]}});
    /* B4: the archive's geographic contexts (Bazaar packages), drawn quietly under the entries; a finer level is lighter */
    for (const c of D.contexts || []) {
        if (!ctxData[c.name]) continue;
        const fine = ['==', ['get', 'l'], 'adm2'];
        map.addSource('ctx-' + c.name, {type: 'geojson', data: ctxData[c.name]});
        map.addLayer({id: `ctx-${c.name}-fill`, type: 'fill', source: 'ctx-' + c.name, paint: {'fill-color': C.ink, 'fill-opacity': ['case', fine, 0.015, 0.04]}});
        map.addLayer({id: `ctx-${c.name}-edge`, type: 'line', source: 'ctx-' + c.name,
            paint: {'line-color': C.ink, 'line-opacity': ['case', fine, 0.35, 0.55], 'line-width': ['case', fine, 0.6, 1.1]}});
        map.addLayer({id: `ctx-${c.name}-sel`, type: 'line', source: 'ctx-' + c.name, filter: ['==', ['get', 'k'], ''],
            paint: {'line-color': C.accent, 'line-width': 2.2}});
    }
    for (const a of D.layers || []) if (arData[a.id]) addArchive(map, C, a);
    for (const r of D.reference || []) addReference(map, C, r.id);
    map.addLayer({id: 'h-hover-country', type: 'line', source: 'hydra-countries', filter: NONE_CC,
        paint: {'line-color': C.ink, 'line-width': 1.4}});
    map.addLayer({id: 'h-country-pt', type: 'circle', source: 'hydra-countries', filter: ['all', POINT, held],
        paint: {'circle-radius': ['interpolate', ['linear'], ['sqrt', ['get', 'n']], 1, 7, 12, 22],
                'circle-color': C.ink, 'circle-opacity': 0.75, 'circle-stroke-color': C.bg, 'circle-stroke-width': 2}});
    /* an area is as big as a country when seen from far: a hairline and a faint wash there, the full outline close up */
    map.addLayer({id: 'h-fill', type: 'fill', source: 'hydra', filter: AREA,
        paint: {'fill-color': C.ink, 'fill-opacity': ['interpolate', ['linear'], ['zoom'],
            4, ['case', prim, 0.12, 0.06], 10, ['case', prim, 0.2, 0.1]]}});
    map.addLayer({id: 'h-edge', type: 'line', source: 'hydra', filter: ['all', AREA, ['!', approx]],
        paint: {'line-color': C.ink,
                'line-width': ['interpolate', ['linear'], ['zoom'], 4, ['case', prim, 0.7, 0.5], 10, ['case', prim, 2, 1.2]],
                'line-opacity': ['interpolate', ['linear'], ['zoom'], 4, 0.65, 10, 1]}});
    map.addLayer({id: 'h-edge-dash', type: 'line', source: 'hydra', filter: ['all', AREA, approx],
        paint: {'line-color': C.ink, 'line-width': 1.5, 'line-dasharray': [3, 2]}});
    map.addLayer({id: 'h-line', type: 'line', source: 'hydra', filter: LINE, layout: {'line-cap': 'round'},
        paint: {'line-color': C.ink, 'line-width': ['case', ['==', ['get', 'p'], 1], 3, 2]}});
    map.addLayer({id: 'h-point', type: 'circle', source: 'hydra', filter: POINT,
        paint: {'circle-radius': ['case', ['==', ['get', 'p'], 1], 6, 4], 'circle-color': C.ink,
                'circle-stroke-color': C.bg, 'circle-stroke-width': 2}});
    map.addLayer({id: 'h-sel-area', type: 'line', source: 'hydra', filter: NONE,
        paint: {'line-color': C.accent, 'line-width': 3.5}});
    map.addLayer({id: 'h-sel-point', type: 'circle', source: 'hydra', filter: NONE,
        paint: {'circle-radius': 10, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': C.accent, 'circle-stroke-width': 3}});
    map.addLayer({id: 'h-sel-country', type: 'line', source: 'hydra-countries', filter: NONE_CC,
        paint: {'line-color': C.accent, 'line-width': 2.5}});
    map.addLayer({id: 'h-sel-country-pt', type: 'circle', source: 'hydra-countries', filter: NONE_CC,
        paint: {'circle-radius': ['+', 4, ['interpolate', ['linear'], ['sqrt', ['get', 'n']], 1, 7, 12, 22]],
                'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': C.accent, 'circle-stroke-width': 3}});
    /* the place the picker is looking at: a dashed outline in the accent, over the rest */
    map.addSource('hydra-peek', {type: 'geojson', data: peekFc});
    map.addLayer({id: 'h-peek-fill', type: 'fill', source: 'hydra-peek', filter: AREA, paint: {'fill-color': C.accent, 'fill-opacity': 0.1}});
    map.addLayer({id: 'h-peek-line', type: 'line', source: 'hydra-peek', filter: AREA,
        paint: {'line-color': C.accent, 'line-width': 2.2, 'line-dasharray': [2, 1.5]}});
    map.addLayer({id: 'h-peek-pt', type: 'circle', source: 'hydra-peek', filter: POINT,
        paint: {'circle-radius': 7, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': C.accent, 'circle-stroke-width': 2.5}});
    map.addLayer({id: 'h-label', type: 'symbol', source: 'hydra-labels',
        layout: {'text-field': ['get', 't'], 'text-font': ['Noto Sans Medium'], 'text-size': 12.5,
                 'text-offset': [0, 1.1], 'text-anchor': 'top', 'text-max-width': 12, 'text-optional': true},
        paint: {'text-color': C.text, 'text-halo-color': C.bg, 'text-halo-width': 1.6}});
    return ['h-fill', 'h-edge', 'h-edge-dash', 'h-line', 'h-point', 'h-label', 'h-country', 'h-country-pt',
            ...(D.contexts || []).filter(c => ctxData[c.name]).map(c => `ctx-${c.name}-fill`),
            ...(D.layers || []).filter(a => arData[a.id]).flatMap(a => [`ar-${a.id}-fill`, `ar-${a.id}-edge`, `ar-${a.id}-pt`])];
}

/* L1: an archive layer, quiet and in the text colour so it reads apart from the entries; a feature picked is outlined in the accent */
function addArchive(map, C, a) {
    const S = 'ar-' + a.id, line = ['!', POINT];
    map.addSource(S, {type: 'geojson', data: arData[a.id]});
    map.addLayer({id: S + '-fill', type: 'fill', source: S, filter: AREA, paint: {'fill-color': C.text, 'fill-opacity': 0.06}});
    map.addLayer({id: S + '-edge', type: 'line', source: S, filter: line, paint: {'line-color': C.text, 'line-opacity': 0.55, 'line-width': 1.2}});
    map.addLayer({id: S + '-pt', type: 'circle', source: S, filter: POINT,
        paint: {'circle-radius': 3.5, 'circle-color': C.text, 'circle-opacity': 0.6, 'circle-stroke-color': C.bg, 'circle-stroke-width': 1}});
    map.addLayer({id: S + '-sel', type: 'line', source: S, filter: ['all', line, NO_ID], paint: {'line-color': C.accent, 'line-width': 2.4}});
    map.addLayer({id: S + '-selpt', type: 'circle', source: S, filter: ['all', POINT, NO_ID],
        paint: {'circle-radius': 8, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': C.accent, 'circle-stroke-width': 2.5}});
}

/* L1: a level of the register (boundaries as faint lines with their names, towns as points), drawn from what was fetched for the view */
function addReference(map, C, lv) {
    const S = 'ref-' + lv, none = {visibility: 'none'};
    map.addSource(S, {type: 'geojson', data: refData[lv] || EMPTY});
    const text = {'text-field': ['get', 'n'], 'text-font': ['Noto Sans Medium'], 'text-size': 10.5, 'text-optional': true, 'text-max-width': 8, visibility: 'none'};
    const paint = {'text-color': C.text, 'text-opacity': 0.7, 'text-halo-color': C.bg, 'text-halo-width': 1.3};
    if (lv === 'settlement') {
        map.addLayer({id: S + '-pt', type: 'circle', source: S, layout: none,
            paint: {'circle-radius': 2.6, 'circle-color': C.text, 'circle-opacity': 0.6, 'circle-stroke-color': C.bg, 'circle-stroke-width': 0.8}});
        map.addLayer({id: S + '-label', type: 'symbol', source: S, layout: {...text, 'text-anchor': 'top', 'text-offset': [0, 0.6]}, paint});
        return;
    }
    map.addLayer({id: S + '-edge', type: 'line', source: S, layout: none,
        paint: {'line-color': C.text, 'line-opacity': lv === 'adm1' ? 0.45 : 0.3, 'line-width': lv === 'adm1' ? 1 : 0.7, ...(lv === 'adm2' ? {'line-dasharray': [3, 2]} : {})}});
    map.addLayer({id: S + '-label', type: 'symbol', source: S, layout: text, paint});
}

function boundsOf(D, body, only) {
    let w = 180, s = 90, e = -180, n = -90, any = false;
    const walk = c => typeof c[0] === 'number' ? (w = Math.min(w, c[0]), e = Math.max(e, c[0]),
        s = Math.min(s, c[1]), n = Math.max(n, c[1]), any = true) : c.forEach(walk);
    for (const f of only ? [] : D.features.features) if (!body || f.properties.e === body) walk(f.geometry.coordinates);
    for (const [cc, x] of Object.entries(D.countries))
        if (only ? cc === only : !body || x.e.includes(body)) walk(countryBox(cc, x));
    return any ? [[w, s], [e, n]] : null;
}

/* a country's extent: its outline's, unless the outline crosses the antimeridian (then its label point) */
function countryBox(cc, x) {
    const g = outline[cc];
    if (!g) return x.at;
    let w = 180, s = 90, e = -180, n = -90;
    const walk = c => typeof c[0] === 'number' ? (w = Math.min(w, c[0]), e = Math.max(e, c[0]),
        s = Math.min(s, c[1]), n = Math.max(n, c[1])) : c.forEach(walk);
    walk(g.coordinates);
    return e - w > 180 ? x.at : [[w, s], [e, n]];
}

function fit(map, box, maxZoom = 16) {
    if (!box) return;
    const [[w, s], [e, n]] = box;
    if (w === e && s === n) map.jumpTo({center: [w, s], zoom: Math.min(maxZoom, 13)});
    else map.fitBounds(box, {padding: 80, maxZoom, duration: 0});
}


async function main() {
    const el = document.getElementById('geomap-data'), stage = document.getElementById('geomap-stage');
    if (!el || !stage) return;
    const D = JSON.parse(el.textContent), E = D.entities;
    const [ml, bm, outl] = await Promise.all([import(D.vendor + '/maplibre-gl.mjs'), import(D.vendor + '/basemaps.mjs'),
        D.outlines ? fetch(D.outlines).then(r => r.ok ? r.json() : null).catch(err => (console.warn('map:', err), null)) : null]);
    for (const f of outl?.features || []) {
        if (f.properties.cc && D.countries[f.properties.cc]) outline[f.properties.cc] = f.geometry;
        if (f.properties.d) disputed.features.push({type: 'Feature', geometry: f.geometry, properties: {}});
    }
    await Promise.all((D.contexts || []).map(async c => {
        ctxData[c.name] = await fetch(c.url).then(r => r.ok ? r.json() : null).catch(err => (console.warn('map:', err), null));
    }));
    const loadArchive = async a => {
        const fc = await fetch(a.url).then(r => r.ok ? r.json() : null).catch(err => (console.warn('map:', err), null));
        if (fc) { fc.features.forEach((f, i) => { f.id = i; }); arData[a.id] = fc; }
    };
    await Promise.all((D.layers || []).map(loadArchive));
    const page = b => D.page.replace('{}', encodeURIComponent(b));
    const box = D.bbox ? [[D.bbox[0], D.bbox[1]], [D.bbox[2], D.bbox[3]]] : null;
    const map = new ml.Map({container: stage, style: style(D, bm), attributionControl: {compact: true},
                            bounds: box || undefined, fitBoundsOptions: {padding: 80, maxZoom: 13},
                            center: box ? undefined : [20, 25], zoom: box ? undefined : 1.6,
                            maxZoom: 19, dragRotate: false, pitchWithRotate: false});
    map.addControl(new ml.NavigationControl({showCompass: false}), 'top-left');
    map.addControl(new ml.ScaleControl({unit: 'metric'}), 'bottom-right');           // the bottom left is the action button's (act.js)
    map.touchZoomRotate.disableRotation();
    map.on('error', ev => console.warn('map:', ev.error));

    let selected = null, layers = [], hidden = new Set();
    /* an entry known only by its country: a national body is drawn there, the others start hidden */
    const ONLY = {nat: true, other: false};
    let only = {...ONLY};
    try { only = {...ONLY, ...JSON.parse(sessionStorage.getItem('hydra-map-only') || '{}')}; } catch {}
    const onlyKind = b => E[b] && !E[b].sit.length && E[b].cc.length ? (E[b].nat ? 'nat' : 'other') : null;
    const chip = (label, n, pressed, onclick) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('aria-pressed', String(pressed));
        b.append(label);
        if (n != null) b.append(Object.assign(document.createElement('small'), {textContent: n.toLocaleString()}));
        b.onclick = onclick;
        return b;
    };
    const section = (title, chips) => {
        const s = document.createElement('section');
        s.className = 'rp-set';
        const h = document.createElement('h3');
        h.append(title);
        const c = Object.assign(document.createElement('div'), {className: 'rp-chips'});
        c.append(...chips);
        s.append(h, c);
        return s;
    };
    const placed = f => f.asp.some(a => a.fill.some(x => !x.d)) ? 1 : 0;           /* entries with a place of their own first */
    const countOnly = k => Object.keys(E).filter(b => onlyKind(b) === k).length;
    const saveOnly = () => { try { sessionStorage.setItem('hydra-map-only', JSON.stringify(only)); } catch {} };
    const sync = () => {
        hidden = new Set(Object.keys(D.nodes).filter(b => !side.shows(b) || (onlyKind(b) && !only[onlyKind(b)])));
    };
    function restyleBase() {
        if (!map.isStyleLoaded()) return;
        for (const l of map.getStyle().layers) {
            if (!l.source || l.source === 'protomaps') map.setLayoutProperty(l.id, 'visibility', basemapLayers.on(l.id) ? 'visible' : 'none');
        }
    }
    function flipOnly(k) {
        only[k] = !only[k];
        saveOnly();
        side.redraw();
        sync();
        paintFilter();
        if (selected?.cc && !selected.e) selectCountry(selected.cc);
    }
    /* L1: the Layers tab, beside Features, Filter and Selected (HydraSide runs the tabs it finds) */
    const aside = document.querySelector('.vside'), lpane = document.createElement('div');
    for (const [k, v] of Object.entries({class: 'vs-pane vs-lay', 'data-pane': 'layers', role: 'tabpanel', hidden: ''})) lpane.setAttribute(k, v);
    aside.querySelector('.vs-pane[data-pane=sel]').before(lpane);
    const ltab = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Layers'});
    for (const [k, v] of Object.entries({role: 'tab', 'data-tab': 'layers', 'aria-selected': 'false'})) ltab.setAttribute(k, v);
    aside.querySelector('.vs-tabs [data-tab=sel]').before(ltab);
    window.HydraView?.preset('hydra-map', D.sets);                       // ?c=: the address beats the filter kept
    const side = window.HydraSide({
        el: document.querySelector('.vside'), key: 'hydra-map', nodes: D.nodes, links: [],
        sets: D.sets, conf: D.conf, colour: () => '',
        extra: () => [
            section('Known only by a country', [
                chip('National bodies', countOnly('nat'), only.nat, () => flipOnly('nat')),
                chip('Others', countOnly('other'), only.other, () => flipOnly('other'))])],
        onchange: () => { sync(); paintFilter(); if (selected?.cc && !selected.e) selectCountry(selected.cc); },
        onreset: () => { only = {...ONLY}; saveOnly(); },
        title: b => E[b]?.t, onclose: () => { selected = null; paintSelection(); history.replaceState(null, '', location.pathname + location.search); },
        /* the entries themselves, drawn or known by a country: never the countries as rows of their own */
        features: () => Object.entries(E).filter(([b]) => !hidden.has(b)).map(([b, x]) => ({
            b, t: x.t, s: D.nodes[b]?.s, k: x.k, asp: x.asp,
            at: x.asp.flatMap(a => a.fill.map(f => f.lt)).concat(x.cc.map(c => D.countries[c]?.t || c)).join(' ')}))
            .sort((a, b) => placed(b) - placed(a) || a.t.localeCompare(b.t)),
        aspects: {edit: !!D.edit, icon: D.roleIcons, label: D.roles, flag: D.flags,
                  onchip: (b, r, f) => openAspect(b, r, f), onstar: (b, r, f) => star(b, f), onadd: b => openAdd(b), onnew: D.draw ? b => openDraw({add: b}) : null},
        onfeature: (f, o) => selectEntity(f.b, true, !o?.list),
        pick: b => { if (!E[b]) return false; selectEntity(b, true); },
    });
    sync();
    side.redraw();                                  /* the Features list, now that what the filter hides is known */
    const countryData = () => {
        const n = Object.fromEntries(Object.entries(D.countries).map(([cc, x]) => [cc, x.e.filter(b => !hidden.has(b)).length]));
        return {type: 'FeatureCollection', features: Object.entries(D.countries).map(([cc, x]) => ({
            type: 'Feature', geometry: outline[cc] || {type: 'Point', coordinates: x.at},
            properties: {cc, t: x.t, n: n[cc]}}))};
    };
    const base = {};
    function paintFilter() {
        if (!layers.length) return;
        const f = hidden.size ? ['!', ['in', ['get', 'e'], ['literal', [...hidden]]]] : null;
        for (const id of layers) {
            if (!id.startsWith('h-') || id.startsWith('h-country')) continue;
            map.setFilter(id, f && base[id] ? ['all', base[id], f] : f || base[id] || null);
        }
        map.getSource('hydra-countries').setData(countryData());
    }
    function paintSelection() {
        if (!layers.length) return;
        const b = selected?.e || '', cc = selected?.cc || '';
        for (const c of D.contexts || []) if (map.getLayer(`ctx-${c.name}-sel`)) map.setFilter(`ctx-${c.name}-sel`, ['==', ['get', 'k'], selected?.ctx || '']);
        for (const a of D.layers || []) if (map.getLayer(`ar-${a.id}-sel`)) {
            const at = selected?.ar?.id === a.id ? ['==', ['id'], selected.ar.i] : NO_ID;
            map.setFilter(`ar-${a.id}-sel`, ['all', ['!', POINT], at]);
            map.setFilter(`ar-${a.id}-selpt`, ['all', POINT, at]);
        }
        map.setFilter('h-sel-area', ['all', ['!', POINT], ['==', ['get', 'e'], b]]);
        map.setFilter('h-sel-point', ['all', POINT, ['==', ['get', 'e'], b]]);
        map.setFilter('h-sel-country', ['all', ['!', POINT], ['==', ['get', 'cc'], cc]]);
        map.setFilter('h-sel-country-pt', ['all', POINT, ['==', ['get', 'cc'], cc]]);
    }
    /* Move and Edit shape: whenever the entry's place on the map is a point or a shape (not a register country or region) */
    function moveActs(b) {
        if (!D.draw) return [];
        const fs = D.features.features.filter(f => f.properties.e === b && f.properties.p && f.properties.mv);
        if (!fs.length) return [];
        const own = fs.filter(f => f.properties.mv === 'own');
        if (own.length)
            return [{icon: 'move', label: 'Move', onclick: () => openDraw({edit: b, move: true})},
                    ...(own.some(f => !/Point/.test(f.geometry.type)) ? [{icon: 'target', label: 'Edit shape', onclick: () => openDraw({edit: b})}] : [])];
        const loc = fs[0].properties.loc, here = fs.filter(f => f.properties.loc === loc), role = here[0].properties.r;
        const fill = E[b].asp.flatMap(a => a.fill.map(f => ({...f, r: a.r}))).find(f => f.loc === loc && f.r === role);
        const geoms = here.map(f => f.properties.mv === 'pt' ? {type: 'Point', coordinates: f.properties.at} : f.geometry);
        return [{icon: 'move', label: 'Move', onclick: () => openDraw({edit: b, move: true, copy: {loc, role, rec: fill?.rec, geoms}})}];
    }
    /* a plain click on a name in the column selects it there; a ctrl, shift or middle click opens its page */
    const plain = e => e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey;
    const role = r => D.roles[r] || r;
    const span = x => x.f || x.to ? `${x.f || '…'}–${x.to || ''}` : '';
    const pickRow = b => ({b, t: E[b].t, s: D.nodes[b]?.s, href: page(b),
                           onclick: ev => { if (plain(ev)) { ev.preventDefault(); selectEntity(b, true); } }});
    function selectEntity(b, fly = false, stay = false) {
        const x = E[b];
        if (!x) return;
        closePicker();
        selected = {e: b, cc: x.cc[0] || ''};
        paintSelection();
        const places = x.sit.map(s => ({t: s.self ? x.t : s.lt, s: 'Place',
                                        note: [role(s.r), s.p ? 'primary' : '', span(s)].filter(Boolean).join(' · ')}));
        const countries = x.cc.map(c => ({t: D.countries[c]?.t || c, s: 'Place', href: '#',
                                          onclick: ev => { ev.preventDefault(); selectCountry(c); fit(map, boundsOf(D, null, c), 7); }}));
        const home = x.asp.some(a => a.r === 'home');
        side.card({b, t: x.t, k: x.k, s: D.nodes[b]?.s, asp: x.asp.length ? x.asp : null,
                   acts: [{icon: 'zoom-in', label: 'Zoom to it', onclick: () => fit(map, boundsOf(D, b), 17)}],
                   moves: moveActs(b),
                   groups: [...(x.asp.length ? [] : [{label: 'Places', rows: places}]),
                            ...(home ? [] : [{label: 'Country', rows: countries}])]}, {stay});
        if (fly) fit(map, boundsOf(D, b), x.sit.length ? 17 : 5);
        if (location.hash.slice(1) !== b) history.replaceState(null, '', '#' + b);
    }

    /* ---- an entry's places, one aspect at a time: the chip's picker over the local register ---- */
    const enc = encodeURIComponent;
    const J = url => fetch(url).then(r => r.json().then(j => r.ok ? j : Promise.reject(new Error(j.error || r.status))));
    const post = (route, data) => fetch(route, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(data)})
        .then(r => r.json().catch(() => ({})).then(j => r.ok ? j : Promise.reject(new Error(j.error || r.status))));
    const lv = l => D.levels[l] || '';
    const firstFill = (b, r) => (E[b].asp.find(a => a.r === r)?.fill || [])[0];
    const asBox = bx => bx ? [[bx[0], bx[1]], [bx[2], bx[3]]] : null;
    let pick = null, pointMode = false, marker = null;
    const shapeOf = new Map();
    function fly(bx, at) {
        if (!bx) return;
        if (bx[2] - bx[0] > 180 && at) map.flyTo({center: at, zoom: 3.2, duration: 700});          /* crosses the antimeridian: its label point */
        else if (bx[0] === bx[2] && bx[1] === bx[3]) map.flyTo({center: [bx[0], bx[1]], zoom: 11, duration: 700});
        else map.fitBounds(asBox(bx), {padding: 80, maxZoom: 12, duration: 700});
    }
    async function peek(key, flyTo = false) {
        let g = null;
        if (key) {
            if (!shapeOf.has(key)) shapeOf.set(key, J('/geo/shape?key=' + enc(key)).catch(() => null));
            g = await shapeOf.get(key);
        }
        if (g && flyTo) {
            let w = 180, s = 90, e = -180, n = -90;
            const walk = c => typeof c[0] === 'number' ? (w = Math.min(w, c[0]), e = Math.max(e, c[0]), s = Math.min(s, c[1]), n = Math.max(n, c[1])) : c.forEach(walk);
            walk(g.coordinates);
            fly([w, s, e, n]);
        }
        peekFc = {type: 'FeatureCollection', features: g ? [{type: 'Feature', geometry: g, properties: {}}] : []};
        map.getSource('hydra-peek')?.setData(peekFc);
    }
    function endPoint() {
        pointMode = false;
        map.getCanvas().style.cursor = '';
    }
    function closePicker() {
        pick = null;
        endPoint();
        marker?.remove();
        marker = null;
        sheetOff();
        if (peekFc.features.length) peek(null);
    }
    /* the picker is a window beside the action button, at the bottom left (act.js): it slides up, and back down */
    function sheetOn(el) { window.HydraAct.dock(el); }
    function sheetOff() { for (const el of window.HydraAct.docked()) if (!el.classList.contains('gdraw')) window.HydraAct.undock(el); }
    const closeBtn = () => Object.assign(side.mk('button', {type: 'button', class: 'sc-act', 'aria-label': 'Close', title: 'Close'}, side.icon('x')), {onclick: closePicker});
    /* a chip, from the Features list or Selected: the entry selected, the map flown there, the picker opened */
    function openAspect(b, r, f) {
        if (selected?.e !== b) selectEntity(b, false, false); else side.tab('sel');
        if (f?.k) J('/geo/within?key=' + enc(f.k)).then(d => d.box && fly(d.box, d.at)).catch(() => {});
        else { const bx = boundsOf(D, b); if (bx) map.fitBounds(bx, {padding: 80, maxZoom: 12, duration: 700}); }
        if (D.edit) openPicker(b, r, f);
    }
    function openAdd(b) {
        if (selected?.e !== b) selectEntity(b, false, false); else side.tab('sel');
        closePicker();
        const have = new Set(E[b].asp.filter(a => a.fill.length).map(a => a.r));
        const el = side.mk('section', {class: 'gpick'},
            side.mk('div', {class: 'gp-head'}, side.mk('b', {}, 'Add an aspect'), side.mk('span', {class: 'grow'}), closeBtn()),
            side.mk('ul', {class: 'gp-roles'}, ...Object.entries(D.roles).filter(([r]) => r !== 'label').sort((a, c) => a[1].localeCompare(c[1])).map(([r, label]) =>
                side.mk('li', {}, Object.assign(side.mk('button', {type: 'button', class: 'gp-role' + (have.has(r) ? ' have' : '')}, side.icon(D.roleIcons[r] || 'map-pin'), label),
                                                 {onclick: () => openPicker(b, r, null)})))));
        sheetOn(el);
    }
    async function openPicker(b, r, f) {
        closePicker();
        const home = firstFill(b, 'home');
        const mine = pick = {b, r, f, key: f?.k || (r === 'home' || r === 'posting' ? '' : home?.k || (E[b].cc[0] ? 'iso3166:' + E[b].cc[0].toUpperCase() : '')), data: null, q: '', prev: null, err: null, busy: false, sug: []};
        mine.input = side.mk('input', {type: 'search', class: 'gp-q', placeholder: 'Find a place…', 'aria-label': 'Find a place'});
        let typing;
        mine.input.oninput = () => { clearTimeout(typing); typing = setTimeout(() => load(mine.key, mine.input.value.trim()), 200); };
        mine.el = side.mk('section', {class: 'gpick', 'data-r': r});
        sheetOn(mine.el);
        if (!f) J(`/geo/aspects/${enc(b)}.json`).then(d => { if (pick === mine) { mine.sug = d.aspects.find(a => a.role === r)?.candidates || []; draw(); } }).catch(() => {});
        draw();
        await load(mine.key, '', !f);
    }
    async function load(key, q = '', quiet = false) {
        const mine = pick;
        if (!mine) return;
        try {
            const d = await J(`/geo/within?key=${enc(key)}&q=${enc(q)}`);
            if (pick !== mine) return;
            if (!q && d.level === 'settlement' && d.up.length) return load(d.up[d.up.length - 1].key, '', quiet);    /* a town holds nothing: its district */
            Object.assign(mine, {key: d.key, data: d, q, err: null});
            if (!quiet && !q && d.box) fly(d.box, d.at);
            peek(d.key || null);
        } catch (e) { mine.err = e.message; }
        draw();
    }
    function preview(loc) {
        const mine = pick;
        mine.loc = loc;
        if (loc.register) peek(loc.register, true);
        post('/geo/site', {entity: mine.b, role: mine.r, ...loc, replace: mine.f?.rec || null})
            .then(p => { mine.prev = p; mine.err = null; }).catch(e => { mine.prev = null; mine.err = e.message; }).finally(() => pick === mine && draw());
    }
    function save() {
        const mine = pick;
        mine.busy = true;
        draw();
        post('/geo/site', {entity: mine.b, role: mine.r, ...mine.loc, replace: mine.f?.rec || null, confirm: true})
            .then(() => location.reload()).catch(e => { mine.busy = false; mine.err = e.message; draw(); });
    }
    function star(b, f) {
        post('/geo/primary', {entity: b, locations: f.p ? 'auto' : [f.loc], confirm: true}).then(() => location.reload())
            .catch(e => { if (selected?.e !== b) selectEntity(b); document.querySelector('.vs-sel .gc-places')?.append(side.mk('p', {class: 'gp-err'}, e.message)); });
    }
    const fill = (el, ...kids) => el.replaceChildren(...kids.filter(Boolean));
    function draw() {
        const p = pick;
        if (!p?.el) return;
        const d = p.data, mk = side.mk, label = D.roles[p.r] || p.r;
        const row = c => mk('li', {class: 'gp-row'},
            Object.assign(mk('button', {type: 'button', class: 'gp-pick', title: `Use ${c.name}`}, mk('span', {class: 'gp-n'}, c.name), mk('small', {}, lv(c.level))),
                          {onclick: () => preview({register: c.key}), onmouseenter: () => peek(c.key), onmouseleave: () => peek(p.key || null)}),
            c.level === 'settlement' ? null : Object.assign(mk('button', {type: 'button', class: 'gp-in', 'aria-label': `Places inside ${c.name}`, title: `Inside ${c.name}`}, '›'),
                                                           {onclick: () => { p.input.value = ''; load(c.key); if (c.box) fly(c.box); }}));
        const crumbs = d ? [{key: '', name: 'World'}, ...d.up, ...(d.key ? [{key: d.key, name: d.name, here: true}] : [])] : [];
        const head = mk('div', {class: 'gp-head'}, side.icon(D.roleIcons[p.r] || 'map-pin'), mk('b', {}, label), mk('span', {class: 'grow'}), closeBtn());
        if (p.prev) {
            fill(p.el, head, mk('ul', {class: 'gp-lines'}, ...p.prev.lines.map(t => mk('li', {}, t)), ...p.prev.warnings.map(t => mk('li', {class: 'warn'}, t))),
                p.err ? mk('p', {class: 'gp-err'}, p.err) : null,
                mk('div', {class: 'gp-foot'}, Object.assign(mk('button', {type: 'button', class: 'gp-save', disabled: p.busy ? '' : null}, 'Save'), {onclick: save}),
                   Object.assign(mk('button', {type: 'button', class: 'gp-back'}, 'Back'), {onclick: () => { p.prev = null; p.err = null; peek(p.key || null); draw(); }})));
            return;
        }
        const sug = p.q ? [] : p.sug, sugKeys = new Set(sug.map(c => c.key));
        fill(p.el, head,
            d ? mk('nav', {class: 'gp-crumb', 'aria-label': 'Where you are'}, ...crumbs.flatMap((c, i) => [i ? mk('span', {class: 'gp-sep'}, '›') : null,
                c.here ? mk('b', {}, c.name) : Object.assign(mk('button', {type: 'button'}, c.name), {onclick: () => { p.input.value = ''; load(c.key); }})])) : null,
            sug.length ? mk('h5', {class: 'gp-label'}, 'Suggested') : null,
            sug.length ? mk('ul', {class: 'gp-list gp-sug'}, ...sug.map(row)) : null,
            p.input,
            d ? mk('ul', {class: 'gp-list'},
                ...(d.key && !p.q && (!p.f || p.f.k !== d.key) ? [mk('li', {class: 'gp-row gp-self'},
                    Object.assign(mk('button', {type: 'button', class: 'gp-pick', title: `Use ${d.name}`}, mk('span', {class: 'gp-n'}, d.name), mk('small', {}, lv(d.level))),
                                  {onclick: () => preview({register: d.key})}))] : []),
                ...d.places.filter(c => !sugKeys.has(c.key)).map(row)) : null,
            p.err ? mk('p', {class: 'gp-err'}, p.err) : null,
            mk('div', {class: 'gp-foot'}, Object.assign(mk('button', {type: 'button', class: 'gp-point', 'aria-pressed': String(pointMode)}, side.icon('crosshair'), 'A point here'),
                {onclick: () => { pointMode = !pointMode; map.getCanvas().style.cursor = pointMode ? 'crosshair' : ''; draw(); }})));
    }
    /* ---- the Feature chip, Move and Edit shape: drawing, in geodraw.js (terra-draw), loaded when first wanted ---- */
    let drawing = null;
    async function openDraw(opts = {}) {
        drawing?.close?.(false);
        closePicker();
        drawing = {pending: true};
        const ctx = {map, ml, D, side, J, post, colours,
                     done: () => { drawing = null; paintFilter(); paintSelection(); },
                     hide: (fbs, ent) => {                           /* the shapes being redrawn are not also drawn as they were, nor their label */
                         const gone = ent ? ['!', ['==', ['get', 'e'], ent]] : ['!', ['in', ['get', 'f'], ['literal', fbs]]];
                         for (const id of ['h-fill', 'h-edge', 'h-edge-dash', 'h-line', 'h-point'])
                             map.setFilter(id, base[id] ? ['all', base[id], gone] : gone);
                         const lab = ['!', ['==', ['get', 'e'], opts.edit || '']];
                         map.setFilter('h-label', base['h-label'] ? ['all', base['h-label'], lab] : lab);
                         map.setFilter('h-sel-area', NONE);
                         map.setFilter('h-sel-point', NONE);
                     }};
        try { drawing = await (await import('/geo/geodraw.js')).open(ctx, opts); }
        catch (err) { console.warn('draw:', err); drawing = null; }
    }
    /* a country: its entries by kind */
    function selectCountry(cc) {
        const x = D.countries[cc];
        selected = {e: '', cc};
        paintSelection();
        const kinds = {};
        for (const b of x.e) if (!hidden.has(b)) (kinds[E[b].k] ??= []).push(b);
        const order = Object.entries(kinds).sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
        side.card({t: x.t, k: 'Country', s: 'Place',
                   acts: [{icon: 'zoom-in', label: 'Zoom to it', onclick: () => fit(map, boundsOf(D, null, cc), 7)}],
                   groups: order.map(([k, bs]) => ({label: k, rows: bs.sort((a, b) => E[a].t.localeCompare(E[b].t)).map(pickRow)}))});
    }
    /* B4: a place of a geographic context: its kind, what it lies in and what lies in it (from the same layers) */
    function selectContext(p) {
        selected = {e: '', cc: '', ctx: p.k};
        paintSelection();
        const all = (D.contexts || []).flatMap(c => (ctxData[c.name]?.features || []).map(f => f.properties));
        const kin = all.filter(q => q.k !== p.k);
        const inside = p.l === 'adm1' ? kin.filter(q => q.l === 'adm2' && q.up === p.k) : [];
        const up = kin.find(q => q.k === p.up), pick = q => ({t: q.n, s: 'Place', href: '#', onclick: ev => { ev.preventDefault(); selectContext(q); }});
        side.card({t: p.n, k: p.t ? p.t[0].toUpperCase() + p.t.slice(1) : 'Place', s: 'Place',
                   groups: [{label: 'In', rows: up ? [pick(up)] : []},
                            {label: 'Districts', rows: inside.sort((a, b) => a.n.localeCompare(b.n)).map(pick)}]});
    }
    function clear() {
        closePicker();
        selected = null;
        paintSelection();
        side.clear();
        history.replaceState(null, '', location.pathname + location.search);
    }

    /* ---- the Layers tab: one list of what is drawn, top to bottom as it is drawn, like a paint program's layers: a checkbox
       shows or hides a row, dragging it moves it; the basemap's parts close the list (shown or hidden, never moved) ---- */
    const TOP = ['h-peek-fill', 'h-peek-line', 'h-peek-pt'];                 /* the picker's place stays over everything */
    const LKEY = 'hydra-map-layers';
    let kept = {on: {}, order: []};
    try { const j = JSON.parse(hydraPrefs.get(LKEY) || '{}'); if (j && typeof j === 'object') kept = {on: j.on || {}, order: Array.isArray(j.order) ? j.order : []}; } catch {}
    const keepLayers = () => { try { hydraPrefs.set(LKEY, JSON.stringify(kept)); } catch {} };
    let rows = [];
    const isOn = r => kept.on[r.id] ?? r.sec !== 'reference';
    function buildRows() {
        const all = [                                        /* the entries are not a row: always on top, the Filter says which */
            ...(Object.keys(D.countries).length || outl ? [{id: 'countries', sec: 'countries', label: 'Countries',
                ids: ['h-country', 'h-country-edge', 'h-hover-country', 'h-country-pt', 'h-sel-country', 'h-sel-country-pt']}] : []),
            ...(disputed.features.length ? [{id: 'disputed', sec: 'countries', label: 'Disputed areas', ids: ['h-disputed', 'h-disputed-edge']}] : []),
            ...(D.contexts || []).filter(c => ctxData[c.name]).map(c => ({id: 'ctx-' + c.name, sec: 'contexts', label: c.label,
                tip: [c.package, c.attribution].filter(Boolean).join(' · '), ids: ['fill', 'edge', 'sel'].map(k => `ctx-${c.name}-${k}`)})),
            ...(D.reference || []).map(r => ({id: 'ref-' + r.id, sec: 'reference', lv: r.id, z: r.z, label: r.label, tip: r.tip,
                ids: r.id === 'settlement' ? ['ref-settlement-pt', 'ref-settlement-label'] : [`ref-${r.id}-edge`, `ref-${r.id}-label`]})),
            ...(D.layers || []).filter(a => arData[a.id]).map(a => ({id: 'ar-' + a.id, sec: 'archive', a, label: a.name,
                tip: [a.attribution, a.licence].filter(Boolean).join(' · '), ids: ['fill', 'edge', 'pt', 'sel', 'selpt'].map(k => `ar-${a.id}-${k}`)}))];
        const rank = r => kept.order.includes(r.id) ? kept.order.indexOf(r.id) : 1e3 + all.indexOf(r);
        rows = all.sort((a, b) => rank(a) - rank(b));
    }
    /* the real layer order: the last row of the list is drawn first, over the basemap; the picker's place last */
    const ENTRIES = ['h-fill', 'h-edge', 'h-edge-dash', 'h-line', 'h-point', 'h-sel-area', 'h-sel-point', 'h-label'];
    function orderMap() {
        for (const id of [...[...rows].reverse().flatMap(r => r.ids), ...ENTRIES, ...TOP]) if (map.getLayer(id)) map.moveLayer(id);
    }
    function showRow(r) {
        for (const id of r.ids) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', isOn(r) ? 'visible' : 'none');
    }
    function applyLayers() {                                 /* after the overlay is laid, and again after a restyle */
        for (const r of rows) showRow(r);
        orderMap();
        loadRef(true);
    }
    function flipRow(r) {
        kept.on[r.id] = !isOn(r);
        keepLayers();
        showRow(r);
        if (r.sec === 'reference') loadRef(true);
        drawLayers();
    }
    function moveTo(id, before) {                            /* drop row `id` above row `before` (null: at the end) */
        const ids = rows.map(r => r.id).filter(x => x !== id);
        ids.splice(before ? ids.indexOf(before) : ids.length, 0, id);
        kept.order = ids;
        keepLayers();
        buildRows();
        orderMap();
        drawLayers();
    }
    const ckbox = (on, label, onchange, tip) => {
        const inp = side.mk('input', {type: 'checkbox', 'aria-label': label});
        inp.checked = on;
        inp.onchange = onchange;
        return side.mk('label', {class: 'ly-cb', title: tip || label}, inp, side.mk('span', {}, label));
    };
    let dragId = null;
    function rowEl(r) {
        const el = side.mk('li', {class: 'ly-row' + (isOn(r) ? '' : ' off'), 'data-id': r.id, draggable: 'true'},
            side.mk('span', {class: 'ly-grip', 'aria-hidden': 'true'}, side.icon('grip-vertical')),
            ckbox(isOn(r), r.label, () => flipRow(r), r.tip));
        el.ondragstart = ev => { dragId = r.id; el.classList.add('dragging'); ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', r.id); };
        el.ondragend = () => { dragId = null; el.classList.remove('dragging'); lpane.querySelectorAll('.ly-row').forEach(x => x.classList.remove('drop-above', 'drop-below')); };
        el.ondragover = ev => {
            if (!dragId || dragId === r.id) return;
            ev.preventDefault();
            const b = el.getBoundingClientRect(), below = ev.clientY > b.top + b.height / 2;
            el.classList.toggle('drop-above', !below); el.classList.toggle('drop-below', below);
        };
        el.ondragleave = () => el.classList.remove('drop-above', 'drop-below');
        el.ondrop = ev => {
            ev.preventDefault();
            if (!dragId || dragId === r.id) return;
            const below = el.classList.contains('drop-below'), i = rows.findIndex(x => x.id === r.id);
            moveTo(dragId, below ? rows[i + 1]?.id ?? null : r.id);
        };
        el.onkeydown = ev => {                               /* Alt+arrow moves the focused row */
            if (!ev.altKey || !['ArrowUp', 'ArrowDown'].includes(ev.key)) return;
            ev.preventDefault();
            const i = rows.findIndex(x => x.id === r.id), j = i + (ev.key === 'ArrowUp' ? -1 : 2);
            if (j < 0 || j > rows.length) return;
            moveTo(r.id, rows[j]?.id ?? null);
            lpane.querySelector(`[data-id="${r.id}"] input`)?.focus();
        };
        return el;
    }
    /* the archive's own layers by name, in a list to drag; the register's levels and the basemap's parts as icon tiles */
    const REF_ICON = {adm1: 'map', adm2: 'grid-2x2', settlement: 'house'};
    const BASE_ICON = {roads: 'route', rail: 'train-track', air: 'plane', buildings: 'building', land: 'trees', labels: 'type', pois: 'landmark'};
    const tile = (on, label, icon, flip, tip) => Object.assign(side.mk('button', {type: 'button', class: 'ly-tile', 'aria-pressed': String(on),
                                                                                   'aria-label': label, title: tip ? `${label}: ${tip}` : label}, side.icon(icon)), {onclick: flip});
    function drawLayers() {
        const mk = side.mk, named = rows.filter(r => r.sec !== 'reference'), refs = rows.filter(r => r.sec === 'reference');
        lpane.replaceChildren(
            ...(named.length ? [mk('ul', {class: 'ly-list'}, ...named.map(rowEl))] : []),
            ...(refs.length ? [mk('div', {class: 'ly-tiles', role: 'group', 'aria-label': 'Places'}, ...refs.map(r => tile(isOn(r), r.label, REF_ICON[r.lv] || 'map', () => flipRow(r), r.tip)))] : []),
            mk('div', {class: 'ly-tiles', role: 'group', 'aria-label': 'Basemap'}, ...basemapLayers.groups.map(([k, label]) =>
                tile(basemapLayers.state(k), label, BASE_ICON[k] || 'layers', () => { basemapLayers.flip(k); drawLayers(); restyleBase(); }))));
    }
    /* the register's fine levels: only what lies in the view, from a zoom, a request at a time */
    const refGot = {}, refCtl = {};
    let refTimer;
    function loadRef(now) {
        clearTimeout(refTimer);
        refTimer = setTimeout(() => rows.filter(r => r.sec === 'reference').forEach(fetchRef), now ? 0 : 250);
    }
    async function fetchRef(r) {
        const src = map.getSource('ref-' + r.lv), z = map.getZoom();
        if (!src) return;
        const clear = () => { refCtl[r.lv]?.abort(); if (refGot[r.lv] || refData[r.lv]?.features.length) { refGot[r.lv] = null; refData[r.lv] = EMPTY; src.setData(EMPTY); } };
        if (!isOn(r) || z < r.z) return clear();
        const b = map.getBounds(), box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], g = refGot[r.lv];
        if (g && box[0] >= g.box[0] && box[1] >= g.box[1] && box[2] <= g.box[2] && box[3] <= g.box[3] && Math.abs(g.z - z) < 1) return;
        const px = (box[2] - box[0]) * 0.25, py = (box[3] - box[1]) * 0.25;
        const q = [Math.max(-180, box[0] - px), Math.max(-85, box[1] - py), Math.min(180, box[2] + px), Math.min(85, box[3] + py)];
        refCtl[r.lv]?.abort();
        const ctl = refCtl[r.lv] = new AbortController();
        try {
            const res = await fetch(`/geo/ref/${r.lv}.json?bbox=${q.map(x => x.toFixed(4))}&z=${z.toFixed(1)}`, {signal: ctl.signal});
            if (!res.ok) return clear();
            refData[r.lv] = await res.json();
            refGot[r.lv] = {box: q, z};
            map.getSource('ref-' + r.lv)?.setData(refData[r.lv]);
        } catch {}
    }
    const boxOf = g => {
        let w = 180, s = 90, e = -180, n = -90;
        const walk = c => typeof c[0] === 'number' ? (w = Math.min(w, c[0]), e = Math.max(e, c[0]), s = Math.min(s, c[1]), n = Math.max(n, c[1])) : c.forEach(walk);
        walk(g.coordinates);
        return [[w, s], [e, n]];
    };
    /* a feature of an archive layer: its properties, read-only */
    function selectArchive(hit) {
        const a = D.layers.find(x => 'ar-' + x.id === hit.layer.source), f = arData[a.id].features[hit.id], p = f.properties || {};
        selected = {e: '', cc: '', ar: {id: a.id, i: hit.id}};
        paintSelection();
        const title = ['name', 'Name', 'NAME', 'title', 'Title', 'label'].map(k => p[k]).find(v => typeof v === 'string' && v) || a.name;
        const val = v => v !== null && typeof v === 'object' ? JSON.stringify(v) : String(v);
        side.card({t: title, k: a.name, s: 'Place', acts: [{icon: 'zoom-in', label: 'Zoom to it', onclick: () => fit(map, boxOf(f.geometry), 17)}], groups: [],
                   extra: Object.keys(p).length ? [side.mk('dl', {class: 'sc-facts'}, ...Object.entries(p).flatMap(([k, v]) => [side.mk('dt', {}, k), side.mk('dd', {}, val(v))]))] : []});
    }
    buildRows();
    drawLayers();

    /* hydra's layers: on load, and again after the light/dark switch restyles the basemap */
    function paint() {
        layers = overlay(map, D, countryData());
        for (const id of layers) base[id] = map.getFilter(id) ?? null;
        paintFilter();
        paintSelection();
        applyLayers();
    }
    map.on('load', () => {
        map.on('moveend', () => loadRef(false));
        paint();
        map.on('mousemove', 'h-country', ev => map.setFilter('h-hover-country',
            ['all', ['!', POINT], ['==', ['get', 'cc'], ev.features[0].properties.cc]]));
        map.on('mouseleave', 'h-country', () => map.setFilter('h-hover-country', NONE_CC));
        for (const id of layers) {
            map.on('mouseenter', id, () => map.getCanvas().style.cursor = 'pointer');
            map.on('mouseleave', id, () => map.getCanvas().style.cursor = '');
        }
        const V = window.HydraView || {}, want = E[V.focus] ? V.focus : decodeURIComponent(location.hash.slice(1));   // ?focus= beats the #hash
        if (E[want]) {
            selectEntity(want, true);
            const q = new URLSearchParams(location.search);               // the address keeps it as the #hash from here
            q.delete('focus');
            history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q.toString().replace(/%2C/g, ',') : '') + '#' + want);
        }
        else if (outl) fitHome();                          /* the outlines are in: frame the countries, not their label points */
    });
    /* fit-first: the stage settles after the map is made (the desktop shell styles the frame once the page is in): while the
       view is still the home framing, a change of the stage's size frames it again; the map shows once the size holds */
    let homeAt = null, rz;
    function fitHome() {
        fit(map, boundsOf(D), 13);
        homeAt = {c: map.getCenter(), z: map.getZoom()};
    }
    const atHome = () => !homeAt || (Math.abs(map.getZoom() - homeAt.z) < 1e-3 && map.getCenter().distanceTo(homeAt.c) < 1);
    new ResizeObserver(() => { clearTimeout(rz); rz = setTimeout(() => {
        map.resize();
        if (atHome() && !E[decodeURIComponent(location.hash.slice(1))]) fitHome();
        stage.classList.add('fitted');
    }, 120); }).observe(stage);
    setTimeout(() => stage.classList.add('fitted'), 1200);
    /* the topmost thing under the click: an entry drawn inside a country is picked before the country */
    map.on('click', ev => {
        if (drawing) return;                                         /* a drawing in progress takes the clicks (geodraw.js) */
        if (pointMode && pick) {
            marker?.remove();
            marker = new ml.Marker({color: colours().accent}).setLngLat(ev.lngLat).addTo(map);
            endPoint();
            preview({point: [ev.lngLat.lng, ev.lngLat.lat]});
            return;
        }
        const hit = layers.length ? map.queryRenderedFeatures(ev.point, {layers})[0] : null;
        if (hit?.layer.id.startsWith('ar-')) selectArchive(hit);
        else if (hit) hit.properties.cc ? selectCountry(hit.properties.cc) : hit.properties.k !== undefined ? selectContext(hit.properties) : selectEntity(hit.properties.e);
        else if (selected) clear();
    });
    /* a selected point is moved by Alt+drag, or after a long press on it: the same Move, with its preview */
    let hold = null;
    const onSelPoint = pt => selected?.e && layers.length && map.queryRenderedFeatures(pt, {layers: ['h-sel-point']}).length > 0;
    const arm = () => { const m = !drawing && selected?.e ? moveActs(selected.e)[0] : null; if (m) m.onclick(); };
    const stopHold = () => { clearTimeout(hold); hold = null; };
    const startHold = ev => {
        stopHold();
        if (drawing || !onSelPoint(ev.point)) return;
        if (ev.originalEvent.altKey) { ev.preventDefault(); arm(); return; }
        hold = setTimeout(() => { hold = null; arm(); }, 600);
    };
    map.on('mousedown', startHold);
    map.on('touchstart', startHold);
    for (const t of ['mouseup', 'touchend', 'touchcancel', 'dragstart', 'zoomstart']) map.on(t, stopHold);
    map.on('mousemove', ev => { if (hold && !onSelPoint(ev.point)) stopHold(); });
    const look = () => isDark() + '|' + (root.dataset.theme || '');
    let mode = look();
    const restyle = () => {
        if (look() === mode) return;
        mode = look();
        map.once('style.load', paint);
        map.setStyle(style(D, bm), {diff: false});
    };
    new MutationObserver(restyle).observe(root, {attributes: true, attributeFilter: ['data-mode', 'data-theme']});
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', restyle);

    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && drawing?.close) drawing.close(false); else if (ev.key === 'Escape' && pick) { if (pointMode) { endPoint(); draw(); } else closePicker(); } });
    document.getElementById('map-fit').onclick = () => fitHome();
    /* the place tools, in the action button's rail (act.js), where the wiki takes changes: adding and finding a place act on
       the entry selected, else first ask which (the Atlas's entries, by name); Draw draws for it, or a shape of its own */
    const which = (title, then) => b => E[b] ? then(b) : window.HydraAct.choose(title,
        async q => { const w = q.toLocaleLowerCase(); return w.length < 2 ? [] : Object.entries(E).filter(([, x]) => x.t.toLocaleLowerCase().includes(w))
            .sort((a, c) => a[1].t.length - c[1].t.length).slice(0, 12).map(([k, x]) => ({b: k, t: x.t, k: x.k})); },
        k => { selectEntity(k, true, true); then(k); });
    if (D.edit) window.HydraAct.tools([
        {ic: side.icon('map-pin'), label: 'Add a place', onclick: which('Add a place to…', b => openAdd(b))},
        {ic: side.icon('search'), label: 'Find a place', onclick: which('Find a place for…', b => openPicker(b, 'location', null))},
        ...(D.draw ? [{ic: side.icon('target'), label: 'Draw', onclick: b => openDraw(E[b] ? {add: b} : {})}] : [])]);
    window.addEventListener('hashchange', () => {
        const b = decodeURIComponent(location.hash.slice(1));
        if (E[b] && b !== selected?.e) selectEntity(b, true);
    });
}

/* the Labelling page's pop-up map (assets/labelling.js) lays the same basemap */
export {style, colours, fit};

main().catch(err => {
    const s = document.getElementById('geomap-stage');
    if (s) s.replaceChildren(Object.assign(document.createElement('p'), {className: 'meta', textContent: String(err.message || err)}));
});
