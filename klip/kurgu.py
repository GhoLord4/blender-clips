import math
import re

import numpy as np

FPS = 60
BPM = 148.0
VURUS = 74
KARE = round(VURUS * 60 / BPM * FPS)
METIN_VURUS = 32
PATLAMA = [16, 32, 38, 48, 64]


def vurus_kare(b):
    return b * 60.0 / BPM * FPS


PLANLAR = [
    ("jant_agir", 0, 6),
    ("on_yuz", 6, 10),
    ("yan_kayis", 10, 14),
    ("arka_isik", 14, 16),
    ("yan_takip", 16, 24),
    ("jant_hizli", 24, 28),
    ("onden_kacis", 28, 32),
    ("kod", 32, 48),
    ("havadan", 48, 56),
    ("arkadan", 56, 60),
    ("patinaj", 60, 64),
    ("final", 64, 74),
]


def yumusak(x):
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (x * 6 - 15) + 10)


def cikis(x, g=3):
    return 1 - (1 - np.clip(x, 0, 1)) ** g


def karis(a, b, x):
    a, b = np.asarray(a, float), np.asarray(b, float)
    x = np.asarray(x, float)
    return a + (b - a) * (x[..., None] if a.ndim else x)


def hiz_rampasi(x, orta=0.5, guc=0.75):
    x = np.clip(x, 0, 1)
    dalga = np.sin((x - orta) * 2 * math.pi) / (2 * math.pi)
    return x + guc * (dalga - (np.sin(-orta * 2 * math.pi) / (2 * math.pi)) * (1 - x) - (np.sin((1 - orta) * 2 * math.pi) / (2 * math.pi)) * x)


def gauss(v, sigma):
    if sigma <= 0:
        return v
    n = int(sigma * 4) + 1
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(v, n, mode="edge"), k, mode="valid")


class Zemin:
    def __init__(self, yukseklik, engel, kose, adim):
        self.h = yukseklik
        self.e = engel
        self.kose = kose
        self.adim = adim

    def z(self, x, y):
        gx = np.clip((np.asarray(x, float) - self.kose[0]) / self.adim, 0, self.h.shape[1] - 1.001)
        gy = np.clip((np.asarray(y, float) - self.kose[1]) / self.adim, 0, self.h.shape[0] - 1.001)
        ix, iy = gx.astype(int), gy.astype(int)
        fx, fy = gx - ix, gy - iy
        h = self.h
        return (h[iy, ix] * (1 - fx) + h[iy, ix + 1] * fx) * (1 - fy) + (h[iy + 1, ix] * (1 - fx) + h[iy + 1, ix + 1] * fx) * fy

    def dolu(self, x, y):
        gx = np.rint((np.asarray(x, float) - self.kose[0]) / self.adim).astype(int)
        gy = np.rint((np.asarray(y, float) - self.kose[1]) / self.adim).astype(int)
        dis = (gx < 0) | (gy < 0) | (gx >= self.h.shape[1]) | (gy >= self.h.shape[0])
        gx, gy = np.clip(gx, 0, self.h.shape[1] - 1), np.clip(gy, 0, self.h.shape[0] - 1)
        return np.where(dis, 1.0, self.e[gy, gx])


def yay(x0, y0, yon, egrilik, boy, adim=0.5):
    s = np.arange(0, boy + adim, adim)
    a = yon + egrilik * s
    if abs(egrilik) < 1e-6:
        x, y = x0 + np.cos(yon) * s, y0 + np.sin(yon) * s
    else:
        x = x0 + (np.sin(a) - math.sin(yon)) / egrilik
        y = y0 - (np.cos(a) - math.cos(yon)) / egrilik
    return s, x, y, a


def yol_sec(zemin, yaricap, boy=92.0, tohum=7, deneme=6000):
    rng = np.random.default_rng(tohum)
    en_iyi, en_puan = None, 1e18
    for _ in range(deneme):
        r = yaricap * 0.75 * math.sqrt(rng.random())
        t = rng.random() * 2 * math.pi
        yon = rng.random() * 2 * math.pi
        eg = rng.uniform(-1, 1) / 95.0
        s, x, y, a = yay(r * math.cos(t), r * math.sin(t), yon, eg, boy, 2.0)
        if np.max(np.hypot(x, y)) > yaricap * 0.95:
            continue
        nx, ny = -np.sin(a), np.cos(a)
        z = zemin.z(x, y)
        sol, sag = zemin.z(x + nx * 1.1, y + ny * 1.1), zemin.z(x - nx * 1.1, y - ny * 1.1)
        puan = 14 * np.abs(np.diff(z, 2)).mean() + 10 * np.abs(np.diff(z) / 2).max() + 8 * np.abs(sol - sag).mean()
        for yan, bedel in ((0, 60), (1.2, 60), (-1.2, 60), (3, 14), (-3, 14), (6, 5), (-6, 5), (9, 2.5), (-9, 2.5)):
            puan += bedel * zemin.dolu(x + nx * yan, y + ny * yan).mean()
        if puan < en_puan:
            en_puan, en_iyi = puan, (r * math.cos(t), r * math.sin(t), yon, eg)
    return en_iyi, en_puan


