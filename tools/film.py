"""Zainium OS launch film, final cut (about 73 s), in vertical and landscape.

python3 final.py <vertical|landscape> frames t1 t2 ...   check frames -> /tmp/final-check/<orient>/
python3 final.py <vertical|landscape> render             -> /tmp/zainium-film/zainium-os-final2-<orient>.mp4
Needs: python3, numpy, scipy, opencv-python, pillow, cairocffi, ffmpeg, and the fonts in templates/fonts.
python3 final.py <vertical|landscape> scenes n1 n2 ...   re-render named scenes, then re-join
"""
import base64, io, math, re, subprocess, sys, wave
from pathlib import Path
import cairocffi as cairo
import cv2
import numpy as np
from PIL import Image
from scipy.signal import lfilter

ORIENT = sys.argv[1]
V = ORIENT == "vertical"
W, H = (1080, 1920) if V else (1920, 1080)
FPS = 30
CX, CY = W / 2, H / 2
REPO = Path(__file__).resolve().parents[1]
SHOTS = REPO / "screenshots"
HERE = Path("/tmp/zainium-film")
HERE.mkdir(exist_ok=True)
OUT = HERE / ("final2-" + ORIENT)

# name, start, end, kind, payload. Every cut sits on a bar line (120 bpm, 2 s a bar).
SCENES = [
    ("comet", 0, 4, "comet", None),
    ("title", 4, 8, "title", None),
    ("desktop", 8, 12, "screen", "The COSMIC desktop, on Wayland."),
    ("settings", 12, 16, "screen", "Linux 7.3 and COSMIC 1.12."),
    ("launcher", 16, 20, "screen", "Your apps, one search away."),
    ("w_sealed", 20, 22, "word", ["Sealed."]),
    ("sealed", 22, 26, "screen", "Every base file is hashed with fs-verity."),
    ("boot", 26, 30, "screen", "And checked again at every boot."),
    ("n_files", 30, 32, "number", ("25,791", "base files checked at boot")),
    ("root", 32, 36, "screen", "Root asks. The base says no."),
    ("w_root", 36, 38, "word", ["Not even", "root."] if V else ["Not even root."]),
    ("lockdown", 38, 42, "screen", "Lockdown, AppArmor, Landlock and IPE."),
    ("n_time", 42, 44, "number", ("0.65 s", "to verify the seal at boot")),
    ("w_nousr", 44, 46, "word", ["No /usr."]),
    ("nousr", 46, 50, "screen", "Everything lives under /overlayer."),
    ("layers", 50, 56, "layers", None),
    ("w_zex", 56, 58, "word", ["Meet zex."]),
    ("search", 58, 62, "screen", "One search across Alpine, Chimera and Void."),
    ("install", 62, 66, "screen", "Installs go to userland. The base is skipped."),
    ("depends", 66, 70, "screen", "zex knows what the base protects."),
    ("history", 70, 74, "screen", "Every install can be rolled back."),
    ("pin", 74, 78, "screen", "Pin the versions you want to keep."),
    ("libc", 78, 82, "screen", "musl and glibc, side by side."),
    ("store", 82, 86, "screen", "Flathub and the COSMIC Store, built in."),
    ("guide", 86, 88, "screen", "The Zainium Guide explains it all."),
    ("multiboot", 88, 90, "screen", "A fallback kernel in the boot menu."),
    ("w_hard", 90, 92, "invert", ["HARDENED."]),
    ("ai", 92, 96, "line", "For the age of AI."),
    ("sentinel", 96, 104, "sentinel", None),
    ("installer", 104, 106, "screen", "Install it in a few clicks."),
    ("end", 106, 114, "end", None),
]
DUR = SCENES[-1][2]
NFRAMES = round(DUR * FPS)

# file, crop box (full-size pixels), zoom focus (fraction of the crop)
SHOT_FILES = {"desktop": ("desktop.webp", None, (0.5, 0.75)),
              "settings": ("settings-about.webp", (760, 590, 1440, 900), (0.7, 0.55)),
              "launcher": ("app-launcher.webp", (370, 60, 1570, 750), (0.4, 0.2)),
              "sealed": ("fs-verity-refuses.webp", (0, 88, 960, 500), (0.45, 0.45)),
              "boot": ("securing-splash.webp", (560, 300, 1360, 1060), (0.5, 0.5)),
              "root": ("elevate-protects.webp", (0, 88, 820, 400), (0.45, 0.3)),
              "lockdown": ("kernel-lockdown.webp", (0, 88, 820, 400), (0.4, 0.6)),
              "nousr": ("overlayer-layers.webp", (0, 88, 1020, 340), (0.3, 0.35)),
              "search": ("zex-search.webp", (0, 88, 960, 500), (0.3, 0.55)),
              "install": ("zex-install.webp", (0, 88, 740, 880), (0.35, 0.12)),
              "depends": ("zex-depends.webp", (0, 88, 640, 540), (0.3, 0.6)),
              "history": ("zex-history.webp", (0, 88, 880, 300), (0.4, 0.5)),
              "pin": ("zex-pin.webp", (0, 88, 640, 680), (0.3, 0.2)),
              "libc": ("glibc-and-musl.webp", (0, 88, 980, 360), (0.45, 0.8)),
              "store": ("cosmic-store.webp", None, (0.35, 0.3)),
              "guide": ("zainium-guide.webp", (0, 60, 1300, 820), (0.6, 0.4)),
              "multiboot": ("multiboot-menu.webp", (440, 340, 840, 460), (0.4, 0.5)),
              "installer": ("installer-welcome.webp", (205, 70, 1085, 690), (0.3, 0.5))}


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def fade(t, t0, t1, fin=0.5, fout=0.5):
    return smooth((t - t0) / fin) * (1 - smooth((t - (t1 - fout)) / fout))


