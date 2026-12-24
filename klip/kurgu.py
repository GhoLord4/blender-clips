import math
import re

import numpy as np

FPS = 60
BPM = 148.0
VURUS = 74
KARE = round(VURUS * 60 / BPM * FPS)
YOL_BOY = 140.0
YOL_EN = 8.5
FLAS = {6: 0.9, 16: 1.0, 32: 1.0, 48: 1.0, 64: 1.0}
DARBE = {16: 1.0, 32: 0.8, 33: 0.5, 38: 1.2, 48: 1.0, 64: 1.0, 66: 0.8}
VURUCU = [16, 48]


def vurus_kare(b):
    return b * 60.0 / BPM * FPS


def yumusak(x):
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (x * 6 - 15) + 10)


def cikis(x, g=3):
    return 1 - (1 - np.clip(x, 0, 1)) ** g


def oturma(x, pay=0.62):
    x = np.clip(np.asarray(x, float), 0, 1)
    return pay * (1 - np.exp(-7 * x)) / (1 - math.exp(-7)) + (1 - pay) * x


def rampa(x, guc=0.8):
    x = np.clip(np.asarray(x, float), 0, 1)
    return x + guc * np.sin(2 * math.pi * x) / (2 * math.pi)


def karis(a, b, x):
    a, b = np.asarray(a, float), np.asarray(b, float)
    x = np.asarray(x, float)
    return a + (b - a) * (x[..., None] if a.ndim else x)


def gauss(v, sigma):
    if sigma <= 0:
        return v
    n = int(sigma * 4) + 1
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(v, n, mode="edge"), k, mode="valid")


def plan(ad, b0, b1, arac, kam, kesme=("savur", 1), gun=55, yuk=38, sarsinti=1.0, f=2.8):
    return dict(ad=ad, b0=b0, b1=b1, arac=arac, kam=kam, kesme=kesme, gun=gun, yuk=yuk, sarsinti=sarsinti, f=f)


