/* minirailset.js — Settings > Minirail, the pill's items (B69): each action HydraAct knows has a round switch (the Atlas
   Layers style: filled when on); the ones on are the pill, in the order shown. Drag a row's grip to reorder (Esc cancels the
   drag), or Alt+Up / Alt+Down on a switch. The list is kept as the pref `hydra-minirail-items` (act.js reads it, and
   draws at most HydraAct.itemMax of it in the pill; the rest sit in the hinge's › More panel, marked here by a › at the row's end).
   The list runs in two columns (the first itemMax down the left); a drag moves through the rows in reading order.. */
(function () {
    const KEY = 'hydra-minirail-items';
    const GRIP = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M8 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M8 19a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 19a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/></svg>';   // Tabler grip-vertical
    const CHEV = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6l-6 6"/></svg>';   // Tabler chevron-right
    function mount(box) {
        const A = window.HydraAct;
        if (!A || !A.items) return;
        const all = A.items();
        let on = A.itemList(), drag = null, focus = '';
        const save = () => {
            try { hydraPrefs.set(KEY, JSON.stringify(on)); } catch {}
            window.dispatchEvent(new CustomEvent('hydra-minirail-items'));
        };
        const el = (tag, attrs, ...kids) => {
            const x = document.createElement(tag);
            for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) x.setAttribute(k, v);
            x.append(...kids);
            return x;
        };
        function drawMore() {   // the › marker follows the order while dragging
            for (const r of box.querySelectorAll('.mri-row')) {
                const at = on.indexOf(r.dataset.id), m = r.querySelector('.mri-more');
                if (at >= A.itemMax && !m) { const x = el('span', {class: 'mri-more', title: 'In the › More panel'}); x.innerHTML = CHEV; r.append(x); }
                else if (at < A.itemMax && m) m.remove();
                r.classList.toggle('more', at >= A.itemMax);
            }
        }
        function draw() {
            const order = [...on, ...all.map(x => x.id).filter(id => !on.includes(id))];
            const rows = order.map(id => {
                const it = all.find(x => x.id === id), isOn = on.includes(id), at = on.indexOf(id);
                const grip = el('span', {class: 'mri-grip', 'aria-hidden': 'true'});
                grip.innerHTML = GRIP;
                const ic = el('span', {class: 'ly-ic'});
                ic.innerHTML = it.svg;
                const sw = el('button', {type: 'button', class: 'ly-sw line', 'aria-pressed': String(isOn), 'data-id': id,
                                         title: isOn ? `${it.label}: Alt+Up or Alt+Down to move` : it.label}, ic, el('span', {class: 'ly-nm'}, it.label));
                sw.onclick = () => { on = isOn ? on.filter(x => x !== id) : [...on, id]; focus = id; save(); draw(); };
                sw.onkeydown = ev => {
                    if (!ev.altKey || !isOn || (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown')) return;
                    const to = at + (ev.key === 'ArrowUp' ? -1 : 1);
                    if (to < 0 || to >= on.length) return;
                    ev.preventDefault();
                    on = on.slice(); on.splice(at, 1); on.splice(to, 0, id);
                    focus = id; save(); draw();
                };
                const li = el('li', {class: 'mri-row' + (isOn ? '' : ' off') + (isOn && at >= A.itemMax ? ' more' : ''), 'data-id': id}, grip, sw);
                if (isOn && at >= A.itemMax) { const mk = el('span', {class: 'mri-more', title: 'In the › More panel'}); mk.innerHTML = CHEV; li.append(mk); }
                if (isOn) grip.addEventListener('pointerdown', ev => start(ev, li));
                return li;
            });
            const ul = el('ul', {class: 'mri-list'}, ...rows);
            ul.style.setProperty('--rows', Math.max(A.itemMax, Math.ceil(rows.length / 2)));
            box.replaceChildren(ul);
            if (focus) { box.querySelector(`.ly-sw[data-id="${focus}"]`)?.focus({preventScroll: true}); focus = ''; }
        }
        /* a drag: the row follows the pointer through the rows that are on; let go keeps the order, Esc puts it back */
        function start(ev, li) {
            if (ev.button !== 0) return;
            ev.preventDefault();
            drag = {li, before: on.slice(), id: li.dataset.id, pid: ev.pointerId};
            li.classList.add('lifted');
            try { li.setPointerCapture(ev.pointerId); } catch {}
            li.addEventListener('pointermove', move);
            li.addEventListener('pointerup', end);
            li.addEventListener('pointercancel', () => stop(true));
        }
        function move(ev) {
            if (!drag) return;
            const rows = [...box.querySelectorAll('.mri-row:not(.off)')];
            let to = 0, best = Infinity;   // the row whose centre is nearest the pointer (the list has two columns)
            rows.forEach((r, i) => { const b = r.getBoundingClientRect(), d = Math.hypot(ev.clientX - (b.left + b.width / 2), ev.clientY - (b.top + b.height / 2)); if (d < best) { best = d; to = i; } });
            const from = on.indexOf(drag.id);
            if (to === from) return;
            on = on.slice(); on.splice(from, 1); on.splice(to, 0, drag.id);
            const ul = box.firstElementChild, keep = drag.li;
            const order = [...on, ...all.map(x => x.id).filter(id => !on.includes(id))];
            for (const id of order) ul.append(ul.querySelector(`[data-id="${id}"]`));
            drawMore();
            keep.classList.add('lifted');
        }
        function stop(cancel) {
            if (!drag) return;
            const d = drag;
            drag = null;
            d.li.removeEventListener('pointermove', move);
            d.li.removeEventListener('pointerup', end);
            try { d.li.releasePointerCapture(d.pid); } catch {}
            if (cancel) on = d.before;
            else save();
            focus = d.id;
            draw();
        }
        const end = () => stop(false);
        addEventListener('keydown', ev => { if (ev.key === 'Escape' && drag) { ev.stopImmediatePropagation(); stop(true); } }, true);
        draw();
    }
    const go = () => { for (const b of document.querySelectorAll('[data-mri]')) mount(b); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
})();
