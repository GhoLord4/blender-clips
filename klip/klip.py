import json
import os
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurgu as kg
from ortak import *
from arac import arac_isiklari, arac_kur, arac_oynat
from harita import cim_ek, dekor_agac, gunesi_ac, harita_kur, izgara_doldur, onunu_ac, yedek_sahne, yol_cizgileri, yolu_ac, yolu_duzle, zemin_olc
from sahne import efektler, isik_kur, kamera_kur, metin_kur


def render_ayar(gen, yuk, ornek):
    s = bpy.context.scene
    r = s.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = gen, yuk, 100
    r.use_persistent_data = True
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.55
    r.image_settings.file_format = "JPEG"
    r.image_settings.quality = 97
    c = s.cycles
    c.device = "CPU"
    c.samples = ornek
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.06
    c.adaptive_min_samples = max(4, ornek // 3)
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 4, 2, 3
    c.transmission_bounces, c.transparent_max_bounces, c.volume_bounces = 2, 40, 0
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect, c.sample_clamp_direct = 3.0, 12.0
    c.use_fast_gi = True
    c.fast_gi_method = "REPLACE"
    c.ao_bounces_render = 1
    s.world.light_settings.distance = 14
    s.world.light_settings.ao_factor = 1.0
    c.use_light_tree = True
    c.pixel_filter_type = "BLACKMAN_HARRIS"
    v = s.view_settings
    for vt in ("Khronos PBR Neutral", "AgX", "Standard"):
        try:
            v.view_transform = vt
            break
        except TypeError:
            continue
    v.exposure = 0.12


def kur():
    s = temizle()
    with open(os.path.join(KOK, "sahne.json"), encoding="utf-8") as f:
        veri = json.load(f)
    if veri.get("hata"):
        raise RuntimeError(veri["hata"])
    kol_z, kol_e = koleksiyon("zemin"), koleksiyon("esya")
    kol_u, kol_a, kol_v, kol_c = koleksiyon("uzak"), koleksiyon("arac_kol"), koleksiyon("efekt"), koleksiyon("cim")
    cevre = None
    try:
        cevre = harita_kur(veri, kol_z, kol_e, kol_u)
    except Exception as e:
        yaz(f"harita kurulamadı: {e!r}")
    yaricap = 130.0
    if not cevre:
        yaz("DİKKAT: gerçek harita yok, yedek arazi kullanılıyor")
        for o in list(kol_e.objects):
            bpy.data.objects.remove(o)
        cevre = yedek_sahne(kol_z)
    zemin = zemin_olc(kol_z, kol_e, yaricap)
    cim, asfalt = izgara_doldur(zemin, cevre["noktalar"], 3), izgara_doldur(zemin, cevre["noktalar"], 4)
    yaz(f"zemin ölçüldü: {zemin.h.min():.1f} / {zemin.h.max():.1f} m, dolu alan %{zemin.e.mean() * 100:.0f}, asfalt %{asfalt.mean() * 100:.0f}")
    yol, puan, asf, dol = kg.yol_sec(zemin, asfalt, yaricap)
    if yol is None:
        raise RuntimeError("uygun yol bulunamadı")
    yaz(f"yol: {yol.x0:.0f},{yol.y0:.0f} yön {np.degrees(yol.yon):.0f}°, asfalt %{asf * 100:.0f}, engel %{dol * 100:.0f}, yükseklik farkı {np.ptp(yol.zs):.2f} m, puan {puan:.1f}")
    yolu_ac(yol, kol_e)
    yolu_duzle(yol, zemin, kol_z, cevre["noktalar"])
    arac, kok, sase, donen, boya = arac_kur(veri, kol_a)
    P = kg.planlar(arac)
    poz = kg.surus(P, arac, yol)
    yazilar = {ad: kg.yazi_yeri(P, poz, ad, geri) for ad, geri in (("kod", 3.6), ("final", 3.6), ("etiket", 3.4))}
    K = kg.kamera(P, poz, arac, yol, zemin, yazilar)
    kg.gunesler(P, K)
    dekor_agac(yol, zemin, asfalt, cevre["agaclar"], kol_e)
    onunu_ac(P, poz, K, arac, yazilar, kol_e)
    gunesi_ac(P, poz, arac, kol_e)
    cim_ek(yol, zemin, asfalt, cim, kol_c)
    yol_cizgileri(yol, kol_c)
    arac_oynat(poz, kok, sase, donen)
    arac_isiklari(arac, sase, kol_a, poz)
    kam = kamera_kur(K, kol_v)
    isik_kur(P, zemin)
    metin = metin_kur(yazilar, boya, os.environ.get("YAZI", "R8").strip(), kol_v)
    efektler(P, poz, arac, yol, K, yazilar, metin, kam, kol_v)
    render_ayar(1080, 1920, int(os.environ.get("ORNEK", "18")))
    s["planlar"] = json.dumps([[p["ad"], p["k0"], p["k1"]] for p in P])
    for m in list(bpy.data.meshes) + list(bpy.data.materials):
        m.use_fake_user = False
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


def ozet(dosya):
    im = bpy.data.images.load(dosya)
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
            u, y = (b + 0.5) / 4, 1 - (a + 0.5) / 6
            hedef = kose[2].lerp(kose[1], u).lerp(kose[3].lerp(kose[0], u), y)
            nokta, yon = yer.copy(), (hedef - yer).normalized()
            ad = "gok"
            for _ in range(60):
                ok, q, _, _, o, _ = s.ray_cast(dg, nokta, yon)
                if not ok:
                    break
                if not o.hide_render and not o.data.name.startswith(("pano", "simsek")):
                    ad = o.data.name[:24]
                    break
                nokta = q + yon * 0.01
            adlar.append(ad)
        g[a] += "   " + " | ".join(adlar)
    return "\n      " + "\n      ".join(g)


def ornek_kareler():
    return [(ad, k0 + int((k1 - k0) * (0.62 if ad in ("kod", "final") else 0.5)) + 1) for ad, k0, k1 in json.loads(bpy.context.scene["planlar"])]


def hizli():
    os.makedirs(os.path.join(CIKTI, "kare"), exist_ok=True)
    render_ayar(270, 480, 6)
    for ad, kare in ornek_kareler()[::2]:
        d = os.path.join(CIKTI, "kare", f"{kare:04d}_{ad}.jpg")
        sn = tek_kare(kare, d)
        yaz(f"kare {kare} {ad}: {sn:.1f} sn{ozet(d)}")


def test():
    no, toplam = int(os.environ["PARCA"]), int(os.environ["MAKINE"])
    s = bpy.context.scene
    os.makedirs(CIKTI, exist_ok=True)
    render_ayar(1080, 1920, int(os.environ.get("ORNEK", "18")))
    for ad, kare in ornek_kareler()[no::toplam]:
        yaz(f"SURE {kare} {ad} {tek_kare(kare, os.path.join(CIKTI, f't_{kare:04d}_{ad}.jpg')):.1f}")
    render_ayar(540, 960, 9)
    kenar = np.linspace(0, kg.KARE // 2, toplam + 1).round().astype(int)
    s.frame_start, s.frame_end, s.frame_step = int(kenar[no]) * 2 + 1, int(kenar[no + 1]) * 2, 2
    s.render.filepath = os.path.join(CIKTI, "o_####")
    t = time.time()
    bpy.ops.render.render(animation=True)
    yaz(f"önizleme {no}: {time.time() - t:.0f} sn")


def parca():
    no, toplam = int(os.environ["PARCA"]), int(os.environ["MAKINE"])
    s = bpy.context.scene
    render_ayar(1080, 1920, int(os.environ.get("ORNEK", "18")))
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
        {"kur": kur, "hizli": hizli, "test": test, "parca": parca}[is_]()
    finally:
        os.makedirs(CIKTI, exist_ok=True)
        with open(os.path.join(CIKTI, f"klip_{is_}{os.environ.get('PARCA', '')}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(notlar))


ana()
