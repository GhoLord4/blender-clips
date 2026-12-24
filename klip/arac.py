import math
import os
import re

import bpy
import numpy as np
from mathutils import Matrix, Vector

import kurgu as kg
from ortak import *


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
    koyu = [x * 0.50 for x in renk]
    acik = [min(1, x * 1.20 + 0.006) for x in renk]
    ag.links.new(renk_karis(ag, kat.outputs[1], acik, koyu), bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = sayi(j, "Metallic_TeamColor", 0.7) * 0.6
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
    return a, kok, sase, donen, boya


def arac_isiklari(arac, sase, kol, poz):
    for y in (1, -1):
        for on, guc, renk in ((True, 60, (1, 0.96, 0.88)), (False, 1, (1, 0.03, 0.02))):
            L = bpy.data.lights.new("far", "SPOT")
            L.color, L.spot_size, L.spot_blend, L.shadow_soft_size = renk, 1.0 if on else 2.4, 0.7, 0.06
            o = bpy.data.objects.new("far", L)
            kol.objects.link(o)
            o.parent = sase
            o.location = ((arac.boy / 2 + 0.06) * (1 if on else -1), y * arac.en * 0.34, arac.yuk * (0.46 if on else 0.56))
            o.rotation_euler = (0, math.radians(-84 if on else 90), 0)
            L.energy = guc
            if not on:
                cizelge(L, "energy", 14 + 90 * np.asarray(poz["fren"], float))


def arac_oynat(poz, kok, sase, donen):
    sifir = np.zeros(kg.KARE)
    cizelge(kok, "location", np.stack([poz["x"], poz["y"], poz["z"]], 1))
    cizelge(kok, "rotation_euler", np.stack([sifir, -poz["egim"], poz["yon"]], 1))
    cizelge(sase, "location", np.stack([sifir, sifir, -0.012 - np.abs(poz["yat"]) * 0.25], 1))
    cizelge(sase, "rotation_euler", np.stack([poz["yat"], -poz["eg"], sifir], 1))
    for ad, (mil, d) in donen.items():
        on = ad.startswith("on")
        if on:
            cizelge(mil, "rotation_euler", np.stack([sifir, sifir, poz["d"]], 1))
        cizelge(d, "rotation_euler", np.stack([sifir, poz["don_on" if on else "don_arka"], sifir], 1))
