using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.Net.Http.Headers;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider.Objects;
using CUE4Parse.FileProvider.Vfs;
using CUE4Parse.MappingsProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Assets.Exports.Actor;
using CUE4Parse.UE4.Assets.Exports.Animation;
using CUE4Parse.UE4.Assets.Exports.Component;
using CUE4Parse.UE4.Assets.Exports.Component.Landscape;
using CUE4Parse.UE4.Assets.Exports.Component.SplineMesh;
using CUE4Parse.UE4.Assets.Exports.Component.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Engine;
using CUE4Parse.UE4.Assets.Exports.Material;
using CUE4Parse.UE4.Assets.Exports.Nanite;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Assets.Exports.WorldPartition;
using CUE4Parse.UE4.IO;
using CUE4Parse.UE4.Objects.Core.Math;
using CUE4Parse.UE4.Objects.Engine;
using CUE4Parse.UE4.Objects.UObject;
using CUE4Parse.UE4.Readers;
using CUE4Parse.UE4.Versions;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Animations;
using CUE4Parse_Conversion.Dto;
using CUE4Parse_Conversion.Exporters;
using CUE4Parse_Conversion.Options;
using CUE4Parse_Conversion.Textures;
using EpicManifestParser;
using EpicManifestParser.UE;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using SkiaSharp;
using FGuid = CUE4Parse.UE4.Objects.Core.Misc.FGuid;
using Path = System.IO.Path;
using UObject = CUE4Parse.UE4.Assets.Exports.UObject;

var sure = Stopwatch.StartNew();
var rapor = new StringBuilder();
void Not(string s)
{
    var satir = $"[{sure.Elapsed.TotalSeconds,6:F1} sn] {s}";
    Console.WriteLine(satir);
    lock (rapor) rapor.AppendLine(satir);
}

string Ortam(string ad, string yoksa)
{
    var v = Environment.GetEnvironmentVariable(ad);
    return string.IsNullOrWhiteSpace(v) ? yoksa : v.Trim();
}

var parcalar = Ortam("ITEMS", "CarBody_RunwayBook, kirmizi, default, blank, blank").Split(',').Select(x => x.Trim()).ToArray();
string Parca(int i, string yoksa) => i < parcalar.Length && parcalar[i].Length > 0 ? parcalar[i] : yoksa;
var aracId = Parca(0, "CarBody_RunwayBook");
var renk = Parca(1, "default");
var tekerId = Parca(2, "default");
var haritaAdi = Ortam("HARITA", "Vega_Terrain");
var bolge = Ortam("BOLGE", "-113200;12800");
var yaricap = float.Parse(Ortam("YARICAP", "130"), CultureInfo.InvariantCulture) * 100f;
var kesif = Ortam("KESIF", "") == "1";
var enCokMesh = int.Parse(Ortam("EN_COK_MESH", "650"));

var cikti = Path.GetFullPath("out");
var onbellek = Path.GetFullPath("onbellek");
Directory.CreateDirectory(cikti);
Directory.CreateDirectory(onbellek);
Directory.CreateDirectory(Path.Combine(cikti, "doku"));

using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(120) };
http.DefaultRequestHeaders.UserAgent.ParseAdd("blender-clips/1.0");

async Task<string> Metin(string url)
{
    Exception? son = null;
    for (var i = 0; i < 4; i++)
    {
        try { return await http.GetStringAsync(url); }
        catch (Exception e) { son = e; await Task.Delay(1500 * (i + 1)); }
    }
    throw new Exception($"indirilemedi: {new Uri(url).Host}{new Uri(url).AbsolutePath} ({son?.Message})");
}

void Bitir(JObject sahne)
{
    sahne["rapor_ram_mb"] = Process.GetCurrentProcess().PeakWorkingSet64 / 1048576;
    File.WriteAllText(Path.Combine(cikti, "sahne.json"), sahne.ToString(Formatting.None));
    Not($"en yüksek RAM: {sahne["rapor_ram_mb"]} MB");
    File.WriteAllText(Path.Combine(cikti, "cek_rapor.txt"), rapor.ToString());
}

Serilog.Log.Logger = Serilog.Core.Logger.None;
await OodleHelper.InitializeAsync(Path.Combine(onbellek, OodleHelper.OodleFileName));
await ZlibHelper.InitializeAsync(Path.Combine(onbellek, ZlibHelper.DllName));

var surum = JObject.Parse(await Metin("https://api.fortniteporting.app/v2/fortnite/versions/latest"));
var bildirim = JObject.Parse(await Metin("https://api.fortniteporting.app/v2/fortnite/manifests"));
Not($"oyun sürümü: {bildirim["live"]?["version"]}");

var usmap = Path.Combine(onbellek, "mappings.usmap");
File.WriteAllBytes(usmap, await http.GetByteArrayAsync((string)surum["mappings"]!["url"]!));

var provider = new KlipProvider(new VersionContainer(EGame.GAME_UE6_LATEST));
provider.MappingsContainer = new FileUsmapTypeMappingsProvider(usmap, StringComparer.Ordinal);

try
{
    var istek = new HttpRequestMessage(HttpMethod.Post, "https://account-public-service-prod03.ol.epicgames.com/account/api/oauth/token");
    istek.Headers.TryAddWithoutValidation("Authorization", "basic ZWM2ODRiOGM2ODdmNDc5ZmFkZWEzY2IyYWQ4M2Y1YzY6ZTFmMzFjMjExZjI4NDEzMTg2MjYyZDM3YTEzZmM4NGQ=");
    istek.Content = new FormUrlEncodedContent(new Dictionary<string, string> { ["grant_type"] = "client_credentials" });
    var yanit = await http.SendAsync(istek);
    var token = (string?)JObject.Parse(await yanit.Content.ReadAsStringAsync())["access_token"];
    if (token is not null)
    {
        provider.OnDemandOptions = new IoStoreOnDemandOptions
        {
            ChunkHostUri = new Uri("https://egdownload.fastly-edge.com/", UriKind.Absolute),
            ChunkCacheDirectory = new DirectoryInfo(onbellek),
            Authorization = new AuthenticationHeaderValue("Bearer", token),
            Timeout = TimeSpan.FromSeconds(30)
        };
    }
    Not(token is null ? "yüksek kalite doku akışı kapalı" : "yüksek kalite doku akışı açık");
}
catch (Exception e) { Not("doku akışı açılamadı: " + e.Message); }

var manifestBayt = await http.GetByteArrayAsync((string)bildirim["live"]!["url"]!);
var manifest = FBuildPatchAppManifest.Deserialize(manifestBayt, new ManifestParseOptions
{
    ChunkBaseUrl = "https://egdownload.fastly-edge.com/Builds/Fortnite/CloudDir/",
    ChunkCacheDirectory = onbellek,
    ManifestCacheDirectory = onbellek,
    Decompressor = CUE4Parse.Compression.Compression.Decompressor,
    CacheChunksAsIs = true,
    Client = new HttpClient(new SocketsHttpHandler { UseCookies = false, MaxConnectionsPerServer = 64 }) { Timeout = TimeSpan.FromSeconds(120) }
});

var tocDosyalari = new List<string>();
foreach (var dosya in manifest.Files)
{
    if (!dosya.FileName.Contains("FortniteGame/Content/Paks")) continue;
    var uzanti = dosya.FileName[(dosya.FileName.LastIndexOf('.') + 1)..].ToLowerInvariant();
    if (uzanti is "pak" or "utoc")
    {
        provider.RegisterVfs(dosya.FileName, (Stream[])[dosya.GetStream()],
            ad => new FStreamArchive(ad, manifest.Files.First(x => x.FileName.Equals(ad)).GetStream()));
    }
    else if (uzanti == "uondemandtoc" && provider.OnDemandOptions is not null)
    {
        var yer = Path.Combine(onbellek, dosya.FileName[(dosya.FileName.LastIndexOf('/') + 1)..]);
        await using (var yaz = File.Create(yer))
            await dosya.GetStream().CopyToAsync(yaz);
        tocDosyalari.Add(yer);
    }
}

foreach (var yer in tocDosyalari)
{
    try { await provider.RegisterVfsAsync(new IoChunkToc(new FByteArchive(yer, File.ReadAllBytes(yer), provider.Versions))); }
    catch (Exception e) { Not("doku akış listesi okunamadı: " + e.Message); }
}

provider.Mount();
var anahtarlar = new Dictionary<FGuid, FAesKey> { [new FGuid()] = new FAesKey((string)surum["keys"]!["mainKey"]!["key"]!) };
foreach (var k in surum["keys"]!["extraKeys"] as JArray ?? new JArray())
    anahtarlar[new FGuid((string)k["guid"]!)] = new FAesKey((string)k["key"]!);
try
{
    var yedek = JObject.Parse(await Metin("https://fortnite-api.com/v2/aes"));
    foreach (var k in yedek["data"]?["dynamicKeys"] as JArray ?? new JArray())
        anahtarlar.TryAdd(new FGuid((string)k["pakGuid"]!), new FAesKey((string)k["key"]!));
}
catch (Exception e) { Not("yedek anahtar listesi alınamadı: " + e.Message); }
provider.SubmitKeys(anahtarlar);
provider.LoadVirtualPaths();
provider.PostMount();
Not($"arşiv: {provider.MountedVfs.Count} açık, {provider.UnloadedVfs.Count} kapalı");

var tumu = provider.Files.Values.Where(f => f.Extension is "uasset" or "umap" or "ufont").ToList();
Not($"paket sayısı: {tumu.Count}");

List<UObject> Yukle(string yol)
{
    try { return provider.TryLoadPackage(yol, out var p) ? p.GetExports().ToList() : []; }
    catch { return []; }
}

string Yaz(object o)
{
    try { return JsonConvert.SerializeObject(o); }
    catch { return ""; }
}

long Boyut(UObject o)
{
    var ad = o.Owner?.Name;
    return ad is not null && provider.TryGetGameFile(ad, out var f) ? f.Size : 0;
}

var refRx = new Regex("\"((?:/|FortniteGame/)[^\"\\s:]+?)\\.[^\"./]+\"", RegexOptions.Compiled);
var atlaRx = new Regex("/(T_|NS_|SW_|A_|ABP_|NE_|BP_|GA_|GE_|WBP_)[^/]*$|/Script/|/Engine/|/Icons?/|/Sounds?/", RegexOptions.Compiled | RegexOptions.IgnoreCase);
var tekerRx = new Regex("wheel|tire|tyre|rim_", RegexOptions.Compiled | RegexOptions.IgnoreCase);
var copRx = new Regex("damag|destroy|broken|debris|boost|thrust|trail|_fx|fx_|shadow|collision|antenna|topper|preview", RegexOptions.Compiled | RegexOptions.IgnoreCase);

