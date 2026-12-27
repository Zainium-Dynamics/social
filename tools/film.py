"""Render the 69-second "Introducing Zainium OS" film.

python3 film.py <vertical|landscape> frames t1 t2 ...   check frames -> /tmp/film-check/
python3 film.py <vertical|landscape> render             -> /tmp/zainium-film/zainium-os-film-<orient>.mp4
Needs: python3, numpy, scipy, opencv-python, pillow, cairocffi, ffmpeg, and the fonts in templates/fonts.
python3 film.py <vertical|landscape> sound              re-mux sound only
"""
import base64, io, math, re, subprocess, sys, wave
from pathlib import Path
import cairocffi as cairo
import cv2
import numpy as np
from PIL import Image
from scipy.signal import lfilter

ORIENT = sys.argv[1]
W, H = (1080, 1920) if ORIENT == "vertical" else (1920, 1080)
V = ORIENT == "vertical"
FPS = 30
CX, CY = W / 2, H / 2
REPO = Path(__file__).resolve().parents[1]
HERE = Path("/tmp/zainium-film")
HERE.mkdir(exist_ok=True)
SHOTS = REPO / "screenshots"
OUT = HERE / ORIENT

SCENES = [("hook", 0.0, 4.5), ("intro", 4.5, 9.5), ("boot", 9.5, 13.5), ("sealed", 13.5, 17.5),
          ("root", 17.5, 21.5), ("lockdown", 21.5, 25.5), ("nousr", 25.5, 29.5), ("layers", 29.5, 34.0),
          ("search", 34.0, 38.0), ("depends", 38.0, 42.0), ("libc", 42.0, 46.0), ("scratch", 46.0, 50.5),
          ("fetch", 50.5, 54.5), ("store", 54.5, 58.5), ("ai", 58.5, 62.5), ("logo", 62.5, 69.0)]
DUR = SCENES[-1][2]
NFRAMES = round(DUR * FPS)

# layout: where text and planes sit in each orientation
if V:
    L = dict(text_y=820, plane_y=1200, pw=1.0, logo_y=820, word_y=1200, tag_y=1300, sub_y=1370, url_y=1450,
             intro_logo_y=900, intro_small_y=620, intro_word_y=1290, orbit=(CX, 1080, 380, 150),
             scratch_y=720, layer_y0=1020, layer_dy=170, cap_y=300, handle=(230, 1640))
