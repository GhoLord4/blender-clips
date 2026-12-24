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


def matematik(ag, islem, a, b=None, c=None, kis=None):
    n = ag.nodes.new("ShaderNodeMath")
    n.operation = islem
    n.use_clamp = kis if kis is not None else islem in ("MULTIPLY_ADD", "SUBTRACT", "ADD")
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


def sayi_karis(ag, oran, a, b):
    n = ag.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    for soket, x in ((n.inputs[0], oran), (n.inputs[2], a), (n.inputs[3], b)):
        if isinstance(x, (int, float)):
            soket.default_value = x
        else:
            ag.links.new(x, soket)
    return n.outputs[0]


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


def isikli(ad, renk, guc):
    m, _, b = yeni_malzeme(ad)
    b.inputs["Base Color"].default_value = (*renk, 1)
    b.inputs["Emission Color"].default_value = (*renk, 1)
    b.inputs["Emission Strength"].default_value = guc
    return m