def planlar(A):
    F, W, H, on, ar, r = A.boy / 2, A.en / 2, A.yuk, A.on, A.arka, A.r
    K = lambda p0, p1, q0, q1, mm, yer="arac", **k: dict(p=(p0, p1), q=(q0, q1), mm=mm if isinstance(mm, tuple) else (mm, mm), yer=yer, **k)
    poz = lambda u=0, psi=0, d=-24, v=0.9, **k: dict(tur="poz", u=u, psi=psi, d=d, v=v, **k)
    return [
        plan("acilis", 0, 2, dict(tur="gelis", u=0, psi=0, beta=26, boy=8.5, d=-24),
             K((F + 4.6, 2.7, .52), (F + 3.9, 2.3, .46), (.9, .1, .66), (.9, .1, .64), (28, 27), "son", don=(-8, -5)), ("savur", 1), 52),
        plan("on_yakin", 2, 4, poz(),
             K((F + 1.65, 2.2, .40), (F + 1.35, 2.0, .36), (on - .1, .5, .62), (on - .05, .55, .60), (22, 21), don=(7, 5)), ("savur", 1), 52),
        plan("arka_yakin", 4, 5, poz(egzoz=1),
             K((-F - 1.5, 1.95, .47), (-F - 1.75, 2.05, .45), (-F + .8, .45, .68), (-F + .75, .45, .66), 22, don=(-7, -5)), ("savur", 1), -58),
        plan("arka_uzak", 5, 6, poz(egzoz=1),
             K((-F - 3.4, 3.1, .60), (-F - 3.9, 3.4, .62), (-.3, .1, .74), (-.3, .1, .72), 28, don=(-5, -4)), ("zum", -1), -58),
        plan("etiket", 6, 8, dict(tur="patinaj", u=0, psi=0, d=-24, guc=.55),
             K((4.8, 8.6, .50), (4.3, 7.9, .55), (.2, -.3, 1.45), (.2, -.3, 1.35), 30, "sabit"), ("flas", 1), 48),
        plan("izgara", 8, 9, poz(d=0),
             K((F + 1.75, .16, 1.42), (F + 1.5, .06, 1.32), (F - .55, 0, .52), (F - .55, 0, .50), 26), ("dikey", -1), 40),
        plan("on_sag", 9, 10, poz(d=24),
             K((F + 2.7, -2.6, .44), (F + 2.4, -2.5, .40), (.7, -.15, .66), (.7, -.15, .64), 23, don=(-7, -5)), ("savur", -1), -52),
        plan("arka_sag", 10, 11, poz(d=20, egzoz=1),
             K((-F - 1.5, -1.95, .49), (-F - 1.7, -2.05, .47), (-F + .8, -.4, .70), (-F + .8, -.4, .68), 22, don=(6, 5)), ("savur", -1), 58),
        plan("jant", 11, 12, dict(tur="sur", u=-2, psi=0, v=(3.2, 4.2)),
             K((on + .75, W + 1.55, .44), (on + .45, W + 1.4, .47), (on + .02, W - .1, r), (on + .02, W - .1, r), 27), ("savur", -1), 48, f=2.0),
        plan("yan_kayis", 12, 14, poz(d=-8),
             K((F + 1.0, W + 1.45, .74), (-F - .55, W + 1.4, .62), (F - .75, W - .5, .60), (-F + .95, W - .5, .64), 22, egri="rampa"), ("savur", 1), 45),
        plan("birikim", 14, 16, dict(tur="patinaj", u=0, psi=0, d=-6, guc=1.0, artan=1),
             K((ar - .95, W + 1.6, .42), (ar - .5, W + 1.1, .47), (ar + .02, W - .1, r), (ar + .02, W - .1, r), (26, 28), egri="yumusak"), ("savur", 1), 48, f=2.2),
        plan("takla", 16, 20, dict(tur="sur", u=-34, psi=0, v=(13, 15)),
             K((on, W + 2.15, r), (on, W + 2.0, r), (on, W, r), (on, W, r), 30, don=(64, -96)), ("flas", 1), 42, f=2.8),
        plan("yan_takip", 20, 22, dict(tur="sur", u=-30, psi=0, v=(25, 30)),
             K((2.6, W + 4.5, .46), (.7, W + 3.8, .42), (.2, 0, .64), (.1, 0, .62), 23), ("savur", 1), 48),
        plan("on_drift", 22, 24, dict(tur="drift", u=-14, psi=0, v=15, beta=27),
             K((F + 3.2, 2.0, .48), (F + 2.4, 1.6, .42), (.5, 0, .64), (.6, 0, .62), 23, don=(8, 5)), ("savur", 1), 50),
        plan("arka_takip", 24, 25, dict(tur="sur", u=-20, psi=0, v=(29, 31)),
             K((-F - 2.6, 1.0, .37), (-F - 2.1, .8, .34), (1.2, .12, .74), (1.2, .12, .72), 19, don=(-6, -4)), ("zum", 1), -50),
        plan("camurluk", 25, 26, dict(tur="sur", u=-10, psi=0, v=(27, 28), salla=9),
             K((on - 1.9, W + 1.05, .50), (on - 1.6, W + .95, .46), (on + .7, W - .15, .56), (on + .7, W - .15, .55), 21, don=(5, 4)), ("savur", 1), 50),
        plan("far", 26, 27, poz(d=-20),
             K((F + .85, 1.95, .74), (F + .65, 1.8, .70), (F - .42, W - .42, .64), (F - .42, W - .42, .63), 30), ("dikey", 1), 48, f=2.0),
        plan("stop", 27, 28, poz(fren=1),
             K((-F - 1.05, 1.75, .94), (-F - .85, 1.6, .90), (-F + .25, W - .45, .84), (-F + .25, W - .45, .83), 30), ("savur", -1), -48, f=2.0),
        plan("gecis", 28, 32, dict(tur="gecis", u=-46, psi=0),
             K((3.2, 3.5, .40), (3.2, 3.7, .46), (.1, 0, .70), (.1, 0, .70), (40, 21), "yol", egri="yumusak"), ("savur", 1), 50),
        plan("kod", 32, 40, dict(tur="patinaj", u=0, psi=0, d=-24, guc=.45),
             K((7.9, 6.8, .50), (6.7, 7.8, .56), (0, 0, 2.75), (0, 0, 2.65), (26, 27), "sabit"), ("flas", 1), 42, f=5.6),
        plan("kod_alt", 40, 44, dict(tur="poz", u=0, psi=0, d=-24, v=0),
             K((5.5, 2.9, .32), (4.9, 3.8, .30), (-.4, -.9, 2.05), (-.5, -.8, 2.05), (19, 20), "sabit"), ("cevir", 1), 46, f=5.6),
        plan("kod_yakin", 44, 46, dict(tur="poz", u=0, psi=0, d=-24, v=0),
             K((-3.6, 3.1, 2.9), (2.9, 2.7, 3.1), (-2.7, 0, 3.55), (3.4, 0, 3.45), 24, "yazi", egri="rampa"), ("savur", -1), 40, f=4.0),
        plan("kod_son", 46, 48, dict(tur="patinaj", u=0, psi=0, d=-24, guc=1.0, artan=1),
             K((7.4, 7.6, .62), (9.3, 9.0, 1.1), (0, 0, 2.6), (0, 0, 2.7), (25, 26), "sabit"), ("savur", 1), 42, f=5.6),
        plan("halka", 48, 52, dict(tur="halka", u=0, tur_sayi=1.25),
             K((8.6, 0, 8.8), (6.4, 0, .75), (0, 0, .3), (0, 0, .80), (25, 23), "tur", aci=(-60, 118), egri="yumusak"), ("flas", 1), 40, f=4.0),
        plan("on_drift2", 52, 54, dict(tur="drift", u=-14, psi=0, v=16, beta=-28),
             K((F + 3.0, -2.0, .46), (F + 2.3, -1.6, .40), (.4, 0, .64), (.5, 0, .62), 23, don=(-8, -5)), ("savur", -1), -50),
        plan("egzoz", 54, 55, poz(d=18, egzoz=2, fren=1),
             K((-F - 1.25, -1.6, .40), (-F - 1.05, -1.5, .37), (-F + .25, -W + .55, .46), (-F + .25, -W + .55, .45), 27), ("savur", -1), 52, f=2.0),
        plan("jant_sag", 55, 56, dict(tur="sur", u=0, psi=0, v=(9, 11)),
             K((on + .55, -W - 1.6, .46), (on + .3, -W - 1.4, .48), (on, -W + .1, r), (on, -W + .1, r), 27), ("cevir", -1), -46, f=2.0),
        plan("amblem", 56, 57, poz(d=10),
             K((F + 1.25, -.6, .92), (F + 1.0, -.45, .86), (F - .25, 0, .68), (F - .25, 0, .67), 31), ("zum", 1), -40, f=2.0),
        plan("arka_uzak2", 57, 58, dict(tur="patinaj", u=0, psi=0, d=20, guc=.7),
             K((-F - 3.3, -2.9, .50), (-F - 3.0, -2.6, .46), (-.3, -.1, .72), (-.3, -.1, .70), 25, don=(6, 4)), ("savur", -1), 52),
        plan("yan_ters", 58, 60, dict(tur="sur", u=-16, psi=0, v=(20, 24)),
             K((-F - .3, -W - 1.7, .60), (F + 1.0, -W - 1.6, .52), (-F + 1.1, -W + .5, .62), (F - .8, -W + .5, .58), 22, egri="rampa"), ("savur", -1), -45),
        plan("patinaj", 60, 64, dict(tur="patinaj", u=0, psi=0, d=-14, guc=1.35, artan=1, fren=1),
             K((-F - 2.9, 2.4, .44), (-F - 1.9, 1.75, .38), (-F + 1.0, .2, .70), (-F + .8, .25, .66), (23, 22), egri="yumusak", don=(-7, -3)), ("savur", 1), -52),
        plan("final", 64, 74, dict(tur="poz", u=0, psi=0, d=-24, v=0),
             K((6.6, 5.9, .42), (7.9, 7.0, .62), (0, 0, 2.55), (0, 0, 2.75), (25, 26), "sabit"), ("flas", 1), 42, f=5.6),
    ]