# ---------- drawing helpers ----------
def text_mask(lines, family, size, bold=False, spacing=1.15, box=False, pad=18, min_w=0, max_w=None):
    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    def measure(sz):
        c = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
        c.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
        c.set_font_size(sz)
        return [c.text_extents(l)[4] for l in lines], c.font_extents()[:2]
    widths, (asc, desc) = measure(size)
    if max_w and max(widths) > max_w:
        size = size * max_w / max(widths)
        widths, (asc, desc) = measure(size)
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


def blur_small(a, sigma):
    """Gaussian blur done at quarter size (cheap for wide blurs)."""
    if sigma < 1.0:
        return cv2.GaussianBlur(a, (0, 0), max(sigma, 0.3)) if sigma > 0.3 else a
    h, w = a.shape[:2]
    s = cv2.resize(a, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    s = cv2.GaussianBlur(s, (0, 0), sigma / 4)
    return cv2.resize(s, (w, h), interpolation=cv2.INTER_LINEAR)


def pad_mask(m, p):
    return cv2.copyMakeBorder(m, p, p, p, p, cv2.BORDER_CONSTANT, 0)


def clip_box(cx, cy, w, h):
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    return x0, y0, max(x0, 0), max(y0, 0), min(x0 + w, W), min(y0 + h, H)


def blend(frame, mask, cx, cy, opacity, color=(255, 255, 255), add=False, rgb=None):
    if opacity <= 0.003:
        return
    h, w = mask.shape
    x0, y0, fx0, fy0, fx1, fy1 = clip_box(cx, cy, w, h)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    m = mask[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0, None] * opacity
    roi = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    src = rgb[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0] if rgb is not None else np.array(color, np.float32)
    out = roi + src * m if add else roi * (1 - m) + src * m
    frame[fy0:fy1, fx0:fx1] = np.clip(out, 0, 255).astype(np.uint8)


def scaled(a, s):
    if abs(s - 1) < 1e-3:
        return a
    return cv2.resize(a, (max(1, int(a.shape[1] * s)), max(1, int(a.shape[0] * s))),
                      interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)


class Glyph:
    def __init__(self, mask, glow=24, rgb=None):
        p = glow * 2
        self.mask = pad_mask(mask, p)
        self.rgb = None if rgb is None else cv2.copyMakeBorder(rgb, p, p, p, p, cv2.BORDER_CONSTANT, 0)
        self.glow = blur_small(self.mask, glow)

    def draw(self, frame, cx, cy, op, scale=1.0, glow=0.5, color=(255, 255, 255), blur=0.0, mblur=0.0):
        if op <= 0.003:
            return
        m = scaled(self.mask, scale)
        if mblur > 1:
            k = int(mblur) | 1
            m = cv2.blur(m, (k, 1))
        if blur > 0.5:
            m = blur_small(m, blur)
        if glow > 0:
            blend(frame, scaled(self.glow, scale), cx, cy, op * glow, color, add=True)
        rgb = scaled(self.rgb, scale) if self.rgb is not None else None
        if rgb is not None and (mblur > 1 or blur > 0.5):
            rgb = None
        blend(frame, m, cx, cy, op, color, rgb=rgb)


# ---------- backgrounds ----------
QW, QH = W // 4, H // 4
_yy, _xx = np.mgrid[0:QH, 0:QW].astype(np.float32)
_xx /= QW
_yy /= QH


def lights(t, strength=1.0):
    """Two soft moving lights in silver and cold grey (the reference's orange and blue, in brand colours)."""
    ax, ay = 0.15 + 0.08 * math.sin(t * 0.21), 0.85 + 0.05 * math.cos(t * 0.17)
    bx, by = 0.88 + 0.06 * math.cos(t * 0.19), 0.12 + 0.05 * math.sin(t * 0.23)
    asp = W / H
    da = ((_xx - ax) * asp) ** 2 + (_yy - ay) ** 2
    db = ((_xx - bx) * asp) ** 2 + (_yy - by) ** 2
    l = 58 * np.exp(-da / 0.09) + 40 * np.exp(-db / 0.07)
    img = np.stack([l * 0.95, l * 0.97, l * 1.05], -1) * strength
    return cv2.resize(img, (W, H), interpolation=cv2.INTER_LINEAR)


def silk(t, strength=1.0):
    """A slow grey silk surface, like the reference's flowing cloth background."""
    u = _xx * 3.2 + _yy * 1.4
    v = _yy * 2.6 - _xx * 0.8
    f = u + 0.9 * np.sin(v * 2.1 + t * 0.35) + 0.5 * np.sin(u * 1.3 - t * 0.22)
    s = np.sin(f * 2.4)
    d = np.cos(f * 2.4)
    lum = 18 + 34 * (0.5 + 0.5 * s) + 70 * np.clip(d, 0, 1) ** 6
    lum *= 0.55 + 0.45 * np.clip(1.2 - _yy * 0.6, 0, 1)
    img = np.repeat(lum[..., None], 3, -1) * strength
    return cv2.resize(cv2.GaussianBlur(img, (0, 0), 1.2), (W, H), interpolation=cv2.INTER_CUBIC)


rng = np.random.default_rng(11)
DUST = np.stack([rng.uniform(0, W, 160), rng.uniform(0, H, 160), rng.uniform(0.3, 1, 160), rng.uniform(0.6, 2.0, 160)], 1)


def dust(frame, t, op):
    for x, y, b, r in DUST:
        yy = (y - t * 12 * r) % H
        c = int(150 * b * op)
        if c > 4:
            cv2.circle(frame, (int(x * 16), int(yy * 16)), int(r * 16), (c, c, c), -1, cv2.LINE_AA, 4)


# ---------- assets ----------
def round_alpha(h, w, r):
    a = np.zeros((h, w), np.uint8)
    cv2.rectangle(a, (r, 0), (w - r, h), 255, -1)
    cv2.rectangle(a, (0, r), (w, h - r), 255, -1)
    for cx, cy in ((r, r), (w - r, r), (r, h - r), (w - r, h - r)):
        cv2.circle(a, (cx, cy), r, 255, -1, cv2.LINE_AA)
    return a


def assets():
    A = {}
    s = open(REPO / "templates/post-square.svg").read()
    i = s.index('<svg x="112" y="84"')
    parts = re.findall(r'data:image/png;base64,([A-Za-z0-9+/=]+)', s[i:i + 400000])[:2]
    mask = np.asarray(Image.open(io.BytesIO(base64.b64decode(parts[0]))).convert("L"), np.float32) / 255
    rgb = np.asarray(Image.open(io.BytesIO(base64.b64decode(parts[1]))).convert("RGB"), np.float32)
    ys, xs = np.where(mask > 0.05)
    mask, rgb = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1], rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    A["logo"] = Glyph(mask, glow=40, rgb=rgb)
    A["logo_mask"] = mask
    # outline path for the comet trace
    cs, _ = cv2.findContours((mask > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    A["contours"] = [c[:, 0, :].astype(np.float32) for c in sorted(cs, key=len, reverse=True)[:3]]
    sans = "Anonymous Pro"
    disp = "Special Elite"
    mw = W * 0.86
    A["brand"] = Glyph(text_mask(["Zainium Dynamics"], disp, 36, pad=8), glow=8)
    A["intro_small"] = Glyph(text_mask(["Introducing"], sans, 46 if V else 44, bold=True), glow=12)
    A["intro_word"] = Glyph(text_mask(["Zainium OS"], disp, 150 if V else 140, max_w=mw), glow=36)
    A["release"] = Glyph(text_mask(["Sealed Linux, hardened for the age of AI"], sans, 38 if V else 36, max_w=mw), glow=10)
    for name, a, b, kind, pay in SCENES:
        if kind == "screen":
            A["cap_" + name] = Glyph(text_mask([pay] if not V or len(pay) < 30 else wrap(pay), sans,
                                               50 if V else 52, bold=True, max_w=mw), glow=12)
        elif kind in ("word", "invert"):
            A["word_" + name] = Glyph(text_mask(pay, disp, 230 if V else 250, max_w=mw, spacing=1.05), glow=30)
        elif kind == "number":
            A["num_" + name] = Glyph(text_mask([pay[0]], disp, 260 if V else 280, max_w=mw), glow=34)
            A["sub_" + name] = Glyph(text_mask([pay[1]], sans, 44 if V else 42, bold=True, max_w=mw), glow=10)
        elif kind == "line":
            A["line_" + name] = Glyph(text_mask([pay], disp, 96 if V else 104, max_w=mw), glow=26)
    A["layers_title"] = Glyph(text_mask(["DHS: three layers,", "one owner each."], disp, 86 if V else 80,
                                        max_w=mw), glow=26)
    lw = 800 if V else 860
    A["layers"] = [Glyph(text_mask([x, y], sans, 38, box=True, pad=22, spacing=1.35, min_w=lw), glow=14)
                   for x, y in [("syshub", "the sealed base, read-only"),
                                ("userland  (zexlib on Zainium)", "everything you install"),
                                ("ignition  (zaisys on Zainium)", "kernel, initramfs, boot")]]
    A["dhs_note"] = Glyph(text_mask(["Dualayer Hierarchy Standard 1.1.1"], sans, 32), glow=8)
    A["sn_title"] = Glyph(text_mask(["Zainium Sentinel"], disp, 120 if V else 120, max_w=mw), glow=30)
    A["sn_sub"] = Glyph(text_mask(["A sandbox for AI agents"], sans, 46 if V else 44, bold=True), glow=12)
    A["sn_chips"] = [Glyph(text_mask([x, y], sans, 36 if V else 30, box=True, pad=20, spacing=1.35,
                                     min_w=640 if V else 560),
                           glow=12)
                     for x, y in [("Landlock", "limits the files it can touch"),
                                  ("seccomp", "limits the syscalls it can make"),
                                  ("eBPF", "watches what it actually does")]]
    A["sn_soon"] = Glyph(text_mask(["Coming soon."], sans, 40, bold=True), glow=10)
    A["end_word"] = Glyph(text_mask(["Zainium OS"], disp, 150 if V else 132, max_w=mw), glow=36)
    A["end_tag"] = Glyph(text_mask(["Hardened Linux for the age of AI."], sans, 40 if V else 38, max_w=mw), glow=10)
    A["end_rel"] = Glyph(text_mask(["Sealed Linux. Free software under the GPL-3.0."], sans, 34 if V else 32), glow=8)
    A["end_url"] = Glyph(text_mask(["zainiumdynamics.tech"], sans, 40 if V else 38, bold=True), glow=10)
    for k, (f, box, _focus) in SHOT_FILES.items():
        im = Image.open(SHOTS / f).convert("RGB")
        if box:
            im = im.crop(box)
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        img = np.asarray(im).astype(np.float32)
        img = np.clip(img * 1.45 - cv2.GaussianBlur(img, (0, 0), 1.4) * 0.45, 0, 255).astype(np.uint8)
        a = round_alpha(img.shape[0], img.shape[1], 36)
        A["shot_" + k] = (img, a)
    return A


def wrap(text):
    words = text.split()
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        d = abs(len(a) - len(b))
        if best is None or d < best[0]:
            best = (d, [a, b])
    return best[1]


# ---------- screens ----------
def project(width, h_over_w, rx, ry, cx, cy, tz=1700.0, f=1500.0):
    hw, hh = width / 2, width * h_over_w / 2
    pts = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], np.float32)
    ax, ay = math.radians(rx), math.radians(ry)
    Ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]], np.float32)
    Rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]], np.float32)
    p3 = pts @ (Rx @ Ry).T
    p3[:, 2] += tz
    return np.stack([cx + f * p3[:, 0] / p3[:, 2], cy + f * p3[:, 1] / p3[:, 2]], 1).astype(np.float32)


