import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurgu as kg
from ortak import *
from arac import arac_malzeme, lastik_ayir, param_renk, sayi
from harita import harita_malzeme
from resim import alan, ayar, gecis, isik_malzeme, izgara, kutu, nesne, silindir

IS = os.environ.get("IS", "hepsi")
PLAN = os.environ.get("PLAN", "") == "1"
ORNEK = int(os.environ.get("ORNEK", "112"))
C = np.diag([0.01, -0.01, 0.01, 1.0])
CT = np.diag([100.0, -100.0, 100.0, 1.0])

RENK = {"CarBody_Macht": (0.060, 0.010, 0.40), "CarBody_SandTote": (0.006, 0.007, 0.013)}


def birim(q, t, s):
    x, y, z, w = np.array(q, float) / np.linalg.norm(q)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * np.array(s, float)
    m[:3, 3] = t
    return m


def donus_ue(pitch, yaw, roll):
    p, y, r = (math.radians(x) for x in (pitch, yaw, roll))
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    m = np.eye(4)
    m[:3, 0] = (cp * cy, cp * sy, sp)
    m[:3, 1] = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp)
    m[:3, 2] = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return m


def kemikler(iskelet, poz=None):
    d, sira = {}, []
    for ad, ust, *k in iskelet:
        if poz and ad in poz:
            k = poz[ad]
        yerel = k if isinstance(k, np.ndarray) else birim(k[0:4], k[4:7], k[7:10])
        dunya = sira[ust] @ yerel if ust >= 0 else yerel
        sira.append(dunya)
        d[ad] = dunya
    return d


def agirlastir(o, sapma):
    ag = o.data
    n = len(ag.vertices)
    co = np.empty(n * 3)
    ag.vertices.foreach_get("co", co)
    co = np.c_[co.reshape(-1, 3), np.ones(n)]
    nor = np.empty(len(ag.loops) * 3)
    ag.corner_normals.foreach_get("vector", nor)
    nor = nor.reshape(-1, 3)
    ix = np.empty(len(ag.loops), dtype=np.int64)
    ag.loops.foreach_get("vertex_index", ix)
    m = np.zeros((n, 4, 4))
    top = np.zeros(n)
    adlar = [sapma.get(g.name) for g in o.vertex_groups]
    for v in ag.vertices:
        for g in v.groups:
            d = adlar[g.group]
            if d is not None and g.weight > 0:
                m[v.index] += d * g.weight
                top[v.index] += g.weight
    eksik = top < 1e-4
    m[eksik] = np.eye(4)
    top[eksik] = 1
    m /= top[:, None, None]
    yeni = np.einsum("nij,nj->ni", m, co)[:, :3]
    ag.vertices.foreach_set("co", yeni.ravel())
    q = np.einsum("nij,nj->ni", m[ix][:, :3, :3], nor)
    q /= np.maximum(1e-9, np.linalg.norm(q, axis=1, keepdims=True))
    ag.update()
    ag.normals_split_custom_set(q.astype(np.float32))
    return int(eksik.sum())


def model_al(p, kol):
    yeni = glb(p["dosya"])
    bpy.context.view_layer.update()
    aglar = [o for o in yeni if o.type == "MESH" and len(o.data.vertices) > 8 and not o.name.startswith("Icosphere")]
    for o in aglar:
        mw = o.matrix_world.copy()
        o.parent = None
        for md in list(o.modifiers):
            o.modifiers.remove(md)
        o.data.transform(mw)
        o.matrix_world = Matrix()
        for c in list(o.users_collection):
            c.objects.unlink(o)
        kol.objects.link(o)
    for o in yeni:
        if o not in aglar:
            bpy.data.objects.remove(o)
    return aglar


def yuvalari_boya(o, yuvalar, bul):
    for i, m in enumerate(list(o.data.materials)):
        n = yuva_bul(m.name if m else "", yuvalar, i)
        y = yuvalar[n] if n is not None else {"malzeme": "", "yuva": m.name if m else "", "ad": ""}
        o.data.materials[i] = bul(y)