class Zemin:
    def __init__(self, yukseklik, engel, kose, adim):
        self.h = yukseklik
        self.e = engel
        self.kose = kose
        self.adim = adim

    def oku(self, d, x, y):
        gx = np.clip((np.asarray(x, float) - self.kose[0]) / self.adim, 0, d.shape[1] - 1.001)
        gy = np.clip((np.asarray(y, float) - self.kose[1]) / self.adim, 0, d.shape[0] - 1.001)
        ix, iy = gx.astype(int), gy.astype(int)
        fx, fy = gx - ix, gy - iy
        return (d[iy, ix] * (1 - fx) + d[iy, ix + 1] * fx) * (1 - fy) + (d[iy + 1, ix] * (1 - fx) + d[iy + 1, ix + 1] * fx) * fy

    def z(self, x, y):
        return self.oku(self.h, x, y)


class Yol:
    def __init__(self, x0, y0, yon, us, zs):
        self.x0, self.y0, self.yon, self.us, self.zs = x0, y0, yon, us, zs

    def dunya(self, u, v):
        c, n = math.cos(self.yon), math.sin(self.yon)
        return self.x0 + c * u - n * v, self.y0 + n * u + c * v

    def yerel(self, x, y):
        c, n = math.cos(self.yon), math.sin(self.yon)
        dx, dy = np.asarray(x) - self.x0, np.asarray(y) - self.y0
        return c * dx + n * dy, -n * dx + c * dy

    def z(self, u):
        return np.interp(u, self.us, self.zs)


