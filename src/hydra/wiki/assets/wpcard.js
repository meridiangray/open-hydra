/* wpcard.js — the Documents page's Wikipedia card (pages/wikipull.py): Retrieve brings the article in with its infobox card;
   this moves the card into the top-right card slot; its face follows the header's Wikipedia | Local switch. Delegated: the work pane is drawn again on every pick. */
(function () {
const work = document.getElementById('dc-work');
if (!work) return;
function show(card) {      /* B141: the header's Wikipedia | Local switch (documents.js) is the one switch; Local shows Hydra's card */
    card.dataset.w = card.querySelector('.wpc-local') && card.closest('.dc-body[data-v=local]') ? 'local' : 'wiki';
}
function place() {
    const card = work.querySelector('.dc-main .wpc');
    if (!card) return;
    const body = work.querySelector('.dc-body');
    let slot = body && body.querySelector('.dc-card');
    if (body && !slot) { slot = document.createElement('aside'); slot.className = 'dc-card wpc-slot'; body.appendChild(slot); }
    if (slot) slot.appendChild(card);
    show(card);
}
new MutationObserver(place).observe(work, {childList: true, subtree: true});
document.addEventListener('hydra:doc-view', () => work.querySelectorAll('.wpc').forEach(show));      /* B127: Wikipedia | Local in the article header */
place();
})();
