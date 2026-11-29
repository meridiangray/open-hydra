/* geomap.js — the Atlas (wiki/geomap.py): this machine's register drawn as the basemap (the geo-tools design: plans/designs/
   geo-tools.js), and over it where the archive's entries are, in hydra's own ink. Nothing on load asks the network.

   The basemap, bottom up: the sea; land and country lines from the register's countries (/geo/register/adm0.json, one
   simplified file); Natural Earth's lakes and rivers (the sea's colour, the great ones from zoom 3, the small ones as you zoom in);
   region lines (dashed, from zoom 3.5) and district lines (from 6), region names in spaced capitals
   (4.4 to 7.2), GeoNames towns in four tiers by population, each from its own zoom, and Natural Earth's roads (major
   highways from 4, the rest from 6), from vector tiles cut on this machine (/geo/atlas, hydra/geo/atlas.py); labels in
   Noto Sans, shipped with hydra (/geo/glyphs). That is the Atlas basemap. The Layers tab's Basemap choice picks another: Streets (Protomaps: roads, rail, land use…, /geo/basemap),
   Satellite (/geo/imagery), Hybrid (the imagery with Protomaps' roads, places and labels over it) or None; only Atlas
   is drawn without the network, and the others are fetched only once picked.

   An entry with a place: a point (a dot in the link colour), a line, an area's outline; an approximate place as the
   ring it stands for, dashed. The archive's own Places that are points: a hollow point. An entry known only by its
   country: the country's outline, washed in the link colour, or a point at its label point when there is no outline.
   The selection and the picker's place are drawn in the accent.
   An entry known only by its country is drawn there when it is a national body (geomap.py `nat`); the others
   start hidden ("Known only by a country" in the column).
   Each entry's places are chips by aspect (home, posting, seat, jurisdiction...): a chip flies the map there and opens a picker
   over the local register (country, region, district, town), or a point clicked on the map; a pick is written as a GeoLink
   (previewed first), a star makes a place the main one.
   The Layers tab holds every switch, all one control (a round icon button, filled when on; kept per browser): the Basemap
   choice, the basemap's own parts (roads, towns, boundaries, labels), the archive's (countries, places) and, last and only
   when the archive has some, the data added to it (Bazaar contexts, GeoJSON layers). The light/dark switch (data-mode on <html>, or the system's) restyles the map in place:
   every colour is set again from PAINT, nothing is reloaded. */