else:
    L = dict(text_y=260, plane_y=700, pw=1.08, logo_y=380, word_y=690, tag_y=790, sub_y=850, url_y=925,
             intro_logo_y=470, intro_small_y=190, intro_word_y=790, orbit=(CX, 640, 560, 120),
             scratch_y=230, layer_y0=470, layer_dy=150, cap_y=None, handle=(230, 1028))


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def smooth_arr(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def fade(t, t0, t1, fin=0.5, fout=0.5):
    return smooth((t - t0) / fin) * (1 - smooth((t - (t1 - fout)) / fout))


# ---------- text and glyphs ----------
def text_mask(lines, family, size, bold=False, spacing=1.25, box=False, pad=18, min_w=0):
    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    probe = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
    probe.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
    probe.set_font_size(size)
    widths = [probe.text_extents(l)[4] for l in lines]
    asc, desc = probe.font_extents()[:2]
    lh = size * spacing
    w = int(max(max(widths) + 2 * pad + 4, min_w))
    h = int(lh * (len(lines) - 1) + asc + desc + 2 * pad)
    surf = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    ctx = cairo.Context(surf)
    ctx.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
    ctx.set_font_size(size)
    for i, (l, lw) in enumerate(zip(lines, widths)):
        ctx.move_to((w - lw) / 2, pad + asc + i * lh)
        ctx.show_text(l)
    if box:
        ctx.set_line_width(2)
        ctx.rectangle(2, 2, w - 4, h - 4)
        ctx.stroke()
    surf.flush()
    a = np.frombuffer(surf.get_data(), np.uint8).reshape(h, surf.get_stride())[:, :w]
    return a.astype(np.float32) / 255.0


def glow_of(mask, radius):
    m = cv2.copyMakeBorder(mask, radius * 2, radius * 2, radius * 2, radius * 2, cv2.BORDER_CONSTANT, 0)
    small = cv2.resize(m, (m.shape[1] // 4 + 1, m.shape[0] // 4 + 1), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), radius / 4)
    return cv2.resize(small, (m.shape[1], m.shape[0]), interpolation=cv2.INTER_LINEAR)


def clip_box(cx, cy, w, h):
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    return x0, y0, max(x0, 0), max(y0, 0), min(x0 + w, W), min(y0 + h, H)


def blend_mask(frame, mask, cx, cy, opacity, color=(255, 255, 255), add=False):
    if opacity <= 0.003:
        return
    h, w = mask.shape
    x0, y0, fx0, fy0, fx1, fy1 = clip_box(cx, cy, w, h)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    m = mask[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0, None] * opacity
    roi = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    col = np.array(color, np.float32)
    out = roi + col * m if add else roi * (1 - m) + col * m
    frame[fy0:fy1, fx0:fx1] = np.clip(out, 0, 255).astype(np.uint8)


class Glyph:
    def __init__(self, mask, glow_radius=26, rgb=None):
        self.mask, self.rgb = mask, rgb
        self.glow = glow_of(mask, glow_radius)

    def draw(self, frame, cx, cy, opacity, scale=1.0, glow=0.55, color=(255, 255, 255)):
        if opacity <= 0.003:
            return
        def sc(a):
            if abs(scale - 1) < 1e-3:
                return a
            return cv2.resize(a, (max(1, int(a.shape[1] * scale)), max(1, int(a.shape[0] * scale))),
                              interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        if glow > 0:
            blend_mask(frame, sc(self.glow), cx, cy, opacity * glow, color, add=True)
        if self.rgb is None:
            blend_mask(frame, sc(self.mask), cx, cy, opacity, color)
            return
        m, rgb = sc(self.mask), sc(self.rgb)
        h, w = m.shape
        x0, y0, fx0, fy0, fx1, fy1 = clip_box(cx, cy, w, h)
        if fx0 >= fx1 or fy0 >= fy1:
            return
        a = m[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0, None] * opacity
        src = rgb[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0]
        roi = frame[fy0:fy1, fx0:fx1].astype(np.float32)
        frame[fy0:fy1, fx0:fx1] = np.clip(roi * (1 - a) + src * a, 0, 255).astype(np.uint8)


def phrase(lines, size=None):
    size = size or (78 if V else 74)
    return Glyph(text_mask(lines, "Special Elite", size, spacing=1.2), glow_radius=30)


def plane_alpha(h, w, far_fade=0.5):
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    a = smooth_arr(y / far_fade) * smooth_arr((1 - y) / 0.06) * smooth_arr(x / 0.04) * smooth_arr((1 - x) / 0.04)
    return (a * 255).astype(np.uint8)


def assets():
    A = {}
    s = open(REPO / "templates/post-square.svg").read()
    i = s.index('<svg x="112" y="84"')
    parts = re.findall(r'data:image/png;base64,([A-Za-z0-9+/=]+)', s[i:i + 400000])[:2]
    mask = np.asarray(Image.open(io.BytesIO(base64.b64decode(parts[0]))).convert("L"), np.float32) / 255
    rgb = np.asarray(Image.open(io.BytesIO(base64.b64decode(parts[1]))).convert("RGB"), np.float32)
    ys, xs = np.where(mask > 0.05)
    mask, rgb = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1], rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    A["logo"] = Glyph(mask, glow_radius=40, rgb=rgb)
    A["caption"] = Glyph(text_mask(["Introducing Zainium OS", "sealed Linux for the age of AI"], "Anonymous Pro",
                                   44, bold=True, spacing=1.3), glow_radius=10)
    A["handle"] = Glyph(text_mask(["Zainium Dynamics"], "Special Elite", 36, pad=8), glow_radius=8)
    P = {"hook": ["What if even root", "couldn't break", "your system?"] if V else
                  ["What if even root", "couldn't break your system?"],
         "boot": ["Checked at every boot."],
         "sealed": ["A sealed base."],
         "root": ["Even root", "can't touch it."],
         "lockdown": ["Locked down", "from the kernel up."],
         "nousr": ["No /usr.", "No /bin."],
         "layers": ["DHS: three layers,", "one owner each."],
         "search": ["One command.", "Three repos."],
         "depends": ["It knows what", "the base protects."],
         "libc": ["Two C libraries.", "No conflict."],
         "scratch": ["Built from scratch."],
         "fetch": ["The Linux kernel,", "patched to seal", "the base."] if V else
                  ["The Linux kernel,", "patched to seal the base."],
         "store": ["Flathub and the", "COSMIC Store, built in."],
         "ai": ["Hardened Linux", "for the age of AI."]}
    for k, lines in P.items():
        A["p_" + k] = phrase(lines)
    A["dhs"] = Glyph(text_mask(["Dualayer Hierarchy Standard 1.1.1"], "Anonymous Pro", 32), glow_radius=8)
    A["intro_small"] = Glyph(text_mask(["Introducing"], "Anonymous Pro", 46, bold=True), glow_radius=12)
    A["intro_word"] = Glyph(text_mask(["Zainium OS"], "Special Elite", 132 if V else 120), glow_radius=34)
    A["word"] = Glyph(text_mask(["ZAINIUM OS"], "Special Elite", 128 if V else 112), glow_radius=34)
    A["tag"] = Glyph(text_mask(["Sealed Linux, hardened for the age of AI"], "Anonymous Pro", 36), glow_radius=10)
    A["sub"] = Glyph(text_mask(["Free software. GPL-3.0. Built from scratch."], "Anonymous Pro", 30), glow_radius=8)
    A["url"] = Glyph(text_mask(["zainiumdynamics.tech"], "Anonymous Pro", 38, bold=True), glow_radius=10)
    A["labels"] = [Glyph(text_mask([t], "Anonymous Pro", 40, bold=True, box=True, pad=16), glow_radius=14)
                   for t in ["musl", "fs-verity", "IPE", "Landlock", "zex", "COSMIC", "Rust", "elevate"]]
    lw = 760 if V else 820
    A["layers"] = [Glyph(text_mask([a, b], "Anonymous Pro", 38, bold=False, box=True, pad=22, spacing=1.35,
                                   min_w=lw), glow_radius=16)
                   for a, b in [("syshub", "the sealed base, read-only"),
                                ("userland  (zexlib on Zainium)", "everything you install"),
                                ("ignition  (zaisys on Zainium)", "kernel, initramfs, boot")]]
    shots = {"boot": ("securing-splash.webp", (480, 260, 1440, 1060), 0.12),
             "sealed": ("fs-verity-refuses.webp", (0, 190, 900, 500), 0.5),
             "root": ("elevate-protects.webp", (0, 88, 760, 392), 0.5),
             "lockdown": ("kernel-lockdown.webp", (0, 88, 760, 380), 0.5),
             "nousr": ("overlayer-layers.webp", (0, 90, 1020, 340), 0.5),
             "search": ("zex-search.webp", (0, 88, 900, 490), 0.4),
             "depends": ("zex-depends.webp", (0, 88, 640, 540), 0.4),
             "libc": ("glibc-and-musl.webp", (0, 88, 960, 348), 0.5),
             "fetch": ("screenfetch.webp", (0, 88, 860, 590), 0.3),
             "store": ("cosmic-store.webp", None, 0.08),
             "ai": ("desktop.webp", None, 0.08)}
    for k, (f, box, ff) in shots.items():
        im = Image.open(SHOTS / f).convert("RGB")
        if box:
            im = im.crop(box)
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        img = np.asarray(im).astype(np.float32)
        soft = cv2.GaussianBlur(img, (0, 0), 1.6)
        img = np.clip(img * 1.6 - soft * 0.6, 0, 255).astype(np.uint8)
        A["shot_" + k] = (img, plane_alpha(*img.shape[:2], far_fade=min(ff, 0.22)))
    return A


# ---------- stars ----------
rng = np.random.default_rng(7)
NST = 1100
SX = rng.uniform(-1.6, 1.6, NST).astype(np.float32) * (W / 1080)
SY = rng.uniform(-1.6, 1.6, NST).astype(np.float32) * (H / 1080)
SZ0 = rng.uniform(0.05, 1.0, NST).astype(np.float32)
SB = rng.uniform(0.35, 1.0, NST).astype(np.float32)


def star_speed(t):
    return 0.07 + 1.1 * math.exp(-((t - 4.85) / 0.35) ** 2) + 1.5 * math.exp(-((t - 62.75) / 0.4) ** 2)


TRAVEL = np.concatenate([[0], np.cumsum([star_speed(i / FPS) / FPS for i in range(NFRAMES + 1)])])


def draw_stars(frame, fi):
    z = (SZ0 - TRAVEL[fi]) % 1.0 + 0.04
    v = star_speed(fi / FPS)
    f = 520
    px, py = CX + f * SX / z, CY + f * SY / z
    b = np.clip(1.05 - z, 0, 1) * SB
    r = np.clip(2.4 / (z * 3 + 0.4), 0.6, 3.2)
    streak = min(v * 0.9, 1.2)
    for i in np.nonzero((px > -20) & (px < W + 20) & (py > -20) & (py < H + 20) & (b > 0.04))[0]:
        c = int(255 * b[i])
        col = (c, c, min(255, c + 18))
        p = (int(px[i] * 16), int(py[i] * 16))
        if streak > 0.15:
            z2 = z[i] + 0.035 * streak
            q = (int((CX + f * SX[i] / z2) * 16), int((CY + f * SY[i] / z2) * 16))
            cv2.line(frame, q, p, col, max(1, int(r[i] * 0.8)), cv2.LINE_AA, 4)
        else:
            cv2.circle(frame, p, int(r[i] * 16), col, -1, cv2.LINE_AA, 4)


def draw_plane(frame, shot, cx, cy, width, rot_x, rot_y, opacity, tz=1700.0, fcam=1500.0):
    if opacity <= 0.003:
        return
    img, alpha = shot
    h, w = img.shape[:2]
    hw, hh = width / 2, width * h / w / 2
    pts = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], np.float32)
    ax, ay = math.radians(rot_x), math.radians(rot_y)
    ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]], np.float32)
    rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]], np.float32)
    p3 = pts @ (rx @ ry).T
    p3[:, 2] += tz
    dst = np.stack([cx + fcam * p3[:, 0] / p3[:, 2], cy + fcam * p3[:, 1] / p3[:, 2]], 1).astype(np.float32)
    x0, y0 = np.floor(dst.min(0)).astype(int)
    x1, y1 = np.ceil(dst.max(0)).astype(int)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x0 >= x1 or y0 >= y1:
        return
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    M = cv2.getPerspectiveTransform(src, dst - np.array([x0, y0], np.float32))
    size = (x1 - x0, y1 - y0)
    wi = cv2.warpPerspective(img, M, size, flags=cv2.INTER_AREA)
    wa = cv2.warpPerspective(alpha, M, size, flags=cv2.INTER_LINEAR).astype(np.float32)[..., None] / 255 * opacity
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(roi * (1 - wa) + np.minimum(wi.astype(np.float32) * 1.3 + 4, 255) * wa,
                                  0, 255).astype(np.uint8)