(List<UObject> Meshler, List<UMaterialInterface> Malzemeler, List<JToken> Veri) Tara(string id, int derinlik)
{
    var meshler = new List<UObject>();
    var malzemeler = new List<UMaterialInterface>();
    var veri = new List<JToken>();
    var kod = id.Contains('_') ? id[(id.IndexOf('_') + 1)..] : id;
    var kuyruk = new Queue<(string Yol, int D)>();
    var gorulen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    foreach (var f in tumu.Where(f => f.Extension == "uasset" && f.NameWithoutExtension.Equals(id, StringComparison.OrdinalIgnoreCase)))
        kuyruk.Enqueue((f.PathWithoutExtension, 0));
    if (kuyruk.Count == 0) Not($"{id}: tanım dosyası bulunamadı, isimden aranıyor");
    foreach (var f in tumu.Where(f => f.Extension == "uasset" && f.NameWithoutExtension.Contains(kod, StringComparison.OrdinalIgnoreCase) && Regex.IsMatch(f.NameWithoutExtension, "^(SK|SM|SKM|VCID|MI)_", RegexOptions.IgnoreCase)))
        kuyruk.Enqueue((f.PathWithoutExtension, 1));
    while (kuyruk.Count > 0 && gorulen.Count < 260)
    {
        var (yol, d) = kuyruk.Dequeue();
        if (!gorulen.Add(yol.TrimStart('/'))) continue;
        var liste = Yukle(yol);
        if (liste.Count == 0) continue;
        var yaprak = false;
        foreach (var o in liste)
        {
            switch (o)
            {
                case USkeletalMesh or UStaticMesh:
                    meshler.Add(o);
                    yaprak = true;
                    break;
                case UMaterialInterface m:
                    malzemeler.Add(m);
                    yaprak = true;
                    break;
                case UTexture:
                    yaprak = true;
                    break;
            }
        }
        if (yaprak) continue;
        var metin = Yaz(liste);
        if (metin.Length is 0 or > 6_000_000) continue;
        try { veri.Add(JToken.Parse(metin)); }
        catch { continue; }
        if (d >= derinlik) continue;
        foreach (Match m in refRx.Matches(metin))
        {
            var y = m.Groups[1].Value;
            if (!atlaRx.IsMatch(y)) kuyruk.Enqueue((y, d + 1));
        }
    }
    var tekil = meshler.GroupBy(x => x.GetPathName()).Select(g => g.First()).ToList();
    return (tekil, malzemeler.GroupBy(x => x.GetPathName()).Select(g => g.First()).ToList(), veri);
}

var secenek = new ExportOptions(
    meshFormat: EMeshFormat.Gltf2,
    naniteMeshFormat: ENaniteMeshFormat.NoNanite,
    meshQuality: EMeshQuality.Highest,
    materialDepth: EMaterialDepth.AllLayersNoRef,
    exportMaterials: false,
    exportMorphTargets: false);

var dokular = new ConcurrentDictionary<string, Lazy<string>>();
var dokuHata = new ConcurrentDictionary<string, int>();
var cizmeRx = new Regex("decal|shadow_?proxy|_FX|flames|smoke|graybox|_proto_|collision|hemicylinder|corona|glow|lightcone|occlu|bugs|splinetest|^cube$|^plane$|^sphere$", RegexOptions.IgnoreCase | RegexOptions.Compiled);
string? DokuYaz(UTexture t, int boy, bool alfa)
{
    var anahtar = $"{t.GetPathName()}|{boy}|{alfa}";
    var ad = dokular.GetOrAdd(anahtar, k => new Lazy<string>(() => DokuCoz(t, boy, alfa, k))).Value;
    return ad.Length == 0 ? null : ad;
}

string DokuCoz(UTexture t, int boy, bool alfa, string anahtar)
{
    try
    {
        var c = t.Decode(boy, secenek);
        if (c is null)
        {
            var pd = t.PlatformData;
            dokuHata.AddOrUpdate($"mip yok: {t.GetType().Name} {pd.SizeX} mip {pd.Mips.Length} vt {pd.VTData is not null} {pd.PixelFormat}", 1, (_, n) => n + 1);
            return "";
        }
        using var bmp = c.ToSkBitmap();
        var ad = $"doku/{Regex.Replace(t.Name, "[^A-Za-z0-9_]", "_")}_{(uint)StableHash(anahtar):x8}.{(alfa ? "png" : "jpg")}";
        using var d = bmp.Encode(alfa ? SKEncodedImageFormat.Png : SKEncodedImageFormat.Jpeg, 93);
        File.WriteAllBytes(Path.Combine(cikti, ad), d.ToArray());
        return ad;
    }
    catch (Exception e)
    {
        dokuHata.AddOrUpdate($"{e.GetType().Name}: {e.Message[..Math.Min(90, e.Message.Length)]}", 1, (_, n) => n + 1);
        return "";
    }
}

static int StableHash(string s)
{
    unchecked
    {
        var h = (int)2166136261;
        foreach (var ch in s) h = (h ^ ch) * 16777619;
        return h;
    }
}

var renkRx = new Regex(CMaterialParams2.RegexDiffuse, RegexOptions.IgnoreCase | RegexOptions.Compiled);
var normalRx = new Regex(CMaterialParams2.RegexNormals, RegexOptions.IgnoreCase | RegexOptions.Compiled);
var bosDokuRx = new Regex("^(T_BlackUserInterface|T_All_White|T_BaseColor|T_(White|Black|Grey|Gray|Midgrey|FlatGrey|FlatGray|Default)[A-Za-z0-9_]*|Default[A-Za-z0-9_]*|White[A-Za-z0-9_]*|Black[A-Za-z0-9_]*|AD_Swatch[A-Za-z0-9_]*|T.GraffitiSample[A-Za-z0-9_]*|T_Airplane_Broken[A-Za-z0-9_]*|T_MountainBase_Swatch[A-Za-z0-9_]*|T_Blank[A-Za-z0-9_]*|T_Blockout[A-Za-z0-9_]*)$", RegexOptions.IgnoreCase | RegexOptions.Compiled);
var gercekDokuRx = new Regex("(_D|_BC|_Diffuse|_BaseColor|_Color|_Albedo)([0-9]{0,2}|_[A-Z])$", RegexOptions.IgnoreCase | RegexOptions.Compiled);

JObject MalzemeYaz(UMaterialInterface m, int boy, bool hepsi)
{
    var j = new JObject { ["ad"] = m.Name, ["yol"] = m.GetPathName() };
    var p = new CMaterialParams2();
    try { m.GetParams(p, EMaterialDepth.AllLayersNoRef); }
    catch (Exception e) { j["hata"] = e.Message; return j; }
    j["karisim"] = p.BlendMode.ToString();
    j["golge"] = p.ShadingModel.ToString();
    var alfa = p.BlendMode != EBlendMode.BLEND_Opaque;
    var t = new JObject();
    UTexture? Bul(string[] adlar, string yedek)
    {
        if (p.TryGetTexture2d(out var x, adlar)) return x;
        return p.TryGetTexture2d(out var y, yedek) ? y : null;
    }
    var renkT = Bul(CMaterialParams2.Diffuse[0], CMaterialParams2.FallbackDiffuse)
                ?? p.GetTexturesByRegex(renkRx).FirstOrDefault(x => x.SRGB && !normalRx.IsMatch(x.Name));
    if (!hepsi && (renkT is null || bosDokuRx.IsMatch(renkT.Name)))
    {
        renkT = null;
        foreach (var (ad, yol) in p.Textures.OrderBy(x => Regex.IsMatch(x.Key, "diff|base|color|albedo", RegexOptions.IgnoreCase) ? 0 : 1))
        {
            if (Regex.IsMatch(ad, "impostor|snow|ice|moss|emis|normal|noise|mask|detail|sand", RegexOptions.IgnoreCase)) continue;
            if (!yol.TryLoad<UTexture2D>(out var x) || !x.SRGB || bosDokuRx.IsMatch(x.Name) || !gercekDokuRx.IsMatch(x.Name)) continue;
            renkT = x;
            break;
        }
        j["aranan"] = string.Join(", ", p.Textures.Select(x => $"{x.Key}={(x.Value.TryLoad<UTexture>(out var bak) ? bak.Name : "?")}").Take(30));
    }
    if (renkT is not null) t["renk"] = DokuYaz(renkT, boy, alfa || hepsi);
    if (Bul(CMaterialParams2.Normals[0], CMaterialParams2.FallbackNormals) is { } n) t["normal"] = DokuYaz(n, boy, false);
    foreach (var ad in new[] { "SpecularMasks", "ORM", "MRO", "SRO", "SRM", "Main_ORM", "Base_ORM", "PackedTexture", "MRAE", "Specular" })
    {
        if (!p.TryGetTexture2d(out var x, ad)) continue;
        t["paket"] = DokuYaz(x, boy, false);
        t["paket_ad"] = ad;
        break;
    }
    if (Bul(CMaterialParams2.Emissive[0], CMaterialParams2.FallbackEmissive) is { } e1) t["isik"] = DokuYaz(e1, boy, false);
    j["doku"] = t;
    j["renkler"] = new JObject(p.Colors.Select(x => new JProperty(x.Key, new JArray(x.Value.R, x.Value.G, x.Value.B, x.Value.A))));
    j["sayilar"] = new JObject(p.Scalars.Select(x => new JProperty(x.Key, x.Value)));
    j["anahtarlar"] = new JObject(p.Switches.Select(x => new JProperty(x.Key, x.Value)));
    if (hepsi)
    {
        var d = new JObject();
        foreach (var (ad, yol) in p.Textures.Take(24))
            if (yol.TryLoad<UTexture>(out var tx) && DokuYaz(tx, 1024, true) is { } dosya) d[ad] = dosya;
        j["tum_dokular"] = d;
    }
    return j;
}

JArray Yuvalar(UObject mesh)
{
    var dizi = new JArray();
    IEnumerable<(string? Ad, FPackageIndex? Ptr)> yuva = mesh switch
    {
        UStaticMesh s => s.StaticMaterials.Select(x => (x.MaterialSlotName?.Text, x.MaterialInterface)),
        USkinnedAsset k => k.SkeletalMaterials.Select(x => (x.MaterialSlotName?.Text, x.MaterialInterface)),
        _ => []
    };
    foreach (var (ad, ptr) in yuva)
    {
        var yol = "";
        if (ptr is { IsNull: false } && ptr.TryLoad<UMaterialInterface>(out var m)) yol = Ana(m).GetPathName();
        dizi.Add(new JObject { ["ad"] = ptr is { IsNull: false } ? ptr.Name : ad ?? "", ["yuva"] = ad ?? "", ["malzeme"] = yol });
    }
    return dizi;
}

ExporterBase? Yazici(UObject mesh) => mesh switch
{
    UStaticMesh s => new StaticMeshExporter(s),
    USkinnedAsset k => new SkinnedAssetExporter(k),
    _ => null
};

async Task<Dictionary<string, string>> DisaAktar(IEnumerable<ExporterBase> yazicilar, string klasor)
{
    var oturum = new ExportSession { MaxDegreeOfParallelism = Environment.ProcessorCount };
    foreach (var y in yazicilar) oturum.Add(y);
    var sonuc = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
    var hata = 0;
    foreach (var r in await oturum.RunAsync(Path.Combine(cikti, klasor), secenek))
    {
        var glb = r.DiskFilePaths?.FirstOrDefault(x => x.EndsWith(".glb", StringComparison.OrdinalIgnoreCase));
        if (r.Success && glb is not null) sonuc[r.ObjectPath] = Path.GetRelativePath(cikti, glb).Replace('\\', '/');
        else if (hata++ < 8) Not($"model yazılamadı: {r.ObjectPath} → {r.Error?.Message}");
    }
    if (hata > 8) Not($"yazılamayan model toplamı: {hata}");
    return sonuc;
}

