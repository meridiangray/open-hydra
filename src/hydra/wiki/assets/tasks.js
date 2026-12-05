/* The Tasks page: Launch (recipes, the asked fields, the command it would run), Running, Finished, and the Recipe | Trace rail.
   Data: the JSON in #tl-data (tasksview.data). Phase 1 starts nothing: Launch shows the command and the run config. */
(function () {
  var root = document.getElementById('tl'), blob = document.getElementById('tl-data');
  if (!root || !blob) return;
  var D = JSON.parse(blob.textContent), LIVE = !!window.TASKS_LIVE;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); };
  var P = 'fill=none stroke=currentColor stroke-width=2 stroke-linecap=round stroke-linejoin=round';
  var SV = {
    play: '<path d="M7 4.5v15l12-7.5z"/>', stop: '<rect x=6 y=6 width=12 height=12 rx=1.5 />', copy: '<rect x=8 y=8 width=12 height=12 rx=2 /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>', chev: '<path d="M9 5l7 7-7 7"/>',
    actors: '<circle cx=12 cy=8 r=3.6 /><path d="M4.5 20c.8-4 3.8-6 7.5-6s6.7 2 7.5 6"/>',
    bodies: '<path d="M4 20h16M6 20V9l6-4 6 4v11M10 20v-5h4v5"/>', events: '<rect x=4 y=5 width=16 height=15 rx=2 /><path d="M4 10h16M9 3v4M15 3v4"/>',
    material: '<rect x=3 y=7 width=18 height=11 rx=2 /><circle cx=12 cy=12.5 r=2.3 />', places: '<path d="M12 21s-6.5-6.2-6.5-11a6.5 6.5 0 0 1 13 0c0 4.8-6.5 11-6.5 11z"/><circle cx=12 cy=10 r=2.2 />',
    ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', miss: '<path d="M6 6l12 12M18 6L6 18"/>', calls: '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
    report: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
    flow: '<path d="M6 4h12M6 12h12M6 20h12"/><circle cx=4 cy=4 r=.6 /><circle cx=4 cy=12 r=.6 /><circle cx=4 cy=20 r=.6 />',
    smoke: '<path d="M5 19h14M8 15V9M12 15V5M16 15v-3"/>', agent: '<rect x=5 y=8 width=14 height=11 rx=3 /><path d="M12 4v4M9 13h.01M15 13h.01"/>',
    rate: '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.8l-5.2 2.8 1-5.8-4.3-4.1 5.9-.9z"/>',
    Asked: '<path d="M5 6h14v9H10l-4 3.5V15H5z"/>', Found: '<circle cx=11 cy=11 r=6 /><path d="M20 20l-4.5-4.5"/>', Added: '<path d="M12 5v14M5 12h14"/>',
    Cited: '<path d="M7 7h4v4c0 3-1.5 5-4 6M14 7h4v4c0 3-1.5 5-4 6"/>', Placed: '<path d="M12 21s-6.5-6.2-6.5-11a6.5 6.5 0 0 1 13 0c0 4.8-6.5 11-6.5 11z"/>',
    Ticked: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', Ran: '<path d="M7 4.5v15l12-7.5z"/>', Escalated: '<path d="M12 19V5M6 11l6-6 6 6"/>', Created: '<rect x=4 y=4 width=16 height=16 rx=3 /><path d="M12 8v8M8 12h8"/>',
    tool: '<path d="M14.5 6.5a4 4 0 0 0-5.3 5.2L4 17l3 3 5.3-5.2a4 4 0 0 0 5.2-5.3l-2.5 2.5-2.5-.5-.5-2.5z"/>'
  };
  var ic = function (n) { return '<span class=tqi><svg viewBox="0 0 24 24" ' + P + ' aria-hidden=true>' + (SV[n] || SV.tool) + '</svg></span>'; };
  var ML = {};
  D.models.forEach(function (m) { ML[m.id] = m.label; });
  var MS = function (m) { return (ML[m] || m || '').replace(/^Claude /, '').replace(/ 5\.5$/, ''); };
  var COLS = ['actors', 'bodies', 'events', 'material', 'places'];
  var CT = {actors: 'People', bodies: 'Agencies, units and posts', events: 'Events', material: 'Material and money passed', places: 'Places'};
  var TN = {'Ties per entity': 'Ties', 'Persons with no tie': 'Untied', 'Events with a date and >= 1 involved': 'Dated', 'Places linked': 'Linked',
    'Duplicate entities (audit samename)': 'Dupes', 'Notes full sentences, word for word': 'Quotes', 'Content pages with >= 1 record': 'Pages'};
  var RIC = function (r) { return r.runner === 'pageflow' ? (/smoke/.test(r.id) ? 'smoke' : 'flow') : (r.readonly ? 'rate' : 'agent'); };
  var sel = D.recipes.length ? D.recipes[0].id : '', traceOf = '', stage = '';
  var ttl = function (t) { var p = (t.recipe || t.workflow) + ': '; return t.title.indexOf(p) === 0 ? t.title.slice(p.length) : t.title; };
  var $ = function (id) { return document.getElementById(id); };
  var fmtT = function (s) { s = Math.round(s); var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return h ? h + ':' + String(m).padStart(2, '0') + ':' + String(x).padStart(2, '0') : m + ':' + String(x).padStart(2, '0'); };

  root.innerHTML =
    '<div class=tq><div class=tq-wrap><div class=tq-main>' +
    '<section class=panel id=tq-launch aria-labelledby=h-launch hidden><h2 id=h-launch>Launch</h2><div class=tq-recipes id=recipes></div><div class=tq-form id=form></div><div id=cmd></div></section>' +
    '<section class=panel id=tq-run aria-labelledby=h-run hidden><h2 id=h-run>Running</h2><ol class=tq-runs id=running></ol></section>' +
    '<section class="panel tq-fin" id=tq-fin aria-labelledby=h-fin hidden><h2 id=h-fin>Finished</h2><ol class=tq-runs id=finished></ol></section>' +
    '</div><aside class=vside aria-label="Recipe and trace"><div class=vs-tabs role=tablist>' +
    '<button type=button role=tab data-tab=recipe aria-selected=true>Recipe</button><button type=button role=tab data-tab=trace aria-selected=false>Trace</button></div>' +
    '<div class=vs-pane id=pane-recipe></div><div class=vs-pane id=pane-trace hidden></div></aside></div></div>';

  /* ---------- Launch */
  var recipe = function (id) { return D.recipes.filter(function (r) { return r.id === id; })[0]; };
  function recipeMeta(r) {
    var b = r.budgets && r.budgets.calls === null ? ' · no limit' : r.budgets && r.budgets.calls ? ' · ' + r.budgets.calls + ' calls' : '';
    return esc(r.workflow || 'read-only') + (r.context ? ' · ' + esc(r.context) : '') + '<br>' + esc(MS(r.model)) + b;
  }
  function drawRecipes() {
    $('recipes').innerHTML = D.recipes.map(function (r) {
      return '<button type=button class=tq-rc data-r="' + esc(r.id) + '" aria-pressed=' + (r.id === sel) + '><b>' + ic(RIC(r)) + esc(r.label) + '</b><small>' + recipeMeta(r) + '</small>' +
        '<span class=tq-ib role=button tabindex=0 data-edit="' + esc(r.id) + '" title="Edit" aria-label="Edit ' + esc(r.label) + '">' + ic('edit') + '</span></button>';
    }).join('');
  }
  function field(label, html, cls) { return '<label class="tq-f' + (cls ? ' ' + cls : '') + '"><span>' + label + '</span>' + html + '</label>'; }
  function fillLaunch() {
    var r = recipe(sel), h = '';
    if (!r) { $('form').innerHTML = ''; return; }
    var has = function (k) { return r.ask.indexOf(k) >= 0; };
    if (has('source')) {
      h += D.sources.length
        ? field('Source', '<select id=f-src>' + D.sources.map(function (s) { return '<option value="' + esc(s.id) + '" data-file="' + esc(s.file) + '">' + esc(s.title) + '</option>'; }).join('') + '</select>', 'src')
        : field('Source', '<input id=f-srcfile placeholder="File path">', 'src');
    }
    if (has('pages')) h += field('Pages', '<span class=pp><input id=f-from type=number min=1 aria-label=From> – <input id=f-to type=number min=1 aria-label=To></span>');
    if (has('archive')) h += field('Archive', '<select id=f-arc><option value=new>New</option><option value="' + esc(D.archive) + '">This archive</option></select>');
    if (has('model')) h += field('Model', '<select id=f-model>' + D.models.map(function (m) { return '<option value="' + esc(m.id) + '"' + (m.id === r.model ? ' selected' : '') + '>' + esc(m.label) + '</option>'; }).join('') + '</select>');
    if (has('budget')) {
      var free = r.budgets.calls === null;
      h += field('Budget', '<span class=tq-bud><input id=f-budget class=num type=number min=1 value="' + esc(free ? '' : (r.budgets.calls || '')) + '" title="Model calls"' + (free ? ' disabled' : '') + '>' +
        '<span class=tq-chk><input id=f-nolimit type=checkbox' + (free ? ' checked' : '') + '>No limit</span></span>');
    }
    if (has('agents')) h += field('Agents', '<input id=f-agents class=num type=number min=1 max=64 value="' + esc(r.parallel || 1) + '" title="How many at once">');
    h += '<button type=button class=tq-go id=go>' + ic('play') + 'Launch</button>';
    $('form').innerHTML = h;
    $('cmd').innerHTML = '';
  }
  $('form').addEventListener('click', function (e) {          // the words "No limit" sit inside the Budget label: they toggle the box
    var c = e.target.closest('.tq-chk');
    if (!c || e.target.tagName === 'INPUT') return;
    e.preventDefault(); var x = $('f-nolimit'); x.checked = !x.checked; x.dispatchEvent(new Event('change', {bubbles: true}));
  });
  $('form').addEventListener('change', function (e) {
    if (e.target.id === 'f-nolimit') { var n = $('f-budget'); n.disabled = e.target.checked; if (!e.target.checked && !n.value) n.focus(); }
  });
  function asked() {
    var v = function (id) { var x = $(id); return x ? x.value : ''; }, s = $('f-src'), a = {};
    if (s) { var o = s.options[s.selectedIndex]; a.source = {title: o ? o.text : '', file: o ? o.getAttribute('data-file') : ''}; }
    else if ($('f-srcfile')) a.source = {title: '', file: v('f-srcfile')};
    if ($('f-from')) a.pages = [v('f-from'), v('f-to')];
    if ($('f-arc')) a.archive = v('f-arc');
    if ($('f-model')) a.model = v('f-model');
    if ($('f-budget')) a.budget = $('f-nolimit') && $('f-nolimit').checked ? 'none' : v('f-budget');
    if ($('f-agents')) a.agents = v('f-agents');
    return a;
  }
  function post(url, data) {
    return fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(data)}).then(function (r) { return r.json(); });
  }
  function block(name, text) {
    return '<div class=tq-blk><div class=tq-bh><code title="' + esc(name) + '">' + esc(name.split('/').pop()) + '</code><button type=button class=tq-ib data-copy title="Copy" aria-label="Copy">' + ic('copy') + '</button></div><pre>' + esc(text) + '</pre></div>';
  }
  function showCommand(d) {
    if (!d.ok) { $('cmd').innerHTML = '<p class=tq-err>' + esc(d.error || 'No command') + '</p>'; return; }
    $('cmd').innerHTML = '<div class=tq-pre>' + block('Command', d.command) + d.files.map(function (f) { return block(f.name, f.text); }).join('') +
      '<p class=tq-later>Running it from the app comes later.</p></div>';
  }
  $('recipes').addEventListener('click', function (e) {
    var c = e.target.closest('[data-r]');
    if (!c) return;
    sel = c.getAttribute('data-r'); drawRecipes(); fillLaunch(); drawRecipe();
    if (e.target.closest('[data-edit]')) tab('recipe');
  });
  $('form').addEventListener('click', function (e) {
    if (!e.target.closest('#go')) return;
    post('/tasks/launch/preview', {recipe: sel, asked: asked()}).then(showCommand, function () { showCommand({error: 'Not available'}); });
  });
  $('cmd').addEventListener('click', function (e) {
    var b = e.target.closest('[data-copy]');
    if (!b) return;
    var text = b.closest('.tq-blk').querySelector('pre').textContent;
    var done = function () { b.classList.add('done'); setTimeout(function () { b.classList.remove('done'); }, 1200); };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done);
    else { var t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select(); try { document.execCommand('copy'); done(); } catch (x) { } t.remove(); }
  });

  /* ---------- the trace lines (calls and page-flow rows) */
  var short = function (r) {
    var o = r.object || '';
    if (r.verb === 'Asked' && r.descriptor === 'Page') return 'p. ' + esc(r.page) + ' <i>pass ' + esc(r.object) + '</i>';
    if (r.verb === 'Ticked') return esc(o.split(' ')[0]) + ' <i>' + esc(o.split(' ').slice(1).join(' ')) + '</i>';
    return esc(o) + (r.page && r.verb !== 'Asked' ? ' <i>p. ' + esc(r.page) + '</i>' : '');
  };
  var trow = function (r) {
    var fail = r.kind === 'fail' || r.kind === 'escalated';
    return '<li class="tqr-row' + (fail ? ' r' : '') + '" style="--c:var(--st-' + esc(r.stage) + ',var(--muted))"' + (r.detail ? ' title="' + esc(r.detail) + '"' : '') + '>' +
      '<span class=tqr-ic>' + ic(r.verb) + '</span><span class=tqr-v>' + esc(r.verb) + '</span><span class=tqr-o>' + short(r) + '</span>' +
      (r.n && r.verb !== 'Asked' ? '<span class=tqr-n>' + esc(r.n) + '</span>' : '') + '<span class=tqr-who>' + esc(r.who) + '</span><time>' + fmtT(r.t || 0) + '</time></li>';
  };
  var crow = function (c) {
    return '<li class="tqr-row' + (c.ok ? '' : ' r') + '" style="--c:var(--st-B)"><span class=tqr-ic>' + ic(c.tool === 'task_step' ? 'Ticked' : 'tool') + '</span>' +
      '<span class=tqr-v>' + esc(c.tool) + '</span><span class=tqr-o><i>' + esc(c.step || '') + '</i></span>' +
      '<span class=tqr-who>' + (c.ms != null ? (c.ms / 1000).toFixed(1) + ' s' : '') + '</span><time>' + esc((c.at || '').slice(0, 5)) + '</time></li>';
  };

  /* ---------- Running: every task not done */
  /* CY53: a source run's pages, one row of cells as the Sources coverage strip (6 x 22): shaded by records, todo faint, doing
     pulsing, skipped (no text) grey, redacted hatched, escalated outlined. Scrolls sideways inside the row when long. */
  var HS = function (n) { return n >= 11 ? 5 : n >= 7 ? 4 : n >= 4 ? 3 : n >= 2 ? 2 : 1; };
  var HW = {todo: 'Todo', doing: 'Doing', empty: 'Skipped', redacted: 'Redacted', escalated: 'Escalated'};
  var RW = {partial: 'Partial', mostly: 'Mostly', entire: 'Entire'};   // redaction levels, as Apollo's run view names them
  function heat(pages) {
    if (!pages || !pages.length) return '';
    var seen = {}, cells = pages.map(function (p) {
      var st = p[1], n = p[2], red = RW[p[3]] ? p[3] : '', c = st === 'done' || st === 'escalated' ? (n ? 's' + HS(n) : 'z') : st === 'empty' || st === 'redacted' ? 'skip' : (HW[st] ? st : 'todo');
      seen[c === 'z' ? 'z' : /^s\d$/.test(c) ? 's' : c] = 1; if (st === 'escalated') seen.esc = 1; if (red) seen['rd-' + red] = 1;
      return '<i class="' + c + (st === 'escalated' ? ' esc' : '') + '" title="p. ' + p[0] + (HW[st] ? ' · ' + HW[st] : '') + (st === 'done' || st === 'escalated' ? ' · ' + n + ' records' : '') +
        (red ? ' · ' + RW[red] + ' redaction' : '') + '">' + (red ? '<b class="rd ' + red + (n ? ' on' : '') + '"></b>' : '') + '</i>';
    }).join('');
    var lg = [['s', '<span class=tqh-sw><i class=s1></i><i class=s3></i><i class=s5></i></span>Records'], ['z', '<i class=z></i>None'], ['todo', '<i class=todo></i>Todo'],
      ['doing', '<i class=doing></i>Doing'], ['skip', '<i class=skip></i>Skipped'], ['rd-partial', '<i class=lh><b class="rd partial"></b></i>Partial'],
      ['rd-mostly', '<i class=lh><b class="rd mostly"></b></i>Mostly'], ['rd-entire', '<i class=lh><b class="rd entire"></b></i>Entire'], ['esc', '<i class="s3 esc"></i>Escalated']]
      .filter(function (x) { return seen[x[0]]; }).map(function (x) { return '<span>' + x[1] + '</span>'; }).join('');
    return '<div class=tqh><div class=tqh-row role=img aria-label="Pages ' + pages[0][0] + '–' + pages[pages.length - 1][0] + '">' + cells + '</div>' +
      '<div class=tqh-lg><span class=tqh-pp>pp. ' + pages[0][0] + '–' + pages[pages.length - 1][0] + '</span>' + lg + '</div></div>';
  }
  function line(o) {
    return '<li class=tq-run data-k="' + esc(o.id) + '"><div class=tq-line><span class=tq-chev>' + ic('chev') + '</span><span class="tq-dot ' + o.dot + '" title="' + esc(o.dotT) + '"></span>' +
      '<span class=tq-rec>' + esc(o.recipe) + '</span><span class=tq-scope title="' + esc(o.scopeT) + '">' + esc(o.title) + ' <small>' + esc(o.id) + '</small></span>' +
      '<span class=tq-step title="' + esc(o.stepT) + '"><span class=tk-bar><i style="width:' + o.pct + '%"></i></span><b>' + o.done + '/' + o.total + '</b><span>' + esc(o.verb) + '</span></span>' +
      '<span class=tq-model title="' + esc(ML[o.model] || o.model) + '">' + esc(MS(o.model)) + '</span><span class=tq-num title="' + o.calls + ' hydra calls logged">' + (o.calls ? ic('calls') + o.calls : '') + '</span>' +
      '<span class="tq-t' + (o.warn ? ' warn' : '') + '" title="' + esc(o.tT) + '">' + esc(o.t) + '</span><span class=tq-act>' + o.acts + '</span></div>' + (o.heat || '') + '<div class=tq-sub>' + o.sub + '</div></li>';
  }
  function drawRunning() {
    $('running').innerHTML = D.running.map(function (t) {
      var held = t.status === 'checked-out', dot = held ? (t.stale ? 'stale' : 'live') : t.status === 'blocked' ? 'stopped' : 'queued';
      var nx = t.step ? t.step.code + ' ' + t.step.text : '';
      var more = t.calls > t.log.length ? '<div class=tq-more><button type=button data-trace="' + esc(t.id) + '">All ' + t.calls + '</button></div>' : '';
      return line({id: t.id, title: t.title, ttl: ttl(t), recipe: t.recipe || t.workflow, dot: dot, dotT: {live: 'Held', stale: 'Held, stale', stopped: 'Blocked', queued: 'Open'}[dot],
        scopeT: [t.title, t.workflow, t.collection].filter(Boolean).join(' · '), pct: Math.round(100 * t.done / (t.total || 1)), done: t.done, total: t.total,
        verb: t.step ? t.step.text : '', stepT: nx, model: t.model, calls: t.calls, t: held ? t.idle : '', warn: held && t.stale, tT: held ? 'Idle since the last call' : '',
        heat: heat(t.pages),
        acts: held && LIVE ? '<button type=button class="tq-ib stop" data-stop="' + esc(t.id) + '" title="Release" aria-label=Release>' + ic('stop') + '</button>' : '',
        sub: (t.holder ? '<p class=tq-hold>' + esc(t.holder) + (t.since ? ' · ' + esc(t.since.replace('T', ' ').slice(0, 16)) : '') + '</p>' : '') +
          (t.log.length ? '<ol class=tqr>' + t.log.map(crow).join('') + '</ol>' + more : '')});
    }).join('');
  }
  $('running').addEventListener('click', function (e) {
    var li = e.target.closest('.tq-run'), st = e.target.closest('[data-stop]'), tr = e.target.closest('[data-trace]');
    if (!li) return;
    if (tr) { openTrace(tr.getAttribute('data-trace')); return; }
    if (e.target.closest('[data-no]')) { var a = li.querySelector('.tq-ask'); if (a) a.remove(); return; }
    var go = e.target.closest('[data-go]');
    if (go) {
      post('/tasks/release', {id: li.getAttribute('data-k')}).then(function (d) {
        if (d.ok) location.reload(); else li.querySelector('.tq-ask p').textContent = d.error || 'Not released';
      });
      return;
    }
    if (st) {
      if (li.querySelector('.tq-ask')) return;
      post('/tasks/preview', {id: st.getAttribute('data-stop')}).then(function (d) {
        li.querySelector('.tq-line').insertAdjacentHTML('beforeend', '<div class=tq-ask><p>' + esc(d.text || d.error || '') + '</p>' +
          (d.ok ? '<button type=button class="tk-btn go" data-go>Release</button>' : '') + '<button type=button class=tk-btn data-no>Cancel</button></div>');
      });
      return;
    }
    if (e.target.closest('.tq-ask') || e.target.closest('.tq-act')) return;
    if (e.target.closest('.tq-line')) li.classList.toggle('open');
  });

  /* ---------- Finished: done tasks, with what the linked run folder holds */
  function drawFinished() {
    $('finished').innerHTML = D.finished.map(function (f) {
      var chips = (f.targets || []).map(function (t) {
        return '<span class="tq-chip ' + (t.ok ? 'ok' : 'miss') + '" title="' + esc(t.name) + ': ' + esc(t.value) + ' (bar ' + esc(t.bar) + ')">' + ic(t.ok ? 'ok' : 'miss') + esc(TN[t.name] || t.name) + ' <b>' + esc(t.value) + '</b></span>';
      }).join('');
      var cols = f.collections && Object.keys(f.collections).length ? '<span class=tq-cols>' + COLS.map(function (c) { return '<span class="' + (f.collections[c] ? '' : 'z') + '" title="' + CT[c] + '">' + ic(c) + (f.collections[c] || 0) + '</span>'; }).join('') + '</span>' : '';
      var sc = '';
      if (f.ratings && f.ratings.scores.length) {
        var s = f.ratings.scores, m = s.reduce(function (a, x) { return a + x[1]; }, 0) / s.length;
        sc = '<span class=tq-score title="Supervisor, ' + esc(f.ratings.checkpoint) + ': ' + esc(s.map(function (x) { return x[0] + ' ' + x[1]; }).join(', ')) + '"><i>' + s.map(function (x) { return '<s class=tqs' + x[1] + '></s>'; }).join('') + '</i><b>' + m.toFixed(1) + '</b></span>';
      }
      var rec = f.records ? '<span class=tq-num title="' + f.records + ' records' + (f.entities ? ', ' + f.entities + ' entities' : '') + '">' + ic('report') + f.records + '</span>' : '';
      var out = [chips ? '<span class=tq-chips>' + chips + '</span>' : '', cols, rec, sc].join('');
      return '<li class=tq-run data-k="' + esc(f.id) + '"><div class=tq-line><span class=tq-chev></span><span class="tq-dot done" title="Done"></span>' +
        '<span class=tq-rec>' + esc(f.recipe || f.workflow) + '</span><span class=tq-scope title="' + esc(f.title) + '">' + esc(ttl(f)) + ' <small>' + esc((f.closed_at || '').slice(5, 10)) + '</small></span>' +
        '<span class=tq-step><span class=tk-bar><i style="width:' + Math.round(100 * f.done / (f.total || 1)) + '%"></i></span><b>' + f.done + '/' + f.total + '</b></span>' +
        '<span class=tq-model title="' + esc(ML[f.model] || f.model) + '">' + esc(MS(f.model)) + '</span>' +
        '<span class=tq-num>' + (f.calls ? ic('calls') + f.calls + (f.usd ? ' · $' + f.usd.toFixed(2) : '') : '') + '</span>' +
        '<span class=tq-t title="Wall time">' + (f.wall_min ? Math.round(f.wall_min) + ' min' : '') + '</span>' +
        '<span class=tq-act><button type=button class=tq-ib data-trace="' + esc(f.id) + '" title="Trace" aria-label=Trace>' + ic('report') + '</button></span></div>' +
        heat(f.pages) + (out ? '<div class=tq-out>' + out + '</div>' : '') + '</li>';
    }).join('');
  }
  $('finished').addEventListener('click', function (e) { var b = e.target.closest('[data-trace]'); if (b) openTrace(b.getAttribute('data-trace')); });

  /* ---------- the rail: Recipe (read only in phase 1) */
  function drawRecipe() {
    var r = recipe(sel), p = $('pane-recipe');
    if (!r) { p.innerHTML = ''; return; }
    var b = r.budgets || {}, ro = ' disabled';
    var row = function (l, h) { return '<div class=tqp-row><label>' + l + '</label>' + h + '</div>'; };
    var inp = function (v) { return '<input value="' + esc(v) + '"' + ro + '>'; };
    var tags = function (a) { return '<div class=tqp-tags>' + a.map(function (t) { return '<span>' + esc(t) + '</span>'; }).join('') + '</div>'; };
    var h = '<div class=tqp-h>' + ic(RIC(r)) + '<input value="' + esc(r.label) + '" aria-label=Name' + ro + '></div>' +
      '<div class=tqp-g><h4>Run</h4>' + row('Runner', inp(r.runner === 'pageflow' ? 'Page-flow driver' : 'Claude Code')) + row('Workflow', inp(r.workflow)) + row('Context', inp(r.context)) +
      row('Model', inp(ML[r.model] || r.model)) + (r.escalate ? row('Escalate', inp(ML[r.escalate] || r.escalate)) : '') + (r.rate ? row('Rate after', inp(r.rate)) : '') + '</div>';
    if (Object.keys(b).length) {
      h += '<div class=tqp-g><h4>Budget</h4>' + ('calls' in b ? row('Calls', '<span class=tqp-two>' + inp(b.calls === null ? 'No limit' : b.calls) + ('escalations' in b ? inp(b.escalations === null ? 'No limit' : b.escalations) : '') + '</span>') : '') +
        (b.calls_per_page != null ? row('Per page', '<span class=tqp-two>' + inp(b.calls_per_page) + inp(b.seconds_per_page != null ? b.seconds_per_page : '') + '</span>') : '') +
        (r.parallel ? row('Agents', inp(r.parallel)) : '') + '</div>';
    }
    if (r.triage && Object.keys(r.triage).length) h += '<div class=tqp-g><h4>Triage</h4>' + Object.keys(r.triage).map(function (k) { return row(esc(k.replace(/_/g, ' ')), inp(r.triage[k])); }).join('') + '</div>';
    var cn = Object.keys(r.collections || {});
    if (cn.length) h += '<div class=tqp-g><h4>Collections</h4><div class=tqp-tags>' + cn.map(function (c) { return '<span title="' + esc(CT[c] || c) + '">' + (SV[c] ? ic(c) : '') + esc(c) + ' <small>' + esc(r.collections[c].join(' · ')) + '</small></span>'; }).join('') + '</div></div>';
    if (r.authorized.length) h += '<div class=tqp-g><h4>Authorized</h4>' + tags(r.authorized) + '</div>';
    if (r.tools.length) h += '<div class=tqp-g><h4>Tools</h4>' + tags(r.tools) + '</div>';
    if (r.brief) h += '<div class=tqp-g><h4>Brief</h4><textarea aria-label=Brief readonly' + ro + '>' + esc(r.brief) + '</textarea></div>';
    h += '<div class=tqp-g><h4>File</h4><p class=tqp-file title="Edit this file to change the recipe">' + esc(r.file) + '</p></div>';
    if (D.problems.length) h += '<div class=tqp-g><h4>Problems</h4>' + D.problems.map(function (x) { return '<p class=tqp-bad><b>' + esc(x.id || 'file') + '</b> ' + esc(x.message) + '</p>'; }).join('') + '</div>';
    p.innerHTML = h;
  }

  /* ---------- the rail: Trace */
  var STAGES = [['', 'All'], ['setup', 'Setup'], ['A', 'Mentions'], ['B', 'Roster'], ['C', 'Facts'], ['T', 'Ties'], ['save', 'Save'], ['I', 'Islands'], ['close', 'Close']];
  var SL = {preflight: 'Preflight', setup: 'Setup', triage: 'Triage', A: 'Mentions', B: 'Roster', C: 'Facts', T: 'Ties', save: 'Save', I: 'Islands', close: 'Close'};
  var traceData = null;
  function traceTasks() { return D.running.concat(D.finished).filter(function (t) { return t.calls || t.flow; }); }
  function drawTrace() {
    var ts = traceTasks(), p = $('pane-trace');
    if (!ts.length) { p.innerHTML = ''; return; }
    var pick = '<select class=tqc-pick id=tc-pick>' + ts.map(function (t) { return '<option value="' + esc(t.id) + '"' + (t.id === traceOf ? ' selected' : '') + '>' + esc((t.recipe || t.workflow) + ' · ' + ttl(t)) + '</option>'; }).join('') + '</select>';
    var body = '';
    if (traceData && traceData.kind === 'flow') {
      var rows = traceData.rows.filter(function (r) { return !stage || r.stage === stage || (stage === 'setup' && ['preflight', 'triage'].indexOf(r.stage) >= 0); }), last = null;
      rows.slice().reverse().forEach(function (r) { if (r.stage !== last) { body += '<li class=tqr-stage>' + esc(SL[r.stage] || r.stage) + '</li>'; last = r.stage; } body += trow(r); });
      body = '<div class=tqc-filter>' + STAGES.map(function (s) { return '<button type=button data-st="' + s[0] + '" aria-pressed=' + (s[0] === stage) + ' style="--c:var(--st-' + (s[0] || 'setup') + ')">' + s[1] + '</button>'; }).join('') + '</div><ol class=tqr>' + body + '</ol>';
    } else if (traceData) body = '<ol class=tqr>' + traceData.rows.map(crow).join('') + '</ol>';
    p.innerHTML = pick + body;
  }
  function loadTrace() {
    if (!traceOf) { traceData = null; drawTrace(); return; }
    post('/tasks/trace/preview', {id: traceOf}).then(function (d) { traceData = d.rows ? d : null; drawTrace(); }, function () { traceData = null; drawTrace(); });
  }
  function openTrace(id) { traceOf = id; stage = ''; loadTrace(); tab('trace'); }
  $('pane-trace').addEventListener('click', function (e) { var b = e.target.closest('[data-st]'); if (b) { stage = b.getAttribute('data-st'); drawTrace(); } });
  $('pane-trace').addEventListener('change', function (e) { if (e.target.id === 'tc-pick') { traceOf = e.target.value; stage = ''; loadTrace(); } });
  function tab(t) {
    document.querySelectorAll('.tq .vs-tabs [data-tab]').forEach(function (b) { b.setAttribute('aria-selected', b.getAttribute('data-tab') === t); });
    $('pane-recipe').hidden = t !== 'recipe'; $('pane-trace').hidden = t !== 'trace';
  }
  document.querySelector('.tq .vs-tabs').addEventListener('click', function (e) {
    var b = e.target.closest('[data-tab]');
    if (!b) return;
    tab(b.getAttribute('data-tab'));
    if (b.getAttribute('data-tab') === 'trace' && !traceData) { var ts = traceTasks(); if (!traceOf && ts.length) traceOf = ts[0].id; loadTrace(); }
  });

  $('tq-launch').hidden = !D.recipes.length; $('tq-run').hidden = !D.running.length; $('tq-fin').hidden = !D.finished.length;
  drawRecipes(); fillLaunch(); drawRecipe(); drawRunning(); drawFinished(); drawTrace();
})();