def draw_screen(frame, shot, dst, op, blur=0.0, shadow=0.75):
    if op <= 0.003:
        return
    img, alpha = shot
    h, w = img.shape[:2]
    pad = 80
    x0, y0 = np.floor(dst.min(0)).astype(int) - pad
    x1, y1 = np.ceil(dst.max(0)).astype(int) + pad
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x0 >= x1 or y0 >= y1:
        return
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    M = cv2.getPerspectiveTransform(src, dst - np.array([x0, y0], np.float32))
    size = (x1 - x0, y1 - y0)
    wi = cv2.warpPerspective(img, M, size, flags=cv2.INTER_AREA).astype(np.float32)
    wa = cv2.warpPerspective(alpha, M, size, flags=cv2.INTER_AREA).astype(np.float32) / 255
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    sh = blur_small(wa, 40)
    sh = np.roll(sh, 30, axis=0) * shadow * op
    roi *= (1 - sh[..., None])
    if blur > 0.5:
        wi = blur_small(wi, blur)
        wa = blur_small(wa, blur)
    a = (wa * op)[..., None]
    # thin light rim
    rim = np.clip(wa - blur_small(wa, 2.5), 0, 1)[..., None] * 90 * op
    out = roi * (1 - a) + np.minimum(wi * 1.22 + 4, 255) * a + rim
    frame[y0:y1, x0:x1] = np.clip(out, 0, 255).astype(np.uint8)