class Arac:
    def __init__(self, boy, en, yuk, tekerler, r):
        self.boy, self.en, self.yuk, self.r = boy, en, yuk, r
        self.t = tekerler
        self.on = (tekerler["on_sol"][0] + tekerler["on_sag"][0]) / 2
        self.arka = (tekerler["arka_sol"][0] + tekerler["arka_sag"][0]) / 2
        self.iz = abs(tekerler["on_sol"][1] - tekerler["on_sag"][1])


def surus(boy):
    s, v, don = np.zeros(KARE), np.zeros(KARE), np.zeros(KARE)
    dt = 1.0 / FPS
    orta = boy * 0.52
    basla = {
        "jant_agir": (orta - 9.0, lambda u: 1.6 + 1.2 * u),
        "on_yuz": (orta, lambda u: 0 * u),
        "yan_kayis": (orta, lambda u: 0 * u),
        "arka_isik": (orta, lambda u: 9 * np.clip(u * 2.2 - 1.2, 0, 1) ** 2),
        "yan_takip": (6.0, lambda u: 15 + 7 * yumusak(u)),
        "jant_hizli": (18.0, lambda u: 21 + 0 * u),
        "onden_kacis": (26.0, lambda u: 22 + 3 * u),
        "kod": (orta - 11.0, lambda u: 17 * (1 - yumusak(u / 0.2))),
        "havadan": (8.0, lambda u: 16 + 5 * u),
        "arkadan": (22.0, lambda u: 20 + 5 * u),
        "patinaj": (orta, lambda u: 6.5 * np.clip((u - 0.55) / 0.45, 0, 1) ** 2),
        "final": (orta - 5.0, lambda u: 8 * (1 - yumusak(u / 0.22))),
    }
    for ad, b0, b1 in PLANLAR:
        k0, k1 = round(vurus_kare(b0)), round(vurus_kare(b1))
        u = np.arange(k1 - k0) / max(1, k1 - k0)
        s0, f = basla[ad]
        hiz = f(u)
        v[k0:k1] = hiz
        s[k0:k1] = s0 + np.concatenate([[0], np.cumsum(hiz[:-1] * dt)])
        ek = np.zeros(k1 - k0)
        if ad == "patinaj":
            ek = np.cumsum((26 * yumusak(u * 3) * (1 - 0.75 * yumusak((u - 0.55) / 0.45))) * dt)
        don[k0:k1] = ek
    return s, v, don


def arac_pozu(zemin, yol, boy, arac):
    s, v, ek_don = surus(boy)
    x0, y0, yon, eg = yol
    ss, xx, yy, aa = yay(x0, y0, yon, eg, boy, 0.25)
    c, n = np.cos(aa), np.sin(aa)

    def hat(ileri, sola):
        return gauss(zemin.z(xx + c * ileri - n * sola, yy + n * ileri + c * sola), 5)

    y2 = arac.iz / 2
    os_, og = hat(arac.on, y2), hat(arac.on, -y2)
    as_, ag = hat(arac.arka, y2), hat(arac.arka, -y2)
    acik = arac.on - arac.arka
    on_z, arka_z = (os_ + og) / 2, (as_ + ag) / 2
    egim = np.arctan2(on_z - arka_z, acik)
    yatis = np.arctan2((os_ + as_) / 2 - (og + ag) / 2, arac.iz)
    z = arka_z + (on_z - arka_z) * (0 - arac.arka) / acik
    al = lambda d: np.interp(s, ss, d)
    ivme = np.zeros(KARE)
    for _, b0, b1 in PLANLAR:
        k0, k1 = round(vurus_kare(b0)), round(vurus_kare(b1))
        ivme[k0:k1] = gauss(np.gradient(v[k0:k1]) * FPS, 5) if k1 - k0 > 3 else 0
    t = np.arange(KARE) / FPS
    titre = np.clip(v / 20, 0, 1) * 0.0022 * (np.sin(t * 57) + 0.6 * np.sin(t * 83 + 1))
    return {
        "s": s, "v": v,
        "x": al(xx), "y": al(yy), "z": al(z), "yon": al(aa),
        "egim": al(egim), "yatis": al(yatis),
        "govde_egim": np.clip(ivme * 0.0028, -0.045, 0.03) + titre,
        "govde_yatis": np.clip(v * v * eg * 0.0032, -0.05, 0.05) + titre * 0.6,
        "govde_z": -np.clip(np.abs(ivme) * 0.0008, 0, 0.02) + titre,
        "direksiyon": np.full(KARE, math.atan(acik * eg)),
        "don_on": s / arac.r,
        "don_arka": (s + ek_don) / arac.r,
    }


