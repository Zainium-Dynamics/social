"""Short vertical reel: a real terminal session re-typed on screen, with captions.

The terminal text is copied exactly from a screenshot in screenshots/; only the
pacing is added. Sound is cut from the launch film's own soundtrack.

python3 tools/reel_terminal.py frames t1 t2 ...   check frames -> /tmp/reel-check/
python3 tools/reel_terminal.py render             -> videos/2026-12-31-root-cannot-change-base-vertical.mp4
Needs: python3, numpy, opencv-python, pillow, ffmpeg, the fonts in templates/fonts.
"""
import base64, io, math, re, subprocess, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]
FONTS = REPO / "templates/fonts"
OUT = REPO / "videos/2026-12-31-root-cannot-change-base-vertical.mp4"
FILM = REPO / "videos/2026-12-28-zainium-os-film-vertical.mp4"
MUSIC_FROM = 24.0  # where the lead enters in the film's soundtrack; a strong first second

W, H, FPS = 1080, 1920, 30
DUR = 18.0

MONO = ImageFont.truetype(str(FONTS / "AnonymousPro-Regular.ttf"), 34)
MONO_B = ImageFont.truetype(str(FONTS / "AnonymousPro-Bold.ttf"), 34)
CROSS = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
DISP = str(FONTS / "SpecialElite-Regular.ttf")

PROMPT_BIN = "user@zainium:/overlayer/syshub/bin$ "
PROMPT_HOME = "user@zainium:~$ "

# The session from screenshots/fs-verity-refuses.webp, in its real order.
# (start time, prompt, command, output delay, output lines). Output kinds: e = error, o = plain.
STEPS = [
    (0.25, PROMPT_BIN, "echo hack | elevate tee -a free", 1.75,
     [("e", "tee: ✖ free: protected path: core OS layers cannot be modified (even as root)"), ("o", "hack")]),
    (4.2, PROMPT_BIN, "elevate truncate -s 0 free", 1.6,
     [("e", "truncate: ✖ free: protected path: core OS layers cannot be modified (even as root)")]),
    (8.1, PROMPT_BIN, "elevate dd if=/dev/zero of=free bs=1 count=1 conv=notrunc", 2.7,
     [("e", "dd: ✖ free: protected path: core OS layers cannot be modified (even as root)")]),
    (11.7, PROMPT_BIN, "cd", 0.15, []),
    (12.1, PROMPT_HOME, "elevate dmesg | grep -i verity | tail -2", 1.9,
     [("o", "[    2.888614] quantra-ramfs: fs-verity: base and zaisys unchanged since the last check (25791 files)"),
      ("o", "[    2.888633] quantra-ramfs: fs-verity: userland not sealed (turn on with: elevate zex verity --union on)")]),
]
TYPE_CPS = 24.0

# (start, end, title, subtitle)
CAPTIONS = [
    (0.0, 4.0, "I'm root.", "Let's change one system file."),
    (4.0, 8.0, "Empty it?", None),
    (8.0, 12.0, "Overwrite one byte?", None),
    (12.0, 13.9, "So why not?", None),
    (13.9, 15.2, "The base is sealed.", "fs-verity checks 25,791 files at boot."),
]
END_AT = 15.2

COLS = 46
LINE_H = 44
PANEL = (48, 560, W - 48, 1440)
PAD = 30

SILVER, WHITE, GREY = (176, 178, 184), (255, 255, 255), (138, 138, 142)


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


