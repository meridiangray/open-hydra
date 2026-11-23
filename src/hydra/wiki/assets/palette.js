/* palette.js — the Settings page's Palette: a reader picks a theme (hydra's, a theme file, an installed VS Code
   theme) for this browser. Kept by hydraPrefs (the server, with the browser as cache) as `hydra-theme`; every page lays /theme/<name>.css over the archive's
   colours (site.THEME_PICK). A theme with one mode only also sets the mode (`hydra-theme-mode`). */
(function () {
    var r = document.documentElement;
    var get = function (k) { try { return hydraPrefs.get(k) || ''; } catch (e) { return ''; } };
    var put = function (k, v) { try { if (v) hydraPrefs.set(k, v); else hydraPrefs.remove(k); } catch (e) {} };
    function mark() {
        var c = get('hydra-theme');
        [].forEach.call(document.querySelectorAll('.pal'), function (b) { b.setAttribute('aria-pressed', String(b.dataset.theme === c)); });
    }
    document.addEventListener('click', function (ev) {
        var b = ev.target.closest && ev.target.closest('.pal');
        if (!b) return;
        var t = b.dataset.theme, m = b.dataset.mode || '', had = get('hydra-theme-mode');
        put('hydra-theme', t);
        put('hydra-theme-mode', t ? m : '');
        var l = document.getElementById('hydra-theme');
        if (!t) {
            if (l) l.remove();
            r.removeAttribute('data-theme');
        } else {
            if (!l) { l = document.createElement('link'); l.rel = 'stylesheet'; l.id = 'hydra-theme'; document.head.appendChild(l); }
            l.href = '/theme/' + encodeURIComponent(t) + '.css';
            r.setAttribute('data-theme', t);
        }
        if (m) r.setAttribute('data-mode', m);                 /* a one-mode theme sets the mode */
        else if (had) {                                        /* leaving one: back to the reader's own choice */
            var own = get('hydra-mode');
            if (own) r.setAttribute('data-mode', own); else r.removeAttribute('data-mode');
        }
        mark();
    });
    var q = document.querySelector('.pal-q');
    if (q) q.oninput = function () {
        var v = q.value.toLowerCase();
        [].forEach.call(document.querySelectorAll('.pal-more .pal'), function (b) { b.hidden = !!v && b.textContent.toLowerCase().indexOf(v) < 0; });
    };
    mark();
})();