def yol_sec(zemin, asfalt, yaricap):
    u = np.arange(-YOL_BOY / 2, YOL_BOY / 2 + 0.1, 3.0)
    v = np.array([-28, -20, -13, -8, -5, -2.5, 0, 2.5, 5, 8, 13, 20, 28.0])
    ic, orta = np.abs(v) <= 5, np.abs(v) <= 8
    U, V = np.meshgrid(u, v, indexing="ij")
    en_iyi, en_puan = None, 1e18
    adimlar = np.arange(-54, 55, 6.0)
    X0, Y0 = np.meshgrid(adimlar, adimlar)
    X0, Y0 = X0.ravel(), Y0.ravel()
    for yon in np.arange(0, 2 * math.pi, math.pi / 36):
        c, n = math.cos(yon), math.sin(yon)
        x = X0[:, None, None] + c * U - n * V
        y = Y0[:, None, None] + n * U + c * V
        uygun = np.hypot(x, y).max((1, 2)) < yaricap * 0.97
        if not uygun.any():
            continue
        x, y = x[uygun], y[uygun]
        z = zemin.z(x, y)
        e = zemin.oku(zemin.e, x, y)
        a = zemin.oku(asfalt, x, y)
        zi = z[:, :, ic]
        boyuna = zi.mean(2)
        puan = 26 * (1 - a[:, :, orta].mean((1, 2)))
        puan += 9 * np.abs(np.diff(boyuna, 2, axis=1)).mean(1) + 3 * np.abs(np.diff(boyuna, axis=1)).max(1)
        puan += 5 * zi.std(2).mean(1) + 0.9 * np.ptp(boyuna, axis=1)
        puan += 34 * e[:, :, ic].mean((1, 2)) + 12 * e[:, :, orta].mean((1, 2))
        puan -= 14 * np.minimum(0.3, e[:, :, ~orta].mean((1, 2)))
        k = int(np.argmin(puan))
        if puan[k] < en_puan:
            en_puan = float(puan[k])
            en_iyi = (float(X0[uygun][k]), float(Y0[uygun][k]), float(yon), float(a[k][:, orta].mean()), float(e[k][:, orta].mean()))
    if en_iyi is None:
        return None, 0, 0, 0
    x0, y0, yon, asf, dol = en_iyi
    us = np.arange(-YOL_BOY / 2 - 10, YOL_BOY / 2 + 10.1, 1.0)
    yan = np.array([-5, -3, -1.5, 0, 1.5, 3, 5.0])
    c, n = math.cos(yon), math.sin(yon)
    z = np.median(zemin.z(x0 + c * us[:, None] - n * yan, y0 + n * us[:, None] + c * yan), axis=1)
    return Yol(x0, y0, yon, us, gauss(z, 9)), en_puan, asf, dol