const root = document.documentElement;
const themeMode = () => getComputedStyle(root).getPropertyValue('--theme-mode').trim();     /* a one-mode theme (VS Code) */
const isDark = () => themeMode() ? themeMode() === 'dark'
    : root.dataset.mode === 'dark' || (root.dataset.mode !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
/* the Atlas is always drawn in its one standard style (the geo-tools design map): no theme passes its colours to it; the
   light / dark mode only picks the style's light or dark variant */
const colours = () => {
    const css = getComputedStyle(root), v = (n, d) => css.getPropertyValue('--' + n).trim() || d;
    return {ink: v('link', '#1b5e52'), accent: v('accent', v('warnline', '#c87a4f')), text: v('ink', '#22201d'), bg: v('bg', '#f6ede7'),
            muted: v('muted', '#74675f'),
            bad: v('bad', v('red', '#a8352a')), warn: v('warnline', v('warn', '#c87a4f'))};   /* a place set against its source: rings, stroke only */
};

/* The Atlas's style table (hydra/geo/atlasstyle.py, served at /geo/atlas-style.json): the built-in one, or the installed Bazaar
   package's over it. The only home of the basemap's water, land, roads, rivers and boundaries below:
   {lines: {Atlas layer: {light, dark, width, dash?, opacity?}}, areas: {layer: {light, dark}}, flavour: {mode: {key: colour}}} */
const STYLE = await fetch('/geo/atlas-style.json').then(r => r.ok ? r.json() : Promise.reject(new Error('the Atlas style: ' + r.status)));
const widthOf = id => { const w = STYLE.lines[id].width; return Array.isArray(w) ? ['interpolate', ['linear'], ['zoom'], ...w.flat()] : w; };
const dashOf = id => STYLE.lines[id].dash ? {'line-dasharray': STYLE.lines[id].dash} : {};
const opacityOf = id => STYLE.lines[id].opacity ?? 1;

/* the labels' colours by mode; Protomaps (when turned on) its whole flavour, under the table's colours. In light, land is a shade darker than the page and every line darker
   than the land, so each reads */
const LIGHT = {
    background: '#efe7de', park_a: '#e2e8d3', park_b: '#e2e8d3', wood_a: '#dde4cd', wood_b: '#dde4cd',
    scrub_a: '#e8e8d8', scrub_b: '#e8e8d8', glacier: '#f8f6f3', sand: '#ede2d1', beach: '#ebdfcc', hospital: '#efe2da',
    school: '#efe2da', industrial: '#e9e1d8', military: '#e9e1d8', zoo: '#e2e8d3', aerodrome: '#e8e1d8', pedestrian: '#f6f0e9',
    buildings: '#ddd1c4', pier: '#ddd1c4', runway: '#cfc3b6',
    other: '#ffffff', minor_service: '#ffffff', minor_a: '#ffffff', minor_b: '#ffffff', link: '#fffaf3', major: '#fff6e8',
    highway: '#f7e3c4', railway: '#9c8f84',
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
    background: '#16191b', park_a: '#1a201c', park_b: '#1a201c', wood_a: '#1a1f1b', wood_b: '#1a1f1b',
    buildings: '#202528', pier: '#202528', other: '#24292c', minor_a: '#24292c', minor_b: '#24292c',
    link: '#2a3034', major: '#2e3438', highway: '#343a3e',
    city_label: '#a3a9ad', subplace_label: '#80878b', state_label: '#6f777b', country_label: '#7a8287',
    city_label_halo: '#16191b', subplace_label_halo: '#16191b', state_label_halo: '#16191b',
};

/* every colour the map draws, from the theme as it is now: the basemap's (the design's cv()) and hydra's own */
const cv = () => {
    const dark = isDark(), M = (dark ? DARK : LIGHT), m = dark ? 'dark' : 'light';
    const line = id => STYLE.lines[id][m], area = id => STYLE.areas[id][m];
    return {...colours(), dark, muted: dark ? '#8a9196' : '#74675f', line, area, water: area('water').fill, earth: area('land').fill,
            bound: line('adm0'), region: line('adm1'), district: line('adm2'), city: M.city_label, state: M.state_label, halo: M.city_label_halo};
};
/* the Atlas tiles' version in their url (the browser keeps a tile for a day): raise it when the tiles gain a layer */
const ATLAS_TILES = 3;
/* the towns' tiers (hydra/geo/atlas.py TIERS puts each town in one): the zoom it shows from, its dot and its label */
const TOWNS = [['a', 3, 3.5, 12.5], ['b', 5.2, 3, 11.5], ['c', 7.2, 2.5, 11], ['d', 9.3, 2.2, 10.5]];

/* the register's lines and labels drawn over imagery (Satellite, Hybrid): light lines, white names with a dark halo,
   the same in both themes (the photograph does not change with them) */
const PHOTO = {line2: '#d5d9dc', line1: '#e6e9ea', line0: '#ffffff', text: '#ffffff', halo: '#0e1113'};

/* the map's settings bubble (B110), kept per reader (pages/uiprefs.py): the country shading, the shaded relief. Both start on. */
const mapSwitch = k => { try { return (hydraPrefs.get(k) ?? '') !== '0'; } catch { return true; } };
const setSwitch = (k, on) => { try { hydraPrefs.set(k, on ? '1' : '0'); } catch {} };
/* the relief is drawn on the Hydra basemap only (the tiles' own land would cover it) */
const reliefShown = () => mapSwitch('hydra-map-relief') && basemapChoice.get() === 'atlas';

/* PAINT: the colour of every layer, one place. The theme switch sets these again in place (restyle). B is the basemap
   choice: over imagery the register's own lines and labels are PHOTO's, and None lays hydra's layers on the land's colour */
function PAINT(C, D = {}, B = 'atlas') {
    const onPhoto = B !== 'satellite' && B !== 'hybrid' ? {} : {
        adm2: {'line-color': PHOTO.line2}, adm1: {'line-color': PHOTO.line1}, adm0: {'line-color': PHOTO.line0},
        'road-a': {'line-color': PHOTO.line1}, 'road-b': {'line-color': PHOTO.line2},
        'adm1-lbl': {'text-color': PHOTO.text, 'text-halo-color': PHOTO.halo},
        ...Object.fromEntries(TOWNS.flatMap(([t]) => [[`town-${t}`, {'circle-color': PHOTO.text, 'circle-stroke-color': PHOTO.halo}],
                                                      [`town-${t}-l`, {'text-color': PHOTO.text, 'text-halo-color': PHOTO.halo}]]))};
    const town = Object.fromEntries(TOWNS.flatMap(([t]) => [[`town-${t}`, {'circle-color': C.muted, 'circle-stroke-color': C.earth}],
                                                             [`town-${t}-l`, {'text-color': C.city, 'text-halo-color': C.halo}]]));
    const odd = ['case', ['==', ['get', 'od'], 'w'], C.bad, C.warn];
    return {
        bg: {'background-color': B === 'none' ? C.earth : C.water}, land: {'fill-color': C.earth},
        imagery: {'raster-brightness-max': C.dark ? 0.8 : 1},
        relief: {'raster-opacity': ['interpolate', ['linear'], ['zoom'], 5.5, C.dark ? 0.5 : 0.85, 8, 0],      /* past its tiles' depth the source's pixels show: it fades */
                 'raster-brightness-max': C.dark ? 0.7 : 1, 'raster-saturation': C.dark ? -0.3 : 0},
        adm2: {'line-color': C.district}, adm1: {'line-color': C.region}, adm0: {'line-color': C.bound},
        lake: {'fill-color': C.water}, 'lake-edge': {'line-color': C.area('water').outline || C.region}, 'river-a': {'line-color': C.line('river-a')}, 'river-b': {'line-color': C.line('river-b')},
        'road-a': {'line-color': C.line('road-a')}, 'road-b': {'line-color': C.line('road-b')},
        'adm1-lbl': {'text-color': C.state, 'text-halo-color': C.halo}, ...town,
        'h-country': {'fill-color': C.ink}, 'h-country-edge': {'line-color': C.ink}, 'h-hover-country': {'line-color': C.ink},
        'h-country-pt': {'circle-color': C.ink, 'circle-stroke-color': C.bg},
        'h-disputed': {'fill-color': C.text}, 'h-disputed-edge': {'line-color': C.text},
        ...Object.fromEntries((D.contexts || []).flatMap(c => [[`ctx-${c.name}-fill`, {'fill-color': C.ink}],
            [`ctx-${c.name}-edge`, {'line-color': STYLE.lines[c.name] ? C.line(c.name) : C.ink}], [`ctx-${c.name}-sel`, {'line-color': C.accent}]])),
        ...Object.fromEntries((D.layers || []).flatMap(a => [[`ar-${a.id}-fill`, {'fill-color': C.text}],
            [`ar-${a.id}-edge`, {'line-color': C.text}], [`ar-${a.id}-pt`, {'circle-color': C.text, 'circle-stroke-color': C.bg}],
            [`ar-${a.id}-sel`, {'line-color': C.accent}], [`ar-${a.id}-selpt`, {'circle-stroke-color': C.accent}]])),
        'cache-8': {'line-color': C.muted}, 'cache-12': {'line-color': C.ink},                       /* Local Geocaching: the kept tiles' outline per zoom band */
        'h-place': {'circle-color': C.earth, 'circle-stroke-color': C.ink},                     /* the design's place-pt */
        'h-fill': {'fill-color': C.ink}, 'h-edge': {'line-color': C.ink}, 'h-edge-dash': {'line-color': C.ink},   /* saved-line, saved-ring */
        'h-line': {'line-color': C.ink}, 'h-point': {'circle-color': C.ink, 'circle-stroke-color': C.bg},           /* saved-pt */
        'h-odd-pt': {'circle-stroke-color': odd}, 'h-odd-edge': {'line-color': odd},
        'h-sel-area': {'line-color': C.accent}, 'h-sel-point': {'circle-color': C.accent, 'circle-stroke-color': C.bg},   /* hl, draft-pt */
        'h-sel-country': {'line-color': C.accent}, 'h-sel-country-pt': {'circle-stroke-color': C.accent},
        'h-peek-line': {'line-color': C.accent}, 'h-peek-pt': {'circle-color': C.accent, 'circle-stroke-color': C.bg},
        'h-label': {'text-color': C.ink, 'text-halo-color': C.halo},                              /* saved-l */
        ...onPhoto,
    };
}


/* the basemap: the design's layers over the register; `D.outlineData` is the countries already fetched (else their url) */
function style(D) {
    const o = location.origin, C = cv(), P = PAINT(C, D);
    const text = {'text-font': ['Noto Sans Regular'], 'text-optional': true};
    const town = ([t, min, r, size]) => [
        {id: `town-${t}`, type: 'circle', source: 'atlas', 'source-layer': 'towns', minzoom: min, filter: ['==', ['get', 't'], t],
         paint: {...P[`town-${t}`], 'circle-radius': r, 'circle-stroke-width': 1}},
        {id: `town-${t}-l`, type: 'symbol', source: 'atlas', 'source-layer': 'towns', minzoom: min, filter: ['==', ['get', 't'], t],
         layout: {...text, 'text-field': ['get', 'n'], 'text-size': size, 'text-offset': [0, .9], 'text-anchor': 'top'},
         paint: {...P[`town-${t}-l`], 'text-halo-width': 1.5}}];
    const credits = D.credits || {};
    return {version: 8, glyphs: o + '/geo/glyphs/{fontstack}/{range}.pbf',
        sources: {countries: {type: 'geojson', data: D.outlineData || D.outlines || '/geo/register/adm0.json', attribution: credits.countries || ''},
                  atlas: {type: 'vector', tiles: [o + '/geo/atlas/{z}/{x}/{y}.mvt?v=' + ATLAS_TILES], minzoom: 3, maxzoom: 10, attribution: credits.atlas || ''},
                  ...(D.relief ? {relief: {type: 'raster', tiles: [o + D.relief.tiles], tileSize: 256, maxzoom: D.relief.maxzoom, attribution: D.relief.attribution}} : {})},
        layers: [
            {id: 'bg', type: 'background', paint: P.bg},
            {id: 'land', type: 'fill', source: 'countries', paint: P.land},
            ...(D.relief ? [{id: 'relief', type: 'raster', source: 'relief', layout: {visibility: reliefShown() ? 'visible' : 'none'}, paint: P.relief}] : []),
            {id: 'lake', type: 'fill', source: 'atlas', 'source-layer': 'lakes', paint: P.lake},
            {id: 'lake-edge', type: 'line', source: 'atlas', 'source-layer': 'lakes', paint: {...P['lake-edge'], 'line-opacity': .7, 'line-width': .7}},
            {id: 'river-b', type: 'line', source: 'atlas', 'source-layer': 'rivers', filter: ['==', ['get', 'c'], 'b'], layout: {'line-cap': 'round', 'line-join': 'round'},
             paint: {...P['river-b'], 'line-width': widthOf('river-b'), 'line-opacity': opacityOf('river-b'), ...dashOf('river-b')}},
            {id: 'river-a', type: 'line', source: 'atlas', 'source-layer': 'rivers', filter: ['==', ['get', 'c'], 'a'], layout: {'line-cap': 'round', 'line-join': 'round'},
             paint: {...P['river-a'], 'line-width': widthOf('river-a'), 'line-opacity': opacityOf('river-a'), ...dashOf('river-a')}},
            {id: 'road-b', type: 'line', source: 'atlas', 'source-layer': 'roads', minzoom: 6, filter: ['==', ['get', 'c'], 'b'], layout: {'line-cap': 'round', 'line-join': 'round'},
             paint: {...P['road-b'], 'line-opacity': opacityOf('road-b'), 'line-width': widthOf('road-b'), ...dashOf('road-b')}},
            {id: 'road-a', type: 'line', source: 'atlas', 'source-layer': 'roads', minzoom: 3, filter: ['==', ['get', 'c'], 'a'], layout: {'line-cap': 'round', 'line-join': 'round'},
             paint: {...P['road-a'], 'line-opacity': opacityOf('road-a'), 'line-width': widthOf('road-a'), ...dashOf('road-a')}},
            {id: 'adm2', type: 'line', source: 'atlas', 'source-layer': 'adm2', minzoom: 6, paint: {...P.adm2, 'line-width': widthOf('adm2'), 'line-opacity': opacityOf('adm2'), ...dashOf('adm2')}},
            {id: 'adm1', type: 'line', source: 'atlas', 'source-layer': 'adm1', minzoom: 3.5, paint: {...P.adm1, 'line-width': widthOf('adm1'), 'line-opacity': opacityOf('adm1'), ...dashOf('adm1')}},
            {id: 'adm0', type: 'line', source: 'countries', paint: {...P.adm0, 'line-width': widthOf('adm0'), 'line-opacity': opacityOf('adm0'), ...dashOf('adm0')}},
            {id: 'adm1-lbl', type: 'symbol', source: 'atlas', 'source-layer': 'adm1lbl', minzoom: 4.4, maxzoom: 7.2,
             layout: {...text, 'text-field': ['get', 'n'], 'text-size': 10.5, 'text-transform': 'uppercase', 'text-letter-spacing': .08, 'text-max-width': 8},
             paint: {...P['adm1-lbl'], 'text-halo-width': 1.5}},
            ...TOWNS.flatMap(town)]};
}

/* Protomaps (Streets, and Hybrid's roads and labels): its parts switch in the Layers tab (kept per browser). All of them
   come in the same tiles, laid between the land and the register's lines */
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
    const keep = () => { try { hydraPrefs.set('hydra-map-base', JSON.stringify(on)); } catch {} };
    return {
        state, groups: BASE,
        on: id => BASE.every(([k, , re]) => !re.test(id) || state(k)),
        flip: k => { on[k] = !state(k); keep(); },
        reset: () => { on = {}; try { hydraPrefs.remove('hydra-map-base'); } catch {} },
    };
})();
/* Hybrid keeps only Protomaps' roads, rail, boundaries and labels, redrawn to be read over imagery: light lines with a
   dark casing, white names with a dark halo */
