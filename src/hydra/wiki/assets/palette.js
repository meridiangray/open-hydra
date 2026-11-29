/* palette.js — the Settings page's Palette: a reader picks a theme (hydra's, a theme file, an installed VS Code
   theme) for this browser. Kept by hydraPrefs (the server, with the browser as cache) as `hydra-theme`; every page lays /theme/<name>.css over the archive's
   colours (site.THEME_PICK). Every theme has one mode, kept as `hydra-theme-mode` and set on <html> (mode.js). */
(function () {
    var r = document.documentElement;
    var get = function (k) { try { return hydraPrefs.get(k) || ''; } catch (e) { return ''; } };
    var put = function (k, v) { try { if (v) hydraPrefs.set(k, v); else hydraPrefs.remove(k); } catch (e) {} };
    /* B74: a stored pick of a theme the wiki no longer offers is the default again */
    var gone = { tan: 1, solarized: 1 };
    if (gone[get('hydra-theme')]) { put('hydra-theme', 'dune'); put('hydra-theme-mode', 'light'); }
    function mark() {
        var c = get('hydra-theme');
        [].forEach.call(document.querySelectorAll('.pal'), function (b) { b.setAttribute('aria-pressed', String(b.dataset.theme === c)); });
    }
    document.addEventListener('click', function (ev) {
        var b = ev.target.closest && ev.target.closest('.pal');
        if (!b) return;
        var t = b.dataset.theme, m = b.dataset.mode || '';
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
        r.setAttribute('data-mode', m || window.hydraThemeMode && hydraThemeMode() || 'light');   /* the theme's one mode */
        mark();
    });
    /* B128: a long grid folds under one disclosure and stays as the reader left it: `hydra-pal-open`, {all: 0 | 1} */
    var openMap = {};
    try { openMap = JSON.parse(get('hydra-pal-open') || '{}') || {}; } catch (e) {}
    [].forEach.call(document.querySelectorAll('details.pal-more[data-k]'), function (d) {
        var k = d.dataset.k;
        if (k in openMap) d.open = !!openMap[k];
        d.addEventListener('toggle', function () { openMap[k] = d.open ? 1 : 0; put('hydra-pal-open', JSON.stringify(openMap)); });
    });
    mark();
})();
