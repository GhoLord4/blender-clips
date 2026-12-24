import json
import math
import os
import re
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurgu as kg

BASLA = time.time()
KOK = os.path.abspath(os.environ.get("GIRDI", "out"))
CIKTI = os.path.abspath(os.environ.get("CIKTI", "render"))
KOD = os.environ.get("KOD", "GHOLORD4").strip() or "GHOLORD4"
notlar = []
rng = np.random.default_rng(11)


def yaz(s):
    satir = f"[{time.time() - BASLA:6.1f} sn] {s}"
    print(satir, flush=True)
    notlar.append(satir)


def temizle():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.fps = kg.FPS
    s.frame_start, s.frame_end = 1, kg.KARE
    s.unit_settings.system = "METRIC"
    return s


def koleksiyon(ad):
    c = bpy.data.collections.new(ad)
    bpy.context.scene.collection.children.link(c)
    return c


def bos(ad, kol, ust=None):
    o = bpy.data.objects.new(ad, None)
    kol.objects.link(o)
    o.rotation_mode = "XYZ"
    if ust:
        o.parent = ust
    return o


def eylem_ac(sahip):
    if sahip.animation_data is None:
        sahip.animation_data_create()
    if sahip.animation_data.action is None:
        sahip.animation_data.action = bpy.data.actions.new(sahip.name)


def cizelge(sahip, yol, degerler, dogrusal=True):
    d = np.asarray(degerler, float)
    if d.ndim == 1:
        d = d[:, None]
        tekli = True
    else:
        tekli = False
    son = d[-1]
    setattr(sahip, yol, float(son[0]) if tekli else [float(x) for x in son])
    eylem_ac(sahip)
    sahip.keyframe_insert(yol, frame=1)
    eylem = sahip.animation_data.action
    kareler = np.arange(1, len(d) + 1, dtype=float)
    for i in range(d.shape[1]):
        fc = eylem.fcurves.find(yol, index=i)
        n = len(d)
        fc.keyframe_points.add(n - len(fc.keyframe_points))
        co = np.empty(n * 2)
        co[0::2], co[1::2] = kareler, d[:, i]
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", [1 if dogrusal else 0] * n)
        fc.update()


def gorunur(o, bas, son):
    eylem_ac(o)
    for kare, gizli in ((1, bas > 1), (bas, False), (son, True)):
        if kare < 1 or kare > kg.KARE + 1:
            continue
        o.hide_render = gizli
        o.keyframe_insert("hide_render", frame=kare)
    for fc in o.animation_data.action.fcurves:
        if fc.data_path == "hide_render":
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"


def glb(dosya):
    once = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(KOK, dosya))
    return [o for o in bpy.data.objects if o not in once]


def resim(ad, renkli):
    if not ad:
        return None
    yol = os.path.join(KOK, ad)
    if not os.path.exists(yol):
        return None
    im = bpy.data.images.load(yol, check_existing=True)
    im.colorspace_settings.name = "sRGB" if renkli else "Non-Color"
    im.alpha_mode = "CHANNEL_PACKED"
    return im


def yeni_malzeme(ad):
    m = bpy.data.materials.new(ad)
    m.use_nodes = True
    ag = m.node_tree
    bsdf = next(n for n in ag.nodes if n.type == "BSDF_PRINCIPLED")
    return m, ag, bsdf


def dokunode(ag, im):
    n = ag.nodes.new("ShaderNodeTexImage")
    n.image = im
    return n


def matematik(ag, islem, a, b=None, c=None):
    n = ag.nodes.new("ShaderNodeMath")
    n.operation = islem
    n.use_clamp = islem in ("MULTIPLY_ADD", "SUBTRACT", "ADD")
    for i, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = x
        else:
            ag.links.new(x, n.inputs[i])
    return n.outputs[0]


def aralik(ag, deger, a, b, ters=False):
    n = ag.nodes.new("ShaderNodeMapRange")
    n.interpolation_type = "SMOOTHSTEP"
    ag.links.new(deger, n.inputs["Value"])
    n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b
    n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = (1, 0) if ters else (0, 1)
    return n.outputs["Result"]


def renk_karis(ag, oran, a, b, tur="MIX"):
    n = ag.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = tur
    for soket, x in ((n.inputs[0], oran), (n.inputs[6], a), (n.inputs[7], b)):
        if isinstance(x, (int, float)):
            soket.default_value = x
        elif isinstance(x, (list, tuple)):
            soket.default_value = (*x[:3], 1)
        else:
            ag.links.new(x, soket)
    return n.outputs[2]


def normal_bagla(ag, bsdf, im, guc=1.0, kaynak=None):
    kaynak = kaynak or dokunode(ag, im).outputs["Color"]
    ayir = ag.nodes.new("ShaderNodeSeparateColor")
    ag.links.new(kaynak, ayir.inputs[0])
    ters = matematik(ag, "SUBTRACT", 1.0, ayir.outputs[1])
    birles = ag.nodes.new("ShaderNodeCombineColor")
    ag.links.new(ayir.outputs[0], birles.inputs[0])
    ag.links.new(ters, birles.inputs[1])
    ag.links.new(ayir.outputs[2], birles.inputs[2])
    n = ag.nodes.new("ShaderNodeNormalMap")
    n.inputs["Strength"].default_value = guc
    ag.links.new(birles.outputs[0], n.inputs["Color"])
    ag.links.new(n.outputs[0], bsdf.inputs["Normal"])


PAKET = {
    "SpecularMasks": (2, 1, None), "Specular": (2, 1, None), "PackedTexture": (2, 1, None),
    "ORM": (1, 2, 0), "Main_ORM": (1, 2, 0), "Base_ORM": (1, 2, 0),
    "MRO": (1, 0, 2), "MRAE": (1, 0, 2), "SRO": (1, None, 2), "SRM": (1, 2, None),
}


def paket_bagla(ag, bsdf, doku):
    im = resim(doku.get("paket"), False)
    if not im:
        return None, None
    t = dokunode(ag, im)
    ayir = ag.nodes.new("ShaderNodeSeparateColor")
    ag.links.new(t.outputs["Color"], ayir.inputs[0])
    puruz, metal, _ = PAKET.get(doku.get("paket_ad"), (1, 2, None))
    p = ayir.outputs[puruz]
    ag.links.new(p, bsdf.inputs["Roughness"])
    m = None
    if metal is not None:
        m = ayir.outputs[metal]
        ag.links.new(m, bsdf.inputs["Metallic"])
    return p, m


