"""mvt.py — writing and reading Mapbox Vector Tiles (https://github.com/mapbox/vector-tile-spec, version 2). No dependency.

A tile is layers of features in tile units (0..extent, y down); a feature is points, lines or polygons and its
properties (strings and whole numbers here). hydra/geo/atlas.py writes the Atlas's own basemap with it.

    encode([(name, [(kind, parts, props), ...]), ...], extent=4096) -> bytes
        kind "point": parts is [[x, y], ...]; "line": parts is [[[x, y], ...], ...] (each part one line)
    decode(data) -> {name: [(kind, parts, props), ...]}        (for tests and checks)
"""
from __future__ import annotations

KIND = {"point": 1, "line": 2, "polygon": 3}
_NAME = {v: k for k, v in KIND.items()}


def _varint(n: int, out: bytearray) -> None:
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)


def _zz(n: int) -> int:
    return (n << 1) ^ (n >> 31)


def _field(num: int, payload: bytes, out: bytearray) -> None:        # a length-delimited field
    _varint(num << 3 | 2, out)
    _varint(len(payload), out)
    out += payload


def _packed(num: int, values, out: bytearray) -> None:
    b = bytearray()
    for v in values:
        _varint(v, b)
    _field(num, bytes(b), out)


def _geometry(kind: str, parts) -> list[int]:
    cmd, x0, y0 = [], 0, 0
    if kind == "point":
        cmd.append(1 | len(parts) << 3)
        for x, y in parts:
            cmd += (_zz(x - x0), _zz(y - y0))
            x0, y0 = x, y
        return cmd
    for line in parts:
        x, y = line[0]
        cmd += (1 | 1 << 3, _zz(x - x0), _zz(y - y0))
        x0, y0 = x, y
        cmd.append(2 | (len(line) - 1 - (kind == "polygon")) << 3)
        for x, y in line[1:len(line) - (kind == "polygon")]:
            cmd += (_zz(x - x0), _zz(y - y0))
            x0, y0 = x, y
        if kind == "polygon":
            cmd.append(7 | 1 << 3)
    return cmd


def encode(layers, extent: int = 4096) -> bytes:
    tile = bytearray()
    for name, feats in layers:
        if not feats:
            continue
        keys, vals, kx, vx = [], [], {}, {}
        body = bytearray()
        _varint(15 << 3, body)
        _varint(2, body)                                              # version 2
        _field(1, name.encode(), body)
        for kind, parts, props in feats:
            tags = []
            for k, v in props.items():
                if k not in kx:
                    kx[k] = len(keys)
                    keys.append(k)
                tv = (type(v) is str, v)
                if tv not in vx:
                    vx[tv] = len(vals)
                    vals.append(v)
                tags += (kx[k], vx[tv])
            f = bytearray()
            if tags:
                _packed(2, tags, f)
            _varint(3 << 3, f)
            _varint(KIND[kind], f)
            _packed(4, _geometry(kind, parts), f)
            _field(2, bytes(f), body)
        for k in keys:
            _field(3, k.encode(), body)
        for v in vals:
            b = bytearray()
            if isinstance(v, str):
                _field(1, v.encode(), b)
            else:                                                     # a whole number: sint64
                _varint(6 << 3, b)
                _varint((v << 1) ^ (v >> 63), b)
            _field(4, bytes(b), body)
        _varint(5 << 3, body)
        _varint(extent, body)
        _field(3, bytes(body), tile)
    return bytes(tile)


# ---- reading (tests and checks) ----------------------------------------------------------------------

def _read_varint(b: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        shift += 7
        if c < 0x80:
            return n, i


def _fields(b: bytes):
    i = 0
    while i < len(b):
        key, i = _read_varint(b, i)
        if key & 7 == 0:
            v, i = _read_varint(b, i)
        else:
            n, i = _read_varint(b, i)
            v, i = b[i:i + n], i + n
        yield key >> 3, v


def _unpack(b: bytes) -> list[int]:
    out, i = [], 0
    while i < len(b):
        v, i = _read_varint(b, i)
        out.append(v)
    return out


def _parts(kind: int, cmds: list[int]):
    parts, x, y, i = [], 0, 0, 0
    unz = lambda n: (n >> 1) ^ -(n & 1)
    while i < len(cmds):
        c, n = cmds[i] & 7, cmds[i] >> 3
        i += 1
        if c == 7:
            parts[-1].append(parts[-1][0])
            continue
        for _ in range(n):
            x, y = x + unz(cmds[i]), y + unz(cmds[i + 1])
            i += 2
            if c == 1:
                parts.append([[x, y]])
            else:
                parts[-1].append([x, y])
    return [p[0] for p in parts] if kind == 1 else parts


def decode(data: bytes) -> dict:
    out = {}
    for num, layer in _fields(data):
        if num != 3:
            continue
        name, keys, vals, raw = "", [], [], []
        for n, v in _fields(layer):
            if n == 1:
                name = v.decode()
            elif n == 2:
                raw.append(v)
            elif n == 3:
                keys.append(v.decode())
            elif n == 4:
                for vn, vv in _fields(v):
                    vals.append(vv.decode() if vn == 1 else (vv >> 1) ^ -(vv & 1) if vn == 6 else vv)
        feats = []
        for f in raw:
            tags, kind, geom = [], 0, []
            for n, v in _fields(f):
                if n == 2:
                    tags = _unpack(v)
                elif n == 3:
                    kind = v
                elif n == 4:
                    geom = _unpack(v)
            feats.append((_NAME[kind], _parts(kind, geom), {keys[tags[i]]: vals[tags[i + 1]] for i in range(0, len(tags), 2)}))
        out[name] = feats
    return out
