# Third-party notice

`src/hydra/template/.hydra/schema/ftm/followthemoney/` contains entity type definitions from [FollowTheMoney](https://github.com/alephdata/followthemoney), copyright the FollowTheMoney authors (OCCRP / Alephdata), used under the MIT License:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The rest of the template, `src/hydra/template/`, is Hydra's own and is MIT licensed (see `src/hydra/template/.hydra/LICENSE-template.txt`). Hydra copies it into every archive it creates, so an archive's files are not AGPL. The Lucide icons in the template keep their own ISC license (`LICENSE-lucide.txt`).

Everything else in this repository, including all of the program code under `src/hydra/` outside `template/`, is AGPL-3.0-only (see LICENSE).

The wheel build downloads pinned npm packages [flag-icons](https://github.com/lipis/flag-icons) (Copyright (c) 2013 Panayiotis Lipiridis) and [circle-flags](https://github.com/HatScripts/circle-flags) (Copyright (c) 2026 HatScripts). Their SVGs and MIT license files ship under `hydra/wiki/assets/flags/` in the wheel, not in the repository. The versions and build-time download are defined in `src/hydra/wiki/flagdata.py`.

The wheel build also downloads two pinned npm packages for the wiki's Map, checked against their published integrity hashes (`src/hydra/wiki/mapvendor.py`): [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) (Copyright (c) 2023, MapLibre contributors; BSD 3-Clause, its licence ships beside it as `hydra/wiki/assets/vendor/LICENSE-maplibre-gl.txt`) and [@protomaps/basemaps](https://github.com/protomaps/basemaps) (Copyright 2019-2023 Protomaps LLC, Kelso Cartography; BSD 3-Clause, with the style's visual design CC0 and icons derived from MIT-licensed Mapzen work; its licence is kept in the repository as `src/hydra/wiki/assets/LICENSE-protomaps-basemaps.md`, because the npm package carries none).

Nothing else of the map is shipped. While a map is open, the wiki fetches what it draws and keeps it on that machine only (`hydra/geo/basemap.py`): vector tiles from [Protomaps](https://protomaps.com) builds of [OpenStreetMap](https://www.openstreetmap.org/copyright) data (© OpenStreetMap contributors, Open Database License; with Natural Earth, public domain), shown with their attribution on every map, and the style's fonts (Noto Sans, SIL Open Font License 1.1) and sprites (MIT) from [basemaps-assets](https://github.com/protomaps/basemaps-assets). A copy of those tiles handed to someone else is a database under the ODbL and goes with its notice.

The wiki's shipped colour themes `catppuccin-latte` and `catppuccin-mocha` use the colour values of the [Catppuccin](https://catppuccin.com/palette) palette (MIT licence, Copyright (c) Catppuccin), and `material-lighter` and `material-darker` the colours of the Material Theme (Copyright (c) Mattia Astorino, MIT licence); each theme file (`src/hydra/wiki/themes/`) says so in its first lines. A few values are darkened or lightened so text reads (the files say which).

Icons. Hydra's own default icons beyond the Lucide set are [Tabler Icons](https://tabler.io/icons) (Copyright (c) 2020-2024 Pawel Kuna, MIT License; `tabler-*.svg` and a few others under `src/hydra/template/.hydra/resources/icons/`, licence text in `LICENSE-tabler.txt` beside them) and one icon from [game-icons.net](https://game-icons.net), the tome used as the archive emblem (`game-spell-book.svg`, by Delapouite, CC BY 3.0, https://creativecommons.org/licenses/by/3.0/; `LICENSE-game-icons.txt` beside it; the file's first line credits the author).

Icons by Lorc, Delapouite and contributors, game-icons.net, CC BY 3.0.

`python -m hydra.iconlib fetch` downloads the complete Tabler Icons set (the npm package `@tabler/icons`, checked against npm's integrity hash) and the complete game-icons.net set (the `game-icons/icons` repository at one pinned commit, checked by sha256) into `<Hydra config folder>/iconlib/`, on that machine only, with their licences (`hydra/iconlib.py`). Nothing is fetched while pages are drawn. When an icon is chosen from that library for an archive, that one SVG is copied into the archive's `resources/icons/` with its attribution (a first-line comment, plus `LICENSE-game-icons.txt` or `LICENSE-tabler.txt`); a game-icons.net icon must keep its author's credit wherever it is redistributed.

