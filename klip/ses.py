import math
import os
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurgu as kg
from efekt import kesmeler

HZ = 48000
N = int(HZ * kg.KARE / kg.FPS)
rng = np.random.default_rng(5)


def suz(x, alt, ust):
    f = np.fft.rfftfreq(len(x), 1 / HZ)
    k = 1 / (1 + (alt / np.maximum(f, 1)) ** 6) / (1 + (f / ust) ** 6)
    return np.fft.irfft(np.fft.rfft(x) * k, len(x))


def koy(c, s, an, guc, pan=0.0):
    a = int(an * HZ)
    b0, b1 = max(0, a), min(N, a + len(s))
    if b1 <= b0:
        return
    s = s[b0 - a:b1 - a] * guc
    c[0, b0:b1] += s * math.cos((pan + 1) * math.pi / 4) * 1.414
    c[1, b0:b1] += s * math.sin((pan + 1) * math.pi / 4) * 1.414


def savrulma(sure):
    n = int(sure * HZ)
    t = np.linspace(0, 1, n)
    g = rng.normal(0, 1, n)
    zarf = np.where(t < 0.55, (t / 0.55) ** 2.6, ((1 - t) / 0.45) ** 1.7)
    a, b = suz(g, 180, 900), suz(g, 900, 5200)
    m = np.exp(-((t - 0.55) / 0.22) ** 2)
    s = (a * (1 - m) * 1.6 + b * m) * zarf
    return s / np.abs(s).max()


def vurma():
    n = int(1.1 * HZ)
    t = np.arange(n) / HZ
    f = 36 + 74 * np.exp(-t * 17)
    s = np.sin(2 * math.pi * np.cumsum(f) / HZ) * np.exp(-t * 4.6)
    s += 0.42 * suz(rng.normal(0, 1, n), 60, 1500) * np.exp(-t * 17)
    s += 0.16 * suz(rng.normal(0, 1, n), 2500, 9000) * np.exp(-t * 30)
    return s / np.abs(s).max()


def yukselme(sure):
    n = int(sure * HZ)
    t = np.linspace(0, 1, n)
    f = 170 * 2 ** (t * 2.3)
    s = 0.30 * np.sin(2 * math.pi * np.cumsum(f) / HZ) + 0.8 * suz(rng.normal(0, 1, n), 1400, 9000) * (0.3 + 0.7 * t)
    s *= t ** 2.4 * np.clip((1 - t) / 0.02, 0, 1)
    return s / np.abs(s).max()


def uret():
    c = np.zeros((2, N))
    sn = lambda b: kg.vurus_kare(b) / kg.FPS
    for k0, tur, yon in kesmeler():
        if k0 and tur not in ("flas", "duz"):
            s = savrulma(0.42)
            koy(c, s, k0 / kg.FPS - 0.42 * 0.55, 0.30, 0.55 * yon * (-1 if rng.random() < 0.3 else 1))
    for b, g in kg.DARBE.items():
        koy(c, vurma(), sn(b), 0.62 * min(1.0, g))
    for b in (16, 32, 48, 64):
        s = yukselme(sn(b) - sn(b - 2))
        koy(c, s, sn(b - 2), 0.26)
    c /= max(1.0, np.abs(c).max() / 0.89)
    c[:, -int(0.25 * HZ):] *= np.linspace(1, 0, int(0.25 * HZ))
    return c


with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(HZ)
    w.writeframes((uret().T * 32767).astype("<i2").tobytes())
