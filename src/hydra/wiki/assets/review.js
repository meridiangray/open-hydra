/* review.js: the Review page (reviewpage.py draws its frame; wiki.css, the AI-rv block, styles it).
   The open questions (reviewqueue.py cards) and the decisions already made arrive as JSON in #rv-data; an answer shows at
   once, is posted to /review/answer (written there, rebuilt behind the reader: reviewjob.py) and the page asks
   /review/state until the rebuild is done; an undo is the answer "clear".
   Addresses: #<group> and #<group>/<n or card key> (the Timeline's ? caps link to #end/<key>). */
(() => {
const FIELD = {name: "Name", wikidata: "Wikidata ID", birthDate: "Born", deathDate: "Died", nationality: "Nationality",
               position: "Position", occupation: "Occupation", founded: "Founded"};
const SECTIONS = [
  {h: "Queue", items: [
    {id: "merge", label: "Duplicates"}, {id: "ref", label: "Mentions"}, {id: "place", label: "Places"},
    {id: "arch", label: "Kinds"}, {id: "end", label: "Ends"}, {id: "date", label: "Dates"}, {id: "questions", label: "Questions"}]},
  {h: "Recheck", items: [
    {id: "stale", label: "Changed"}, {id: "contra", label: "Conflicts"}, {id: "broken", label: "Broken"}]},
  {h: "Done", items: [{id: "done", label: "Decided"}]},
];
const TAG = Object.fromEntries(SECTIONS.flatMap(s => s.items).map(i => [i.id, i.label]));
/* why an answer failed, in words: a busy archive (another writer holds its lock) says who and what to do */
const failed = (d, r) => d.error === "busy" ? `Busy: ${d.why || "another writer is saving"}. ${d.do || "Try again."}`
                                            : d.error || `The wiki answered ${r.status}`;
const ENTITY = ["arch", "end", "date"], DOM = (DATA => DATA.dom || {labels: [], of: {}})(JSON.parse(document.getElementById("rv-data").textContent));
/* the menu: Queue (the questions about records, and about entities no domain holds), a section per domain, Recheck, Done */
const ALL = () => menu().flatMap(s => s.items);
const menu = () => {
  const kinds = SECTIONS[0].items, ent = kinds.filter(i => ENTITY.includes(i.id));
  const doms = DOM.labels.map(([id, l]) => ({h: l, items: ent.map(i => ({id: i.id + "@" + id, label: i.label, hide: true}))}));
  return [{h: "Queue", items: [...kinds.filter(i => !ENTITY.includes(i.id)), ...ent.map(i => ({id: i.id + "@", label: i.label, hide: true}))]},
          ...doms, ...SECTIONS.slice(1)];
};

const root = document.getElementById("rv");
const DATA = JSON.parse(document.getElementById("rv-data").textContent);
let CARDS = DATA.cards || [], DONE = DATA.done || [], BUSY = false, ERR = "";
const CAN = !!DATA.can;
let S = {g: "merge", pos: 0, view: "card", fv: "all"};
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, m => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[m]));
const fl = f => FIELD[f] || f.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/^./, m => m.toUpperCase());
const baseOf = id => id.split("@")[0];
const sectionOf = id => ALL().find(i => i.id === id) || ENTITY.includes(baseOf(id)) && { id };
/* BE3: the collection picked in the header ("" is All); a question with no collection shows only under All */
let COL = "";
try { COL = hydraPrefs.get("rv:col") || ""; } catch {}
const COLS = DATA.cols || [];
if (!COLS.includes(COL)) COL = "";
const inCol = c => !COL || (c.col || []).some(i => COLS[i] === COL);
const kept = c => { const b = subj(c); return inCol(c) && (SEL ? b === SEL : !b || !N[b] || side.shows(b)); };
/* an id is a kind, or a kind in a domain ("arch@security"; "arch@" the entities no domain holds); a bare entity kind is all of them */
const queue = id => {
  if (id === "done") return DONE;
  const [g, dom] = id.split("@");
  return CARDS.filter(c => c.g === g && kept(c) && (dom === undefined || (DOM.of[subj(c)] || [""]).includes(dom)));
};
const gidOf = c => c.g + (ENTITY.includes(c.g) ? "@" + ((DOM.of[subj(c)] || [""])[0]) : "");
const current = () => { const q = queue(S.g); return q[Math.min(S.pos, q.length - 1)]; };
const question = c => c.q || "Are these the same entity?";

