import math
import os

import bpy
import numpy as np
from mathutils import Matrix, Vector

import kurgu as kg
from ortak import *

BURASI = os.path.dirname(os.path.abspath(__file__))


def sabit_yap(sahip, parca=""):
    for fc in sahip.animation_data.action.fcurves:
        if parca in fc.data_path:
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"


def kamera_kur(K, kol):
    c = bpy.data.cameras.new("kamera")
    c.sensor_width, c.clip_start, c.clip_end = 36, 0.03, 6000
    o = bpy.data.objects.new("kamera", c)
    kol.objects.link(o)
    bpy.context.scene.camera = o
    o.rotation_mode = "QUATERNION"
    q = np.empty((kg.KARE, 4))
    once = None
    for i in range(kg.KARE):
        z = -Vector(K["hedef"][i] - K["yer"][i]).normalized()
        x = Vector(K["yukari"][i]).cross(z).normalized()
        y = z.cross(x)
        r = Matrix((x, y, z)).transposed().to_quaternion()
        if once is not None and once.dot(r) < 0:
            r.negate()
        q[i] = r
        once = r
    cizelge(o, "location", K["yer"])
    cizelge(o, "rotation_quaternion", q)
    cizelge(c, "lens", K["mm"])
    c.dof.use_dof = True
    c.dof.aperture_blades = 7
    eylem_ac(c)
    for i in [0] + [int(x) for x in np.where(np.diff(K["f"]) != 0)[0] + 1]:
        c.dof.aperture_fstop = float(K["f"][i])
        c.keyframe_insert("dof.aperture_fstop", frame=i + 1)
    for i in range(0, kg.KARE, 4):
        c.dof.focus_distance = float(K["odak"][i])
        c.keyframe_insert("dof.focus_distance", frame=i + 1)
    sabit_yap(c, "fstop")
    return o


def isik_kur(P, zemin):
    s = bpy.context.scene
    w = bpy.data.worlds.new("gok")
    s.world = w
    w.use_nodes = True
    ag = w.node_tree
    bg = next(n for n in ag.nodes if n.type == "BACKGROUND")
    tc = ag.nodes.new("ShaderNodeTexCoord")
    esle = ag.nodes.new("ShaderNodeMapping")
    gok = ag.nodes.new("ShaderNodeTexEnvironment")
    gok.image = bpy.data.images.load(os.path.join(BURASI, "gok.jpg"))
    gok.interpolation = "Cubic"
    ag.links.new(tc.outputs["Generated"], esle.inputs[0])
    ag.links.new(esle.outputs[0], gok.inputs[0])
    ag.links.new(gok.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 1.05
    w.cycles.sampling_method = "NONE"
    g = bpy.data.lights.new("gunes", "SUN")
    g.energy, g.angle, g.color = 5.4, math.radians(1.1), (1.0, 0.92, 0.79)
    o = bpy.data.objects.new("gunes", g)
    s.collection.objects.link(o)
    for p in P:
        kare = p["k0"] + 1
        esle.inputs["Rotation"].default_value = (0, 0, -p["gun_az"])
        esle.inputs["Rotation"].keyframe_insert("default_value", frame=kare)
        o.rotation_euler = (math.radians(90 - p["yuk"]), 0, p["gun_az"] + math.pi / 2)
        o.keyframe_insert("rotation_euler", frame=kare)
    sabit_yap(ag)
    sabit_yap(o)
    dip = bpy.data.meshes.new("ufuk")
    z = float(np.percentile(zemin.h, 2)) - 4.0
    dip.from_pydata([(-4000, -4000, z), (4000, -4000, z), (4000, 4000, z), (-4000, 4000, z)], [], [(0, 1, 2, 3)])
    m, _, b = yeni_malzeme("ufuk")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.13, 0.26, 0.10, 1), 1
    dip.materials.append(m)
    s.collection.objects.link(bpy.data.objects.new("ufuk", dip))