def seffaf():
    m = bpy.data.materials.get("seffaf")
    if m:
        return m
    m, ag, b = yeni_malzeme("seffaf")
    ag.nodes.remove(b)
    ag.links.new(ag.nodes.new("ShaderNodeBsdfTransparent").outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return m


def dolu_doku(tum, *adlar):
    for a in adlar:
        d = tum.get(a)
        if d and not any(x in d for x in ("T_Black", "T_White", "Blank", "FlatNormal", "Gradient", "ThinFilm", "3px", "Fuzz")):
            return d
    return None


def esya_malzeme(j, depo, isik=4.0):
    yol = j.get("yol")
    if yol in depo:
        return depo[yol]
    tum, ad = j.get("tum_dokular") or {}, j.get("ad") or "x"
    m, ag, b = yeni_malzeme(ad[:50])
    depo[yol] = m
    im = resim(dolu_doku(tum, "Diffuse", "PM_Diffuse", "BaseColor"), True)
    if im:
        q = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(q)
        yaz(f"  {ad}: {im.name[:40]} ortalama {np.round(q.reshape(-1, 4)[::7, :3].mean(0), 2)}")
        ag.links.new(dokunode(ag, im).outputs["Color"], b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (0.03, 0.03, 0.035, 1)
    srm = resim(dolu_doku(tum, "SRM", "PM_SpecularMasks", "SpecularMasks"), False)
    if srm:
        ayir = ag.nodes.new("ShaderNodeSeparateColor")
        ag.links.new(dokunode(ag, srm).outputs["Color"], ayir.inputs[0])
        ag.links.new(matematik(ag, "MULTIPLY", ayir.outputs[1], 0.85), b.inputs["Roughness"])
        ag.links.new(ayir.outputs[2], b.inputs["Metallic"])
    else:
        b.inputs["Roughness"].default_value = 0.4
    nim = resim(dolu_doku(tum, "Normals", "PM_Normals", "Normal"), False)
    if nim:
        normal_bagla(ag, b, nim, 1.0)
    eim = resim(dolu_doku(tum, "Emissive", "PM_Emissive"), True)
    if eim:
        ag.links.new(dokunode(ag, eim).outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = isik
    return m


def eksen_don(eksen, derece):
    c, n = math.cos(math.radians(derece)), math.sin(math.radians(derece))
    m = np.eye(4)
    if eksen == "x":
        m[1:3, 1:3] = ((c, -n), (n, c))
    else:
        m[:2, :2] = ((c, -n), (n, c))
    return m


def bukum(iskelet, poz, isler):
    ust = {ad: (iskelet[u][0] if u >= 0 else None) for ad, u, *_ in iskelet}
    poz = dict(poz)
    for ad, r in isler:
        if ad not in ust:
            continue
        d = kemikler(iskelet, poz)
        w = d[ad].copy()
        w[:3, :3] = r[:3, :3] @ w[:3, :3]
        poz[ad] = np.linalg.inv(d[ust[ad]]) @ w if ust[ad] else w
    return poz


def hizala(a, b, oran):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    e = np.cross(a, b)
    n = np.linalg.norm(e)
    m = np.eye(4)
    if n < 1e-6:
        return m
    e, t = e / n, math.atan2(n, float(a @ b)) * oran
    k = np.array([[0, -e[2], e[1]], [e[2], 0, -e[0]], [-e[1], e[0], 0]])
    m[:3, :3] += math.sin(t) * k + (1 - math.cos(t)) * k @ k
    return m


def yuz_don(hedef):
    hedef = np.array(hedef, float)

    def yon(iskelet, poz):
        return (kemikler(iskelet, poz)["head"] @ np.linalg.inv(kemikler(iskelet)["head"]))[:3, :3] @ np.array([0.0, 1.0, 0.0])

    def yap(iskelet, poz):
        f = yon(iskelet, poz)
        p = bukum(iskelet, poz, [("neck_01", hizala(f, hedef, 0.40))])
        p = bukum(iskelet, p, [("head", hizala(yon(iskelet, p), hedef, 1.0))])
        if len(iskelet) > 120:
            yaz(f"  yüz yönü {np.round(f, 2)} → {np.round(yon(iskelet, p), 2)}")
        return p
    return yap


def otur(iskelet, poz):
    boy = {ad: list(k[4:7]) for ad, ust, *k in iskelet}
    temel = {ad: list(poz[ad][:4]) + (list(poz[ad][4:7]) if ad in ("root", "pelvis") else boy[ad]) + [1, 1, 1] for ad in boy if ad in poz}

    def dene(t):
        r, g = eksen_don("x", -t), eksen_don("x", t)
        p = bukum(iskelet, temel, [("pelvis", r)] + [(f"{k}_{y}", g) for k in ("thigh_bk", "shoulder_fr") for y in "lr"] + [("neck_01", g), ("tail_01", g)])
        w = kemikler(iskelet, p)
        z = lambda k: float(np.mean([w[f"{k}_{y}"][2, 3] for y in "lr"]))
        return p, z("ball_fr") - z("ball_bk"), w
    a, b = -10.0, 40.0
    for _ in range(18):
        c = (a + b) / 2
        a, b = (c, b) if dene(c)[1] > 0 else (a, c)
    p, fark, w = dene((a + b) / 2)
    yaz(f"  köpek öne eğim {(a + b) / 2:.1f}°, pati farkı {fark:.2f} cm, " + " ".join(f"{k}:{np.round(w[k][:3, 3]).astype(int).tolist()}" for k in ("pelvis", "neck_01", "head", "shoulder_fr_l", "elbow_fr_l", "wrist_fr_l", "ball_fr_l", "knee_bk_l", "ball_bk_l", "tail_01")))
    return p


def zirh_malzeme(j, depo):
    yol = j.get("yol")
    if yol in depo:
        return depo[yol]
    tum, ad = j.get("tum_dokular") or {}, j.get("ad") or "x"
    m, ag, b = yeni_malzeme(ad[:50])
    depo[yol] = m
    taban = dokunode(ag, resim(tum.get("Diffuse"), True)).outputs["Color"]
    ag.links.new(taban, b.inputs["Base Color"])
    srm = resim(dolu_doku(tum, "SRM"), False)
    if srm:
        ayir = ag.nodes.new("ShaderNodeSeparateColor")
        ag.links.new(dokunode(ag, srm).outputs["Color"], ayir.inputs[0])
        ag.links.new(matematik(ag, "MULTIPLY", ayir.outputs[1], 0.72), b.inputs["Roughness"])
        ag.links.new(ayir.outputs[2], b.inputs["Metallic"])
    nim = resim(dolu_doku(tum, "Normals"), False)
    if nim:
        normal_bagla(ag, b, nim, 1.0)
    isik = None
    if "Hair" not in ad:
        eim = resim(dolu_doku(tum, "Emissive"), True)
        if eim:
            isik = renk_karis(ag, 1.0, dokunode(ag, eim).outputs["Color"], (1.6, 1.6, 1.6) if "Eyes" not in ad else (3.0, 3.0, 3.0), "MULTIPLY")
    fx = resim(dolu_doku(tum, "TechArtMask"), False)
    if fx:
        ayir = ag.nodes.new("ShaderNodeSeparateColor")
        ag.links.new(dokunode(ag, fx).outputs["Color"], ayir.inputs[0])
        if "Hair" in ad:
            ton = ag.nodes.new("ShaderNodeSeparateColor")
            ag.links.new(taban, ton.inputs[0])
            mavi = matematik(ag, "DIVIDE", ton.outputs[2], matematik(ag, "ADD", ton.outputs[0], 0.02, kis=False))
            desen = renk_karis(ag, aralik(ag, mavi, 2.0, 3.6), (0, 0, 0), renk_karis(ag, 1.0, taban, (1.5, 1.15, 1.9), "MULTIPLY"))
        else:
            n = matematik(ag, "MULTIPLY", gurul(ag, 7.5, 1.5, 0.5), 64.0)
            a = matematik(ag, "MULTIPLY_ADD", matematik(ag, "SINE", n), 0.5, 0.5)
            c = matematik(ag, "MULTIPLY_ADD", matematik(ag, "SINE", matematik(ag, "ADD", n, 2.3, kis=False)), 0.5, 0.5)
            desen = renk_karis(ag, aralik(ag, a, 0.40, 0.62), (0.03, 0.42, 1.55), (1.55, 0.10, 0.95))
            desen = renk_karis(ag, aralik(ag, c, 0.66, 0.82), desen, (0.14, 0.05, 0.80))
        parca = renk_karis(ag, ayir.outputs[0], (0, 0, 0), desen)
        amblem = renk_karis(ag, aralik(ag, ayir.outputs[1], 0.90, 0.97), (0, 0, 0), (0.04, 0.20, 0.95))
        parca = renk_karis(ag, 1.0, parca, amblem if "Hair" not in ad else (0, 0, 0), "ADD")
        isik = renk_karis(ag, 1.0, isik, parca, "ADD") if isik is not None else parca
    if isik is not None:
        ag.links.new(isik, b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.0
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.35, 0.12
    return m


def kopek_malzeme(j, depo):
    yol = j.get("yol")
    if yol in depo:
        return depo[yol]
    tum, ad = j.get("tum_dokular") or {}, j.get("ad") or "x"
    if "BodyAccExtra" in ad:
        m, ag, b = yeni_malzeme("goz_cizgi")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.002, 0.002, 0.003, 1), 0.5
        ayir = ag.nodes.new("ShaderNodeSeparateColor")
        ag.links.new(dokunode(ag, resim(tum.get("Flipbook Eye Lines Tex"), False)).outputs["Color"], ayir.inputs[0])
        ag.links.new(aralik(ag, ayir.outputs[0], 0.30, 0.55), b.inputs["Alpha"])
        depo[yol] = m
        return m
    m = esya_malzeme(j, depo, 0.0)
    if ad.endswith("ShadowLap_Body"):
        ag = m.node_tree
        b = next(n for n in ag.nodes if n.type == "BSDF_PRINCIPLED")
        parlak = dokunode(ag, resim(tum.get("Emissive"), False)).outputs["Color"]
        ayir = ag.nodes.new("ShaderNodeSeparateColor")
        ag.links.new(parlak, ayir.inputs[0])
        doku = dokunode(ag, resim(tum.get("Diffuse"), True)).outputs["Color"]
        kurk = renk_karis(ag, 1.0, doku, (0.050, 0.042, 0.066), "MULTIPLY")
        mor = renk_karis(ag, 1.0, doku, (1.0, 0.075, 1.0), "MULTIPLY")
        maske = aralik(ag, ayir.outputs[0], 0.08, 0.55)
        ag.links.new(renk_karis(ag, maske, kurk, mor), b.inputs["Base Color"])
        ag.links.new(renk_karis(ag, maske, (0, 0, 0), (0.95, 0.035, 0.90)), b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.5
        b.inputs["Sheen Weight"].default_value, b.inputs["Sheen Roughness"].default_value = 0.25, 0.35
        b.inputs["Sheen Tint"].default_value = (0.45, 0.35, 0.9, 1)
    return m


def kazma_malzeme(j, depo):
    yol = j.get("yol")
    if yol in depo:
        return depo[yol]
    m = esya_malzeme(j, depo, 0.0)
    ag, tum = m.node_tree, j.get("tum_dokular") or {}
    b = next(n for n in ag.nodes if n.type == "BSDF_PRINCIPLED")
    doku = dokunode(ag, resim(tum.get("PM_Diffuse"), True)).outputs["Color"]
    ag.links.new(renk_karis(ag, 1.0, doku, (0.30, 0.24, 0.34), "MULTIPLY"), b.inputs["Base Color"])
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = 0.80, 0.24
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.6, 0.06
    eim = resim(tum.get("PM_Emissive"), True)
    if eim:
        ag.links.new(renk_karis(ag, 1.0, dokunode(ag, eim).outputs["Color"], (1.5, 0.35, 1.7), "MULTIPLY"), b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 7.0
    return m


def canli_kur(parcalar, ham, veri, kol, mal, uydur=None, yuz_ayir=False):
    depo, hepsi, gizli = {}, [], 0
    for p in parcalar:
        poz = uydur(p["iskelet"], ham) if uydur else ham
        ref, dunya = kemikler(p["iskelet"]), kemikler(p["iskelet"], poz)
        sapma = {k: C @ dunya[k] @ np.linalg.inv(ref[k]) @ CT for k in ref}
        for o in model_al(p, kol):
            yuvalari_boya(o, p["yuvalar"], lambda y: mal(veri["malzemeler"].get(y["malzeme"]) or {}, depo))
            if yuz_ayir:
                goz_ayikla(o)
            gizli += agirlastir(o, sapma)
            hepsi.append(o)
    a, b = sinir(hepsi)
    yaz(f"  {len(hepsi)} parça, boy {np.round(b - a, 2)}, bağsız nokta {gizli}")
    return hepsi


def goz_ayikla(o):
    ag = o.data
    if not len(ag.color_attributes):
        return
    ca = ag.color_attributes[0]
    v = np.empty(len(ca.data) * 4)
    ca.data.foreach_get("color", v)
    v = v.reshape(-1, 4)[:, 1]
    ag.materials.append(seffaf())
    ag.materials.append(isik_malzeme("goz", (0.93, 0.95, 1.0), 1.25))
    n, say = len(ag.materials), [0, 0]
    for f in ag.polygons:
        g = float(np.mean(v[list(f.loop_indices) if ca.domain == "CORNER" else list(f.vertices)]))
        if 0.125 < g < 0.95:
            f.material_index = n - 2
            say[0] += 1
        elif g <= 0.125 and "goz_cizgi" not in ag.materials[f.material_index].name:
            f.material_index = n - 1
            say[1] += 1
    yaz(f"  göz: gizlenen yüz {say[0]}, açık göz {say[1]}")


def sinir(nesneler):
    k = np.concatenate([np.array([v.co for v in o.data.vertices]) for o in nesneler])
    return k.min(0), k.max(0)


def tasi(nesneler, m):
    for o in nesneler:
        o.data.transform(m)
        o.data.update()


def pati_duzelt(nesneler):
    alt = {"fr": [], "bk": []}
    for o in nesneler:
        no = {g.index: g.name[-4:-2] for g in o.vertex_groups if re.match(r"(ball|toe|toe_tip)_(fr|bk)_[lr]$", g.name)}
        for v in o.data.vertices:
            for g in v.groups:
                if g.weight > 0.5 and g.group in no:
                    alt[no[g.group]].append(v.co.z)
    a, b = min(alt["fr"]), min(alt["bk"])
    tasi(nesneler, Matrix.Translation((0, 0, -0.003 - (a + b) / 2)))
    ezik = 0
    for o in nesneler:
        for v in o.data.vertices:
            if v.co.z < 0.0008:
                ezik += 1
                v.co.z = 0.0008 + (v.co.z - 0.0008) * 0.02
        o.data.update()
    yaz(f"  köpek ön pati {a:.3f}, arka {b:.3f}, yere yaslanan nokta {ezik}")


def carpisma(gruplar):
    agac = {}
    for ad, nesneler in gruplar.items():
        v, f = [], []
        for o in nesneler:
            n = len(v)
            m = o.matrix_world
            v += [m @ x.co for x in o.data.vertices]
            f += [tuple(n + i for i in q.vertices) for q in o.data.polygons]
        agac[ad] = BVHTree.FromPolygons(v, f)
    adlar = list(agac)
    sonuc = [f"{a}-{b}:{len(agac[a].overlap(agac[b]))}" for i, a in enumerate(adlar) for b in adlar[i + 1:]]
    return " ".join(sonuc)


def on_yuz(nesneler):
    say = np.zeros(4)
    for o in nesneler:
        n = np.empty(len(o.data.polygons) * 3)
        o.data.polygons.foreach_get("normal", n)
        n = n.reshape(-1, 3)
        say += [(n[:, 1] < -0.3).sum(), (n[:, 0] > 0.3).sum(), (n[:, 1] > 0.3).sum(), (n[:, 0] < -0.3).sum()]
    return int(np.argmax(say))


def yerlestir(nesneler, x, y, yon, z=0.0):
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(yon), 4, "Z")
    for o in nesneler:
        o.matrix_world = m


def goster(nesneler, acik):
    for o in nesneler:
        o.hide_render = o.hide_viewport = not acik


def yere_koy(nesneler, x, y, yon, z=0.0, boy=1.0):
    a, b = sinir(nesneler)
    orta = Vector(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, a[2]))
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(yon), 4, "Z") @ Matrix.Scale(boy, 4) @ Matrix.Translation(-orta)
    tasi(nesneler, m)
    return m


def trim_malzeme(j, depo, karbon=False):
    yol = ("trim", j.get("yol"))
    if yol in depo:
        return depo[yol]
    m, ag, b = yeni_malzeme((j.get("ad") or "trim")[:50])
    depo[yol] = m
    tum = j.get("tum_dokular") or {}
    c = param_renk(j, "TrimColor", [0.02, 0.02, 0.02])
    im = resim(dolu_doku(tum, "BaseColor"), True)
    if im:
        ag.links.new(dokunode(ag, im).outputs["Color"], b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (*c, 1)
    b.inputs["Roughness"].default_value = max(0.12, sayi(j, "Trim_Roughness", 0.3))
    b.inputs["Metallic"].default_value = sayi(j, "Trim_Metallic", 0.0)
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.8, 0.08
    nim = resim(dolu_doku(tum, "Normal", "PM_Normals"), False)
    if nim and "NormalNoise" not in (tum.get("Normal") or ""):
        normal_bagla(ag, b, nim, 0.8)
    if karbon:
        k = ag.nodes.new("ShaderNodeTexChecker")
        uv = ag.nodes.new("ShaderNodeTexCoord")
        ag.links.new(uv.outputs["Object"], k.inputs["Vector"])
        k.inputs["Scale"].default_value = 170
        ag.links.new(renk_karis(ag, k.outputs["Fac"], (0.012, 0.012, 0.015), (0.045, 0.045, 0.052)), b.inputs["Base Color"])
    return m


def araba_kur(p, veri, kol, direksiyon=0.0):
    bilgi, depo, boya = veri["malzemeler"], {}, RENK.get(p["kimlik"])
    g = p["govde"]
    ref = kemikler(g["iskelet"])
    govde = model_al(g, kol)

    def govde_mal(y):
        j = bilgi.get(y["malzeme"]) or {}
        ad = j.get("ad") or ""
        tum = j.get("tum_dokular") or {}
        if "Masked" in (j.get("karisim") or "") and not dolu_doku(tum, "Albedo", "PM_Diffuse", "Diffuse"):
            return seffaf()
        if re.search(r"Trim|Plastic", ad) and "Chassis" not in ad:
            return trim_malzeme(j, depo, "Secondary" in ad)
        return arac_malzeme(y["malzeme"], y["yuva"], bilgi, boya, False, depo)

    for o in govde:
        yuvalari_boya(o, g["yuvalar"], govde_mal)
    t = p["teker_model"]
    ham = model_al(t, kol)
    a, b = sinir(ham)
    tasi(ham, Matrix.Translation((-(a[0] + b[0]) / 2, 0, -(a[2] + b[2]) / 2)))
    kay = (a[1] + b[1]) / 2
    for o in ham:
        yuvalari_boya(o, t["yuvalar"], lambda y: arac_malzeme(y["malzeme"], y["yuva"], bilgi, None, True, depo))
        yaz("  lastik ayrımı: %s, oran %.2f" % lastik_ayir(o.data))
    ic = np.concatenate([np.array([v.co for v in o.data.vertices]) for o in ham])
    r0 = (b[2] - a[2]) / 2
    dis = float(ic[np.hypot(ic[:, 0], ic[:, 2]) < r0 * 0.55, 1].mean()) - kay
    tekerler, alt, adet = [], {}, len(ham)
    yaz(f"  teker modeli: yarıçap {r0:.3f}, en {b[1] - a[1]:.3f}, yan kayma {kay:.3f}, dış yüz {dis:+.3f}")
    gv = np.concatenate([np.array([v.co for v in o.data.vertices]) for o in govde])
    for s in g["soketler"]:
        e = re.fullmatch(r"Socket_([FB])([LR])_Wheel", s["ad"])
        if not e:
            continue
        yer = ref[s["kemik"]] @ np.array([*s["yer"], 1.0])
        merkez = Vector((yer[0] * 0.01, -yer[1] * 0.01, yer[2] * 0.01))
        sol = merkez.y > 0
        cevir = Matrix.Rotation(math.pi, 4, "Z") if (dis > 0) != sol else Matrix()
        r = r0 * s["boy"][0]
        dis_y = abs(merkez.y) + s["boy"][1] * ((b[1] - a[1]) / 2 + kay * (1 if dis > 0 else -1))
        k = gv[(np.abs(gv[:, 0] - merkez.x) < r * 1.15) & (gv[:, 1] * merkez.y > 0) & (gv[:, 2] > merkez.z - r * 0.2)]
        kemer = float(np.abs(k[:, 1]).max()) if len(k) else dis_y
        ice = min(0.055, max(0.0, dis_y - kemer + 0.004))
        merkez.y -= math.copysign(ice, merkez.y)
        yaz(f"  {s['ad']}: lastik dışı {dis_y:.3f}, çamurluk {kemer:.3f}, içe {ice:.3f}")
        don = Matrix.Rotation(math.radians(direksiyon if e.group(1) == "F" else 0), 4, "Z")
        egik = Matrix.Rotation(0.4 + 0.9 * len(tekerler), 4, "Y")
        olcu = Matrix.Diagonal((s["boy"][0], s["boy"][1], s["boy"][2], 1))
        grup = []
        for o in ham:
            y = bpy.data.objects.new("teker", o.data.copy())
            kol.objects.link(y)
            y.data.transform(Matrix.Translation(merkez) @ don @ cevir @ egik @ olcu)
            grup.append(y)
        tekerler += grup
        alt.setdefault(e.group(1), []).append((merkez.x, float(sinir(grup)[0][2])))
    for o in ham:
        bpy.data.objects.remove(o)
    ox, oz = np.mean([k[0] for k in alt["F"]]), np.mean([k[1] for k in alt["F"]])
    ax, az = np.mean([k[0] for k in alt["B"]]), np.mean([k[1] for k in alt["B"]])
    egim = math.atan2(oz - az, ox - ax)
    d = Matrix.Rotation(egim, 4, "Y") @ Matrix.Translation((-ax, 0, -az))
    hepsi = govde + tekerler
    tasi(hepsi, d)
    a, b = sinir(hepsi)
    tasi(hepsi, Matrix.Translation((-(a[0] + b[0]) / 2, 0, -0.016)))
    derin = []
    for o in tekerler:
        v = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", v)
        v = v.reshape(-1, 3)
        derin.append(float(v[:, 2].min()))
        v[:, 2] = np.maximum(v[:, 2], 0.0005)
        o.data.vertices.foreach_set("co", v.ravel())
        o.data.update()
    govde_v = np.concatenate([np.array([v.co for v in o.data.vertices]) for o in govde])
    a, b = sinir(hepsi)
    yaz(f"{p['kimlik']}: {b[0] - a[0]:.2f} x {b[1] - a[1]:.2f} x {b[2] - a[2]:.2f} m, eğim {math.degrees(egim):.2f}°, yere değme {[round(x, 3) for x in derin]}, gövde altı {govde_v[:, 2].min():.2f}")
    return hepsi


def kaplama(ag, ad, veri, olcek, alan_="renk"):
    dosya = (veri["kaplamalar"].get(ad) or {}).get(alan_)
    im = resim(dosya, alan_ == "renk")
    if not im:
        return None
    n = dokunode(ag, im)
    n.projection, n.projection_blend = "BOX", 0.25
    g = ag.nodes.new("ShaderNodeNewGeometry")
    m = ag.nodes.new("ShaderNodeMapping")
    m.inputs["Scale"].default_value = (olcek,) * 3
    ag.links.new(g.outputs["Position"], m.inputs[0])
    ag.links.new(m.outputs[0], n.inputs[0])
    return n.outputs["Color"]


def gurul(ag, olcek, ayrinti=4, boz=0.0):
    n = ag.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Distortion"].default_value = olcek, ayrinti, boz
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Position"], n.inputs["Vector"])
    return n.outputs[0]


def carpim(ag, renk, deger, a, b, d0=0.3, d1=0.7):
    return renk_karis(ag, 1.0, renk, renk_karis(ag, aralik(ag, deger, d0, d1), (a, a, a), (b, b, b)), "MULTIPLY")


def beton(ad, veri, doku, olcek, ton, kaba=0.75):
    m, ag, b = yeni_malzeme(ad)
    c = kaplama(ag, doku, veri, olcek)
    if c is None:
        c = renk_karis(ag, gurul(ag, 1.2, 6), (0.16, 0.16, 0.17), (0.26, 0.26, 0.27))
    c = renk_karis(ag, 1.0, c, ton, "MULTIPLY")
    c = carpim(ag, c, gurul(ag, 0.5, 5, 0.6), 0.62, 1.18)
    yer = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Position"], yer.inputs[0])
    kir = matematik(ag, "MULTIPLY", aralik(ag, yer.outputs[2], 0.0, 0.7, ters=True), aralik(ag, gurul(ag, 2.4, 5), 0.35, 0.62))
    ag.links.new(renk_karis(ag, matematik(ag, "MULTIPLY", kir, 0.7), c, (0.020, 0.018, 0.020)), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = kaba
    bp = ag.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = 0.35, 0.012
    ag.links.new(gurul(ag, 14, 6), bp.inputs["Height"])
    ag.links.new(bp.outputs[0], b.inputs["Normal"])
    return m


def zemin_malzeme(veri):
    m, ag, b = yeni_malzeme("zemin")
    c = kaplama(ag, "T_PolishedConcrete_DarkGrey", veri, 0.22) or kaplama(ag, "T_Neo_SmoothConcrete_Dark", veri, 0.22)
    if c is None:
        c = renk_karis(ag, gurul(ag, 0.9, 6), (0.05, 0.05, 0.055), (0.10, 0.10, 0.11))
    c = renk_karis(ag, 1.0, c, (0.78, 0.78, 0.92), "MULTIPLY")
    c = carpim(ag, c, gurul(ag, 0.35, 5, 0.8), 0.6, 1.2)
    islak = aralik(ag, gurul(ag, 0.28, 4, 1.1), 0.46, 0.56)
    leke = aralik(ag, gurul(ag, 1.7, 5, 1.5), 0.62, 0.72)
    c = renk_karis(ag, matematik(ag, "MULTIPLY", leke, 0.65), c, (0.012, 0.011, 0.013))
    ag.links.new(renk_karis(ag, matematik(ag, "MULTIPLY", islak, 0.55), c, (0.010, 0.010, 0.014)), b.inputs["Base Color"])
    kaba = matematik(ag, "ADD", 0.17, matematik(ag, "MULTIPLY", gurul(ag, 3.0, 6), 0.22), kis=False)
    ag.links.new(sayi_karis(ag, islak, kaba, 0.035), b.inputs["Roughness"])
    b.inputs["Specular IOR Level"].default_value = 0.6
    bp = ag.nodes.new("ShaderNodeBump")
    bp.inputs["Distance"].default_value = 0.004
    ag.links.new(sayi_karis(ag, islak, 0.45, 0.02), bp.inputs["Strength"])
    ag.links.new(gurul(ag, 26, 5), bp.inputs["Height"])
    ag.links.new(bp.outputs[0], b.inputs["Normal"])
    return m


def boya_cizgi(ad, renk):
    m, ag, b = yeni_malzeme(ad)
    b.inputs["Roughness"].default_value = 0.38
    b.inputs["Base Color"].default_value = (*renk, 1)
    asin = matematik(ag, "MAXIMUM", aralik(ag, gurul(ag, 5.5, 6), 0.56, 0.62), aralik(ag, gurul(ag, 38, 3), 0.62, 0.70))
    ag.links.new(matematik(ag, "SUBTRACT", 1.0, asin), b.inputs["Alpha"])
    return m


def yer_seridi(noktalar, en, mal, kol, z=0.0015):
    p = np.array(noktalar, float)
    d = np.gradient(p, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    n = np.c_[-d[:, 1], d[:, 0]] * en / 2
    v = []
    for a, k in zip(p, n):
        v += [(a[0] - k[0], a[1] - k[1], z), (a[0] + k[0], a[1] + k[1], z)]
    return nesne("serit", v, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(p) - 1)], mal, kol)


def boru(noktalar, r, mal, kol, n=14):
    c = bpy.data.curves.new("boru", "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", r, 4
    s = c.splines.new("POLY")
    s.points.add(len(noktalar) - 1)
    for q, p in zip(s.points, noktalar):
        q.co = (*p, 1)
    c.materials.append(mal)
    o = bpy.data.objects.new("boru", c)
    kol.objects.link(o)
    return o


def cember(r, kalin, yer, kol, guc, parca=36, mal=None):
    k = 10
    for d in range(parca):
        v, f = [], []
        a = np.linspace(2 * math.pi * d / parca, 2 * math.pi * (d + 1) / parca, 6)
        for x in a:
            for y in np.linspace(0, 2 * math.pi, k, endpoint=False):
                q = r + kalin * math.cos(y)
                v.append((yer[0] + q * math.cos(x), yer[1] + kalin * math.sin(y), yer[2] + q * math.sin(x)))
        for i in range(len(a) - 1):
            for j in range(k):
                f.append((i * k + j, (i + 1) * k + j, (i + 1) * k + (j + 1) % k, i * k + (j + 1) % k))
        t = 0.5 + 0.5 * math.cos((a[0] + a[-1]) / 2)
        nesne("cember", v, f, mal or isik_malzeme("cember", gecis(t), guc), kol, True)


def petek_tavan(z, x1, y0, y1, guc, kol):
    s, en = 0.92, 0.030
    kenar = set()
    for i in range(-8, 9):
        for j in range(-20, 40):
            x, y = s * 1.5 * i, s * math.sqrt(3) * (j + 0.5 * (i % 2))
            if abs(x) > x1 or not y0 < y < y1:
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
    nesne("petek", v, f, isik_malzeme("petek", (0.80, 0.88, 1.0), guc), kol)


def yazi3(metin, yer, boy, mal, kol, don=(math.pi / 2, 0, 0), kalin=0.0):
    c = bpy.data.curves.new("yazi", "FONT")
    c.body, c.size, c.extrude, c.align_x, c.align_y = metin, boy, kalin, "CENTER", "CENTER"
    y = os.path.join(KOK, "yazi.ttf")
    if os.path.exists(y):
        c.font = bpy.data.fonts.load(y, check_existing=True)
    c.materials.append(mal)
    o = bpy.data.objects.new("yazi", c)
    kol.objects.link(o)
    o.location, o.rotation_euler = yer, don
    return o


def esya_koy(veri, ad, x, y, yon, kol, depo, boy=1.0, z=0.0, isik=None):
    p = veri["esyalar"].get(ad)
    if not p or not p.get("dosya"):
        yaz(f"eşya yok: {ad}")
        return []
    o_ = model_al(p, kol)
    for o in o_:
        def bul(s):
            if "Tire" in ad and "Tire" not in ((veri["malzemeler"].get(s["malzeme"]) or {}).get("doku") or {}).get("renk", ""):
                m = bpy.data.materials.get("kaucuk")
                if not m:
                    m, _, b = yeni_malzeme("kaucuk")
                    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.018, 0.018, 0.020, 1), 0.72
                return m
            m = harita_malzeme(s["malzeme"], veri["malzemeler"], depo, ad) or seffaf()
            if isik and m.use_nodes:
                for n in m.node_tree.nodes:
                    if n.type == "BSDF_PRINCIPLED" and n.inputs["Emission Color"].is_linked:
                        n.inputs["Emission Strength"].default_value = isik
            return m
        yuvalari_boya(o, p["yuvalar"], bul)
    onu = on_yuz(o_)
    yere_koy(o_, x, y, yon - 90 * onu, z, boy)
    a, b = sinir(o_)
    yaz(f"  {ad}: {np.round(a, 2)} … {np.round(b, 2)}")
    return o_


def garaj(veri, kol):
    depo = {}
    zemin = nesne("zemin", [(-10, -16, 0), (10, -16, 0), (10, 40, 0), (-10, 40, 0)], [(0, 1, 2, 3)], zemin_malzeme(veri), kol)
    duvar = beton("duvar", veri, "T_Bunker_Concrete_Wall_A", 0.24, (0.62, 0.62, 0.70))
    tavan = beton("tavan", veri, "T_Bunker_Concrete_Ceiling_A", 0.22, (0.40, 0.40, 0.46), 0.85)
    kolon = beton("kolon", veri, "T_Clean_Concrete", 0.35, (0.55, 0.55, 0.62))
    panel, ag, b = yeni_malzeme("panel")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.030, 0.032, 0.046, 1), 0.7, 0.38
    dalga = ag.nodes.new("ShaderNodeTexWave")
    dalga.bands_direction = "Y"
    dalga.inputs["Scale"].default_value = 2.6
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Position"], dalga.inputs["Vector"])
    bp = ag.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = 0.8, 0.02
    ag.links.new(dalga.outputs["Fac"], bp.inputs["Height"])
    ag.links.new(bp.outputs[0], b.inputs["Normal"])
    metal, _, b = yeni_malzeme("metal")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.30, 0.31, 0.34, 1), 1.0, 0.36
    koyu, _, b = yeni_malzeme("koyu_metal")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.022, 0.022, 0.028, 1), 0.85, 0.34
    H = 4.6
    for s in (-1, 1):
        nesne("duvar", [(s * 9, -16, 0), (s * 9, 40, 0), (s * 9, 40, H), (s * 9, -16, H)], [(0, 1, 2, 3)], duvar, kol)
        for y in np.arange(1.0, 39, 6.0):
            kutu("panel", (s * 8.93, y + 3, 2.1), (0.10, 4.6, 2.6), panel, kol)
            kutu("panel_isik", (s * 8.86, y + 3, 0.72), (0.03, 4.4, 0.05), isik_malzeme("panel_isik", gecis(0.06 if s < 0 else 0.94), 6), kol)
    nesne("tavan", [(-10, -16, H), (10, -16, H), (10, 40, H), (-10, 40, H)], [(0, 1, 2, 3)], tavan, kol)
    nesne("arka", [(-10, 38, 0), (10, 38, 0), (10, 38, H), (-10, 38, H)], [(0, 1, 2, 3)], duvar, kol)
    sari, mor = boya_cizgi("sari_cizgi", (0.55, 0.36, 0.02)), boya_cizgi("beyaz_cizgi", (0.62, 0.62, 0.66))
    for no, y in enumerate(np.arange(4.4, 38, 5.6)):
        kutu("kiris", (0, y, H - 0.24), (18, 0.42, 0.48), tavan, kol)
        for s in (-1, 1):
            x = s * 5.75
            kutu("kolon", (x, y, H / 2), (0.62, 0.62, H), kolon, kol)
            kutu("kolon_taban", (x, y, 0.14), (0.72, 0.72, 0.28), koyu, kol)
            for k in (-1, 1):
                kutu("kolon_kose", (x + k * 0.31, y - 0.31, 1.15), (0.05, 0.05, 1.7), koyu, kol)
            kutu("kolon_isik", (x - s * 0.33, y - 0.33, 2.45), (0.045, 0.045, 3.5), isik_malzeme("kolon_isik", gecis(0.02 if s < 0 else 0.98), 7), kol)
            yazi3(f"{'A' if s < 0 else 'B'}{no + 1}", (x, y - 0.315, 1.75), 0.46, mor, kol)
    for x, r, z in ((-4.5, 0.085, 4.22), (-4.24, 0.05, 4.24), (4.4, 0.11, 4.20), (4.75, 0.045, 4.25), (2.1, 0.06, 4.05)):
        boru([(x, -16, z), (x, 38, z)], r, metal, kol)
        for y in np.arange(-1, 38, 2.8):
            kutu("kelepce", (x, y, (z + H) / 2), (0.03, 0.05, H - z), koyu, kol)
    kutu("kanal", (-2.55, 11, 4.12), (0.95, 54, 0.42), metal, kol)
    for y in np.arange(-14, 38, 1.5):
        kutu("kanal_ek", (-2.55, y, 4.12), (1.0, 0.05, 0.47), koyu, kol)
    petek_tavan(4.02, 5.3, -5.5, 6.4, 5.0, kol)
    petek_tavan(4.02, 3.4, 12.0, 37.0, 3.6, kol)
    halka_yer = (0.0, 9.2, 2.12)
    cember(2.10, 0.13, halka_yer, kol, 0, 36, koyu)
    cember(1.95, 0.045, (0, 9.08, 2.12), kol, 9)
    cember(2.27, 0.018, (0, 9.08, 2.12), kol, 6)
    cember(1.76, 0.014, (0, 9.16, 2.12), kol, 6)
    for s in (-1, 1):
        kutu("ayak", (s * 1.45, 9.25, 0.22), (0.5, 0.7, 0.44), koyu, kol)
    kutu("sahne", (0, 9.5, 0.05), (9.2, 2.6, 0.10), koyu, kol)
    kutu("sahne_isik", (0, 8.18, 0.06), (9.2, 0.03, 0.035), isik_malzeme("sahne_isik", gecis(0.5), 9), kol)
    siyah, _, b = yeni_malzeme("ekran")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.008, 0.008, 0.012, 1), 0.10
    for s in (-1, 1):
        kutu("ekran", (s * 4.10, 9.75, 1.95), (3.05, 0.12, 3.0), siyah, kol)
        for no in range(15):
            u = no / 14
            boy = 0.16 + 2.3 * (abs(math.sin(no * 1.9 + 0.7) * math.cos(no * 0.83 + 0.4 * s)) ** 0.9) * (1 - 0.45 * u)
            x = s * (2.78 + 2.64 * u)
            kutu("ses_cubuk", (x, 9.66, 1.95), (0.088, 0.05, boy), isik_malzeme("ses_cubuk", gecis(0.5 + x / 11.5), 7.0), kol)
    esya_koy(veri, "SM_Garage_TireRack_A", 8.1, 2.2, -90, kol, depo)
    esya_koy(veri, "SM_Garage_TirePile_C", -7.5, 5.2, 40, kol, depo)
    esya_koy(veri, "SM_Garage_EngineLift_A", 7.4, 12.5, -60, kol, depo)
    esya_koy(veri, "SM_Garage_Shelves_A", -8.2, 13.5, 90, kol, depo)
    for x in (-5.2, -0.15, 4.9):
        yer_seridi([(x - 0.9, -4.5), (x + 0.5, 4.2)], 0.11, mor, kol)
    yer_seridi([(-9, 4.6), (9, 4.6)], 0.16, sari, kol, 0.0022)
    iz, ag, b = yeni_malzeme("lastik_izi")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.004, 0.004, 0.005, 1), 0.45
    ag.links.new(matematik(ag, "MULTIPLY", aralik(ag, gurul(ag, 9, 5), 0.36, 0.62), 0.75), b.inputs["Alpha"])
    for r, ox, oy, a0, a1 in ((4.6, 3.9, -5.6, 62, 176), (6.05, 3.9, -5.6, 58, 170), (5.4, -5.0, -6.4, 4, 92), (6.8, -5.0, -6.4, 8, 88)):
        a = np.radians(np.linspace(a0, a1, 60))
        yer_seridi(np.c_[ox + r * np.cos(a), oy + r * np.sin(a)], 0.23, iz, kol, 0.0030)
    return depo