var sahne = new JObject { ["arac"] = aracId, ["renk"] = renk, ["teker"] = tekerId, ["surum"] = (string?)bildirim["live"]?["version"] };

if (Ortam("SAHNE", "").Length > 0)
{
    List<string> Liste(string ad) => Ortam(ad, "").Split([';', ',', ' ', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToList();
    await SahneCek(Liste("SAHNE"), Liste("POZLAR"), Liste("YOLDAS_POZ"), Liste("ESYALAR"), Liste("KAPLAMALAR"));
    Bitir(sahne);
    return 0;
}

var (aracMesh, aracMalzeme, aracVeri) = Tara(aracId, 3);
var kodAd = aracId.Contains('_') ? aracId[(aracId.IndexOf('_') + 1)..] : aracId;
Not($"{aracId}: {aracMesh.Count} model, {aracMalzeme.Count} malzeme, {aracVeri.Count} veri paketi");
foreach (var m in aracMesh.Take(40)) Not($"  model {m.ExportType} {m.GetPathName()} ({Boyut(m) / 1024} KB)");

int Puan(UObject o)
{
    var p = 0;
    if (o.Name.Contains(kodAd, StringComparison.OrdinalIgnoreCase)) p += 6;
    if (o.Name.Contains("Body", StringComparison.OrdinalIgnoreCase)) p += 3;
    if (o is USkeletalMesh) p += 2;
    if (copRx.IsMatch(o.Name)) p -= 12;
    return p;
}

var govde = aracMesh.Where(x => !tekerRx.IsMatch(x.Name)).OrderByDescending(Puan).ThenByDescending(Boyut).FirstOrDefault();
if (govde is null)
{
    sahne["hata"] = $"{aracId} gövde modeli bulunamadı";
    Not((string)sahne["hata"]!);
    Bitir(sahne);
    return 1;
}

var tekerKaynak = tekerId.Equals("default", StringComparison.OrdinalIgnoreCase) ? aracMesh : Tara(tekerId, 3).Meshler;
var tekerKod = tekerId.Contains('_') ? tekerId[(tekerId.IndexOf('_') + 1)..] : kodAd;
var tekerMesh = tekerKaynak
    .Where(x => tekerRx.IsMatch(x.Name) && !copRx.IsMatch(x.Name))
    .OrderByDescending(x => x.Name.Contains(tekerKod, StringComparison.OrdinalIgnoreCase))
    .ThenBy(x => x.Name.Contains("OEM", StringComparison.OrdinalIgnoreCase))
    .ThenByDescending(Boyut)
    .FirstOrDefault();
Not($"gövde: {govde.Name} • teker: {tekerMesh?.Name ?? "yok"}");

var aracYazici = new[] { govde, tekerMesh }.Where(x => x is not null).Select(x => Yazici(x!)!).ToList();
var aracDosya = await DisaAktar(aracYazici, "arac");
JObject? AracParca(UObject? m)
{
    if (m is null) return null;
    var y = aracYazici.First(x => x.ObjectName == m.Name);
    return aracDosya.TryGetValue(y.ObjectPath, out var d) ? new JObject { ["ad"] = m.Name, ["dosya"] = d, ["yuvalar"] = Yuvalar(m) } : null;
}
sahne["govde"] = AracParca(govde);
sahne["teker_model"] = AracParca(tekerMesh);

var aracMalzemeleri = new JObject();
void AracMalzemesi(UObject? m)
{
    IEnumerable<FPackageIndex?> ptrler = m switch
    {
        UStaticMesh s => s.StaticMaterials.Select(x => x.MaterialInterface),
        USkinnedAsset k => k.SkeletalMaterials.Select(x => x.MaterialInterface),
        _ => []
    };
    foreach (var ptr in ptrler)
        if (ptr is { IsNull: false } && ptr.TryLoad<UMaterialInterface>(out var x) && aracMalzemeleri[x.GetPathName()] is null)
            aracMalzemeleri[x.GetPathName()] = MalzemeYaz(x, 2048, true);
}
AracMalzemesi(govde);
AracMalzemesi(tekerMesh);

if (renk.StartsWith("CarSkin_", StringComparison.OrdinalIgnoreCase))
{
    var (_, skinMalzeme, _) = Tara(renk, 3);
    var skin = skinMalzeme.OrderByDescending(x => x.Name.Contains("Body", StringComparison.OrdinalIgnoreCase)).ThenByDescending(x => x.Name.Contains(kodAd, StringComparison.OrdinalIgnoreCase)).FirstOrDefault();
    if (skin is not null)
    {
        aracMalzemeleri[skin.GetPathName()] = MalzemeYaz(skin, 2048, true);
        sahne["kaplama"] = skin.GetPathName();
    }
    Not($"kaplama: {skin?.Name ?? "bulunamadı"}");
}
sahne["arac_malzemeleri"] = aracMalzemeleri;
if (kesif)
    foreach (var pr in aracMalzemeleri.Properties())
    {
        var v = (JObject)pr.Value;
        Not($"MALZEME {v["ad"]} {v["karisim"]} doku={v["doku"]?.ToString(Formatting.None)}");
        Not($"   dokular: {string.Join(" | ", ((JObject?)v["tum_dokular"])?.Properties().Select(x => $"{x.Name}={Path.GetFileName((string)x.Value!)}") ?? [])}");
        Not($"   renkler: {v["renkler"]?.ToString(Formatting.None)}");
        Not($"   sayılar: {v["sayilar"]?.ToString(Formatting.None)}");
        Not($"   anahtarlar: {v["anahtarlar"]?.ToString(Formatting.None)}");
    }

var yuvaVeri = new JArray();
foreach (var kok in aracVeri)
    foreach (var pr in kok.SelectTokens("$..*").OfType<JArray>().Where(a => a.Parent is JProperty q && Regex.IsMatch(q.Name, "Wheel(Attach|Setup)Infos?|WheelSetups?", RegexOptions.IgnoreCase)).Take(4))
        yuvaVeri.Add(pr.DeepClone());
sahne["teker_yuvalari"] = yuvaVeri;
foreach (var kok in aracVeri)
    foreach (var pr in kok.SelectTokens("$..*").Where(a => a.Parent is JProperty q && Regex.IsMatch(q.Name, "DefaultStartingColor", RegexOptions.IgnoreCase)).Take(1))
        sahne["oyun_rengi"] = pr.DeepClone();
Directory.CreateDirectory(Path.Combine(cikti, "tani"));
File.WriteAllText(Path.Combine(cikti, "tani", "arac_malzemeleri.json"), aracMalzemeleri.ToString());
File.WriteAllText(Path.Combine(cikti, "tani", "teker_yuvalari.json"), yuvaVeri.ToString());

var yazi = tumu.Where(f => f.Extension == "ufont" && f.Name.Contains("Burbank", StringComparison.OrdinalIgnoreCase))
    .OrderByDescending(f => f.Name.Contains("Condensed", StringComparison.OrdinalIgnoreCase) && f.Name.Contains("Black", StringComparison.OrdinalIgnoreCase))
    .FirstOrDefault();
if (yazi is not null && provider.TrySaveAsset(yazi, out var yaziBayt))
{
    var uzunluk = BitConverter.ToInt32(yaziBayt, 0);
    if (uzunluk > 1000 && uzunluk <= yaziBayt.Length - 4) yaziBayt = yaziBayt[4..(4 + uzunluk)];
    File.WriteAllBytes(Path.Combine(cikti, "yazi.ttf"), yaziBayt);
    Not($"yazı tipi: {yazi.Name}");
}

try
{
    if (Ortam("RESIM", "") != "1") sahne["harita"] = await HaritaCek();
}
catch (Exception e)
{
    Not("harita çekilemedi: " + e);
    sahne["harita_hata"] = e.Message;
}

Bitir(sahne);
return 0;

JArray Soketler(UObject mesh)
{
    var dizi = new JArray();
    if (mesh is not USkeletalMesh sk) return dizi;
    var ptrler = new List<FPackageIndex>(sk.Sockets);
    if (sk.Skeleton.TryLoad<USkeleton>(out var iskelet)) ptrler.AddRange(iskelet.Sockets);
    foreach (var p in ptrler)
    {
        if (p.Load() is not USkeletalMeshSocket s) continue;
        dizi.Add(new JObject
        {
            ["ad"] = s.SocketName.Text,
            ["kemik"] = s.BoneName.Text,
            ["yer"] = new JArray(s.RelativeLocation.X, s.RelativeLocation.Y, s.RelativeLocation.Z),
            ["don"] = new JArray(s.RelativeRotation.Pitch, s.RelativeRotation.Yaw, s.RelativeRotation.Roll),
            ["boy"] = new JArray(s.RelativeScale.X, s.RelativeScale.Y, s.RelativeScale.Z)
        });
    }
    return dizi;
}

async Task SahneCek(List<string> kimlikler, List<string> pozlar, List<string> yoldasPoz, List<string> esyalar, List<string> kaplamalar)
{
    var malzemeler = new JObject();
    var yazilacak = new List<(ExporterBase Yazici, Action<string> Koy)>();
    var dizin = new Dictionary<string, GameFile>(StringComparer.OrdinalIgnoreCase);
    foreach (var f in tumu.Where(f => f.Extension == "uasset")) dizin.TryAdd(f.NameWithoutExtension, f);

    void MalzemeAl(UObject m, int boy)
    {
        IEnumerable<FPackageIndex?> ptrler = m switch
        {
            UStaticMesh s => s.StaticMaterials.Select(x => x.MaterialInterface),
            USkinnedAsset k => k.SkeletalMaterials.Select(x => x.MaterialInterface),
            _ => []
        };
        foreach (var ptr in ptrler)
            if (ptr is { IsNull: false } && ptr.TryLoad<UMaterialInterface>(out var x) && malzemeler[Ana(x).GetPathName()] is null)
                malzemeler[Ana(x).GetPathName()] = MalzemeYaz(Ana(x), boy, true);
    }

    JArray Iskelet(FReferenceSkeleton r)
    {
        var d = new JArray();
        for (var i = 0; i < r.FinalRefBoneInfo.Length; i++)
        {
            var t = r.FinalRefBonePose[i];
            d.Add(new JArray(r.FinalRefBoneInfo[i].Name.Text, r.FinalRefBoneInfo[i].ParentIndex, t.Rotation.X, t.Rotation.Y, t.Rotation.Z, t.Rotation.W, t.Translation.X, t.Translation.Y, t.Translation.Z, t.Scale3D.X, t.Scale3D.Y, t.Scale3D.Z));
        }
        return d;
    }

    JObject Parca(UObject m, int boy)
    {
        var o = new JObject { ["ad"] = m.Name, ["yuvalar"] = Yuvalar(m) };
        if (m is USkeletalMesh sk)
        {
            o["iskelet"] = Iskelet(sk.ReferenceSkeleton);
            o["soketler"] = Soketler(m);
        }
        MalzemeAl(m, boy);
        yazilacak.Add((Yazici(m)!, d => o["dosya"] = d));
        return o;
    }

    JObject PozAl(string ad, USkeletalMesh hedef, float an)
    {
        if (!dizin.TryGetValue(ad, out var f)) throw new Exception("dosya yok");
        var seq = Yukle(f.PathWithoutExtension).OfType<UAnimationAsset>().FirstOrDefault(x => x is UAnimSequence or UAnimMontage) ?? throw new Exception("hareket değil");
        var iskelet = seq.Skeleton!.Load<USkeleton>()!;
        var c = seq.ConvertAnims().Sequences[0];
        c.RetargetTracks(hedef.ReferenceSkeleton);
        var kare = MathF.Min(c.NumFrames - 1, c.NumFrames * an);
        var r = iskelet.ReferenceSkeleton;
        var o = new JObject();
        for (var i = 0; i < r.FinalRefBoneInfo.Length && i < c.Tracks.Count; i++)
        {
            if (!c.Tracks[i].HasKeys()) continue;
            var b = r.FinalRefBonePose[i];
            if (hedef.ReferenceSkeleton.FinalNameToIndexMap.TryGetValue(r.FinalRefBoneInfo[i].Name.Text, out var h)) b = hedef.ReferenceSkeleton.FinalRefBonePose[h];
            var (q, t, s) = (b.Rotation, b.Translation, b.Scale3D);
            c.Tracks[i].GetBoneTransform(kare, c.NumFrames, ref q, ref t, ref s);
            q.Normalize();
            o[r.FinalRefBoneInfo[i].Name.Text] = new JArray(q.X, q.Y, q.Z, q.W, t.X, t.Y, t.Z, s.X, s.Y, s.Z);
        }
        if (r.FinalNameToIndexMap.TryGetValue("weapon_r", out var el))
        {
            var zincir = new JArray();
            while (el >= 0 && !hedef.ReferenceSkeleton.FinalNameToIndexMap.ContainsKey(r.FinalRefBoneInfo[el].Name.Text))
            {
                var b = r.FinalRefBonePose[el];
                zincir.Insert(0, o[r.FinalRefBoneInfo[el].Name.Text]?.DeepClone() ?? new JArray(b.Rotation.X, b.Rotation.Y, b.Rotation.Z, b.Rotation.W, b.Translation.X, b.Translation.Y, b.Translation.Z, b.Scale3D.X, b.Scale3D.Y, b.Scale3D.Z));
                el = r.FinalRefBoneInfo[el].ParentIndex;
            }
            if (el >= 0) o["_silah"] = new JObject { ["ust"] = r.FinalRefBoneInfo[el].Name.Text, ["zincir"] = zincir };
            Not($"  weapon_r → {(el >= 0 ? r.FinalRefBoneInfo[el].Name.Text : "yok")}, {zincir.Count} kemik {zincir.ToString(Formatting.None)}");
        }
        o["_kare"] = c.NumFrames;
        o["_ek"] = c.IsAdditive;
        return o;
    }

    void PozOzet(string ad, JObject poz, USkeletalMesh hedef, string[] kemikler)
    {
        var r = hedef.ReferenceSkeleton;
        var dunya = new FTransform[r.FinalRefBoneInfo.Length];
        for (var i = 0; i < dunya.Length; i++)
        {
            var t = r.FinalRefBonePose[i];
            if (poz[r.FinalRefBoneInfo[i].Name.Text] is JArray a)
            {
                var q = new FQuat((float)a[0], (float)a[1], (float)a[2], (float)a[3]);
                q.Normalize();
                t = new FTransform(q, new FVector((float)a[4], (float)a[5], (float)a[6]), new FVector((float)a[7], (float)a[8], (float)a[9]));
            }
            dunya[i] = r.FinalRefBoneInfo[i].ParentIndex >= 0 ? t * dunya[r.FinalRefBoneInfo[i].ParentIndex] : t;
            dunya[i].Rotation.Normalize();
        }
        Not($"POZ {ad} kare={poz["_kare"]} ek={poz["_ek"]} " + string.Join(" ", kemikler.Select(k => r.FinalNameToIndexMap.TryGetValue(k, out var i) ? $"{k}:{dunya[i].Translation.X:F0},{dunya[i].Translation.Y:F0},{dunya[i].Translation.Z:F0}" : $"{k}:-")));
    }

    var arabalar = new JArray();
    sahne["arabalar"] = arabalar;
    foreach (var id in kimlikler)
    {
        try
        {
            if (!dizin.TryGetValue(id, out var tanim)) throw new Exception("tanım yok");
            var kod = id[(id.IndexOf('_') + 1)..];
            if (id.StartsWith("Character_", StringComparison.OrdinalIgnoreCase))
            {
                var metin = Yaz(Yukle(tanim.PathWithoutExtension));
                if (Ortam("STIL_LISTE", "") == "1")
                    foreach (var v in JArray.Parse(metin).Where(x => ((string?)x["Type"] ?? "").Contains("Variant")))
                        foreach (var l in Regex.Replace(v.ToString(Formatting.None), "\"(ObjectName|LocalizedString|Namespace|Key|Outer|Class)\":\"[^\"]*\",?", "").Chunk(1500))
                            Not("STIL " + new string(l));
                var b = metin.IndexOf("\"BaseCharacterParts\"", StringComparison.Ordinal);
                var parcaAd = b < 0 ? [] : Regex.Matches(metin[b..metin.IndexOf(']', b)], "/([A-Za-z0-9_]+)\\.").Select(m => m.Groups[1].Value).Distinct().ToList();
                string Tur(string ad) => dizin.TryGetValue(ad, out var cpf) && Regex.Match(Yaz(Yukle(cpf.PathWithoutExtension)), "\"CharacterPartType\":\"EFortCustomPartType::(\\w+)\"") is { Success: true } t ? t.Groups[1].Value : "Head";
                var degisen = new JObject();
                var stil = Ortam("STIL", "");
                if (stil != "")
                {
                    var secim = JArray.Parse(metin).SelectMany(x => x["Properties"]?["PartOptions"] as JArray ?? []).FirstOrDefault(x => string.Equals((string?)x["VariantName"]?["SourceString"] ?? (string?)x["VariantName"]?["LocalizedString"], stil, StringComparison.OrdinalIgnoreCase));
                    foreach (var y in (secim?["VariantParts"] as JArray ?? []).Select(x => ((string)x["AssetPathName"]!).Split('.')[^1]))
                    {
                        parcaAd.RemoveAll(x => Tur(x) == Tur(y));
                        parcaAd.Add(y);
                    }
                    foreach (var y in secim?["VariantMaterials"] as JArray ?? [])
                        degisen[((string)y["MaterialToSwap"]!["AssetPathName"]!).Split('.')[^1]] = (string)y["OverrideMaterial"]!["AssetPathName"]!;
                    Not($"  stil {stil}: {(secim is null ? "bulunamadı" : degisen.ToString(Formatting.None))}");
                }
                Not($"{id}: parçalar {string.Join(", ", parcaAd)}");
                var parcalar = new JArray();
                USkeletalMesh? govde = null;
                foreach (var ad in parcaAd)
                {
                    if (!dizin.TryGetValue(ad, out var cp)) continue;
                    var cpMetin = Yaz(Yukle(cp.PathWithoutExtension));
                    var mm = Regex.Match(cpMetin, "\"SkeletalMesh\":\\s*\\{\"AssetPathName\":\"([^\"]+)\"");
                    if (!mm.Success || !provider.TryLoadPackageObject<USkeletalMesh>(mm.Groups[1].Value, out var sk))
                    {
                        Not($"  {ad}: model okunamadı");
                        continue;
                    }
                    Not($"  {ad}: {sk.Name} kemik {sk.ReferenceSkeleton.FinalRefBoneInfo.Length} değişen malzeme {Regex.Matches(cpMetin, "MaterialOverrideIndex").Count}");
                    var parca = Parca(sk, 2048);
                    foreach (var y in parca["yuvalar"]!)
                        if (degisen[Path.GetFileNameWithoutExtension(((string?)y["malzeme"] ?? "").Split('.')[0])] is { } yeniYol && provider.TryLoadPackageObject<UMaterialInterface>((string)yeniYol!, out var yeni))
                        {
                            y["malzeme"] = yeni.GetPathName();
                            malzemeler[yeni.GetPathName()] ??= MalzemeYaz(yeni, 2048, true);
                            Not($"    {y["ad"]} → {yeni.Name}");
                        }
                    parcalar.Add(parca);
                    if (govde is null || ad.Contains("Body")) govde = sk;
                }
                var p = new JObject();
                foreach (var ad in pozlar)
                    foreach (var an in new[] { 0.1f, 0.5f })
                        try
                        {
                            var poz = PozAl(ad, govde!, an);
                            p[$"{ad}@{an.ToString(CultureInfo.InvariantCulture)}"] = poz;
                            PozOzet($"{ad}@{an.ToString(CultureInfo.InvariantCulture)}", poz, govde!, ["pelvis", "spine_03", "spine_05", "neck_01", "head", "upperarm_l", "lowerarm_l", "hand_l", "upperarm_r", "lowerarm_r", "hand_r", "weapon_r", "thigh_l", "calf_l", "foot_l", "ball_l", "thigh_r", "calf_r", "foot_r", "ball_r"]);
                        }
                        catch (Exception e) { Not($"POZ {ad}: {e.Message}"); }
                sahne["karakter"] = new JObject { ["parcalar"] = parcalar, ["pozlar"] = p };
            }
            else if (id.StartsWith("CarBody_", StringComparison.OrdinalIgnoreCase))
            {
                var (mesh, _, _) = Tara(id, 2);
                var g = mesh.Where(x => x is USkeletalMesh && !tekerRx.IsMatch(x.Name) && x.Name.Contains(kod, StringComparison.OrdinalIgnoreCase)).OrderByDescending(Boyut).First();
                var t = mesh.Where(x => tekerRx.IsMatch(x.Name) && !copRx.IsMatch(x.Name)).OrderByDescending(x => x.Name.Contains(kod, StringComparison.OrdinalIgnoreCase)).ThenByDescending(Boyut).First();
                arabalar.Add(new JObject { ["kimlik"] = id, ["govde"] = Parca(g, 2048), ["teker_model"] = Parca(t, 2048) });
                Not($"{id}: {g.Name} + {t.Name}");
            }
            else
            {
                var (mesh, _, _) = Tara(id, 2);
                var ana = mesh.OfType<USkeletalMesh>().Where(x => !Regex.IsMatch(x.Name, "Invis|Emote|SK_Pick$")).OrderByDescending(x => Regex.IsMatch(x.Name, Regex.Replace(kod, "^ID_\\d+_", "").Replace("Walker", ".?Walker"), RegexOptions.IgnoreCase)).ThenByDescending(Boyut).First();
                var o = Parca(ana, 2048);
                Not($"{id}: {ana.Name} kemik {ana.ReferenceSkeleton.FinalRefBoneInfo.Length} {string.Join(" ", ana.ReferenceSkeleton.FinalRefBoneInfo.Take(70).Select(x => x.Name.Text))}");
                if (id.StartsWith("Companion_", StringComparison.OrdinalIgnoreCase))
                {
                    Not("YOLDAS HAREKET " + string.Join(" ", dizin.Keys.Where(k => k.Contains(kod, StringComparison.OrdinalIgnoreCase)).OrderBy(k => k.Length).Take(90)));
                    var p = new JObject();
                    var kemik = ana.ReferenceSkeleton.FinalRefBoneInfo.Select(x => x.Name.Text).Where(x => Regex.IsMatch(x, "^(pelvis|spine|neck|head$|tail|ear_01|jaw)|_(fr|bk)_[lr]$", RegexOptions.IgnoreCase)).Take(52).ToArray();
                    foreach (var ad in yoldasPoz)
                        try
                        {
                            var poz = PozAl(ad, ana, 0.4f);
                            p[ad] = poz;
                            PozOzet(ad, poz, ana, kemik);
                        }
                        catch (Exception e) { Not($"POZ {ad}: {e.Message}"); }
                    o["pozlar"] = p;
                    sahne["yoldas"] = o;
                }
                else sahne["kazma"] = o;
            }
        }
        catch (Exception e) { Not($"{id}: ALINAMADI {e.Message}"); }
        GC.Collect();
    }

    var esyaJ = new JObject();
    foreach (var ad in esyalar)
    {
        if (!dizin.TryGetValue(ad, out var f) || Yukle(f.PathWithoutExtension).OfType<UStaticMesh>().FirstOrDefault() is not { } sm) { Not($"ESYA {ad} yok"); continue; }
        var o = new JObject { ["ad"] = sm.Name, ["yuvalar"] = Yuvalar(sm) };
        foreach (var ptr in sm.StaticMaterials)
            if (ptr.MaterialInterface is { IsNull: false } mi && mi.TryLoad<UMaterialInterface>(out var x) && malzemeler[Ana(x).GetPathName()] is null)
                malzemeler[Ana(x).GetPathName()] = MalzemeYaz(Ana(x), 1024, false);
        yazilacak.Add((Yazici(sm)!, d => o["dosya"] = d));
        esyaJ[ad] = o;
        var k = sm.RenderData?.Bounds;
        Not($"ESYA {ad} boy {k?.BoxExtent.X * 2:F0}x{k?.BoxExtent.Y * 2:F0}x{k?.BoxExtent.Z * 2:F0} orta {k?.Origin.X:F0},{k?.Origin.Y:F0},{k?.Origin.Z:F0} : {string.Join(" | ", o["yuvalar"]!.Take(4).Select(y => $"{y["ad"]}={Path.GetFileName((string?)malzemeler[(string)y["malzeme"]!]?["doku"]?["renk"] ?? "-")}{(malzemeler[(string)y["malzeme"]!]?["doku"]?["isik"] is null ? "" : "+ışık")}"))}");
    }
    sahne["esyalar"] = esyaJ;

    var kapJ = new JObject();
    foreach (var ad in kaplamalar)
    {
        var o = new JObject();
        foreach (var (ek, tur) in new[] { ("_D", "renk"), ("_N", "normal"), ("_S", "paket"), ("_M", "maske") })
            if (dizin.TryGetValue(ad + ek, out var f) && Yukle(f.PathWithoutExtension).OfType<UTexture2D>().FirstOrDefault() is { } t && DokuYaz(t, 2048, false) is { } d) o[tur] = d;
        kapJ[ad] = o;
        Not($"KAPLAMA {ad}: {o.ToString(Formatting.None)}");
    }
    sahne["kaplamalar"] = kapJ;

    var dosyalar = await DisaAktar(yazilacak.Select(x => x.Yazici), "sahne");
    foreach (var (yazici, koy) in yazilacak)
        if (dosyalar.TryGetValue(yazici.ObjectPath, out var d)) koy(d);
        else Not($"yazılamadı: {yazici.ObjectPath}");
    sahne["malzemeler"] = malzemeler;
    foreach (var v in malzemeler.Properties().Select(x => (JObject)x.Value).Where(v => v["tum_dokular"] is not null))
    {
        if (Ortam("AYRINTI", "") != "1") continue;
        Not($"MALZEME {v["ad"]} {v["karisim"]} {v["golge"]}");
        Not($"   dokular: {string.Join(" | ", ((JObject?)v["tum_dokular"])?.Properties().Select(x => $"{x.Name}={Path.GetFileName((string)x.Value!)}") ?? [])}");
        Not($"   renkler: {string.Join(" ", ((JObject?)v["renkler"])?.Properties().Where(p => !Regex.IsMatch(p.Name, "ClothSim|^Hide|HitGlow|Derez|Debug|Crosshair|Offset$")).Take(46).Select(p => $"{p.Name}={string.Join(";", p.Value.Take(3).Select(q => ((float)q).ToString("F2", CultureInfo.InvariantCulture)))}") ?? [])}");
        Not($"   sayılar: {string.Join(" ", ((JObject?)v["sayilar"])?.Properties().Where(p => !Regex.IsMatch(p.Name, "ClothSim|^Hide|HitGlow|Rim|Debug|Threshold|_pose$")).Take(70).Select(p => $"{p.Name}={((float)p.Value).ToString("F2", CultureInfo.InvariantCulture)}") ?? [])}");
        Not($"   açık: {string.Join(" ", ((JObject?)v["anahtarlar"])?.Properties().Where(p => (bool)p.Value).Take(40).Select(p => p.Name) ?? [])}");
    }
}

string Sade(string s) => new string(s.ToLowerInvariant().Normalize(NormalizationForm.FormD).Where(char.IsLetterOrDigit).ToArray()).Replace('ı', 'i');

List<(string Ad, FVector Yer)> BolgeListesi()
{
    var sonuc = new List<(string, FVector)>();
    foreach (var f in tumu.Where(f => f.Extension == "uasset" && f.Name.Contains("MapMarkers", StringComparison.OrdinalIgnoreCase) && f.Name.Contains(haritaAdi.Split('_')[0], StringComparison.OrdinalIgnoreCase)))
    {
        var metin = Yaz(Yukle(f.PathWithoutExtension));
        if (metin.Length == 0) continue;
        foreach (var o in JToken.Parse(metin).SelectTokens("$..*").OfType<JObject>())
        {
            var ad = o.SelectTokens("$..LocalizedString").Select(x => (string?)x).FirstOrDefault(x => !string.IsNullOrWhiteSpace(x));
            var kaynak = o.SelectTokens("$..SourceString").Select(x => (string?)x).FirstOrDefault(x => !string.IsNullOrWhiteSpace(x));
            if (ad is null && kaynak is null) continue;
            if (o.SelectTokens("$..LocalizedString").Count() > 2) continue;
            var v = o.SelectTokens("$..*").OfType<JObject>().FirstOrDefault(x => x["X"] is JValue && x["Y"] is JValue && Math.Abs((float)x["X"]!) + Math.Abs((float)x["Y"]!) > 10);
            if (v is null) continue;
            var yer = new FVector((float)v["X"]!, (float)v["Y"]!, v["Z"] is JValue z ? (float)z : 0);
            sonuc.Add(($"{ad} | {kaynak}", yer));
        }
    }
    return sonuc.GroupBy(x => x.Item1).Select(g => g.First()).ToList();
}

void Kesfet(List<(string Ad, FVector Yer)> bolgeler, FVector merkez, GameFile dunyaDosya, ULevel seviye, List<UWorldPartitionRuntimeCell> hucreler)
{
    foreach (var b in bolgeler) Not($"BOLGE {b.Ad} {b.Yer.X:F0};{b.Yer.Y:F0};{b.Yer.Z:F0}");
    Not($"DUNYA {dunyaDosya.Path} {dunyaDosya.Size}");
    foreach (var g in tumu.Where(f => f.Extension == "umap" && f.Path.Contains("Vega", StringComparison.OrdinalIgnoreCase) && !f.Path.Contains("_Generated_")).OrderByDescending(f => f.Size).Take(40)) Not($"UMAP {g.Path} {g.Size}");
    Not("SEVIYE " + string.Join(", ", seviye.Actors.Where(a => a is { IsNull: false }).Select(a => a!.ResolvedObject?.Class?.Name.Text ?? "?").GroupBy(x => x).OrderByDescending(x => x.Count()).Take(40).Select(x => $"{x.Key}:{x.Count()}")));
    var grid = new Dictionary<string, int>();
    var liste = new ConcurrentBag<string>();
    Parallel.ForEach(hucreler, new ParallelOptions { MaxDegreeOfParallelism = 8 }, h =>
    {
        try
        {
            var ad = "yok";
            var kutu = "";
            var ic = false;
            if (h.RuntimeCellData?.TryLoad<UWorldPartitionRuntimeCellData>(out var v) == true)
            {
                ad = v.GridName.Text;
                var k = v.ContentBounds;
                kutu = $"{k.Min.X:F0};{k.Min.Y:F0} {k.Max.X:F0};{k.Max.Y:F0}";
                ic = k.Min.X <= merkez.X && k.Max.X >= merkez.X && k.Min.Y <= merkez.Y && k.Max.Y >= merkez.Y;
            }
            lock (grid) grid[ad] = grid.GetValueOrDefault(ad) + 1;
            if (h is not UWorldPartitionRuntimeLevelStreamingCell s) return;
            var yol = s.LevelStreaming?.Load<ULevelStreaming>()?.WorldAsset?.AssetPathName.Text ?? "";
            if (!yol.Contains('.')) return;
            yol = yol[..yol.LastIndexOf('.')];
            if (!provider.TryLoadPackage(yol, out var p) || p is not CUE4Parse.UE4.Assets.AbstractUePackage ap) return;
            var arazi = ap.NameMap.Any(n => n.Name is "LandscapeStreamingProxy" or "Landscape" or "LandscapeComponent" or "LandscapeMeshProxyActor");
            if (arazi || ic) liste.Add($"HUCRE {(arazi ? "ARAZI" : "")} {(ic ? "ICINDE" : "")} {ad} {kutu} {yol[(yol.LastIndexOf('/') + 1)..]} export={p.ExportMapLength}");
        }
        catch (Exception e) { liste.Add("HATA " + e.Message); }
    });
    Not("GRID " + string.Join(", ", grid.Select(x => $"{x.Key}:{x.Value}")));
    Not($"ARAZI HUCRESI {liste.Count(x => x.Contains("ARAZI"))}");
    foreach (var x in liste.OrderByDescending(x => x.Contains("ICINDE")).ThenBy(x => x).Take(12)) Not(x);
}

UMaterialInterface Ana(UMaterialInterface m)
{
    while (m is UMaterialInstanceDynamic d && d.Parent is { IsNull: false } u && u.TryLoad<UMaterialInterface>(out var ust)) m = ust;
    return m;
}

JArray AraziYaz(ULevel seviye, FVector merkez, float yaricap, JObject araziBilgi)
{
    var liste = new JArray();
    var katmanlar = new Dictionary<string, long>();
    var toplam = 0;
    var ucgen = 0L;
    var hatalar = new List<string>();
    foreach (var ptr in seviye.Actors)
    {
        if (ptr is null || ptr.IsNull || ptr.ResolvedObject?.Class?.Name.Text is not ("LandscapeStreamingProxy" or "Landscape")) continue;
        if (ptr.Load() is not ALandscapeProxy vekil) continue;
        var kok = vekil.GetOrDefault<FPackageIndex?>("RootComponent")?.Load<USceneComponent>()?.GetRelativeTransform() ?? FTransform.Identity;
        foreach (var cp in vekil.LandscapeComponents)
        {
            if (cp.Load<ULandscapeComponent>() is not { } parca) continue;
            toplam++;
            var kose = kok.TransformPosition(parca.RelativeLocation);
            var boy = parca.ComponentSizeQuads * kok.Scale3D.X;
            var dx = Math.Max(0, Math.Max(kose.X - merkez.X, merkez.X - kose.X - boy));
            var dy = Math.Max(0, Math.Max(kose.Y - merkez.Y, merkez.Y - kose.Y - boy));
            if (dx * dx + dy * dy > yaricap * yaricap * 7f) continue;
            if (araziBilgi.Count == 0 && vekil.LandscapeMaterial is { IsNull: false } am && am.TryLoad<UMaterialInterface>(out var arm))
            {
                var ap = new CMaterialParams2();
                arm.GetParams(ap, EMaterialDepth.AllLayersNoRef);
                araziBilgi["malzeme"] = arm.Name;
                araziBilgi["anahtar"] = new JArray(ap.Switches.Where(x => x.Value).Select(x => x.Key));
                araziBilgi["renkler"] = new JObject(ap.Colors.Where(x => Regex.IsMatch(x.Key, "^(GL|Farm|Coastal|Boreal|Autumn|Yellow|Moss)_C[A-D]$|^SandColor")).Select(x => new JProperty(x.Key, new JArray(x.Value.R, x.Value.G, x.Value.B))));
                Not($"arazi malzemesi: {arm.Name}, açık: {string.Join(", ", ap.Switches.Where(x => x.Value).Select(x => x.Key))}");
            }
            try
            {
                using var dto = new LandscapeMeshDto(parca, secenek);
                var lod = dto.LODs[0];
                var ad = $"arazi/{liste.Count}.bin";
                Directory.CreateDirectory(Path.Combine(cikti, "arazi"));
                using var yaz = new BinaryWriter(File.Create(Path.Combine(cikti, ad)));
                yaz.Write(lod.Vertices.Length);
                yaz.Write(lod.Indices.Length);
                var renkler = lod.VertexColors ?? [];
                yaz.Write(renkler.Length);
                foreach (var v in lod.Vertices)
                {
                    var p = kok.TransformPosition(v.Position);
                    yaz.Write((p.X - merkez.X) * 0.01f);
                    yaz.Write((merkez.Y - p.Y) * 0.01f);
                    yaz.Write(p.Z * 0.01f);
                }
                for (var i = 0; i + 2 < lod.Indices.Length; i += 3)
                {
                    yaz.Write((int)lod.Indices[i]);
                    yaz.Write((int)lod.Indices[i + 2]);
                    yaz.Write((int)lod.Indices[i + 1]);
                }
                var adlar = new JArray();
                foreach (var k in renkler)
                {
                    adlar.Add(k.Name);
                    foreach (var c in k.Colors)
                    {
                        yaz.Write(c.R);
                        katmanlar[k.Name] = katmanlar.GetValueOrDefault(k.Name) + c.R;
                    }
                }
                ucgen += lod.Indices.Length / 3;
                liste.Add(new JObject { ["dosya"] = ad, ["katman"] = adlar });
            }
            catch (Exception e)
            {
                hatalar.Add(e.GetType().Name + ": " + e.Message);
            }
        }
    }
    Not($"arazi: {liste.Count}/{toplam} parça, {ucgen} üçgen, hata {hatalar.Count} {string.Join(" | ", hatalar.Distinct().Take(3))}");
    var hep = Math.Max(1, katmanlar.Values.Sum());
    Not("arazi katmanları: " + string.Join(", ", katmanlar.OrderByDescending(x => x.Value).Select(x => $"{x.Key} %{x.Value * 100 / hep}")));
    return liste;
}

void AraziTara(ULevel seviye, List<(string Ad, FVector Yer)> bolgeler)
{
    const float adim = 400f;
    const int n = 680;
    var bas = -adim * n / 2;
    var asfalt = new float[n, n];
    var kar = new float[n, n];
    var yesil = new float[n, n];
    var yuk = new float[n, n];
    var dolu = new bool[n, n];
    var bolgeKatman = bolgeler.Select(_ => new Dictionary<string, double>()).ToArray();
    foreach (var ptr in seviye.Actors)
    {
        if (ptr is null || ptr.IsNull || ptr.ResolvedObject?.Class?.Name.Text is not ("LandscapeStreamingProxy" or "Landscape")) continue;
        if (ptr.Load() is not ALandscapeProxy vekil) continue;
        var kok = vekil.GetOrDefault<FPackageIndex?>("RootComponent")?.Load<USceneComponent>()?.GetRelativeTransform() ?? FTransform.Identity;
        foreach (var cp in vekil.LandscapeComponents)
        {
            if (cp.Load<ULandscapeComponent>() is not { } parca) continue;
            try
            {
                using var dto = new LandscapeMeshDto(parca, secenek);
                var lod = dto.LODs[0];
                foreach (var v in lod.Vertices.Select((x, i) => (P: kok.TransformPosition(x.Position), I: i)))
                {
                    var a = (int)((v.P.X - bas) / adim);
                    var b = (int)((v.P.Y - bas) / adim);
                    if (a < 0 || b < 0 || a >= n || b >= n) continue;
                    dolu[a, b] = true;
                    yuk[a, b] = v.P.Z;
                    foreach (var k in lod.VertexColors ?? [])
                    {
                        var w = k.Colors[v.I].R / 255f;
                        if (w < 0.05f) continue;
                        if (k.Name.StartsWith("Asphalt")) asfalt[a, b] = Math.Max(asfalt[a, b], w);
                        if (k.Name.StartsWith("BiomeC") || k.Name.Contains("Snow")) kar[a, b] = Math.Max(kar[a, b], w);
                        if (Regex.IsMatch(k.Name, "^Biome[ABD]|Grass")) yesil[a, b] = Math.Max(yesil[a, b], w);
                        for (var r = 0; r < bolgeler.Count; r++)
                            if (Math.Abs(v.P.X - bolgeler[r].Yer.X) < 12000 && Math.Abs(v.P.Y - bolgeler[r].Yer.Y) < 12000)
                                bolgeKatman[r][k.Name] = bolgeKatman[r].GetValueOrDefault(k.Name) + w;
                    }
                }
            }
            catch { }
        }
    }
    for (var r = 0; r < bolgeler.Count; r++)
    {
        var hep = Math.Max(1, bolgeKatman[r].Values.Sum());
        Not($"KATMAN {bolgeler[r].Ad.Split('|')[0].Trim()}: {string.Join(", ", bolgeKatman[r].OrderByDescending(x => x.Value).Take(6).Select(x => $"{x.Key.Replace("_LayerInfo", "")} %{x.Value * 100 / hep:F0}"))}");
    }
    var adaylar = new ConcurrentBag<(float Puan, float X, float Y, float Aci, float Asf, float Kar, float Yes, float Egim)>();
    Parallel.For(0, 24, aci =>
    {
        var t = aci * MathF.PI / 24;
        var (cx, cy) = (MathF.Cos(t), MathF.Sin(t));
        for (var i = 30; i < n - 30; i += 3)
            for (var j = 30; j < n - 30; j += 3)
            {
                if (!dolu[i, j] || asfalt[i, j] < 0.5f) continue;
                float a = 0, kr = 0, ys = 0, eg = 0, once = 0, egSon = 0;
                var tamam = true;
                for (var s = -18; s <= 18 && tamam; s++)
                {
                    var x = (int)MathF.Round(i + cx * s);
                    var y = (int)MathF.Round(j + cy * s);
                    if (!dolu[x, y]) { tamam = false; break; }
                    a += (asfalt[x, y] > 0.4f ? 2 : 0) + (asfalt[(int)MathF.Round(x - cy), (int)MathF.Round(y + cx)] > 0.4f ? 1 : 0) + (asfalt[(int)MathF.Round(x + cy), (int)MathF.Round(y - cx)] > 0.4f ? 1 : 0);
                    var e = yuk[x, y] - once;
                    if (s > -18)
                    {
                        eg = Math.Max(eg, Math.Abs(e));
                        egSon += s > -17 ? 0 : 0;
                    }
                    once = yuk[x, y];
                    foreach (var y2 in new[] { -14, -9, -5, 5, 9, 14 })
                    {
                        var px = (int)MathF.Round(x - cy * y2);
                        var py = (int)MathF.Round(y + cx * y2);
                        if (px < 0 || py < 0 || px >= n || py >= n) continue;
                        kr += kar[px, py] / 6;
                        ys += yesil[px, py] / 6;
                    }
                }
                if (!tamam) continue;
                a /= 148;
                kr /= 37;
                ys /= 37;
                var puan = a * 3 + ys * 1.5f - kr * 3 - eg / 100f;
                adaylar.Add((puan, bas + i * adim, bas + j * adim, t * 180 / MathF.PI, a, kr, ys, eg));
            }
    });
    var secilen = new List<(float X, float Y)>();
    foreach (var c in adaylar.OrderByDescending(x => x.Puan))
    {
        if (secilen.Any(s => Math.Abs(s.X - c.X) + Math.Abs(s.Y - c.Y) < 12000)) continue;
        secilen.Add((c.X, c.Y));
        var yakin = bolgeler.OrderBy(b => Math.Pow(b.Yer.X - c.X, 2) + Math.Pow(b.Yer.Y - c.Y, 2)).First();
        Not($"YOL {c.X:F0};{c.Y:F0} açı {c.Aci:F0} puan {c.Puan:F2} asfalt {c.Asf:F2} kar {c.Kar:F2} yeşil {c.Yes:F2} eğim {c.Egim:F0}cm • {yakin.Ad.Split('|')[0].Trim()} {Math.Sqrt(Math.Pow(yakin.Yer.X - c.X, 2) + Math.Pow(yakin.Yer.Y - c.Y, 2)) / 100:F0} m");
        if (secilen.Count >= 16) break;
    }
}

string? AyrintiYaz(UStaticMesh mesh, FNaniteResources nr, int no)
{
    try
    {
        nr.LoadAllPages();
        var kume = nr.LoadedPages.Where(p => p is not null).SelectMany(p => p!.Clusters).Where(c => c.NumTris > 0 && c.TriIndices.Length > 0).ToList();
        if (kume.Count == 0)
        {
            Not($"  {mesh.Name}: küme yok, sayfa {nr.PageStreamingStates.Length}");
            return null;
        }
        var secilen = kume.Where(c => c.EdgeLength < 0f).ToList();
        if (secilen.Count == 0) secilen = kume.Where(c => c.LODError <= 0f).ToList();
        var ucgen = secilen.Sum(c => (long)c.TriIndices.Length);
        if (ucgen < 60 || ucgen > 620_000)
        {
            Not($"  {mesh.Name}: kullanılmadı, {ucgen} üçgen, küme {kume.Count}");
            return null;
        }
        Directory.CreateDirectory(Path.Combine(cikti, "ayrinti"));
        var ad = $"ayrinti/{no}.bin";
        using var yaz = new BinaryWriter(new BufferedStream(File.Create(Path.Combine(cikti, ad)), 1 << 20));
        yaz.Write(secilen.Sum(c => c.Vertices.Length));
        yaz.Write((int)ucgen);
        foreach (var c in secilen)
            foreach (var v in c.Vertices)
            {
                yaz.Write((v?.Pos.X ?? 0) * 0.01f);
                yaz.Write(-(v?.Pos.Y ?? 0) * 0.01f);
                yaz.Write((v?.Pos.Z ?? 0) * 0.01f);
            }
        foreach (var c in secilen)
            foreach (var v in c.Vertices)
            {
                var n = v?.Attributes?.Normal ?? new FVector(0, 0, 1);
                yaz.Write(n.X);
                yaz.Write(-n.Y);
                yaz.Write(n.Z);
            }
        foreach (var c in secilen)
            foreach (var v in c.Vertices)
            {
                var uv = v?.Attributes?.UVs[0] ?? new FVector2D(0, 0);
                yaz.Write((float)uv.X);
                yaz.Write(1f - (float)uv.Y);
            }
        var kayma = 0;
        foreach (var c in secilen)
        {
            foreach (var u in c.TriIndices)
            {
                yaz.Write((int)u.X + kayma);
                yaz.Write((int)u.Z + kayma);
                yaz.Write((int)u.Y + kayma);
            }
            kayma += c.Vertices.Length;
        }
        foreach (var c in secilen)
        {
            var m = new byte[c.TriIndices.Length];
            if (c.ShouldUseMaterialTable())
                foreach (var r in c.MaterialRanges)
                    for (var i = r.TriStart; i < r.TriStart + r.TriLength && i < m.Length; i++) m[i] = (byte)r.MaterialIndex;
            else
                for (var i = 0; i < m.Length; i++)
                    m[i] = (byte)(i < c.Material0Length ? c.Material0Index : i < c.Material0Length + c.Material1Length ? c.Material1Index : c.Material2Index);
            yaz.Write(m);
        }
        Not($"  {mesh.Name}: {nr.NumInputTriangles} üçgenden {ucgen}, küme {secilen.Count}/{kume.Count}");
        return ad;
    }
    catch (Exception e)
    {
        Not($"  {mesh.Name}: ayrıntı alınamadı, {e.GetType().Name} {e.Message}");
        return null;
    }
    finally
    {
        nr.UnloadAllPages();
        GC.Collect();
    }
}

async Task<JObject> HaritaCek()
{
    var bolgeler = BolgeListesi();
    Not($"bölge sayısı: {bolgeler.Count}");
    File.WriteAllLines(Path.Combine(cikti, "tani", "bolgeler.txt"), bolgeler.Select(b => $"{b.Ad}  →  {b.Yer.X:F0};{b.Yer.Y:F0}"));

    FVector merkez;
    var elle = Regex.Match(bolge, @"^\s*(-?\d+)\s*;\s*(-?\d+)\s*$");
    if (elle.Success) merkez = new FVector(float.Parse(elle.Groups[1].Value), float.Parse(elle.Groups[2].Value), 0);
    else
    {
        var bulunan = bolgeler.Where(b => Sade(b.Ad).Contains(Sade(bolge))).ToList();
        if (bulunan.Count == 0 && bolgeler.Count == 0) throw new Exception("bölge listesi boş, BOLGE alanına x;y yaz");
        if (bulunan.Count == 0) Not($"'{bolge}' bulunamadı, ilk bölge kullanılıyor");
        var secilen = bulunan.Count > 0 ? bulunan[0] : bolgeler[0];
        merkez = secilen.Yer;
        Not($"seçilen bölge: {secilen.Ad} ({merkez.X:F0};{merkez.Y:F0};{merkez.Z:F0})");
    }

    var dunyaDosya = tumu.Where(f => f.Extension == "umap" && f.NameWithoutExtension.Equals(haritaAdi, StringComparison.OrdinalIgnoreCase)).OrderByDescending(f => f.Size).FirstOrDefault()
                     ?? throw new Exception($"{haritaAdi}.umap yok");
    var dunya = Yukle(dunyaDosya.PathWithoutExtension + ".umap").OfType<UWorld>().FirstOrDefault() ?? throw new Exception("harita paketi açılamadı");
    var seviye = dunya.PersistentLevel.Load<ULevel>() ?? throw new Exception("ana seviye açılamadı");
    var hucreler = new List<UWorldPartitionRuntimeCell>();
    if (seviye.WorldSettings.TryLoad<AWorldSettings>(out var ayar) && ayar.WorldPartition?.TryLoad<UWorldPartition>(out var bolme) == true && bolme.RuntimeHash?.TryLoad<UWorldPartitionRuntimeHash>(out var hash) == true)
    {
        var ptrler = new List<FPackageIndex>();
        if (hash is UWorldPartitionRuntimeHashSet set)
            foreach (var v in set.RuntimeStreamingData)
            {
                ptrler.AddRange(v.SpatiallyLoadedCells);
                ptrler.AddRange(v.NonSpatiallyLoadedCells);
            }
        if (hash is UWorldPartitionRuntimeSpatialHash uzay)
            foreach (var g in uzay.StreamingGrids)
                foreach (var l in g.GridLevels)
                    foreach (var c in l.LayerCells)
                        ptrler.AddRange(c.GridCells);
        foreach (var ptr in ptrler)
            if (ptr.TryLoad<UWorldPartitionRuntimeCell>(out var h)) hucreler.Add(h);
    }
    Not($"harita hücresi: {hucreler.Count}");

    if (kesif)
    {
        if (Ortam("TARA", "") == "1") AraziTara(seviye, bolgeler);
    }

    var yakin = new List<UWorld> { dunya };
    foreach (var h in hucreler)
    {
        if (h.RuntimeCellData?.TryLoad<UWorldPartitionRuntimeCellData>(out var veri) == true)
        {
            if (veri.GridName.Text.Contains("HLOD", StringComparison.OrdinalIgnoreCase)) continue;
            var k = veri.ContentBounds;
            var dx = Math.Max(0, Math.Max(k.Min.X - merkez.X, merkez.X - k.Max.X));
            var dy = Math.Max(0, Math.Max(k.Min.Y - merkez.Y, merkez.Y - k.Max.Y));
            if (dx * dx + dy * dy > yaricap * yaricap) continue;
        }
        if (h is UWorldPartitionRuntimeLevelStreamingCell akis && akis.LevelStreaming?.TryLoad<ULevelStreaming>(out var ls) == true && ls.WorldAsset?.TryLoad<UWorld>(out var w) == true)
            yakin.Add(w);
    }
    Not($"yakındaki hücre: {yakin.Count - 1}");

    var meshler = new Dictionary<string, (UObject Mesh, float Uzak)>();
    var kopyalar = new List<(string Mesh, FTransform T, string[] Ustune)>();
    var ozel = new List<(ExporterBase Yazici, FTransform T, string Tur, JArray Yuva)>();
    var malzemeler = new Dictionary<string, UMaterialInterface>();
    var splineAlan = typeof(SplineMeshComponentDto).GetField("_component", BindingFlags.NonPublic | BindingFlags.Instance);
    var araziAlan = typeof(LandscapeMeshComponentDto).GetField("_component", BindingFlags.NonPublic | BindingFlags.Instance);

    var bolumler = new List<(UStaticMesh Mesh, FTransform T, UObject Aktor, float Uzak)>();
    foreach (var h in hucreler)
    {
        if (h.RuntimeCellData?.TryLoad<UWorldPartitionRuntimeCellData>(out var veri) != true || !veri.GridName.Text.StartsWith("Terrain")) continue;
        var ws = (h as UWorldPartitionRuntimeLevelStreamingCell)?.LevelStreaming?.Load<ULevelStreaming>()?.WorldAsset?.Load() as UWorld;
        foreach (var ap in ws?.PersistentLevel.Load<ULevel>()?.Actors ?? [])
        {
            if (ap is null || ap.IsNull || ap.ResolvedObject?.Class?.Name.Text != "CompiledSection" || ap.Load() is not { } aktor) continue;
            var kokT = aktor.GetOrDefault<FPackageIndex?>("RootComponent")?.Load<USceneComponent>()?.GetRelativeTransform() ?? FTransform.Identity;
            foreach (var mp in aktor.GetOrDefault<FPackageIndex[]>("MeshComponents", []))
            {
                if (mp.Load<UStaticMeshComponent>() is not { } mc || mc.GetLoadedStaticMesh() is not { RenderData.Bounds: { } sinir } mesh) continue;
                var t = mc.GetRelativeTransform() * kokT;
                var o = t.TransformPosition(sinir.Origin);
                var dx = Math.Max(0, Math.Abs(o.X - merkez.X) - sinir.BoxExtent.X);
                var dy = Math.Max(0, Math.Abs(o.Y - merkez.Y) - sinir.BoxExtent.Y);
                bolumler.Add((mesh, t, aktor, MathF.Sqrt(dx * dx + dy * dy)));
            }
        }
    }
    var vista = bolumler.Where(b => b.Mesh.RenderData!.Bounds!.BoxExtent.X > 40000).ToList();
    foreach (var b in vista) ozel.Add((new StaticMeshExporter(b.Mesh), b.T, "vista", new JArray()));
    var araziBilgi = new JObject();
    var araziler = AraziYaz(seviye, merkez, yaricap, araziBilgi);

    float Uzaklik(FVector v) => MathF.Sqrt((v.X - merkez.X) * (v.X - merkez.X) + (v.Y - merkez.Y) * (v.Y - merkez.Y));

    string MalzemeKayit(FPackageIndex? ptr)
    {
        if (ptr is null || ptr.IsNull || !ptr.TryLoad<UMaterialInterface>(out var m)) return "";
        m = Ana(m);
        var yol = m.GetPathName();
        malzemeler.TryAdd(yol, m);
        return yol;
    }

    void MeshEkle(MeshComponentDto c, FTransform[] yerler)
    {
        var secili = yerler.Where(t => Uzaklik(t.Translation) <= yaricap).ToArray();
        if (secili.Length == 0) return;
        if (c.MeshPtr.Load<UObject>() is not { } mesh || mesh is not (UStaticMesh or USkinnedAsset)) return;
        if (Regex.IsMatch(mesh.Name, "^(MeshPartition|FarField)") || cizmeRx.IsMatch(mesh.Name)) return;
        var yol = mesh.GetPathName();
        var u = secili.Min(t => Uzaklik(t.Translation));
        meshler[yol] = meshler.TryGetValue(yol, out var eski) ? (eski.Mesh, Math.Min(eski.Uzak, u)) : (mesh, u);
        var ustune = c.OverrideMaterials.Select(MalzemeKayit).ToArray();
        foreach (var t in secili) kopyalar.Add((yol, t, ustune));
    }

    void Gez(SceneComponentDto c, FTransform ust)
    {
        var t = c.Transform * ust;
        var gorunur = c is not PrimitiveComponentDto pc || pc.IsVisible;
        if (gorunur)
        {
            switch (c)
            {
                case LandscapeMeshComponentDto when araziAlan?.GetValue(c) is ULandscapeComponent arazi:
                {
                    var yer = ust.TransformPosition(c.Transform.Translation);
                    var genis = arazi.ComponentSizeQuads * ust.Scale3D.X;
                    if (Uzaklik(new FVector(yer.X + genis / 2, yer.Y + genis / 2, 0)) <= yaricap * 2.2f + genis)
                        ozel.Add((new LandscapeMeshExporter2(arazi), new FTransform(c.Transform.Rotation, FVector.ZeroVector, c.Transform.Scale3D) * ust, "arazi", new JArray()));
                    break;
                }
                case SplineMeshComponentDto s when splineAlan?.GetValue(s) is USplineMeshComponent spline:
                {
                    if (Uzaklik(t.Translation) <= yaricap * 1.3f)
                    {
                        var yuva = new JArray();
                        var i = 0;
                        if (s.MeshPtr.Load<UObject>() is UStaticMesh sm)
                            foreach (var x in sm.StaticMaterials)
                            {
                                var ustu = i < s.OverrideMaterials.Length ? MalzemeKayit(s.OverrideMaterials[i]) : "";
                                yuva.Add(new JObject { ["ad"] = x.MaterialInterface is { IsNull: false } ? x.MaterialInterface.Name : "", ["yuva"] = x.MaterialSlotName?.Text ?? "", ["malzeme"] = ustu.Length > 0 ? ustu : MalzemeKayit(x.MaterialInterface) });
                                i++;
                            }
                        ozel.Add((new SplineMeshExporter(spline), t, "yol", yuva));
                    }
                    break;
                }
                case InstancedStaticMeshComponentDto ism:
                    MeshEkle(ism, ism.Transforms.Select(x => x * t).ToArray());
                    break;
                case MeshComponentDto mc:
                    MeshEkle(mc, [t]);
                    break;
            }
        }
        foreach (var cocuk in c.Children) Gez(cocuk, t);
        foreach (var a in c.AttachedActors)
            if (a.IsVisible && a.RootComponent is { } kok) Gez(kok, t);
    }

    var bozuk = 0;
    var bossuz = 0;
    var dolan = 0;
    foreach (var w in yakin.Where(x => x != dunya))
        foreach (var o in w.Owner?.GetExports().ToList() ?? new List<UObject>())
        {
            if (o is not UStaticMeshComponent sm || !sm.GetStaticMesh().IsNull) continue;
            bossuz++;
            var kalip = sm.Template?.Load();
            for (var i = 0; i < 8 && kalip is not null; i++)
            {
                if (kalip.TryGetValue(out FPackageIndex m, "StaticMesh") && !m.IsNull)
                {
                    sm.SetStaticMesh(m);
                    dolan++;
                    break;
                }
                kalip = kalip.Template?.Load();
            }
        }
    Not($"modeli kalıptan gelen parça: {dolan}/{bossuz}");
    if (kesif)
    {
        var turler = new Dictionary<string, int>();
        foreach (var w in yakin.Where(x => x != dunya))
            foreach (var a in w.PersistentLevel.Load<ULevel>()?.Actors ?? [])
                if (a is { IsNull: false })
                {
                    var c = a.ResolvedObject?.Class?.Name.Text ?? "?";
                    turler[c] = turler.GetValueOrDefault(c) + 1;
                }
        Not("OYUNCU TURLERI " + string.Join(", ", turler.OrderByDescending(x => x.Value).Take(60).Select(x => $"{x.Key}:{x.Value}")));
    }
    foreach (var w in yakin)
    {
        try
        {
            if (w == dunya) continue;
            var dto = new WorldDto(w);
            foreach (var a in dto.Actors)
                if (a.IsVisible && a.RootComponent is { } kok) Gez(kok, FTransform.Identity);
        }
        catch (Exception e)
        {
            if (bozuk++ < 5) Not("hücre okunamadı: " + e.Message);
        }
    }
    Not($"bölge içeriği: {meshler.Count} farklı model, {kopyalar.Count} kopya, {ozel.Count(x => x.Tur == "arazi")} arazi, {ozel.Count(x => x.Tur == "yol")} yol parçası, bozuk hücre {bozuk}");

    var alinan = meshler.OrderBy(x => x.Value.Uzak).Take(enCokMesh).ToDictionary(x => x.Key, x => x.Value.Mesh);
    var yazicilar = new Dictionary<string, ExporterBase>();
    foreach (var (yol, mesh) in alinan)
        if (Yazici(mesh) is { } y) yazicilar[yol] = y;
    var dosyalar = await DisaAktar(yazicilar.Values.Concat(ozel.Select(x => x.Yazici)), "harita");
    var bitkiRx = new Regex("tree|bush|hedge|pine|palm|shrub|fern|alder|oak|willow|cypress|plant_|banana|azalea|rock|cliff", RegexOptions.IgnoreCase);
    var sayilar = kopyalar.GroupBy(k => k.Mesh).ToDictionary(g => g.Key, g => g.Count());
    provider.ReadNaniteData = true;
    var ayrinti = new Dictionary<string, string>();
    var ayrintiToplam = 0L;
    GC.Collect();
    foreach (var yol in yazicilar.Keys.Where(k => bitkiRx.IsMatch(k[(k.LastIndexOf('.') + 1)..]) && !k.Contains("Snow")).OrderByDescending(k => sayilar.GetValueOrDefault(k)).ToList())
    {
        if (ayrinti.Count >= 16 || ayrintiToplam > 3_400_000) break;
        if (alinan[yol] is not UStaticMesh { RenderData.NaniteResources: { PageStreamingStates.Length: > 0, NumInputTriangles: > 1500 and < 620_000 } nr } sm) continue;
        if (AyrintiYaz(sm, nr, ayrinti.Count) is not { } d) continue;
        ayrinti[yol] = d;
        ayrintiToplam += nr.NumInputTriangles;
    }
    provider.ReadNaniteData = false;
    Not($"ayrıntılı bitki ve kaya: {ayrinti.Count}");
    Not($"yazılan harita modeli: {dosyalar.Count}");

    var meshJ = new JObject();
    foreach (var (yol, y) in yazicilar)
    {
        if (!dosyalar.TryGetValue(y.ObjectPath, out var d)) continue;
        var mesh = alinan[yol];
        IEnumerable<FPackageIndex?> ptrler = mesh switch
        {
            UStaticMesh s => s.StaticMaterials.Select(x => x.MaterialInterface),
            USkinnedAsset k => k.SkeletalMaterials.Select(x => x.MaterialInterface),
            _ => []
        };
        foreach (var ptr in ptrler) MalzemeKayit(ptr);
        meshJ[yol] = new JObject { ["dosya"] = d, ["yuvalar"] = Yuvalar(mesh), ["ayrinti"] = ayrinti.GetValueOrDefault(yol) };
    }

    var malzemeJ = new ConcurrentDictionary<string, JObject>();
    Parallel.ForEach(malzemeler, new ParallelOptions { MaxDegreeOfParallelism = 4 }, x =>
    {
        try { malzemeJ[x.Key] = MalzemeYaz(x.Value, 512, false); }
        catch (Exception e) { malzemeJ[x.Key] = new JObject { ["hata"] = e.Message }; }
    });
    Not($"harita malzemesi: {malzemeJ.Count}, doku: {dokular.Count(x => x.Value.Value.Length > 0)}");
    if (kesif)
    {
        var kullanim = kopyalar.Where(k => meshJ[k.Mesh] is not null).GroupBy(k => k.Mesh).ToDictionary(g => g.Key, g => g.Count());
        foreach (var (yol, adet) in kullanim.OrderByDescending(x => x.Value).Take(90))
        {
            var yazi = new List<string>();
            foreach (var y in meshJ[yol]!["yuvalar"]!)
            {
                if (!malzemeJ.TryGetValue((string)y["malzeme"]!, out var j)) { yazi.Add("yok"); continue; }
                yazi.Add($"{j["ad"]}[{((string?)j["karisim"])?.Replace("BLEND_", "")}] {Path.GetFileName((string?)j["doku"]?["renk"] ?? "-")}");
            }
            var nanit = alinan[yol] is UStaticMesh { RenderData.NaniteResources: { } nr } ? nr.NumInputTriangles : 0;
            Not($"PARCA {adet}x {yol[(yol.LastIndexOf('.') + 1)..]} nanit={nanit} : {string.Join(" | ", yazi.Take(4))}");
        }
        foreach (var j in malzemeJ.Values.Where(j => j["aranan"] is not null))
            Not($"ARANAN {j["ad"]} bulunan={Path.GetFileName((string?)j["doku"]?["renk"] ?? "-")} : {((string)j["aranan"]!)[..Math.Min(420, ((string)j["aranan"]!).Length)]}");
        foreach (var j in malzemeJ.Values.Where(j => Regex.IsMatch((string?)j["ad"] ?? "", "leaves|leaf|grass|bush", RegexOptions.IgnoreCase)).Take(10))
            Not($"YAPRAK {j["ad"]} [{((JObject?)j["renkler"])?.Count}] {string.Join(",", ((JObject?)j["renkler"])?.Properties().Where(p => Regex.IsMatch(p.Name, "color|tint|leaf|leaves", RegexOptions.IgnoreCase) && !Regex.IsMatch(p.Name, "snow|ice|emis|flower", RegexOptions.IgnoreCase)).Take(26).Select(p => $"{p.Name}={string.Join(";", p.Value.Take(3).Select(v => ((float)v).ToString("F2", CultureInfo.InvariantCulture)))}") ?? [])}");
    }
    foreach (var x in dokuHata.OrderByDescending(x => x.Value).Take(12)) Not($"doku hatası {x.Value}x {x.Key}");

    if (kesif)
    {
        Not("KOPYA " + string.Join(", ", kopyalar.GroupBy(k => k.Mesh[(k.Mesh.LastIndexOf('.') + 1)..]).OrderByDescending(g => g.Count()).Take(70).Select(g => $"{g.Key}:{g.Count()}")));
    }

    JArray Matris(FTransform t)
    {
        var m = t.ToMatrixWithScale();
        return new JArray(m.M00, m.M01, m.M02, m.M10, m.M11, m.M12, m.M20, m.M21, m.M22, m.M30 - merkez.X, m.M31 - merkez.Y, m.M32);
    }

    return new JObject
    {
        ["ad"] = haritaAdi,
        ["merkez"] = new JArray(merkez.X, merkez.Y, merkez.Z),
        ["yaricap"] = yaricap / 100f,
        ["arazi"] = araziler,
        ["arazi_bilgi"] = araziBilgi,
        ["modeller"] = meshJ,
        ["malzemeler"] = new JObject(malzemeJ.Select(x => new JProperty(x.Key, x.Value))),
        ["kopyalar"] = new JArray(kopyalar.Where(k => meshJ[k.Mesh] is not null).Select(k => new JObject { ["m"] = k.Mesh, ["t"] = Matris(k.T), ["u"] = new JArray(k.Ustune) })),
        ["ozel"] = new JArray(ozel.Where(o => dosyalar.ContainsKey(o.Yazici.ObjectPath)).Select(o => new JObject { ["tur"] = o.Tur, ["dosya"] = dosyalar[o.Yazici.ObjectPath], ["t"] = Matris(o.T), ["yuvalar"] = o.Yuva }))
    };
}

sealed class KlipProvider(VersionContainer surum) : AbstractVfsFileProvider(surum, StringComparer.OrdinalIgnoreCase)
{
    public override void Initialize()
    {
    }
}