/* ── answering: what each kind of card can be told ── */
function actions(c) {
  if (!CAN) return "";
  const b = (choice, label, cls = "", k = "") => `<button class="rv-btn ${cls}" data-answer="${esc(choice)}" data-key="${esc(c.key)}">${label}${k ? `<kbd>${k}</kbd>` : ""}</button>`;
  if (c.g === "done") return `<div class=rv-acts>${b("clear", "Undo", "", "U")}</div>`;
  if (c.type === "pair") return `<div class=rv-acts>${b("confirm", "Same", "yes", "Y")}${b("reject", "Different", "no", "N")}</div>`;
  if (c.type === "place") return `<div class=rv-acts>${b("confirm", "Yes", "yes", "Y")}${b("reject", "No", "no", "N")}</div>`;
  if (c.type === "arch" && c.opts.length > 1) {
    return `<div class=rv-acts>${b("both", "Both", "yes", "B")}${b("neither", "Neither", "no", "N")}${labelLink(c)}</div>`;
  }
  if (c.type === "arch") return `<div class=rv-acts>${b("confirm", "Yes", "yes", "Y")}${b("reject", "No", "no", "N")}${labelLink(c)}</div>`;
  if (c.type === "ref") return `<div class=rv-acts>${b("none", "Neither", "no", "N")}</div>`;   // a reference pin holds one record: Neither (names none of them); Neither only
  if (c.type === "end" || c.type === "date") return `<div class=rv-acts>${b("unknown", "Unknown", "no", "N")}</div>`;
  if (c.type === "ask") return `<div class=rv-acts>${b("dismiss", "Dismiss", "no")}</div>`;
  if (c.g === "stale" && (c.was === "confirmed" || c.was === "rejected"))
    return `<div class=rv-acts>${b(c.was === "confirmed" ? "confirm" : "reject", "Keep", "yes", "Y")}${b("clear", "Undo", "no", "U")}</div>`;
  return `<div class=rv-acts>${b("clear", "Remove", "no", "U")}</div>`;
}
/* An answer shows at once: the card leaves the queue and joins the decided, while the wiki writes it and rebuilds behind us
   (`building`). The page asks /review/state until the rebuild is done and then takes the queue as the new build has it.
   Answers go to the wiki one at a time, in the order given. */
const SAID = {pair: {confirm: "The same entity", reject: "Different entities"}, place: {confirm: "Yes, placed there", reject: "No, not there"},
              arch: {confirm: "Yes", reject: "No", both: "Yes", neither: "No"}};
