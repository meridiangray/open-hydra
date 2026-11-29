/* geopick.js — the card: the one place picker (geo-functions.md §4.2). One form for every GeoLink kind of the Tools tab:
   Entity, Role, Place, Precision, Radius, Dates, Source with its quote, then what a ring or an area holds (Inside) and the
   rows Save would write. It is filled from the moment a kind is picked ("—" until known); the optional fields come with
   "+ Field". The same sentence the server checks (POST /geo/site, geopost.py -> bind.site) decides whether Save is on:
   the preview is asked again after every change, and Save stays off while it refuses.

   `HydraPick.card({id, def, icons, roles, levels, entity, json, post, repaint, saved, close})` -> {html, click, change, input,
   place, draft, reset, dispose}; geotools.js owns the pointer work and the map and hands the card what was placed:
       place({p}) a point, {geom} a line or an area, {circle: {c, km}} a circle, {with} nothing (a vehicle is chosen) */
(() => {
    const esc = t => String(t ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
    const U = () => window.HydraTools.u;
    const PREC = {exact: 'Exact', approximate: 'Approx.', area: 'Area', drawn: 'Drawn'};
    const FIELDS = [['dates', 'Dates'], ['name', 'Name']];
    const NONE = '<span class="gt-none">—</span>';

    function card(o) {
        const def = o.def, form = def.form;
        const C = {ent: o.entity || null, q: '', hits: [], role: def.roles[0], prec: def.precision || 'approximate', radius: def.radius || null,
                   from: '', to: '', name: '', src: '', quote: '', cites: [], P: null, chain: [], veh: null, vq: '', vhits: [],
                   show: new Set(def.require?.includes('dates') ? ['dates'] : []), prev: null, err: '', busy: false, inside: null, ref: null};
        let seq = 0, timer = null, tq = null, dead = false;
        const ic = (n, cls = 'ico') => `<span class="${cls}" aria-hidden="true">${o.icons[n] || ''}</span>`;
        const aboard = () => C.role === 'aboard';
        const level = lv => o.levels?.[lv] || '';
        const radiusOf = () => C.prec === 'approximate' && ['point', 'near', 'circle', 'vehicle'].includes(form) ? C.radius : null;

        /* ---------- what was placed ---------- */
        const unitOf = () => C.chain.find(c => c.level === def.level) || null;
        const townOf = () => C.chain.find(c => c.level === 'settlement') || null;
        const pointOf = () => form === 'near' ? C.ref?.p : form === 'circle' ? C.P?.circle?.c : C.P?.p || null;
        const geomOf = () => C.P?.geom || (form === 'near' && C.ref ? {type: 'Point', coordinates: C.ref.p} : null);
        const placeName = () => (form === 'unit' ? unitOf() : townOf() || C.chain.at(-1))?.name || '';
        const done = () => {                                           /* the place is complete enough to ask the server */
            if (aboard()) return !!C.veh;
            if (!C.P) return false;
            if (form === 'unit') return !!unitOf();
            if (form === 'town') return !!townOf();
            if (form === 'near') return !!C.ref;
            return true;
        };
        function payload() {
            if (!done()) return null;
            if (aboard()) return {with: C.veh.b};
            if (form === 'unit') return {register: unitOf().key};
            if (form === 'town') return {register: townOf().key};
            if (form === 'near') return {point: C.ref.p, precision: 'approximate', radius: C.radius, name: `near ${C.ref.name}`};
            if (form === 'circle') return {point: C.P.circle.c, precision: 'approximate', radius: Math.round(C.P.circle.km * 1000)};
            if (form === 'polygon' || form === 'line') return {geometry: C.P.geom, precision: C.prec};
            return {point: C.P.p, precision: C.prec, ...(radiusOf() ? {radius: radiusOf()} : {})};
        }
        const drawnNow = () => !aboard() && (['unit', 'town'].includes(form) ? false : C.prec === 'drawn');

        /* ---------- the server ---------- */
        async function chainAt(p) {
            try { C.chain = (await o.json(`/geo/at?point=${p[0]},${p[1]}`)).chain; } catch { C.chain = []; }
        }
        async function loadCites() {
            if (!C.ent) { C.cites = []; return; }
            const me = C.ent.b;
            try { const d = await o.json(`/geo/cites/${encodeURIComponent(me)}.json?q=${encodeURIComponent(placeName())}`); if (C.ent?.b === me) C.cites = d.sources; }
            catch { C.cites = []; }
            if (C.src && !C.cites.some(s => s.id === C.src)) C.src = '';
        }
        /* what the person has to give before the server is asked (the server then checks the words and the dates themselves) */
        const complete = () => (drawnNow() || (C.src && C.quote.trim())) && (!def.require?.includes('dates') || C.from.trim());
        function request(confirm) {
            const pl = payload();
            return {entity: C.ent.b, kind: o.id, role: C.role, ...pl, ...(confirm ? {confirm: true} : {}),
                    ...(C.name && pl && !pl.name ? {name: C.name} : {}),
                    ...(dateFields()), ...(C.src ? {source: C.src} : {}), ...(C.quote.trim() ? {quote: C.quote.trim()} : {})};
        }
        function dateFields() {
            if (!C.from.trim()) return {};
            return {startDate: C.from.trim(), endDate: (def.form === 'vehicle' && !aboard() ? C.from : C.to).trim() || undefined};
        }
        function refresh(wait = 220) {
            clearTimeout(timer);
            const me = ++seq;
            C.prev = null; C.err = ''; paintPrev();
            if (!C.ent || !payload() || !complete()) return;
            timer = setTimeout(async () => {
                try { const r = await o.post('/geo/site', request(false)); if (me === seq) { C.prev = r; C.err = ''; } }
                catch (e) { if (me === seq) { C.prev = null; C.err = e.message; } }
                if (me === seq && !dead) paintPrev();
            }, wait);
        }
        let insideAt = 0;
        async function loadInside() {
            C.inside = null;
            const pl = payload(), me = ++insideAt;
            let q = '';
            if (def.group === 'areas' && pl) {
                if (pl.point && pl.radius) q = `near=${pl.point[0]},${pl.point[1]}&km=${(pl.radius / 1000).toFixed(3)}`;
                else if (pl.geometry) q = `within=${encodeURIComponent(JSON.stringify(pl.geometry))}`;
            }
            if (!q) { paintInside(); return; }
            try { const d = await o.json(`/geo/inside?${q}`); if (me === insideAt) C.inside = d.rows; } catch { if (me === insideAt) C.inside = []; }
            if (me === insideAt && !dead) paintInside();
        }

        /* ---------- placing ---------- */
        async function place(x) {
            const me = ++seq;
            if (x.with) { C.veh = x.with; C.P = {}; paint(); refresh(0); return; }
            C.P = {...x}; C.chain = []; C.inside = null;
            if (x.circle) C.radius = Math.round(x.circle.km * 1000);
            if (x.p || x.circle) await chainAt(x.p || x.circle.c);
            else if (x.geom) await chainAt(U().centroidOf(x.geom));
            C.outline = null;
            if (form === 'unit' && unitOf()) { try { C.outline = await o.json(`/geo/shape?key=${encodeURIComponent(unitOf().key)}`); } catch {} }
            if (form === 'near') {                                       /* the ring is round the town that holds the click */
                const t = townOf();
                C.ref = null;
                if (t) {
                    try { const g = await o.json(`/geo/shape?key=${encodeURIComponent(t.key)}`); C.ref = {name: t.name, p: g.coordinates}; } catch {}
                    if (C.ref) C.radius = (t.population || 0) > 1e6 ? 15000 : 5000;
                }
            }
            if (me !== seq || dead) return;
            await loadCites();
            paint(); o.draft(draft());
            refresh(0); loadInside();
        }
        function reset() {
            ++seq;
            C.P = null; C.chain = []; C.ref = null; C.veh = null; C.outline = null; C.inside = null; C.prev = null; C.err = '';
            if (def.radius) C.radius = def.radius;
            paint(); o.draft([]);
        }
        function draft() {                                              /* the map's draft: the place, its ring, its label */
            const fs = [], u = U(), F = (g, p = {}) => ({type: 'Feature', geometry: g, properties: p});
            const label = C.ent?.t || def.label;
            if (form === 'near' && C.ref) fs.push(F({type: 'Point', coordinates: C.ref.p}, {label: `near ${C.ref.name}`}), F(u.circle(C.ref.p, C.radius / 1000), {ring: 1}));
            else if (form === 'circle' && C.P?.circle) fs.push(F(u.circle(C.P.circle.c, C.P.circle.km)), F({type: 'Point', coordinates: C.P.circle.c}));
            else if (C.P?.geom) fs.push(F(C.P.geom, {label}));
            else if (C.outline) fs.push(F(C.outline), F({type: 'Point', coordinates: C.P.p}, {label: unitOf()?.name}));
            else if (C.P?.p) {
                fs.push(F({type: 'Point', coordinates: C.P.p}, {label}));
                if (radiusOf()) fs.push(F(u.circle(C.P.p, radiusOf() / 1000), {ring: 1}));
            }
            return fs;
        }

        /* ---------- the card ---------- */
        const chainH = () => C.chain.length ? `<div class="gt-chain">${[...C.chain].reverse().map(c => `<span>${esc(c.name)}${level(c.level) && c.level !== 'adm0' ? ` <small>(${esc(level(c.level))})</small>` : ''}</span>`).join('')}</div>` : '';
        function placeH() {
            const u = U(), P = C.P;
            if (aboard()) return C.veh ? `<div class="gt-place"><b>${esc(C.veh.t)}</b></div>` : vehicleSearch();
            if (!P) return NONE;
            if (form === 'unit') return unitOf() ? `<div class="gt-place"><b>${esc(unitOf().name)}</b></div>${chainH()}` : `<div class="gt-place"><span class="gt-none">—</span></div>${chainH()}`;
            if (form === 'town') return townOf() ? `<div class="gt-place"><b>${esc(townOf().name)}</b></div>${chainH()}` : `<div class="gt-place"><span class="gt-none">—</span></div>${chainH()}`;
            if (form === 'near') return C.ref ? `<div class="gt-place">near <b>${esc(C.ref.name)}</b></div>${chainH()}` : NONE;
            if (form === 'circle') return `<div class="gt-place"><b>${u.ll(P.circle.c)}</b></div>${chainH()}`;
            if (form === 'polygon') return `<div class="gt-place"><b>${u.km2(u.ringArea(P.geom.coordinates[0]))}</b></div>${chainH()}`;
            if (form === 'line') return `<div class="gt-place"><b>${u.km(u.lineKm(P.geom.coordinates))}</b></div>`;
            return `<div class="gt-place"><b>${u.ll(P.p)}</b></div>${chainH()}`;
        }
        function entitySearch(key, cur, hits, types) {
            return `<div class="gt-find">${cur ? `<button type="button" class="gt-chip gt-who" data-pk="clear-${key}" title="Change">${esc(cur.t)}${ic('close', 'ico mini')}</button>`
                : `<input type="search" class="gt-in" data-pk="find-${key}" aria-label="${key === 'ent' ? 'Entity' : 'Vehicle'}" placeholder="Find an entry…" autocomplete="off">`}
                <ul class="gt-hits" data-hits="${key}">${hitsH(key, hits)}</ul></div>`;
        }
        const hitsH = (key, hits) => hits.map((h, i) => `<li><button type="button" data-pk="pick-${key}" data-i="${i}"><b>${esc(h.t)}</b><small>${esc(h.k)}</small></button></li>`).join('');
        const vehicleSearch = () => entitySearch('veh', null, C.vhits);
        function sourceH() {
            const s = C.cites.find(x => x.id === C.src), drawn = drawnNow();
            const opts = `<option value="">${drawn ? 'Drawn' : '—'}</option>` + C.cites.map(x => `<option value="${esc(x.id)}" ${x.id === C.src ? 'selected' : ''}>${esc(x.t)}</option>`).join('');
            const quotes = s?.q?.length ? `<select class="gt-sel" data-pk="qsel" aria-label="Quotes"><option value="">Quotes</option>${s.q.map((t, i) => `<option value="${i}">${esc(t.length > 70 ? t.slice(0, 68) + '…' : t)}</option>`).join('')}</select>` : '';
            return `<select class="gt-sel" data-pk="src" aria-label="Source">${opts}</select>
                ${s ? `${quotes}<textarea class="gt-in gt-qin" data-pk="quote" aria-label="Quote" spellcheck="false">${esc(C.quote)}</textarea>` : ''}`;
        }
        const seg = (key, opts, cur) => `<div class="gt-seg" role="group">${opts.map(([v, l]) => `<button type="button" data-pk="${key}" data-v="${v}" aria-pressed="${cur === v}">${l}</button>`).join('')}</div>`;
        function precOpts() {
            if (['unit', 'town'].includes(form) || aboard()) return null;
            if (form === 'polygon' || form === 'line') return [['drawn', PREC.drawn], ...(form === 'polygon' ? [['area', PREC.area]] : [])];
            return [...(def.precision === 'exact' ? [['exact', PREC.exact]] : []), ['approximate', PREC.approximate], ['drawn', PREC.drawn]];
        }
        function insideH() {
            if (!C.inside || def.group !== 'areas') return '';
            const rows = C.inside.map(r => `<li><b>${esc(r.t)}</b>${r.km != null ? `<span class="km">${U().km(r.km)}</span>` : ''}<span class="sub">${esc([r.k, o.roles[r.role] || r.role].filter(Boolean).join(' · '))}</span></li>`).join('');
            return `<div class="gt-sec pk-inside"><h4>Inside</h4><ul class="gt-list">${rows || '<li class="gt-none">—</li>'}</ul></div>`;
        }
        function prevH() {
            const rows = C.prev ? [...C.prev.lines.map(t => `<li><span class="op">+</span><span>${esc(t)}</span></li>`), ...C.prev.warnings.map(t => `<li class="warn"><span class="op">!</span><span>${esc(t)}</span></li>`)].join('') : '';
            return `<div class="pk-end"><div class="gt-sec"><h4>Preview</h4>${rows ? `<ul class="gt-prev">${rows}</ul>` : NONE}${C.err && done() ? `<p class="pk-err">${esc(C.err)}</p>` : ''}</div>
                <div class="gt-foot"><button class="gt-btn" type="button" data-pk="cancel">Cancel</button>
                <button class="gt-btn save" type="button" data-pk="save" ${C.prev && !C.busy ? '' : 'disabled'}>${ic('check')}Save</button></div></div>`;
        }
        function html() {
            const prec = precOpts(), roleOpts = def.roles.map(r => `<option value="${r}" ${r === C.role ? 'selected' : ''}>${esc(o.roles[r] || r)}</option>`).join('');
            const needRad = prec && C.prec === 'approximate' && ['point', 'near', 'circle', 'vehicle'].includes(form);
            const rad = needRad || form === 'near' ? `<dt>Radius</dt><dd><input class="gt-in num" data-pk="radius" aria-label="Radius" value="${C.radius ? (C.radius >= 1000 ? `${C.radius / 1000} km` : `${C.radius} m`) : ''}"></dd>` : '';
            const one = form === 'vehicle' && !aboard();
            const dates = C.show.has('dates') ? `<dt>${one ? 'Date' : 'From'}</dt><dd class="gt-dates"><input class="gt-in" data-pk="from" aria-label="${one ? 'Date' : 'From'}" value="${esc(C.from)}" placeholder="YYYY-MM-DD">
                ${one ? '' : `<span class="gt-chain">to</span><input class="gt-in" data-pk="to" aria-label="To" value="${esc(C.to)}" placeholder="YYYY-MM-DD">`}</dd>` : '';
            const nm = C.show.has('name') ? `<dt>Name</dt><dd><input class="gt-in" data-pk="name" aria-label="Name" value="${esc(C.name)}"></dd>` : '';
            const more = FIELDS.filter(([k]) => !C.show.has(k) && !(k === 'dates' && one));
            return `<div class="gt-h" title="GeoLink · ${esc(def.tip ? def.tip + ' · ' : '')}${esc(def.label)}">${ic(`g:${o.id}`)}<span class="grow">${esc(def.label)}</span>
                <button class="gt-x" type="button" data-pk="cancel" title="Close (Esc)" aria-label="Close">${ic('close')}</button></div>
              <dl class="gt-f">
                <dt>Entity</dt><dd>${entitySearch('ent', C.ent, C.hits)}</dd>
                <dt>Role</dt><dd><select class="gt-sel" data-pk="role" aria-label="Role">${roleOpts}</select></dd>
                <dt>${form === 'vehicle' ? (aboard() ? def.label : 'Place') : 'Place'}</dt><dd>${placeH()}</dd>
                ${prec ? `<dt>Precision</dt><dd>${seg('prec', prec, C.prec)}</dd>` : ''}${rad}${dates}${nm}
                <dt>Source</dt><dd>${sourceH()}</dd>
              </dl>
              ${more.length ? `<select class="gt-sel gt-addf" data-pk="addf" aria-label="Field"><option value="">+ Field</option>${more.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select>` : ''}
              ${insideH()}${prevH()}`;
        }
        const root = () => o.pane().querySelector('.gt-panel');
        const paint = () => { if (!dead) o.repaint(); };
        function paintPrev() { const el = root()?.querySelector('.pk-end'); if (el) el.outerHTML = prevH(); }
        function paintInside() {
            const el = root(), old = el?.querySelector('.pk-inside'), h = insideH();
            if (!el) return;
            if (old) { if (h) old.outerHTML = h; else old.remove(); } else if (h) el.querySelector('.pk-end')?.insertAdjacentHTML('beforebegin', h);
        }

        /* ---------- events ---------- */
        async function search(key, text) {
            const types = key === 'veh' ? (def.schema || '') : '';
            let hits = [];
            if (text.trim().length > 1) { try { hits = await o.json(`/geo/entries?q=${encodeURIComponent(text.trim())}${types ? `&s=${types}` : ''}`); } catch {} }
            if (key === 'ent') C.hits = hits; else C.vhits = hits;
            const ul = o.pane().querySelector(`[data-hits=${key}]`);
            if (ul) ul.innerHTML = hitsH(key, hits);
        }
        function parseRadius(v) {
            const m = String(v).trim().toLowerCase().match(/^([\d.]+)\s*(km|m)?$/);
            return m ? Math.round(parseFloat(m[1]) * (m[2] === 'km' ? 1000 : 1)) : null;
        }
        async function click(el) {
            const [verb, key] = (el.dataset.pk || '').split('-');
            if (verb === 'cancel') return o.close();
            if (verb === 'save') {
                C.busy = true; paintPrev();
                try { const r = await o.post('/geo/site', request(true)); o.saved(r.entity || C.ent.b); }
                catch (e) { C.busy = false; C.err = e.message; paintPrev(); }
            } else if (verb === 'pick') {
                const h = (key === 'ent' ? C.hits : C.vhits)[+el.dataset.i];
                if (key === 'ent') { C.ent = {b: h.b, t: h.t, s: h.s}; C.hits = []; await loadCites(); } else { C.veh = {b: h.b, t: h.t}; C.vhits = []; }
                paint(); refresh(0); o.draft(draft());
            } else if (verb === 'clear') {
                if (key === 'ent') { C.ent = null; C.cites = []; C.src = ''; C.quote = ''; } else C.veh = null;
                paint(); refresh(0); o.draft(draft());
            } else if (verb === 'prec') {
                C.prec = el.dataset.v;
                if (C.prec === 'approximate' && !C.radius) C.radius = def.radius || 500;
                paint(); o.draft(draft()); refresh(0); loadInside();
            }
        }
        async function change(el) {
            const k = el.dataset.pk, v = el.value;
            if (k === 'role') { C.role = v; if (!aboard()) C.veh = null; paint(); refresh(0); }
            else if (k === 'src') { C.src = v; C.quote = ''; paint(); refresh(0); }
            else if (k === 'qsel') { const s = C.cites.find(x => x.id === C.src); C.quote = v === '' ? C.quote : s.q[+v]; paint(); refresh(0); }
            else if (k === 'addf') { if (v) { C.show.add(v); paint(); } }
        }
        function input(el) {
            const k = el.dataset.pk, v = el.value;
            if (k === 'find-ent' || k === 'find-veh') { clearTimeout(tq); tq = setTimeout(() => search(k.slice(5), v), 180); return; }
            if (k === 'quote') C.quote = v;
            else if (k === 'from') C.from = v;
            else if (k === 'to') C.to = v;
            else if (k === 'name') C.name = v;
            else if (k === 'radius') { const r = parseRadius(v); if (r == null || r <= 0) return; C.radius = r; o.draft(draft()); loadInside(); }
            else return;
            refresh();
        }
        /* a search box that has the focus when the card opens, an entity the Atlas has selected already in it */
        if (C.ent) loadCites().then(() => { if (!dead) paint(); });
        return {html, click, change, input, place, draft, reset, dispose: () => { dead = true; clearTimeout(timer); clearTimeout(tq); },
                get placed() { return !!C.P || !!C.veh; }, get role() { return C.role; }, get kind() { return o.id; },
                setEntity: e => { if (e && !C.ent) { C.ent = e; loadCites().then(() => { paint(); refresh(0); }); } },
                setRole: r => { if (def.roles.includes(r)) C.role = r; }};
    }
    window.HydraPick = {card};
})();