def shine(glyph, frame, cx, cy, scale, p, strength=0.9):
    m = glyph.mask
    if abs(scale - 1) > 1e-3:
        m = cv2.resize(m, (int(m.shape[1] * scale), int(m.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    band = np.exp(-(((xx / w + yy / h) / 2 - (p * 1.6 - 0.3)) / 0.06) ** 2) * m * strength
    blend_mask(frame, band, cx, cy, 1.0, add=True)


# plane motion per scene: width, rot_x, rot_y start, rot_y end, x drift
PLANES = {"boot": (900, 8, -6, 4, 0), "sealed": (1200, 24, -14, -6, -50), "root": (1150, 24, 14, 6, 50),
          "lockdown": (1150, 24, -14, -6, -50), "nousr": (1250, 24, -12, -5, -50), "search": (1200, 22, 12, 5, 50),
          "depends": (980, 20, -12, -5, -40), "libc": (1200, 24, 12, 5, 50), "fetch": (1080, 20, -12, -4, -40),
          "store": (1000, 10, 12, 4, 0), "ai": (980, 10, -14, -4, 0)}


def scene_frame(A, fi):
    t = fi / FPS
    frame = np.zeros((H, W, 3), np.uint8)
    frame[:] = (3, 3, 6)
    draw_stars(frame, fi)
    name, a, b = next(s for s in SCENES if s[1] <= t < s[2]) if t < DUR else SCENES[-1]
    lt, T = t - a, b - a
    ease = smooth(lt / T)

    if name in PLANES:
        pw, rx, ry0, ry1, dx = PLANES[name]
        if not V:
            rx = rx * 0.8
        op = fade(lt, 0, T, 0.5, 0.5)
        draw_plane(frame, A["shot_" + name], CX - dx / 2 + dx * lt / T, L["plane_y"], pw * L["pw"], rx,
                   ry0 + (ry1 - ry0) * ease, op * 0.95, tz=1600 if name in ("store", "ai", "boot") else 1700)
        ty = L["text_y"] - (60 if V and name == "fetch" else 0)
        A["p_" + name].draw(frame, CX, ty, fade(lt, 0.3, T, 0.6, 0.5), 1.03 - 0.03 * ease)

    elif name == "hook":
        A["p_hook"].draw(frame, CX, CY if V else CY - 40, fade(lt, 0.4, T, 0.9, 0.6), 1.05 - 0.05 * ease)

    elif name == "intro":
        k = smooth(lt / 1.4)
        sc = (0.18 + 0.47 * k) if V else (0.12 + 0.38 * k)
        op = fade(lt, 0, T, 0.4, 0.5)
        A["logo"].draw(frame, CX, L["intro_logo_y"], op, sc, glow=0.5 + 0.6 * (1 - k))
        if lt > 1.0:
            shine(A["logo"], frame, CX, L["intro_logo_y"], sc, (lt - 1.0) / 1.2, 0.8 * op)
        if not V:
            A["intro_small"].draw(frame, CX, L["intro_small_y"], fade(lt, 1.0, T, 0.6, 0.5), glow=0.3,
                                  color=(200, 200, 200))
        A["intro_word"].draw(frame, CX, L["intro_word_y"], fade(lt, 1.4, T, 0.7, 0.5), 1.04 - 0.04 * ease)

    elif name == "layers":
        op = fade(lt, 0, T, 0.4, 0.5)
        A["p_layers"].draw(frame, CX, L["text_y"] - (100 if V else 0), fade(lt, 0.2, T, 0.6, 0.5))
        for i, g in enumerate(A["layers"]):
            k = smooth((lt - 0.7 - i * 0.45) / 0.6)
            y = L["layer_y0"] + i * L["layer_dy"] + 30 * (1 - k)
            g.draw(frame, CX, y, op * k, glow=0.35 if i else 0.7)
        A["dhs"].draw(frame, CX, L["layer_y0"] + 3 * L["layer_dy"] - 20, op * smooth((lt - 2.2) / 0.6), glow=0.2,
                      color=(185, 185, 185))

    elif name == "scratch":
        op = fade(lt, 0, T, 0.6, 0.6)
        ocx, ocy, rx, ry = L["orbit"]
        items = []
        for i, g in enumerate(A["labels"]):
            ang = lt * 0.9 + i * 2 * math.pi / len(A["labels"])
            d = math.sin(ang)
            items.append((d, g, ocx + rx * math.cos(ang), ocy + ry * d))
        items.sort(key=lambda x: x[0])
        for d, g, x, y in items:
            if d < 0:
                g.draw(frame, x, y, op * (0.25 + 0.4 * (d + 1)), 0.72 + 0.2 * d, glow=0.35)
        A["logo"].draw(frame, ocx, ocy, op, 0.36 if V else 0.3, glow=0.7)
        for d, g, x, y in items:
            if d >= 0:
                g.draw(frame, x, y, op * (0.55 + 0.45 * d), 0.82 + 0.25 * d, glow=0.45)
        A["p_scratch"].draw(frame, CX, L["scratch_y"], fade(lt, 0.4, T, 0.6, 0.6), 1.03 - 0.03 * ease)

    elif name == "logo":
        out = 1 - smooth((lt - (T - 0.8)) / 0.8)
        k = smooth(lt / 1.1)
        sc = (0.9 - 0.25 * k) if V else (0.62 - 0.17 * k)
        A["logo"].draw(frame, CX, L["logo_y"], k * out, sc, glow=0.45 + 0.9 * (1 - k))
        if lt > 0.9:
            shine(A["logo"], frame, CX, L["logo_y"], sc, (lt - 0.9) / 1.3, 0.9 * out)
        if lt > 3.4:
            shine(A["logo"], frame, CX, L["logo_y"], sc, (lt - 3.4) / 1.3, 0.6 * out)
        A["word"].draw(frame, CX, L["word_y"], smooth((lt - 0.7) / 0.6) * out, glow=0.5)
        A["tag"].draw(frame, CX, L["tag_y"], smooth((lt - 1.2) / 0.6) * out, glow=0.25)
        A["sub"].draw(frame, CX, L["sub_y"], smooth((lt - 1.6) / 0.6) * out, glow=0.15, color=(170, 170, 170))
        A["url"].draw(frame, CX, L["url_y"], smooth((lt - 2.0) / 0.6) * out, glow=0.3, color=(215, 215, 215))

    end = 1 - smooth((t - (DUR - 0.8)) / 0.8)
    if L["cap_y"]:
        A["caption"].draw(frame, CX, L["cap_y"], smooth((t - 0.2) / 0.6) * end, glow=0.25)
    _, hy = L["handle"]
    hop = smooth((t - 9.5) / 0.6) * end
    lg = A["logo"]
    lsc = 54 / lg.mask.shape[0]
    lw = lg.mask.shape[1] * lsc
    tw = A["handle"].mask.shape[1]
    margin = 56
    lg.draw(frame, margin + lw / 2, hy - 2, hop, lsc, glow=0.15)
    hx = margin + lw + 4 + tw / 2
    A["handle"].draw(frame, hx, hy, hop * 0.92, glow=0.15, color=(225, 225, 225))
    return frame


# ---------- sound ----------
def soundtrack(path):
    sr = 48000
    n = int(DUR * sr)
    t = np.arange(n) / sr
    rs = np.random.default_rng(3)

    def lp(x, cutoff):
        a = math.exp(-2 * math.pi * cutoff / sr)
        return lfilter([1 - a], [1, -a], x)

    def chord(freqs):
        s = np.zeros(n)
        for f, g in freqs:
            for det in (-0.6, 0.6):
                for hm in range(1, 6):
                    s += g / hm * np.sin(2 * math.pi * (f + det) * hm * t + hm)
        return s

    am = chord([(55, .5), (82.41, .32), (110, .28), (130.81, .16), (164.81, .14)])
    fm = chord([(43.65, .5), (87.31, .3), (110, .26), (130.81, .16), (174.61, .12)])
    cm = chord([(65.41, .5), (98, .3), (130.81, .26), (164.81, .16), (196, .12)])
    gm = chord([(49, .5), (73.42, .3), (98, .26), (123.47, .16), (146.83, .12)])
    seg = 8.0
    ph = (t / seg) % 4
    def wgt(k):
        d = np.minimum(np.abs(ph - k), 4 - np.abs(ph - k))
        return np.clip(1.5 - d * 1.0, 0, 1) if False else np.clip(1 - np.maximum(d - 0.4, 0) / 0.6, 0, 1)
    ws = [wgt(k + 0.5) for k in range(4)]
    tot = sum(ws) + 1e-6
    pad = (am * ws[0] + fm * ws[1] + cm * ws[2] + gm * ws[3]) / tot
    pad = lp(pad, 900) * (0.6 + 0.4 * np.sin(2 * math.pi * 0.09 * t))
    pad *= np.clip(t / 3.0, 0, 1) * np.clip((DUR - t) / 2.0, 0, 1)
    out = 0.05 * pad
    # a slow pulse once the film gets going
    pulse_on = np.clip((t - 9.5) / 2, 0, 1) * np.clip((62.5 - t) / 1.5, 0, 1)
    beat = (t % 1.0)
    out += 0.08 * pulse_on * np.sin(2 * math.pi * 55 * t) * np.exp(-beat * 7)

    def boom(at, amp=1.0, dec=1.3):
        k = t >= at
        tt = t[k] - at
        f = 34 + 70 * np.exp(-tt * 6)
        s = np.sin(2 * math.pi * np.cumsum(f) / sr) * np.exp(-tt / dec * 2.2)
        nz = lp(rs.standard_normal(k.sum()), 300) * np.exp(-tt * 9) * 2.5
        out[k] += amp * 0.5 * (s + nz)

    def whoosh(at, length=0.7, amp=0.25):
        k = (t >= at - length) & (t < at + 0.2)
        tt = t[k] - (at - length)
        env = np.sin(np.clip(tt / (length + 0.2), 0, 1) * math.pi) ** 2
        nz = lp(rs.standard_normal(k.sum()), 1800) - lp(rs.standard_normal(k.sum()), 200)
        out[k] += amp * env * nz

    boom(4.5, 1.0)
    boom(62.5, 1.0)
    for _, a, _b in SCENES[2:-1]:
        whoosh(a)
        boom(a, 0.3, 0.8)
    k = (t > 60.5) & (t < 62.5)
    tt = t[k] - 60.5
    out[k] += 0.22 * (tt / 2) ** 2 * lp(rs.standard_normal(k.sum()), 1500)
    out[k] += 0.08 * (tt / 2) * np.sin(2 * math.pi * (110 + 220 * (tt / 2) ** 2) * tt)
    out = out / np.max(np.abs(out)) * 0.89
    st = np.stack([out, np.roll(out, 240)], 1)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((st * 32767).astype("<i2").tobytes())


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS)]
FINAL = HERE / f"zainium-os-film-{ORIENT}.mp4"


def render():
    A = assets()
    OUT.mkdir(exist_ok=True)
    files = []
    for name, a, b in SCENES:
        f0, f1 = round(a * FPS), round(b * FPS)
        tmp, final = OUT / f"scene-{name}.tmp.mp4", OUT / f"scene-{name}.mp4"
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                              "-r", str(FPS), "-i", "-", *ENC, str(tmp)], stdin=subprocess.PIPE)
        for fi in range(f0, f1):
            p.stdin.write(scene_frame(A, fi).tobytes())
        p.stdin.close()
        assert p.wait() == 0
        tmp.rename(final)
        files.append(final)
    (OUT / "list.txt").write_text("".join(f"file '{f}'\n" for f in files))
    finish()