def yumusat(o, en):
    b = o.modifiers.new("pah", "BEVEL")
    b.width, b.segments, b.limit_method = en, 3, "ANGLE"


def kasa(x, y, en, der, yuk, kol):
    once = set(kol.objects)
    siyah, ag, b = yeni_malzeme("kasa_siyah")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.012, 0.012, 0.016, 1), 0.42
    bp = ag.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = 0.25, 0.002
    ag.links.new(gurul(ag, 160, 2), bp.inputs["Height"])
    ag.links.new(bp.outputs[0], b.inputs["Normal"])
    alu, ag, b = yeni_malzeme("kasa_alu")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value = (0.62, 0.63, 0.66, 1), 1.0
    ag.links.new(sayi_karis(ag, gurul(ag, 45, 5), 0.18, 0.46), b.inputs["Roughness"])
    yumusat(kutu("kasa", (x, y, yuk / 2), (en, der, yuk), siyah, kol), 0.006)
    a, c, k = en / 2, der / 2, 0.028
    for i in (-1, 1):
        for j in (-1, 1):
            yumusat(kutu("kasa_kenar", (x + i * a, y + j * c, yuk / 2), (k, k, yuk), alu, kol), 0.005)
        for z in (0.014, yuk * 0.72, yuk - 0.004):
            yumusat(kutu("kasa_kenar", (x + i * a, y, z), (k, der, k), alu, kol), 0.005)
            yumusat(kutu("kasa_kenar", (x, y + i * c, z), (en, k, k), alu, kol), 0.005)
        for j in (-1, 1):
            for z in (0.03, yuk - 0.012):
                bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.032, location=(x + i * a, y + j * c, z))
                o = bpy.context.object
                for q in list(o.users_collection):
                    q.objects.unlink(o)
                kol.objects.link(o)
                o.data.materials.append(alu)
                o.data.shade_smooth()
        yumusat(kutu("kasa_kilit", (x + i * en * 0.28, y - c - 0.008, yuk * 0.72), (0.085, 0.02, 0.10), alu, kol), 0.005)
    return [o for o in kol.objects if o not in once]