def screen_quad(name, img, lt, T):
    hw = img.shape[0] / img.shape[1]
    maxw, maxh = (920, 980) if V else (1500, 680)
    width = min(maxw, maxh / hw)
    e = smooth(lt / T)
    side = 1 if (sum(map(ord, name)) % 2) else -1
    dst = project(width, hw, 5 - 3 * e, side * (7 - 9 * e), CX, CY - (90 if V else 70), tz=1500)
    # push in towards the focus line in the second half of the scene
    fx, fy = SHOT_FILES[name][2]
    z = 1 + (0.1 if V else 0.14) * smooth((lt - T * 0.35) / (T * 0.6))
    tl, tr, br, bl = dst
    F = tl + (tr - tl) * fx + (bl - tl) * fy
    C = np.array([CX, CY - (90 if V else 70)], np.float32)
    k = smooth((lt - T * 0.35) / (T * 0.6)) * 0.3
    q = F + (dst - F) * z + (C - F) * k
    # keep the whole screen inside the frame
    x0, x1 = q[:, 0].min(), q[:, 0].max()
    m = 24
    if x1 - x0 < W - 2 * m:
        q[:, 0] += max(0, m - x0) - max(0, x1 - (W - m))
    return q.astype(np.float32)


# ---------- scenes ----------
def comet_scene(frame, A, lt, T):
    frame[:] = np.clip(frame.astype(np.float32) + lights(lt, 0.25 * smooth(lt / 2)), 0, 255).astype(np.uint8)
    m = A["logo_mask"]
    sc = (0.62 if V else 0.5)
    lh, lw = m.shape
    ox, oy = CX - lw * sc / 2, (CY - 60 if V else CY - 40) - lh * sc / 2
    prog = smooth((lt - 0.2) / 2.4)
    layer = np.zeros((H, W), np.float32)
    heads = []
    for ci, c in enumerate(A["contours"]):
        n = len(c)
        if n < 8:
            continue
        pts = c * sc + np.array([ox, oy], np.float32)
        for start in (0.0, 0.5) if ci == 0 else (0.25,):
            k = int(prog * n * (0.5 if ci == 0 else 1.0))
            idx = (np.arange(k) + int(start * n)) % n
            if k > 1:
                seg = pts[idx].astype(np.int32)
                cv2.polylines(layer, [seg.reshape(-1, 1, 2)], False, 0.85, 2, cv2.LINE_AA)
                heads.append(pts[idx[-1]])
    # comets flying in before the trace starts
    for j, (sx, sy) in enumerate(((W * 1.1, -H * 0.1), (W * 0.9, H * 1.1))):
        p = smooth(lt / 0.7)
        if p < 1:
            tx, ty = (CX, CY) if not A["contours"] else (ox + lw * sc * (0.3 + 0.4 * j), oy + lh * sc * 0.5)
            hx, hy = sx + (tx - sx) * p, sy + (ty - sy) * p
            tail = (sx + (tx - sx) * max(p - 0.18, 0), sy + (ty - sy) * max(p - 0.18, 0))
            cv2.line(layer, (int(tail[0]), int(tail[1])), (int(hx), int(hy)), 0.6, 2, cv2.LINE_AA)
            heads.append(np.array([hx, hy]))
    glow = blur_small(layer, 6) * 1.8
    fill = smooth((lt - 2.5) / 0.9)
    out = frame.astype(np.float32)
    out += (layer + glow)[..., None] * 255 * (1 - fill * 0.85)
    if prog < 0.999 or lt < 2.7:
        for hp in heads:
            r = 70
            x, y = int(hp[0]), int(hp[1])
            if not (-r < x < W + r and -r < y < H + r):
                continue
            ys, xs = slice(max(y - r, 0), min(y + r, H)), slice(max(x - r, 0), min(x + r, W))
            gy, gx = np.mgrid[ys, xs].astype(np.float32)
            d2 = (gx - hp[0]) ** 2 + (gy - hp[1]) ** 2
            out[ys, xs] += (np.exp(-d2 / 60) * 255 + np.exp(-d2 / 900) * 120)[..., None]
    frame[:] = np.clip(out, 0, 255).astype(np.uint8)
    if fill > 0:
        A["logo"].draw(frame, CX, CY - 60 if V else CY - 40, fill, sc, glow=0.4 + 0.8 * fill * (1 - fill) * 4)
    # expanding ring at the moment the logo fills
    rt = lt - 2.7
    if 0 < rt < 1.2:
        r = int((lw * sc * 0.6) * (1 + rt * 0.9))
        ring = np.zeros((H, W), np.float32)
        cv2.circle(ring, (int(CX), int(CY - 60 if V else CY - 40)), r, 1.0, 3, cv2.LINE_AA)
        a = (1 - rt / 1.2) * 0.7
        frame[:] = np.clip(frame.astype(np.float32) + ((ring + blur_small(ring, 8) * 2) * 255 * a)[..., None],
                           0, 255).astype(np.uint8)


