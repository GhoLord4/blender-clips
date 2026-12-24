import math
import os
import re

import bpy
import numpy as np
from mathutils import Matrix, Vector

import kurgu as kg
from ortak import *

YAPRAK = re.compile(r"leaves|leaf|needle|frond|canopy|bush|hedge|ivy|fern|foliage|shrub", re.I)
GOVDE = re.compile(r"trunk|bark|branch|impostor|stem", re.I)
OT = re.compile(r"grass|moss|weed|clump", re.I)
KAYA = re.compile(r"rock|cliff|boulder|scree|stone", re.I)
AGAC = re.compile(r"tree|palm|pine|alder|oak|willow|cypress", re.I)


def konum(ag):
    return ag.nodes.new("ShaderNodeNewGeometry").outputs["Position"]


def gurultu(ag, olcek, ayrinti, yer=None):
    n = ag.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = olcek, ayrinti
    ag.links.new(yer or konum(ag), n.inputs["Vector"])
    return n.outputs[0]


def carp(ag, renk, deger, a, b, d0=0.3, d1=0.7):
    g = aralik(ag, deger, d0, d1)
    return renk_karis(ag, 1.0, renk, renk_karis(ag, g, (a, a, a), (b, b, b)), "MULTIPLY")


def yaprak_renk(j):
    r = j.get("renkler") or {}
    for ad in ("Color1_Base", "Color2_Lit", "LeafColor", "Leaf Color"):
        v = r.get(ad)
        if not v:
            continue
        c = np.array([float(x) for x in v[:3]])
        if np.isfinite(c).all() and c[1] >= c[0] * 0.8 and c[1] > c[2] * 1.6 and c.max() > 0.01:
            c = c / c.max() * 0.36
            return c * 0.7 + np.array([0.15, 0.36, 0.03]) * 0.3
    return np.array([0.13, 0.34, 0.028])


