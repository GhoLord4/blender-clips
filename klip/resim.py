import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import *
from arac import arac_kur

GEN = int(os.environ.get("GEN", "1920"))
ORNEK = int(os.environ.get("ORNEK", "110"))
ACI = os.environ.get("ACI", "hepsi")
MAVI, MOR, PEMBE = np.array([0.02, 0.50, 1.0]), np.array([0.26, 0.07, 1.0]), np.array([1.0, 0.05, 0.42])
KAIDE = 0.16

ACILAR = {
    "1": dict(yon=-128, yer=(0.0, -9.6, 0.86), hedef=(0.10, 0, 0.98), mm=47, f=4.0),
    "2": dict(yon=-128, yer=(-2.6, -6.4, 0.66), hedef=(-0.75, -1.5, 0.80), mm=52, f=3.2),
    "3": dict(yon=52, yer=(0.3, -9.4, 1.02), hedef=(0.05, 0, 0.96), mm=46, f=4.0),
}


def gecis(t):
    t = float(np.clip(t, 0, 1)) * 2
    c = MAVI + (MOR - MAVI) * t if t < 1 else MOR + (PEMBE - MOR) * (t - 1)
    return tuple(float(x) for x in c)


def isik_malzeme(ad, renk, guc):
    m, ag, b = yeni_malzeme(ad)
    ag.nodes.remove(b)
    e = ag.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value, e.inputs[1].default_value = (*renk, 1), guc
    ag.links.new(e.outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return m


def nesne(ad, v, f, mal, kol, puruzsuz=False):
    a = bpy.data.meshes.new(ad)
    a.from_pydata(v, [], f)
    if puruzsuz:
        a.shade_smooth()
    a.materials.append(mal)
    o = bpy.data.objects.new(ad, a)
    kol.objects.link(o)
    return o


def silindir(ad, r, z0, z1, mal, kol, n=160, kapak=True):
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    v = [(r * math.cos(x), r * math.sin(x), z) for z in (z0, z1) for x in a]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if kapak:
        f.append(tuple(range(n, 2 * n)))
    return nesne(ad, v, f, mal, kol)


def kutu(ad, orta, boy, mal, kol):
    x, y, z = orta
    a, b, c = (q / 2 for q in boy)
    v = [(x + i * a, y + j * b, z + k * c) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    return nesne(ad, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mal, kol)


def halka(r, kalin, yer, kol):
    n, k = 180, 10
    dilim = 30
    for d in range(dilim):
        v, f = [], []
        a = np.linspace(2 * math.pi * d / dilim, 2 * math.pi * (d + 1) / dilim, n // dilim + 1)
        for x in a:
            for y in np.linspace(0, 2 * math.pi, k, endpoint=False):
                q = r + kalin * math.cos(y)
                v.append((yer[0] + q * math.cos(x), yer[1] + kalin * math.sin(y), yer[2] + q * math.sin(x)))
        for i in range(len(a) - 1):
            for j in range(k):
                f.append((i * k + j, (i + 1) * k + j, (i + 1) * k + (j + 1) % k, i * k + (j + 1) % k))
        orta = (a[0] + a[-1]) / 2
        nesne("halka", v, f, isik_malzeme("halka", gecis(0.5 + 0.5 * math.cos(orta)), 11), kol, True)


def petek(z, kol):
    s, en = 1.05, 0.045
    mal = isik_malzeme("petek", (0.86, 0.93, 1.0), 9)
    kenar = set()
    for i in range(-6, 7):
        for j in range(-6, 7):
            x, y = s * 1.5 * i, s * math.sqrt(3) * (j + 0.5 * (i % 2))
            if abs(x) > 7.5 or abs(y) > 5.5:
                continue
            p = [(round(x + s * math.cos(math.pi / 3 * q), 3), round(y + s * math.sin(math.pi / 3 * q), 3)) for q in range(6)]
            for q in range(6):
                kenar.add(tuple(sorted((p[q], p[(q + 1) % 6]))))
    v, f = [], []
    for a, b in sorted(kenar):
        d = np.array(b) - np.array(a)
        d /= max(1e-6, np.linalg.norm(d))
        n = np.array([-d[1], d[0]]) * en
        k = len(v)
        v += [(*(np.array(a) - n), z), (*(np.array(b) - n), z), (*(np.array(b) + n), z), (*(np.array(a) + n), z)]
        f.append((k, k + 1, k + 2, k + 3))
    nesne("petek", v, f, mal, kol)


def alan(yer, hedef, boy, renk, guc, kol):
    L = bpy.data.lights.new("alan", "AREA")
    L.shape, L.size, L.size_y, L.energy, L.color = "RECTANGLE", boy[0], boy[1], guc, renk
    o = bpy.data.objects.new("alan", L)
    kol.objects.link(o)
    o.location = yer
    o.rotation_euler = (Vector(hedef) - Vector(yer)).to_track_quat("-Z", "Y").to_euler()
    o.visible_camera = False
    return o


def salon(kol):
    m, ag, b = yeni_malzeme("yer")
    b.inputs["Base Color"].default_value = (0.012, 0.012, 0.018, 1)
    b.inputs["Specular IOR Level"].default_value = 0.6
    n = ag.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 1.4, 5
    yer = ag.nodes.new("ShaderNodeNewGeometry")
    ag.links.new(yer.outputs["Position"], n.inputs["Vector"])
    ag.links.new(matematik(ag, "ADD", matematik(ag, "MULTIPLY", n.outputs[0], 0.16), 0.03), b.inputs["Roughness"])
    nesne("yer", [(-30, -20, 0), (30, -20, 0), (30, 8.5, 0), (-30, 8.5, 0)], [(0, 1, 2, 3)], m, kol)
    d, _, b = yeni_malzeme("duvar")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.20, 0.20, 0.24, 1), 0.7
    nesne("duvar", [(-30, 8.2, 0), (30, 8.2, 0), (30, 8.2, 16), (-30, 8.2, 16)], [(0, 1, 2, 3)], d, kol)
    k, _, b = yeni_malzeme("kaide")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.018, 0.018, 0.024, 1), 0.16
    b.inputs["Coat Weight"].default_value = 0.5
    silindir("kaide", 3.75, 0, KAIDE, k, kol)
    silindir("kaide_isik", 3.765, 0.055, 0.10, isik_malzeme("kaide_isik", (0.80, 0.72, 1.0), 7), kol, kapak=False)
    halka(3.45, 0.05, (0, 5.4, 2.35), kol)
    for x in np.arange(-13.2, 13.3, 0.6):
        if abs(x) < 4.3:
            continue
        t = (x + 13.2) / 26.4
        sol = 1 - 0.55 * (abs(x) - 4.3) / 9
        kutu("cubuk", (x, 8.1, 2.9), (0.05, 0.05, 4.9), isik_malzeme("cubuk", gecis(t), 5.0 * sol), kol)
    petek(4.7, kol)
    alan((-6.5, -3.2, 2.6), (-0.6, 0, 0.7), (3.2, 2.2), (0.10, 0.52, 1.0), 520, kol)
    alan((6.2, -2.4, 2.3), (0.6, 0, 0.7), (3.0, 2.0), (1.0, 0.10, 0.50), 480, kol)
    alan((0, -5.8, 4.3), (0, -0.4, 0.7), (4.5, 1.6), (1.0, 0.97, 0.95), 260, kol)
    alan((-4.0, 4.6, 3.6), (0, 0, 0.9), (2.6, 1.2), (0.35, 0.20, 1.0), 420, kol)
    alan((4.0, 4.6, 3.6), (0, 0, 0.9), (2.6, 1.2), (1.0, 0.16, 0.70), 420, kol)
    alan((-8.0, 6.6, 0.4), (-8.5, 8.2, 3.6), (7.0, 0.6), gecis(0.05), 420, kol)
    alan((8.0, 6.6, 0.4), (8.5, 8.2, 3.6), (7.0, 0.6), gecis(0.95), 420, kol)
    alan((0, 6.8, 0.4), (0, 8.2, 3.2), (6.0, 0.6), gecis(0.5), 360, kol)


def ayar():
    s = bpy.context.scene
    r, c = s.render, s.cycles
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = GEN, GEN * 9 // 16, 100
    r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "PNG", "RGB", "16"
    r.use_persistent_data = True
    c.device, c.samples = "CPU", ORNEK
    c.use_adaptive_sampling, c.adaptive_threshold, c.adaptive_min_samples = True, 0.02, 24
    c.use_denoising, c.denoiser, c.denoising_input_passes = True, "OPENIMAGEDENOISE", "RGB_ALBEDO_NORMAL"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.transparent_max_bounces = 8, 3, 6, 4, 12
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect, c.sample_clamp_direct = 6.0, 30.0
    c.use_light_tree = True
    v = s.view_settings
    v.view_transform = "AgX"
    try:
        v.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    v.exposure = 0.0
    w = bpy.data.worlds.new("bos")
    s.world = w
    w.use_nodes = True
    next(n for n in w.node_tree.nodes if n.type == "BACKGROUND").inputs[0].default_value = (0.004, 0.005, 0.012, 1)


def izgara(dosya):
    im = bpy.data.images.load(dosya)
    w, h = im.size
    v = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(v)
    v = v.reshape(h, w, 4)[::-1, :, :3]
    bpy.data.images.remove(im)
    return "\n".join("      " + " ".join("%02x%02x%02x" % tuple(int(255 * min(1, x)) for x in v[a * h // 6:(a + 1) * h // 6, b * w // 10:(b + 1) * w // 10].mean((0, 1))) for b in range(10)) for a in range(6))


def ana():
    temizle()
    with open(os.path.join(KOK, "sahne.json"), encoding="utf-8") as f:
        veri = json.load(f)
    if veri.get("hata"):
        raise RuntimeError(veri["hata"])
    kol, kol_a = koleksiyon("salon"), koleksiyon("arac_kol")
    arac, kok, sase, donen, _ = arac_kur(veri, kol_a)
    salon(kol)
    ayar()
    s = bpy.context.scene
    kok.location = (0, 0, KAIDE)
    for no, (ad, (mil, d)) in enumerate(donen.items()):
        d.rotation_euler = (0, 0.35 + no * 0.5, 0)
        if ad.startswith("on"):
            mil.rotation_euler = (0, 0, math.radians(-20))
    for y in (1, -1):
        L = bpy.data.lights.new("far", "SPOT")
        L.energy, L.spot_size, L.spot_blend, L.shadow_soft_size, L.color = 70, 0.9, 0.8, 0.05, (0.92, 0.96, 1.0)
        o = bpy.data.objects.new("far", L)
        kol_a.objects.link(o)
        o.parent = sase
        o.location = (arac.boy / 2 + 0.08, y * arac.en * 0.34, arac.yuk * 0.46)
        o.rotation_euler = (0, math.radians(-80), 0)
    c = bpy.data.cameras.new("kamera")
    c.sensor_width, c.clip_start = 36, 0.05
    k = bpy.data.objects.new("kamera", c)
    kol.objects.link(k)
    s.camera = k
    c.dof.use_dof, c.dof.aperture_blades = True, 0
    os.makedirs(CIKTI, exist_ok=True)
    for ad in ACILAR if ACI == "hepsi" else [ACI]:
        a = ACILAR[ad]
        kok.rotation_euler = (0, 0, math.radians(a["yon"]))
        for t, (mil, _) in donen.items():
            if t.startswith("on"):
                mil.rotation_euler = (0, 0, math.radians(-20 if a["yon"] < 0 else 12))
        k.location = a["yer"]
        k.rotation_euler = (Vector(a["hedef"]) - Vector(a["yer"])).to_track_quat("-Z", "Y").to_euler()
        yon = math.radians(a["yon"] if a["yon"] < 0 else a["yon"] + 180)
        burun = Vector((math.cos(yon) * arac.boy * 0.42, math.sin(yon) * arac.boy * 0.42, 0.8))
        c.lens, c.dof.aperture_fstop, c.dof.focus_distance = a["mm"], a["f"], (burun - Vector(a["yer"])).length
        s.render.filepath = os.path.join(CIKTI, f"resim_{ad}.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        yaz(f"resim {ad}: {time.time() - t0:.0f} sn\n{izgara(s.render.filepath)}")
    with open(os.path.join(CIKTI, "klip_resim.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(notlar))


if __name__ == "__main__":
    ana()