def word_card(frame, A, g, lt, T, invert=False, sub=None, ty=None, echoes=True):
    ty = ty if ty is not None else CY
    enter = smooth(lt / 0.3)
    leave = smooth((lt - (T - 0.25)) / 0.25)
    op = enter * (1 - leave)
    if invert:
        k = smooth(lt / 0.15) * (1 - smooth((lt - (T - 0.2)) / 0.2))
        bgimg = np.full((H, W, 3), 238, np.float32) - lights(lt, 0.5)
        frame[:] = (frame.astype(np.float32) * (1 - k) + bgimg * k).astype(np.uint8)
        col = (12, 12, 14)
    else:
        col = (255, 255, 255)
    gh = g.mask.shape[0] - 2 * 2 * 30
    drift = lt * 18
    for d, o in (((-1, 0.13), (1, 0.13)) if echoes else ()):
        g.draw(frame, CX, ty + d * (gh * 0.92 + drift), op * o, 1.0, glow=0, color=col, blur=6)
    g.draw(frame, CX, ty, op, 1.06 - 0.06 * enter, glow=0 if invert else 0.35, color=col,
           mblur=(1 - enter) * 60 + leave * 60)
    if sub is not None:
        sub.draw(frame, CX, ty + gh * 0.62 + 40, fade(lt, 0.35, T, 0.5, 0.4), glow=0.2, color=(200, 200, 200))