def yaprak_malzeme(ad, renk, resim_=None):
    m, ag, b = yeni_malzeme(ad)
    koyu = [float(x) for x in renk * np.array([0.30, 0.42, 0.45])]
    acik = [float(x) for x in np.minimum(1, renk * np.array([1.35, 1.18, 0.9]))]
    n = aralik(ag, gurultu(ag, 0.9, 2), 0.36, 0.66)
    c = renk_karis(ag, n, koyu, acik)
    c = carp(ag, c, gurultu(ag, 9.0, 1), 0.72, 1.28)
    b.inputs["Roughness"].default_value = 0.55
    b.inputs["Specular IOR Level"].default_value = 0.25
    ag.links.new(c, b.inputs["Base Color"])
    cik = next(x for x in ag.nodes if x.type == "OUTPUT_MATERIAL")
    tr = ag.nodes.new("ShaderNodeBsdfTranslucent")
    ag.links.new(c, tr.inputs[0])
    kar = ag.nodes.new("ShaderNodeMixShader")
    kar.inputs[0].default_value = 0.42
    ag.links.new(c, b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 0.30
    ag.links.new(b.outputs[0], kar.inputs[1])
    ag.links.new(tr.outputs[0], kar.inputs[2])
    son = kar.outputs[0]
    if resim_:
        a = matematik(ag, "GREATER_THAN", dokunode(ag, resim_).outputs["Alpha"], 0.35)
        sf = ag.nodes.new("ShaderNodeBsdfTransparent")
        k2 = ag.nodes.new("ShaderNodeMixShader")
        ag.links.new(a, k2.inputs[0])
        ag.links.new(sf.outputs[0], k2.inputs[1])
        ag.links.new(son, k2.inputs[2])
        son = k2.outputs[0]
    ag.links.new(son, cik.inputs[0])
    return m


def kaya_malzeme(ad):
    m, ag, b = yeni_malzeme(ad)
    b.inputs["Roughness"].default_value = 0.85
    b.inputs["Specular IOR Level"].default_value = 0.25
    kaya = renk_karis(ag, aralik(ag, gurultu(ag, 0.5, 4), 0.35, 0.65), (0.235, 0.205, 0.185), (0.40, 0.355, 0.315))
    kaya = carp(ag, kaya, gurultu(ag, 5.0, 4), 0.8, 1.15)
    ayir = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Normal"], ayir.inputs[0])
    yos = matematik(ag, "MULTIPLY", aralik(ag, ayir.outputs[2], 0.62, 0.86), aralik(ag, gurultu(ag, 0.8, 3), 0.42, 0.58))
    ag.links.new(renk_karis(ag, yos, kaya, (0.13, 0.27, 0.03)), b.inputs["Base Color"])
    return m


def harita_malzeme(yol, bilgi, depo, mesh="", tam=False):
    anahtar = (yol, bool(OT.search(mesh)), bool(KAYA.search(mesh)), tam)
    if anahtar in depo:
        return depo[anahtar]
    j = bilgi.get(yol) or {}
    ad = (j.get("ad") or "bos")[:50]
    doku = j.get("doku") or {}
    karisim = j.get("karisim", "")
    im = resim(doku.get("renk"), True)
    if re.search("Translucent|Additive|Modulate", karisim) and not im:
        depo[anahtar] = None
        return None
    if YAPRAK.search(ad) and not GOVDE.search(ad) and (tam or not (im and "Masked" in karisim)):
        depo[anahtar] = yaprak_malzeme(ad, yaprak_renk(j))
        return depo[anahtar]
    if not im:
        if OT.search(ad) or OT.search(mesh):
            depo[anahtar] = yaprak_malzeme(ad, np.array([0.11, 0.30, 0.025]))
        elif KAYA.search(ad) or KAYA.search(mesh):
            depo[anahtar] = kaya_malzeme(ad)
        elif re.search(r"trunk|bark", ad, re.I):
            m, _, b = yeni_malzeme(ad)
            b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.16, 0.10, 0.065, 1), 0.9
            depo[anahtar] = m
        elif re.search(r"basekit|storefront|warehouse|museum|city|house|wall|roof|trim|spa_|lodge|brick", ad + mesh, re.I) and not re.search(r"generic|blockout|glass", ad + mesh, re.I):
            m, ag, b = yeni_malzeme(ad)
            taban = (0.30, 0.115, 0.075) if re.search(r"roof", ad + mesh, re.I) else [(0.62, 0.56, 0.47), (0.55, 0.50, 0.44), (0.42, 0.47, 0.50), (0.60, 0.44, 0.31)][sum(map(ord, ad)) % 4]
            ag.links.new(carp(ag, taban, gurultu(ag, 0.7, 5), 0.86, 1.08), b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.85
            depo[anahtar] = m
        else:
            depo[anahtar] = None
        return depo[anahtar]
    m, ag, bsdf = yeni_malzeme(ad)
    depo[anahtar] = m
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    t = dokunode(ag, im)
    renk = t.outputs["Color"]
    if YAPRAK.search(ad) or OT.search(ad):
        renk = renk_karis(ag, 0.45, renk, tuple(float(x) for x in yaprak_renk(j)))
    ag.links.new(renk, bsdf.inputs["Base Color"])
    if "Masked" in karisim:
        ag.links.new(matematik(ag, "GREATER_THAN", t.outputs["Alpha"], 0.35), bsdf.inputs["Alpha"])
    paket_bagla(ag, bsdf, doku)
    nim = resim(doku.get("normal"), False)
    if nim:
        normal_bagla(ag, bsdf, nim, 0.8)
    if re.search("Translucent|Additive|Modulate", karisim):
        bsdf.inputs["Alpha"].default_value = 0.35
        bsdf.inputs["Roughness"].default_value = 0.08
    eim = resim(doku.get("isik"), True)
    if eim and not re.search(r"All_White|Black|White", doku.get("isik") or ""):
        ag.links.new(dokunode(ag, eim).outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 1.5
    return m


KATMAN = [
    (r"visibility", None, 0),
    (r"biome[ab]_|biomed_", (0.115, 0.235, 0.020), 1),
    (r"snow|frost|\bice|winter", (0.78, 0.84, 0.93), 0),
    (r"bluebell", (0.10, 0.17, 0.42), 1),
    (r"farm|wheat|yellow|autumn", (0.24, 0.30, 0.03), 1),
    (r"grass|meadow|moss|fairway|green|lawn|field", (0.105, 0.235, 0.02), 1),
    (r"sand|beach|desert|salt", (0.62, 0.46, 0.24), 0),
    (r"asphalt|road|street|concrete", (0.105, 0.092, 0.095), 0),
    (r"gravel", (0.165, 0.245, 0.045), 0.8),
    (r"rock|cliff|stone|scree", (0.29, 0.25, 0.215), 0),
    (r"dirt|mud|soil|forest|path|trail|ground", (0.24, 0.155, 0.078), 0.15),
]


def katman_renk(ad, karli):
    if re.search("biomec", ad, re.I):
        return ((0.78, 0.84, 0.93), 0) if karli else ((0.13, 0.22, 0.022), 1)
    for desen, renk, cim in KATMAN:
        if re.search(desen, ad, re.I):
            return renk, cim
    return (0.11, 0.22, 0.025), 0.6


def arazi_oku(p):
    ham = np.fromfile(os.path.join(KOK, p["dosya"]), dtype=np.uint8)
    nv, ni, nk = (int(x) for x in np.frombuffer(ham[:12].tobytes(), dtype=np.int32))
    a = 12
    co = np.frombuffer(ham[a:a + nv * 12].tobytes(), dtype=np.float32).reshape(-1, 3).copy()
    a += nv * 12
    ix = np.frombuffer(ham[a:a + ni * 4].tobytes(), dtype=np.int32)
    a += ni * 4
    w = {}
    for k in range(nk):
        w[p["katman"][k]] = ham[a:a + nv] / 255.0
        a += nv
    return co, ix, w


def arazi_kur(liste, kol, mal, karli):
    noktalar = []
    for p in liste:
        co, ix, agirlik = arazi_oku(p)
        nv, ni = len(co), len(ix)
        renk, top, cim, asf = np.zeros((nv, 3)), np.zeros(nv), np.zeros(nv), np.zeros(nv)
        for ad, w in agirlik.items():
            c, c2 = katman_renk(ad, karli)
            if c is None:
                continue
            renk += w[:, None] * np.array(c)
            top += w
            cim += w * c2
            if re.search("asphalt", ad, re.I):
                asf = np.maximum(asf, w)
        bos_ = top < 0.02
        renk = np.where(bos_[:, None], np.array((0.11, 0.22, 0.025)), renk / np.maximum(top, 0.02)[:, None])
        cim = np.where(bos_, 0.5, cim / np.maximum(top, 0.02))
        ag = bpy.data.meshes.new("arazi")
        ag.vertices.add(nv)
        ag.vertices.foreach_set("co", co.ravel())
        ag.loops.add(ni)
        ag.loops.foreach_set("vertex_index", ix)
        ag.polygons.add(ni // 3)
        ag.polygons.foreach_set("loop_start", np.arange(0, ni, 3, dtype=np.int32))
        ag.update(calc_edges=True)
        ag.shade_smooth()
        oz = ag.color_attributes.new("renk", "FLOAT_COLOR", "POINT")
        oz.data.foreach_set("color", np.concatenate([renk, np.ones((nv, 1))], 1).astype(np.float32).ravel())
        for ad, d in (("cim", cim), ("asfalt", asf)):
            ag.attributes.new(ad, "FLOAT", "POINT").data.foreach_set("value", d.astype(np.float32))
        ag.materials.append(mal)
        kol.objects.link(bpy.data.objects.new("arazi", ag))
        noktalar.append(np.column_stack([co, cim, asf]))
    return np.concatenate(noktalar) if noktalar else np.zeros((0, 5))


def asfalt_rengi(ag):
    c = renk_karis(ag, aralik(ag, gurultu(ag, 0.16, 4), 0.32, 0.68), (0.082, 0.070, 0.074), (0.148, 0.128, 0.128))
    c = carp(ag, c, gurultu(ag, 1.7, 5), 0.80, 1.18)
    c = carp(ag, c, gurultu(ag, 46.0, 2), 0.72, 1.30, 0.34, 0.66)
    boz = ag.nodes.new("ShaderNodeVectorMath")
    boz.operation = "ADD"
    n = ag.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 0.8, 4
    ag.links.new(konum(ag), n.inputs["Vector"])
    ag.links.new(konum(ag), boz.inputs[0])
    ag.links.new(n.outputs[1], boz.inputs[1])
    v = ag.nodes.new("ShaderNodeTexVoronoi")
    v.feature = "DISTANCE_TO_EDGE"
    v.inputs["Scale"].default_value = 0.34
    ag.links.new(boz.outputs[0], v.inputs["Vector"])
    cat = matematik(ag, "MULTIPLY", aralik(ag, v.outputs["Distance"], 0.002, 0.010, ters=True), aralik(ag, gurultu(ag, 0.11, 2), 0.50, 0.60))
    return renk_karis(ag, matematik(ag, "MULTIPLY", cat, 0.75), c, (0.022, 0.019, 0.021))


def arazi_malzeme(boyali=False):
    m, ag, bsdf = yeni_malzeme("arazi")
    bsdf.inputs["Specular IOR Level"].default_value = 0.30
    if boyali:
        oz = ag.nodes.new("ShaderNodeVertexColor")
        oz.layer_name = "renk"
        zemin = carp(ag, carp(ag, oz.outputs[0], gurultu(ag, 0.09, 3), 0.80, 1.20), gurultu(ag, 2.6, 5), 0.80, 1.16)
    else:
        zemin = renk_karis(ag, aralik(ag, gurultu(ag, 0.11, 3), 0.35, 0.65), (0.085, 0.235, 0.028), (0.19, 0.33, 0.042))
        zemin = carp(ag, zemin, gurultu(ag, 3.4, 4), 0.7, 1.1)
    kaya = renk_karis(ag, aralik(ag, gurultu(ag, 0.7, 6), 0.35, 0.65), (0.25, 0.215, 0.19), (0.40, 0.355, 0.315))
    ayir = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Normal"], ayir.inputs[0])
    renk = renk_karis(ag, aralik(ag, ayir.outputs[2], 0.60, 0.76, ters=True), zemin, kaya)
    a = ag.nodes.new("ShaderNodeAttribute")
    a.attribute_name = "asfalt"
    oran = aralik(ag, matematik(ag, "ADD", a.outputs["Fac"], matematik(ag, "MULTIPLY", matematik(ag, "SUBTRACT", gurultu(ag, 1.3, 4), 0.5, kis=False), 0.5), kis=False), 0.42, 0.58)
    ag.links.new(renk_karis(ag, oran, renk, asfalt_rengi(ag)), bsdf.inputs["Base Color"])
    ag.links.new(sayi_karis(ag, oran, 0.94, 0.74), bsdf.inputs["Roughness"])
    b = ag.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = 0.35, 0.012
    ag.links.new(gurultu(ag, 42, 3), b.inputs["Height"])
    ag.links.new(b.outputs[0], bsdf.inputs["Normal"])
    return m


def vista_malzeme():
    m, ag, bsdf = yeni_malzeme("vista")
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    ayir, yer = ag.nodes.new("ShaderNodeSeparateXYZ"), ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Normal"], ayir.inputs[0])
    ag.links.new(konum(ag), yer.inputs[0])
    kaya = renk_karis(ag, aralik(ag, ayir.outputs[2], 0.45, 0.8), (0.27, 0.25, 0.27), (0.20, 0.33, 0.12))
    kar = matematik(ag, "MULTIPLY", aralik(ag, yer.outputs[2], 90, 210), aralik(ag, ayir.outputs[2], 0.35, 0.65))
    renk = renk_karis(ag, kar, kaya, (0.80, 0.86, 0.94))
    kam = ag.nodes.new("ShaderNodeCameraData")
    ag.links.new(renk_karis(ag, matematik(ag, "MULTIPLY", aralik(ag, kam.outputs[2], 200, 1800), 0.55), renk, (0.45, 0.62, 0.86)), bsdf.inputs["Base Color"])
    return m


def ayrinti_oku(dosya, ad, yuva):
    ham = np.fromfile(os.path.join(KOK, dosya), dtype=np.uint8)
    nv, nt = (int(x) for x in np.frombuffer(ham[:8].tobytes(), dtype=np.int32))
    a = 8

    def al(adet, tur):
        nonlocal a
        d = np.frombuffer(ham[a:a + adet * np.dtype(tur).itemsize].tobytes(), dtype=tur)
        a += adet * np.dtype(tur).itemsize
        return d

    co, nor, uv = al(nv * 3, np.float32), al(nv * 3, np.float32).reshape(-1, 3), al(nv * 2, np.float32).reshape(-1, 2)
    ix, mi = al(nt * 3, np.int32), al(nt, np.uint8).astype(np.int32)
    ag = bpy.data.meshes.new(ad)
    ag.vertices.add(nv)
    ag.vertices.foreach_set("co", co)
    ag.loops.add(nt * 3)
    ag.loops.foreach_set("vertex_index", ix)
    ag.polygons.add(nt)
    ag.polygons.foreach_set("loop_start", np.arange(0, nt * 3, 3, dtype=np.int32))
    ag.polygons.foreach_set("material_index", np.minimum(mi, max(0, yuva - 1)))
    ag.polygons.foreach_set("use_smooth", np.ones(nt, dtype=bool))
    ag.uv_layers.new(name="uv").data.foreach_set("uv", uv[ix].ravel())
    for _ in range(yuva):
        ag.materials.append(None)
    ag.update(calc_edges=True)
    uz = np.linalg.norm(nor, axis=1, keepdims=True)
    nor = np.where(uz > 0.5, nor / np.maximum(uz, 1e-6), np.array([0, 0, 1.0]))
    try:
        ag.normals_split_custom_set_from_vertices(nor.astype(np.float32))
    except Exception as e:
        yaz(f"{ad}: yön bilgisi konamadı, {e}")
    return ag


def harita_kur(veri, kol_z, kol_e, kol_u):
    h = veri.get("harita")
    if not h:
        return None
    depo, bilgi = {}, h["malzemeler"]
    arazi_m, vista_m = arazi_malzeme(True), vista_malzeme()
    arazi_m.use_fake_user = vista_m.use_fake_user = True
    gri = None
    ornek, agaclar = {}, []
    atilan, ucgen = {}, 0
    for sayac, (yol, md) in enumerate(h["modeller"].items(), 1):
        mesh_ad = yol[yol.rfind(".") + 1:]
        try:
            if md.get("ayrinti"):
                ham = ayrinti_oku(md["ayrinti"], mesh_ad[:58], max(1, len(md["yuvalar"])))
                yeni = [bpy.data.objects.new(mesh_ad[:58], ham)]
            else:
                yeni = glb(md["dosya"])
        except Exception as e:
            yaz(f"model açılamadı {mesh_ad}: {e}")
            continue
        ornek[yol] = []
        for o in [x for x in yeni if x.type == "MESH"]:
            sira, dolu = [], np.zeros(max(1, len(o.data.materials)))
            idx = np.empty(len(o.data.polygons), dtype=np.int32)
            o.data.polygons.foreach_get("material_index", idx)
            say = np.bincount(idx, minlength=len(dolu))[:len(dolu)]
            for i, m in enumerate(list(o.data.materials)):
                n = min(i, len(md["yuvalar"]) - 1) if md.get("ayrinti") else yuva_bul(m.name if m else "", md["yuvalar"], i)
                sira.append(n)
                p = md["yuvalar"][n]["malzeme"] if n is not None else ""
                ym = harita_malzeme(p, bilgi, depo, mesh_ad, bool(md.get("ayrinti")))
                dolu[i] = ym is not None
                if ym is None:
                    if gri is None:
                        gri, _, gb = yeni_malzeme("gri")
                        gb.inputs["Base Color"].default_value, gb.inputs["Roughness"].default_value = (0.30, 0.28, 0.26, 1), 0.8
                    ym = gri
                o.data.materials[i] = ym
            if (say * dolu).sum() < 0.6 * max(1, say.sum()):
                atilan[mesh_ad] = atilan.get(mesh_ad, 0) + 1
                continue
            o.data.use_fake_user = True
            ucgen += len(o.data.polygons)
            ornek[yol].append((o.data, sira))
            if AGAC.search(mesh_ad) and not re.search(r"stump|log|house|trunk_|holiday|snow", mesh_ad, re.I) and len(o.data.polygons) > 3000 and o.data.name not in [a[0].name for a in agaclar]:
                agaclar.append((o.data, yol))
        for o in yeni:
            bpy.data.objects.remove(o)
        if sayac % 150 == 0:
            bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=False)
            yaz(f"harita modeli {sayac}/{len(h['modeller'])}")
    yaz(f"renksiz olduğu için konmayan model: {len(atilan)} ({', '.join(list(atilan)[:40])})")
    kalip = {}
    for k in h["kopyalar"]:
        for ag, sira in ornek.get(k["m"], []):
            o = bpy.data.objects.new("h", ag)
            kol_e.objects.link(o)
            o.matrix_world = matris(k["t"])
            kalip.setdefault(ag.name, o.matrix_world.copy())
            for i, n in enumerate(sira):
                if n is not None and n < len(k["u"]) and k["u"][n]:
                    um = harita_malzeme(k["u"][n], bilgi, depo, k["m"][k["m"].rfind(".") + 1:], bool(h["modeller"][k["m"]].get("ayrinti")))
                    if um is not None:
                        o.material_slots[i].link = "OBJECT"
                        o.material_slots[i].material = um
    karli = sum("_Snow" in k["m"] for k in h["kopyalar"]) > 20
    yaz(f"bölge karlı mı: {'evet' if karli else 'hayır'}")
    noktalar = arazi_kur(h.get("arazi") or [], kol_z, arazi_m, karli)
    for p in h["ozel"]:
        try:
            yeni = glb(p["dosya"])
        except Exception as e:
            yaz(f"parça açılamadı {p['dosya']}: {e}")
            continue
        for o in [x for x in yeni if x.type == "MESH"]:
            ag = o.data
            tamam = True
            for i, m in enumerate(list(ag.materials)):
                if p["tur"] == "vista":
                    ag.materials[i] = vista_m
                else:
                    n = yuva_bul(m.name if m else "", p["yuvalar"], i)
                    ym = harita_malzeme(p["yuvalar"][n]["malzeme"] if n is not None else "", bilgi, depo)
                    tamam = tamam and ym is not None
                    ag.materials[i] = ym
            if not tamam:
                continue
            y = bpy.data.objects.new(p["tur"], ag)
            (kol_u if p["tur"] == "vista" else kol_e).objects.link(y)
            y.matrix_world = matris(p["t"])
        for o in yeni:
            bpy.data.objects.remove(o)
    yaz(f"harita kuruldu: {len(kol_e.objects)} nesne, {len(h.get('arazi') or [])} arazi, {len(depo)} malzeme, {ucgen} model üçgeni, {len(agaclar)} ağaç türü")
    return dict(noktalar=noktalar, agaclar=[(a, kalip[a.name]) for a, _ in agaclar if a.name in kalip]) if len(noktalar) else None


def yedek_sahne(kol_z):
    n = 161
    g = np.linspace(-170, 170, n)
    x, y = np.meshgrid(g, g)
    d = np.hypot(x, y)
    z = 0.3 * np.sin(x / 41) * np.cos(y / 47) + np.clip(d - 95, 0, None) ** 1.25 * 0.16 * (1 + 0.4 * np.sin(np.arctan2(y, x) * 7))
    ag = bpy.data.meshes.new("yedek")
    v = np.stack([x, y, z], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    yuz = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    ag.from_pydata(v.tolist(), [], yuz.tolist())
    ag.shade_smooth()
    ag.attributes.new("asfalt", "FLOAT", "POINT")
    ag.materials.append(arazi_malzeme())
    kol_z.objects.link(bpy.data.objects.new("yedek", ag))
    return dict(noktalar=np.column_stack([v, np.ones(len(v)), np.zeros(len(v))]), agaclar=[])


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

    alt, _ = tara(kol_z)
    ust, _ = tara(kol_e)
    bos_ = np.isinf(alt)
    if bos_.all():
        raise RuntimeError("zemin ölçülemedi")
    alt = np.where(bos_, alt[~bos_].min(), alt)
    ust = np.where(np.isinf(ust), alt, ust)
    zemin = kg.Zemin(alt, ((ust - alt > 0.35) | bos_).astype(float), (-yaricap, -yaricap), adim)
    zemin.yaricap = yaricap
    return zemin


def izgara_doldur(zemin, noktalar, sutun):
    n = zemin.h.shape[0]
    top, say = np.zeros((n, n)), np.zeros((n, n))
    ix = np.rint((noktalar[:, 0] - zemin.kose[0]) / zemin.adim).astype(int)
    iy = np.rint((noktalar[:, 1] - zemin.kose[1]) / zemin.adim).astype(int)
    ic = (ix >= 0) & (iy >= 0) & (ix < n) & (iy < n)
    np.add.at(top, (iy[ic], ix[ic]), noktalar[ic, sutun])
    np.add.at(say, (iy[ic], ix[ic]), 1)
    k = np.exp(-0.5 * (np.arange(-3, 4) / 1.0) ** 2)
    for e in (0, 1):
        top = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), e, top)
        say = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), e, say)
    return top / np.maximum(say, 1e-6)


