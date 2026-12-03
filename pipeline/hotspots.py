"""Felled daily precompute: hotspot map and the biggest fresh clearings, so the site opens instantly.

Reads the same Global Forest Watch integrated deforestation alert tiles the site reads (high confidence only),
and writes hotspots.json:
  - hotspots: alert density across the tropics for the last 7, 30 and 90 days (blocks of about 1.4 degrees)
  - featured: the biggest solid clearings of the last 30 days, found around the busiest hotspots
Standard library only (PNG tiles are decoded with zlib), so it runs on GitHub Actions without installs.
"""
import json
import math
import struct
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

UA = "Mozilla/5.0 (compatible; FelledBot/1.0; +https://github.com/Tilakkumar13/felled)"
TILE = "https://tiles.globalforestwatch.org/gfw_integrated_alerts/latest/dynamic/{z}/{x}/{y}.png?start_date={a}&end_date={b}&render_type=true_color&alert_confidence=high"
Z = 14
WORLD = 256 * 2 ** Z
CIRC = 2 * math.pi * 6378137


def get(url, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 403, 404, 422):
                return None
        except Exception:
            pass
        time.sleep(1 + k)
    return None


def png_alpha(raw):
    """Decode an 8-bit PNG and return a bytearray mask (1 where alpha > 100) for a 256 x 256 tile."""
    if not raw or raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, plte, trns = 8, [], None, None
    w = h = ct = bd = 0
    while pos < len(raw):
        ln, typ = struct.unpack(">I4s", raw[pos:pos + 8])
        data = raw[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", data[:10])
        elif typ == b"PLTE":
            plte = data
        elif typ == b"tRNS":
            trns = data
        elif typ == b"IDAT":
            idat.append(data)
        elif typ == b"IEND":
            break
        pos += 12 + ln
    if bd != 8:
        return None
    bpp = {6: 4, 2: 3, 3: 1, 4: 2, 0: 1}[ct]
    buf = zlib.decompress(b"".join(idat))
    stride = w * bpp
    out = bytearray(w * h)
    prev = bytearray(stride)
    i = 0
    for y in range(h):
        f = buf[i]; i += 1
        line = bytearray(buf[i:i + stride]); i += stride
        if f == 1:
            for x in range(bpp, stride): line[x] = (line[x] + line[x - bpp]) & 255
        elif f == 2:
            for x in range(stride): line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride): line[x] = (line[x] + ((line[x - bpp] if x >= bpp else 0) + prev[x]) // 2) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0; b = prev[x]; c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if ct == 6:
            alpha = line[3::4]
            for x in range(w):
                if alpha[x] > 100: out[y * w + x] = 1
        elif ct == 4:
            alpha = line[1::2]
            for x in range(w):
                if alpha[x] > 100: out[y * w + x] = 1
        elif ct == 3:
            for x in range(w):
                k = line[x]
                if trns is not None and k < len(trns) and trns[k] > 100: out[y * w + x] = 1
        prev = line
    return out if any(out) else None


def tile_mask(z, x, y, a, b):
    return png_alpha(get(TILE.format(z=z, x=x, y=y, a=a, b=b)))


def px2ll(x, y, z=Z):
    n = 256 * 2 ** z
    return x / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def ll2px(lon, lat, z=Z):
    n = 256 * 2 ** z
    return (lon + 180) / 360 * n, (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n


def px_ha(lat):
    m = CIRC * math.cos(math.radians(lat)) / WORLD
    return m * m / 1e4


def hotspots(a, b, pool):
    """Alert density over the tropics at zoom 5, summed into 32 x 32 pixel blocks (as the site does)."""
    z, tiles = 5, [(x, y) for y in range(12, 20) for x in range(32)]
    masks = list(pool.map(lambda t: (t, tile_mask(z, t[0], t[1], a, b)), tiles))
    pts, mx = [], 1
    for (x, y), m in masks:
        if not m:
            continue
        for by in range(8):
            for bx in range(8):
                n = sum(m[(by * 32 + j) * 256 + bx * 32: (by * 32 + j) * 256 + bx * 32 + 32].count(1) for j in range(32))
                if n:
                    lon, lat = px2ll(x * 256 + bx * 32 + 16, y * 256 + by * 32 + 16, z)
                    pts.append([round(lon, 3), round(lat, 3), n]); mx = max(mx, n)
    return [[lon, lat, round(math.sqrt(n / mx), 3)] for lon, lat, n in pts]


def hull(keys):
    rows = {}
    for k in keys:
        y, x = divmod(k, WORLD)
        r = rows.get(y)
        rows[y] = [x, x] if r is None else [min(r[0], x), max(r[1], x)]
    p = sorted({pt for y, (a, b) in rows.items() for pt in ((a, y), (a, y + 1), (b + 1, y), (b + 1, y + 1))})
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for q in p:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], q) <= 0: lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(up) >= 2 and cr(up[-2], up[-1], q) <= 0: up.pop()
        up.append(q)
    hp = lo[:-1] + up[:-1]
    area = abs(sum(hp[i][0] * hp[(i + 1) % len(hp)][1] - hp[(i + 1) % len(hp)][0] * hp[i][1] for i in range(len(hp)))) / 2
    ring = [[round(c, 6) for c in px2ll(x, y)] for x, y in hp]
    return ring + [ring[0]], area


