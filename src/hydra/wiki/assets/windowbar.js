/* The window bar: the desktop shell injects this file at page creation (hydra-desktop/shell/CMakeLists.txt reads it); a browser gets
   it from the wiki's pages (site.py), without the window's own controls (minimize, maximize, close, the resize edge),
   which only the shell can work. Archives and Save show where the desktop server answers. */
(() => {
    if (window !== window.top || location.protocol !== 'http:' || !/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) {
        document.documentElement.removeAttribute('data-bar');      // B113: Bar: Bottom and Desktop belong to the window bar, which only the local server's pages mount
        return;
    }
    if (document.currentScript && window.saucer) return;        // the page's copy, in the shell: the shell's own copy runs
    let native = false;                                         // set when the bar mounts: the shell's bridge is there by then
    if (window.__hydraBar) return;
    window.__hydraBar = true;
    const style = document.createElement('style');
    style.textContent = `
html[data-hydra-desktop]{--frame-gap:.75rem;--content-inset:clamp(1rem,3vw,2rem);--windowbar-row:54px;--windowbar-height:calc(var(--windowbar-row) + 1.5rem);height:100%;overflow:hidden;scrollbar-gutter:auto}
html[data-hydra-desktop] body{display:block;height:100dvh;margin:0;padding:var(--frame-gap);overflow-y:auto;scroll-padding-top:var(--windowbar-height)}
html[data-hydra-desktop] header.site,html[data-hydra-desktop] nav.rail{top:calc(var(--windowbar-height) - var(--frame-gap));margin:var(--frame-gap) 0;max-height:calc(100dvh - var(--windowbar-height) - var(--frame-gap))}
html[data-hydra-desktop] main{max-width:none;padding:0 var(--content-inset) 3rem}
html[data-hydra-desktop] footer{max-width:none;padding-inline:var(--content-inset)}
html[data-hydra-desktop] .right>header.top{width:auto;max-width:none;margin:0 var(--content-inset) .85rem}
html[data-hydra-desktop] .right>section.stage{max-width:none;padding:0 var(--content-inset) 3rem}
html[data-hydra-desktop] main>.hero.front{margin-top:0}
@media(min-width:64rem){html[data-hydra-desktop] body{display:grid;grid-template-columns:15rem minmax(0,1fr);grid-template-rows:var(--windowbar-row) minmax(0,1fr);gap:var(--frame-gap);align-items:start}html[data-hydra-desktop] header.site,html[data-hydra-desktop] nav.rail{margin:0;height:calc(100dvh - var(--windowbar-height) - var(--frame-gap))}}
#hydra-windowbar{box-sizing:content-box;position:sticky;top:0;grid-column:1/-1;height:calc(var(--windowbar-row) - 2px);z-index:2147483600;display:flex;align-items:center;gap:12px;padding-left:14px;border:1px solid var(--line,#d6d4ce);border-radius:var(--radius,12px);overflow:hidden;background:var(--panel,#f6f5f1);color:var(--ink,#242421);font:12px/1 var(--sans,system-ui,sans-serif);user-select:none;app-region:drag;-webkit-app-region:drag;view-transition-name:hydra-windowbar}
#hydra-windowbar .window-brand{display:flex;align-items:center;gap:8px;flex:none;font-weight:650;letter-spacing:.025em}
#hydra-windowbar .window-mark svg{display:block;width:14px;height:14px;fill:currentColor;stroke:none}
#hydra-windowbar .window-mark{display:grid;place-items:center;width:22px;height:22px;box-sizing:border-box;border:1.5px solid color-mix(in srgb,var(--accent,#1d4f9e) 45%,white);border-radius:6px;background:var(--accent,#1d4f9e);color:#faf6ee}   /* the app icon's tile in the theme's accent (owner: the mark was faint; it follows the theme) */
#hydra-windowbar .window-divider{height:14px;width:1px;flex:none;background:var(--line,#d6d4ce)}
#hydra-windowbar .window-nav{display:flex;align-self:stretch;flex:none;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-windowbar .window-nav button{width:34px}
#hydra-windowbar .window-nav button:disabled{opacity:.35;background:transparent}
#hydra-windowbar .window-title{min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted,#666760)}
html:not([data-hydra-shell]) #hydra-windowbar{padding-right:6px}
#hydra-windowbar:not([data-desktop]) .archives-link{display:none}
#hydra-windowbar .archives-link{color:inherit;text-decoration:none;padding:8px 10px;border-radius:6px;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-windowbar .archives-link:hover{background:color-mix(in srgb,var(--ink,#242421) 9%,transparent)}
#hydra-windowbar .window-controls{display:flex;align-self:stretch;flex:none;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-windowbar button{display:grid;place-items:center;width:46px;height:100%;margin:0;padding:0;border:0;border-radius:0;background:transparent;color:inherit;cursor:default;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-windowbar button:hover{background:color-mix(in srgb,var(--ink,#242421) 9%,transparent)}
#hydra-windowbar button:active{background:color-mix(in srgb,var(--ink,#242421) 15%,transparent)}
#hydra-windowbar button:focus-visible{outline:2px solid var(--accent,#586c50);outline-offset:-4px}
#hydra-windowbar button[data-action=close]:hover{background:#c42b1c;color:white}
#hydra-windowbar button[data-action=close]:active{background:#a92216;color:white}
#hydra-windowbar svg{width:12px;height:12px;fill:none;stroke:currentColor;stroke-width:1;pointer-events:none}
:is(#hydra-windowbar,#hydra-taskbar) .restore{display:none}
html[data-window-maximized] :is(#hydra-windowbar,#hydra-taskbar) .maximize{display:none}
html[data-window-maximized] :is(#hydra-windowbar,#hydra-taskbar) .restore{display:block}
/* Bar: Desktop in the shell: the window's own controls stand at the taskbar's right in the window bar's control styling; nothing else of the taskbar is restyled */
html[data-hydra-shell] #hydra-taskbar{padding-right:0;overflow:hidden;app-region:drag;-webkit-app-region:drag}
#hydra-taskbar .window-controls{display:flex;align-self:stretch;flex:none;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-taskbar .window-controls button{display:grid;place-items:center;width:46px;height:100%;margin:0;padding:0;border:0;border-radius:0;background:transparent;color:inherit;cursor:default;app-region:no-drag;-webkit-app-region:no-drag}
#hydra-taskbar .window-controls button:hover{background:color-mix(in srgb,var(--ink,#242421) 9%,transparent)}
#hydra-taskbar .window-controls button:active{background:color-mix(in srgb,var(--ink,#242421) 15%,transparent)}
#hydra-taskbar .window-controls button:focus-visible{outline:2px solid var(--accent,#586c50);outline-offset:-4px}
#hydra-taskbar .window-controls button[data-action=close]:hover{background:#c42b1c;color:white}
#hydra-taskbar .window-controls button[data-action=close]:active{background:#a92216;color:white}
#hydra-taskbar .window-controls svg{width:12px;height:12px;fill:none;stroke:currentColor;stroke-width:1;pointer-events:none}
#hydra-taskbar :is(button,a,input){app-region:no-drag;-webkit-app-region:no-drag}
html[data-window-inactive] #hydra-windowbar .window-brand{opacity:.65}
#hydra-window-resize{position:fixed;inset:0 0 auto;height:4px;z-index:2147483601;cursor:ns-resize;app-region:no-drag;-webkit-app-region:no-drag}
html[data-window-maximized] #hydra-window-resize{display:none}
/* Bar: Bottom and Desktop leave the window's top edge empty: this invisible strip, as tall as the frame gap above the page, is the window's handle there (under Bar: Top the top bar is) */
#hydra-top-drag{display:none}
html[data-bar] #hydra-top-drag{display:block;position:fixed;inset:0 0 auto;height:var(--frame-gap);z-index:2147483599;app-region:drag;-webkit-app-region:drag}
#hydra-scroll-fade{position:fixed;top:0;height:calc(var(--windowbar-height) + 1rem);z-index:30;pointer-events:none;opacity:0;background:linear-gradient(to bottom,var(--bg) calc(var(--windowbar-height) - var(--frame-gap)),transparent);transition:opacity .12s;view-transition-name:hydra-scroll-fade}
html[data-content-scrolled] #hydra-scroll-fade{opacity:1}
@media(prefers-reduced-motion:reduce){#hydra-scroll-fade{transition:none}}
/* B64: the bar stays still across a page change: frame.py's VT block holds its view-transition rules */
@media print{#hydra-windowbar,#hydra-window-resize,#hydra-top-drag,#hydra-scroll-fade{display:none!important}html[data-hydra-desktop]{height:auto;overflow:visible}html[data-hydra-desktop] body{height:auto;margin:0;overflow:visible}}
`;
    const prepare = () => {
        if (!document.documentElement) return false;
        document.documentElement.setAttribute('data-hydra-desktop', '');
        document.documentElement.append(style);
        return true;
    };
    if (!prepare()) {
        const observer = new MutationObserver(() => { if (prepare()) observer.disconnect(); });
        observer.observe(document, {childList:true});
    }
    /* the soft edge where the page scrolls under the bar (at the top; for Bar: Bottom and Desktop, at the foot, while more lies below) */
    const mountFade = () => {
        const root = document.documentElement, low = !!root.getAttribute('data-bar');
        const page = document.querySelector('.page, .right') || document.querySelector('main');
        const fade = document.createElement('div');
        fade.id = 'hydra-scroll-fade';
        fade.setAttribute('aria-hidden', 'true');
        const body = document.body;
        const updateScroll = () => {
            root.style.setProperty('--bar-sb', Math.max(0, body.offsetWidth - body.clientWidth) + 'px');    // the page's own scrollbar: a bar at the foot stays clear of it
            root.toggleAttribute('data-content-scrolled', !!page && (low ? body.scrollHeight - body.scrollTop - body.clientHeight > 2 : body.scrollTop > 0));
        };
        const updateFade = () => {
            if (!page) return;
            const bounds = page.getBoundingClientRect();
            fade.style.left = bounds.left + 'px';
            fade.style.width = bounds.width + 'px';
        };
        if (page) {
            body.prepend(fade);
            new ResizeObserver(() => { updateFade(); updateScroll(); }).observe(page);
            body.addEventListener('scroll', updateScroll, {passive: true});
            window.addEventListener('resize', () => { updateFade(); updateScroll(); });
        }
        return {updateFade, updateScroll};
    };
    const CONTROLS = `<div class="window-controls" data-webview-ignore><button type="button" data-action="minimize" title="Minimize" aria-label="Minimize window"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M1 6.5h10"/></svg></button><button type="button" data-action="maximize" title="Maximize" aria-label="Maximize window"><svg class="maximize" viewBox="0 0 12 12" aria-hidden="true"><rect x="1.5" y="1.5" width="7" height="7"/></svg><svg class="restore" viewBox="0 0 12 12" aria-hidden="true"><path d="M3.5 3.5v-2h7v7h-2"/><rect x="1.5" y="3.5" width="7" height="7"/></svg></button><button type="button" data-action="close" title="Close" aria-label="Close window"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="m1.5 1.5 9 9m0-9-9 9"/></svg></button></div>`;
    /* The window's own parts, for whichever bar carries them (the window bar, or the taskbar under Bar: Desktop): the controls and what they do, the resize edge, the maximized / inactive marks, and the shell's chrome colour. */
    const windowParts = bar => {
        const root = document.documentElement;
        const controls = bar.querySelector('.window-controls');
        const maximize = bar.querySelector('[data-action=maximize]');
        const setMaximized = value => {
            root.toggleAttribute('data-window-maximized', value);
            maximize.title = value ? 'Restore' : 'Maximize';
            maximize.setAttribute('aria-label', value ? 'Restore window' : 'Maximize window');
        };
        const updateFocus = () => root.toggleAttribute('data-window-inactive', !document.hasFocus());
        const syncColor = () => {
            if (!native) return;
            const rgb = getComputedStyle(bar).backgroundColor.match(/[\d.]+/g);
            if (!rgb || rgb.length < 3) return;
            const hex = rgb.slice(0,3).map(n => Math.round(Number(n)).toString(16).padStart(2,'0')).join('');
            window.saucer.internal.message('hydra:chrome:' + hex);
        };
        if (!native) controls.remove();
        else {
            controls.addEventListener('click', async event => {
                const button = event.target.closest('button');
                if (!button) return;
                if (button.dataset.action === 'minimize') await window.saucer.minimize(true);
                if (button.dataset.action === 'close') await window.saucer.close();
                if (button.dataset.action === 'maximize') await window.saucer.maximize(!await window.saucer.maximized());
            });
            const resize = document.createElement('div');
            resize.id = 'hydra-window-resize';
            resize.setAttribute('aria-hidden','true');
            resize.addEventListener('mousedown', event => {
                if (event.button !== 0) return;
                event.preventDefault();
                event.stopPropagation();
                window.saucer.startResize(1 | (event.clientX < 8 ? 4 : event.clientX > innerWidth - 8 ? 8 : 0));
            });
            document.body.prepend(resize);
            const grip = document.createElement('div');
            grip.id = 'hydra-top-drag';
            grip.setAttribute('aria-hidden', 'true');
            grip.setAttribute('data-webview-drag', '');
            grip.addEventListener('dblclick', async () => { await window.saucer.maximize(!await window.saucer.maximized()); });
            document.body.prepend(grip);
        }
        new MutationObserver(syncColor).observe(root, {attributes:true,attributeFilter:['data-mode']});
        window.addEventListener('hydra-window-maximized', event => setMaximized(event.detail));
        window.addEventListener('focus', updateFocus);
        window.addEventListener('blur', updateFocus);
        window.addEventListener('pageshow', () => { updateFocus(); syncColor(); if (native) window.saucer.maximized().then(setMaximized); });
        matchMedia('(prefers-color-scheme: dark)').addEventListener('change', syncColor);
        document.addEventListener('load', event => { if (event.target.tagName === 'LINK') syncColor(); }, true);
        updateFocus();
        syncColor();
        if (native) window.saucer.maximized().then(setMaximized);
    };
    /* The rest of the bar (Save and its dialog) comes from the Python server, so it changes without a shell rebuild. Under Bar: Desktop the
       taskbar's launcher carries Save and Archives from it (taskbar.js, through HydraDesk). */
    const loadExt = answered => {
        const ext = document.createElement('script');
        ext.src = '/_desktop/chrome-ext.js';
        ext.async = true;
        ext.onload = answered;
        ext.onerror = () => ext.remove();
        document.head.append(ext);
    };
    const mount = () => {
        if (document.getElementById('hydra-windowbar') || document.getElementById('hydra-taskbar')) return;
        native = !!window.saucer;
        if (native) document.documentElement.setAttribute('data-hydra-shell', '');
        if (document.documentElement.getAttribute('data-bar') === 'desktop' && window.HydraTaskbar) {
            const taskbar = HydraTaskbar.mount();
            if (native) {
                taskbar.setAttribute('data-webview-drag', '');
                taskbar.addEventListener('dblclick', async event => { if (event.target === taskbar || event.target.classList.contains('tb-mid')) await window.saucer.maximize(!await window.saucer.maximized()); });   // the bar's empty part maximizes, as the window bar does
                taskbar.insertAdjacentHTML('beforeend', CONTROLS);
                const ignore = () => taskbar.querySelectorAll('button,a,input').forEach(x => x.setAttribute('data-webview-ignore', ''));   // the taskbar's own buttons are not the drag handle
                ignore();
                new MutationObserver(ignore).observe(taskbar, {childList:true,subtree:true});
                windowParts(taskbar);
            }
            loadExt(() => {});
            const f = mountFade();
            window.addEventListener('pageshow', () => { f.updateFade(); f.updateScroll(); });
            f.updateFade(); f.updateScroll();
            return;
        }
        const bar = document.createElement('div');
        bar.id = 'hydra-windowbar';
        bar.setAttribute('role', 'toolbar');
        bar.setAttribute('aria-label', 'Application window');
        bar.setAttribute('data-webview-drag', '');
        bar.setAttribute('data-webview-maximize', 'double');
        bar.innerHTML = `<span class="window-brand"><span class="window-mark" aria-hidden="true"><svg viewBox="0 0 512 512" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M319.61 20.654c13.145 33.114 13.144 33.115-5.46 63.5 33.114-13.145 33.116-13.146 63.5 5.457-13.145-33.114-13.146-33.113 5.457-63.498-33.114 13.146-33.113 13.145-63.498-5.459zM113.024 38.021c-11.808 21.04-11.808 21.04-35.724 24.217 21.04 11.809 21.04 11.808 24.217 35.725 11.808-21.04 11.808-21.04 35.724-24.217-21.04-11.808-21.04-11.808-24.217-35.725zm76.55 56.184c-.952 50.588-.95 50.588-41.991 80.18 50.587.95 50.588.95 80.18 41.99.95-50.588.95-50.588 41.99-80.18-50.588-.95-50.588-.95-80.18-41.99zm191.177 55.885c-.046 24.127-.048 24.125-19.377 38.564 24.127.047 24.127.046 38.566 19.375.047-24.126.046-24.125 19.375-38.564-24.126-.047-24.125-.046-38.564-19.375zm-184.086 83.88c-1.191.024-2.36.07-3.492.134-18.591 1.064-41.868 8.416-77.445 22.556L76.012 433.582c78.487-20.734 132.97-21.909 170.99-4.615V247.71c-18.076-8.813-31.79-13.399-46.707-13.737a91.166 91.166 0 0 0-3.629-.002zm122.686 11.42c-2.916-.026-5.81.011-8.514.098-12.81.417-27.638 2.215-45.84 4.522V427.145c43.565-7.825 106.85-4.2 171.244 7.566l-39.78-177.197c-35.904-8.37-56.589-11.91-77.11-12.123zm2.289 16.95c18.889.204 36.852 2.768 53.707 5.02l4.437 16.523c-23.78-3.75-65.966-4.906-92.467-.98l-.636-17.805c11.959-2.154 23.625-2.88 34.959-2.758zm-250.483 4.658l-10.617 46.004h24.094l10.326-46.004H71.158zm345.881 0l39.742 177.031 2.239 9.973 22.591-.152-40.855-186.852h-23.717zm-78.857 57.82c16.993.026 33.67.791 49.146 2.223l3.524 17.174c-32.645-3.08-72.58-2.889-102.995 0l-.709-17.174c16.733-1.533 34.04-2.248 51.034-2.223zm-281.793 6.18l-6.924 30.004h24.394l6.735-30.004H56.389zm274.418 27.244c4.656.021 9.487.085 14.716.203l2.555 17.498c-19.97-.471-47.115.56-59.728 1.05l-.7-17.985c16.803-.493 29.189-.828 43.157-.766zm41.476.447c8.268.042 16.697.334 24.121.069l2.58 17.74c-8.653-.312-24.87-.83-32.064-.502l-2.807-17.234a257.25 257.25 0 0 1 8.17-.073zm-326.97 20.309l-17.985 77.928 25.035-.17 17.455-77.758H45.313zm303.164 11.848c19.608-.01 38.66.774 56.449 2.572l2.996 20.787c-34.305-4.244-85.755-7.697-119.1-3.244l-.14-17.922c20.02-1.379 40.186-2.183 59.795-2.193zm-166.606 44.05c-30.112.09-67.916 6.25-115.408 19.76l-7.22 2.053 187.759-1.27v-6.347c-16.236-9.206-37.42-14.278-65.13-14.196zm134.41 6.174c-19.63.067-37.112 1.439-51.283 4.182v10.064l177.594-1.203c-44.322-8.634-89.137-13.17-126.31-13.043zM26 475v18h460v-18H26z"/></svg></span>Hydra</span><span class="window-divider" aria-hidden="true"></span><span class="window-nav" data-webview-ignore><button type="button" data-action="back" title="Back (Alt+Left)" aria-label="Back"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M7.5 2 3.5 6l4 4"/></svg></button><button type="button" data-action="forward" title="Forward (Alt+Right)" aria-label="Forward"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="m4.5 2 4 4-4 4"/></svg></button></span><span class="window-title"></span><a class="archives-link" href="/_desktop/" data-webview-ignore>Archives</a>${CONTROLS}`;
        const title = bar.querySelector('.window-title');
        const updateTitle = () => { title.textContent = document.title || 'Archive'; title.title = title.textContent; };
        const back = bar.querySelector('[data-action=back]');
        const forward = bar.querySelector('[data-action=forward]');
        const updateNav = () => {
            const nav = window.navigation;
            if (!nav || nav.canGoBack === undefined) return;
            back.disabled = !nav.canGoBack;
            forward.disabled = !nav.canGoForward;
        };
        const goBack = () => { if (!back.disabled) history.back(); };
        const goForward = () => { if (!forward.disabled) history.forward(); };
        back.addEventListener('click', goBack);
        forward.addEventListener('click', goForward);
        if (window.navigation) {
            navigation.addEventListener('navigatesuccess', updateNav);
            navigation.addEventListener('currententrychange', updateNav);
        }
        document.addEventListener('keydown', event => {
            if (!event.altKey || event.ctrlKey || event.shiftKey || event.metaKey) return;
            if (event.key === 'ArrowLeft') { event.preventDefault(); goBack(); }
            if (event.key === 'ArrowRight') { event.preventDefault(); goForward(); }
        });
        document.addEventListener('mouseup', event => {
            if (event.button === 3) { event.preventDefault(); goBack(); }
            if (event.button === 4) { event.preventDefault(); goForward(); }
        });
        updateNav();
        document.body.prepend(bar);
        windowParts(bar);
        loadExt(() => bar.setAttribute('data-desktop', ''));        // the desktop server answers: Archives and Save work
        const {updateFade, updateScroll} = mountFade();
        new MutationObserver(updateTitle).observe(document.head, {subtree:true,childList:true,characterData:true});
        window.addEventListener('pageshow', () => { updateTitle(); updateNav(); updateFade(); updateScroll(); });
        updateTitle();
        updateFade();
        updateScroll();
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once:true});
    else mount();
})();