def cam_malzeme():
    m, ag, b = yeni_malzeme("vitrin_cam")
    ag.nodes.remove(b)
    gecir, yansi = ag.nodes.new("ShaderNodeBsdfTransparent"), ag.nodes.new("ShaderNodeBsdfAnisotropic")
    gecir.inputs[0].default_value, yansi.inputs["Roughness"].default_value = (0.95, 0.97, 1.0, 1), 0.02
    fr, kar = ag.nodes.new("ShaderNodeFresnel"), ag.nodes.new("ShaderNodeMixShader")
    fr.inputs[0].default_value = 1.35
    ag.links.new(fr.outputs[0], kar.inputs[0])
    ag.links.new(gecir.outputs[0], kar.inputs[1])
    ag.links.new(yansi.outputs[0], kar.inputs[2])
    ag.links.new(kar.outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return m


def boru_duvar(ad, x, y, r, z0, z1, mal, kol, kapak=False, n=96):
    o = silindir(ad, r, z0, z1, mal, kol, n, kapak)
    o.data.transform(Matrix.Translation((x, y, 0)))
    if not kapak:
        o.data.shade_smooth()
    return o


def vitrin(veri, x, y, taban, yuk, boy, kol):
    once = set(kol.objects)
    koyu, _, b = yeni_malzeme("vitrin_metal")
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.016, 0.016, 0.022, 1), 0.9, 0.26
    p = veri["kazma"]
    kazma, depo = model_al(p, kol), {}
    for o in kazma:
        yuvalari_boya(o, p["yuvalar"], lambda q: kazma_malzeme(veri["malzemeler"].get(q["malzeme"]) or {}, depo))
    a, b = sinir(kazma)
    cekirdek = Vector((C @ kemikler(p["iskelet"])["dyn_centroidShard"])[:3, 3])
    orta = Vector((a + b) / 2)
    m = Matrix.Rotation(math.radians(9), 4, "Y") @ Matrix.Rotation(math.radians(-80), 4, "Z") @ Matrix.Scale(boy, 4) @ Matrix.Translation(-orta)
    tasi(kazma, m)
    a, b = sinir(kazma)
    kay = Matrix.Translation((x - (a[0] + b[0]) / 2, y - (a[1] + b[1]) / 2, taban + yuk / 2 - (a[2] + b[2]) / 2))
    tasi(kazma, kay)
    m = kay @ m
    r = max(math.hypot(q.co.x - x, q.co.y - y) for o in kazma for q in o.data.vertices) + 0.025
    for z0, z1, q in ((0, 0.06, r + 0.09), (0.06, taban, r + 0.03), (taban + yuk, taban + yuk + 0.12, r + 0.03)):
        boru_duvar("vitrin_govde", x, y, q, z0, z1, koyu, kol, True)
    for z, t in ((0.075, 0.55), (taban - 0.03, 0.30), (taban + yuk + 0.02, 0.62)):
        boru_duvar("vitrin_isik", x, y, r + 0.036, z, z + 0.018, isik_malzeme("vitrin_isik", gecis(t), 8), kol)
    boru_duvar("vitrin_zemin", x, y, r * 0.80, taban, taban + 0.012, isik_malzeme("vitrin_zemin", (0.30, 0.42, 1.0), 2.2), kol, True)
    cam = boru_duvar("vitrin_cam", x, y, r, taban, taban + yuk, cam_malzeme(), kol)
    u = m @ cekirdek
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.030, location=u)
    o = bpy.context.object
    for q in list(o.users_collection):
        q.objects.unlink(o)
    kol.objects.link(o)
    o.name = "vitrin_cekirdek"
    o.data.materials.append(isik_malzeme("cekirdek", (0.10, 0.75, 1.0), 26))
    o.data.shade_smooth()
    L = bpy.data.lights.new("cekirdek", "POINT")
    L.color, L.energy, L.shadow_soft_size = (0.10, 0.62, 1.0), 9, 0.03
    o = bpy.data.objects.new("vitrin_nokta", L)
    kol.objects.link(o)
    o.location, o.visible_camera = u, False
    ust = alan((x, y, taban + yuk - 0.02), (x, y, 0), (0.34, 0.34), (0.80, 0.86, 1.0), 20, kol)
    yan = alan((x - 0.9, y - 1.5, 1.7), (x, y, taban + yuk / 2), (0.3, 1.1), (0.85, 0.60, 1.0), 30, kol)
    alici = bpy.data.collections.new("vitrin_alan")
    for o in kazma:
        alici.objects.link(o)
    ust.light_linking.receiver_collection = yan.light_linking.receiver_collection = alici
    a, b = sinir(kazma)
    yaz(f"  vitrin kazma {np.round(a, 2)} … {np.round(b, 2)}, çekirdek {np.round(u, 2)}, cam yarıçapı {r:.2f}, tavan boşluğu {taban + yuk - b[2]:.2f}")
    return [o for o in kol.objects if o not in once], kazma, cam