def scene_frame(A, fi):
    t = fi / FPS
    frame = np.zeros((H, W, 3), np.uint8)
    frame[:] = (2, 2, 4)
    name, a, b, kind, pay = next((s for s in SCENES if s[1] <= t < s[2]), SCENES[-1])
    lt, T = t - a, b - a
    ease = smooth(lt / T)

    if kind == "comet":
        comet_scene(frame, A, lt, T)

    elif kind == "title":
        frame[:] = np.clip(frame + lights(t, 0.9), 0, 255).astype(np.uint8)
        dust(frame, t, 0.6)
        op = 1 - smooth((lt - (T - 0.5)) / 0.5)
        ly = CY - 330 if V else CY - 200
        sc = (0.62 if V else 0.5) - (0.2 if V else 0.17) * smooth(lt / 0.9)
        y = (CY - 60 if V else CY - 40) + (ly - (CY - 60 if V else CY - 40)) * smooth(lt / 0.9)
        A["logo"].draw(frame, CX, y, op, sc, glow=0.5)
        A["intro_small"].draw(frame, CX, CY - 40 if V else CY - 10, fade(lt, 0.6, T, 0.5, 0.5), glow=0.2,
                              color=(205, 205, 205))
        A["intro_word"].draw(frame, CX, CY + 110 if V else CY + 110, fade(lt, 0.9, T, 0.5, 0.5),
                             1.05 - 0.05 * smooth((lt - 0.9) / 0.8), glow=0.45,
                             mblur=(1 - smooth((lt - 0.9) / 0.4)) * 50)
        A["release"].draw(frame, CX, CY + 250 if V else CY + 230, fade(lt, 1.5, T, 0.5, 0.5), glow=0.15,
                          color=(170, 170, 170))

    elif kind == "screen":
        frame[:] = np.clip(frame + silk(t, 0.7) + lights(t, 0.5), 0, 255).astype(np.uint8)
        op = smooth(lt / 0.25) * (1 - smooth((lt - (T - 0.2)) / 0.2))
        img = A["shot_" + name][0]
        dst = screen_quad(name, img, lt, T)
        draw_screen(frame, A["shot_" + name], dst, op, blur=(1 - smooth(lt / 0.25)) * 4)
        cap_y = min(dst[:, 1].max() + (110 if V else 70), H - (380 if V else 120))
        A["cap_" + name].draw(frame, CX, cap_y, fade(lt, 0.3, T, 0.4, 0.25), glow=0.2,
                              mblur=(1 - smooth((lt - 0.3) / 0.3)) * 30)

    elif kind == "word":
        frame[:] = np.clip(frame + lights(t, 0.8), 0, 255).astype(np.uint8)
        dust(frame, t, 0.5)
        word_card(frame, A, A["word_" + name], lt, T)

    elif kind == "invert":
        frame[:] = np.clip(frame + lights(t, 0.8), 0, 255).astype(np.uint8)
        word_card(frame, A, A["word_" + name], lt, T, invert=True)

    elif kind == "number":
        frame[:] = np.clip(frame + lights(t, 0.8), 0, 255).astype(np.uint8)
        dust(frame, t, 0.5)
        word_card(frame, A, A["num_" + name], lt, T, sub=A["sub_" + name], ty=CY - 60, echoes=False)

    elif kind == "line":
        frame[:] = np.clip(frame + lights(t, 0.35), 0, 255).astype(np.uint8)
        dust(frame, t, 0.7)
        op = fade(lt, 0.2, T, 0.6, 0.5)
        A["logo"].draw(frame, CX, CY - (230 if V else 170), op, 0.16 if V else 0.13, glow=0.6)
        A["line_" + name].draw(frame, CX, CY + 20, op, 1.04 - 0.04 * ease, glow=0.35)

    elif kind == "layers":
        frame[:] = np.clip(frame + lights(t, 0.6), 0, 255).astype(np.uint8)
        dust(frame, t, 0.4)
        op = fade(lt, 0, T, 0.4, 0.5)
        y0 = CY - 360 if V else 230
        A["layers_title"].draw(frame, CX, y0, fade(lt, 0.1, T, 0.5, 0.5), glow=0.3,
                               mblur=(1 - smooth((lt - 0.1) / 0.4)) * 40)
        base, dy = (CY - 120, 170) if V else (470, 150)
        for i, g in enumerate(A["layers"]):
            k = smooth((lt - 0.6 - i * 0.4) / 0.5)
            g.draw(frame, CX, base + i * dy + 30 * (1 - k), op * k, glow=0.5 if i == 0 else 0.3)
        A["dhs_note"].draw(frame, CX, base + 3 * dy - 20, op * smooth((lt - 2.0) / 0.5), glow=0.15,
                           color=(185, 185, 185))

    elif kind == "sentinel":
        frame[:] = np.clip(frame + silk(t, 0.45) + lights(t, 0.6), 0, 255).astype(np.uint8)
        op = fade(lt, 0, T, 0.4, 0.5)
        ty = CY - 430 if V else 200
        A["sn_title"].draw(frame, CX, ty, op, 1.05 - 0.05 * smooth(lt / 0.6), glow=0.45,
                           mblur=(1 - smooth(lt / 0.4)) * 50)
        A["sn_sub"].draw(frame, CX, ty + (120 if V else 110), fade(lt, 0.5, T, 0.5, 0.5), glow=0.2,
                         color=(210, 210, 210))
        if V:
            ys = [CY - 110, CY + 70, CY + 250]
            xs = [CX] * 3
        else:
            ys = [CY + 70] * 3
            xs = [CX - 600, CX, CX + 600]
        for i, g in enumerate(A["sn_chips"]):
            k = smooth((lt - 1.0 - i * 0.45) / 0.5)
            g.draw(frame, xs[i], ys[i] + 28 * (1 - k), op * k, glow=0.35)
        A["sn_soon"].draw(frame, CX, (CY + 430) if V else (CY + 300), fade(lt, 2.8, T, 0.5, 0.5), glow=0.25)

    elif kind == "end":
        frame[:] = np.clip(frame + lights(t, 0.9 * (1 - smooth((lt - (T - 1.0)) / 1.0))), 0, 255).astype(np.uint8)
        dust(frame, t, 0.5 * (1 - smooth((lt - (T - 1.0)) / 1.0)))
        out = 1 - smooth((lt - (T - 1.0)) / 1.0)
        k = smooth(lt / 1.0)
        ly = CY - 300 if V else CY - 220
        sc = (0.5 if V else 0.36) + 0.15 * (1 - k)
        A["logo"].draw(frame, CX, ly, k * out, sc, glow=0.4 + 0.8 * (1 - k))
        if lt > 1.0:
            shine(A["logo"], frame, CX, ly, sc, (lt - 1.0) / 1.4, 0.8 * out)
        A["end_word"].draw(frame, CX, CY + (40 if V else 20), smooth((lt - 0.6) / 0.6) * out, glow=0.45,
                           mblur=(1 - smooth((lt - 0.6) / 0.4)) * 50)
        A["end_tag"].draw(frame, CX, CY + (170 if V else 140), smooth((lt - 1.1) / 0.6) * out, glow=0.2)
        A["end_rel"].draw(frame, CX, CY + (240 if V else 200), smooth((lt - 1.5) / 0.6) * out, glow=0.12,
                          color=(165, 165, 165))
        A["end_url"].draw(frame, CX, CY + (330 if V else 275), smooth((lt - 1.9) / 0.6) * out, glow=0.25,
                          color=(220, 220, 220))

    # brand mark, bottom left (not on the white card, the title or the end card)
    if kind not in ("comet", "title", "end", "invert"):
        lg = A["logo"]
        lsc = 54 / A["logo_mask"].shape[0]
        lw = A["logo_mask"].shape[1] * lsc
        tw = A["brand"].mask.shape[1] - 2 * 16
        hy = H - (280 if V else 54)
        lg.draw(frame, 56 + lw / 2, hy - 2, 0.95, lsc, glow=0.12)
        A["brand"].draw(frame, 56 + lw + 4 + tw / 2, hy, 0.9, glow=0.12, color=(225, 225, 225))
    return frame