def yolu_duzle(yol, zemin, kol_z, noktalar):
    def yeni_z(x, y, z):
        u, v = yol.yerel(x, y)
        w = 1 - np.clip((np.abs(v) - (kg.YOL_EN + 1.0)) / 7.0, 0, 1)
        w *= 1 - np.clip((np.abs(u) - kg.YOL_BOY / 2 - 4) / 10.0, 0, 1)
        w = w * w * (3 - 2 * w)
        return z + (yol.z(u) - z) * w, u, v

    for o in kol_z.objects:
        ag = o.data
        nv = len(ag.vertices)
        co = np.empty(nv * 3)
        ag.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        z, u, v = yeni_z(co[:, 0], co[:, 1], co[:, 2])
        if np.abs(z - co[:, 2]).max() > 1e-4:
            co[:, 2] = z
            ag.vertices.foreach_set("co", co.ravel())
        ad = ag.attributes.get("asfalt")
        if ad:
            a = np.empty(nv, dtype=np.float32)
            ad.data.foreach_get("value", a)
            ic = np.clip((kg.YOL_EN + 0.8 - np.abs(v)) / 1.4, 0, 1) * np.clip((kg.YOL_BOY / 2 + 9 - np.abs(u)) / 6, 0, 1)
            ad.data.foreach_set("value", np.maximum(a, ic).astype(np.float32))
        ag.update()
    n = zemin.h.shape[0]
    g = zemin.kose[0] + np.arange(n) * zemin.adim
    X, Y = np.meshgrid(g, g)
    zemin.h, _, _ = yeni_z(X, Y, zemin.h)