def kamera(poz, zemin, arac):
    L, W, H, r = arac.boy, arac.en, arac.yuk, arac.r
    on, arka = arac.on, arac.arka
    yer, hedef = np.zeros((KARE, 3)), np.zeros((KARE, 3))
    mm, f, yuva = np.zeros(KARE), np.zeros(KARE), np.zeros(KARE)
    for ad, b0, b1 in PLANLAR:
        k0, k1 = round(vurus_kare(b0)), round(vurus_kare(b1))
        k = np.arange(k0, k1)
        u = (k - k0) / max(1, k1 - k0 - 1)
        sabit = False
        if ad == "jant_agir":
            e = yumusak(u)
            p = karis([on + 1.15, W / 2 + 1.05, r * 0.75], [on - 0.35, W / 2 + 1.35, r * 1.35], e)
            q = karis([on + 0.05, W / 2 - 0.1, r * 0.95], [on - 0.1, W / 2 - 0.1, r * 1.1], e)
            mm[k], f[k] = karis(58, 46, e), 1.6
        elif ad == "on_yuz":
            e = cikis(u, 2.4)
            p = karis([L / 2 + 5.4, 0.9, H * 0.34], [L / 2 + 2.7, 0.42, H * 0.42], e)
            q = karis([L / 2 - 0.4, 0, H * 0.45], [L / 2 - 0.3, 0.05, H * 0.42], e)
            mm[k], f[k] = karis(42, 34, e), 2.0
        elif ad == "yan_kayis":
            e = hiz_rampasi(u, 0.5, -0.55)
            p = karis([arka - 0.6, -W / 2 - 1.5, H * 0.72], [on + 0.9, -W / 2 - 1.35, H * 0.55], e)
            q = karis([arka + 0.35, -W / 2 + 0.2, H * 0.62], [on - 0.1, -W / 2 + 0.2, H * 0.5], e)
            mm[k], f[k] = 34 + 0 * u, 2.0
        elif ad == "arka_isik":
            e = cikis(u, 2)
            p = karis([-L / 2 - 1.5, -1.1, H * 0.62], [-L / 2 - 2.9, -0.5, H * 0.45], e)
            q = karis([-L / 2 + 0.2, -W * 0.28, H * 0.58], [-L / 2 + 0.4, 0, H * 0.5], e)
            mm[k], f[k] = 36 + 0 * u, 2.0
        elif ad == "yan_takip":
            e = yumusak(u)
            p = karis([-2.2, W / 2 + 7.6, 1.15], [2.6, W / 2 + 5.6, 0.75], e)
            q = karis([0.2, 0, H * 0.62], [0.35, 0, H * 0.5], e)
            mm[k], f[k] = karis(40, 33, e), 3.2
        elif ad == "jant_hizli":
            e = hiz_rampasi(u, 0.5, 0.4)
            p = karis([on - 1.75, W / 2 + 0.85, r * 1.0], [on - 1.35, W / 2 + 0.6, r * 1.4], e)
            q = karis([on + 0.35, W / 2 - 0.12, r * 1.0], [on + 0.5, W / 2 - 0.1, r * 1.15], e)
            mm[k], f[k] = 27 + 0 * u, 2.4
        elif ad == "onden_kacis":
            e = yumusak(u)
            p = karis([L / 2 + 7.5, -1.9, 0.62], [L / 2 + 2.9, 1.25, 0.5], e)
            q = karis([L / 2 - 0.9, 0, H * 0.5], [L / 2 - 0.8, 0, H * 0.48], e)
            mm[k], f[k] = karis(44, 25, e), 2.8
        elif ad == "kod":
            e = yumusak(u)
            a = np.radians(karis(-15, 17, e))
            d = karis(12.2, 10.4, cikis(u, 2))
            p = np.stack([np.sin(a) * d * 0.55 + 1.2 + d * 0.42, np.cos(a) * d * 0.88, karis(0.95, 1.35, e)], 1)
            q = np.stack([0.2 + 0 * u, 0 * u, karis(1.75, 2.0, e)], 1)
            mm[k], f[k] = karis(31, 33, e), 4.0
            sabit = True
        elif ad == "havadan":
            e = hiz_rampasi(yumusak(u), 0.5, 0.25)
            a = np.radians(karis(205, 118, e))
            d, z = karis(15, 8.2, e), karis(11.5, 2.4, e)
            p = np.stack([np.cos(a) * d, np.sin(a) * d, z], 1)
            q = np.stack([1.2 + 0 * u, 0 * u, H * 0.4 + 0 * u], 1)
            mm[k], f[k] = karis(30, 35, e), 4.5
        elif ad == "arkadan":
            e = cikis(u, 2)
            p = karis([-L / 2 - 6.4, 2.6, 1.5], [-L / 2 - 3.4, -1.3, 0.72], e)
            q = karis([1.5, 0, H * 0.5], [1.0, 0, H * 0.52], e)
            mm[k], f[k] = karis(38, 27, e), 3.0
        elif ad == "patinaj":
            e = yumusak(u)
            p = karis([arka + 1.5, W / 2 + 1.35, r * 0.6], [arka - 0.9, W / 2 + 1.75, r * 1.2], e)
            q = karis([arka + 0.05, W / 2 - 0.1, r * 0.95], [arka, W / 2 - 0.1, r * 1.0], e)
            mm[k], f[k] = karis(48, 36, e), 1.8
            sabit = "bas"
        else:
            e = yumusak(u)
            a = np.radians(karis(52, 34, e))
            d = karis(7.4, 11.6, e)
            p = np.stack([np.cos(a) * d, np.sin(a) * d, karis(0.55, 1.6, e)], 1)
            q = np.stack([0.15 + 0 * u, 0 * u, karis(H * 0.55, H * 1.0, e)], 1)
            mm[k], f[k] = karis(33, 35, e), 3.6
            sabit = True
        ref = np.full(k.shape, k0 if sabit == "bas" else k1 - 1) if sabit else k
        c, n = np.cos(poz["yon"][ref]), np.sin(poz["yon"][ref])
        taban = np.stack([poz["x"][ref], poz["y"][ref], gauss(poz["z"][ref], 0 if sabit else 7)], 1)
        for kaynak, cikti in ((p, yer), (q, hedef)):
            cikti[k, 0] = taban[:, 0] + c * kaynak[:, 0] - n * kaynak[:, 1]
            cikti[k, 1] = taban[:, 1] + n * kaynak[:, 0] + c * kaynak[:, 1]
            cikti[k, 2] = taban[:, 2] + kaynak[:, 2]
        if sabit and ad == "kod":
            w = 0.55 * (1 - yumusak(u / 0.2))
            hedef[k, 0] += (poz["x"][k] - hedef[k, 0]) * w
            hedef[k, 1] += (poz["y"][k] - hedef[k, 1]) * w
        yuva[k] = 0.35 if ad in ("jant_agir", "jant_hizli", "patinaj", "yan_kayis") else 1.0
        taban_z = zemin.z(yer[k, 0], yer[k, 1])
        eksik = np.maximum(0, taban_z + 0.28 - yer[k, 2])
        if eksik.max() > 0:
            yer[k, 2] += np.maximum(gauss(eksik, 9), eksik)
    t = np.arange(KARE) / FPS
    el = 0.011 * yuva
    hizli = np.clip(poz["v"] / 22, 0, 1) * 0.012 * yuva
    yer[:, 0] += el * (np.sin(t * 1.9) + 0.5 * np.sin(t * 4.3 + 1)) + hizli * np.sin(t * 31)
    yer[:, 1] += el * (np.sin(t * 2.3 + 2) + 0.5 * np.sin(t * 3.7)) + hizli * np.sin(t * 37 + 2)
    yer[:, 2] += el * (np.sin(t * 1.5 + 4) + 0.4 * np.sin(t * 5.1)) + hizli * np.sin(t * 43 + 1)
    kare = np.arange(KARE)
    for b in range(VURUS):
        g = kare - vurus_kare(b)
        guc = 0.055 if b in PATLAMA else 0.016 if b % 4 == 0 and b >= 16 else 0
        if guc:
            d = np.where(g >= 0, np.exp(-np.clip(g, 0, None) / 7.0), 0)
            mm *= 1 - guc * d
            if b in PATLAMA:
                yer[:, 2] += 0.045 * d * np.sin(g * 1.5)
                yer[:, 0] += 0.03 * d * np.sin(g * 1.9 + 1)
    odak = np.linalg.norm(hedef - yer, axis=1)
    return {"yer": yer, "hedef": hedef, "mm": mm, "f": f, "odak": odak}


def zipla(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0, 0, 1 - np.exp(-6.2 * x) * np.cos(x * 9.5))


def harf_zamani(satir, i):
    if satir == 0:
        return vurus_kare(METIN_VURUS + 1.0 + i * 0.125)
    return vurus_kare(METIN_VURUS + 2.5 + i * 0.5)


RENKLER = {
    "kirmizi": "#c80a10", "red": "#c80a10", "mavi": "#0b3fd6", "blue": "#0b3fd6",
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