function saidOf(c, choice) {
  if (c.type === "ref") return choice === "none" ? "Names nothing here" : (c.cands.find(x => x.id === choice) || {}).name || choice;
  if (c.type === "ask") return choice === "dismiss" ? "Dismissed" : choice.startsWith("text:") ? choice.slice(5) : c.opts[+choice - 1] || choice;
  if (c.type === "end" || c.type === "date") return choice === "unknown" ? "Unknown" : choice.startsWith("set:") ? choice.slice(4).split("|")[0] : choice;
  return (SAID[c.type] || {})[choice] || (c.g === "stale" ? "Kept" : choice);
}
function decide(k, choice) {          // the answer, as the page shows it before the wiki has built it
  const i = CARDS.findIndex(c => c.key === k);
  if (choice === "clear") { DONE = DONE.filter(c => c.key !== k); return; }
  if (i < 0) return;
  const c = CARDS[i];
  CARDS = CARDS.filter((_, j) => j !== i);
  DONE = [...DONE, {key: k, g: "done", q: question(c), said: saidOf(c, choice), gone: false, stale: false}];
}
let LINE = Promise.resolve(), REBUILD = false, ASKING = 0, PENDING = 0;
function answer(k, choice) {
  if (!CAN) return;
  ERR = ""; decide(k, choice); S.dv = null; S.tv = null; number();
  const q = queue(S.g);
  if (S.pos >= q.length) S.pos = Math.max(0, q.length - 1);
  drawList(); render();
  PENDING++;
  LINE = LINE.then(() => send(k, choice)).finally(() => PENDING--);
}
async function send(k, choice) {
  try {
    const r = await fetch("/review/answer", {method: "POST", body: JSON.stringify({key: k, choice}),
                                             headers: {"Content-Type": "application/json", "X-Hydra-Review": "1"}});
    const d = await r.json().catch(() => ({error: `The wiki answered ${r.status}`}));
    if (!r.ok || !d.ok) throw new Error(failed(d, r));
    if (d.building) REBUILD = true;
    watch();                                            // the queue as the wiki has it, once no rebuild runs
  } catch (e) { ERR = String(e.message || e); REBUILD = true; watch(); }
}
function take(d) {                    // the queue as the wiki has it: the card in view stays in view
  const here = current(), key = here && here.key;
  CARDS = d.cards; DONE = d.done; number();
  const q = queue(S.g), at = q.findIndex(c => c.key === key);
  S.pos = at >= 0 ? at : Math.min(S.pos, Math.max(0, q.length - 1));
  drawList(); render();
}
async function watch() {
  if (ASKING) return;
  ASKING = 1; render();
  try {
    for (;;) {
      await LINE;
      const d = await fetch("/review/state", {cache: "no-store"}).then(r => r.json());
      if (d.errors && d.errors.length) ERR = d.errors.join(" ");
      if (!d.building && PENDING === 0) { REBUILD = false; take(d); break; }
      await new Promise(f => setTimeout(f, 500));
    }
  } catch (e) { ERR = String(e.message || e); REBUILD = false; }
  ASKING = 0; render();
}
const COLBY = Object.fromEntries((DATA.cards || []).map(c => [c.key, c.col]));      // an answer sends the queue back without them
function number() { CARDS.forEach((c, i) => { c.o = i; c.col ??= COLBY[c.key]; }); DONE.forEach((c, i) => { c.g = "done"; c.o = CARDS.length + i; }); }
const byOrder = o => o < CARDS.length ? CARDS[o] : DONE[o - CARDS.length];

/* ── the entity a card is about: Selected in the right column (viewside.js, as on Labels) shows it and the action button
   follows it. Kinds: its entity; Ends and Dates: the person's. Duplicates, Mentions and Places name records, not entities
   yet, so they carry none. Picking an entity in the list narrows the queue to its questions. ── */
const N = DATA.nodes || {};
const subj = c => !c ? null : c.type === "arch" ? c.ent.body : c.type === "ask" ? (c.ent || {}).body || null
  : (c.type === "end" || c.type === "date") ? c.who.h : null;
let SEL = null, shown = null;
try { SEL = sessionStorage.getItem("rv:sel"); } catch {}
if (!N[SEL]) SEL = null;
const saveSel = () => { try { SEL ? sessionStorage.setItem("rv:sel", SEL) : sessionStorage.removeItem("rv:sel"); } catch {} };
const mk = (tag, attrs = {}, ...kids) => {
  const x = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) x.setAttribute(k, v);
  x.append(...kids.filter(k => k != null && k !== false));
  return x;
};
/* the right rail's list (viewside.js) holds the entities with an open question, each with how many */
const asked = b => CARDS.filter(c => subj(c) === b).length;
const side = HydraSide({el: document.querySelector(".vside"), key: "rv:filter", nodes: N, links: [], sets: DATA.sets, conf: DATA.conf,
  colour: () => "#888", title: b => N[b]?.t, onchange: () => { drawList(); render(); }, onclose: () => { SEL = null; saveSel(); drawList(); render(); },
  list: (b, shows) => asked(b) > 0 && shows(b), note: b => String(asked(b)), onfeature: f => select(f.b)});
