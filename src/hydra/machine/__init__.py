"""Per-machine things, outside every archive. `userdirs` (where this machine keeps a person's own Hydra files),
`secrets` (API keys), `profile` (the person using this machine), `chatconf` (the chat's models and methods),
`models` (chat with a chatconf row's model: OpenAI-style and Anthropic, standard library only), `chatstore` (the mini chat's sessions), `iconlib` (the icon library; `python -m hydra.machine.iconlib fetch`) and
`packages` (styling, geo layers and icons: the standard universe and the Bazaar). Nothing is imported here, so no
import cycle can start in this file."""
