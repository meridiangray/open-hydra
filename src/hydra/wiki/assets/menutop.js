/* menutop.js - the left menu as a row of icon buttons (Settings > Menu: Top, key hydra-menu, machine-scoped). The left column
   is hidden by CSS (html[data-menu=top]); this builds the strip from the rail's own links: the archive logo (Home), the quick
   links, each group's icons with a separator between groups, Search (opens the field below), then Archive settings, Settings
   and the theme. In the desktop app it sits in the window bar between its left and right groups; in a browser it is a
   centred strip at the top of the page. */
(function () {
    var ID = 'hydra-menutop', root = document.documentElement;
    var mk = function (tag, attrs) { var x = document.createElement(tag); for (var k in attrs || {}) x.setAttribute(k, attrs[k]); return x; };
    var copy = function (el, label) {
        var c = el.cloneNode(true);
        label = label || el.getAttribute('aria-label') || el.getAttribute('data-tip') || '';
        c.removeAttribute('data-tip');
        c.setAttribute('title', label); c.setAttribute('aria-label', label);
        return c;
    };
    function search(btn, h) {
        var f = document.getElementById('mt-find');
        if (f) { f.remove(); return; }
        var src = h.querySelector('form.find');
        f = mk('form', {id: 'mt-find', action: src ? src.getAttribute('action') : '/search', role: 'search'});
        var i = mk('input', {name: 'q', type: 'search', placeholder: 'Search...', 'aria-label': 'Search', autocomplete: 'off'});
        f.appendChild(i);
        var r = btn.getBoundingClientRect();
        f.style.top = (r.bottom + 4) + 'px';
        f.style.left = Math.max(8, Math.min(r.left + r.width / 2 - 132, innerWidth - 276)) + 'px';
        document.body.appendChild(f);
        i.focus();
        var off = function (e) {
            if (e.type === 'keydown' ? e.key === 'Escape' : !f.contains(e.target) && !btn.contains(e.target)) {
                f.remove(); document.removeEventListener('pointerdown', off, true); document.removeEventListener('keydown', off, true);
            }
        };
        document.addEventListener('pointerdown', off, true); document.addEventListener('keydown', off, true);
    }
    function build() {
        var old = document.getElementById(ID);
        if (old) old.remove();
        var f = document.getElementById('mt-find'); if (f) f.remove();
        root.removeAttribute('data-menutop-bar');
        if (root.getAttribute('data-menu') !== 'top' || root.getAttribute('data-bar') === 'desktop') return;       // B113: the launcher is the menu under Bar: Desktop
        var h = document.getElementById('site'); if (!h) return;
        var s = mk('nav', {id: ID, 'aria-label': 'Main menu'});     // the strip's gaps still drag the window; only its buttons are ignored (below)
        var sep = function () { if (s.lastChild && !s.lastChild.classList.contains('mt-sep')) s.appendChild(mk('span', {class: 'mt-sep', 'aria-hidden': 'true'})); };
        var brand = h.querySelector('a.brand'), mark = brand && brand.querySelector('img.logo, .mono');
        if (brand && mark) {
            var a = mk('a', {href: brand.getAttribute('href'), class: 'mt-logo', title: 'Home', 'aria-label': 'Home'});
            a.appendChild(mark.cloneNode(true)); s.appendChild(a); sep();
        }
        [].forEach.call(h.querySelectorAll('.quick a'), function (x) { s.appendChild(copy(x)); });
        [].forEach.call(h.querySelectorAll('.navgroup .ri'), function (g) {
            var items = [].filter.call(g.children, function (x) { return x.tagName === 'A'; });
            if (!items.length) return;
            sep(); items.forEach(function (x) { s.appendChild(copy(x)); });
        });
        sep();
        var sb = mk('button', {type: 'button', title: 'Search', 'aria-label': 'Search', class: 'mt-search'});
        var si = h.querySelector('.find-ic'); if (si) sb.innerHTML = si.innerHTML;
        sb.addEventListener('click', function () { search(sb, h); });
        s.appendChild(sb);
        [].forEach.call(h.querySelectorAll('.tools .row>a'), function (x) { s.appendChild(copy(x, '')); });
        [].forEach.call(s.querySelectorAll('a, button'), function (x) { x.setAttribute('data-webview-ignore', ''); });   // owner 2026-11-20: the window must drag from the bar around the icons
        var bar = root.hasAttribute('data-hydra-desktop') && document.getElementById('hydra-windowbar');
        if (bar) { bar.insertBefore(s, bar.querySelector('.window-title')); root.setAttribute('data-menutop-bar', ''); }
        else document.body.insertBefore(s, document.body.firstChild);
    }
    /* B113: every entry of the rail's nav table as the page drew it (frame.py `group`: the list and its icon tiles come from one loop); the
       taskbar's launcher reads this, it keeps no menu of its own: [{group, title, href, soon, cur, svg}] */
    window.hydraNavEntries = function () {
        var out = [], h = document.getElementById('site');
        if (!h) return out;
        [].forEach.call(h.querySelectorAll('nav .navgroup'), function (g) {
            var head = g.querySelector('h2'), tiles = g.querySelector('.ri');
            if (!tiles) return;
            [].forEach.call(tiles.children, function (t) {
                var a = t.tagName === 'A', tl = t.querySelector('.tl'), svg = t.querySelector('svg');
                out.push({group: head ? head.textContent.trim() : '', title: tl ? tl.textContent : (t.getAttribute('aria-label') || ''), href: a ? t.getAttribute('href') : '',
                          soon: !a, cur: t.hasAttribute('aria-current'), svg: svg ? svg.outerHTML : ''});
            });
        });
        return out;
    };
    window.hydraMenuTop = build;
    var tries = 0;
    function start() {
        if (root.getAttribute('data-menu') !== 'top' || root.getAttribute('data-bar') === 'desktop') return;
        if (root.hasAttribute('data-hydra-desktop') && !document.getElementById('hydra-windowbar') && tries++ < 60) { setTimeout(start, 50); return; }
        build();
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
    window.addEventListener('pageshow', function (e) { if (e.persisted) start(); });
})();
