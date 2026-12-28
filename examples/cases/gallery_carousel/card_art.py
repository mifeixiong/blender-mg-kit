"""Six gallery-grade abstract artworks for the Gallery Carousel (numpy only).

Each piece is a 840x1260 portrait "exhibition print" with a shared series mark,
fine film grain and vignette. Colours are authored in sRGB; the carousel op loads
them as sRGB textures. Deterministic: fixed RNG seeds.
"""
import os
import struct
import zlib

import numpy as np

W, H = 840, 1260
ASPECT = W / float(H)


# --------------------------------------------------------------------------- io
def save_png(path, rgb):
    """rgb: float array (H, W, 3) in 0..1, row 0 = top. Minimal PNG writer."""
    a = np.clip(rgb * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
    raw = b"".join(b"\x00" + a[y].tobytes() for y in range(a.shape[0]))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", a.shape[1], a.shape[0], 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def hexc(s):
    s = s.lstrip("#")
    return np.array([int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], dtype=np.float64)


def grid():
    """X (0..1 left->right), Y (0..1 bottom->top); row 0 is the top of the image."""
    y = np.linspace(1.0, 0.0, H)[:, None]
    x = np.linspace(0.0, 1.0, W)[None, :]
    return np.broadcast_to(x, (H, W)).astype(np.float64), np.broadcast_to(y, (H, W)).astype(np.float64)


def over(base, color, alpha):
    """Composite a flat colour (3,) or (H,W,3) over base with mask alpha (H,W)."""
    a = np.clip(alpha, 0.0, 1.0)[..., None]
    c = np.asarray(color, dtype=np.float64)
    return base * (1.0 - a) + c * a


def add(base, color, amount):
    a = np.asarray(amount, dtype=np.float64)[..., None]
    c = np.asarray(color, dtype=np.float64)
    return base + c * a


def mixc(a, b, t):
    t = np.clip(t, 0.0, 1.0)[..., None]
    return np.asarray(a) * (1.0 - t) + np.asarray(b) * t


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def dist(X, Y, cx, cy):
    return np.sqrt(((X - cx) * ASPECT) ** 2 + (Y - cy) ** 2)


def grain(rgb, rng, amp=0.012):
    n = rng.normal(0.0, amp, (H, W, 1))
    n = n + rng.normal(0.0, amp * 0.35, (H, W, 3))
    return rgb + n


def vignette(rgb, X, Y, strength=0.32, power=2.2):
    dx = (X - 0.5) * 2.0
    dy = (Y - 0.5) * 2.0
    d = np.sqrt(dx * dx + dy * dy) / 1.4142
    v = 1.0 - strength * np.clip(d, 0.0, 1.0) ** power
    return rgb * v[..., None]


def series_mark(rgb, X, Y, color, alpha=0.85):
    """Shared exhibition mark: a thin vertical bar + a small dot, bottom-left."""
    bar = (np.abs(X - 0.115) < 0.0022) & (Y > 0.060) & (Y < 0.108)
    dot = dist(X, Y, 0.115, 0.128) < 0.0042
    return over(rgb, color, np.where(bar | dot, alpha, 0.0))


# --------------------------------------------------------------------------- pieces
def art_aurelia(X, Y, rng):
    """01 — gold orbit on ink; the hero card."""
    bg = mixc(hexc("#0b0e13"), hexc("#15110c"), smoothstep(0.1, 0.9, 1.0 - Y))
    d = dist(X, Y, 0.555, 0.615)
    bg = add(bg, hexc("#8a5a2c"), 0.30 * np.exp(-(d / 0.42) ** 2))
    # inner disc: dark amber sheen inside the ring
    inside = smoothstep(0.262, 0.250, d)
    bg = mixc(bg, hexc("#3b2513"), inside * (0.30 + 0.35 * np.exp(-(d / 0.13) ** 2)))
    # glow + main gold ring
    bg = add(bg, hexc("#e2a45a"), 0.26 * np.exp(-((d - 0.255) / 0.055) ** 2))
    ring = np.exp(-((d - 0.255) / 0.0135) ** 2)
    ang = np.arctan2(Y - 0.615, (X - 0.555) * ASPECT)
    ring_shade = 0.72 + 0.28 * np.cos(ang - 0.85) ** 2
    bg = over(bg, hexc("#e9b56e"), ring * ring_shade)
    # outer hairline ring
    ring2 = np.exp(-((d - 0.350) / 0.0028) ** 2)
    bg = over(bg, hexc("#d8b27a"), ring2 * 0.55)
    # ivory orb, lower-left
    do = dist(X, Y, 0.335, 0.275)
    orb = smoothstep(0.046, 0.040, do)
    shade = 0.62 + 0.38 * np.clip(1.0 - dist(X, Y, 0.320, 0.293) / 0.050, 0.0, 1.0)
    orb_col = hexc("#efe6d4")[None, None, :] * shade[..., None]
    bg = over(bg, orb_col, orb)
    bg = add(bg, hexc("#e8c48a"), 0.16 * np.exp(-(do / 0.085) ** 2))
    # cyan pin-point
    dc = dist(X, Y, 0.735, 0.345)
    bg = add(bg, hexc("#5fd8e6"), 0.85 * np.exp(-(dc / 0.0075) ** 2) + 0.22 * np.exp(-(dc / 0.035) ** 2))
    # thin baseline
    line = np.exp(-((Y - 0.185) / 0.0022) ** 2) * ((X > 0.12) & (X < 0.88))
    bg = over(bg, hexc("#d9a25c"), line * 0.85)
    bg = series_mark(bg, X, Y, hexc("#d9a25c"))
    return vignette(grain(bg, rng, 0.011), X, Y, 0.36)


def art_tidal(X, Y, rng):
    """02 — teal tidal bands, pale moon, ivory horizon."""
    bg = mixc(hexc("#03161c"), hexc("#02070b"), smoothstep(0.25, 0.95, 1.0 - Y))
    bg = add(bg, hexc("#0d4a56"), 0.55 * np.exp(-(((X - 0.5) * 0.8) ** 2 + (Y - 0.36) ** 2) / 0.22 ** 2))
    # moon
    dm = dist(X, Y, 0.675, 0.705)
    bg = add(bg, hexc("#f1d6a2"), 0.22 * np.exp(-(dm / 0.15) ** 2))
    moon = smoothstep(0.078, 0.066, dm)
    bg = over(bg, mixc(hexc("#f6e3bb"), hexc("#e7b877"), smoothstep(0.69, 0.78, Y)), moon * 0.92)
    # horizon line
    hz = np.exp(-((Y - 0.425) / 0.0022) ** 2) * ((X > 0.07) & (X < 0.93))
    bg = add(bg, hexc("#a9e6e2"), hz * 0.55)
    # wave ribbons
    for k in range(7):
        base = 0.085 + 0.047 * k
        amp = 0.018 + 0.0045 * k
        freq = 3.0 + 0.62 * k
        ph = 0.9 + 1.63 * k
        yk = base + amp * np.sin(2.0 * np.pi * freq * X + ph) + 0.35 * amp * np.sin(2.0 * np.pi * (freq * 2.1) * X + ph * 1.7)
        col = mixc(hexc("#2aa7bb"), hexc("#9be9e4"), k / 6.0)
        band = np.exp(-((Y - yk) / (0.0055 + 0.0011 * k)) ** 2)
        glow = np.exp(-((Y - yk) / 0.030) ** 2)
        mod = 0.55 + 0.45 * np.cos(2.0 * np.pi * (0.9 * X - 0.11 * k)) ** 2
        bg = add(bg, col, band * 0.85 * mod + glow * 0.16 * mod)
    # faint reflection of the moon
    dm2 = dist(X, Y, 0.675, 0.50)
    bg = add(bg, hexc("#c8b184"), 0.10 * np.exp(-(dm2 / 0.11) ** 2))
    bg = series_mark(bg, X, Y, hexc("#a9e6e2"))
    return vignette(grain(bg, rng, 0.010), X, Y, 0.34)


def art_solar(X, Y, rng):
    """03 — amber sun eclipsed by an ink disc, gold hairline rings."""
    bg = mixc(hexc("#070608"), hexc("#2c1408"), np.exp(-(dist(X, Y, 0.5, 0.46) / 0.48) ** 2))
    # sun
    ds = dist(X, Y, 0.5, 0.535)
    sun = smoothstep(0.238, 0.230, ds)
    sun_col = mixc(hexc("#ffd38a"), hexc("#e2662a"), smoothstep(0.34, 0.76, Y))
    sun_col = sun_col + hexc("#ffb35a")[None, None, :] * (0.55 * np.exp(-((ds - 0.225) / 0.018) ** 2))[..., None]
    bg = add(bg, hexc("#ff9c46"), 0.30 * np.exp(-(ds / 0.34) ** 2))
    bg = over(bg, sun_col, sun)
    # eclipse disc
    de = dist(X, Y, 0.5, 0.652)
    ecl = smoothstep(0.238, 0.230, de)
    bg = over(bg, hexc("#08070a"), ecl)
    ecl_rim = np.exp(-((de - 0.238) / 0.0030) ** 2)
    bg = over(bg, hexc("#e9b56e"), ecl_rim * 0.85)
    # hairline rings
    for R, a in ((0.360, 0.42), (0.445, 0.22)):
        rr = np.exp(-((ds - R) / 0.0024) ** 2)
        bg = over(bg, hexc("#d9a25c"), rr * a)
    # base line + dark floor
    floor = smoothstep(0.155, 0.145, Y)
    bg = over(bg, hexc("#060608"), floor * 0.92)
    line = np.exp(-((Y - 0.155) / 0.0022) ** 2) * ((X > 0.10) & (X < 0.90))
    bg = over(bg, hexc("#e0aa62"), line * 0.8)
    bg = series_mark(bg, X, Y, hexc("#e0aa62"))
    return vignette(grain(bg, rng, 0.012), X, Y, 0.38)


def art_nocturne(X, Y, rng):
    """04 — plum nocturne, ivory crescent, field of gold pin-dots."""
    t = np.clip(0.45 + 0.55 * (0.5 - X) + 0.45 * (Y - 0.5), 0.0, 1.0)
    bg = mixc(hexc("#08070d"), hexc("#1d1026"), t)
    # dot grid
    cols, rows = 9, 15
    sx = (X - 0.14) / 0.72 * (cols - 1)
    sy = (Y - 0.10) / 0.80 * (rows - 1)
    gx = np.round(sx)
    gy = np.round(sy)
    px = 0.14 + gx / (cols - 1) * 0.72
    py = 0.10 + gy / (rows - 1) * 0.80
    dd = np.sqrt(((X - px) * ASPECT) ** 2 + (Y - py) ** 2)
    zone = np.exp(-(dist(X, Y, 0.5, 0.56) / 0.42) ** 2)
    dots = smoothstep(0.0042, 0.0026, dd) * (0.20 + 0.80 * zone)
    dots = dots * ((sx >= -0.2) & (sx <= cols - 0.8) & (sy >= -0.2) & (sy <= rows - 0.8))
    bg = add(bg, hexc("#d9a25c"), dots * 0.9)
    # crescent: outer circle minus offset circle
    d_out = dist(X, Y, 0.515, 0.60)
    d_in = dist(X, Y, 0.585, 0.660)
    cres = smoothstep(0.238, 0.230, d_out) * (1.0 - smoothstep(0.222, 0.214, d_in))
    cres_glow = np.exp(-((d_out - 0.236) / 0.045) ** 2) * (1.0 - smoothstep(0.222, 0.214, d_in) if False else 1.0)
    bg = add(bg, hexc("#f0d8ae"), 0.16 * np.exp(-((d_out - 0.25) / 0.07) ** 2) * (1.0 - smoothstep(0.230, 0.200, d_in)))
    ccol = mixc(hexc("#f4ecdc"), hexc("#cdbfa6"), smoothstep(0.36, 0.86, Y))
    bg = over(bg, ccol, cres * 0.96)
    # cyan arc low
    arc = np.exp(-((dist(X, Y, 0.5, 1.07) - 0.56) / 0.0032) ** 2) * (Y < 0.24)
    bg = add(bg, hexc("#59d5e3"), arc * 0.85)
    bg = series_mark(bg, X, Y, hexc("#d9a25c"))
    return vignette(grain(bg, rng, 0.012), X, Y, 0.34)


def art_vermilion(X, Y, rng):
    """05 — warm ivory print, vermilion sweep, ink disc (the bright card)."""
    bg = mixc(hexc("#d4c9b3"), hexc("#b3a68e"), smoothstep(0.15, 0.95, 1.0 - Y))
    bg = add(bg, hexc("#ffffff"), 0.10 * np.exp(-(dist(X, Y, 0.30, 0.80) / 0.42) ** 2))
    # vermilion sweep: thick arc centred off-canvas bottom-left
    d = np.sqrt(((X + 0.06) * ASPECT) ** 2 + (Y - 1.06) ** 2)
    band = np.exp(-((d - 0.74) / 0.072) ** 4)
    vcol = mixc(hexc("#d9573b"), hexc("#b8392a"), smoothstep(0.2, 0.9, Y))
    bg = over(bg, vcol, band * 0.97)
    # ink disc + gold hairline
    dd = dist(X, Y, 0.665, 0.395)
    bg = over(bg, hexc("#131216"), smoothstep(0.128, 0.121, dd))
    gr = np.exp(-((dd - 0.163) / 0.0032) ** 2)
    bg = over(bg, hexc("#b98a4e"), gr * 0.9)
    # ink baseline + gold square
    line = np.exp(-((Y - 0.175) / 0.0026) ** 2) * ((X > 0.12) & (X < 0.88))
    bg = over(bg, hexc("#16151a"), line * 0.85)
    sq = (np.abs(X - 0.17) < 0.016) & (np.abs(Y - 0.845) < 0.011)
    bg = over(bg, hexc("#b98a4e"), sq.astype(np.float64) * 0.95)
    bg = series_mark(bg, X, Y, hexc("#16151a"), 0.8)
    return vignette(grain(bg, rng, 0.010), X, Y, 0.20)


def art_current(X, Y, rng):
    """06 — cyan/violet light ribbons drifting across ink."""
    bg = mixc(hexc("#03070c"), hexc("#050c14"), smoothstep(0.1, 0.9, Y))
    bg = add(bg, hexc("#0d3d4a"), 0.50 * np.exp(-(dist(X, Y, 0.5, 0.52) / 0.55) ** 2))
    for k in range(8):
        base = 0.50 + (k - 3.5) * 0.058
        amp = 0.060 + 0.010 * ((k * 3) % 4)
        ph = 0.55 + 0.83 * k
        yk = base + amp * np.sin(2.0 * np.pi * (1.05 * X + 0.17 * k) + ph) \
                 + 0.022 * np.sin(2.0 * np.pi * (2.7 * X + 0.11 * k) + ph * 2.3)
        col = mixc(hexc("#3fd2e4"), hexc("#9a7ce8"), smoothstep(0.05, 0.95, X + 0.10 * np.sin(2.0 * np.pi * 0.7 * Y + k)))
        band = np.exp(-((Y - yk) / (0.0062 + 0.0006 * (k % 3))) ** 2)
        glow = np.exp(-((Y - yk) / 0.034) ** 2)
        mod = 0.45 + 0.55 * np.cos(2.0 * np.pi * (0.85 * X - 0.13 * k) + 0.4) ** 2
        bg = add(bg, col, band * 0.95 * mod + glow * 0.17 * mod)
    # a few bokeh motes
    for cx, cy, r, c, a in ((0.24, 0.80, 0.012, "#ffe3ae", 0.9), (0.78, 0.73, 0.008, "#7fe6f0", 0.85),
                            (0.66, 0.22, 0.010, "#ffe3ae", 0.7), (0.17, 0.19, 0.007, "#9a7ce8", 0.8)):
        dm = dist(X, Y, cx, cy)
        bg = add(bg, hexc(c), a * np.exp(-(dm / r) ** 2) + 0.18 * np.exp(-(dm / (r * 4.0)) ** 2))
    bg = series_mark(bg, X, Y, hexc("#9be9e4"))
    return vignette(grain(bg, rng, 0.012), X, Y, 0.36)


PIECES = [
    ("art_01_aurelia.png", art_aurelia, 101),
    ("art_02_tidal.png", art_tidal, 202),
    ("art_03_solar.png", art_solar, 303),
    ("art_04_nocturne.png", art_nocturne, 404),
    ("art_05_vermilion.png", art_vermilion, 505),
    ("art_06_current.png", art_current, 606),
]


def generate(out_dir):
    """Write the six artworks into out_dir; returns the list of absolute paths."""
    os.makedirs(out_dir, exist_ok=True)
    X, Y = grid()
    paths = []
    for fname, fn, seed in PIECES:
        rng = np.random.default_rng(seed)
        rgb = fn(X, Y, rng)
        rgb = np.clip(rgb, 0.0, 1.0)
        path = os.path.join(out_dir, fname)
        save_png(path, rgb)
        paths.append(path)
    return paths


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = generate(os.path.join(here, "_cards"))
    print("\n".join(out))
