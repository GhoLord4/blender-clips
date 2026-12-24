import glob
import math
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurgu as kg


class Olcu:
    boy, en, yuk, r, on, arka = 5.25, 2.43, 1.34, 0.5, 1.6, -1.6


KESMELER = []


def kesmeler():
    if not KESMELER:
        KESMELER.extend((round(kg.vurus_kare(p["b0"])), p["kesme"][0], p["kesme"][1]) for p in kg.planlar(Olcu()))
    return KESMELER


def buyut(im, s, dx=0.0, dy=0.0, aci=0.0):
    h, w = im.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), aci, s)
    m[0, 2] += dx * w
    m[1, 2] += dy * w
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def renk_ayir(im, x, y=0.0):
    h, w = im.shape[:2]
    b, g, r = cv2.split(im)
    kay = lambda c, a, d: cv2.warpAffine(c, np.float32([[1, 0, a], [0, 1, d]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.merge([kay(b, -x * w, -y * w), g, kay(r, x * w, y * w)])


def isinsal(im, guc, adim=7):
    top = np.zeros(im.shape, np.float32)
    for i in range(adim):
        cv2.accumulate(buyut(im, 1 + guc * i / (adim - 1)), top)
    return (top / adim).astype(np.uint8)


def vurucu(im, no, renk):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), im.shape[1] / 420)
    g = cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
    t = np.arange(256)
    a, b, c = (np.array([12, 6, 10]), np.array(renk), np.array([255, 255, 255])) if no == 0 else (np.array([255, 255, 255]), np.array(renk), np.array([12, 6, 10]))
    lut = np.where((t < 92)[:, None], a, np.where((t < 158)[:, None], b, c)).astype(np.uint8).reshape(256, 1, 3)
    return cv2.LUT(cv2.merge([g, g, g]), lut)


def ton_tablosu():
    x = np.arange(256) / 255.0
    x = x ** 0.93
    s = np.clip(x * 0.62 + 0.38 * (x * x * (3 - 2 * x)) + 0.010, 0, 1)
    b = np.clip(s + 0.020 * (1 - x) ** 3 - 0.012 * x ** 2, 0, 1)
    g = np.clip(s - 0.004 * (1 - x) ** 3, 0, 1)
    r = np.clip(s + 0.012 * (1 - x) ** 3 + 0.010 * x ** 2, 0, 1)
    return (np.stack([b, g, r], 1) * 255 + 0.5).astype(np.uint8).reshape(256, 1, 3)


TON = ton_tablosu()
DOYUM = np.clip((np.arange(256) / 255.0) ** 0.88 * 255 * 1.03, 0, 255).astype(np.uint8)


def kare_isle(im, k, etiket=None):
    h, w = im.shape[:2]
    for b in kg.VURUCU:
        g = k - round(kg.vurus_kare(b))
        if g in (-4, -3, -2, -1):
            return vurucu(buyut(im, 1.04), 0 if g < -2 else 1, (22, 10, 215))
    zum, dx, dy, donme, rad, ayrim = 1.0, 0.0, 0.0, 0.0, 0.0, 0.0
    for b, q in kg.DARBE.items():
        g = k - kg.vurus_kare(b)
        if 0 <= g < 40:
            d = math.exp(-g / 6.0) * q
            zum += 0.055 * d
            dx += 0.016 * d * math.sin(g * 1.9)
            dy += 0.020 * d * math.cos(g * 1.6)
            donme += 1.1 * d * math.sin(g * 1.3)
            rad = max(rad, 0.085 * math.exp(-g / 3.2) * q)
            ayrim = max(ayrim, 0.010 * math.exp(-g / 4.5) * q)
    for k0, tur, yon in kesmeler():
        g = k - k0
        if k0 and tur in ("savur", "cevir", "dikey", "zum") and -4 <= g < 7:
            d = 1 - abs(g + 0.5) / 7
            ayrim = max(ayrim, 0.0045 * d)
            if tur == "zum":
                rad = max(rad, 0.10 * d)
    if rad > 0.004:
        im = isinsal(im, rad)
    if zum > 1.0005 or abs(dx) + abs(dy) > 1e-4:
        im = buyut(im, zum + abs(dx) * 2 + abs(dy) * 2 + abs(donme) * 0.012, dx, dy, donme)
    if ayrim > 0.0006:
        im = renk_ayir(im, ayrim)
    kucuk = cv2.resize(im, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    parlak = cv2.LUT(kucuk, np.clip((np.arange(256) - 188) * 2.4, 0, 255).astype(np.uint8))
    genis = cv2.addWeighted(cv2.GaussianBlur(parlak, (0, 0), w / 150), 0.55, cv2.GaussianBlur(parlak, (0, 0), w / 42), 0.45, 0)
    genis = cv2.resize(genis, (w, h), interpolation=cv2.INTER_LINEAR)
    im = cv2.add(im, cv2.multiply(cv2.subtract(np.full_like(im, 255), im), genis, scale=0.42 / 255))
    im = cv2.LUT(im, TON)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    hsv[..., 1] = cv2.LUT(hsv[..., 1], DOYUM)
    im = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    im = cv2.addWeighted(im, 1.35, cv2.GaussianBlur(im, (0, 0), w / 900), -0.35, 0)
    im = cv2.multiply(im, karartma(w, h), scale=1 / 255)
    v = k / kg.vurus_kare(1)
    if etiket is not None and not (38.5 <= v < 48 or v >= 66):
        im = bindir(im, etiket)
    for b, q in kg.FLAS.items():
        g = k - round(kg.vurus_kare(b))
        if 0 <= g < 30:
            a = q * math.exp(-g / 5.5)
            im = cv2.addWeighted(im, 1 - a, np.full_like(im, 255), a, 0)
    kalan = kg.KARE - k
    if kalan < 16:
        im = cv2.convertScaleAbs(im, alpha=max(0, kalan - 1) / 15)
    return im


_kar = {}


def karartma(w, h):
    if (w, h) not in _kar:
        x, y = np.meshgrid(np.linspace(-1, 1, w // 8), np.linspace(-1, 1, h // 8))
        d = np.clip((np.hypot(x * 0.8, y * 0.9) - 0.55) / 0.75, 0, 1)
        _kar[w, h] = cv2.merge([cv2.resize(((1 - 0.20 * d * d) * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)] * 3)
    return _kar[w, h]


def bindir(im, e):
    h, w = im.shape[:2]
    en = int(w * 0.235)
    k = cv2.resize(e, (en, int(e.shape[0] * en / e.shape[1])), interpolation=cv2.INTER_AREA)
    y, x = int(h * 0.925) - k.shape[0], int(w * 0.055)
    a = k[..., 3:].astype(np.float32) / 255 * 0.92
    p = im[y:y + k.shape[0], x:x + en].astype(np.float32)
    im[y:y + k.shape[0], x:x + en] = (p * (1 - a) + k[..., :3].astype(np.float32) * a).astype(np.uint8)
    return im


def etiket_yaz(tip, cikti, metin="#EpicPartner"):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(tip, 150)
    k = f.getbbox(metin, stroke_width=9)
    im = Image.new("RGBA", (k[2] - k[0] + 24, k[3] - k[1] + 24), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((12 - k[0], 12 - k[1]), metin, font=f, fill=(255, 255, 255, 255), stroke_width=9, stroke_fill=(14, 10, 16, 235))
    im.save(cikti)


def resim_isle(d, cikti):
    im = cv2.imread(d, cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535
    h, w = im.shape[:2]
    isik = np.clip((im - 0.72) / 0.28, 0, 1) * im
    k = cv2.resize(isik, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    top = np.zeros_like(k)
    for s, g in ((w / 1300, 0.30), (w / 380, 0.26), (w / 110, 0.20)):
        top += cv2.GaussianBlur(k, (0, 0), s) * g
    top = np.clip(cv2.resize(top, (w, h), interpolation=cv2.INTER_CUBIC), 0, 1)
    im = 1 - (1 - im) * (1 - top)
    gri = im @ np.array([0.114, 0.587, 0.299], np.float32)
    im = np.clip(gri[..., None] + (im - gri[..., None]) * 1.14, 0, 1)
    im = im * 0.72 + im * im * (3 - 2 * im) * 0.28
    x, y = np.meshgrid(np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32))
    r = np.clip((np.hypot(x * 0.85, y * 0.85) - 0.55) / 0.7, 0, 1)
    im *= (1 - 0.26 * r * r)[..., None]
    im = im * 1.25 - cv2.GaussianBlur(im, (0, 0), w / 1900) * 0.25
    cv2.imwrite(cikti, (np.clip(im, 0, 1) * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 96])


def profil_isle(ad, klasor="render"):
    im = cv2.imread(f"{klasor}/{ad}.png", cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535
    h, w = im.shape[:2]
    pus = cv2.imread(f"{klasor}/{ad}_pus.png", cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535
    uzak, boy, dalga = np.clip(pus[..., 2], 0, 1) * 50, np.clip(pus[..., 1], 0, 1) * 5, np.clip(pus[..., 0], 0, 1)
    kucuk = cv2.resize(im, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    sis = cv2.resize(cv2.GaussianBlur(kucuk, (0, 0), h / 46), (w, h), interpolation=cv2.INTER_CUBIC) * 1.05 + np.array([0.050, 0.014, 0.034], np.float32)
    a = 0.40 * (1 - np.exp(-np.clip(uzak - 12, 0, None) / 13))
    a = np.maximum(a, 0.62 * np.clip((uzak - 13) / 5, 0, 1) * np.exp(-boy / 0.42) * np.clip((dalga - 0.30) / 0.35, 0.15, 1))[..., None]
    im = im * (1 - a) + sis * a
    isik = np.clip((kucuk - 0.66) / 0.34, 0, 1) * kucuk
    top = sum(cv2.GaussianBlur(isik, (0, 0), h / 4 * s) * g for s, g in ((0.005, 0.22), (0.020, 0.22), (0.070, 0.20)))
    im = 1 - (1 - np.clip(im, 0, 1)) * (1 - np.clip(cv2.resize(top, (w, h), interpolation=cv2.INTER_CUBIC), 0, 1))
    gri = (im @ np.array([0.114, 0.587, 0.299], np.float32))[..., None]
    im = np.clip(gri + (im - gri) * 1.20, 0, 1)
    im = np.clip((im - 0.012) / 0.988, 0, 1)
    im = im * 0.60 + im * im * (3 - 2 * im) * 0.40
    x, y = np.meshgrid(np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32))
    r = np.clip((np.hypot(x * 0.80, y * 0.62) - 0.55) / 0.60, 0, 1)
    im *= (1 - 0.30 * r * r)[..., None]
    im = np.clip(im + (cv2.GaussianBlur(np.random.default_rng(4).normal(0, 1, (h, w)).astype(np.float32), (0, 0), 0.8) * 0.003)[..., None], 0, 1)
    olcu = (680, 240) if ad == "banner" else (1024, 1024)
    son = cv2.resize(im, olcu, interpolation=cv2.INTER_AREA)
    k = 0.35 if ad == "banner" else 0.18
    son = np.clip(son * (1 + k) - cv2.GaussianBlur(son, (0, 0), 0.8) * k, 0, 1)
    cv2.imwrite(f"{klasor}/{ad}_{olcu[0]}x{olcu[1]}.png", (son * 255 + 0.5).astype(np.uint8))
    if ad == "banner":
        cv2.imwrite(f"{klasor}/banner_buyuk.jpg", (im * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])


def dosya_isle(a):
    d, cikti, etiket = a
    e = cv2.imread(etiket, cv2.IMREAD_UNCHANGED) if etiket and os.path.exists(etiket) else None
    k = int(re.findall(r"_(\d{4})", os.path.basename(d))[0]) - 1
    im = kare_isle(cv2.imread(d), k, e)
    cv2.imwrite(os.path.join(cikti, os.path.basename(d)), im, [cv2.IMWRITE_JPEG_QUALITY, 97])


if __name__ == "__main__":
    if sys.argv[1] == "etiket":
        etiket_yaz(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "resim":
        for d in sorted(glob.glob(sys.argv[2])):
            resim_isle(d, os.path.splitext(d)[0] + ".jpg")
    elif sys.argv[1] == "profil":
        for ad in ("banner", "pfp"):
            if os.path.exists(f"render/{ad}.png"):
                profil_isle(ad)
    else:
        desen, cikti = sys.argv[1], sys.argv[2]
        etiket = sys.argv[3] if len(sys.argv) > 3 else ""
        os.makedirs(cikti, exist_ok=True)
        cv2.setNumThreads(1)
        with ProcessPoolExecutor(os.cpu_count()) as h:
            say = sum(1 for _ in h.map(dosya_isle, [(d, cikti, etiket) for d in sorted(glob.glob(desen))]))
        print(f"efekt: {say} kare")
