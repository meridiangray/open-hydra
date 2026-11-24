"""The desktop app (apps layer): `app` (window, proxy, routes; `main`), `home` (welcome screen), `look`, `new`,
`picker`, `profile`, `progress`. `hydra-desktop` runs `hydra.desktop.app:main`, and `python -m hydra.desktop` runs
it through `__main__`. Nothing is imported here, so `python -m hydra.desktop.picker` loads none of the app."""