def yolu_ac(yol, kol_e):
    sil = []
    for o in kol_e.objects:
        m = o.matrix_world
        kose = np.array([m @ Vector(k) for k in o.bound_box])
        u, v = yol.yerel(kose[:, 0], kose[:, 1])
        orta_u, orta_v = u.mean(), v.mean()
        if u.max() < -kg.YOL_BOY / 2 - 6 or u.min() > kg.YOL_BOY / 2 + 6:
            continue
        ic = v.min() < kg.YOL_EN + 1.6 and v.max() > -kg.YOL_EN - 1.6
        if ic and (abs(orta_v) < kg.YOL_EN + 3.5 or (v.max() - v.min() < 26 and v.min() < 5 and v.max() > -5)):
            sil.append(o)
    ad = {}
    for o in sil:
        ad[o.data.name] = ad.get(o.data.name, 0) + 1
        bpy.data.objects.remove(o)
    yaz(f"yolun üstünden kaldırılan parça: {len(sil)} ({', '.join(f'{k}:{v}' for k, v in sorted(ad.items(), key=lambda x: -x[1])[:12])})")


def serit(yol, v, en, kol, mal, u0=None, u1=None, adim=1.0):
    u = np.arange(-kg.YOL_BOY / 2 - 4 if u0 is None else u0, (kg.YOL_BOY / 2 + 4 if u1 is None else u1) + 0.01, adim)
    x0, y0 = yol.dunya(u, v - en / 2)
    x1, y1 = yol.dunya(u, v + en / 2)
    z = yol.z(u) + 0.012
    k = np.empty((len(u) * 2, 3))
    k[0::2], k[1::2] = np.stack([x0, y0, z], 1), np.stack([x1, y1, z], 1)
    ag = bpy.data.meshes.new("serit")
    ag.from_pydata(k.tolist(), [], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(u) - 1)])
    ag.materials.append(mal)
    kol.objects.link(bpy.data.objects.new("serit", ag))


