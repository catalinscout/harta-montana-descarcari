"""Zăpada de acum și munții iarna, din cele mai noi imagini Sentinel-2 senine.
Folosire: zapada_acum.py <relief.pmtiles> <contur.geojson> <folder_iesire> [--zi AAAA-LL-ZZ] [--zile 35] [--zona v,s,e,n] [--publicat semn] [pătrat ...]
Scrie: zapada-acum.pmtiles (unde este zăpadă). Fotografia o face foto_iarna.py.
Ziua imaginii, pe fiecare dală z12, stă în metadatele pachetului zapada-acum.

Fiecare pixel ia ultima imagine în care nu era nor. Zăpada se recunoaște după NDSI (verde față de infraroșu mediu, 20 m), nu după
culoare, deci se vede și în umbră. Sub pădure și sub nori satelitul nu vede: acolo se estimează din terenul deschis din jur, la aceeași
altitudine. Nu spune cât de groasă sau cât de stabilă este zăpada."""
import argparse, datetime as dt, glob, hashlib, io, json, math, os, shutil, subprocess, sys, tempfile, time, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import numpy as np, rasterio
from PIL import Image
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt, gaussian_filter, maximum_filter, uniform_filter
from shapely import transform
from shapely.geometry import box, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from pmtiles.reader import MmapSource, Reader

B = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"; P = "sentinel-s2-l2a-cogs/"; O = math.pi * 6378137; Z = 12; N = 768; K = N // 16; PX = 2 * O / (2**Z * N)   # 768 px pe dală = 9 m pe teren, cât vede satelitul
MUNTE = 850; D = N * PX; BL = 2 * N; M = 128; BENZI = ("B04", "B03", "B02", "B11", "SCL"); MAXIM = 9   # cel mult atâtea imagini pe pătrat
CULORI = [(0, 0, 0)] + [(0xFF, 0xFF, 0xFF)] * 6 + [(0xD6, 0xE6, 0xF5)]; TARIE = bytes([0, 0, 70, 130, 220, 232, 240, 208])   # -, cât din pixel este zăpadă (6 trepte), zăpadă probabilă (sub pădure sau nori)

def get(u):
    for i in range(5):
        try: return urllib.request.urlopen(u, timeout=30).read()
        except Exception:
            if i == 4: raise
            time.sleep(1 + i)
def dosare(p): return [e.text for e in ET.fromstring(get(f"{B}?list-type=2&delimiter=/&prefix={p}")).iter() if e.tag.endswith("}Prefix") and e.text != p]
def descriere(d):
    try: return d, json.loads(get(f"{B}{d}{d.split('/')[-2]}.json"))
    except Exception: return d, None
