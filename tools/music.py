"""Soundtrack for the Zainium OS film: 120 bpm, A minor, Am-F-C-G.

Sections (seconds): intro 0-8, main 8-90 (lead from 24), hit 90-92, breakdown 92-104, final 104-110, tail to the end.
"""
import math
import wave
import numpy as np
from scipy.signal import butter, lfilter, sosfilt, fftconvolve

SR = 44100
BPM = 120
BEAT = 60 / BPM
STEP = BEAT / 4          # one 16th note
BAR = BEAT * 4
rng = np.random.default_rng(21)


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def lp(x, fc, order=2):
    return sosfilt(butter(order, fc, "low", fs=SR, output="sos"), x)


def hp(x, fc, order=2):
    return sosfilt(butter(order, fc, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)


def saw(f, t, ph=0.0):
    return 2 * ((t * f + ph) % 1.0) - 1


CHORDS = [  # Am, F, C, G : bass root, arp voicing, pad voicing
    (45, [57, 60, 64, 69, 72, 76], [57, 60, 64, 71]),
    (41, [57, 60, 65, 69, 72, 77], [53, 57, 60, 67]),
    (48, [55, 60, 64, 67, 72, 76], [55, 60, 64, 71]),
    (43, [55, 59, 62, 67, 71, 74], [55, 59, 62, 69]),
]
ARP = [0, 1, 2, 3, 4, 5, 4, 3, 1, 2, 3, 4, 5, 4, 3, 2]
HOOK = [  # (16th step in a 4-bar loop, length in 16ths, midi)
    (0, 2, 76), (2, 1, 76), (3, 1, 74), (4, 2, 72), (6, 2, 74), (8, 4, 76), (12, 2, 79), (14, 2, 76),
    (16, 2, 77), (18, 2, 76), (20, 2, 74), (22, 2, 72), (24, 6, 69), (30, 2, 72),
    (32, 2, 79), (34, 1, 79), (35, 1, 77), (36, 2, 76), (38, 2, 74), (40, 4, 76), (44, 2, 72), (46, 2, 74),
    (48, 2, 74), (50, 2, 71), (52, 2, 74), (54, 2, 79), (56, 8, 76),
]


def on(t, spans):
    return any(a <= t < b for a, b in spans)


def render(path, dur):
    n = int(dur * SR)
    L = {k: np.zeros(n) for k in ("kick", "clap", "hat", "bass", "pad", "arp", "lead", "fx")}

    def put(name, start, buf):
        i = int(start * SR)
        if i >= n:
            return
        j = min(n, i + len(buf))
        L[name][i:j] += buf[: j - i]

    DRUMS = [(8, 90), (104, 110)]
    BASS = [(8, 92), (104, 110)]
    LEAD = [(24, 56), (58, 90), (96, 104), (104, 110)]

    # ---- drums ----
    tk = np.arange(int(0.45 * SR)) / SR
    kick = np.sin(2 * math.pi * np.cumsum(45 + 115 * np.exp(-tk * 32)) / SR) * np.exp(-tk * 6.5)
    kick += lp(rng.standard_normal(len(tk)), 3000) * np.exp(-tk * 250) * 0.4
    tc = np.arange(int(0.3 * SR)) / SR
    clap_n = bp(rng.standard_normal(len(tc)), 900, 3200)
    clap = np.zeros(len(tc))
    for off in (0.0, 0.011, 0.022):
        k = tc >= off
        clap[k] += clap_n[k] * np.exp(-(tc[k] - off) * (60 if off < 0.02 else 14))
    th = np.arange(int(0.2 * SR)) / SR
    hat_n = hp(rng.standard_normal(len(th)), 7000)
    chat = hat_n * np.exp(-th * 90)
    ohat = hat_n * np.exp(-th * 16)
    nbars = int(dur / BAR) + 1
    for bar in range(nbars):
        t0 = bar * BAR
        for beat in range(4):
            tb = t0 + beat * BEAT
            if on(tb, DRUMS):
                put("kick", tb, kick)
                if beat in (1, 3):
                    put("clap", tb, clap)
                put("hat", tb + BEAT / 2, ohat * 0.8)
            for s16 in range(4):
                ts = tb + s16 * STEP
                if on(ts, DRUMS) or 100 <= ts < 104:
                    put("hat", ts, chat * (0.5 if s16 % 2 else 0.3))
    # snare roll into the final drop
    t = 100.0
    while t < 104:
        step = STEP if t < 102 else STEP / 2
        put("clap", t, clap * (0.25 + 0.75 * (t - 100) / 4))
        t += step

    # sidechain envelope from the kick pattern
    sc = np.ones(n)
    for bar in range(nbars):
        for beat in range(4):
            tb = bar * BAR + beat * BEAT
            if on(tb, DRUMS):
                i = int(tb * SR)
                m = min(n - i, int(0.35 * SR))
                if m > 0:
                    tt = np.arange(m) / SR
                    sc[i:i + m] = np.minimum(sc[i:i + m], 1 - 0.6 * np.exp(-tt / 0.11))

    # ---- harmony ----
    for bar in range(nbars):
        t0 = bar * BAR
        if t0 >= dur:
            break
        root, arp, padv = CHORDS[bar % 4]
        # pad: detuned saws, soft attack, overlaps into the next bar
        tp = np.arange(int((BAR + 0.6) * SR)) / SR
        env = np.clip(tp / 0.35, 0, 1) * np.clip((BAR + 0.6 - tp) / 0.6, 0, 1)
        pad = np.zeros(len(tp))
        for m in padv:
            for d in (-0.12, -0.05, 0.0, 0.06, 0.13):
                pad += saw(hz(m + d), tp, rng.random())
        put("pad", t0, lp(pad, 2400) * env / 18)
        # bass: eighth notes, octave bounce
        if on(t0, BASS):
            for e in range(8):
                te = np.arange(int(BEAT / 2 * SR)) / SR
                m = root + (12 if e in (2, 5, 7) else 0)
                b = 0.8 * saw(hz(m), te) + 0.45 * np.sin(2 * math.pi * hz(m - 12) * te)
                b = lp(b, 900) * np.exp(-te * 4) * np.clip((BEAT / 2 - te) / 0.02, 0, 1)
                put("bass", t0 + e * BEAT / 2, b)
        # arp: 16th plucks, filter opens through the intro
        open_ = min(1.0, 0.25 + t0 / 8 * 0.75)
        for s16 in range(16):
            ts = t0 + s16 * STEP
            m = arp[ARP[s16]]
            tn = np.arange(int(0.32 * SR)) / SR
            raw = saw(hz(m), tn) * 0.7 + np.sign(np.sin(2 * math.pi * hz(m) * tn)) * 0.3
            bright, dark = lp(raw, 6000), lp(raw, 1100)
            note = (dark + (bright - dark) * np.exp(-tn / 0.06) * open_) * np.exp(-tn / 0.1)
            put("arp", ts, note * (0.8 if s16 % 4 == 0 else 0.6))

    # ---- lead hook ----
    loop = 64 * STEP
    t = 0.0
    while t < dur:
        for st, ln, m in HOOK:
            ts = t + st * STEP
            if not on(ts, LEAD):
                continue
            soft = 92 <= ts < 104
            d = ln * STEP
            tn = np.arange(int((d + 0.12) * SR)) / SR
            vib = 0.12 * np.clip((tn - 0.12) / 0.2, 0, 1) * np.sin(2 * math.pi * 5.5 * tn)
            f = hz(m + vib)
            ph = np.cumsum(f) / SR
            v = (2 * (ph % 1) - 1) * 0.5 + (2 * ((ph * 1.003) % 1) - 1) * 0.5
            v = 0.7 * v + 0.3 * np.sign(np.sin(2 * math.pi * ph))
            env = np.clip(tn / 0.006, 0, 1) * (0.75 + 0.25 * np.exp(-tn / 0.08)) * np.clip((d + 0.12 - tn) / 0.12, 0, 1)
            put("lead", ts, lp(v, 2200 if soft else 5500) * env * (0.55 if soft else 1.0))
        t += loop

    # ---- effects ----
    def riser(a, b, amp):
        m = int((b - a) * SR)
        x = rng.standard_normal(m)
        out = np.zeros(m)
        chunk = 2205
        for c in range(0, m, chunk):
            frac = c / m
            out[c:c + chunk] = bp(x[c:c + chunk], 300 + 5000 * frac ** 2, 600 + 9000 * frac ** 2)
        tt = np.arange(m) / m
        put("fx", a, out * tt ** 2 * amp)

    def impact(at, amp=1.0):
        tt = np.arange(int(2.5 * SR)) / SR
        boom = np.sin(2 * math.pi * np.cumsum(38 + 60 * np.exp(-tt * 5)) / SR) * np.exp(-tt * 1.6)
        wash = lp(rng.standard_normal(len(tt)), 2500) * np.exp(-tt * 2.2) * 0.35
        put("fx", at, (boom + wash) * amp)

    def chime(at, m, amp=0.25):
        tt = np.arange(int(3 * SR)) / SR
        f = hz(m)
        put("fx", at, (np.sin(2 * math.pi * f * tt) + 0.4 * np.sin(2 * math.pi * f * 2.76 * tt) * np.exp(-tt * 3))
            * np.exp(-tt * 1.4) * amp)

    riser(5.0, 8.0, 0.5)
    riser(100.0, 104.0, 0.55)
    impact(8.0)
    impact(90.0, 1.1)
    impact(104.0, 1.0)
    impact(4.0, 0.6)
    chime(2.7, 76)
    chime(2.72, 83, 0.12)
    chime(107.0, 81, 0.2)

    # ---- mix ----
    drums_mix = 0.5 * L["kick"] + 0.5 * L["clap"] + 0.16 * L["hat"]
    music = 0.3 * L["bass"] * sc + 0.3 * L["pad"] * (0.55 + 0.45 * sc) + 0.42 * L["arp"] * sc + 0.55 * L["lead"]
    # breakdown: pad up, everything softer
    tt = np.arange(n) / SR
    bd = ((tt >= 92) & (tt < 104)).astype(float)
    music *= 1 + 0.25 * bd
    ir_len = int(1.9 * SR)
    ti = np.arange(ir_len) / SR
    wet_src = 0.2 * L["pad"] + 0.25 * L["arp"] + 0.3 * L["lead"] + 0.15 * L["clap"] + 0.2 * L["fx"]
    chans = []
    for c in range(2):
        ir = lp(rng.standard_normal(ir_len), 5000) * np.exp(-ti / 0.5)
        ir /= np.sqrt(np.sum(ir ** 2))
        wet = fftconvolve(wet_src, ir)[:n] * 0.35
        x = drums_mix + music + 0.5 * L["fx"] + wet
        x *= np.clip((dur - tt) / 3.0, 0, 1)
        chans.append(x)
    st = np.stack(chans, 1)
    st = hp(st.T, 28).T
    st = np.tanh(st * 1.3 / np.max(np.abs(st)) * 1.6) / np.tanh(1.6 * 1.3)
    st = st / np.max(np.abs(st)) * 0.89
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((st * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    import sys
    render(sys.argv[1], float(sys.argv[2]))