const OVER_PHOTO = /^(roads_|boundaries|places_|water_label|physical_point)/;
const HYBRID_PARTS = new Set(['roads', 'rail', 'labels']);
const overPhoto = l => {
    const paint = {...l.paint};
    if (l.type === 'line') {
        const casing = /casing/.test(l.id);
        paint['line-color'] = casing ? PHOTO.halo : /rail/.test(l.id) ? PHOTO.line2 : PHOTO.text;
        paint['line-opacity'] = casing ? 0.5 : 0.92;
    } else {
        paint['text-color'] = PHOTO.text;
        paint['text-halo-color'] = PHOTO.halo;
        paint['text-halo-width'] = 1.6;
    }
    return {...l, paint};
};
/* the Protomaps layers in the theme's flavour (its own background left out: the sea is the register's) */
const protoLayers = (D, bm, photo) => {
    const dark = isDark(), f = {...bm.namedFlavor(dark ? 'black' : 'white'), ...(dark ? DARK : LIGHT), ...STYLE.flavour[dark ? 'dark' : 'light']};
    const all = bm.layers('protomaps', f, {lang: D.lang}).filter(l => l.type !== 'background');
    return photo ? all.filter(l => ['line', 'symbol'].includes(l.type) && OVER_PHOTO.test(l.id)).map(overPhoto) : all;
};
const protoSprite = (D, photo) => location.origin + D.assets + '/sprites/v4/' + (photo || isDark() ? 'black' : 'white');
/* mode: 'streets', 'hybrid' or null (off) */
function protomaps(map, D, bm, mode) {
    const o = location.origin;
    for (const l of map.getStyle().layers) if (l.source === 'protomaps') map.removeLayer(l.id);
    if (map.getSource('protomaps')) map.removeSource('protomaps');
    if (!mode) {
        map.setGlyphs(o + '/geo/glyphs/{fontstack}/{range}.pbf');
        map.setSprite(null);
        return;
    }
    const photo = mode === 'hybrid';
    map.setGlyphs(o + D.assets + '/fonts/{fontstack}/{range}.pbf');
    map.setSprite(protoSprite(D, photo));
    map.addSource('protomaps', {type: 'vector', tiles: [o + D.tiles], maxzoom: D.maxzoom, attribution: D.attribution});
    for (const l of protoLayers(D, bm, photo)) map.addLayer(basemapLayers.on(l.id) ? l : {...l, layout: {...l.layout, visibility: 'none'}}, 'adm2');
}
/* the satellite imagery, under the register's lines */
function imagery(map, D, on) {
    if (map.getLayer('imagery')) map.removeLayer('imagery');
    if (map.getSource('imagery')) map.removeSource('imagery');
    if (!on) return;
    const I = D.imagery;
    map.addSource('imagery', {type: 'raster', tiles: [location.origin + I.tiles], tileSize: 256, maxzoom: I.maxzoom, attribution: I.attribution});
    map.addLayer({id: 'imagery', type: 'raster', source: 'imagery', paint: PAINT(cv(), D, 'satellite').imagery}, 'adm2');
}

/* The Basemap choice (Layers tab, kept per reader): Atlas is the register's own, drawn here; Streets, Satellite and Hybrid
   are fetched only once picked; None leaves hydra's own layers alone. Which of the register's layers each one draws: */