class Arac:
    def __init__(self, boy, en, yuk, tekerler, r):
        self.boy, self.en, self.yuk, self.r = boy, en, yuk, r
        self.t = tekerler
        self.on = (tekerler["on_sol"][0] + tekerler["on_sag"][0]) / 2
        self.arka = (tekerler["arka_sol"][0] + tekerler["arka_sag"][0]) / 2
        self.iz = abs(tekerler["on_sol"][1] - tekerler["on_sag"][1])


def hareket(h, n):
    t = np.arange(n) / FPS
    x = t / max(t[-1], 1e-6)
    dt = 1 / FPS
    o = {k: np.zeros(n) for k in ("u", "v", "psi", "hiz", "kay", "d", "yat", "eg", "duman", "egzoz")}
    tp = lambda d: np.concatenate([[0], np.cumsum(d[:-1] * dt)])
    d = math.radians(h.get("d", 0))
    tur = h["tur"]
    titre = 0.0016 * np.sin(t * 118) + 0.0012 * np.sin(t * 171 + 1)
    if tur == "poz":
        o["u"] = h["u"] + h["v"] * t
        o["hiz"][:] = h["v"]
        o["d"][:] = d
        o["yat"] = 0.016 * np.sign(d) + titre
        o["egzoz"][:] = h.get("egzoz", 0)
    elif tur == "gelis":
        s = cikis(x * 1.55, 2.6)
        kalan = 1 - s
        o["u"] = h["u"] - h["boy"] * kalan
        o["v"] = 0.9 * kalan ** 1.4
        o["psi"] = math.radians(h["beta"]) * kalan ** 0.9
        o["hiz"] = np.gradient(o["u"]) * FPS
        o["kay"] = 18 * kalan
        o["d"] = d * (0.35 + 0.65 * s)
        o["yat"] = -0.05 * kalan * np.cos(x * 9) + 0.016 * np.sign(d) * s + titre
        o["eg"] = -0.03 * np.exp(-((x - 0.55) / 0.12) ** 2)
        o["duman"] = np.clip(kalan * 1.6, 0, 1)
    elif tur == "sur":
        v0, v1 = h["v"]
        o["hiz"] = v0 + (v1 - v0) * yumusak(x)
        o["u"] = h["u"] + tp(o["hiz"])
        w = math.radians(h.get("salla", 1.6))
        o["d"] = w * np.sin(t * 5.1 + 0.6)
        o["yat"] = 0.010 * np.sin(t * 5.1) + titre * 1.5
        o["eg"] = 0.008 + titre
    elif tur == "drift":
        b = math.radians(h["beta"])
        o["hiz"][:] = h["v"]
        o["u"] = h["u"] + h["v"] * t
        o["v"] = 1.5 * np.sign(b) * np.cos(x * math.pi) * -1
        o["psi"] = b * (0.86 + 0.14 * np.sin(x * 7 + 0.4))
        o["d"] = -o["psi"] * 0.95
        o["kay"][:] = 26
        o["yat"] = -np.sign(b) * -0.045 * (1 + 0.25 * np.sin(t * 13)) + titre
        o["eg"][:] = 0.014
        o["duman"][:] = 1
    elif tur == "patinaj":
        g = h["guc"] * (0.25 + 0.75 * yumusak(x * 1.15) if h.get("artan") else np.ones(n))
        o["u"] = h["u"] + 0.10 * np.sin(t * 7) * g
        o["v"] = 0.05 * np.sin(t * 9.3) * g
        o["psi"] = 0.02 * np.sin(t * 6.1) * g
        o["kay"] = 62 * g
        o["d"][:] = d
        o["eg"] = 0.018 * g + titre * 2
        o["yat"] = 0.012 * np.sin(t * 17) * g + 0.014 * np.sign(d) + titre * 1.5
        o["duman"] = g
    elif tur == "gecis":
        yer = np.interp(x, [0, 0.30, 0.44, 0.62, 0.74, 1.0], [0, 0.62, 0.84, 1.0, 1.16, 1.62])
        yer = gauss(yer, n * 0.03)
        o["u"] = h["u"] + 46 * yer
        o["hiz"] = np.gradient(o["u"]) * FPS
        o["v"] = 1.0 * np.exp(-((x - 0.55) / 0.22) ** 2)
        o["psi"] = math.radians(-34) * yumusak((x - 0.14) / 0.26)
        o["d"] = -o["psi"] * 0.9
        o["kay"] = 30 * yumusak((x - 0.1) / 0.2)
        o["yat"] = 0.05 * yumusak((x - 0.14) / 0.2) + titre
        o["duman"] = 1.3 * yumusak((x - 0.08) / 0.15)
    elif tur == "halka":
        a = math.radians(-70) + h["tur_sayi"] * 2 * math.pi * x
        o["u"], o["v"] = h["u"] + 3.1 * np.cos(a), 3.1 * np.sin(a)
        o["psi"] = a + math.pi / 2 + math.radians(38)
        o["hiz"][:] = 7
        o["kay"][:] = 48
        o["d"][:] = math.radians(-26)
        o["yat"][:] = 0.05
        o["yat"] += titre
        o["duman"][:] = 1.25
    return o