def yol_cizgileri(yol, kol):
    m, ag, b = yeni_malzeme("cizgi")
    b.inputs["Roughness"].default_value = 0.6
    asinma = matematik(ag, "MAXIMUM", aralik(ag, gurultu(ag, 7.0, 6), 0.58, 0.66), aralik(ag, gurultu(ag, 60.0, 2), 0.66, 0.72))
    beyaz = carp(ag, (0.80, 0.78, 0.755), gurultu(ag, 1.1, 4), 0.86, 1.06)
    ag.links.new(renk_karis(ag, matematik(ag, "MULTIPLY", asinma, 0.8), beyaz, asfalt_rengi(ag)), b.inputs["Base Color"])
    for v, en in ((2.1, 0.22), (-2.1, 0.22), (7.4, 0.15), (-7.4, 0.15)):
        serit(yol, v, en, kol, m)


def dekor_agac(yol, zemin, asfalt, agaclar, kol):
    if not agaclar:
        yaz("ek ağaç yok, bölgede ağaç modeli bulunamadı")
        return
    agaclar = sorted(agaclar, key=lambda a: -len(a[0].polygons))[:7]
    genis = []
    for ag, m in agaclar:
        k = np.empty(len(ag.vertices) * 3)
        ag.vertices.foreach_get("co", k)
        genis.append(float(np.percentile(np.hypot(*k.reshape(-1, 3)[:, :2].T), 95)) * m.to_scale().x)
    yer = []
    for o in kol.objects:
        if AGAC.search(o.data.name):
            t = o.matrix_world.translation
            yer.append((t.x, t.y))
    eklenen = 0
    for _ in range(9000):
        if eklenen >= 70:
            break
        u = rng.uniform(-100, 100)
        v = (13.5 + 34 * rng.random() ** 1.5) * (1 if rng.random() < 0.5 else -1)
        if abs(u) > 76:
            v = rng.uniform(-40, 40)
        x, y = yol.dunya(u, v)
        if max(abs(x), abs(y)) > zemin.yaricap - 3:
            continue
        cev = [(x + dx, y + dy) for dx in (-2, 0, 2) for dy in (-2, 0, 2)]
        if max(float(zemin.oku(zemin.e, a, b)) for a, b in cev) > 0.05 or float(zemin.oku(asfalt, x, y)) > 0.55:
            continue
        if any((x - a) ** 2 + (y - b) ** 2 < 40 + genis[no] ** 2 for a, b in yer):
            continue
        no = int(rng.random() * len(agaclar))
        ag, m = agaclar[no]
        if abs(v) - genis[no] * 1.05 < kg.YOL_EN + 1.0 and abs(u) < 90:
            continue
        d = m.copy()
        d.translation = (0, 0, 0)
        yon = Matrix.Rotation(rng.uniform(0, 6.283), 4, "Z") @ Matrix.Scale(rng.uniform(0.8, 1.2), 4) @ d
        o = bpy.data.objects.new("ek", ag)
        kol.objects.link(o)
        o.matrix_world = Matrix.Translation((x, y, float(zemin.z(x, y)) - 0.12)) @ yon
        yer.append((x, y))
        eklenen += 1
    yaz(f"ek ağaç: {eklenen}, tür {len(agaclar)}: {', '.join(a.name for a, _ in agaclar)}")


