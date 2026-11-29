"""cardcfg.py — the quiet settings button in the title band of a wiki-style card (the entity infobox, the Documents page's
Wikipedia card). assets/cardcfg.js opens its popover; this is only the button, with the library's own icon."""
from __future__ import annotations

from hydra.wiki.look import icons


def button(root) -> str:
    ic = icons.svg(root, "tabler:adjustments", 15)
    return f"<button type=button class=cardcfg aria-label='Card settings' title='Card settings' aria-haspopup=dialog>{ic}</button>" if ic else ""