# ---------- background ----------
_yy, _xx = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32)
_yy, _xx = _yy / (H // 4), _xx / (W // 4)


def silk(t):
    """Slow dark silk, the same surface as the launch film's background."""
    u = _xx * 3.2 + _yy * 1.4
    v = _yy * 2.6 - _xx * 0.8
    f = u + 0.9 * np.sin(v * 2.1 + t * 0.35) + 0.5 * np.sin(u * 1.3 - t * 0.22)
    lum = 14 + 26 * (0.5 + 0.5 * np.sin(f * 2.4)) + 54 * np.clip(np.cos(f * 2.4), 0, 1) ** 6
    lum *= 0.55 + 0.45 * np.clip(1.2 - _yy * 0.6, 0, 1)
    img = cv2.resize(cv2.GaussianBlur(lum, (0, 0), 1.2), (W, H), interpolation=cv2.INTER_CUBIC)
    return np.repeat(img[..., None], 3, -1)


# ---------- brand ----------
def logo():
    s = open(REPO / "templates/post-square.svg").read()
    i = s.index('<svg x="112" y="84"')
    mask_b64, rgb_b64 = re.findall(r'data:image/png;base64,([A-Za-z0-9+/=]+)', s[i:i + 400000])[:2]
    mask = np.asarray(Image.open(io.BytesIO(base64.b64decode(mask_b64))).convert("L"), np.float32) / 255
    rgb = np.asarray(Image.open(io.BytesIO(base64.b64decode(rgb_b64))).convert("RGB"), np.float32)
    ys, xs = np.where(mask > 0.05)
    box = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    return mask[box], rgb[box]


def paste(frame, mask, rgb, x, y, op):
    h, w = mask.shape
    a = (mask * op)[..., None]
    roi = frame[y:y + h, x:x + w]
    roi[:] = roi * (1 - a) + rgb * a


def text_layer(lines, size, fill=255):
    """White-on-black mask of centred lines in the display face."""
    font = ImageFont.truetype(DISP, size)
    asc, desc = font.getmetrics()
    widths = [font.getlength(l) for l in lines]
    lh = int(size * 1.18)
    img = Image.new("L", (int(max(widths)) + 8, lh * (len(lines) - 1) + asc + desc + 8))
    d = ImageDraw.Draw(img)
    for k, (l, lw) in enumerate(zip(lines, widths)):
        d.text(((img.width - lw) / 2, 4 + k * lh), l, font=font, fill=fill)
    return np.asarray(img, np.float32) / 255


def put_mask(frame, m, cx, y, op, color=WHITE):
    h, w = m.shape
    x = int(cx - w / 2)
    x0, x1 = max(x, 0), min(x + w, W)
    a = (m[:, x0 - x:x1 - x] * op)[..., None]
    roi = frame[y:y + h, x0:x1]
    roi[:] = roi * (1 - a) + np.array(color, np.float32) * a


def wrap_title(text, size, max_w):
    font = ImageFont.truetype(DISP, size)
    words, lines, cur = text.split(), [], ""
    for wd in words:
        nxt = (cur + " " + wd).strip()
        if font.getlength(nxt) <= max_w or not cur:
            cur = nxt
        else:
            lines.append(cur)
            cur = wd
    return lines + [cur]


# ---------- terminal ----------
def session_at(t):
    """Terminal lines visible at time t: list of (kind, text). Kinds: p prompt+cmd, e error, o output."""
    lines, typing = [], False
    for k, (st, prompt, cmd, delay, out) in enumerate(STEPS):
        if t < st:
            break
        n = min(len(cmd), int((t - st) * TYPE_CPS))
        lines.append(("p", prompt + cmd[:n]))
        typing = n < len(cmd)
        if t >= st + delay:
            lines.extend(out)
            nxt = STEPS[k + 1][0] if k + 1 < len(STEPS) else END_AT
            if t < nxt:
                lines.append(("p", prompt if k + 1 == len(STEPS) else STEPS[k + 1][1]))
    if not lines:
        lines = [("p", PROMPT_BIN)]
    return lines, typing


def wrap_cols(text):
    """Wrap at spaces like a narrow terminal would show it; split only words longer than a row."""
    rows = []
    while len(text) > COLS:
        cut = text.rfind(" ", 0, COLS + 1)
        cut = cut if cut > 0 else COLS
        rows.append(text[:cut])
        text = text[cut:].lstrip(" ")
    return rows + [text]


_cache = {}


def terminal_image(lines, cursor_on):
    key = (tuple(lines), cursor_on)
    if key in _cache:
        return _cache[key]
    pw, ph = PANEL[2] - PANEL[0], PANEL[3] - PANEL[1]
    img = Image.new("RGB", (pw, ph), (24, 24, 26))
    a = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(a).rounded_rectangle((0, 0, pw - 1, ph - 1), 26, fill=255)
    d = ImageDraw.Draw(img)
    # title bar, like the COSMIC terminal
    d.rectangle((0, 0, pw, 64), fill=(32, 32, 35))
    d.text((pw / 2, 33), "Terminal", font=MONO_B, fill=(200, 200, 204), anchor="mm")
    rows = []
    for kind, text in lines:
        for seg in wrap_cols(text):
            rows.append((kind, seg))
    fit = (ph - 64 - 2 * PAD) // LINE_H
    rows = rows[-fit:]
    cw = MONO.getlength("M")
    for r, (kind, seg) in enumerate(rows):
        y = 64 + PAD + r * LINE_H
        x = PAD
        for ch in seg:
            if ch == "✖":
                d.text((x + cw / 2, y + 19), ch, font=CROSS, fill=WHITE, anchor="mm")
            else:
                font, col = (MONO, SILVER) if kind == "p" else (MONO_B, WHITE) if kind == "e" else (MONO, GREY)
                d.text((x, y), ch, font=font, fill=col)
            x += cw
    if cursor_on and rows:
        r = len(rows) - 1
        x = PAD + len(rows[-1][1]) * cw
        d.rectangle((x + 2, 64 + PAD + r * LINE_H + 4, x + cw - 2, 64 + PAD + r * LINE_H + 38), fill=(220, 220, 224))
    res = (np.asarray(img, np.float32), np.asarray(a, np.float32) / 255)
    _cache[key] = res
    return res


# ---------- frames ----------
LOGO = logo()
_lh, _lw = LOGO[0].shape
_ls = 64 / _lh
LOGO_S = (cv2.resize(LOGO[0], (int(_lw * _ls), 64), interpolation=cv2.INTER_AREA),
          cv2.resize(LOGO[1], (int(_lw * _ls), 64), interpolation=cv2.INTER_AREA))
BRAND = text_layer(["Zainium Dynamics"], 38)
CAPS = []
for a, b, title, sub in CAPTIONS:
    tl = text_layer(wrap_title(title, 92, W - 140), 92)
    sl = text_layer(wrap_title(sub, 46, W - 160), 46) if sub else None
    CAPS.append((a, b, tl, sl))
END_TITLE = text_layer(["Zainium OS"], 128)
END_SUB = text_layer(["Sealed Linux.", "Even root can't change the base."], 52)
END_URL = text_layer(["zainiumdynamics.tech"], 44)


def frame_at(fi):
    t = fi / FPS
    frame = silk(t)
    end_k = smooth((t - END_AT) / 0.4)
    # terminal
    lines, typing = session_at(min(t, END_AT))
    cursor = typing or (int(t * 2) % 2 == 0)
    img, a = terminal_image(lines, cursor)
    op = 1 - end_k
    if op > 0:
        x0, y0 = PANEL[0], PANEL[1] + int(end_k * 60)
        aa = (a * op)[..., None]
        roi = frame[y0:y0 + img.shape[0], x0:x0 + img.shape[1]]
        roi[:] = roi * (1 - aa) + img * aa
    # captions: hard cut in on the beat, quick fade out
    for a0, b0, tl, sl in CAPS:
        if a0 <= t < b0:
            k = smooth((t - a0) / 0.12) if a0 > 0 else 1.0
            k *= 1 - smooth((t - (b0 - 0.15)) / 0.15)
            put_mask(frame, tl, W / 2, 230, k)
            if sl is not None:
                put_mask(frame, sl, W / 2, 230 + tl.shape[0] + 14, k, (210, 210, 214))
    # end card
    if end_k > 0:
        rise = int((1 - end_k) * 40)
        put_mask(frame, END_TITLE, W / 2, 700 + rise, end_k)
        put_mask(frame, END_SUB, W / 2, 700 + END_TITLE.shape[0] + 40 + rise, end_k, (215, 215, 220))
        put_mask(frame, END_URL, W / 2, 1180 + rise, smooth((t - END_AT - 0.5) / 0.4), SILVER)
    # brand mark, bottom left above the app's caption area
    paste(frame, *LOGO_S, 60, 1500, 0.95)
    put_mask(frame, BRAND, 60 + LOGO_S[0].shape[1] + 18 + BRAND.shape[1] / 2, 1500 + 32 - BRAND.shape[0] // 2, 0.9)
    return np.clip(frame, 0, 255).astype(np.uint8)


def render():
    tmp = OUT.with_name(OUT.stem + ".tmp.mp4")
    silent = OUT.with_name(OUT.stem + ".video.mp4")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                          "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    for fi in range(round(DUR * FPS)):
        p.stdin.write(frame_at(fi).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-ss", str(MUSIC_FROM), "-t", str(DUR),
                    "-i", str(FILM), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-af", f"afade=t=in:d=0.03,afade=t=out:st={DUR - 2.2}:d=2.2", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(tmp)], check=True)
    silent.unlink()
    tmp.rename(OUT)


if __name__ == "__main__":
    if sys.argv[1] == "frames":
        d = Path("/tmp/reel-check")
        d.mkdir(exist_ok=True)
        for s in sys.argv[2:]:
            Image.fromarray(frame_at(round(float(s) * FPS))).save(d / f"t{float(s):05.2f}.jpg", quality=88)
    else:
        render()