def shine(glyph, frame, cx, cy, scale, p, strength=0.9):
    m = scaled(glyph.mask, scale)
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    band = np.exp(-(((xx / w + yy / h) / 2 - (p * 1.6 - 0.3)) / 0.05) ** 2) * m * strength
    blend(frame, band, cx, cy, 1.0, add=True)


# ---------- sound ----------
def soundtrack(path):
    sr = 48000
    n = int(DUR * sr)
    t = np.arange(n) / sr
    rs = np.random.default_rng(5)

    def lp(x, fc):
        a = math.exp(-2 * math.pi * fc / sr)
        return lfilter([1 - a], [1, -a], x)

    def chord(freqs):
        s = np.zeros(n)
        for f, g in freqs:
            for det in (-0.7, 0.0, 0.7):
                for hm in range(1, 5):
                    s += g / hm ** 1.3 * np.sin(2 * math.pi * (f + det) * hm * t + hm * 1.7)
        return s

    chords = [chord([(55, .5), (110, .3), (164.81, .2), (220, .12), (261.63, .1)]),
              chord([(43.65, .5), (87.31, .3), (130.81, .2), (174.61, .12), (220, .1)]),
              chord([(65.41, .5), (130.81, .3), (196, .2), (261.63, .12), (329.63, .08)]),
              chord([(49, .5), (98, .3), (146.83, .2), (196, .12), (246.94, .1)])]
    seg = 8.0
    ph = (t / seg) % 4
    ws = []
    for k in range(4):
        d = np.minimum(np.abs(ph - (k + 0.5)), 4 - np.abs(ph - (k + 0.5)))
        ws.append(np.clip(1 - np.maximum(d - 0.4, 0) / 0.6, 0, 1))
    pad = sum(c * w for c, w in zip(chords, ws)) / (sum(ws) + 1e-6)
    pad = lp(lp(pad, 1100), 1100) * (0.7 + 0.3 * np.sin(2 * math.pi * 0.07 * t))
    pad *= np.clip(t / 3.0, 0, 1) * np.clip((DUR - t) / 2.5, 0, 1)
    out = 0.06 * pad
    # soft pulse at 100 bpm through the main part
    on = np.clip((t - 8.5) / 2, 0, 1) * np.clip((59 - t) / 1.0, 0, 1) + \
        np.clip((t - 62) / 1.0, 0, 1) * np.clip((67.5 - t) / 0.5, 0, 1)
    beat = (t % 0.6) / 0.6
    kick_f = 48 + 60 * np.exp(-beat * 0.6 * 40)
    out += 0.11 * on * np.sin(2 * math.pi * np.cumsum(kick_f) / sr) * np.exp(-beat * 0.6 * 9)
    hat = lp(rs.standard_normal(n), 8000) - lp(rs.standard_normal(n), 3000)
    out += 0.012 * on * hat * np.exp(-((t + 0.3) % 0.6) / 0.6 * 0.6 * 40)

    def boom(at, amp=1.0, dec=1.3):
        k = t >= at
        tt = t[k] - at
        f = 34 + 70 * np.exp(-tt * 6)
        s = np.sin(2 * math.pi * np.cumsum(f) / sr) * np.exp(-tt / dec * 2.2)
        nz = lp(rs.standard_normal(k.sum()), 300) * np.exp(-tt * 9) * 2.5
        out[k] += amp * 0.5 * (s + nz)

    def whoosh(at, length=0.6, amp=0.22):
        k = (t >= at - length) & (t < at + 0.2)
        tt = t[k] - (at - length)
        env = np.sin(np.clip(tt / (length + 0.2), 0, 1) * math.pi) ** 2
        nz = lp(rs.standard_normal(k.sum()), 2200) - lp(rs.standard_normal(k.sum()), 250)
        out[k] += amp * env * nz

    def chime(at, f0=880, amp=0.06):
        k = (t >= at) & (t < at + 3)
        tt = t[k] - at
        out[k] += amp * (np.sin(2 * math.pi * f0 * tt) + 0.5 * np.sin(2 * math.pi * f0 * 2.01 * tt)) * np.exp(-tt * 2.2)

    for x in (0.7, 1.0):
        whoosh(x, 0.5, 0.15)
    chime(2.7, 659.25)
    chime(2.75, 987.77, 0.04)
    boom(4.0, 1.0)
    for name, a, b, kind, pay in SCENES[2:]:
        if kind in ("word", "number", "invert"):
            boom(a, 0.55, 0.9)
        elif kind == "end":
            boom(a, 1.0, 1.6)
            chime(a + 1.0, 659.25)
        else:
            whoosh(a)
    k = (t > 65.5) & (t < 67.5)
    tt = t[k] - 65.5
    out[k] += 0.2 * (tt / 2) ** 2 * lp(rs.standard_normal(k.sum()), 1600)
    out = out / np.max(np.abs(out)) * 0.89
    st = np.stack([out, np.roll(out, 240)], 1)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((st * 32767).astype("<i2").tobytes())


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(FPS)]
FINAL = HERE / f"zainium-os-final2-{ORIENT}.mp4"