def cim_ek(yol, zemin, asfalt, cim, kol):
    aglar = []
    for no in range(5):
        v, f, c = [], [], []
        for _ in range(150):
            x, y = rng.uniform(-0.85, 0.85, 2)
            a, h, w, eg = rng.uniform(0, 6.283), rng.uniform(0.14, 0.40), rng.uniform(0.011, 0.020), rng.uniform(0.04, 0.17)
            dx, dy = math.cos(a), math.sin(a)
            k, r = len(v), rng.uniform(0.7, 1.3)
            for t, en in ((0, 1.0), (0.45, 0.8), (0.8, 0.45)):
                for s in (-1, 1):
                    v.append((x + dx * eg * t * t - s * dy * w * en, y + dy * eg * t * t + s * dx * w * en, h * t))
                    c.append((t, r))
            v.append((x + dx * eg, y + dy * eg, h))
            c.append((1.0, r))
            f += [(k, k + 1, k + 3, k + 2), (k + 2, k + 3, k + 5, k + 4), (k + 4, k + 5, k + 6)]
        ag = bpy.data.meshes.new("cim")
        ag.from_pydata(v, [], f)
        c = np.array(c)
        t, r = c[:, :1], c[:, 1:]
        renk = (np.array([[0.045, 0.125, 0.012]]) * (1 - t) + np.array([[0.24, 0.43, 0.045]]) * t) * r
        oz = ag.color_attributes.new("renk", "FLOAT_COLOR", "POINT")
        oz.data.foreach_set("color", np.concatenate([renk, np.ones((len(c), 1))], 1).astype(np.float32).ravel())
        if no == 0:
            m, ng, b = yeni_malzeme("cim")
            vc = ng.nodes.new("ShaderNodeVertexColor")
            vc.layer_name = "renk"
            ng.links.new(vc.outputs[0], b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.6
            b.inputs["Specular IOR Level"].default_value = 0.2
        ag.materials.append(m)
        aglar.append(ag)
    adet = 0
    for _ in range(26000):
        if adet >= 4200:
            break
        u = rng.uniform(-82, 82)
        v = (kg.YOL_EN + 0.7 + 26 * rng.random() ** 1.9) * (1 if rng.random() < 0.5 else -1)
        x, y = yol.dunya(u, v)
        if max(abs(x), abs(y)) > zemin.yaricap - 3:
            continue
        if float(zemin.oku(asfalt, x, y)) > 0.35 or float(zemin.oku(zemin.e, x, y)) > 0.4 or float(zemin.oku(cim, x, y)) < 0.25 + 0.3 * rng.random():
            continue
        z = float(zemin.z(x, y))
        ex, ey = float(zemin.z(x + 0.8, y)) - z, float(zemin.z(x, y + 0.8)) - z
        if max(abs(ex), abs(ey)) > 0.7:
            continue
        nor = Vector((-ex / 0.8, -ey / 0.8, 1)).normalized()
        o = bpy.data.objects.new("c", aglar[adet % 5])
        kol.objects.link(o)
        o.matrix_world = Matrix.Translation((x, y, z - 0.03)) @ nor.to_track_quat("Z", "Y").to_matrix().to_4x4() @ Matrix.Rotation(rng.uniform(0, 6.283), 4, "Z") @ Matrix.Scale(rng.uniform(0.8, 1.35), 4)
        adet += 1
    yaz(f"çim: {adet} öbek")


def onunu_ac(P, poz, K, arac, yazilar, kol_e):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    s = bpy.context.scene
    esya = {o.name for o in kol_e.objects}
    kutu = []
    for o in kol_e.objects:
        k = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
        kutu.append((o.name, k.min(0), k.max(0)))
    adlar = [k[0] for k in kutu]
    enk, enb = np.array([k[1] for k in kutu]), np.array([k[2] for k in kutu])
    sil = set()
    L, W, H = arac.boy / 2, arac.en / 2, arac.yuk
    yerel = np.array([(a * L * 0.92, b * W * 0.9, c) for a in (-1, -0.4, 0.4, 1) for b in (-1, 1) for c in (0.25, 0.8)] + [(-0.3, 0, H)])
    for p in P:
        for i in list(range(p["k0"], p["k1"], 6)) + [p["k1"] - 1]:
            kam = K["yer"][i]
            uz = np.linalg.norm(np.maximum(0, np.maximum(enk - kam, kam - enb)), axis=1)
            for j in np.where(uz < 0.9)[0]:
                sil.add(adlar[j])
            c, n = math.cos(poz["yon"][i]), math.sin(poz["yon"][i])
            hedef = [(poz["x"][i] + c * a - n * b, poz["y"][i] + n * a + c * b, poz["z"][i] + z) for a, b, z in yerel]
            y = yazilar.get({"kod": "kod", "kod_alt": "kod", "kod_yakin": "kod", "kod_son": "kod", "final": "final", "etiket": "etiket"}.get(p["ad"], ""))
            if y:
                cn, sn = math.cos(y["yon"]), math.sin(y["yon"])
                hedef += [(y["x"] - sn * a * y["en"], y["y"] + cn * a * y["en"], y["z"] + z) for a in np.linspace(-0.47, 0.47, 7) for z in (0.6, 2.2, 3.8, 5.6)]
            for h in hedef:
                a, b = Vector(kam), Vector(h)
                yon = b - a
                kalan = yon.length - 0.1
                yon.normalize()
                for _ in range(14):
                    if kalan <= 0.02:
                        break
                    ok, yer, _, _, o, _ = s.ray_cast(dg, a, yon, distance=kalan)
                    if not ok:
                        break
                    if o.name in esya:
                        sil.add(o.name)
                    git = (yer - a).length + 0.02
                    kalan -= git
                    a = a + yon * git
    for ad in sil:
        bpy.data.objects.remove(bpy.data.objects[ad])
    yaz(f"kameranın önünden kaldırılan parça: {len(sil)}")


def gunesi_ac(P, poz, arac, kol_e):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    s = bpy.context.scene
    esya = {o.name for o in kol_e.objects}
    sil, golgede = set(), []
    for p in P:
        i = (p["k0"] + p["k1"]) // 2
        noktalar = [Vector((poz["x"][k] + dx, poz["y"][k] + dy, poz["z"][k] + dz)) for k in (p["k0"], i, p["k1"] - 1) for dx, dy, dz in ((0, 0, 1.6), (2.2, 0, 0.7), (-2.2, 0, 0.7), (0, 2.2, 0.4), (0, -2.2, 0.4))]

        def engel(az):
            e = math.radians(p["yuk"])
            yon = Vector((math.cos(az) * math.cos(e), math.sin(az) * math.cos(e), math.sin(e)))
            bulunan, kapali = set(), 0
            for n in noktalar:
                a = n.copy()
                for _ in range(40):
                    ok, yer, _, _, o, _ = s.ray_cast(dg, a, yon, distance=400)
                    if not ok:
                        break
                    if o.name in esya:
                        bulunan.add(o.name)
                    elif o.name.startswith(("arazi", "yedek", "vista")):
                        kapali += 1
                        break
                    a = yer + yon * 0.02
            return kapali * 50 + len(bulunan), kapali, bulunan

        secenek = [(engel(p["gun_az"] + math.radians(d)), abs(d), d) for d in (0, -20, 20, -40, 40, -100, 100)]
        (_, kapali, bulunan), _, d = min(secenek, key=lambda x: (x[0][0] + x[1] * 0.08, x[1]))
        p["gun_az"] += math.radians(d)
        sil |= bulunan
        if kapali:
            golgede.append(p["ad"])
    for ad in sil:
        bpy.data.objects.remove(bpy.data.objects[ad])
    yaz(f"güneşi kapattığı için kaldırılan parça: {len(sil)}, arazi gölgesinde kalan çekim: {', '.join(golgede) or 'yok'}")
