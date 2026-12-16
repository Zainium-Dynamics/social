import base64, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "fonts")
LOGO  = os.path.join(HERE, "assets", "logo.svg")
OUTDIR = HERE

def b64(name):
    with open(os.path.join(FONTS, name), "rb") as f:
        return base64.b64encode(f.read()).decode()

se  = b64("SpecialElite-Regular.ttf")
apr = b64("AnonymousPro-Regular.ttf")
apb = b64("AnonymousPro-Bold.ttf")

# inline logo+name lockup as nested <svg> (self-contained)
_logo = open(LOGO, encoding="utf-8").read()
_vb = re.search(r'viewBox="([^"]+)"', _logo).group(1)
_inner = re.sub(r'^.*?<svg[^>]*>', '', _logo, count=1, flags=re.S)
_inner = re.sub(r'</svg>\s*$', '', _inner, count=1, flags=re.S)

def tspans(lines, x, y0, dy):
    return "".join(f'<tspan x="{x}" y="{y0 + i*dy}">{t}</tspan>' for i, t in enumerate(lines))

def brackets(fx, fy, fw, fh, inset=14, arm=24):
    c = [(fx+inset, fy+inset, arm, arm), (fx+fw-inset, fy+inset, -arm, arm),
         (fx+inset, fy+fh-inset, arm, -arm), (fx+fw-inset, fy+fh-inset, -arm, -arm)]
    return " ".join(f"M{x} {y} h{hx} M{x} {y} v{vy}" for (x, y, hx, vy) in c)

def arrow(x, y):  # hand-drawn swoosh accent (cusdeb-style), in black
    return (f'<g transform="translate({x},{y})" fill="none" stroke="#0d0d0d" '
            f'stroke-width="5" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="M0 20 C 72 -14 152 46 250 10"/>'
            f'<path d="M222 -6 L 252 10 L 220 26"/></g>')

ADV = 0.5459  # Anonymous Pro: mono advance / em (exact, for black highlight boxes)

def chip(label, x, y, fs=20, ls=4, padx=16, h=36):  # black category tag, paper text
    tw = len(label)*ADV*fs + max(0, len(label)-1)*ls
    return (f'<rect x="{x}" y="{y}" width="{tw+2*padx:.0f}" height="{h}" fill="#0d0d0d"/>'
            f'<text class="mono" x="{x+padx:.0f}" y="{y+h*0.68:.0f}" font-size="{fs}" '
            f'letter-spacing="{ls}" style="fill:#e8e8e8">{label}</text>')

def mark(line, word, x, y, fs):  # black knockout highlight on a key term (mono -> exact)
    adv = ADV*fs; i = line.index(word); xw = x + len(line[:i])*adv; w = len(word)*adv
    rect = f'<rect x="{xw-7:.1f}" y="{y-fs*0.76:.1f}" width="{w+14:.1f}" height="{fs*1.02:.1f}" fill="#0d0d0d"/>'
    tsp = f'<tspan x="{x}" y="{y}">{line[:i]}<tspan fill="#e8e8e8">{word}</tspan>{line[i+len(word):]}</tspan>'
    return rect, tsp

HEAD_SHOT = ["Secure by", "construction."]
SUB_SHOT  = "Immutable base. Signed packages."
HEAD_TEXT = ["Trust,", "compiled from", "source."]
BODY_TEXT = ["Immutable base. Signed packages.",
             "Reproducible builds.",
             "No surprises in production."]

