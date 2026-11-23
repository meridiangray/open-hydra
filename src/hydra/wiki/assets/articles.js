/* articles.js — D11: the editor for an entry's article sections (Editor view, live server only).
   Edit forks an imported section; Add, Up, Down, Delete change the list; Preview asks the server to draw the text. */
(function () {
var root = document.querySelector('.articles');
if (!root || root.dataset.ready) return;
root.dataset.ready = 1;
var body = root.dataset.body;

function post(route, data) {
    data.body = body;
    return fetch(route, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Hydra-Review': '1'}, body: JSON.stringify(data)})
        .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || 'Not saved'); return j; }); });
}
function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
}
function button(label, fn, cls) {
    var b = el('button', cls, label);
    b.type = 'button';
    b.addEventListener('click', fn);
    return b;
}

function form(host, sec) {
    var f = el('form', 'art-form');
    var h = el('input', 'art-h');
    h.type = 'text'; h.placeholder = 'Heading'; h.maxLength = 200; h.setAttribute('aria-label', 'Heading');
    h.value = sec ? sec.dataset.heading : '';
    var t = el('textarea', 'art-t');
    t.rows = 10; t.setAttribute('aria-label', 'Text');
    t.value = sec ? sec.querySelector('.art-raw').value : '';
    var prev = el('div', 'art-text art-prev');
    prev.hidden = true;
    var err = el('p', 'art-err');
    err.hidden = true;
    var bar = el('div', 'art-bar');
    var show = false;
    var pv = button('Preview', function () {
        show = !show;
        prev.hidden = !show; t.hidden = show;
        pv.textContent = show ? 'Edit text' : 'Preview';
        if (show) post('/article/preview', {text: t.value}).then(function (j) { prev.innerHTML = j.html; }, function (e) { prev.textContent = e.message; });
    });
    var save = button('Save', function () {
        save.disabled = true;
        post(sec ? '/article/edit' : '/article/add', {id: sec ? sec.dataset.id : '', heading: h.value, text: t.value})
            .then(function () { location.reload(); }, function (e) { save.disabled = false; err.textContent = e.message; err.hidden = false; });
    }, 'primary');
    var cancel = button('Cancel', function () { f.remove(); if (sec) sec.hidden = false; else addBar.hidden = false; });
    bar.append(save, pv, cancel);
    f.append(h, t, prev, err, bar);
    f.addEventListener('submit', function (e) { e.preventDefault(); });
    host.after(f);
    h.focus();
}

var addBar = root.querySelector('.art-add');
root.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-a]');
    if (!b || b.disabled) return;
    var a = b.dataset.a, sec = b.closest('.art');
    if (a === 'add') { addBar.hidden = true; form(addBar, null); return; }
    if (a === 'edit') { sec.hidden = true; form(sec, sec); return; }
    if (a === 'delete' && !b.dataset.sure) {
        b.dataset.sure = 1; b.textContent = 'Delete this section?';
        setTimeout(function () { b.textContent = 'Delete'; delete b.dataset.sure; }, 4000);
        return;
    }
    var route = {up: '/article/move', down: '/article/move', delete: '/article/delete'}[a];
    post(route, {id: sec.dataset.id, delta: a === 'up' ? -1 : 1})
        .then(function () { location.reload(); }, function (x) { b.title = x.message; });
});
})();