def analyze(box, a, b, pool, maxt=250):
    """The site's scan: coarse pass at zoom 11, then alerts at about 10 m, grouped into clearings."""
    w, s, e, n = box
    X0, Y0 = ll2px(w, n); X1, Y1 = ll2px(e, s)
    cz = 11; f = 2 ** (Z - cz); bs = 256 // f
    coarse = [(tx, ty) for ty in range(int(Y0 / f / 256), int(Y1 / f / 256) + 1) for tx in range(int(X0 / f / 256), int(X1 / f / 256) + 1)]
    blocks = {}
    for (tx, ty), m in pool.map(lambda t: (t, tile_mask(cz, t[0], t[1], a, b)), coarse):
        if not m:
            continue
        for i, v in enumerate(m):
            if v:
                px, py = tx * 256 + (i & 255), ty * 256 + (i >> 8)
                if (px + 1) * f < X0 or px * f > X1 or (py + 1) * f < Y0 or py * f > Y1:
                    continue
                k = (py // bs, px // bs); blocks[k] = blocks.get(k, 0) + 1
    tiles = [k for k, _ in sorted(blocks.items(), key=lambda kv: -kv[1])[:maxt]]
    pix = set()
    for (ty, tx), m in pool.map(lambda t: (t, tile_mask(Z, t[1], t[0], a, b)), tiles):
        if not m:
            continue
        for i, v in enumerate(m):
            if v:
                x, y = tx * 256 + (i & 255), ty * 256 + (i >> 8)
                if X0 <= x <= X1 and Y0 <= y <= Y1:
                    pix.add(y * WORLD + x)
    offs = [dy * WORLD + dx for dy in range(-2, 3) for dx in range(-2, 3) if dx or dy]
    seen, out = set(), []
    for k0 in pix:
        if k0 in seen:
            continue
        seen.add(k0); st, keys = [k0], []
        while st:
            k = st.pop(); keys.append(k)
            for o in offs:
                k2 = k + o
                if k2 in pix and k2 not in seen:
                    seen.add(k2); st.append(k2)
        ys = [k // WORLD for k in keys]; xs = [k % WORLD for k in keys]
        ha = sum(px_ha(px2ll(0, y + .5)[1]) for y in ys)
        if ha < 3:
            continue
        ring, area = hull(keys)
        fill = min(1, len(keys) / max(1, area))
        c = px2ll(sum(xs) / len(xs) + .5, sum(ys) / len(ys) + .5)
        out.append({"ha": round(ha, 1), "fill": round(fill, 2), "c": [round(c[0], 5), round(c[1], 5)],
                    "px": [min(xs), min(ys), max(xs) + 1, max(ys) + 1], "ring": ring, "box": box})
    return sorted(out, key=lambda c: -c["ha"])


def place(lon, lat):
    raw = get(f"https://nominatim.openstreetmap.org/reverse?lat={lat}&lon={lon}&format=jsonv2&zoom=10&accept-language=en")
    time.sleep(1.1)
    try:
        a = json.loads(raw).get("address", {})
        return [a.get("municipality") or a.get("county") or a.get("city") or a.get("town") or a.get("village") or a.get("state_district") or "",
                a.get("state") or a.get("region") or "", a.get("country") or ""]
    except Exception:
        return ["", "", ""]


def alerts_date():
    try:
        j = json.loads(get("https://data-api.globalforestwatch.org/dataset/gfw_integrated_alerts/latest"))
        return j["data"]["metadata"]["content_date"]
    except Exception:
        return (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()


def main(out):
    to = alerts_date()
    end = date.fromisoformat(to)
    res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "to": to, "hotspots": {}, "featured": []}
    with ThreadPoolExecutor(12) as pool:
        for d in (7, 30, 90):
            a = (end - timedelta(days=d)).isoformat()
            res["hotspots"][str(d)] = {"from": a, "points": hotspots(a, to, pool)}
            print(f"hotspots {d} days: {len(res['hotspots'][str(d)]['points'])} blocks", flush=True)
        a30 = res["hotspots"]["30"]["from"]
        top = sorted(res["hotspots"]["30"]["points"], key=lambda p: -p[2])
        picked = []
        for lon, lat, w in top:   # the busiest hotspots, at least 3 degrees apart
            if all(math.hypot(lon - p[0], lat - p[1]) > 3 for p in picked):
                picked.append((lon, lat))
            if len(picked) == 8:
                break
        feats = []
        for lon, lat in picked:
            box = [round(lon - .5, 3), round(lat - .4, 3), round(lon + .5, 3), round(lat + .4, 3)]
            cl = [c for c in analyze(box, a30, to, pool) if c["fill"] >= .4]
            print(f"scanned {box}: {len(cl)} solid clearings", flush=True)
            feats += cl[:2]
    feats.sort(key=lambda c: -c["ha"])
    for c in feats[:8]:
        c["place"] = place(*c["c"])
        res["featured"].append(c)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {out}: {len(res['featured'])} featured clearings")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hotspots.json")