const drawList = () => side.list();
function select(b) { SEL = b === SEL ? null : b; saveSel(); S.pos = 0; drawList(); render(); }
function carry(c) {
  const b = SEL || (S.view === "card" && c && c.g !== "done" ? subj(c) : null);
  if (b === shown) return;
  shown = b;
  if (b && N[b]) side.card({b, t: N[b].t, k: N[b].k, s: N[b].s}); else side.clear();
}
function narrowHtml() {
  return SEL && N[SEL] ? `<span class=rv-narrow>${esc(N[SEL].t)}<button data-unsel aria-label="Show all" title="Show all">×</button></span>` : "";
}

/* ── card bodies ── */
const MARK = {same: "✓", similar: "≈", diff: "≠", one: "·"};
const status = r => r[3] || (!r[1] || !r[2] ? "one" : r[1] === r[2] ? "same" : "diff");
function pairBody(c) {
  const all = c.rows.map((r, i) => [...r.slice(0, 3), status(r), (c.show || [])[i]]);
  const diffs = all.filter(r => r[3] !== "same").length;
  const rows = S.fv === "diff" ? all.filter(r => r[3] !== "same") : all;
  const cell = (v, h) => v ? (h || esc(v)) : `<span class=rv-none>—</span>`;     // h: the wiki's own html for the value (flag and country, a date as written)
  return `<div class=rv-toolbar><div class=rv-seg>
      <button data-fv=all class="${S.fv === "all" ? "on" : ""}">All ${all.length}</button>
      <button data-fv=diff class="${S.fv === "diff" ? "on" : ""}">Differences ${diffs}</button></div></div>
    <div class=rv-cmpw><table class=rv-cmp>
      <tr><th class=f></th><th><span class=nm>${esc(c.a.name)}</span></th><th><span class=nm>${esc(c.b.name)}</span></th></tr>
      ${rows.map(r => `<tr class=${r[3]}><td class=f><span class=m>${MARK[r[3]]}</span>${esc(fl(r[0]))}</td>
        <td>${cell(r[1], r[4]?.[0])}</td><td>${cell(r[2], r[4]?.[1])}</td></tr>`).join("") ||
        `<tr><td colspan=3 class=rv-hint>No differences.</td></tr>`}
    </table></div>`;
}
const option = ({v, d}, i, k) => CAN
  ? `<button class=rv-opt data-answer="${i + 1}" data-key="${esc(k)}"><span class=num>${i + 1}</span><span class=ov>${esc(v)}</span>${d ? `<span class=od>${esc(d)}</span>` : ""}</button>`
  : `<div class=rv-opt><span class=num>${i + 1}</span><span class=ov>${esc(v)}</span>${d ? `<span class=od>${esc(d)}</span>` : ""}</div>`;