class Relief:
    """Altitudinea din relieful aplicației (z11), pe grila z12."""
    def __init__(self, f): self.r = Reader(MmapSource(open(f, "rb")))
    def dala(self, x, y):
        d = self.r.get(11, x // 2, y // 2)
        if not d: return np.full((N, N), -9999, "float32")
        a = np.asarray(Image.open(io.BytesIO(d)).convert("RGB"), "float32"); h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        return h[y % 2 * 256:y % 2 * 256 + 256, x % 2 * 256:x % 2 * 256 + 256].repeat(3, 0).repeat(3, 1)

def scene(p, azi, zile, ex):
    luni = {((azi - dt.timedelta(k)).year, (azi - dt.timedelta(k)).month) for k in range(zile + 1)}; r = {}
    for d, j in ex.map(descriere, [d for l in ex.map(dosare, [f"{p}{a}/{m}/" for a, m in luni]) for d in l]):
        if not j: continue
        q = j["properties"]; zi = dt.date.fromisoformat(q["datetime"][:10]); v = (azi - zi).days; gol = q.get("s2:nodata_pixel_percentage", 0)
        if not 0 <= v <= zile or q.get("eo:cloud_cover", 100) > 85 or gol > 97: continue
        k = (v, gol > 20)
        if k not in r or gol < r[k][3]: r[k] = (v, d, q["eo:cloud_cover"], gol)
    return sorted(r.values())

def ton(a):
    """Reflectanța 0–1 în culori de ecran: zăpada păstrează umbrele fine, iar versanții umbriți din decembrie nu cad în negru."""
    a = np.clip(a * np.array([.97, 1, 1.03], "float32")[:, None, None], 0, 1.2) / 1.2; g = a.mean(0, keepdims=True) + 1e-4
    t = .08 + .92 * np.log1p(30 * g) / math.log(31); return np.clip((1 + (a / g - 1) * .75) * t * 255, 1, 255).astype("uint8")

def ziua(d): return (d - dt.date(2020, 1, 1)).days % 255 + 1   # ziua încape într-un octet; 0 înseamnă fără imagine
def larg(m, n): return maximum_filter(m.astype("uint8"), n) > 0

def patrat(a):
    """GeoTIFF cu R, G, B, zăpadă (1 fără, 2–7 cât din pixel, de la 5 în sus se numără ca zăpadă, 8 umbră adâncă sau apă) și ziua imaginii (vezi `ziua`); 0 = nicio imagine senină."""
    nume, sc, ies, dale, azi = a; f = f"{ies}/{nume}.tif"; vechi = None; stiute = set()
    if os.path.exists(f): vechi = rasterio.open(f); stiute = set(vechi.tags().get("scene", "").split()); sc = [s for s in sc if s[1] not in stiute]   # doar imaginile noi, peste ce știam
    if not sc: return nume, "nimic nou"
    L = tempfile.mkdtemp(dir=ies)
    def adu(u): subprocess.run(["curl", "-sf", "--retry", "5", "--retry-all-errors", "-o", f"{L}/{u[0]}_{u[2]}.tif", B + u[1] + u[2] + ".tif"], check=True)
    with ThreadPoolExecutor(10) as ex: list(ex.map(adu, [(i, s[1], b) for i, s in enumerate(sc) for b in BENZI]))
    with rasterio.open(f"{L}/0_B04.tif") as s: b = transform_bounds(s.crs, "EPSG:3857", *s.bounds)
    x0, y0 = math.floor((b[0] + O) / D), math.floor((O - b[3]) / D); W, H = (math.ceil((b[2] + O) / D) - x0) * N, (math.ceil((O - b[1]) / D) - y0) * N; T = from_origin(-O + x0 * D, O - y0 * D, PX, PX)
    V = [[WarpedVRT(rasterio.open(f"{L}/{i}_{k}.tif"), crs="EPSG:3857", transform=T, width=W, height=H, resampling=Resampling.nearest if k == "SCL" else Resampling.bilinear) for k in BENZI] for i in range(len(sc))]
    with rasterio.open(f + ".part", "w", driver="GTiff", crs="EPSG:3857", transform=T, width=W, height=H, count=5, dtype="uint8", tiled=True, blockxsize=N, blockysize=N, compress="deflate", zlevel=1) as out:
        for y in range(0, H, BL):
            for x in range(0, W, BL):
                if not any((x0 + x // N + i, y0 + y // N + j) in dale for i in (0, 1) for j in (0, 1)): continue   # câmpia nu interesează
                n, m = min(BL, W - x), min(BL, H - y); w = Window(x - M, y - M, n + 2 * M, m + 2 * M); w = w.intersection(Window(0, 0, W, H)); dx, dy = int(x - w.col_off), int(y - w.row_off)
                forma = (int(w.height), int(w.width)); im = np.zeros((3, *forma), "float32"); liber = np.ones(forma, "float32"); zap, v = np.zeros(forma, "uint8"), np.zeros(forma, "uint8")
                for (vechime, *_), q in zip(sc, V):
                    zi = ziua(azi - dt.timedelta(vechime))
                    s = q[4].read(1, window=w)
                    if not s.any(): continue
                    d = np.stack([k.read(1, window=w) for k in q[:4]]).astype("float32") / 10000; nd = (d[1] - d[3]) / np.maximum(d[1] + d[3], .001); are = (s > 0) & (d[:3].max(0) > 0)
                    # norii strălucesc și în infraroșu mediu, zăpada nu: așa se despart
                    nor = (np.isin(s, (8, 9)) & ((nd < .4) | (d[3] > .16))) | ((s == 10) & (nd < .4) & (d[1] > .1)); nor = uniform_filter(nor.astype("float32"), 7) > .5; umbra = (s == 3) & larg(nor, 121)
                    # soarele stă jos iarna: lângă nori, ce nu este sigur zăpadă poate fi umbră sau ceață și se ia din altă zi
                    bun = are & ~larg(nor, 31) & ~umbra & (((nd > .4) & (d[3] < .12) & (d[1] > .12)) | (s == 11) | ~larg(nor | (s == 7), 241))
                    if not bun.any(): continue
                    al = np.where(bun, np.clip(gaussian_filter(bun.astype("float32"), 9) * 2 - 1, .02, 1), 0) * liber; im += d[:3] * al; liber -= al
                    nou = bun & ((v == 0) | (zap == 8)); z = ((nd > .4) & (d[1] > .025) & ~((s == 6) & (d[1] < .12))) | ((s == 11) & (nd > .1)); negru = ~z & (d[1] < .07) & (d[3] < .03); zap[nou] = np.where(negru, 8, 1 + np.where(z, np.clip(np.rint((nd - .1) * 12), 4, 6), np.where((d[1] > .1) & (d[3] < .2) & (s != 6), np.clip(np.rint((nd - .1) * 12), 0, 3), 0)))[nou]; v[nou] = zi
                    if ((v > 0) & (zap < 8)).mean() > .999 and liber.max() < .05: break
                t = ton(im / np.maximum(1 - liber, .02)); t[:, liber > .98] = 0
                if vechi:
                    o = vechi.read(window=w); are = o[4] > 0; t = np.where(are, t * (1 - liber) + o[:3] * liber, t).astype("uint8"); k = are & ((v == 0) | ((zap == 8) & (o[3] < 8))); zap[k], v[k] = o[3][k], o[4][k]
                t[:, v == 0] = 0; e = np.concatenate([t, zap[None], v[None]])
                out.write(e[:, dy:dy + m, dx:dx + n], window=Window(x, y, n, m))
        out.update_tags(scene=" ".join(sorted(stiute | {s[1] for s in sc})[-60:]))
    os.rename(f + ".part", f); shutil.rmtree(L); return nume, [s[0] for s in sc]

def lucreaza(patrat, S, ies, coada, procese):
    """Prelucrează pătratele. Dacă unul nu reușește, rămâne cel de data trecută; dacă nu există, se oprește tot, ca harta să nu iasă cu goluri."""
    [shutil.rmtree(d) for d in glob.glob(f"{ies}/tmp*")]; lipsa = []
    with ProcessPoolExecutor(procese) as ex:
        for nume, r in [(s[0], ex.submit(patrat, s)) for s in S]:
            try: print(*r.result(), flush=True)
            except BrokenProcessPool: raise
            except Exception as e: print(nume, "NEREUȘIT:", repr(e)[:300], flush=True); lipsa += [] if os.path.exists(f"{ies}/{nume}{coada}") else [nume]
    if lipsa: sys.exit(f"fără nicio imagine pentru {lipsa}")

def semnul(ies, coada, eticheta, nume, publicat):
    """Semnul imaginilor din care iese harta și al programului. Dacă este cel publicat, nu e nimic de făcut."""
    s = hashlib.sha256()
    for f in sorted(glob.glob(f"{ies}/*{coada}")):
        with rasterio.open(f) as o: s.update((os.path.basename(f) + o.tags().get(eticheta, "")).encode())
    for f in ("zapada_acum.py", "foto_iarna.py"): s.update(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), "rb").read())
    s = s.hexdigest()[:16]
    if s == publicat: print("nimic nou de publicat", flush=True); sys.exit()
    open(f"{ies}/{nume}.semn", "w").write(s)

def grila(relief, contur, decupaj=None):
    """Dalele z12 de munte din țară. Întoarce altitudinea și masca muntelui pe celule de 16 px, funcția care decupează o dală din ele, dalele și colțul grilei."""
    merc = lambda c: np.stack([O * c[:, 0] / 180, np.log(np.tan(np.pi / 4 + np.radians(c[:, 1]) / 2)) * 6378137], 1)
    zona = transform(shape(json.load(open(contur))["features"][0]["geometry"]), merc); PZ = prep(zona); x0, y0, x1, y1 = zona.bounds
    X0, X1, Y0, Y1 = int((x0 + O) // D) - 1, int((x1 + O) // D) + 1, int((O - y1) // D) - 1, int((O - y0) // D) + 1; C = lambda x, y: box(-O + x * D, O - (y + 1) * D, -O + (x + 1) * D, O - y * D)
    # muntele: peste 850 m, lărgit cu circa 5 km și stins treptat spre câmpie; o celulă are 16 px
    alt = np.zeros(((Y1 - Y0 + 1) * K, (X1 - X0 + 1) * K), "float32")
    for x in range(X0, X1 + 1):
        for y in range(Y0, Y1 + 1):
            if PZ.intersects(C(x, y)): alt[(y - Y0) * K:(y - Y0 + 1) * K, (x - X0) * K:(x - X0 + 1) * K] = relief.dala(x, y).reshape(K, 16, K, 16).mean((1, 3))
    MA = gaussian_filter(np.clip(1.6 - distance_transform_edt(alt <= MUNTE) / 51, 0, 1), 7.5); bucata = lambda G, x, y: G[(y - Y0) * K:(y - Y0 + 1) * K, (x - X0) * K:(x - X0 + 1) * K]
    dale = [(x, y) for x in range(X0, X1 + 1) for y in range(Y0, Y1 + 1) if bucata(MA, x, y).max() > .02 and (not decupaj or C(x, y).intersects(box(*transform_bounds("EPSG:4326", "EPSG:3857", *map(float, decupaj.split(","))))))]
    return alt, MA, bucata, dale, X0, Y0

def patratele(dale):
    """Pătratele Sentinel-2 care ating dalele, cu limitele lor în EPSG:3857."""
    munte = prep(unary_union([box(-O + x * D, O - (y + 1) * D, -O + (x + 1) * D, O - y * D) for x, y in dale]))
    with ThreadPoolExecutor(48) as ex:
        def atinge(p):
            s = dosare(f"{p}2025/6/"); j = descriere(s[0])[1] if s else None; b = j and transform_bounds("EPSG:4326", "EPSG:3857", *j["bbox"]); return (p, b) if j and munte.intersects(box(*b)) else None
        return [r for r in ex.map(atinge, [d for l in ex.map(dosare, [P + z for z in ("34/T/", "35/T/", "34/U/", "35/U/")]) for d in l]) if r]

def imagini(clase):
    """Dalele de zăpadă: alb (albăstrui unde e doar probabilă), cu atât mai opac cu cât este mai multă. Marginile se netezesc ușor, sub cât vede satelitul."""
    gata, n = {}, {k: np.dstack([np.where(c == 7, 255, 0), gaussian_filter(np.frombuffer(TARIE, "uint8")[c].astype("float32"), 1)]).astype("uint8") for k, c in clase.items()}; H = N // 2
    def una(a): b = io.BytesIO(); rgb = np.array(CULORI[1], "uint8") - (a[..., :1] / 255 * (np.array(CULORI[1]) - CULORI[7])).astype("uint8"); Image.fromarray(np.dstack([rgb, a[..., 1]])).save(b, "AVIF", quality=30, speed=6); return b.getvalue()
    for z in range(Z, 5, -1):
        with ThreadPoolExecutor(4) as ex: gata.update(zip([(z, *k) for k in n], ex.map(una, n.values())))
        s = {}
        for (x, y), a in n.items(): s.setdefault((x // 2, y // 2), np.zeros((N, N, 2), "uint8"))[y % 2 * H:y % 2 * H + H, x % 2 * H:x % 2 * H + H] = np.asarray(Image.fromarray(a, "LA").resize((H, H), Image.BOX))
        n = s
    return gata

def scrie(f, dale, tip, zmin, nume, sursa, **alt):
    with open(f, "wb") as o:
        w = Writer(o)
        for k in sorted(dale, key=lambda k: zxy_to_tileid(*k)): w.write_tile(zxy_to_tileid(*k), dale[k])
        w.finalize({"tile_type": tip, "tile_compression": Compression.NONE, "min_zoom": zmin, "max_zoom": Z, "min_lon_e7": 201000000, "min_lat_e7": 435000000, "max_lon_e7": 298500000, "max_lat_e7": 484200000, "center_zoom": 8, "center_lon_e7": 250000000, "center_lat_e7": 459000000}, {"name": nume, "attribution": sursa, **alt})
    print(nume, len(dale), "dale", round(sum(map(len, dale.values())) / 1e6, 1), "MB", flush=True)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); [ap.add_argument(k) for k in ("relief", "contur", "ies")]; ap.add_argument("--zi", default=dt.date.today().isoformat()); ap.add_argument("--zile", type=int, default=35); ap.add_argument("--zona", help="vest,sud,est,nord: doar o bucată, pentru probe"); ap.add_argument("--publicat", help="semnul hărții publicate"); ap.add_argument("patrate", nargs="*"); A = ap.parse_args()
    azi, ies = dt.date.fromisoformat(A.zi), A.ies; os.makedirs(ies, exist_ok=True); relief = Relief(A.relief)
    alt, MA, bucata, dale, X0, Y0 = grila(relief, A.contur, A.zona); pt = [p for p, _ in patratele(dale)]; nume = lambda p: "".join(p.split("/")[1:4])
    with ThreadPoolExecutor(48) as ex: S = [(nume(p), scene(p, azi, A.zile, ex)[:MAXIM], ies, set(dale), azi) for p in pt if not A.patrate or nume(p) in A.patrate]
    print(len(dale), "dale,", len(S), "pătrate,", sum(len(s[1]) for s in S), "imagini", flush=True)
    lucreaza(patrat, S, ies, ".tif", int(os.environ.get("PROCESE", 4))); semnul(ies, ".tif", "scene", "zapada-acum", A.publicat)
    F = [rasterio.open(f) for f in sorted(glob.glob(f"{ies}/*.tif"))]; G = []
    for f in F: m = f.read(5, out_shape=(f.height // 16, f.width // 16), resampling=Resampling.nearest) > 0; G.append(np.minimum(distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1] / 36, 1).astype("float32"))
    TEANC = np.memmap(f"{ies}/teanc.bin", "uint8", "w+", shape=(len(dale), 5, N, N))   # pe disc: toată țara nu încape în memorie
    def compune(i):
        x, y = xy = dale[i]; l = []
        for f, h in zip(F, G):
            c, r = round((-O + x * D - f.transform.c) / PX), round((f.transform.f - (O - y * D)) / PX)
            if c < 0 or r < 0 or c >= f.width or r >= f.height: continue
            with rasterio.open(f.name) as q: d = q.read(window=Window(c, r, N, N))
            d[4] = np.where(d[4] > 0, (ziua(azi) - d[4].astype(int)) % 255 + 1, 0)   # vechimea în zile + 1
            if d[4].any(): l.append((d[4][d[4] > 0].mean(), d, np.asarray(Image.fromarray(h[r // 16:r // 16 + K, c // 16:c // 16 + K]).resize((N, N), Image.BILINEAR)) * (d[4] > 0) + 1e-3 * (d[4] > 0)))
        if not l: return
        im, g = np.zeros((3, N, N), "float32"), np.zeros((N, N), "float32"); zap, v = np.zeros((N, N), "uint8"), np.zeros((N, N), "uint8")
        for _, d, k in sorted(l, key=lambda q: q[0]):   # cea mai nouă deasupra, topită la margine în cele de dedesubt
            k = np.minimum(k, 1 - g); im += d[:3] * k; g += k; n = (d[4] > 0) & ((v == 0) | (d[4] < v)); zap[n] = d[3][n]; v[n] = d[4][n]
        t = TEANC[i]; t[:3] = np.where(g > 0, im / np.maximum(g, 1e-6), 0).clip(0, 255); t[3], t[4] = zap, v; return xy, t[:3].transpose(1, 2, 0), t[3], t[4]
    print("compun", flush=True)
    with ThreadPoolExecutor(4) as ex: gata = [r for r in ex.map(compune, range(len(dale))) if r]
    # partea de zăpadă pe trepte de 100 m altitudine, netezită pe ~8 km: din terenul deschis spune ce este sub pădure și sub nori
    TR = 26; num, den = np.zeros((2, TR, alt.shape[0] // 4, alt.shape[1] // 4), "float32")   # celule de circa 570 m
    def inchis(im): return im.astype("float32").mean(2) < 92      # pădure sau umbră adâncă
    for (x, y), im, zap, v in gata:
        ok = (v > 0) & (zap < 8) & (~inchis(im) | ((zap >= 5) & (zap < 8))); a, b = (((zap >= 5) & (zap < 8)) & ok).reshape(K, 16, K, 16).mean((1, 3)), ok.reshape(K, 16, K, 16).mean((1, 3)); t = np.clip(bucata(alt, x, y) // 100, 0, TR - 1).astype(int); i, j = np.indices((K, K)); i += (y - Y0) * K; j += (x - X0) * K; np.add.at(num, (t, i // 4, j // 4), a); np.add.at(den, (t, i // 4, j // 4), b)
    for k in range(TR): num[k], den[k] = gaussian_filter(num[k], 10), gaussian_filter(den[k], 10)
    num, den = gaussian_filter(num, (1, 0, 0)), gaussian_filter(den, (1, 0, 0)); parte = (num + 1e-5 * (np.arange(TR)[:, None, None] > 16)) / (den + 1e-5)
    parte = np.maximum.accumulate(parte, 0)   # mai sus nu poate fi, de obicei, mai puțină zăpadă
    mare = lambda q, x, y: np.asarray(Image.fromarray(np.pad(q, 1, mode="edge")[(y - Y0) * K:(y - Y0) * K + K + 2, (x - X0) * K:(x - X0) * K + K + 2].astype("float32")).resize((N + 32, N + 32), Image.BILINEAR))[16:-16, 16:-16]
    def final(r):
        (x, y), im, zap, v = r; h = relief.dala(x, y); t = np.clip((h - 50) / 100, 0, TR - 1.001); k = t.astype(int); bi, bj = np.indices((N, N)) // 16; bi, bj = bi + (y - Y0) * K, bj + (x - X0) * K
        e = parte[k, bi // 4, bj // 4] * (1 - (t - k)) + parte[k + 1, bi // 4, bj // 4] * (t - k); c = np.where((zap >= 5) & (zap < 8), zap - 1, np.where((e > .55) & ((v == 0) | inchis(im) | ((zap == 8) & (h > 1100))), 7, np.where((zap >= 3) & (zap < 8), zap - 1, 0))).astype("uint8"); c[(mare(MA, x, y) < .5)] = 0
        return (x, y), c, v
    date, n2 = {}, {}
    with ThreadPoolExecutor(4) as ex:
        for (x, y), c, v in ex.map(final, gata):
            if c.any(): n2[x, y] = c
            q = np.bincount(v.ravel(), minlength=256); date[f"{x},{y}"] = [int(q[1:].argmax()) + 1 if q[1:].any() else 0, round(100 * int(q[0]) / v.size)]
    sursa = f"Conține date Copernicus Sentinel {azi.year}, prelucrate"
    scrie(f"{ies}/zapada-acum.pmtiles", imagini(n2), TileType.AVIF, 6, "zapada-acum", sursa, zile={"facuta": azi.isoformat(), "z": Z, "dale": date})
    os.remove(f"{ies}/teanc.bin")