def build(name, w, h, mode):
    L, R = 116, w-116
    foot_y = h-134
    logo = (f'<svg x="112" y="84" width="88" height="88" viewBox="{_vb}" '
            f'preserveAspectRatio="xMidYMid meet" overflow="visible">{_inner}</svg>'
            f'<text class="disp" x="214" y="128" font-size="37" fill="#0d0d0d">Zainium Dynamics</text>'
            f'<text class="mono" x="214" y="156" font-size="18" letter-spacing="3" fill="#0d0d0d">Zainium OS</text>')

    head = f'''  <text class="disp" x="{L}" font-size="72" letter-spacing="0.5">{tspans(HEAD_SHOT, L, 300, 80)}</text>
  <rect x="{L}" y="410" width="150" height="8" fill="#0d0d0d"/>
  <text class="mono muted" x="{L}" y="470" font-size="26">{SUB_SHOT}</text>'''

    if mode == "shot":
        fy = 506
        fh = foot_y - 40 - fy
        fc_x, fc_y = L + (R-L)//2, fy + fh//2 + 8
        middle = f'''  <!-- SLOT: category -->
  {chip("SECURITY", L, 208)}
{head}
  <rect x="{L}" y="{fy}" width="{R-L}" height="{fh}" fill="#c6c6c6" stroke="#0d0d0d" stroke-width="2"/>
  <!-- SLOT: screenshot (set xlink:href to a file from ../screenshots/) -->
  <clipPath id="shot"><rect x="{L}" y="{fy}" width="{R-L}" height="{fh}"/></clipPath>
  <image x="{L}" y="{fy}" width="{R-L}" height="{fh}" clip-path="url(#shot)" preserveAspectRatio="xMidYMid slice" xlink:href=""/>
  <path d="{brackets(L, fy, R-L, fh)}" fill="none" stroke="#0d0d0d" stroke-width="3"/>
  <text class="mono muted" x="{fc_x}" y="{fc_y}" font-size="26" text-anchor="middle" letter-spacing="3">SCREENSHOT / TERMINAL</text>'''
    elif mode == "text":
        hf = {1080: 88, 1350: 96, 1920: 108}[h]
        hy0 = 330
        hlines = tspans(HEAD_TEXT, L, hy0, int(hf*1.16))
        acc_y = hy0 + (len(HEAD_TEXT)-1)*int(hf*1.16) + 34
        by0 = acc_y + 72
        r3, l3 = mark("No surprises in production.", "production.", L, by0+100, 31)
        body = (
          f'<tspan x="{L}" y="{by0}">Immutable base. <tspan font-weight="700">signed</tspan> packages.</tspan>'
          f'<tspan x="{L}" y="{by0+50}"><tspan font-weight="700">Reproducible</tspan> builds.</tspan>'
          + l3)
        middle = f'''  <!-- SLOT: category -->
  {chip("RELEASE", L, 208)}
  <text class="disp" x="{L}" font-size="{hf}" letter-spacing="0.5">{hlines}</text>
  <rect x="{L}" y="{acc_y}" width="170" height="9" fill="#0d0d0d"/>
  <!-- SLOT: body (bold + black highlight = key terms) -->
  {r3}
  <text class="mono" x="{L}" font-size="31">{body}</text>
  {arrow(L, by0+150)}'''

    else:  # detail — carousel content slide
        ty = 300
        title = tspans(["The road to", "release."], L, ty, 62)
        acc_y = ty + 62 + 18
        by = acc_y + 64
        fs, g = 28, 44
        rk, lk = mark("Verified at boot. No surprises.", "Verified at boot.", L, by+4*g, fs)
        body = (
          f'<tspan x="{L}" y="{by}">Every package is built from source</tspan>'
          f'<tspan x="{L}" y="{by+g}">on a sealed, immutable base.</tspan>'
          f'<tspan x="{L}" y="{by+2*g}"><tspan font-weight="700">Signed.</tspan> <tspan font-weight="700">Reproducible.</tspan> Built</tspan>'
          f'<tspan x="{L}" y="{by+3*g}">once, run anywhere on Zainium.</tspan>'
          + lk)
        middle = f'''  <!-- SLOT: category -->
  {chip("DETAILS", L, 208)}
  <text class="disp" x="{L}" font-size="52" letter-spacing="0.5">{title}</text>
  <rect x="{L}" y="{acc_y}" width="150" height="9" fill="#0d0d0d"/>
  <!-- SLOT: body (bold + black highlight = key terms) -->
  {rk}
  <text class="mono" x="{L}" font-size="{fs}">{body}</text>
  {arrow(L, by+4*g+42)}'''

    svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <!-- Zainium Dynamics post template {w}x{h} ({mode}). Fonts + logo embedded (self-contained). -->
  <defs><style>
    @font-face {{ font-family:'Special Elite'; font-weight:400; src:url(data:font/ttf;base64,{se}) format('truetype'); }}
    @font-face {{ font-family:'Anonymous Pro'; font-weight:400; src:url(data:font/ttf;base64,{apr}) format('truetype'); }}
    @font-face {{ font-family:'Anonymous Pro'; font-weight:700; src:url(data:font/ttf;base64,{apb}) format('truetype'); }}
    .disp {{ font-family:'Special Elite','Courier New',monospace; fill:#0d0d0d; }}
    .mono {{ font-family:'Anonymous Pro','Courier New',monospace; fill:#0d0d0d; }}
    .muted {{ fill:#2b2b2b; }}
  </style></defs>

  <rect width="{w}" height="{h}" fill="#cfcfcf"/>
  <rect x="74" y="74" width="{w-120}" height="{h-120}" fill="#0d0d0d"/>
  <rect x="60" y="60" width="{w-120}" height="{h-120}" fill="#e8e8e8" stroke="#0d0d0d" stroke-width="2"/>

  {logo}
  <!-- SLOT: date -->
  <text class="mono muted" x="{R}" y="150" font-size="22" text-anchor="end">2026.12.16</text>
  <line x1="{L}" y1="196" x2="{R}" y2="196" stroke="#0d0d0d" stroke-width="1.5"/>

{middle}

  <rect x="60" y="{foot_y}" width="{w-120}" height="74" fill="#0d0d0d"/>
  <text class="disp" x="{L}" y="{h-88}" font-size="27" style="fill:#ededed">Systems software you can trust.</text>
  <text class="mono" x="{R}" y="{h-88}" font-size="22" style="fill:#bdbdbd" text-anchor="end">zainiumdynamics.tech</text>
</svg>
'''
    fn = f"post-{name}{ {'shot':'', 'text':'-text', 'detail':'-detail'}[mode] }.svg"
    path = os.path.join(OUTDIR, fn)
    open(path, "w", encoding="utf-8").write(svg)
    return fn, os.path.getsize(path)

SIZES = [("square", 1080, 1080), ("portrait", 1080, 1350), ("story", 1080, 1920)]
# remove the old single template
old = os.path.join(OUTDIR, "post-template-1080.svg")
if os.path.exists(old): os.remove(old)
for name, w, h in SIZES:
    for mode in ("shot", "text", "detail"):
        fn, sz = build(name, w, h, mode)
        print(f"  {fn:28} {w}x{h:<5} {sz} bytes")