def harita_malzeme(yol, bilgi, depo):
    if yol in depo:
        return depo[yol]
    j = bilgi.get(yol) or {}
    m, ag, bsdf = yeni_malzeme((j.get("ad") or "bos")[:50])
    depo[yol] = m
    doku = j.get("doku") or {}
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    im = resim(doku.get("renk"), True)
    karisim = j.get("karisim", "")
    if im:
        t = dokunode(ag, im)
        ag.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        if "Masked" in karisim:
            a = matematik(ag, "GREATER_THAN", t.outputs["Alpha"], 0.35)
            ag.links.new(a, bsdf.inputs["Alpha"])
    else:
        renk = (0.32, 0.31, 0.29)
        for ad, v in (j.get("renkler") or {}).items():
            if re.search(r"color|colour|tint|albedo", ad, re.I) and not re.search(r"emis|edge|fresnel|spec", ad, re.I):
                renk = [min(1, max(0, float(x))) for x in v[:3]]
                break
        bsdf.inputs["Base Color"].default_value = (*renk, 1)
    paket_bagla(ag, bsdf, doku)
    nim = resim(doku.get("normal"), False)
    if nim:
        normal_bagla(ag, bsdf, nim, 0.8)
    if re.search("Translucent|Additive|Modulate", karisim):
        bsdf.inputs["Alpha"].default_value = 0.35
        bsdf.inputs["Roughness"].default_value = 0.08
    eim = resim(doku.get("isik"), True)
    if eim:
        e = dokunode(ag, eim)
        ag.links.new(e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 1.5
    return m


KATMAN = [
    (r"visibility", None, 0),
    (r"biome[ab]_|biomed_", (0.092, 0.165, 0.014), 1),
    (r"snow|frost|\bice|winter", (0.78, 0.84, 0.93), 0),
    (r"bluebell", (0.10, 0.17, 0.42), 1),
    (r"farm|wheat|yellow|autumn", (0.20, 0.27, 0.02), 1),
    (r"grass|meadow|moss|fairway|green|lawn|field", (0.085, 0.19, 0.016), 1),
    (r"sand|beach|desert|salt", (0.62, 0.46, 0.24), 0),
    (r"asphalt|road|street|concrete", (0.055, 0.055, 0.06), 0),
    (r"rock|cliff|stone|scree|gravel", (0.27, 0.24, 0.21), 0),
    (r"dirt|mud|soil|forest|path|trail|ground", (0.20, 0.125, 0.062), 0),
]


def katman_renk(ad, karli):
    if re.search("biomec", ad, re.I):
        return ((0.78, 0.84, 0.93), 0) if karli else ((0.115, 0.15, 0.02), 1)
    for desen, renk, cim in KATMAN:
        if re.search(desen, ad, re.I):
            return renk, cim
    return (0.10, 0.18, 0.03), 0


def arazi_kur(liste, kol, mal, karli):
    for p in liste:
        ham = np.fromfile(os.path.join(KOK, p["dosya"]), dtype=np.uint8)
        nv, ni, nk = np.frombuffer(ham[:12].tobytes(), dtype=np.int32)
        a = 12
        co = np.frombuffer(ham[a:a + nv * 12].tobytes(), dtype=np.float32)
        a += nv * 12
        ix = np.frombuffer(ham[a:a + ni * 4].tobytes(), dtype=np.int32)
        a += ni * 4
        renk, top, cim = np.zeros((nv, 3)), np.zeros(nv), np.zeros(nv)
        for k in range(nk):
            w = ham[a:a + nv] / 255.0
            a += nv
            c, c2 = katman_renk(p["katman"][k], karli)
            if c is None:
                continue
            renk += w[:, None] * np.array(c)
            top += w
            cim += w * c2
        bos_ = top < 0.02
        renk = np.where(bos_[:, None], np.array((0.10, 0.18, 0.03)), renk / np.maximum(top, 0.02)[:, None])
        cim = np.where(bos_, 0, cim / np.maximum(top, 0.02))
        ag = bpy.data.meshes.new("arazi")
        nt = ni // 3
        ag.vertices.add(nv)
        ag.vertices.foreach_set("co", co)
        ag.loops.add(ni)
        ag.loops.foreach_set("vertex_index", ix)
        ag.polygons.add(nt)
        ag.polygons.foreach_set("loop_start", np.arange(0, ni, 3, dtype=np.int32))
        ag.update(calc_edges=True)
        ag.shade_smooth()
        oz = ag.color_attributes.new("renk", "FLOAT_COLOR", "POINT")
        oz.data.foreach_set("color", np.concatenate([renk, np.ones((nv, 1))], 1).astype(np.float32).ravel())
        oz = ag.attributes.new("cim", "FLOAT", "POINT")
        oz.data.foreach_set("value", cim.astype(np.float32))
        ag.materials.append(mal)
        kol.objects.link(bpy.data.objects.new("arazi", ag))


def arazi_malzeme(boyali=False):
    m, ag, bsdf = yeni_malzeme("arazi")
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Specular IOR Level"].default_value = 0.2
    geo = ag.nodes.new("ShaderNodeNewGeometry")

    def gurultu(olcek, ayrinti):
        n = ag.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = olcek, ayrinti
        ag.links.new(geo.outputs["Position"], n.inputs["Vector"])
        return n.outputs[0]

    def carp(renk, deger, a, b):
        g = aralik(ag, deger, 0.3, 0.7)
        return renk_karis(ag, 1.0, renk, renk_karis(ag, g, (a, a, a), (b, b, b)), "MULTIPLY")

    if boyali:
        oz = ag.nodes.new("ShaderNodeVertexColor")
        oz.layer_name = "renk"
        zemin = carp(carp(oz.outputs[0], gurultu(0.09, 3), 0.84, 1.16), gurultu(2.6, 5), 0.82, 1.14)
    else:
        zemin = renk_karis(ag, aralik(ag, gurultu(0.11, 3), 0.35, 0.65), (0.085, 0.235, 0.028), (0.19, 0.33, 0.042))
        zemin = carp(zemin, gurultu(3.4, 4), 0.7, 1.1)
    kaya = renk_karis(ag, aralik(ag, gurultu(0.7, 6), 0.35, 0.65), (0.21, 0.185, 0.165), (0.35, 0.31, 0.28))
    ayir = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(geo.outputs["Normal"], ayir.inputs[0])
    ag.links.new(renk_karis(ag, aralik(ag, ayir.outputs[2], 0.6, 0.76, ters=True), zemin, kaya), bsdf.inputs["Base Color"])
    b = ag.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = 0.3, 0.05
    ag.links.new(gurultu(7, 5), b.inputs["Height"])
    ag.links.new(b.outputs[0], bsdf.inputs["Normal"])
    return m


def vista_malzeme():
    m, ag, bsdf = yeni_malzeme("vista")
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    geo = ag.nodes.new("ShaderNodeNewGeometry")
    ayir, yer = ag.nodes.new("ShaderNodeSeparateXYZ"), ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(geo.outputs["Normal"], ayir.inputs[0])
    ag.links.new(geo.outputs["Position"], yer.inputs[0])
    kaya = renk_karis(ag, aralik(ag, ayir.outputs[2], 0.45, 0.8), (0.23, 0.24, 0.27), (0.30, 0.36, 0.26))
    kar = matematik(ag, "MULTIPLY", aralik(ag, yer.outputs[2], 60, 170), aralik(ag, ayir.outputs[2], 0.35, 0.65))
    renk = renk_karis(ag, kar, kaya, (0.80, 0.86, 0.94))
    kam = ag.nodes.new("ShaderNodeCameraData")
    ag.links.new(renk_karis(ag, matematik(ag, "MULTIPLY", aralik(ag, kam.outputs[2], 200, 1800), 0.62), renk, (0.52, 0.68, 0.88)), bsdf.inputs["Base Color"])
    return m


def sayi(j, ad, yoksa):
    try:
        x = float((j.get("sayilar") or {}).get(ad, yoksa))
        return x if math.isfinite(x) else yoksa
    except (TypeError, ValueError):
        return yoksa


def param_renk(j, ad, yoksa):
    v = (j.get("renkler") or {}).get(ad)
    try:
        c = [float(x) for x in v[:3]]
        return c if all(math.isfinite(x) for x in c) else yoksa
    except (TypeError, ValueError):
        return yoksa


def kanallar(ag, im):
    t = dokunode(ag, im)
    ayir = ag.nodes.new("ShaderNodeSeparateColor")
    ag.links.new(t.outputs["Color"], ayir.inputs[0])
    return ayir.outputs[0], ayir.outputs[1], ayir.outputs[2], t.outputs["Alpha"]


def on_mu(ag):
    k = ag.nodes.new("ShaderNodeTexCoord")
    ayir = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(k.outputs["Object"], ayir.inputs[0])
    return matematik(ag, "GREATER_THAN", ayir.outputs[0], 0.0)


def boya_malzeme(ag, bsdf, j, boya):
    renk = boya or param_renk(j, "BaseColor", [0.3, 0.3, 0.3])
    kat = ag.nodes.new("ShaderNodeLayerWeight")
    kat.inputs[0].default_value = 0.35
    koyu = [x * 0.42 for x in renk]
    acik = [min(1, x * 1.12 + 0.004) for x in renk]
    ag.links.new(renk_karis(ag, kat.outputs[1], acik, koyu), bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = sayi(j, "Metallic_TeamColor", 0.7) * 0.75
    bsdf.inputs["Roughness"].default_value = sayi(j, "Rough_TeamColor", 0.4) * 0.85
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.03
    bsdf.inputs["Coat IOR"].default_value = 1.6


def sase_malzeme(ag, bsdf, j, tum):
    im = resim(tum.get("BaseColor") or tum.get("PM_Diffuse"), True)
    renk = dokunode(ag, im).outputs["Color"] if im else None
    paket = resim(tum.get("ChassisTextures"), False)
    if paket:
        puruz, ao, metal, _ = kanallar(ag, paket)
        ag.links.new(puruz, bsdf.inputs["Roughness"])
        ag.links.new(metal, bsdf.inputs["Metallic"])
        if renk is not None:
            gri = ag.nodes.new("ShaderNodeCombineColor")
            for i in range(3):
                ag.links.new(ao, gri.inputs[i])
            renk = renk_karis(ag, 0.8, renk, gri.outputs[0], "MULTIPLY")
    maske = resim(tum.get("Masks"), False)
    if maske and renk is not None:
        _, _, fren, _ = kanallar(ag, maske)
        renk = renk_karis(ag, fren, renk, param_renk(j, "Brake_Color", [0.6, 0, 0]))
    if renk is not None:
        ag.links.new(renk, bsdf.inputs["Base Color"])
    nim = resim(tum.get("Normal") or tum.get("PM_Normals"), False)
    if nim:
        normal_bagla(ag, bsdf, nim, 0.9)
    eim = resim(tum.get("EmissiveMasks"), False)
    if eim:
        a, b, c, _ = kanallar(ag, eim)
        guc = matematik(ag, "MAXIMUM", matematik(ag, "MAXIMUM", a, b), c)
        ag.links.new(renk_karis(ag, on_mu(ag), (1.0, 0.03, 0.015), (0.80, 0.93, 1.0)), bsdf.inputs["Emission Color"])
        ag.links.new(matematik(ag, "MULTIPLY", guc, 9.0), bsdf.inputs["Emission Strength"])


def ic_malzeme(ag, bsdf, tum):
    im = resim(tum.get("BaseColor") or tum.get("PM_Diffuse"), True)
    if im:
        ag.links.new(dokunode(ag, im).outputs["Color"], bsdf.inputs["Base Color"])
    paket = resim(tum.get("InteriorTextures"), False)
    if paket:
        metal, puruz, _, _ = kanallar(ag, paket)
        ag.links.new(puruz, bsdf.inputs["Roughness"])
        ag.links.new(metal, bsdf.inputs["Metallic"])
    nim = resim(tum.get("Normal") or tum.get("PM_Normals"), False)
    if nim:
        normal_bagla(ag, bsdf, nim, 0.8)


def cikartma_malzeme(ag, bsdf, tum):
    im = resim(tum.get("Albedo") or tum.get("PM_Diffuse"), True)
    if im:
        t = dokunode(ag, im)
        ag.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        ag.links.new(matematik(ag, "GREATER_THAN", t.outputs["Alpha"], 0.4), bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.35


def mercek_malzeme(ag, m):
    cik = next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL")
    seffaf = ag.nodes.new("ShaderNodeBsdfTransparent")
    ag.links.new(renk_karis(ag, on_mu(ag), (0.62, 0.02, 0.015), (0.93, 0.95, 0.97)), seffaf.inputs[0])
    parlak = ag.nodes.new("ShaderNodeBsdfAnisotropic")
    parlak.inputs["Roughness"].default_value = 0.02
    fr = ag.nodes.new("ShaderNodeFresnel")
    fr.inputs[0].default_value = 1.5
    kar = ag.nodes.new("ShaderNodeMixShader")
    ag.links.new(fr.outputs[0], kar.inputs[0])
    ag.links.new(seffaf.outputs[0], kar.inputs[1])
    ag.links.new(parlak.outputs[0], kar.inputs[2])
    ag.links.new(kar.outputs[0], cik.inputs[0])


def jant_malzeme(ag, bsdf, j, tum):
    oz = ag.nodes.new("ShaderNodeAttribute")
    oz.attribute_name = "lastik"
    lastik = oz.outputs["Fac"]
    renk, puruz, metal = param_renk(j, "Rim_ColorBase", [0.5, 0.5, 0.5]), sayi(j, "Rim_RoughnessBase", 0.3), sayi(j, "Rim_MetallicBase", 1.0)
    mim = resim(tum.get("Rim_MaskRGBA"), False)
    if mim:
        for harf_, k in zip("ABC", kanallar(ag, mim)):
            pbr = param_renk(j, f"Rim_Color{harf_}_PBR", [0, 0.4, 1])
            renk = renk_karis(ag, k, renk, param_renk(j, f"Rim_Color{harf_}", [0, 0, 0]))
            puruz = sayi_karis(ag, k, puruz, pbr[1])
            metal = sayi_karis(ag, k, metal, pbr[2])
    renk = renk_karis(ag, lastik, renk, param_renk(j, "Tire_ColorBase", [0.02, 0.02, 0.02]))
    ag.links.new(renk, bsdf.inputs["Base Color"])
    ag.links.new(sayi_karis(ag, lastik, puruz, sayi(j, "Tire_RoughnessBase", 0.7)), bsdf.inputs["Roughness"])
    ag.links.new(sayi_karis(ag, lastik, metal, sayi(j, "Tire_MetallicBase", 0.0)), bsdf.inputs["Metallic"])
    a, b = resim(tum.get("Rim_Normal"), False), resim(tum.get("Tire_Normal"), False)
    if a and b:
        normal_bagla(ag, bsdf, a, 1.0, renk_karis(ag, lastik, dokunode(ag, a).outputs["Color"], dokunode(ag, b).outputs["Color"]))
    elif a or b:
        normal_bagla(ag, bsdf, a or b, 1.0)


def sayi_karis(ag, oran, a, b):
    n = ag.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    for soket, x in ((n.inputs[0], oran), (n.inputs[2], a), (n.inputs[3], b)):
        if isinstance(x, (int, float)):
            soket.default_value = x
        else:
            ag.links.new(x, soket)
    return n.outputs[0]


def lastik_ayir(ag):
    n = len(ag.vertices)
    co = np.empty(n * 3)
    ag.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    r = np.hypot(co[:, 0], co[:, 2])
    r /= max(r.max(), 1e-6)
    w, yol = np.clip((r - 0.74) / 0.02, 0, 1), "yarıçap"
    if len(ag.color_attributes):
        ca = ag.color_attributes[0]
        v = np.empty(len(ca.data) * 4)
        ca.data.foreach_get("color", v)
        v = v.reshape(-1, 4)
        if ca.domain == "CORNER":
            ix = np.empty(len(ag.loops), dtype=np.int64)
            ag.loops.foreach_get("vertex_index", ix)
            t = np.zeros((n, 4))
            t[ix] = v
            v = t
        for k in range(4):
            if v[:, k].std() > 0.15:
                c = np.corrcoef(v[:, k], r)[0, 1]
                if abs(c) > 0.3:
                    w, yol = (v[:, k] if c > 0 else 1 - v[:, k]), f"köşe rengi {'RGBA'[k]} {c:.2f}"
                    break
    oz = ag.attributes.new("lastik", "FLOAT", "POINT")
    oz.data.foreach_set("value", w.astype(np.float32))
    return yol, float(w.mean())


def arac_malzeme(yol, yuva, bilgi, boya, teker, depo):
    anahtar = (yol, teker)
    if anahtar in depo:
        return depo[anahtar]
    j = bilgi.get(yol) or {}
    ad = f"{j.get('ad') or ''} {yuva}".strip()
    m, ag, bsdf = yeni_malzeme(("teker_" if teker else "arac_") + (j.get("ad") or yuva or "bos")[:44])
    depo[anahtar] = m
    tum = j.get("tum_dokular") or {}
    if teker and ("Rim_Normal" in tum or "Rim_MaskRGBA" in tum):
        tur = "jant"
        jant_malzeme(ag, bsdf, j, tum)
    elif not teker and "ChassisTextures" in tum:
        tur = "şase"
        sase_malzeme(ag, bsdf, j, tum)
    elif not teker and ("SkinBaseColor" in tum or "BodyTextures" in tum):
        tur = "boya"
        boya_malzeme(ag, bsdf, j, boya)
    elif "InteriorTextures" in tum:
        tur = "iç"
        ic_malzeme(ag, bsdf, tum)
    elif re.search(r"lens", ad, re.I) or "ThinTranslucent" in (j.get("golge") or ""):
        tur = "mercek"
        mercek_malzeme(ag, m)
    elif re.search(r"glass|window|windshield", ad, re.I):
        tur = "cam"
        bsdf.inputs["Base Color"].default_value = (0.006, 0.008, 0.011, 1)
        bsdf.inputs["Roughness"].default_value = 0.025
        bsdf.inputs["Specular IOR Level"].default_value = 0.7
    elif "Masked" in (j.get("karisim") or ""):
        tur = "çıkartma"
        cikartma_malzeme(ag, bsdf, tum)
    else:
        tur = "düz"
        doku = j.get("doku") or {}
        im, nim = resim(doku.get("renk"), True), resim(doku.get("normal"), False)
        if im:
            ag.links.new(dokunode(ag, im).outputs["Color"], bsdf.inputs["Base Color"])
        elif boya and re.search("body|paint", ad, re.I):
            boya_malzeme(ag, bsdf, j, boya)
        paket_bagla(ag, bsdf, doku)
        if nim:
            normal_bagla(ag, bsdf, nim, 0.9)
    yaz(f"  {ad}: {tur}")
    return m


def yuva_bul(ad, yuvalar, i):
    temiz = re.sub(r"\.\d{3}$", "", ad or "")
    for alan in ("ad", "yuva"):
        for n, y in enumerate(yuvalar):
            if temiz and y.get(alan) == temiz:
                return n
    return i if i < len(yuvalar) else None


def matris(t):
    m = Matrix(((t[0], -t[3], t[6], t[9] * 0.01), (-t[1], t[4], -t[7], -t[10] * 0.01), (t[2], -t[5], t[8], t[11] * 0.01), (0, 0, 0, 1)))
    return m


def harita_kur(veri, kol_z, kol_e, kol_u):
    h = veri.get("harita")
    if not h:
        return False
    depo, bilgi = {}, h["malzemeler"]
    arazi_m, vista_m = arazi_malzeme(True), vista_malzeme()
    arazi_m.use_fake_user = vista_m.use_fake_user = True
    ornek = {}
    sayac = 0
    for yol, md in h["modeller"].items():
        try:
            yeni = glb(md["dosya"])
        except Exception as e:
            yaz(f"model açılamadı {md['dosya']}: {e}")
            continue
        aglar = [o for o in yeni if o.type == "MESH"]
        ornek[yol] = []
        for o in aglar:
            sira = []
            for i, m in enumerate(list(o.data.materials)):
                n = yuva_bul(m.name if m else "", md["yuvalar"], i)
                sira.append(n)
                p = md["yuvalar"][n]["malzeme"] if n is not None else ""
                o.data.materials[i] = harita_malzeme(p, bilgi, depo)
            o.data.use_fake_user = True
            ornek[yol].append((o.data, sira))
        for o in yeni:
            bpy.data.objects.remove(o)
        sayac += 1
        if sayac % 150 == 0:
            bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=False)
            yaz(f"harita modeli {sayac}/{len(h['modeller'])}")
    for k in h["kopyalar"]:
        for ag, sira in ornek.get(k["m"], []):
            o = bpy.data.objects.new("h", ag)
            kol_e.objects.link(o)
            o.matrix_world = matris(k["t"])
            for i, n in enumerate(sira):
                if n is not None and n < len(k["u"]) and k["u"][n]:
                    o.material_slots[i].link = "OBJECT"
                    o.material_slots[i].material = harita_malzeme(k["u"][n], bilgi, depo)
    karli = any("snow" in a.lower() for a in (h.get("arazi_bilgi") or {}).get("anahtar") or []) or sum("_Snow" in k["m"] for k in h["kopyalar"]) > 20
    yaz(f"bölge karlı mı: {'evet' if karli else 'hayır'}")
    arazi_kur(h.get("arazi") or [], kol_z, arazi_m, karli)
    for p in h["ozel"]:
        try:
            yeni = glb(p["dosya"])
        except Exception as e:
            yaz(f"parça açılamadı {p['dosya']}: {e}")
            continue
        for o in [x for x in yeni if x.type == "MESH"]:
            ag = o.data
            for i, m in enumerate(list(ag.materials)):
                if p["tur"] == "vista":
                    ag.materials[i] = vista_m
                else:
                    n = yuva_bul(m.name if m else "", p["yuvalar"], i)
                    ag.materials[i] = harita_malzeme(p["yuvalar"][n]["malzeme"] if n is not None else "", bilgi, depo)
            y = bpy.data.objects.new(p["tur"], ag)
            (kol_u if p["tur"] == "vista" else kol_z).objects.link(y)
            y.matrix_world = matris(p["t"])
        for o in yeni:
            bpy.data.objects.remove(o)
    arazi = len(h.get("arazi") or [])
    yaz(f"harita kuruldu: {len(kol_e.objects)} nesne, {arazi} arazi, {len(depo)} malzeme")
    return arazi > 0


def yedek_sahne(kol_z):
    n = 161
    g = np.linspace(-170, 170, n)
    x, y = np.meshgrid(g, g)
    d = np.hypot(x, y)
    z = 1.6 * np.sin(x / 41) * np.cos(y / 47) + np.clip(d - 95, 0, None) ** 1.25 * 0.16 * (1 + 0.4 * np.sin(np.arctan2(y, x) * 7))
    ag = bpy.data.meshes.new("yedek")
    v = np.stack([x, y, z], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    yuz = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    ag.from_pydata(v.tolist(), [], yuz.tolist())
    ag.shade_smooth()
    ag.materials.append(arazi_malzeme())
    kol_z.objects.link(bpy.data.objects.new("yedek", ag))


def zemin_olc(kol_z, kol_e, yaricap):
    adim = 1.0
    n = int(yaricap * 2 / adim) + 1
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()

    def tara(kol):
        z = np.full((n, n), -np.inf)
        sahip = np.full((n, n), None, dtype=object)
        for o in kol.objects:
            m = o.matrix_world
            kose = np.array([m @ Vector(k) for k in o.bound_box])
            a, b = kose.min(0), kose.max(0)
            x0, x1 = max(0, math.ceil((a[0] + yaricap) / adim)), min(n - 1, math.floor((b[0] + yaricap) / adim))
            y0, y1 = max(0, math.ceil((a[1] + yaricap) / adim)), min(n - 1, math.floor((b[1] + yaricap) / adim))
            if x1 < x0 or y1 < y0 or abs(m.determinant()) < 1e-12:
                continue
            oe = o.evaluated_get(dg)
            ters = m.inverted()
            yon = ters.to_3x3() @ Vector((0, 0, -1))
            for iy in range(y0, y1 + 1):
                for ix in range(x0, x1 + 1):
                    ok, yer, *_ = oe.ray_cast(ters @ Vector((-yaricap + ix * adim, -yaricap + iy * adim, b[2] + 1)), yon)
                    if ok:
                        h = (m @ yer).z
                        if h > z[iy, ix]:
                            z[iy, ix], sahip[iy, ix] = h, o
        return z, sahip

    alt, sahip = tara(kol_z)
    ust, _ = tara(kol_e)
    bos_ = np.isinf(alt)
    if bos_.all():
        raise RuntimeError("zemin ölçülemedi")
    alt = np.where(bos_, alt[~bos_].min(), alt)
    ust = np.where(np.isinf(ust), alt, ust)
    fark = ust - alt
    engel = ((fark > 0.45) | bos_).astype(float)
    zemin = kg.Zemin(np.where(fark <= 0.45, np.maximum(ust, alt), alt), engel, (-yaricap, -yaricap), adim)
    zemin.sahip = sahip
    zemin.ustu = fark > 0.03
    zemin.yaricap = yaricap
    return zemin


def birlestir_mesh(nesneler):
    p = []
    for o in nesneler:
        v = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", v)
        m = np.array(o.matrix_world)
        p.append(v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(p)


def arac_kur(veri, kol):
    bilgi = veri["arac_malzemeleri"]
    boya = None
    if not veri["renk"].lower().startswith("carskin_") and veri["renk"].lower() not in ("default", "blank", ""):
        boya = kg.renk_coz(veri["renk"])
        if boya is None:
            yaz(f"renk anlaşılamadı: {veri['renk']}, oyunun kendi rengi kullanılıyor")
    if boya is None and isinstance(veri.get("oyun_rengi"), dict):
        r = veri["oyun_rengi"]
        if all(k in r for k in "RGB"):
            c = [float(r[k]) for k in "RGB"]
            boya = [x / 255 for x in c] if max(c) > 1 else c
    kaplama = veri.get("kaplama")
    if kaplama:
        boya = None
    depo = {}
    yeni = glb(veri["govde"]["dosya"])
    bpy.context.view_layer.update()
    iskelet = next((o for o in yeni if o.type == "ARMATURE"), None)
    kemik = {}
    if iskelet:
        for b in iskelet.data.bones:
            kemik[b.name] = np.array(iskelet.matrix_world @ b.head_local)
    govdeler = [o for o in yeni if o.type == "MESH" and len(o.data.vertices) > 20 and not o.name.startswith("Icosphere")]
    for o in govdeler:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
        for md in list(o.modifiers):
            o.modifiers.remove(md)
        for i, m in enumerate(list(o.data.materials)):
            n = yuva_bul(m.name if m else "", veri["govde"]["yuvalar"], i)
            y = veri["govde"]["yuvalar"][n] if n is not None else {"malzeme": "", "yuva": m.name if m else ""}
            p = y["malzeme"]
            if kaplama and not re.search(r"glass|window|light|lamp|lens", f"{p} {y['yuva']}", re.I):
                p = kaplama
            o.data.materials[i] = arac_malzeme(p, y["yuva"], bilgi, boya, False, depo)
        o.data.transform(o.matrix_world)
        o.matrix_world = Matrix()
    v = birlestir_mesh(govdeler)
    enk, enb = v.min(0), v.max(0)
    yaz(f"gövde ölçüsü {enb[0] - enk[0]:.2f} x {enb[1] - enk[1]:.2f} x {enb[2] - enk[2]:.2f} m, kemik {len(kemik)}: {', '.join(list(kemik)[:40])}")
    for o in yeni:
        if o not in govdeler:
            bpy.data.objects.remove(o)

    tek = None
    r, gen = 0.34, 0.24
    if veri.get("teker_model"):
        ty = glb(veri["teker_model"]["dosya"])
        bpy.context.view_layer.update()
        tm = [o for o in ty if o.type == "MESH" and len(o.data.vertices) > 20 and not o.name.startswith("Icosphere")]
        tv = birlestir_mesh(tm)
        olcu = tv.max(0) - tv.min(0)
        eksen = int(np.argmin(olcu))
        orta = (tv.max(0) + tv.min(0)) / 2
        cevir = Matrix.Rotation(math.pi / 2, 4, "Z") if eksen == 0 else Matrix.Rotation(math.pi / 2, 4, "X") if eksen == 2 else Matrix()
        d = cevir @ Matrix.Translation(-Vector(orta))
        tek = []
        for o in tm:
            for i, m in enumerate(list(o.data.materials)):
                n = yuva_bul(m.name if m else "", veri["teker_model"]["yuvalar"], i)
                y = veri["teker_model"]["yuvalar"][n] if n is not None else {"malzeme": "", "yuva": ""}
                o.data.materials[i] = arac_malzeme(y["malzeme"], y["yuva"], bilgi, None, True, depo)
            o.data.transform(d @ o.matrix_world)
            o.data.use_fake_user = True
            yaz("  lastik ayrımı: %s, oran %.2f" % lastik_ayir(o.data))
            tek.append(o.data)
        tv = np.concatenate([np.array([x.co for x in a.vertices]) for a in tek])
        r = float(max(tv[:, 0].max() - tv[:, 0].min(), tv[:, 2].max() - tv[:, 2].min()) / 2)
        gen = float(tv[:, 1].max() - tv[:, 1].min())
        ic = np.hypot(tv[:, 0], tv[:, 2]) < r * 0.55
        dis = float(tv[ic, 1].mean()) if ic.any() else 0.0
        for o in ty:
            bpy.data.objects.remove(o)
        yaz(f"teker: yarıçap {r:.3f} m, genişlik {gen:.3f} m, dış yüz {'+' if dis >= 0 else '-'}Y")
    else:
        dis = 1.0
        yaz("teker modeli yok")

    ox, oy = (enk[0] + enb[0]) / 2, (enk[1] + enb[1]) / 2
    boy, en = enb[0] - enk[0], enb[1] - enk[1]
    yerler = {}
    for ad, p in kemik.items():
        if not re.search(r"wheel|tire", ad, re.I) or abs(p[1] - oy) < 0.2:
            continue
        ky = ("on_" if p[0] > ox else "arka_") + ("sol" if p[1] > oy else "sag")
        if ky not in yerler or len(ad) < len(yerler[ky][1]):
            yerler[ky] = (p, ad)
    if len(yerler) == 4:
        yaz("teker yerleri kemikten: " + ", ".join(f"{k}={v[1]}" for k, v in yerler.items()))
        yerler = {k: v[0] for k, v in yerler.items()}
    else:
        yaz(f"teker kemiği {len(yerler)}/4, ölçüden hesaplanıyor")
        yerler = {f"{a}_{b}": np.array([ox + (0.295 if a == "on" else -0.295) * boy, oy + (1 if b == "sol" else -1) * (en / 2 - gen * 0.55), enk[2] + r * 0.9]) for a in ("on", "arka") for b in ("sol", "sag")}
    kay = np.array([ox, oy, min(p[2] for p in yerler.values()) - r])
    yerler = {k: tuple(p - kay) for k, p in yerler.items()}

    kok = bos("arac", kol)
    sase = bos("sase", kol, kok)
    for o in govdeler:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        kol.objects.link(o)
        o.data.transform(Matrix.Translation(-Vector(kay)))
        o.parent = sase
    donen = {}
    for ad, p in yerler.items():
        mil = bos("mil_" + ad, kol, kok)
        mil.location = p
        d = bos("don_" + ad, kol, mil)
        donen[ad] = (mil, d)
        disa = 1 if ad.endswith("sol") else -1
        for ag in tek or []:
            o = bpy.data.objects.new("jant_" + ad, ag)
            kol.objects.link(o)
            o.parent = d
            if (dis >= 0) != (disa > 0):
                o.rotation_euler = (0, 0, math.pi)
    a = kg.Arac(boy, en, enb[2] - kay[2], yerler, r)
    return a, kok, sase, donen


def arac_isiklari(arac, sase, kol):
    anahtar = np.zeros(kg.KARE)
    k = np.arange(kg.KARE)
    for b, g in ((6, 0.55), (7, 0.2), (8, 1.0)):
        anahtar = np.where(k >= kg.vurus_kare(b), g, anahtar)
    for b in (6, 8, 16, 32, 48, 64):
        d = k - kg.vurus_kare(b)
        anahtar += np.where(d >= 0, np.exp(-np.clip(d, 0, None) / 8) * 1.3, 0)
    for y in (1, -1):
        for on, guc, renk in ((True, 260, (1, 0.96, 0.88)), (False, 26, (1, 0.03, 0.02))):
            L = bpy.data.lights.new("far", "SPOT")
            L.color, L.spot_size, L.spot_blend, L.shadow_soft_size = renk, 1.0 if on else 2.4, 0.7, 0.06
            o = bpy.data.objects.new("far", L)
            kol.objects.link(o)
            o.parent = sase
            o.location = ((arac.boy / 2 + 0.06) * (1 if on else -1), y * arac.en * 0.34, arac.yuk * (0.46 if on else 0.56))
            o.rotation_euler = (0, math.radians(-84 if on else 90), 0)
            cizelge(L, "energy", anahtar * guc if on else np.full(kg.KARE, guc) + anahtar * 14)


def arac_oynat(poz, kok, sase, donen):
    cizelge(kok, "location", np.stack([poz["x"], poz["y"], poz["z"]], 1))
    cizelge(kok, "rotation_euler", np.stack([poz["yatis"], -poz["egim"], poz["yon"]], 1))
    cizelge(sase, "location", np.stack([0 * poz["x"], 0 * poz["x"], poz["govde_z"]], 1))
    cizelge(sase, "rotation_euler", np.stack([poz["govde_yatis"], -poz["govde_egim"], 0 * poz["x"]], 1))
    for ad, (mil, d) in donen.items():
        if ad.startswith("on"):
            cizelge(mil, "rotation_euler", np.stack([0 * poz["x"], 0 * poz["x"], poz["direksiyon"]], 1))
        cizelge(d, "rotation_euler", np.stack([0 * poz["x"], poz["don_on" if ad.startswith("on") else "don_arka"], 0 * poz["x"]], 1))


def kamera_kur(K, kol):
    c = bpy.data.cameras.new("kamera")
    c.sensor_width, c.clip_start, c.clip_end = 36, 0.03, 4000
    o = bpy.data.objects.new("kamera", c)
    kol.objects.link(o)
    bpy.context.scene.camera = o
    o.rotation_mode = "QUATERNION"
    q = np.empty((kg.KARE, 4))
    once = None
    for i in range(kg.KARE):
        r = Vector(K["hedef"][i] - K["yer"][i]).to_track_quat("-Z", "Y")
        if once is not None and once.dot(r) < 0:
            r.negate()
        q[i] = r
        once = r
    cizelge(o, "location", K["yer"])
    cizelge(o, "rotation_quaternion", q)
    cizelge(c, "lens", K["mm"])
    c.dof.use_dof = True
    c.dof.aperture_blades = 7
    c.dof.focus_object = odak_nesne(K, kol)
    f = K["f"]
    c.dof.aperture_fstop = float(f[0])
    for i in [0] + [int(x) for x in np.where(np.diff(f) != 0)[0] + 1]:
        c.dof.aperture_fstop = float(f[i])
        c.keyframe_insert("dof.aperture_fstop", frame=i + 1)
    for fc in c.animation_data.action.fcurves:
        if fc.data_path.endswith("fstop"):
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"
    return o


def odak_nesne(K, kol):
    o = bos("odak", kol)
    cizelge(o, "location", K["hedef"])
    return o


def isik_kur(zemin, poz):
    s = bpy.context.scene
    w = bpy.data.worlds.new("gok")
    s.world = w
    w.use_nodes = True
    ag = w.node_tree
    bg = next(n for n in ag.nodes if n.type == "BACKGROUND")
    tc = ag.nodes.new("ShaderNodeTexCoord")
    ayir = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(tc.outputs["Generated"], ayir.inputs[0])
    rampa = ag.nodes.new("ShaderNodeValToRGB")
    ag.links.new(ayir.outputs[2], rampa.inputs[0])
    e = rampa.color_ramp.elements
    e[0].position, e[0].color = 0.0, (0.72, 0.80, 0.86, 1)
    e[1].position, e[1].color = 0.75, (0.035, 0.16, 0.56, 1)
    for p, c in ((0.07, (0.50, 0.70, 0.90, 1)), (0.28, (0.13, 0.38, 0.82, 1))):
        x = e.new(p)
        x.color = c
    n = ag.nodes.new("ShaderNodeTexNoise")
    esle = ag.nodes.new("ShaderNodeMapping")
    esle.inputs["Scale"].default_value = (1.0, 1.0, 3.4)
    ag.links.new(tc.outputs["Generated"], esle.inputs[0])
    ag.links.new(esle.outputs[0], n.inputs["Vector"])
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Roughness"].default_value = 2.1, 6, 0.52
    bulut = matematik(ag, "MULTIPLY", aralik(ag, n.outputs[0], 0.52, 0.68), aralik(ag, ayir.outputs[2], 0.02, 0.16))
    ag.links.new(renk_karis(ag, bulut, rampa.outputs[0], (0.95, 0.96, 1.0)), bg.inputs[0])
    bg.inputs[1].default_value = 0.85
    g = bpy.data.lights.new("gunes", "SUN")
    g.energy, g.angle, g.color = 4.4, math.radians(0.9), (1.0, 0.91, 0.77)
    o = bpy.data.objects.new("gunes", g)
    s.collection.objects.link(o)
    o.rotation_euler = (math.radians(52), 0, float(np.median(poz["yon"])) + math.radians(-38))
    dip = bpy.data.meshes.new("ufuk")
    z = float(zemin.h.min()) - 1.5
    dip.from_pydata([(-3000, -3000, z), (3000, -3000, z), (3000, 3000, z), (-3000, 3000, z)], [], [(0, 1, 2, 3)])
    m, _, b = yeni_malzeme("ufuk")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.22, 0.36, 0.30, 1), 1
    dip.materials.append(m)
    s.collection.objects.link(bpy.data.objects.new("ufuk", dip))


def cim_sac(zemin, poz, kol):
    v, f = [], []
    for i in range(7):
        a, r0 = rng.uniform(0, 6.283), rng.uniform(0, 0.05)
        x, y = r0 * math.cos(a), r0 * math.sin(a)
        dx, dy = math.cos(a), math.sin(a)
        h, w, eg = rng.uniform(0.09, 0.19), 0.007, rng.uniform(0.02, 0.08)
        k = len(v)
        v += [(x - dy * w, y + dx * w, 0), (x + dy * w, y - dx * w, 0), (x + dx * eg * 0.4 + dy * w * 0.7, y + dy * eg * 0.4 - dx * w * 0.7, h * 0.6), (x + dx * eg * 0.4 - dy * w * 0.7, y + dy * eg * 0.4 + dx * w * 0.7, h * 0.6), (x + dx * eg, y + dy * eg, h)]
        f += [(k, k + 1, k + 2, k + 3), (k + 3, k + 2, k + 4)]
    aglar = []
    for renk in ((0.11, 0.30, 0.035), (0.20, 0.37, 0.05), (0.075, 0.22, 0.03)):
        ag = bpy.data.meshes.new("cim")
        ag.from_pydata(v, [], f)
        m, _, b = yeni_malzeme("cim")
        b.inputs["Base Color"].default_value = (*renk, 1)
        b.inputs["Roughness"].default_value = 0.6
        ag.materials.append(m)
        aglar.append(ag)
    n = 20000
    i = rng.integers(0, kg.KARE, n)
    uz = (1.25 + np.abs(rng.normal(0, 5.0, n))) * np.where(rng.random(n) < 0.5, -1, 1)
    il = rng.normal(0, 6, n)
    c, s = np.cos(poz["yon"][i]), np.sin(poz["yon"][i])
    x, y = poz["x"][i] + c * il - s * uz, poz["y"][i] + s * il + c * uz
    dg = bpy.context.evaluated_depsgraph_get()
    adet, cimli = 0, {}
    ters = {}
    for j in range(n):
        ix, iy = round(x[j] + zemin.yaricap), round(y[j] + zemin.yaricap)
        if not (0 <= ix < zemin.h.shape[1] and 0 <= iy < zemin.h.shape[0]):
            continue
        nes = zemin.sahip[iy, ix]
        if nes is None or zemin.ustu[iy, ix] or nes.name.split(".")[0] not in ("arazi", "yedek"):
            continue
        if nes.name not in ters:
            t = nes.matrix_world.inverted()
            ters[nes.name] = (nes.evaluated_get(dg), t, t.to_3x3() @ Vector((0, 0, -1)), nes.matrix_world, nes.matrix_world.to_3x3().inverted().transposed())
        oe, t, yon, m, nm = ters[nes.name]
        ok, yer, nor, yuz = oe.ray_cast(t @ Vector((x[j], y[j], zemin.h[iy, ix] + 6)), yon)
        if not ok or abs((nm @ nor).normalized().z) < 0.82:
            continue
        if nes.name.startswith("arazi"):
            if nes.data.name not in cimli:
                d = np.empty(len(nes.data.vertices), dtype=np.float32)
                nes.data.attributes["cim"].data.foreach_get("value", d)
                cimli[nes.data.name] = d
            if cimli[nes.data.name][nes.data.polygons[yuz].vertices[0]] < 0.5:
                continue
        o = bpy.data.objects.new("c", aglar[j % 3])
        kol.objects.link(o)
        o.matrix_world = Matrix.Translation(m @ yer) @ Matrix.Rotation(rng.uniform(0, 6.283), 4, "Z") @ Matrix.Scale(rng.uniform(0.7, 1.5), 4)
        adet += 1
    yaz(f"çim: {adet} öbek")


def isikli(ad, renk, guc):
    m, _, b = yeni_malzeme(ad)
    b.inputs["Base Color"].default_value = (*renk, 1)
    b.inputs["Emission Color"].default_value = (*renk, 1)
    b.inputs["Emission Strength"].default_value = guc
    return m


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


def harf(ch, tip, boy, kalin, tasma, mal):
    c = bpy.data.curves.new("harf", "FONT")
    c.body, c.size, c.extrude, c.offset = ch, boy, kalin, tasma
    c.bevel_depth, c.bevel_resolution = boy * 0.018, 3
    c.align_x, c.align_y = "CENTER", "BOTTOM_BASELINE"
    c.resolution_u = 8
    if tip:
        c.font = tip
    c.materials.append(mal)
    o = bpy.data.objects.new("harf_" + ch, c)
    return o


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


def metin_kur(poz, arac, K, kol):
    tip = yazi_tipi()
    yuz, _, b = yeni_malzeme("yazi_yuz")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.95, 0.95, 0.97, 1), 0.25, 0.16
    b.inputs["Coat Weight"].default_value = 1
    b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (1, 1, 1, 1), 0.35
    siyah, _, b2 = yeni_malzeme("yazi_govde")
    b2.inputs["Base Color"].default_value, b2.inputs["Metallic"].default_value, b2.inputs["Roughness"].default_value = (0.012, 0.012, 0.016, 1), 0.9, 0.2
    b2.inputs["Coat Weight"].default_value = 1
    kenar = isikli("yazi_isik", (1.0, 0.035, 0.03), 7.0)
    for blok, (basla, son, satirlar) in enumerate((
        (32, 48, (("USE CODE", 0.78, 1.24, 0), (KOD, 1.38, 0.0, 1), ("#EpicPartner", 0.34, -0.42, 2))),
        (64, 74, ((KOD, 1.0, 0.44, 3), ("#EpicPartner", 0.32, 0.02, 4))),
    )):
        i = round(kg.vurus_kare(son)) - 1
        orta = round(kg.vurus_kare((basla + son) / 2))
        taban = Vector((poz["x"][i], poz["y"][i], poz["z"][i] + arac.yuk + (0.95 if blok == 0 else 0.6)))
        yon = Vector(K["yer"][orta]) - taban
        kok = bos(f"yazi_{blok}", kol)
        kok.location = taban
        kok.rotation_euler = (0, 0, math.atan2(yon.y, yon.x) + math.pi / 2)
        for metin, boy, yuk, tur in satirlar:
            g = genislik(metin, tip, boy)
            sinir = 5.1 if blok == 0 else 4.5
            oran = min(1.0, sinir / max(g[-1], 0.01)) if tur in (1, 3) else 1.0
            for h, ch in enumerate(metin):
                if ch == " ":
                    continue
                x = ((g[h] + g[h + 1]) / 2 - g[-1] / 2) * oran
                if tur == 0:
                    t0 = kg.harf_zamani(0, h)
                elif tur == 1:
                    t0 = kg.vurus_kare(34 + h * 4.0 / max(1, len(metin)))
                elif tur == 2:
                    t0 = kg.vurus_kare(40 + h * 0.09)
                elif tur == 3:
                    t0 = kg.vurus_kare(66 + h * 0.125)
                else:
                    t0 = kg.vurus_kare(67.5 + h * 0.08)
                p = bos("p", kol, kok)
                katmanlar = [(yuz, boy * 0.055, 0.0, -boy * 0.06)]
                if tur in (0, 1, 3):
                    katmanlar += [(siyah, boy * 0.10, boy * 0.034, boy * 0.05), (kenar, boy * 0.03, boy * 0.056, boy * 0.17)]
                for mal, kalin, tasma, geri in katmanlar:
                    o = harf(ch, tip, boy * oran, kalin, tasma, mal)
                    kol.objects.link(o)
                    o.parent = p
                    o.rotation_euler = (math.pi / 2, 0, 0)
                    o.location = (0, geri, 0)
                    gorunur(o, max(1, int(t0)), round(kg.vurus_kare(son)) + 1)
                u = (np.arange(kg.KARE) - t0) / 34.0
                z = kg.zipla(u)
                yer = np.zeros((kg.KARE, 3))
                yer[:, 0] = x
                yer[:, 1] = -(1 - np.clip(z, 0, 1.2)) * (2.6 if tur in (0, 1, 3) else 0.4)
                yer[:, 2] = yuk + (1 - z) * (1.1 if tur == 1 else 0.35) + 0.012 * np.sin(np.arange(kg.KARE) / 60 * 2.2 + h * 0.5)
                cizelge(p, "location", yer)
                cizelge(p, "scale", np.repeat(np.maximum(0.001, 0.25 + 0.75 * z)[:, None], 3, 1))
                sal = np.zeros((kg.KARE, 3))
                sal[:, 0] = (1 - z) * -0.9
                sal[:, 2] = (1 - z) * (0.7 if h % 2 else -0.7) + 0.035 * np.sin(np.arange(kg.KARE) / 60 * 1.3 + h * 0.4)
                cizelge(p, "rotation_euler", sal)
        L = bpy.data.lights.new("yazi_isik", "AREA")
        L.size, L.color = 3.4, (1, 0.12, 0.08)
        o = bpy.data.objects.new("yazi_isik", L)
        kol.objects.link(o)
        o.parent = kok
        o.location = (0, -0.4, -0.1)
        k = np.arange(kg.KARE)
        en_ = np.zeros(kg.KARE)
        for vb, gg in ((34, 90), (38, 420)) if blok == 0 else ((66, 60), (67, 150)):
            d = k - kg.vurus_kare(vb)
            en_ += np.where(d >= 0, gg * (0.22 + np.exp(-np.clip(d, 0, None) / 10)), 0)
        cizelge(L, "energy", np.where(k < kg.vurus_kare(son), en_, 0))


def halka_efekt(poz, zemin, vurus, renk, buyuk, kol):
    k0 = round(kg.vurus_kare(vurus))
    i = min(kg.KARE - 1, k0 + 2)
    n, v, f = 96, [], []
    for a in np.linspace(0, 2 * math.pi, n, endpoint=False):
        c, s = math.cos(a), math.sin(a)
        v += [(c * 0.93, s * 0.93, 0), (c, s, 0.05), (c * 1.012, s * 1.012, 0)]
    for a in range(n):
        b = (a + 1) % n
        f += [(a * 3, b * 3, b * 3 + 1, a * 3 + 1), (a * 3 + 1, b * 3 + 1, b * 3 + 2, a * 3 + 2)]
    ag = bpy.data.meshes.new("halka")
    ag.from_pydata(v, [], f)
    m = isikli("halka", renk, 1.0)
    ag.materials.append(m)
    o = bpy.data.objects.new("halka", ag)
    kol.objects.link(o)
    o.location = (poz["x"][i], poz["y"][i], poz["z"][i] + 0.08)
    u = np.clip((np.arange(kg.KARE) - k0) / 30.0, 0, 1)
    r = 0.6 + buyuk * kg.cikis(u, 3)
    cizelge(o, "scale", np.stack([r, r, 1 + 2 * (1 - u)], 1))
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    for kare, guc, al in ((k0 + 1, 22, 1), (k0 + 12, 9, 0.8), (k0 + 30, 0, 0)):
        b.inputs["Emission Strength"].default_value = guc
        b.inputs["Emission Strength"].keyframe_insert("default_value", frame=kare)
        b.inputs["Alpha"].default_value = al
        b.inputs["Alpha"].keyframe_insert("default_value", frame=kare)
    gorunur(o, max(1, k0), k0 + 31)


def kivilcim(noktalar, vurus, adet, hiz, omur, zemin, kol, mal, yon=None):
    k0 = round(kg.vurus_kare(vurus))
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
        gec = int(rng.uniform(0, 5))
        son = int(omur * rng.uniform(0.55, 1))
        t = np.arange(son + 1) / 60.0
        sur = 1.5
        c = (1 - np.exp(-sur * t)) / sur
        yer = p + h * c[:, None]
        yer[:, 2] -= 4.9 * t * t
        taban = zemin.z(yer[:, 0], yer[:, 1]) + 0.02
        yer[:, 2] = np.where(yer[:, 2] < taban, taban + (taban - yer[:, 2]) * 0.25, yer[:, 2])
        o = bpy.data.objects.new("kiv", ag)
        kol.objects.link(o)
        o.rotation_mode = "QUATERNION"
        bas = k0 + gec + 1
        for j in range(0, son + 1, 3):
            j2 = min(j + 1, son)
            d = Vector(yer[j2] - yer[max(0, j2 - 1)])
            o.location = yer[j]
            o.rotation_quaternion = d.to_track_quat("X", "Z")
            q = 1 - j / son
            o.scale = (max(0.05, q) * (1 + min(3, d.length * 14)), max(0.05, q), max(0.05, q))
            for yl in ("location", "rotation_quaternion", "scale"):
                o.keyframe_insert(yl, frame=bas + j)
        gorunur(o, bas, bas + son)


def efektler(poz, arac, donen, zemin, kol):
    sicak = isikli("kivilcim_sicak", (1.0, 0.36, 0.06), 26)
    kirmizi = isikli("kivilcim_kirmizi", (1.0, 0.06, 0.04), 20)
    halka_efekt(poz, zemin, 16, (1.0, 0.25, 0.08), 9, kol)
    halka_efekt(poz, zemin, 38, (1.0, 0.05, 0.04), 13, kol)
    halka_efekt(poz, zemin, 64, (1.0, 0.92, 0.85), 10, kol)
    i = round(kg.vurus_kare(47))
    cev = [(poz["x"][i] + math.cos(a) * 2.6, poz["y"][i] + math.sin(a) * 2.6, poz["z"][i] + 0.15) for a in np.linspace(0, 6.283, 14)]
    kivilcim(cev, 38, 90, 8.5, 62, zemin, kol, kirmizi)
    kivilcim(cev, 34, 34, 6, 46, zemin, kol, sicak)
    i = round(kg.vurus_kare(60))
    c, s = math.cos(poz["yon"][i]), math.sin(poz["yon"][i])
    for vb in (60.2, 60.7, 61.2, 61.7, 62.2, 62.7):
        nok = []
        for ad in ("arka_sol", "arka_sag"):
            t = arac.t[ad]
            nok.append((poz["x"][i] + c * (t[0] - 0.12) - s * t[1], poz["y"][i] + s * (t[0] - 0.12) + c * t[1], poz["z"][i] + 0.05))
        kivilcim(nok, vb, 26, 9, 34, zemin, kol, sicak, (-c, -s, 0.42))


def render_ayar(gen, yuk, ornek, onizleme=False):
    s = bpy.context.scene
    r = s.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = gen, yuk, 100
    r.use_persistent_data = True
    r.use_motion_blur = not onizleme
    r.motion_blur_shutter = 0.42
    r.image_settings.file_format = "JPEG"
    r.image_settings.quality = 97
    c = s.cycles
    c.device = "CPU"
    c.samples = ornek
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.05
    c.adaptive_min_samples = max(4, ornek // 3)
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 5, 2, 3
    c.transmission_bounces, c.transparent_max_bounces, c.volume_bounces = 2, 12, 0
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect, c.sample_clamp_direct = 3.0, 12.0
    c.use_fast_gi = True
    c.fast_gi_method = "REPLACE"
    c.ao_bounces_render = 2
    s.world.light_settings.distance = 12
    c.use_light_tree = True
    c.pixel_filter_type = "BLACKMAN_HARRIS"
    v = s.view_settings
    for vt in ("Khronos PBR Neutral", "AgX", "Standard"):
        try:
            v.view_transform = vt
            break
        except TypeError:
            continue
    v.exposure = 0.1


def kur():
    s = temizle()
    with open(os.path.join(KOK, "sahne.json"), encoding="utf-8") as f:
        veri = json.load(f)
    if veri.get("hata"):
        raise RuntimeError(veri["hata"])
    kol_z, kol_e = koleksiyon("zemin"), koleksiyon("esya")
    kol_u, kol_a, kol_v, kol_c = koleksiyon("uzak"), koleksiyon("arac_kol"), koleksiyon("efekt"), koleksiyon("cim")
    tamam = False
    try:
        tamam = harita_kur(veri, kol_z, kol_e, kol_u)
    except Exception as e:
        yaz(f"harita kurulamadı: {e!r}")
    if not tamam:
        yaz("DİKKAT: gerçek harita yok, yedek arazi kullanılıyor")
        for o in list(kol_e.objects):
            bpy.data.objects.remove(o)
        yedek_sahne(kol_z)
    yaricap = min(float((veri.get("harita") or {}).get("yaricap", 130)), 130.0) if tamam else 100.0
    zemin = zemin_olc(kol_z, kol_e, yaricap)
    yaz(f"zemin ölçüldü: {zemin.h.min():.1f} / {zemin.h.max():.1f} m, dolu alan %{zemin.e.mean() * 100:.0f}")
    boy = 92.0
    yol, puan = kg.yol_sec(zemin, yaricap, boy)
    if yol is None:
        raise RuntimeError("uygun sürüş yolu bulunamadı")
    yaz(f"sürüş yolu puanı {puan:.2f} (düşük iyi), başlangıç {yol[0]:.0f},{yol[1]:.0f}")
    arac, kok, sase, donen = arac_kur(veri, kol_a)
    poz = kg.arac_pozu(zemin, yol, boy, arac)
    K = kg.kamera(poz, zemin, arac)
    arac_oynat(poz, kok, sase, donen)
    arac_isiklari(arac, sase, kol_a)
    kamera_kur(K, kol_v)
    isik_kur(zemin, poz)
    cim_sac(zemin, poz, kol_c)
    metin_kur(poz, arac, K, kol_v)
    efektler(poz, arac, donen, zemin, kol_v)
    render_ayar(1080, 1920, int(os.environ.get("ORNEK", "24")))
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    s.frame_set(1)
    os.makedirs(CIKTI, exist_ok=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(CIKTI, "sahne.blend"), compress=True)
    yaz(f"sahne kaydedildi: {os.path.getsize(os.path.join(CIKTI, 'sahne.blend')) / 1048576:.0f} MB")


def tek_kare(kare, dosya):
    s = bpy.context.scene
    s.frame_set(kare)
    s.render.filepath = dosya
    t = time.time()
    bpy.ops.render.render(write_still=True)
    return time.time() - t


def ozet(kare, ad):
    im = bpy.data.images.load(os.path.join(CIKTI, "kare", f"{kare:04d}_{ad}.jpg"))
    w, h = im.size
    v = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(v)
    v = v.reshape(h, w, 4)[::-1, :, :3]
    g = [" ".join("%02x%02x%02x" % tuple(int(255 * x) for x in v[a * h // 6:(a + 1) * h // 6, b * w // 4:(b + 1) * w // 4].mean((0, 1))) for b in range(4)) for a in range(6)]
    bpy.data.images.remove(im)
    s = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    kam = s.camera.evaluated_get(dg)
    kose = [kam.matrix_world @ x for x in kam.data.view_frame(scene=s)]
    yer = kam.matrix_world.translation
    for a in range(6):
        adlar = []
        for b in range(4):
            u, y = (b + 0.5) / 4, (a + 0.5) / 6
            hedef = kose[3].lerp(kose[0], u).lerp(kose[2].lerp(kose[1], u), y)
            ok, _, _, _, o, _ = s.ray_cast(dg, yer, (hedef - yer).normalized())
            mal = ""
            if ok:
                ms = o.material_slots
                mal = ms[0].material.name if len(ms) and ms[0].material else "-"
            adlar.append(f"{o.data.name[:26]}/{mal[:26]}" if ok else "gok")
        g[a] += "   " + " | ".join(adlar)
    return "\n      " + "\n      ".join(g)


def test():
    os.makedirs(os.path.join(CIKTI, "kare"), exist_ok=True)
    os.makedirs(os.path.join(CIKTI, "on"), exist_ok=True)
    hizli = os.environ.get("HIZLI") == "1"
    if hizli:
        render_ayar(360, 640, 8)
    else:
        render_ayar(1080, 1920, int(os.environ.get("ORNEK", "24")))
    sureler = []
    for ad, b0, b1 in kg.PLANLAR:
        oran = 0.72 if ad in ("kod", "final") else 0.55
        kare = int(kg.vurus_kare(b0 + (b1 - b0) * oran)) + 1
        sn = tek_kare(kare, os.path.join(CIKTI, "kare", f"{kare:04d}_{ad}.jpg"))
        sureler.append(sn)
        yaz(f"kare {kare} {ad}: {sn:.1f} sn{ozet(kare, ad) if hizli else ''}")
    if hizli:
        return
    ort = float(np.mean(sureler[1:]))
    makine = int(os.environ.get("MAKINE", "20"))
    yaz(f"ortalama {ort:.1f} sn/kare • tam video tahmini {ort * kg.KARE / makine / 60:.0f} dk ({makine} makine)")
    render_ayar(270, 480, 6, True)
    sinir = float(os.environ.get("ONIZLEME_DK", "25")) * 60
    t0 = time.time()
    adet = 0
    s = bpy.context.scene
    s.frame_step = 4
    s.render.filepath = os.path.join(CIKTI, "on", "####")
    for bas in range(1, kg.KARE + 1, 120):
        if time.time() - t0 > sinir:
            yaz(f"önizleme {adet} karede kesildi, süre doldu")
            break
        s.frame_start, s.frame_end = bas, min(kg.KARE, bas + 119)
        bpy.ops.render.render(animation=True)
        adet += len(range(s.frame_start, s.frame_end + 1, 4))
    yaz(f"önizleme: {adet} kare, {time.time() - t0:.0f} sn")


def parca():
    no, toplam = int(os.environ["PARCA"]), int(os.environ["MAKINE"])
    s = bpy.context.scene
    render_ayar(1080, 1920, int(os.environ.get("ORNEK", "24")))
    kenar = np.linspace(0, kg.KARE, toplam + 1).round().astype(int)
    s.frame_start, s.frame_end = int(kenar[no]) + 1, int(kenar[no + 1])
    os.makedirs(CIKTI, exist_ok=True)
    s.render.filepath = os.path.join(CIKTI, "k_####")
    s.render.use_overwrite = False
    t = time.time()
    bpy.ops.render.render(animation=True)
    yaz(f"parça {no}: {s.frame_end - s.frame_start + 1} kare, {time.time() - t:.0f} sn")


def ana():
    is_ = sys.argv[sys.argv.index("--") + 1]
    try:
        {"kur": kur, "test": test, "parca": parca}[is_]()
    finally:
        os.makedirs(CIKTI, exist_ok=True)
        with open(os.path.join(CIKTI, f"klip_{is_}{os.environ.get('PARCA', '')}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(notlar))


ana()