def render_scene(A, name, a, b):
    tmp, final = OUT / f"{name}.tmp.mp4", OUT / f"{name}.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", *ENC, str(tmp)], stdin=subprocess.PIPE)
    for fi in range(round(a * FPS), round(b * FPS)):
        p.stdin.write(scene_frame(A, fi).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    tmp.rename(final)


def finish():
    (OUT / "list.txt").write_text("".join(f"file '{OUT / (s[0] + '.mp4')}'\n" for s in SCENES))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import music
    music.render(OUT / "sound.wav", DUR)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(OUT / "list.txt"),
                    "-c", "copy", str(OUT / "video.mp4")], check=True)
    tmp = HERE / f"zainium-os-final2-{ORIENT}.tmp.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(OUT / "video.mp4"), "-i", str(OUT / "sound.wav"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.rename(FINAL)


if __name__ == "__main__":
    cmd = sys.argv[2]
    if cmd == "frames":
        A = assets()
        d = Path("/tmp/final2-check") / ORIENT
        d.mkdir(parents=True, exist_ok=True)
        for s in sys.argv[3:]:
            Image.fromarray(scene_frame(A, min(round(float(s) * FPS), NFRAMES - 1))).save(d / f"t{float(s):05.1f}.jpg",
                                                                                       quality=88)
    else:
        A = assets()
        OUT.mkdir(exist_ok=True)
        names = sys.argv[3:] if cmd == "scenes" else [s[0] for s in SCENES]
        for name, a, b, kind, pay in SCENES:
            if name in names:
                render_scene(A, name, a, b)
        finish()