def surus(P, A, yol):
    c = {k: np.zeros(KARE) for k in ("u", "v", "psi", "hiz", "kay", "d", "yat", "eg", "duman", "egzoz", "fren")}
    for p in P:
        k0, k1 = round(vurus_kare(p["b0"])), round(vurus_kare(p["b1"]))
        p["k0"], p["k1"] = k0, k1
        for k, d in hareket(p["arac"], k1 - k0).items():
            c[k][k0:k1] = d
        c["fren"][k0:k1] = p["arac"].get("fren", 0) or (1 if p["arac"]["tur"] == "gelis" else 0)
    yon = yol.yon + c["psi"]
    x, y = yol.dunya(c["u"], c["v"])
    acik = A.on - A.arka
    zo = yol.z(c["u"] + A.on * np.cos(c["psi"]))
    za = yol.z(c["u"] + A.arka * np.cos(c["psi"]))
    don_on, don_arka = np.zeros(KARE), np.zeros(KARE)
    for p in P:
        k = slice(p["k0"], p["k1"])
        tp = lambda d: np.concatenate([[0], np.cumsum(d[:-1] / FPS)])
        don_on[k] = tp(c["hiz"][k] / A.r)
        don_arka[k] = tp((c["hiz"][k] + c["kay"][k]) / A.r)
    c.update(x=x, y=y, z=za + (zo - za) * (0 - A.arka) / acik, yon=yon, egim=np.arctan2(zo - za, acik), don_on=don_on, don_arka=don_arka)
    return c


def yazi_yeri(P, poz, ad, geri):
    p = next(q for q in P if q["ad"] == ad)
    i = p["k0"]
    ka = np.array(p["kam"]["p"][0], float)
    c, n = math.cos(poz["yon"][i]), math.sin(poz["yon"][i])
    g = -ka[:2] / np.linalg.norm(ka[:2])
    yerel = g * geri
    uz = float(np.linalg.norm(ka[:2])) + geri
    mm = p["kam"]["mm"][0]
    x = poz["x"][i] + c * yerel[0] - n * yerel[1]
    y = poz["y"][i] + n * yerel[0] + c * yerel[1]
    yon = math.atan2(-(n * g[0] + c * g[1]), -(c * g[0] - n * g[1]))
    return dict(x=x, y=y, z=float(poz["z"][i]), yon=yon, en=2 * uz * 18 / mm * 0.5625)


def dondur(v, eksen, a):
    c, n = np.cos(a)[:, None], np.sin(a)[:, None]
    return v * c + np.cross(eksen, v) * n + eksen * (np.sum(eksen * v, 1, keepdims=True)) * (1 - c)


GECIS = {"savur": (40, 0, 5, 0), "dikey": (0, 34, 0, 0), "cevir": (10, 0, 70, 0), "zum": (0, 0, 6, 0.55), "flas": (0, 0, 0, 0), "duz": (0, 0, 0, 0)}