def yazi_tipi():
    for y in (os.path.join(KOK, "yazi.ttf"), "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(y):
            try:
                f = bpy.data.fonts.load(y)
                yaz(f"yazı tipi: {os.path.basename(y)}")
                return f
            except Exception as e:
                yaz(f"yazı tipi açılamadı: {e}")
    return None


def harf(ch, tip, boy, kalin, tasma, mal, pah=0.012):
    c = bpy.data.curves.new("harf", "FONT")
    c.body, c.size, c.extrude, c.offset = ch, boy, kalin, tasma
    c.bevel_depth, c.bevel_resolution = boy * pah, 2
    c.align_x, c.align_y = "CENTER", "BOTTOM_BASELINE"
    c.resolution_u = 8
    if tip:
        c.font = tip
    c.materials.append(mal)
    return bpy.data.objects.new("harf_" + ch, c)


def genislik(metin, tip, boy):
    c = bpy.data.curves.new("olc", "FONT")
    c.size = boy
    if tip:
        c.font = tip
    o = bpy.data.objects.new("olc", c)
    bpy.context.scene.collection.objects.link(o)
    g = []
    for i in range(len(metin) + 1):
        c.body = "|" + metin[:i] + "|"
        bpy.context.view_layer.update()
        g.append(o.dimensions.x)
    bpy.data.objects.remove(o)
    return np.array(g) - g[0]


def yazi_malzemeleri(boya, y, sup):
    c = np.array(boya if boya is not None else (0.65, 0.003, 0.006), float)
    if c.max() - c.min() < 0.12:
        c = np.array([0.72, 0.004, 0.012])
    c = c / c.max() * 0.80
    ana = tuple(float(x) for x in c)
    sonuc = {}
    for ad, renk, isik, puruz in (("ana", ana, 0.32, 0.22), ("beyaz", (0.93, 0.93, 0.95), 0.22, 0.25), ("koyu", (0.016, 0.012, 0.020), 0.0, 0.3), ("yan", tuple(x * 0.35 for x in ana), 0.10, 0.3)):
        m, ag, b = yeni_malzeme("yazi_" + ad)
        b.inputs["Base Color"].default_value = (*renk, 1)
        b.inputs["Roughness"].default_value = puruz
        b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.6, 0.05
        if ad in ("ana", "beyaz") and sup is not None:
            yer = ag.nodes.new("ShaderNodeNewGeometry")
            n = ag.nodes.new("ShaderNodeVectorMath")
            n.operation = "DOT_PRODUCT"
            e = (-math.sin(y["yon"]), math.cos(y["yon"]), 0.32)
            n.inputs[1].default_value = e
            ag.links.new(yer.outputs["Position"], n.inputs[0])
            d = matematik(ag, "SUBTRACT", n.outputs["Value"], e[0] * y["x"] + e[1] * y["y"] + e[2] * y["z"], kis=False)
            v = ag.nodes.new("ShaderNodeValue")
            deger = np.full(kg.KARE, -2.0) * y["en"]
            for b0, b1 in sup:
                k0, k1 = kg.vurus_kare(b0), kg.vurus_kare(b1)
                k = np.arange(kg.KARE)
                ic = (k >= k0) & (k <= k1)
                deger[ic] = (-0.7 + 1.6 * (k[ic] - k0) / (k1 - k0)) * y["en"]
            for k in range(0, kg.KARE, 2):
                v.outputs[0].default_value = float(deger[k])
                v.outputs[0].keyframe_insert("default_value", frame=k + 1)
            fark = matematik(ag, "ABSOLUTE", matematik(ag, "SUBTRACT", d, v.outputs[0], kis=False))
            parla = aralik(ag, fark, 0.0, 0.05 * y["en"], ters=True)
            ag.links.new(renk_karis(ag, parla, renk, (1, 1, 1)), b.inputs["Emission Color"])
            ag.links.new(matematik(ag, "ADD", matematik(ag, "MULTIPLY", parla, 2.2), isik, kis=False), b.inputs["Emission Strength"])
        elif isik:
            b.inputs["Emission Color"].default_value = (*renk, 1)
            b.inputs["Emission Strength"].default_value = isik
        sonuc[ad] = m
    return sonuc


def satir_kur(metin, tip, boy, taban, zaman, son, stil, giris, kok, kol, M, dalga=True):
    g = genislik(metin, tip, boy)
    k = np.arange(kg.KARE)
    konan = []
    for h, ch in enumerate(metin):
        if ch == " ":
            continue
        x = (g[h] + g[h + 1]) / 2 - g[-1] / 2
        t0 = kg.vurus_kare(zaman(h))
        p = bos("p", kol, kok)
        if stil == "ana":
            kat = [("ana", 0.045, 0.0, 0.0), ("beyaz", 0.04, 0.032, 0.055), ("koyu", 0.13, 0.046, 0.215)]
        elif stil == "duz":
            kat = [("ana", 0.09, 0.0, 0.0)]
        else:
            kat = [("beyaz", 0.045, 0.0, 0.0), ("koyu", 0.12, 0.030, 0.150)]
        ilk = max(1, int(t0) - 9)
        for mal, kalin, tasma, geri in kat:
            o = harf(ch, tip, boy, boy * kalin, boy * tasma, M[mal])
            kol.objects.link(o)
            o.parent = p
            o.rotation_euler = (math.pi / 2, 0, 0)
            o.location = (0, boy * geri, 0)
            gorunur(o, ilk, son)
        once = np.clip((t0 - k) / 9.0, 0, 1)
        t = np.clip(k - t0, 0, None) / 60.0
        tit = np.where(k >= t0, np.exp(-7 * t) * np.cos(t * 34), 0)
        yer = np.zeros((kg.KARE, 3))
        yer[:, 0], yer[:, 2] = x, taban
        if giris == "ust":
            yer[:, 2] += once ** 1.5 * 7.5
        elif giris in ("sol", "sag"):
            yer[:, 0] += (once ** 1.3 * 15 - 0.10 * boy * tit) * (-1 if giris == "sol" else 1)
        else:
            yer[:, 1] -= once ** 1.4 * 5.0
        if dalga:
            yer[:, 2] += np.where(k > t0 + 20, 0.012 * boy * np.sin(k / 60 * 2.4 + h * 0.55), 0)
        cizelge(p, "location", yer)
        ez = 0.24 * tit
        cizelge(p, "scale", np.stack([1 + ez * 0.55, 1 + 0 * ez, 1 - ez], 1))
        don = np.zeros((kg.KARE, 3))
        don[:, 1] = once * (0.7 if h % 2 else -0.7) + 0.06 * tit * (1 if h % 2 else -1)
        don[:, 0] = -0.10 * tit
        cizelge(p, "rotation_euler", don)
        konan.append((t0, x))
    return konan


def yazi_kok(y, kol):
    kok = bos("yazi", kol)
    kok.location = (y["x"], y["y"], y["z"])
    kok.rotation_euler = (0, 0, y["yon"] + math.pi / 2)
    return kok


def metin_kur(yazilar, boya, etiket, kol):
    tip = yazi_tipi()
    sonuc = {}
    for ad, Z, son, sup in (("kod", kg.KOD_ZAMAN, 48, ((40.2, 41.8), (44.0, 45.6))), ("final", kg.FINAL_ZAMAN, 74, ((68.0, 69.8), (71.5, 73.2)))):
        y = yazilar[ad]
        M = yazi_malzemeleri(boya, y, sup)
        kok = yazi_kok(y, kol)
        bit = round(kg.vurus_kare(son)) + 1
        birim = genislik(KOD, tip, 1.0)[-1]
        boy = y["en"] * 0.86 / birim
        ust = min(boy * 0.70, y["en"] * 0.62 / genislik("USE CODE", tip, 1.0)[-1])
        alt = min(boy * 0.36, y["en"] * 0.56 / genislik("#EpicPartner", tip, 1.0)[-1])
        z_alt = 1.72
        z_kod = z_alt + alt * 0.72 + boy * 0.13
        z_ust = z_kod + boy * 0.72 + boy * 0.15
        adim = 4.0 / max(1, len(KOD)) if ad == "kod" else Z["kod"][1]
        satir_kur("USE CODE", tip, ust, z_ust, lambda h: Z["ust"][0] if h < 4 else Z["ust"][1], bit, "beyaz", "sol" if ad == "kod" else "on", kok, kol, M)
        konan = satir_kur(KOD, tip, boy, z_kod, lambda h: Z["kod"][0] + h * adim, bit, "ana", "ust", kok, kol, M)
        satir_kur("#EpicPartner", tip, alt, z_alt, lambda h: Z["alt"][0] + h * Z["alt"][1], bit, "beyaz", "on", kok, kol, M)
        sonuc[ad] = dict(konan=konan, z=z_kod, boy=boy)
        yaz(f"yazı {ad}: en {y['en']:.1f} m, harf boyu {boy:.2f} m, üst sınır {z_ust + ust * 0.72:.1f} m")
    if etiket:
        y = yazilar["etiket"]
        M = yazi_malzemeleri(boya, y, None)
        kok = yazi_kok(y, kol)
        boy = min(y["en"] * 0.70 / genislik(etiket, tip, 1.0)[-1], 5.6)
        bit = round(kg.vurus_kare(8)) + 1
        satir_kur(etiket, tip, boy, -0.05, lambda h: 6.0 + h * 0.5 / max(1, len(etiket)), bit, "duz", "sol", kok, kol, M, False)
    return sonuc


def pano_kisit(o, kam):
    o.rotation_mode = "XYZ"
    c = o.constraints.new("COPY_ROTATION")
    c.target = kam
    c.mix_mode = "BEFORE"
    c.owner_space = c.target_space = "WORLD"


def gizli_isik(o):
    o.visible_shadow = o.visible_diffuse = o.visible_glossy = o.visible_transmission = False


def duman_malzeme(ad, koyu, acik, guc):
    m, ag, b = yeni_malzeme(ad)
    ag.nodes.remove(b)
    t = dokunode(ag, bpy.data.images.load(os.path.join(BURASI, "duman.png"), check_existing=True))
    t.image.colorspace_settings.name = "Non-Color"
    t.image.alpha_mode = "CHANNEL_PACKED"
    bilgi = ag.nodes.new("ShaderNodeObjectInfo")
    ayir = ag.nodes.new("ShaderNodeSeparateColor")
    ag.links.new(bilgi.outputs["Color"], ayir.inputs[0])
    e = ag.nodes.new("ShaderNodeEmission")
    ag.links.new(renk_karis(ag, t.outputs["Color"], koyu, acik), e.inputs[0])
    e.inputs[1].default_value = guc
    sf = ag.nodes.new("ShaderNodeBsdfTransparent")
    k = ag.nodes.new("ShaderNodeMixShader")
    ag.links.new(matematik(ag, "MULTIPLY", t.outputs["Alpha"], ayir.outputs[0]), k.inputs[0])
    ag.links.new(sf.outputs[0], k.inputs[1])
    ag.links.new(e.outputs[0], k.inputs[2])
    ag.links.new(k.outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return m


class Duman:
    def __init__(self, kol, kam):
        self.kol, self.kam, self.adet = kol, kam, 0
        self.mal = {
            "duman": duman_malzeme("duman", (0.42, 0.36, 0.40), (0.98, 0.92, 0.90), 0.92),
            "egzoz": duman_malzeme("egzoz", (0.30, 0.29, 0.33), (0.72, 0.72, 0.78), 0.8),
            "alev": duman_malzeme("alev", (1.0, 0.16, 0.01), (1.0, 0.72, 0.28), 9.0),
        }
        self.ag = {}
        for tur, m in self.mal.items():
            for i in range(6):
                a = bpy.data.meshes.new("pano")
                a.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
                uv = a.uv_layers.new(name="uv")
                sx, sy = i % 3, 1 - i // 3
                uv.data.foreach_set("uv", [(sx + 0.005) / 3, (sy + 0.005) / 2, (sx + 0.995) / 3, (sy + 0.005) / 2, (sx + 0.995) / 3, (sy + 0.995) / 2, (sx + 0.005) / 3, (sy + 0.995) / 2])
                a.materials.append(m)
                self.ag[tur, i] = a

    def koy(self, tur, dogum, omur, sinir, yer, boy, saydam):
        k0, k1 = max(dogum, sinir[0]), min(dogum + omur, sinir[1])
        if k1 - k0 < 2:
            return
        o = bpy.data.objects.new("d", self.ag[tur, int(rng.integers(0, 6))])
        self.kol.objects.link(o)
        gizli_isik(o)
        pano_kisit(o, self.kam)
        o.rotation_euler = (0, 0, float(rng.uniform(-0.9, 0.9)))
        kareler = sorted(set(list(range(k0, k1, 4)) + [k1 - 1]))
        for k in kareler:
            t = (k - dogum) / 60.0
            x = (k - dogum) / omur
            b = float(boy(t))
            o.location = [float(q) for q in yer(t)]
            o.scale = (b, b, b)
            s = float(saydam(x))
            o.color = (s, s, s, 1)
            for yol in ("location", "scale", "color"):
                o.keyframe_insert(yol, frame=k + 1)
        for fc in o.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        gorunur(o, k0 + 1, k1 + 1)
        self.adet += 1


def dumanlar(P, poz, arac, yol, K, D):
    ON = 50
    for p in P:
        k0, k1 = p["k0"], p["k1"]
        n = k1 - k0
        hx = np.gradient(poz["x"][k0:k1]) * 60
        hy = np.gradient(poz["y"][k0:k1]) * 60
        for guc_ad, tur in (("duman", "duman"), ("egzoz", "egzoz")):
            g = poz[guc_ad][k0:k1]
            if g.max() < 0.05:
                continue
            birikim = 0.0
            for s in range(-ON, n):
                i = int(np.clip(s, 0, n - 1))
                kuvvet = float(g[i]) if s >= 0 else float(g[0])
                birikim += kuvvet * (30 if tur == "duman" else 15) / 60.0
                while birikim >= 1:
                    birikim -= 1
                    j = k0 + i
                    gec = min(0, s) / 60.0
                    ox, oy = poz["x"][j] + hx[0] * gec, poz["y"][j] + hy[0] * gec
                    a = poz["yon"][j]
                    c, sn = math.cos(a), math.sin(a)
                    yan = 1 if rng.random() < 0.5 else -1
                    if tur == "duman":
                        lx, ly, lz = arac.arka - 0.30, yan * arac.iz / 2, 0.22
                        hiz = float(rng.uniform(1.2, 3.8)) * min(1.2, 0.45 + kuvvet * 0.6)
                        hv = np.array([-c * hiz + rng.normal(0, 0.55), -sn * hiz + rng.normal(0, 0.55), rng.uniform(0.35, 1.15)])
                        hv[:2] += 0.10 * np.array([hx[i], hy[i]])
                        b0, b1 = rng.uniform(0.26, 0.42), rng.uniform(1.0, 1.9) * (0.75 + 0.35 * min(1.5, kuvvet))
                        omur = int(rng.uniform(52, 92))
                        en_s = 0.62 * min(1, 0.5 + 0.5 * kuvvet)
                    else:
                        lx, ly, lz = -arac.boy / 2 - 0.04, yan * arac.en * 0.36, 0.36
                        hiz = float(rng.uniform(1.0, 2.2))
                        hv = np.array([-c * hiz + rng.normal(0, 0.12), -sn * hiz + rng.normal(0, 0.12), rng.uniform(0.15, 0.5)])
                        b0, b1 = 0.05, rng.uniform(0.28, 0.5)
                        omur = int(rng.uniform(26, 44))
                        en_s = 0.40
                    bas = np.array([ox + c * lx - sn * ly, oy + sn * lx + c * ly, poz["z"][j] + lz])
                    yer = lambda t, bas=bas, hv=hv, lz=lz: bas + np.array([hv[0] * (1 - math.exp(-1.7 * t)) / 1.7, hv[1] * (1 - math.exp(-1.7 * t)) / 1.7, hv[2] * (1 - math.exp(-0.9 * t)) / 0.9])
                    boy = lambda t, b0=b0, b1=b1: b0 + b1 * (1 - math.exp(-2.1 * t))
                    say = lambda x, e=en_s: e * min(1, x / 0.07) * (1 - x) ** 1.25
                    D.koy(tur, k0 + s, omur, (k0, k1), yer, boy, say)
        if poz["egzoz"][k0] > 1.5:
            for g_ in (3, 9, 14):
                for yan in (1, -1):
                    j = min(k0 + g_, k1 - 1)
                    a = poz["yon"][j]
                    c, sn = math.cos(a), math.sin(a)
                    for q in range(3):
                        lx, ly = -arac.boy / 2 - 0.06 - q * 0.13, yan * arac.en * 0.36
                        bas = np.array([poz["x"][j] + c * lx - sn * ly, poz["y"][j] + sn * lx + c * ly, poz["z"][j] + 0.36])
                        D.koy("alev", k0 + g_, 5, (k0, k1), lambda t, bas=bas: bas - np.array([c, sn, 0]) * t * 3, lambda t, q=q: 0.16 - 0.035 * q + t * 0.8, lambda x: 0.95 * (1 - x))


def perde(P, K, D, ad, kapan, adet=16):
    p = next(q for q in P if q["ad"] == ad)
    ref = p["k1"] - 1 if kapan else p["k0"]
    ileri = Vector(K["hedef"][ref] - K["yer"][ref]).normalized()
    yuk = Vector(K["yukari"][ref])
    sag = ileri.cross(yuk)
    sure = 26 if kapan else 40
    for i in range(adet):
        uz = rng.uniform(1.6, 4.2)
        x, y = rng.uniform(-0.55, 0.55) * uz, rng.uniform(-0.75, 0.55) * uz
        bas = np.array(Vector(K["yer"][ref]) + ileri * uz + sag * x + yuk * y)
        kay = np.array(sag * rng.uniform(-0.5, 0.5) + yuk * rng.uniform(0.1, 0.6))
        b = rng.uniform(0.75, 1.15) * uz * 0.62
        if kapan:
            D.koy("duman", p["k1"] - sure + int(rng.integers(0, 9)), sure + 12, (p["k0"], p["k1"]), lambda t, bas=bas, kay=kay: bas + kay * (t - 0.4), lambda t, b=b: b * (0.55 + 1.3 * t), lambda s: min(1, max(0, s * 1.9)) ** 1.5 * 0.92)
        else:
            D.koy("duman", p["k0"] - 2, sure, (p["k0"], p["k1"]), lambda t, bas=bas, kay=kay: bas + kay * t * 1.6, lambda t, b=b: b * (1.0 + 1.1 * t), lambda s: 0.82 * (1 - s) ** 1.5)


def simsek_mesh(tohum):
    r = np.random.default_rng(tohum)
    n = int(r.integers(3, 6))
    ust, alt = [], []
    y = 0.0
    for i in range(n + 1):
        x = i / n
        w = 0.085 * (1 - x) ** 0.8 * (0.6 + 0.6 * r.random()) + 0.004
        ust.append((x + r.uniform(-0.05, 0.05), y + w, 0))
        alt.append((x + r.uniform(-0.05, 0.05), y - w, 0))
        y += r.uniform(0.12, 0.26) * (1 if i % 2 else -1)
    v = ust + alt
    f = [(i, i + 1, n + 2 + i, n + 1 + i) for i in range(n)]
    a = bpy.data.meshes.new("simsek")
    a.from_pydata(v, [], f)
    return a


def simsekler(P, poz, arac, yazilar, metin, kam, kol):
    beyaz = isikli("simsek", (1.0, 0.97, 0.98), 1.9)
    aglar = []
    for i in range(14):
        a = simsek_mesh(100 + i)
        a.materials.append(beyaz)
        aglar.append(a)

    def patla(merkez, k0, k1, boy, adet, ic, sinir):
        for i in range(adet):
            o = bpy.data.objects.new("s", aglar[int(rng.integers(0, 14))])
            kol.objects.link(o)
            gizli_isik(o)
            pano_kisit(o, kam)
            a = 2 * math.pi * i / adet + rng.uniform(-0.3, 0.3)
            b = boy * rng.uniform(0.6, 1.15)
            o.rotation_euler = (0, 0, a)
            o.scale = (b, b * (1 if rng.random() < 0.5 else -1), b)
            o.location = [float(q) for q in merkez(a, ic * rng.uniform(0.85, 1.2))]
            a0 = max(k0, sinir[0])
            gorunur(o, a0 + 1, min(k1, sinir[1]) + 1)

    for ad, tekerler, adimlar in (("on_drift", ("arka_sol",), 6), ("on_drift2", ("arka_sag",), 6), ("takla", ("on_sol",), 0), ("halka", ("arka_sol", "arka_sag"), 14)):
        p = next(q for q in P if q["ad"] == ad)
        for no in range(adimlar):
            k = p["k0"] + 6 + no * 7
            if k >= p["k1"]:
                break
            for t in tekerler:
                a0 = poz["yon"][k]
                lx, ly, _ = arac.t[t]
                m = np.array([poz["x"][k] + math.cos(a0) * lx - math.sin(a0) * ly, poz["y"][k] + math.sin(a0) * lx + math.cos(a0) * ly, poz["z"][k] + 0.25])
                yuk = np.array([0, 0, 1.0])
                yan = np.array([-math.sin(a0), math.cos(a0), 0])
                patla(lambda a, r, m=m, yan=yan: m + (np.array([math.cos(a0), math.sin(a0), 0]) * math.cos(a) + yuk * abs(math.sin(a))) * r, k, k + 4, 0.55, 5, 0.55, (p["k0"], p["k1"]))
    for ad, vb, son in (("kod", 38.0, 48), ("final", 66.0, 74)):
        y, m = yazilar[ad], metin[ad]
        k = round(kg.vurus_kare(vb))
        eks = np.array([-math.sin(y["yon"]), math.cos(y["yon"]), 0])
        orta = np.array([y["x"], y["y"], y["z"] + m["z"] + m["boy"] * 0.36]) + np.array([math.cos(y["yon"]), math.sin(y["yon"]), 0]) * 0.3
        for no in range(3):
            patla(lambda a, r: orta + eks * math.cos(a) * y["en"] * 0.47 * r + np.array([0, 0, math.sin(a) * m["boy"] * 0.66 * r]), k + no * 5, k + no * 5 + 4, m["boy"] * 0.52, 12, 1.0, (k, round(kg.vurus_kare(son))))


def halka_efekt(yer, vurus, son, renk, buyuk, kol):
    k0 = round(kg.vurus_kare(vurus))
    n, v, f = 96, [], []
    for a in np.linspace(0, 2 * math.pi, n, endpoint=False):
        c, s = math.cos(a), math.sin(a)
        v += [(c * 0.90, s * 0.90, 0), (c, s, 0.03), (c * 1.01, s * 1.01, 0)]
    for a in range(n):
        b = (a + 1) % n
        f += [(a * 3, b * 3, b * 3 + 1, a * 3 + 1), (a * 3 + 1, b * 3 + 1, b * 3 + 2, a * 3 + 2)]
    ag = bpy.data.meshes.new("halka")
    ag.from_pydata(v, [], f)
    m = isikli("halka", renk, 1.0)
    ag.materials.append(m)
    o = bpy.data.objects.new("halka", ag)
    kol.objects.link(o)
    gizli_isik(o)
    o.location = yer
    u = np.clip((np.arange(kg.KARE) - k0) / 26.0, 0, 1)
    r = 0.6 + buyuk * kg.cikis(u, 3)
    cizelge(o, "scale", np.stack([r, r, 1 + 0 * u], 1))
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    for kare, guc, al in ((k0 + 1, 4, 0.9), (k0 + 12, 2.2, 0.6), (k0 + 26, 0, 0)):
        b.inputs["Emission Strength"].default_value = guc
        b.inputs["Emission Strength"].keyframe_insert("default_value", frame=kare)
        b.inputs["Alpha"].default_value = al
        b.inputs["Alpha"].keyframe_insert("default_value", frame=kare)
    gorunur(o, max(1, k0), min(k0 + 27, son))


def kivilcim(noktalar, k0, adet, hiz, omur, yol, kol, mal, sinir, yon=None):
    ag = bpy.data.meshes.new("kivilcim")
    w = 0.006
    ag.from_pydata([(-0.05, 0, 0), (0, w, 0), (0, 0, w), (0, -w, 0), (0, 0, -w), (0.05, 0, 0)], [], [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (5, 2, 1), (5, 3, 2), (5, 4, 3), (5, 1, 4)])
    ag.materials.append(mal)
    for i in range(adet):
        p = np.array(noktalar[i % len(noktalar)], float) + rng.normal(0, 0.05, 3)
        if yon is None:
            a, e = rng.uniform(0, 6.283), rng.uniform(0.15, 1.3)
            h = np.array([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)]) * rng.uniform(0.4, 1) * hiz
        else:
            h = (np.array(yon) + rng.normal(0, 0.28, 3)) * rng.uniform(0.5, 1) * hiz
            h[2] = abs(h[2])
        bas = max(k0 + int(rng.uniform(0, 5)), sinir[0])
        son = min(int(omur * rng.uniform(0.55, 1)), sinir[1] - bas - 1)
        if son < 4:
            continue
        t = np.arange(son + 1) / 60.0
        c = (1 - np.exp(-1.5 * t)) / 1.5
        yer = p + h * c[:, None]
        yer[:, 2] -= 4.9 * t * t
        u, _ = yol.yerel(yer[:, 0], yer[:, 1])
        taban = yol.z(u) + 0.02
        yer[:, 2] = np.where(yer[:, 2] < taban, taban + (taban - yer[:, 2]) * 0.25, yer[:, 2])
        o = bpy.data.objects.new("kiv", ag)
        kol.objects.link(o)
        o.rotation_mode = "QUATERNION"
        for j in range(0, son + 1, 3):
            j2 = min(j + 1, son)
            d = Vector(yer[j2] - yer[max(0, j2 - 1)])
            o.location = yer[j]
            o.rotation_quaternion = d.to_track_quat("X", "Z")
            q = 1 - j / son
            o.scale = (max(0.05, q) * (1 + min(3, d.length * 14)), max(0.05, q), max(0.05, q))
            for yl in ("location", "rotation_quaternion", "scale"):
                o.keyframe_insert(yl, frame=bas + 1 + j)
        gorunur(o, bas + 1, bas + 1 + son)


def efektler(P, poz, arac, yol, K, yazilar, metin, kam, kol):
    D = Duman(kol, kam)
    dumanlar(P, poz, arac, yol, K, D)
    for ad in ("birikim", "gecis", "patinaj"):
        perde(P, K, D, ad, True)
    for ad in ("etiket", "kod", "final"):
        perde(P, K, D, ad, False, 12)
    simsekler(P, poz, arac, yazilar, metin, kam, kol)
    sicak = isikli("kivilcim_sicak", (1.0, 0.40, 0.08), 20)
    beyaz = isikli("kivilcim_beyaz", (1.0, 0.82, 0.62), 16)
    for ad, vb, son in (("kod", 38, 48), ("final", 66, 74)):
        y, m = yazilar[ad], metin[ad]
        i = round(kg.vurus_kare(vb))
        halka_efekt((poz["x"][i], poz["y"][i], poz["z"][i] + 0.05), vb, round(kg.vurus_kare(son)), (1.0, 0.93, 0.90), 9, kol)
        eks = np.array([-math.sin(y["yon"]), math.cos(y["yon"]), 0])
        nok = [np.array([y["x"], y["y"], y["z"] + m["z"]]) + eks * a * y["en"] for a in np.linspace(-0.45, 0.45, 12)]
        kivilcim(nok, i, 60, 8.0, 56, yol, kol, beyaz, (i, round(kg.vurus_kare(son))))
        for t0, x in m["konan"]:
            for q in range(3):
                bas = np.array([y["x"], y["y"], y["z"] + m["z"] + 0.1]) + eks * (x + rng.uniform(-0.4, 0.4)) + np.array([math.cos(y["yon"]), math.sin(y["yon"]), 0]) * 0.4
                hv = eks * rng.uniform(-1.6, 1.6) + np.array([0, 0, rng.uniform(0.1, 0.7)])
                D.koy("duman", int(t0), 34, (int(t0), round(kg.vurus_kare(son))), lambda t, bas=bas, hv=hv: bas + hv * (1 - math.exp(-3 * t)) / 3, lambda t: 0.22 + 0.95 * (1 - math.exp(-4 * t)), lambda s: 0.45 * (1 - s) ** 1.6)
    for ad in ("birikim", "patinaj", "jant_sag"):
        p = next(q for q in P if q["ad"] == ad)
        on = ad == "jant_sag"
        for k in range(p["k0"] + 4, p["k1"] - 8, 13):
            a = poz["yon"][k]
            c, s = math.cos(a), math.sin(a)
            nok = []
            for t in (("on_sag",) if on else ("arka_sol", "arka_sag")):
                lx, ly, _ = arac.t[t]
                nok.append((poz["x"][k] + c * (lx - 0.12) - s * ly, poz["y"][k] + s * (lx - 0.12) + c * ly, poz["z"][k] + 0.05))
            kivilcim(nok, k, 14, 8.5, 32, yol, kol, sicak, (p["k0"], p["k1"]), (-c, -s, 0.42))
    yaz(f"duman parçası: {D.adet}, efekt nesnesi {len(kol.objects)}")