const BASEMAPS = [['atlas', 'Atlas'], ['streets', 'Streets'], ['satellite', 'Satellite'], ['hybrid', 'Hybrid'], ['none', 'None']];
const NAMES = ['adm1-lbl', ...TOWNS.flatMap(([t]) => [`town-${t}`, `town-${t}-l`])];
const LINES = ['adm2', 'adm1', 'adm0'];
const ROADS = ['road-a', 'road-b'];
const LAKES = ['lake', 'lake-edge', 'river-b', 'river-a'];            /* the Lakes row draws the water: lakes and rivers */
const LOCAL = {atlas: ['land', ...LAKES, ...ROADS, ...LINES, ...NAMES], streets: ['land', ...LINES], satellite: [...ROADS, ...LINES, ...NAMES], hybrid: LINES, none: []};
const basemapChoice = (() => {
    let v = 'atlas';
    try { v = hydraPrefs.get('hydra-map-basemap') || (JSON.parse(hydraPrefs.get('hydra-map-base') || '{}').protomaps ? 'streets' : 'atlas'); } catch {}
    if (!BASEMAPS.some(b => b[0] === v)) v = 'atlas';
    return {
        get: () => v,
        set: k => { v = k; try { hydraPrefs.set('hydra-map-basemap', k); } catch {} },
        streets: () => v === 'streets' || v === 'hybrid',
        photo: () => v === 'satellite' || v === 'hybrid',
    };
})();
/* the choice drawn, in place: imagery and Protomaps added or taken away, the register's layers shown or hidden, colours set */
function basemap(map, D, bm) {
    const k = basemapChoice.get(), shown = new Set(LOCAL[k]);
    imagery(map, D, basemapChoice.photo());
    protomaps(map, D, bm, basemapChoice.streets() ? k : null);
    for (const [id, props] of Object.entries(PAINT(cv(), D, k))) if (map.getLayer(id)) for (const [p, v] of Object.entries(props)) map.setPaintProperty(id, p, v);
    for (const id of LOCAL.atlas) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', shown.has(id) ? 'visible' : 'none');
    if (map.getLayer('relief')) map.setLayoutProperty('relief', 'visibility', reliefShown() ? 'visible' : 'none');
    const credits = map.getContainer().querySelector('.maplibregl-ctrl-attrib');       /* longer credits fold behind the (i) on a narrow map */
    if (credits && map.getContainer().clientWidth < 700) { credits.classList.remove('maplibregl-compact-show'); credits.removeAttribute('open'); }
}

const AREA = ['match', ['geometry-type'], ['Polygon', 'MultiPolygon'], true, false];
const LINE = ['match', ['geometry-type'], ['LineString', 'MultiLineString'], true, false];
const POINT = ['match', ['geometry-type'], ['Point', 'MultiPoint'], true, false];
const NONE = ['==', ['get', 'e'], ''];
const NONE_CC = ['==', ['get', 'cc'], ''];
let peekFc = {type: 'FeatureCollection', features: []};      /* the picker's place, drawn by overlay() */
const outline = {};          /* iso code -> the country's outline, from the register */
const disputed = {type: 'FeatureCollection', features: []};     /* areas more than one state claims: drawn apart, neutral */
const arData = {};           /* L1: archive layer id -> its features (GeoJSON the person added, hydra/geo/layers.py) */
const EMPTY = {type: 'FeatureCollection', features: []};
const NO_ID = ['==', ['id'], -1];
const ctxData = {};          /* B4: geographic-context layer name -> its features (a package's boundaries, per archive) */

/* the country shading: the wash and the edge of a country that holds something; the settings bubble turns it off (opacity 0) */
const shadeOpacity = {
    fill: () => mapSwitch('hydra-map-shade') ? ['interpolate', ['linear'], ['zoom'], 2, 0.14, 4.5, 0.08, 6, 0] : 0,
    edge: () => mapSwitch('hydra-map-shade') ? ['interpolate', ['linear'], ['zoom'], 4, 0.65, 6, 0.4, 7.5, 0] : 0,
};

/* hydra's layers over the basemap, coloured from PAINT; -> the ids that can be clicked. Where the design has the same
   thing, its symbology: an entry's point, line, outline and ring as a saved link, its label as a saved label, the
   archive's Places as place points, the selection and the picker's place as the design's highlight and draft point */