def kamera(P, poz, A, yol, zemin, yazilar):
    yer, hedef, yukari = np.zeros((KARE, 3)), np.zeros((KARE, 3)), np.zeros((KARE, 3))
    mm, f, guc = np.zeros(KARE), np.zeros(KARE), np.zeros(KARE)
    for no, p in enumerate(P):
        k0, k1 = p["k0"], p["k1"]
        k = np.arange(k0, k1)
        u = (k - k0) / max(1, k1 - k0 - 1)
        kam = p["kam"]
        e = {"yumusak": yumusak, "rampa": lambda x: rampa(yumusak(x) * 0.5 + x * 0.5, -0.55)}.get(kam.get("egri"), oturma)(u)
        a, b = karis(*kam["p"], e), karis(*kam["q"], e)
        tip = kam["yer"]
        ref = {"sabit": np.full(k.shape, k0), "son": np.full(k.shape, k1 - 1)}.get(tip, k)

        def aracta(d, r_):
            c, n = np.cos(poz["yon"][r_]), np.sin(poz["yon"][r_])
            return np.stack([poz["x"][r_] + c * d[:, 0] - n * d[:, 1], poz["y"][r_] + n * d[:, 0] + c * d[:, 1], poz["z"][r_] + d[:, 2]], 1)

        def yere_bas(q, d):
            u_, v_ = yol.yerel(q[:, 0], q[:, 1])
            ic = np.clip((YOL_EN + 4 - np.abs(v_)) / 4, 0, 1)
            q[:, 2] = q[:, 2] * (1 - ic) + (yol.z(u_) + d[:, 2]) * ic
            return q

        def yolda(d):
            x, y = yol.dunya(d[:, 0], d[:, 1])
            return np.stack([x, y, yol.z(d[:, 0]) + d[:, 2]], 1)

        if tip == "yol":
            yer[k] = yolda(a)
            h = aracta(b, k)
            hedef[k] = np.stack([gauss(h[:, i], 3) for i in range(3)], 1)
        elif tip == "tur":
            aci = np.radians(karis(*kam["aci"], e))
            d = np.stack([a[:, 0] * np.cos(aci), a[:, 0] * np.sin(aci), a[:, 2]], 1)
            yer[k] = yolda(d)
            m = np.stack([poz["u"][k] * 0.45, poz["v"][k] * 0.45, b[:, 2]], 1)
            hedef[k] = yolda(m)
        elif tip == "yazi":
            y = yazilar["kod"]
            c, n = math.cos(y["yon"]), math.sin(y["yon"])
            for kay, cik in ((a, yer), (b, hedef)):
                sx, sy = -n * kay[:, 0] + c * kay[:, 1], c * kay[:, 0] + n * kay[:, 1]
                cik[k] = np.stack([y["x"] + sx, y["y"] + sy, y["z"] + kay[:, 2]], 1)
        else:
            yer[k], hedef[k] = yere_bas(aracta(a, ref), a), aracta(b, ref)
        mm[k] = karis(*kam["mm"], e)
        f[k] = p["f"]
        guc[k] = p["sarsinti"]
        yon = hedef[k] - yer[k]
        uz = np.linalg.norm(yon, axis=1, keepdims=True)
        yon /= uz
        sag = np.cross(yon, [0, 0, 1.0])
        sag /= np.linalg.norm(sag, axis=1, keepdims=True)
        yuk = np.cross(sag, yon)
        aci = np.zeros((3, len(k)))
        zum = np.ones(len(k))
        kisa = k1 - k0 < 30
        ng, nc = (7, 4) if kisa else (10, 6)
        giris = np.clip(1 - (k - k0 + 0.5) / ng, 0, 1) ** 3
        cik_ = np.clip((k - (k1 - nc) + 0.5) / nc, 0, 1) ** 2.4
        tg, yg = p["kesme"]
        tc, yc = P[no + 1]["kesme"] if no + 1 < len(P) else ("duz", 1)
        for i in range(3):
            aci[i] = -GECIS[tg][i] * yg * giris + GECIS[tc][i] * yc * cik_
        zum *= 1 - GECIS[tg][3] * yg * giris * (0.6 if yg > 0 else 0.4)
        zum *= 1 + GECIS[tc][3] * yc * cik_ * (0.7 if yc > 0 else 0.5)
        if "don" in kam:
            d0, d1 = kam["don"]
            aci[2] += d0 + (d1 - d0) * (0.80 * rampa(u, 0.5) + 0.20 * yumusak(u) if abs(d1 - d0) > 30 else u)
        aci = np.radians(aci)
        Z = np.tile([0, 0, 1.0], (len(k), 1))
        yon, yuk = dondur(yon, Z, aci[0]), dondur(yuk, Z, aci[0])
        sag = np.cross(yon, yuk)
        yon, yuk = dondur(yon, sag, aci[1]), dondur(yuk, sag, aci[1])
        yuk = dondur(yuk, yon, aci[2])
        hedef[k] = yer[k] + yon * uz
        yukari[k] = yuk
        mm[k] *= zum
        p["odak"] = float(np.median(uz))
    odak = np.linalg.norm(hedef - yer, axis=1)
    t = np.arange(KARE) / FPS
    el = 0.006 * guc
    hizli = np.clip(poz["hiz"] / 26, 0, 1) * 0.010 * guc + np.clip(poz["duman"], 0, 1.4) * 0.004 * guc
    for i, (a, b, c, d) in enumerate(((1.9, 4.3, 31, 53), (2.3, 3.7, 37, 47), (1.5, 5.1, 43, 61))):
        yer[:, i] += el * (np.sin(t * a + i * 2) + 0.5 * np.sin(t * b + i)) + hizli * (np.sin(t * c + i) + 0.6 * np.sin(t * d + 2 * i))
    kare = np.arange(KARE)
    for b in range(VURUS):
        g = kare - vurus_kare(b)
        d = np.where(g >= 0, np.exp(-np.clip(g, 0, None) / 6.5), 0)
        if b in DARBE:
            q = DARBE[b]
            mm *= 1 - 0.045 * q * d
            hedef[:, 2] += 0.030 * q * d * np.sin(g * 1.7) * odak * 0.35
            hedef[:, 0] += 0.022 * q * d * np.sin(g * 2.1 + 1) * odak * 0.35
        elif b >= 16 and b % 2 == 0:
            mm *= 1 - 0.022 * d
    u, v = yol.yerel(yer[:, 0], yer[:, 1])
    taban = np.where(np.abs(v) < YOL_EN, yol.z(u), np.maximum(yol.z(u), zemin.z(yer[:, 0], yer[:, 1])))
    yer[:, 2] = np.maximum(yer[:, 2], taban + 0.20)
    return dict(yer=yer, hedef=hedef, yukari=yukari, mm=mm, f=f, odak=odak)