const archChip = o => `<span class=rv-chip${o.colour ? ` style="--k:${esc(o.colour)}"` : ""}>${o.icon}${esc(o.label)}</span>`;
const entChip = e => `<span class="rv-chip plain">${e.icon}${esc(e.name)}</span>`;
const facts = f => `<dl class=rv-facts>${f.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
const labelLink = c => c.ent.body && CAN ? `<a class=rv-lablink href="/labelling#sel=${encodeURIComponent(c.ent.body)}&cmd=${encodeURIComponent("arch:" + c.opts[0].id)}">${c.ent.icon}Label this entry</a>` : "";
function archBody(c) {
  if (c.opts.length === 1) return `<div class=rv-carry>${entChip(c.ent)}<span>→</span>${archChip(c.opts[0])}</div>${facts(c.facts)}`;
  return `<div class=rv-carry>${entChip(c.ent)}</div>` + c.opts.map((o, i) => {
    const inner = `<span class=top><span class=num>${i + 1}</span>${archChip(o)}<span class=rv-meta>${o.score}%</span></span>${facts(o.facts)}`;
    return CAN ? `<button class="rv-opt arch" data-answer="${esc(o.id)}" data-n="${i + 1}" data-key="${esc(c.key)}">${inner}</button>`
               : `<div class="rv-opt arch">${inner}</div>`;
  }).join("");
}
const STATES = ["Assumed", "Inferred", "Reported", "Recalled", "Estimated", "Disputed", "Approximate"];
const dateRow = (k, id) => CAN ? `<div class=rv-dater data-key="${esc(k)}"><input id="rv-d-${id}" type=text inputmode=numeric placeholder="YYYY-MM-DD" maxlength=10 aria-label=Date value="${S.dv && S.dv.k === k ? esc(S.dv.d) : ""}">
    <select id="rv-s-${id}" aria-label=State><option value="">State</option>${STATES.map(s => `<option value="${s.toLowerCase()}"${S.dv && S.dv.k === k && S.dv.s === s.toLowerCase() ? " selected" : ""}>${s}</option>`).join("")}</select>
    <button class=rv-btn data-date="${id}" data-key="${esc(k)}" aria-label="Save the date">✓</button></div>` : "";
function putDate(k, id) {
  const d = $("rv-d-" + id).value.trim(), s = $("rv-s-" + id).value;
  S.dv = {k, d, s};
  if (!/^\d{4}(-\d{2}(-\d{2})?)?$/.test(d)) { ERR = "Give the date as YYYY, YYYY-MM or YYYY-MM-DD."; return render(); }
  if (!s) { ERR = "Needs a source, or a state."; return render(); }
  answer(k, "set:" + d + "|" + s);
}
const PAGE = h => "/e/" + encodeURIComponent(h);
const KIND = {Occupancy: "Post held", Employment: "Employer", Membership: "Member of"};
function endBody(c) {
  const hold = {choice: "holds", v: "Still holds", d: ""};
  const opts = c.cands.map(k => ({choice: k.choice, v: k.date, d: k.label, h: k.h, src: k.src}));
  const all = c.first === "holds" ? [hold, ...opts] : [...opts, hold];
  const row = (o, i) => {
    const inner = `<span class=num>${i + 1}</span><span class=ov>${esc(o.v)}</span>${o.d ? `<span class=od>${esc(o.d)}</span>` : ""}`;
    return CAN ? `<button class=rv-opt data-answer="${esc(o.choice)}" data-n="${i + 1}" data-key="${esc(c.key)}">${inner}</button>` : `<div class=rv-opt>${inner}</div>`;
  };
  return `<div class=rv-subject><div class=lab>${KIND[c.post.kind]}</div>
      <div class=nm><a href="${PAGE(c.who.h)}">${esc(c.who.name)}</a> · ${c.post.h ? `<a href="${PAGE(c.post.h)}">${esc(c.post.name)}</a>` : esc(c.post.name)}</div>
      <div class=rows><span class=k>Start</span><span>${esc(c.start)}</span></div></div>
    <div class=rv-sub>Until</div><div class=rv-opts>${all.map(row).join("")}</div>${dateRow(c.key, "end")}`;
}
function dateBody(c) {
  return `<div class=rv-subject><div class=lab>${esc(fl(c.prop))}</div>
      <div class=nm><a href="${PAGE(c.who.h)}">${esc(c.who.name)}</a></div></div>${dateRow(c.key, "new")}`;
}
/* a question an agent asked (reviewqueue.question_cards): its records, the quote it rests on, its options, an answer in words */
function askBody(c) {
  const rec = r => r.h ? `<a class="rv-chip plain" href="${PAGE(r.h)}">${esc(r.name)}</a>`
    : `<span class="rv-chip plain">${r.schema ? `<span class=rv-meta>${esc(r.schema)}</span>` : ""}${esc(r.name)}</span>`;
  const recs = c.recs.length ? `<div class=rv-carry>${c.recs.map(rec).join("")}</div>` : "";
  const where = [c.src, c.page ? "p. " + c.page : ""].filter(Boolean).join(" · ");
  const quote = c.quote ? `<blockquote class=rv-quote>${esc(c.quote)}${where ? `<cite>${esc(where)}</cite>` : ""}</blockquote>` : "";
  const opts = c.opts.length ? `<div class=rv-opts>${c.opts.map((v, i) => option({v}, i, c.key)).join("")}</div>` : "";
  const say = CAN ? `<div class="rv-dater rv-say" data-key="${esc(c.key)}"><input id=rv-say type=text maxlength=1500 aria-label=Answer
      value="${S.tv && S.tv.k === c.key ? esc(S.tv.v) : ""}"><button class=rv-btn data-say data-key="${esc(c.key)}" aria-label="Save the answer">✓</button></div>` : "";
  return recs + quote + opts + say;
}
function putSay(k) {
  const v = $("rv-say").value.trim();
  S.tv = {k, v};
  if (!v) { ERR = "Write an answer, or pick one."; return render(); }
  answer(k, "text:" + v);
}
function body(c) {
  if (c.type === "ask") return askBody(c);
  if (c.type === "end") return endBody(c);
  if (c.type === "date") return dateBody(c);
  if (c.type === "pair") return pairBody(c);
  if (c.type === "ref") return `<div class=rv-subject><div class=lab>Mentioned in · ${esc(c.in.field)}</div><div class=nm>${esc(c.in.name)}</div></div>
    <div class=rv-sub>Could be</div><div class=rv-opts>${c.cands.map((k, i) => option({v: k.name, d: k.d}, i, c.key)).join("")}</div>`;
  if (c.g === "done") return "";
  if (c.type === "arch") return archBody(c);
  if (c.type === "orphan") return facts(c.facts);
  return "";
}

function posHtml() {
  const q = queue(S.g);
  return q.length > 1 ? `<span class=rv-pos>${S.pos + 1} of ${q.length}<button data-nav=-1 ${S.pos === 0 ? "disabled" : ""} aria-label=Previous>‹</button><button data-nav=1 ${S.pos >= q.length - 1 ? "disabled" : ""} aria-label=Next>›</button></span>` : "";
}
const entityOf = c => c.type === "end" || c.type === "date" ? c.who.name : c.type === "arch" ? c.ent.name : "";
function nextHtml() {
  const q = queue(S.g), rows = q.map((c, i) => [c, i]).slice(S.pos + 1, S.pos + 6);
  return rows.length ? `<div class=rv-next><h2>Next</h2>${rows.map(([c, i]) => `<button class=rv-nx data-j=${i}><span>${esc(c.type === "pair" ? `${c.a.name} and ${c.b.name}` : question(c))}</span><small>${esc(entityOf(c))}</small></button>`).join("")}</div>` : "";
}
function cardHtml(c) {
  const why = c.why ? `<p class=why>${esc(c.why)}</p>` : "";
  const said = c.g === "done" ? `<div class=rv-said><span class=lab>You said</span><b>${esc(c.said)}</b></div>`
    + (c.gone ? `<p class=rv-note>The last build no longer asks this; undoing it only removes the line.</p>`
       : c.stale ? `<p class=rv-note>The records behind it have changed since.</p>` : "") : "";
  return `<article class=rv-panel>
    <div class=qhead><div class=qmeta><span class="rv-tag ${c.g}">${TAG[c.g]}</span>${posHtml()}</div>
      <h2>${esc(question(c))}</h2>${why}${actions(c)}</div>
    ${body(c) ? `<div class=rv-body>${body(c)}</div>` : ""}${said}
  </article>`;
}

function listHtml() {
  const seen = new Set();
  const rows = ALL().flatMap(it => queue(it.id).filter(c => !seen.has(c.o) && seen.add(c.o)).map(c =>
    `<tr class=row data-goto="${c.o}"><td><span class="rv-tag ${c.g}">${TAG[c.g]}</span></td>
      <td>${c.type === "pair" ? `${esc(c.a.name)} <span class=rv-meta>and</span> ${esc(c.b.name)}` : esc(question(c))}${c.g === "done" ? ` <span class=rv-meta>— ${esc(c.said)}</span>` : ""}</td><td class=go>Open</td></tr>`));
  return rows.length ? `<table class=rv-list><tr><th style="width:8rem">Kind</th><th>Question</th><th></th></tr>${rows.join("")}</table>`
    : emptyHtml();
}
function emptyHtml() {
  const next = ALL().find(it => it.id !== "done" && queue(it.id).length);
  return `<div class=rv-empty><div class=big>✓</div>
    ${next ? `<a class=next data-g="${next.id}" href="#${next.id}">${esc(next.label)} ${queue(next.id).length}</a>` : ""}</div>`;
}
function stageHtml() {
  if (S.view === "list") return listHtml();
  const c = current();
  const err = ERR ? `<p class=rv-err>${esc(ERR)}</p>` : "";
  return c ? err + cardHtml(c) + nextHtml() : emptyHtml();
}
function menuHtml() {
  return menu().map(s => {
    const items = s.items.map(it => ({it, n: queue(it.id).length})).filter(x => !x.it.hide || x.n);
    return items.length ? `<h2>${esc(s.h)}</h2>` + items.map(({it, n}) => {
      const on = it.id === S.g && S.view === "card";
      return `<a href="#${it.id}" data-g="${it.id}"${on ? " aria-current=page" : ""}${n ? "" : " class=zero"}>${it.label}<small>${n || "✓"}</small></a>`;
    }).join("") : "";
  }).join("");
}

function render() {
  const y = window.scrollY;
  $("rv-prog").innerHTML = (BUSY || REBUILD ? '<i class=rv-spin role=status aria-label="Rebuilding"></i>' : "") + narrowHtml();
  $("rv-menu").innerHTML = menuHtml();
  $("rv-stage").innerHTML = stageHtml();
  $("rv-vcard").classList.toggle("on", S.view === "card"); $("rv-vlist").classList.toggle("on", S.view === "list");
  carry(S.view === "card" ? current() : null);
  fitNext();
  window.scrollTo(0, y);
}

function fitNext() {          // the Next list gives up rows, last first, rather than make the stage scroll
  const st = $("rv-stage"), n = st.querySelector(".rv-next");
  if (!n || !st.clientHeight) return;
  const rows = [...n.querySelectorAll(".rv-nx")];
  while (rows.length && st.scrollHeight > st.clientHeight + 1) rows.pop().remove();
  if (!rows.length) n.remove();
}
addEventListener("resize", () => { if (!BUSY) render(); });

/* ── moving about ── */
function toTop() {           // a new card: bring its top into view, and only when it is not already
  const r = $("rv-stage").getBoundingClientRect();
  if (r.top < 0) window.scrollTo(0, window.scrollY + r.top - 24);
}
function go(g) { S.g = g; S.pos = 0; S.view = "card"; S.fv = "all"; history.replaceState(null, "", "#" + g); render(); toTop(); }
function nav(d) { const q = queue(S.g); if (!q.length) return; S.pos = Math.max(0, Math.min(q.length - 1, S.pos + d)); S.fv = "all"; render(); toTop(); }

root.addEventListener("click", e => {
  if (e.target.closest("[data-unsel]")) return select(SEL);
  const dt = e.target.closest("[data-date]");
  if (dt) return putDate(dt.dataset.key, dt.dataset.date);
  const sy = e.target.closest("[data-say]");
  if (sy) return putSay(sy.dataset.key);
  const t = e.target.closest("[data-answer],[data-g],[data-j],[data-nav],[data-fv],[data-goto]");
  if (!t) return;
  const d = t.dataset;
  if (d.answer !== undefined) answer(d.key, d.answer);
  else if (d.g !== undefined) { e.preventDefault(); go(d.g); }
  else if (d.j !== undefined) { S.pos = +d.j; S.fv = "all"; render(); toTop(); }
  else if (d.nav !== undefined) nav(+d.nav);
  else if (d.fv !== undefined) { S.fv = d.fv; render(); }
  else if (d.goto !== undefined) { const c = byOrder(+d.goto); S.view = "card"; S.g = gidOf(c); S.pos = queue(S.g).indexOf(c); render(); toTop(); }
});
$("rv-vcard").onclick = () => { S.view = "card"; render(); };
$("rv-vlist").onclick = () => { S.view = "list"; render(); };
if ($("rv-reset")) $("rv-reset").onclick = async () => {       // forget this page's answers: the count first, then the same rebuild an answer makes
  if (BUSY || !CAN) return;
  const post = body => fetch("/review/reset", {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Hydra-Review": "1"}})
    .then(async r => { const d = await r.json().catch(() => ({error: `The wiki answered ${r.status}`})); if (!r.ok || !d.ok) throw new Error(failed(d, r)); return d; });
  try {
    const n = (await post({preview: true})).count;
    if (!n) return;
    if (!confirm(`Reset ${n} answer${n === 1 ? "" : "s"}?`)) return;
    BUSY = true; ERR = ""; root.classList.add("busy"); render();
    const d = await post({});
    CARDS = d.cards; DONE = d.done; S.dv = null; S.pos = 0; number();
  } catch (e) { ERR = String(e.message || e); }
  BUSY = false; root.classList.remove("busy"); drawList(); render();
};
$("rv-helpbtn").onclick = () => $("rv-help").classList.add("on");
$("rv-help").onclick = e => { if (e.target === $("rv-help")) $("rv-help").classList.remove("on"); };

document.addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.closest(".rv-say")) return putSay(e.target.closest(".rv-say").dataset.key);
  if (e.key === "Enter" && e.target.closest(".rv-dater")) { const b = e.target.closest(".rv-dater").querySelector("[data-date]"); return putDate(b.dataset.key, b.dataset.date); }
  if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
  const help = $("rv-help");
  if (e.key === "Escape") return help.classList.remove("on");
  if (e.key === "?") return help.classList.toggle("on");
  if (help.classList.contains("on")) return;
  if (e.key === "ArrowRight") nav(1);
  else if (e.key === "ArrowLeft") nav(-1);
  else if (S.view === "card" && /^[ynub1-9]$/i.test(e.key)) {      // the card's own buttons, by their keys
    const k = e.key.toLowerCase(), want = {y: "confirm", n: "reject", u: "clear", b: "both"}[k] || k;
    const bs = [...document.querySelectorAll("#rv-stage [data-answer]")];
    const b = bs.find(x => x.dataset.answer === want || x.dataset.n === k) || (k === "y" && bs.find(x => x.classList.contains("yes") || x.dataset.answer === "holds"))
      || (k === "n" && bs.find(x => x.dataset.answer === "neither" || x.dataset.answer === "none" || x.dataset.answer === "unknown"));
    if (b) answer(b.dataset.key, b.dataset.answer);
  }
});

function fromHash() {
  const [hg, ...rest] = location.hash.slice(1).split("/"), hp = rest.join("/");
  S.view = "card"; S.fv = "all"; S.pos = 0;
  if (sectionOf(hg)) {
    S.g = hg; S.pos = Math.max(0, (+hp || 1) - 1);
    if (hp && !/^\d+$/.test(hp)) {                 // a card by its key, as the Timeline's ? caps link to it
      const key = decodeURIComponent(hp);
      let i = queue(hg).findIndex(c => c.key === key);
      if (i < 0 && (i = DONE.findIndex(c => c.key === key)) >= 0) S.g = "done";
      S.pos = Math.max(0, i);
    }
  } else S.g = (ALL().find(i => queue(i.id).length) || {id: "merge"}).id;
}
number();
{
  const pick = $("rv-col");
  if (pick && COLS.length) {
    pick.replaceChildren(...["", ...COLS].map(t => Object.assign(document.createElement("option"), {value: t, textContent: t || "All", selected: t === COL})));
    pick.hidden = false;
    pick.onchange = () => {
      COL = pick.value; S.pos = 0;
      try { hydraPrefs.set("rv:col", COL); } catch {}
      S.g = (ALL().find(i => queue(i.id).length) || {id: S.g}).id;
      drawList(); render();
    };
  }
}
fromHash();
drawList();
render();
window.addEventListener("hashchange", () => { fromHash(); render(); });
})();