def finish():
    soundtrack(OUT / "sound.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(OUT / "list.txt"),
                    "-c", "copy", str(OUT / "video.mp4")], check=True)
    tmp = HERE / f"zainium-os-film-{ORIENT}.tmp.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(OUT / "video.mp4"), "-i", str(OUT / "sound.wav"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.rename(FINAL)


if __name__ == "__main__":
    cmd = sys.argv[2]
    if cmd == "scenes":
        A = assets()
        for name, a, b in SCENES:
            if name not in sys.argv[3:]:
                continue
            tmp, final = OUT / f"scene-{name}.tmp.mp4", OUT / f"scene-{name}.mp4"
            p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                                  f"{W}x{H}", "-r", str(FPS), "-i", "-", *ENC, str(tmp)], stdin=subprocess.PIPE)
            for fi in range(round(a * FPS), round(b * FPS)):
                p.stdin.write(scene_frame(A, fi).tobytes())
            p.stdin.close()
            assert p.wait() == 0
            tmp.rename(final)
        finish()
    elif cmd == "frames":
        A = assets()
        d = Path("/tmp/film-check") / ORIENT
        d.mkdir(parents=True, exist_ok=True)
        for s in sys.argv[3:]:
            Image.fromarray(scene_frame(A, round(float(s) * FPS))).save(d / f"t{float(s):05.1f}.jpg", quality=88)
    elif cmd == "sound":
        finish()
    else:
        render()