def gunesler(P, K):
    for p in P:
        i = (p["k0"] + p["k1"]) // 2
        d = K["hedef"][i] - K["yer"][i]
        p["gun_az"] = math.atan2(d[1], d[0]) + math.pi + math.radians(p["gun"])
    return P


def yay(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0, 0, 1 - np.exp(-6.2 * x) * np.cos(x * 9.5))


KOD_ZAMAN = {"ust": (32.0, 33.0), "kod": (34.0, 0.5), "alt": (39.0, 0.06)}
FINAL_ZAMAN = {"ust": (64.35, 64.85), "kod": (65.0, 0.125), "alt": (66.6, 0.06)}


RENKLER = {
    "kirmizi": "#d20a12", "red": "#d20a12", "mavi": "#0b3fd6", "blue": "#0b3fd6",
    "siyah": "#08090b", "black": "#08090b", "beyaz": "#eef0f2", "white": "#eef0f2",
    "sari": "#f2b600", "yellow": "#f2b600", "yesil": "#0d9a3b", "green": "#0d9a3b",
    "turuncu": "#f05a05", "orange": "#f05a05", "mor": "#6416c4", "purple": "#6416c4",
    "pembe": "#ee2f93", "pink": "#ee2f93", "gri": "#6f757c", "grey": "#6f757c", "gray": "#6f757c",
    "turkuaz": "#06aeb4", "cyan": "#06aeb4", "lacivert": "#0a1747", "navy": "#0a1747",
}


def renk_coz(ad):
    ad = ad.strip().lower().replace("ı", "i").replace("ş", "s").replace("ü", "u").replace("ö", "o").replace("ğ", "g").replace("ç", "c")
    h = RENKLER.get(ad, ad)
    if not re.fullmatch(r"#?[0-9a-f]{6}", h):
        return None
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