function overlay(map, D, countryData) {
    const P = PAINT(cv(), D);
    const approx = ['==', ['get', 'prec'], 'approximate'];
    map.addSource('hydra', {type: 'geojson', data: D.features});
    map.addSource('hydra-labels', {type: 'geojson', data: D.labels});
    map.addSource('hydra-places', {type: 'geojson', data: D.places || EMPTY});
    map.addSource('hydra-countries', {type: 'geojson', data: countryData});
    map.addSource('hydra-disputed', {type: 'geojson', data: disputed});
    const held = ['>', ['get', 'n'], 0];
    /* one rule for "this holds something": a country with an entry known only by it and a country that holds a linked
       entry (drawn as its own area, below) get the same wash and edge, whatever the count */
    const prim = ['==', ['get', 'p'], 1];
    /* the wash and the edge say where the archive is from far out; close up they fade, and the basemap reads as drawn */
    map.addLayer({id: 'h-country', type: 'fill', source: 'hydra-countries', filter: ['all', AREA, held],
        paint: {...P['h-country'], 'fill-opacity': shadeOpacity.fill()}});
    map.addLayer({id: 'h-country-edge', type: 'line', source: 'hydra-countries', filter: ['all', AREA, held],
        paint: {...P['h-country-edge'], 'line-opacity': shadeOpacity.edge(),
                'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.7, 10, 2]}});
    /* a disputed area is its own place: neutral (the text colour, never a side's), dashed, under the entries */
    map.addLayer({id: 'h-disputed', type: 'fill', source: 'hydra-disputed', paint: {...P['h-disputed'], 'fill-opacity': 0.05}});
    map.addLayer({id: 'h-disputed-edge', type: 'line', source: 'hydra-disputed',
        paint: {...P['h-disputed-edge'], 'line-opacity': 0.55, 'line-width': 0.75, 'line-dasharray': [3, 2]}});
    /* B4: the archive's geographic contexts (Bazaar packages), drawn quietly under the entries; a finer level is lighter */
    for (const c of D.contexts || []) {
        if (!ctxData[c.name]) continue;
        const fine = ['==', ['get', 'l'], 'adm2'];
        map.addSource('ctx-' + c.name, {type: 'geojson', data: ctxData[c.name]});
        if (STYLE.lines[c.name]) {            /* a context layer named for an Atlas line class (eez) is a line layer drawn in that class's style */
            map.addLayer({id: `ctx-${c.name}-edge`, type: 'line', source: 'ctx-' + c.name, layout: {'line-cap': 'round', 'line-join': 'round'},
                paint: {...P[`ctx-${c.name}-edge`], 'line-width': widthOf(c.name), 'line-opacity': opacityOf(c.name), ...dashOf(c.name)}});
            continue;
        }
        map.addLayer({id: `ctx-${c.name}-fill`, type: 'fill', source: 'ctx-' + c.name, paint: {...P[`ctx-${c.name}-fill`], 'fill-opacity': ['case', fine, 0.015, 0.04]}});
        map.addLayer({id: `ctx-${c.name}-edge`, type: 'line', source: 'ctx-' + c.name,
            paint: {...P[`ctx-${c.name}-edge`], 'line-opacity': ['case', fine, 0.35, 0.55], 'line-width': ['case', fine, 0.6, 1.1]}});
        map.addLayer({id: `ctx-${c.name}-sel`, type: 'line', source: 'ctx-' + c.name, filter: ['==', ['get', 'k'], ''],
            paint: {...P[`ctx-${c.name}-sel`], 'line-width': 2.2}});
    }
    for (const a of D.layers || []) if (arData[a.id]) addArchive(map, P, a);
    map.addLayer({id: 'h-hover-country', type: 'line', source: 'hydra-countries', filter: NONE_CC,
        paint: {...P['h-hover-country'], 'line-width': 1.4}});
    map.addLayer({id: 'h-country-pt', type: 'circle', source: 'hydra-countries', filter: ['all', POINT, held],
        paint: {...P['h-country-pt'], 'circle-radius': ['interpolate', ['linear'], ['sqrt', ['get', 'n']], 1, 7, 12, 22],
                'circle-opacity': 0.75, 'circle-stroke-width': 2}});
    map.addLayer({id: 'h-place', type: 'circle', source: 'hydra-places', paint: {...P['h-place'], 'circle-radius': 5.5, 'circle-stroke-width': 2.2}});
    /* an area is drawn by its outline only; its fill is there to be clicked */
    map.addLayer({id: 'h-fill', type: 'fill', source: 'hydra', filter: AREA, paint: {...P['h-fill'], 'fill-opacity': 0}});
    map.addLayer({id: 'h-edge', type: 'line', source: 'hydra', filter: ['all', AREA, ['!', approx]],
        paint: {...P['h-edge'], 'line-width': ['case', prim, 2.5, 1.5]}});
    map.addLayer({id: 'h-edge-dash', type: 'line', source: 'hydra', filter: ['all', AREA, approx],
        paint: {...P['h-edge-dash'], 'line-width': 2, 'line-dasharray': [2, 2]}});
    map.addLayer({id: 'h-line', type: 'line', source: 'hydra', filter: LINE, layout: {'line-cap': 'round'},
        paint: {...P['h-line'], 'line-width': ['case', prim, 2.5, 2]}});
    map.addLayer({id: 'h-point', type: 'circle', source: 'hydra', filter: POINT,
        paint: {...P['h-point'], 'circle-radius': ['case', prim, 6, 4.5], 'circle-stroke-width': 2}});
    const ODD = ['has', 'od'];
    map.addLayer({id: 'h-odd-pt', type: 'circle', source: 'hydra', filter: ['all', POINT, ODD],
        paint: {...P['h-odd-pt'], 'circle-radius': 11, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-width': 2.5}});
    map.addLayer({id: 'h-odd-edge', type: 'line', source: 'hydra', filter: ['all', AREA, ODD],
        paint: {...P['h-odd-edge'], 'line-width': 3}});
    map.addLayer({id: 'h-sel-area', type: 'line', source: 'hydra', filter: NONE, paint: {...P['h-sel-area'], 'line-width': 3}});
    map.addLayer({id: 'h-sel-point', type: 'circle', source: 'hydra', filter: NONE,
        paint: {...P['h-sel-point'], 'circle-radius': 6.5, 'circle-stroke-width': 2.2}});
    map.addLayer({id: 'h-sel-country', type: 'line', source: 'hydra-countries', filter: NONE_CC,
        paint: {...P['h-sel-country'], 'line-width': 2.5}});
    map.addLayer({id: 'h-sel-country-pt', type: 'circle', source: 'hydra-countries', filter: NONE_CC,
        paint: {...P['h-sel-country-pt'], 'circle-radius': ['+', 4, ['interpolate', ['linear'], ['sqrt', ['get', 'n']], 1, 7, 12, 22]],
                'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-width': 3}});
    /* the place the picker is looking at, over the rest */
    map.addSource('hydra-peek', {type: 'geojson', data: peekFc});
    map.addLayer({id: 'h-peek-line', type: 'line', source: 'hydra-peek', filter: AREA, paint: {...P['h-peek-line'], 'line-width': 3}});
    map.addLayer({id: 'h-peek-pt', type: 'circle', source: 'hydra-peek', filter: POINT,
        paint: {...P['h-peek-pt'], 'circle-radius': 6.5, 'circle-stroke-width': 2.2}});
    map.addLayer({id: 'h-label', type: 'symbol', source: 'hydra-labels',
        layout: {'text-field': ['get', 't'], 'text-font': ['Noto Sans Medium'], 'text-size': 12,
                 'text-offset': [0, 1], 'text-anchor': 'top', 'text-max-width': 12, 'text-optional': true},
        paint: {...P['h-label'], 'text-halo-width': 1.6}});
    return ['h-fill', 'h-edge', 'h-edge-dash', 'h-line', 'h-point', 'h-label', 'h-country', 'h-country-pt',
            ...(D.contexts || []).filter(c => ctxData[c.name]).map(c => `ctx-${c.name}-${STYLE.lines[c.name] ? 'edge' : 'fill'}`),
            ...(D.layers || []).filter(a => arData[a.id]).flatMap(a => [`ar-${a.id}-fill`, `ar-${a.id}-edge`, `ar-${a.id}-pt`])];
}

/* L1: an archive layer, quiet and in the text colour so it reads apart from the entries; a feature picked is outlined in the accent */
function addArchive(map, P, a) {
    const S = 'ar-' + a.id, line = ['!', POINT];
    map.addSource(S, {type: 'geojson', data: arData[a.id]});
    map.addLayer({id: S + '-fill', type: 'fill', source: S, filter: AREA, paint: {...P[S + '-fill'], 'fill-opacity': 0.06}});
    map.addLayer({id: S + '-edge', type: 'line', source: S, filter: line, paint: {...P[S + '-edge'], 'line-opacity': 0.55, 'line-width': 1.2}});
    map.addLayer({id: S + '-pt', type: 'circle', source: S, filter: POINT,
        paint: {...P[S + '-pt'], 'circle-radius': 3.5, 'circle-opacity': 0.6, 'circle-stroke-width': 1}});
    map.addLayer({id: S + '-sel', type: 'line', source: S, filter: ['all', line, NO_ID], paint: {...P[S + '-sel'], 'line-width': 2.4}});
    map.addLayer({id: S + '-selpt', type: 'circle', source: S, filter: ['all', POINT, NO_ID],
        paint: {...P[S + '-selpt'], 'circle-radius': 8, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-width': 2.5}});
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
    D.outlineData = outl;                                   /* the land and the country lines draw from the same file */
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
    const map = new ml.Map({container: stage, style: style(D), attributionControl: {compact: true},
                            bounds: box || undefined, fitBoundsOptions: {padding: 80, maxZoom: 13},
                            center: box ? undefined : [20, 25], zoom: box ? undefined : 1.6,
                            maxZoom: 19, dragRotate: false, pitchWithRotate: false});
    map.addControl(new ml.NavigationControl({showCompass: false}), 'top-left');
    map.addControl(new ml.ScaleControl({unit: 'metric'}), 'bottom-right');           // the bottom left is the action button's (act.js)
    map.touchZoomRotate.disableRotation();
    map.on('error', ev => console.warn('map:', ev.error));
    window.hydraAtlas = map;                         /* for the screenshot checks, as the design's window.geotools */

    let selected = null, layers = [], hidden = new Set();
    /* an entry known only by its country: a national body is drawn there, the others start hidden */
    const ONLY = {nat: true, other: false};
    let only = {...ONLY};
    try { only = {...ONLY, ...JSON.parse(sessionStorage.getItem('hydra-map-only') || '{}')}; } catch {}
    const onlyKind = b => E[b] && !E[b].geo.length && E[b].cc.length ? (E[b].nat ? 'nat' : 'other') : null;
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
    const countOnly = k => Object.keys(E).filter(b => onlyKind(b) === k).length;
    const saveOnly = () => { try { sessionStorage.setItem('hydra-map-only', JSON.stringify(only)); } catch {} };
    const sync = () => {
        hidden = new Set(Object.keys(D.nodes).filter(b => !side.shows(b) || (onlyKind(b) && !only[onlyKind(b)])));
    };
    function restyleBase() {
        if (!map.isStyleLoaded()) return;
        for (const l of map.getStyle().layers) {
            if (l.source === 'protomaps') map.setLayoutProperty(l.id, 'visibility', basemapLayers.on(l.id) ? 'visible' : 'none');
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
    /* the Layers tab, beside Filter, Tools and Selected (HydraSide runs the tabs it finds) */
    const aside = document.querySelector('.vside'), lpane = document.createElement('div');
    for (const [k, v] of Object.entries({class: 'vs-pane vs-lay', 'data-pane': 'layers', role: 'tabpanel', hidden: ''})) lpane.setAttribute(k, v);
    aside.querySelector('.vs-pane[data-pane=sel]').before(lpane);
    const ltab = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Layers'});
    for (const [k, v] of Object.entries({role: 'tab', 'data-tab': 'layers', 'aria-selected': 'false'})) ltab.setAttribute(k, v);
    aside.querySelector('.vs-tabs [data-tab=sel]').before(ltab);
    window.HydraView?.preset('hydra-map', D.sets);                       // ?c=: the address beats the filter kept
    const side = window.HydraSide({
        el: document.querySelector('.vside'), key: 'hydra-map', nodes: D.nodes, links: [],
        tools: {map, ml, vendor: D.vendor, float: true, icons: D.toolIcons, kinds: D.kinds, archetypes: D.archetypes, roles: D.roles, levels: D.levels, edit: !!D.edit,
                selected: () => selected?.e ? {b: selected.e, t: E[selected.e]?.t, s: D.nodes[selected.e]?.s} : null},
        sets: D.sets, conf: D.conf, colour: () => '', features: false,                 /* the entries are the Filter's list; no Features tab */
        extra: () => [
            section('Known only by a country', [
                chip('National bodies', countOnly('nat'), only.nat, () => flipOnly('nat')),
                chip('Others', countOnly('other'), only.other, () => flipOnly('other'))])],
        onchange: () => { sync(); paintFilter(); if (selected?.cc && !selected.e) selectCountry(selected.cc); },
        onreset: () => { only = {...ONLY}; saveOnly(); },
        title: b => E[b]?.t, onclose: () => { selected = null; paintSelection(); history.replaceState(null, '', location.pathname + location.search); },
        aspects: {edit: !!D.edit, icon: D.roleIcons, label: D.roles, flag: D.flags,
                  onchip: (b, r, f) => openAspect(b, r, f), onstar: (b, r, f) => star(b, f), onadd: b => openAdd(b), onnew: D.draw ? b => openDraw({add: b}) : null},
        onfeature: (f, o) => selectEntity(f.b, true, !o?.list),
        pick: b => { if (!E[b]) return false; selectEntity(b, true); },
    });
    sync();
    side.redraw();                                  /* the entries list, now that what the filter hides is known */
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
        const places = x.geo.map(s => ({t: s.self ? x.t : s.lt, s: 'Place',
                                        note: [role(s.r), s.p ? 'primary' : '', span(s)].filter(Boolean).join(' · ')}));
        const countries = x.cc.map(c => ({t: D.countries[c]?.t || c, s: 'Place', href: '#',
                                          onclick: ev => { ev.preventDefault(); selectCountry(c); fit(map, boundsOf(D, null, c), 7); }}));
        const home = x.asp.some(a => a.r === 'home');
        side.card({b, t: x.t, k: x.k, s: D.nodes[b]?.s, asp: x.asp.length ? x.asp : null,
                   acts: [{icon: 'zoom-in', label: 'Zoom to it', onclick: () => fit(map, boundsOf(D, b), 17)},
                          ...(D.edit ? ((D.odd || {})[b]?.alt || []).map(a => ({icon: 'map-pin', label: a.where, title: (D.odd[b].m),
                              onclick: () => post('/geo/repoint', {place: D.odd[b].p, register: a.key, confirm: true}).then(() => location.reload())})) : [])],
                   moves: moveActs(b),
                   groups: [...(x.asp.length ? [] : [{label: 'Places', rows: places}]),
                            ...(home ? [] : [{label: 'Country', rows: countries}])]}, {stay});
        if (fly) fit(map, boundsOf(D, b), x.geo.length ? 17 : 5);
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
        side.tools?.off();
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
        try { drawing = await (await import('hydra-asset:geodraw.js')).open(ctx, opts); }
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

    /* ---- the Layers tab: every switch is one control, a round icon button (filled when on): the Basemap choice, the
       basemap's own parts, the archive's, and last, only when the archive has some, the data added to it ---- */
    const LKEY = 'hydra-map-layers';
    let kept = {};
    try { const j = JSON.parse(hydraPrefs.get(LKEY) || '{}'); if (j && typeof j.on === 'object') kept = j.on || {}; } catch {}
    const keepLayers = () => { try { hydraPrefs.set(LKEY, JSON.stringify({on: kept})); } catch {} };
    let rows = [];
    const isOn = r => kept[r.id] ?? !r.off;
    const TOWN_DOTS = TOWNS.map(([t]) => 'town-' + t), TOWN_NAMES = TOWNS.map(([t]) => `town-${t}-l`);
    function buildRows() {
        rows = [
            {id: 'lakes', sec: 'map', base: true, label: 'Water', icon: 'l:lakes', ids: LAKES},
            {id: 'roads', sec: 'map', base: true, label: 'Roads', icon: 'l:roads', ids: ROADS},
            {id: 'towns', sec: 'map', base: true, label: 'Towns', icon: 'l:towns', ids: TOWN_DOTS},
            {id: 'bounds', sec: 'map', base: true, label: 'Boundaries', icon: 'l:bounds', ids: LINES},
            {id: 'labels', sec: 'map', base: true, label: 'Labels', icon: 'l:labels', ids: ['adm1-lbl', ...TOWN_NAMES]},
            ...(D.cached ? [{id: 'cached', sec: 'map', label: 'Cached', icon: 'l:cached', off: true, tip: 'Where map data is kept on this machine', ids: ['cache-8', 'cache-12']}] : []),
            ...(Object.keys(D.countries).length || outl ? [{id: 'countries', sec: 'archive', label: 'Countries', icon: 'l:countries',
                ids: ['h-country', 'h-country-edge', 'h-hover-country', 'h-country-pt', 'h-sel-country', 'h-sel-country-pt']}] : []),
            ...(disputed.features.length ? [{id: 'disputed', sec: 'archive', label: 'Disputed', icon: 'l:disputed', ids: ['h-disputed', 'h-disputed-edge']}] : []),
            ...(D.places?.features.length ? [{id: 'places', sec: 'archive', label: 'Places', icon: 'l:places', ids: ['h-place']}] : []),
            ...(D.contexts || []).filter(c => ctxData[c.name]).map(c => ({id: 'ctx-' + c.name, sec: 'data', label: c.label, icon: 'l:context', box: c.container, line: STYLE.lines[c.name] ? c.name : '',
                tip: [c.package, c.attribution].filter(Boolean).join(' · '), ids: ['fill', 'edge', 'sel'].map(k => `ctx-${c.name}-${k}`)})),
            ...(D.layers || []).filter(a => arData[a.id]).map(a => ({id: 'ar-' + a.id, sec: 'data', label: a.name, icon: 'l:layer',
                tip: [a.attribution, a.licence].filter(Boolean).join(' · '), ids: ['fill', 'edge', 'pt', 'sel', 'selpt'].map(k => `ar-${a.id}-${k}`)}))];
    }
    /* the layers drawn over the basemap, in the order of the rows: the first row on top; the picker's place stays over everything */
    const TOP = ['h-peek-line', 'h-peek-pt'];
    const ENTRIES = ['h-fill', 'h-edge', 'h-edge-dash', 'h-line', 'h-point', 'h-sel-area', 'h-sel-point', 'h-label'];
    function orderMap() {
        for (const id of [...rows.filter(r => !r.base).reverse().flatMap(r => r.ids), ...ENTRIES, ...TOP]) if (map.getLayer(id)) map.moveLayer(id);
    }
    /* a row's layers are drawn when it is on and the Basemap choice draws them (Streets has its own roads, names and towns) */
    const drawn = id => !LOCAL.atlas.includes(id) || LOCAL[basemapChoice.get()].includes(id);
    function showRow(r) {
        for (const id of r.ids) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', isOn(r) && drawn(id) ? 'visible' : 'none');
    }
    /* Local Geocaching: the outline of the tiles kept here, per zoom band (hydra/geo/basemap.py cached), fetched when the row is on */
    async function loadCached() {
        const fc = await fetch(D.cached).then(r => r.ok ? r.json() : null).catch(err => (console.warn('map:', err), null));
        if (!fc) return;
        if (map.getSource('cache')) map.getSource('cache').setData(fc);
        else {
            const P = PAINT(cv(), D);
            map.addSource('cache', {type: 'geojson', data: fc});
            map.addLayer({id: 'cache-8', type: 'line', source: 'cache', filter: ['==', ['get', 'z'], 8], paint: {...P['cache-8'], 'line-width': 1.2, 'line-dasharray': [3, 2]}});
            map.addLayer({id: 'cache-12', type: 'line', source: 'cache', filter: ['==', ['get', 'z'], 12], paint: {...P['cache-12'], 'line-width': 1.8}});
        }
        applyLayers();
    }
    function applyLayers() {                                 /* after the overlay is laid, after a Basemap choice, and again after a restyle */
        for (const r of rows) showRow(r);
        orderMap();
    }
    function flipRow(r) {
        kept[r.id] = !isOn(r);
        if (r.id === 'cached' && isOn(r)) loadCached();
        keepLayers();
        showRow(r);
        drawLayers();
    }
    const ico = k => Object.assign(document.createElement('span'), {className: 'ly-ic', innerHTML: D.toolIcons[k] || ''});
    /* the one control: a round icon button, filled when on, with its name; `line` sets the name beside it, else under */
    const sw = (on, label, icon, flip, tip, line) => Object.assign(side.mk('button', {type: 'button', class: 'ly-sw' + (line ? ' line' : ''), 'aria-pressed': String(on),
        title: tip ? `${label}: ${tip}` : label}, ico(icon), side.mk('span', {class: 'ly-nm'}, label)), {onclick: flip});
    const BASE_PARTS = {roads: 'l:p-roads', rail: 'l:p-rail', air: 'l:p-air', buildings: 'l:p-buildings', land: 'l:p-land', labels: 'l:p-labels', pois: 'l:p-pois'};
    function drawLayers() {
        const mk = side.mk, cur = basemapChoice.get();
        const pick = k => { basemapChoice.set(k); basemap(map, D, bm); applyLayers(); drawLayers(); };
        const here = r => !r.base || r.ids.some(id => LOCAL[cur].includes(id));
        const parts = cur === 'streets' ? basemapLayers.groups : cur === 'hybrid' ? basemapLayers.groups.filter(g => HYBRID_PARTS.has(g[0])) : [];
        const group = (title, items, line) => items.length ? mk('section', {class: 'ly-set'}, mk('h3', {}, title), mk('div', {class: line ? 'ly-lines' : 'ly-grid'}, ...items)) : null;
        const of = (sec, line, box) => rows.filter(r => r.sec === sec && here(r) && r.box === box).map(r => {
            const b = sw(isOn(r), r.label, r.icon, () => flipRow(r), r.tip, line);
            if (r.line) {                                    /* a line layer shows its line (the Atlas style's colour and dash) in the round, the glyph's place */
                const st = STYLE.lines[r.line], ln = side.mk('span', {class: 'ly-ln'});
                ln.style.borderTopColor = cv().line(r.line);
                if (st.dash) ln.style.borderTopStyle = 'dashed';
                b.querySelector('.ly-ic').replaceChildren(ln);
                b.querySelector('.ly-ic').classList.add('ly-has-ln');
            }
            return b;
        });
        lpane.replaceChildren(...[
            group('Basemap', BASEMAPS.map(([k, label]) => sw(k === cur, label, 'l:' + k, () => pick(k)))),
            group('Map', of('map')),
            group('Streets', parts.map(([k, label]) => sw(basemapLayers.state(k), label, BASE_PARTS[k], () => { basemapLayers.flip(k); drawLayers(); restyleBase(); }))),
            group('Archive', of('archive')),
            group('Data', of('data', true), true),
            /* a container package's layers (hydra/admin-full over its admin levels) sit under its title */
            ...[...new Set(rows.filter(r => r.box).map(r => r.box))].map(t => group(t, of('data', true, t), true))].filter(Boolean));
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

    /* ---- the settings bubble (B110): bottom left, like the (i) bottom right; small options for the map itself, in the map ---- */
    const bubble = (() => {
        const mk = side.mk, root = mk('div', {class: 'maplibregl-ctrl gm-set'});
        const btn = mk('button', {type: 'button', class: 'gm-bub', title: 'Map', 'aria-label': 'Map', 'aria-haspopup': 'dialog', 'aria-expanded': 'false'}, ico('l:map'));
        const win = mk('div', {class: 'gm-win', role: 'dialog', 'aria-label': 'Map', hidden: ''});
        root.append(win, btn);
        const row = (label, items) => mk('div', {class: 'gm-row'}, mk('span', {class: 'gm-l'}, label),
            mk('div', {class: 'seg'}, ...items.map(([text, on, go]) => Object.assign(mk('button', {type: 'button', 'aria-pressed': String(on)}, text), {onclick: go}))));
        const onOff = (key, set) => [['On', mapSwitch(key), () => { set(true); draw(); }], ['Off', !mapSwitch(key), () => { set(false); draw(); }]];
        const setShade = on => {
            setSwitch('hydra-map-shade', on);
            if (map.getLayer('h-country')) { map.setPaintProperty('h-country', 'fill-opacity', shadeOpacity.fill()); map.setPaintProperty('h-country-edge', 'line-opacity', shadeOpacity.edge()); }
        };
        const setRelief = on => { setSwitch('hydra-map-relief', on); basemap(map, D, bm); };
        const setBase = k => { basemapChoice.set(k); basemap(map, D, bm); applyLayers(); drawLayers(); draw(); };
        function draw() {
            const cur = basemapChoice.get();
            win.replaceChildren(
                mk('div', {class: 'gm-head'}, mk('b', {}, 'Map'),
                   Object.assign(mk('button', {type: 'button', class: 'gm-x', 'aria-label': 'Close', title: 'Close'}, side.icon('x')), {onclick: () => shut()})),
                row('Shading', onOff('hydra-map-shade', setShade)),
                row('Basemap', [['Hydra', cur === 'atlas', () => setBase('atlas')], ['Tiles', cur === 'streets', () => setBase('streets')]]),   // names deferred by the owner (2026-11-27)
                (r => { if (!(D.relief && cur === 'atlas')) r.querySelectorAll('button').forEach(b => { b.disabled = true; b.setAttribute('aria-pressed', 'false'); }); return r; })(row('Relief', onOff('hydra-map-relief', setRelief))));   // greyed, not hidden, when the basemap has no relief
        }
        function shut() { win.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
        btn.onclick = () => {
            if (!win.hidden) return shut();
            draw();
            win.hidden = false;
            btn.setAttribute('aria-expanded', 'true');
        };
        document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !win.hidden) { shut(); ev.stopImmediatePropagation(); } }, true);
        document.addEventListener('pointerdown', ev => { if (!win.hidden && !root.contains(ev.target)) shut(); });
        map.addControl({onAdd: () => root, onRemove: () => root.remove()}, 'bottom-left');
        return {draw};
    })();

    /* hydra's layers, once the basemap is in */
    function paint() {
        layers = overlay(map, D, countryData());
        for (const id of layers) base[id] = map.getFilter(id) ?? null;
        paintFilter();
        paintSelection();
        applyLayers();
        if (rows.some(r => r.id === 'cached' && isOn(r))) loadCached();
    }
    map.on('load', () => {
        paint();
        if (basemapChoice.get() !== 'atlas') { basemap(map, D, bm); applyLayers(); }        /* a choice kept from before: fetched only as it is drawn */
        map.on('mousemove', 'h-country', ev => map.setFilter('h-hover-country',
            ['all', ['!', POINT], ['==', ['get', 'cc'], ev.features[0].properties.cc]]));
        map.on('mouseleave', 'h-country', () => map.setFilter('h-hover-country', NONE_CC));
        for (const id of layers) {
            map.on('mouseenter', id, () => map.getCanvas().style.cursor = 'pointer');
            map.on('mouseleave', id, () => map.getCanvas().style.cursor = '');
        }
        for (const id of ['h-odd-pt', 'h-odd-edge']) {         /* the ring's message is its tooltip */
            map.on('mousemove', id, ev => { map.getCanvas().title = (D.odd || {})[ev.features[0].properties.e]?.m || ''; });
            map.on('mouseleave', id, () => { map.getCanvas().title = ''; });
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
    /* B54: a point or a line is picked from a few pixels away (TOL, more for a finger), the nearest one first; failing that, the topmost
       thing under the click, so an entry drawn inside a country is picked before the country. What is drawn keeps its size. */
    const TOL = 9;
    const segDist = (p, a, b) => {
        const dx = b.x - a.x, dy = b.y - a.y, l = dx * dx + dy * dy;
        const t = l ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / l)) : 0;
        return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
    };
    const reach = (f, p) => {                                       /* pixels from p to the point or line a feature draws (an area's edge only where an edge layer draws it); Infinity for a fill */
        const g = f.geometry, at = c => map.project(c);
        const run = cs => { let m = Infinity; for (let i = 1; i < cs.length; i++) m = Math.min(m, segDist(p, at(cs[i - 1]), at(cs[i]))); return m; };
        const dot = c => Math.hypot(p.x - at(c).x, p.y - at(c).y);
        if (g.type === 'Point') return dot(g.coordinates);
        if (g.type === 'MultiPoint') return Math.min(...g.coordinates.map(dot));
        if (g.type === 'LineString') return run(g.coordinates);
        if (g.type === 'MultiLineString') return Math.min(...g.coordinates.map(run));
        if (f.layer.type !== 'line') return Infinity;
        if (g.type === 'Polygon') return Math.min(...g.coordinates.map(run));
        if (g.type === 'MultiPolygon') return Math.min(...g.coordinates.flatMap(poly => poly.map(run)));
        return Infinity;
    };
    const pickAt = pt => {
        if (!layers.length) return null;
        const r = window.matchMedia('(pointer: coarse)').matches ? TOL + 6 : TOL;
        let best = null, d = r;
        for (const f of map.queryRenderedFeatures([[pt.x - r, pt.y - r], [pt.x + r, pt.y + r]], {layers})) {
            const m = reach(f, pt);
            if (m <= d) { best = f; d = m; }
        }
        const under = map.queryRenderedFeatures(pt, {layers})[0] || null;
        const area = under && /Polygon/.test(under.geometry.type);
        return best && (!area || d <= r / 2) ? best : under || best;     /* inside an area, only a point or an edge close by wins over it */
    };
    /* the topmost thing under the click */
    map.on('click', ev => {
        if (drawing || side.tools?.on()) return;                    /* a drawing in progress (geodraw.js) or a tool of the Tools tab (geotools.js) takes the clicks */
        if (pointMode && pick) {
            marker?.remove();
            marker = new ml.Marker({color: colours().accent}).setLngLat(ev.lngLat).addTo(map);
            endPoint();
            preview({point: [ev.lngLat.lng, ev.lngLat.lat]});
            return;
        }
        const hit = pickAt(ev.point);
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
        if (drawing || side.tools?.on() || !onSelPoint(ev.point)) return;
        if (ev.originalEvent.altKey) { ev.preventDefault(); arm(); return; }
        hold = setTimeout(() => { hold = null; arm(); }, 600);
    };
    map.on('mousedown', startHold);
    map.on('touchstart', startHold);
    for (const t of ['mouseup', 'touchend', 'touchcancel', 'dragstart', 'zoomstart']) map.on(t, stopHold);
    map.on('mousemove', ev => { if (hold && !onSelPoint(ev.point)) stopHold(); });
    const look = () => isDark() + '|' + (root.dataset.theme || '');
    let mode = look();
    /* the theme switch: every colour set again in place (PAINT, and Protomaps' flavour when it is on), nothing reloaded */
    const restyle = () => {
        if (look() === mode || !map.getLayer('bg')) return;
        mode = look();
        drawLayers();                                        /* the line swatches take the mode's colour */
        for (const [id, props] of Object.entries(PAINT(cv(), D, basemapChoice.get()))) if (map.getLayer(id)) for (const [k, v] of Object.entries(props)) map.setPaintProperty(id, k, v);
        if (!map.getSource('protomaps')) return;
        const photo = basemapChoice.get() === 'hybrid';
        for (const l of protoLayers(D, bm, photo)) if (map.getLayer(l.id)) for (const [k, v] of Object.entries(l.paint || {})) map.setPaintProperty(l.id, k, v);
        map.setSprite(protoSprite(D, photo));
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
export {style, colours, fit, basemap, basemapChoice};

main().catch(err => {
    const s = document.getElementById('geomap-stage');
    if (s) s.replaceChildren(Object.assign(document.createElement('p'), {className: 'meta', textContent: String(err.message || err)}));
});