def huzme(yer, hedef, r, renk, guc, kol):
    m, ag, b = yeni_malzeme("huzme")
    ag.nodes.remove(b)
    m.cycles.emission_sampling = "NONE"
    boyun = ag.nodes.new("ShaderNodeAttribute")
    boyun.attribute_name = "yol"
    yuz = ag.nodes.new("ShaderNodeLayerWeight")
    yuz.inputs[0].default_value = 0.5
    kenar = matematik(ag, "POWER", matematik(ag, "SUBTRACT", 1.0, yuz.outputs["Facing"]), 2.6)
    sol = matematik(ag, "POWER", matematik(ag, "SUBTRACT", 1.0, boyun.outputs["Fac"]), 1.7)
    toz = matematik(ag, "MULTIPLY_ADD", gurul(ag, 1.1, 5, 0.8), 1.3, -0.12)
    e = ag.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*renk, 1)
    ag.links.new(matematik(ag, "MULTIPLY", matematik(ag, "MULTIPLY", matematik(ag, "MULTIPLY", kenar, sol), toz), guc), e.inputs[1])
    t = ag.nodes.new("ShaderNodeAddShader")
    ag.links.new(ag.nodes.new("ShaderNodeBsdfTransparent").outputs[0], t.inputs[0])
    ag.links.new(e.outputs[0], t.inputs[1])
    ag.links.new(t.outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    n, k = 64, 24
    boy = (Vector(hedef) - Vector(yer)).length
    v, f, yol = [], [], []
    for i in range(k + 1):
        u = i / k
        for a in np.linspace(0, 2 * math.pi, n, endpoint=False):
            q = 0.05 + (r - 0.05) * u
            v.append((q * math.cos(a), q * math.sin(a), -boy * u))
            yol.append(u)
    for i in range(k):
        for a in range(n):
            f.append((i * n + a, i * n + (a + 1) % n, (i + 1) * n + (a + 1) % n, (i + 1) * n + a))
    o = nesne("huzme", v, f, m, kol, True)
    o.data.attributes.new("yol", "FLOAT", "POINT").data.foreach_set("value", yol)
    o.location = yer
    o.rotation_euler = (Vector(hedef) - Vector(yer)).to_track_quat("-Z", "Y").to_euler()
    o.visible_shadow = o.visible_diffuse = False
    return o


def toz_tane(kol, adet=150):
    r_ = np.random.default_rng(21)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    ana_ = bpy.context.object
    for q in list(ana_.users_collection):
        q.objects.unlink(ana_)
    aglar = []
    for renk in ((0.25, 0.65, 1.0), (1.0, 0.25, 0.75), (0.75, 0.70, 1.0)):
        g = ana_.data.copy()
        g.materials.append(isik_malzeme("toz", renk, 9))
        g.materials[0].cycles.emission_sampling = "NONE"
        aglar.append(g)
    yeni = []
    for i in range(adet):
        o = bpy.data.objects.new("toz", aglar[i % 3])
        kol.objects.link(o)
        o.location = (r_.uniform(-4.5, 4.5), r_.uniform(-2.0, 8.0), r_.uniform(0.4, 3.4))
        o.scale = (r_.uniform(0.0025, 0.0070),) * 3
        yeni.append(o)
    bpy.data.objects.remove(ana_)
    return yeni


def isiklar(kol):
    alan((-6.8, -2.6, 2.5), (-2.4, 1.2, 0.8), (3.0, 1.6), (0.06, 0.45, 1.0), 420, kol)
    alan((6.8, -2.4, 2.4), (2.6, 1.0, 0.7), (3.0, 1.6), (1.0, 0.08, 0.50), 380, kol)
    for y, t in ((13.5, 0.15), (13.5, 0.85), (21, 0.35), (21, 0.65), (30, 0.5)):
        alan(((t - 0.5) * 14, y, 3.9), ((t - 0.5) * 20, y + 2.0, 0.6), (2.6, 2.6), gecis(t), 620, kol)
    yeni = []
    for x, hx, t in ((-6.4, -1.6, 0.04), (-4.6, -5.6, 0.12), (-2.9, 1.9, 0.30), (2.9, -1.9, 0.72), (4.6, 5.6, 0.90), (6.4, 1.6, 0.97)):
        yeni.append(huzme((x, 7.9, 4.35), (hx, 6.6, 0.0), 0.62, gecis(t), 0.85, kol))
        kutu("huzme_kafa", (x, 7.9, 4.42), (0.26, 0.26, 0.24), bpy.data.materials["koyu_metal"], kol)
    return yeni


def kisi_isik(kol, x, y, yakin):
    u = 1.0 if yakin else 1.7
    h = (x, y, 1.42 if yakin else 1.12)
    beyaz = [alan((x - 1.35 * u, y - 2.0 * u, 2.35 + 0.5 * (u - 1)), h, (0.9 * u, 0.7 * u), (1.0, 0.94, 0.90), 55 * u * u, kol)]
    dolgu = [alan((x + 1.7 * u, y - 1.5 * u, 1.5), h, (0.8 * u, 1.2 * u), (0.72, 0.66, 1.0), 20 * u * u, kol)]
    arka = [alan((x - 1.5 * u, y + 1.35 * u, 2.25), h, (0.5 * u, 1.3 * u), (0.08, 0.48, 1.0), 95 * u * u, kol), alan((x + 1.45 * u, y + 1.45 * u, 2.2), h, (0.5 * u, 1.3 * u), (1.0, 0.10, 0.52), 95 * u * u, kol)]
    return beyaz + dolgu + arka


def araba_isik(kol, nesneler, x, y, renk, guc):
    grup = [
        alan((x * 0.80, y - 2.6, 3.8), (x, y, 0.8), (3.4, 0.7), renk, guc, kol),
        alan((x * 0.95, y + 1.6, 3.9), (x, y, 0.9), (3.2, 0.5), (0.9, 0.93, 1.0), guc * 0.6, kol),
    ]
    alici = bpy.data.collections.new("araba_alan")
    for o in nesneler:
        alici.objects.link(o)
    for o in grup:
        o.light_linking.receiver_collection = alici
    return grup


def arka_far_sondur(nesneler):
    for m in {m for o in nesneler for m in o.data.materials if m and m.use_nodes}:
        for n in m.node_tree.nodes:
            if n.type == "MIX" and not n.inputs[6].is_linked and tuple(round(x, 2) for x in n.inputs[6].default_value[:3]) in ((1.0, 0.03, 0.01), (1.0, 0.03, 0.02)):
                n.inputs[6].default_value = (0, 0, 0, 1)


def farlar(kol, arabalar):
    yeni = []
    for p, (x, y, yon) in arabalar:
        a, b = sinir(p)
        m = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(math.radians(yon), 4, "Z")
        for s in (-1, 1):
            L = bpy.data.lights.new("far", "SPOT")
            L.energy, L.spot_size, L.spot_blend, L.shadow_soft_size, L.color = 55, 0.95, 0.85, 0.05, (0.90, 0.95, 1.0)
            o = bpy.data.objects.new("far", L)
            kol.objects.link(o)
            o.matrix_world = m @ Matrix.Translation((b[0] + 0.07, s * b[1] * 0.70, b[2] * 0.47)) @ Matrix.Rotation(math.radians(-78), 4, "Y")
            yeni.append(o)
    return yeni


def plan(kam, grup, gen):
    s = bpy.context.scene
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    c, m = kam.data, kam.matrix_world
    oran = s.render.resolution_y / s.render.resolution_x
    yuk = int(gen * oran * 0.5)
    satir, say = [], {}
    for j in range(yuk):
        r = ""
        for i in range(gen):
            v = Vector((((i + 0.5) / gen - 0.5) * 36, (0.5 - (j + 0.5) / yuk) * 36 * oran, -c.lens))
            var, _, _, _, o, _ = s.ray_cast(dg, m.translation, (m.to_3x3() @ v).normalized())
            h = next((k for k, g in grup.items() if var and o.name in g), None)
            if h is None:
                ad = o.name if var else ""
                h = "o" if ad.startswith("cember") else "|" if ad.startswith("kolon") else "_" if ad.startswith(("zemin", "serit")) else "#" if ad.startswith(("SM_", "S_")) else "=" if ad.startswith(("petek", "tavan", "kiris")) else "[" if ad.startswith("kasa") else "."
            r += h
            say[h] = say.get(h, 0) + 1
        satir.append(r)
    top = sum(say.values())
    return satir, "\n".join(satir) + "\n" + " ".join(f"{k}:%{100 * v / top:.0f}" for k, v in sorted(say.items(), key=lambda x: -x[1]))


def pus_malzeme():
    m, ag, b = yeni_malzeme("pus")
    ag.nodes.remove(b)
    e = ag.nodes.new("ShaderNodeEmission")
    k = ag.nodes.new("ShaderNodeCameraData")
    yer = ag.nodes.new("ShaderNodeSeparateXYZ")
    ag.links.new(ag.nodes.new("ShaderNodeNewGeometry").outputs["Position"], yer.inputs[0])
    kanal = ag.nodes.new("ShaderNodeCombineColor")
    for i, (kay, son) in enumerate(((k.outputs["View Distance"], 50.0), (yer.outputs[2], 5.0))):
        d_ = ag.nodes.new("ShaderNodeMapRange")
        d_.inputs["From Min"].default_value, d_.inputs["From Max"].default_value = 0.0, son
        ag.links.new(kay, d_.inputs["Value"])
        ag.links.new(d_.outputs["Result"], kanal.inputs[i])
    ag.links.new(gurul(ag, 0.55, 5, 1.2), kanal.inputs[2])
    ag.links.new(kanal.outputs[0], e.inputs[0])
    ag.links.new(e.outputs[0], next(n for n in ag.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return m


def olc(satir):
    s = bpy.context.scene
    r = s.render
    r.resolution_percentage, s.cycles.samples = 25, 16
    r.filepath = os.path.join(CIKTI, "deneme.png")
    bpy.ops.render.render(write_still=True)
    tablo = izgara(r.filepath)
    im = bpy.data.images.load(r.filepath)
    p = np.empty(im.size[0] * im.size[1] * 4, dtype=np.float32)
    im.pixels.foreach_get(p)
    p = p.reshape(im.size[1], im.size[0], 4)[::-1, :, :3] @ np.array([0.21, 0.72, 0.07], dtype=np.float32)
    bpy.data.images.remove(im)
    os.remove(r.filepath)
    h, w = p.shape
    ort = {}
    for k in "KDPSMV":
        n = [p[int((j + 0.5) / len(satir) * h), int((i + 0.5) / len(x) * w)] for j, x in enumerate(satir) for i, y in enumerate(x) if y == k]
        ort[k] = float(np.mean(n)) if n else 0.0
    return p, ort, tablo


def ciz(ad, gen, yuk, ornek, pus, satir, isiklar_, genel, saydam):
    s = bpy.context.scene
    r, c, v = s.render, s.cycles, s.view_settings
    r.resolution_x, r.resolution_y, v.exposure = gen, yuk, 0.0
    for tur in range(3):
        p, ort, tablo = olc(satir)
        yaz(f"{ad} ölçüm {tur}: genel {p.mean():.3f}, patlayan %{100 * (p > 0.97).mean():.1f}, karanlık %{100 * (p < 0.03).mean():.0f}, " + " ".join(f"{k}:{x:.3f}" for k, x in ort.items()) + f", pozlama {v.exposure:+.2f}, ışıklar " + " ".join(f"{k}:{g[0].data.energy:.0f}" for k, (g, _) in isiklar_.items()))
        if tur == 2:
            break
        v.exposure = float(np.clip(v.exposure + math.log2(genel / max(0.02, float(p.mean()))) * 0.7, -0.8, 0.8))
        for k, (grup, hedef) in isiklar_.items():
            kat = float(np.clip((hedef / max(0.03, ort[k])) ** 1.6, 0.35, 5.0))
            for o in grup:
                o.data.energy *= kat
    yaz("\n" + tablo)
    if PLAN:
        return
    r.resolution_percentage, c.samples = 100, ornek
    r.filepath = os.path.join(CIKTI, f"{ad}.png")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    yaz(f"{ad}: {time.time() - t0:.0f} sn\n{izgara(r.filepath)}")
    k = bpy.context.view_layer
    for o in saydam:
        o.hide_render = True
    v.view_transform, eski, poz = "Raw", v.view_transform, v.exposure
    v.exposure, k.material_override, c.samples, c.use_denoising = 0.0, pus, 16, False
    r.filepath = os.path.join(CIKTI, f"{ad}_pus.png")
    bpy.ops.render.render(write_still=True)
    v.view_transform, v.exposure, k.material_override, c.use_denoising = eski, poz, None, True
    try:
        v.look = "AgX - Medium High Contrast"
    except TypeError:
        pass


def bak(k, yer, hedef, mm, f, odak):
    k.location = yer
    k.rotation_euler = (Vector(hedef) - Vector(yer)).to_track_quat("-Z", "Y").to_euler()
    k.data.lens, k.data.dof.aperture_fstop, k.data.dof.focus_distance = mm, f, (Vector(odak) - Vector(yer)).length


def oturak(insan):
    en_alt, ys = 9.0, []
    for o in insan:
        g = {x.index for x in o.vertex_groups if x.name in ("pelvis", "deform_glute_l", "deform_glute_r")}
        for v in o.data.vertices:
            if sum(q.weight for q in v.groups if q.group in g) > 0.6:
                en_alt = min(en_alt, v.co.z)
                ys.append(v.co.y)
    return en_alt, float(np.mean(ys))


def kamera_yonu(kisi, kam):
    a = math.radians(-kisi[2])
    x, y = kam[0] - kisi[0], kam[1] - kisi[1]
    v = Vector((x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a), 0)).normalized()
    return (v.x, -v.y, -0.03)


def ana():
    temizle()
    with open(os.path.join(KOK, "sahne.json"), encoding="utf-8") as f:
        veri = json.load(f)
    kol, kol_k = koleksiyon("garaj"), koleksiyon("oyuncular")
    kr, yd = veri["karakter"], veri["yoldas"]
    SAHNE_Z = 0.20
    isler = {
        "banner": dict(boyut=(2040, 720), poz="IdleSit_MM_02_Anim@0.1", insan=(0.12, -3.85, 4), kopek=(0.93, -3.75, -16, SAHNE_Z), san=(-3.62, 1.75, -60), mac=(3.78, 1.35, -121), kam=(0.10, -8.8, 1.02)),
        "pfp": dict(boyut=(1200, 1200), poz="Idle_StandingLeaning_A_CMM@0.1", insan=(-0.05, 0.0, -14), kopek=(0.52, 0.46, -18, 0.745), san=(-1.75, 5.3, -80), mac=(1.75, 5.2, -101), kam=(0.0, -2.7, 1.5)),
    }
    isler = {k: q for k, q in isler.items() if IS in ("hepsi", k)}
    kisiler, kutular = {}, {}
    for ad, q in isler.items():
        x, y, yon = q["insan"]
        insan = canli_kur(kr["parcalar"], kr["pozlar"][q["poz"]], veri, kol_k, zirh_malzeme, yuz_don(kamera_yonu(q["insan"], q["kam"])))
        yere_koy(insan, 0, 0, 0, -0.003)
        z, oy = oturak(insan)
        a, b = sinir(insan)
        yaz(f"  {ad} duruş: {np.round(a, 2)} … {np.round(b, 2)}, oturak {z:.2f}, y {oy:.2f}")
        q["kisi_z"] = SAHNE_Z if ad == "banner" else 0.0
        if ad == "banner":
            oy = max(oy, -0.02)
            kutular[ad] = kasa(x - oy * math.sin(math.radians(yon)), y + oy * math.cos(math.radians(yon)) + 0.07, 0.74, 0.50, z + 0.012, kol)
            for o in kutular[ad]:
                o.location.z += SAHNE_Z
            mal = bpy.data.materials.new("sahne_ust")
            mal, _, b_ = yeni_malzeme("sahne_ust")
            b_.inputs["Base Color"].default_value, b_.inputs["Roughness"].default_value, b_.inputs["Metallic"].default_value = (0.010, 0.010, 0.015, 1), 0.14, 0.3
            kutular[ad] += [boru_duvar("sahne_on", 0.42, -3.8, 1.35, 0, SAHNE_Z, mal, kol, True, 160), boru_duvar("sahne_on_isik", 0.42, -3.8, 1.358, SAHNE_Z - 0.075, SAHNE_Z - 0.045, isik_malzeme("sahne_on_isik", (0.45, 0.35, 1.0), 6), kol, n=160)]
            v_, _, cam = vitrin(veri, -1.12, -1.70, 0.34, 1.42, 0.92, kol)
        else:
            kutular[ad] = kasa(0.57, 0.48, 0.56, 0.50, 0.74, kol)
            v_, _, cam = vitrin(veri, -0.68, 1.40, 0.62, 1.80, 1.0, kol)
        kutular[ad] += v_
        q["cam"] = cam
        kisiler[ad] = insan
    kopek = canli_kur([yd], yd["pozlar"]["DoveSlide_Pose_Sit"], veri, kol_k, kopek_malzeme, otur, True)
    yere_koy(kopek, 0, 0, 0, -0.003)
    pati_duzelt(kopek)
    arabalar = {p["kimlik"]: araba_kur(p, veri, kol_k, -9 if p["kimlik"].endswith("Macht") else 10) for p in veri["arabalar"]}
    mac, san = arabalar["CarBody_Macht"], arabalar["CarBody_SandTote"]
    arka_far_sondur(mac + san)
    garaj(veri, kol)
    huzmeler = isiklar(kol)
    tozlar = toz_tane(kol)
    yaz("mekân kuruldu")
    ayar()
    s = bpy.context.scene
    c = bpy.data.cameras.new("kamera")
    c.sensor_width, c.clip_start, c.sensor_fit = 36, 0.05, "HORIZONTAL"
    c.dof.use_dof = True
    k = bpy.data.objects.new("kamera", c)
    kol.objects.link(k)
    s.camera = k
    pus = pus_malzeme()
    os.makedirs(CIKTI, exist_ok=True)
    harf = {"K": {o.name for n in kisiler.values() for o in n}, "D": {o.name for o in kopek}, "M": {o.name for o in mac}, "S": {o.name for o in san}, "V": {o.name for n in kutular.values() for o in n if o.name.startswith("vitrin")}, "P": {o.name for n in kutular.values() for o in n if "Star" in o.name or "Walker" in o.name}}
    lamba = []
    for ad, q in isler.items():
        insan = kisiler[ad]
        for a in isler:
            goster(kisiler[a] + kutular[a], a == ad)
        yerlestir(insan, *q["insan"], q["kisi_z"])
        yerlestir(kopek, *q["kopek"])
        yerlestir(mac, *q["mac"])
        yerlestir(san, *q["san"])
        for o in lamba:
            bpy.data.objects.remove(o)
        x, y = q["insan"][:2]
        anahtar = kisi_isik(kol, x, y, ad == "pfp")
        hedefler = bpy.data.collections.new("isik_alan")
        for o in insan + kopek:
            hedefler.objects.link(o)
        for o in anahtar:
            o.light_linking.receiver_collection = hedefler
        lamba = farlar(kol, ((mac, q["mac"]), (san, q["san"]))) + anahtar
        lamba += araba_isik(kol, san, *q["san"][:2], (0.55, 0.78, 1.0), 170) + araba_isik(kol, mac, *q["mac"][:2], (0.95, 0.72, 1.0), 120)
        s.render.resolution_x, s.render.resolution_y = q["boyut"]
        bpy.context.view_layer.update()
        n = [o.matrix_world @ v.co for o in insan if "Head" in o.name for v in o.data.vertices]
        kafa = Vector((float(np.mean([v.x for v in n])), float(np.mean([v.y for v in n])), max(v.z for v in n) * 0.45 + min(v.z for v in n) * 0.55))
        yaz(f"{ad} kafa {np.round(kafa, 2)}, tepe {max((o.matrix_world @ v.co).z for o in insan for v in o.data.vertices):.2f}")
        if ad == "banner":
            bak(k, q["kam"], (0.10, 0, 1.06), 40, 5.6, (kafa.x, kafa.y - 0.1, kafa.z))
        else:
            yer = kafa - (Vector((0, 9.08, 2.12)) - kafa).normalized() * 2.6
            bak(k, yer, (kafa.x + 0.07, kafa.y, kafa.z - 0.15), 84, 3.5, (kafa.x, kafa.y - 0.10, kafa.z))
            k.rotation_euler = (k.rotation_euler.to_matrix() @ Matrix.Rotation(math.radians(-2.5), 3, "Z")).to_euler()
        bpy.context.view_layer.update()
        sut = [o for o in kol.objects if o.name.startswith("kolon")]
        govde_v = [o for o in kutular[ad] if o.name.startswith("vitrin") and o.type == "MESH"]
        kasalar = [o for o in kutular[ad] if o.name.startswith("kasa")]
        yaz(f"{ad} çarpışma " + carpisma({"insan": insan, "köpek": kopek, "macht": mac, "sand": san, "kolon": sut, "vitrin": govde_v, "kasa": kasalar}))
        for o in huzmeler + tozlar + [q["cam"]]:
            o.hide_viewport = True
        satir, metin = plan(k, harf, 150 if ad == "banner" else 96)
        for o in huzmeler + tozlar + [q["cam"]]:
            o.hide_viewport = False
        if PLAN:
            yaz(f"{ad} yerleşim\n{metin}")
        ciz(ad, *q["boyut"], ORNEK, pus, satir, {"K": (anahtar, 0.25 if ad == "banner" else 0.28)}, 0.215 if ad == "banner" else 0.225, huzmeler + tozlar + [q["cam"]])
    with open(os.path.join(CIKTI, "klip_profil.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(notlar))


def doku_ozet(dosya, n=12):
    im = resim(dosya, True)
    if not im:
        return None
    w, h = im.size
    v = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(v)
    return v.reshape(h, w, 4)


def tani():
    temizle()
    with open(os.path.join(KOK, "sahne.json"), encoding="utf-8") as f:
        veri = json.load(f)
    kol = koleksiyon("tani")
    for ad, p in [(x["ad"], x) for x in veri["karakter"]["parcalar"]] + [("yoldas", veri["yoldas"]), ("kazma", veri["kazma"])]:
        for o in model_al(p, kol):
            g = o.data
            uv = g.uv_layers[0].data if len(g.uv_layers) else None
            renk = None
            if len(g.color_attributes):
                ca = g.color_attributes[0]
                q = np.empty(len(ca.data) * 4)
                ca.data.foreach_get("color", q)
                renk = (ca.domain, q.reshape(-1, 4))
            gruplar = {}
            bas = [max(((x.weight, o.vertex_groups[x.group].name) for x in v.groups), default=(0, ""))[1] for v in g.vertices]
            for f in g.polygons:
                y = yuva_bul(g.materials[f.material_index].name, p["yuvalar"], f.material_index)
                k = p["yuvalar"][y]["malzeme"] if y is not None else ""
                b = bas[f.vertices[0]]
                if ad == "yoldas":
                    c = renk[1][list(f.loop_indices) if renk[0] == "CORNER" else list(f.vertices)].mean(0) if renk else np.zeros(4)
                    b = f"G{c[1]:.2f}"
                else:
                    b = re.sub(r"(_\\d+)?(_l|_r)$", "", b)
                gruplar.setdefault((k, b), []).append(f)
            for (k, b), yuz in sorted(gruplar.items(), key=lambda x: -len(x[1]))[:70]:
                if len(yuz) < 12:
                    continue
                j = veri["malzemeler"].get(k) or {}
                tum = j.get("tum_dokular") or {}
                m = np.mean([f.center for f in yuz], 0)
                satir = f"TANI {j.get('ad')} {b} yüz {len(yuz)} orta {np.round(m, 2).tolist()}"
                if uv:
                    t = np.array([np.mean([uv[i].uv for i in f.loop_indices], 0) for f in yuz])
                    for ds in ("Diffuse", "PM_Diffuse", "SRM", "Emissive", "PM_Emissive", "Mask", "TechArtMask", "Flipbook Eye Lines Tex"):
                        v = onbellek.setdefault(tum.get(ds), doku_ozet(tum.get(ds)) if tum.get(ds) else None)
                        if v is not None and not re.search("Black|White|Gradient|Spectrum|ThinFilm", tum[ds]):
                            q = v[np.clip(((t[:, 1] % 1) * v.shape[0]).astype(int), 0, v.shape[0] - 1), np.clip(((t[:, 0] % 1) * v.shape[1]).astype(int), 0, v.shape[1] - 1)]
                            satir += f" {ds[:9]}=" + "".join("%02x" % int(255 * min(1, x)) for x in q.mean(0)) + "/" + "".join("%02x" % int(255 * min(1, x)) for x in np.percentile(q, 90, axis=0)[:3])
                yaz(satir)
        for ad2, u, *k in p.get("iskelet", []):
            if "Shard" in ad2 or "Handle" in ad2:
                yaz(f"TANI kemik {ad2} {np.round((C @ kemikler(p['iskelet'])[ad2])[:3, 3], 2).tolist()}")


onbellek = {}

if __name__ == "__main__":
    tani() if IS == "tani" else ana()
