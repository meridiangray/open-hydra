# scripts/

Dev-loop tools. Python only, stdlib only. On Git Bash prefix commands that start a path argument with `MSYS_NO_PATHCONV=1`.

- `devserve.py ARCHIVE --port N [--theme T]` runs the live wiki with `HYDRA_DEV=1` (CSS/JS/templates re-read per request, no-store) and restarts it when any `src/**/*.py` changes. `python scripts/devserve.py archive-demos/demo-pollard --port 8199`
- `uicheck.py --port N [--cdp-port P] PATH ... [--shot DIR] [--js EXPR] [--wait S] [--width W]` loads pages in one headless Edge kept alive per cdp-port, prints a line per page (status, seconds, JS errors), exits 1 on a JS error or 5xx. `python scripts/uicheck.py --port 8199 --cdp-port 9399 / /symbology --shot %TEMP%/shots --js "document.title"`; `--cdp-port P --stop` closes that Edge. Pages that never go network-idle (the map streams tiles) take up to 20 s; pass `--wait 3` to cap.
- `labelscheck.py --port N --cdp-port P [BODY ...]` opens /labelling on a person, a position and an organization, clicks every tab of the middle block and checks each shows its own panel with content and no JS error; exits 1 otherwise.
- `affected.py [--since FILE_OR_MINUTES] [--run] [--stamp]` lists the test files that import or name the files changed since `.hydra-dev-stamp` (or N minutes), `--run` runs them with `pytest -n auto --dist loadgroup`. `python scripts/affected.py --since 30 --run`
