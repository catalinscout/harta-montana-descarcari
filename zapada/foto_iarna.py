"""Fotografia munților iarna: imaginea Sentinel-2 brută (L1C, 10 m pe pixel), cea mai nouă în care se vede limpede.
Folosire: foto_iarna.py <relief.pmtiles> <contur.geojson> <folder_iesire> [--zi AAAA-LL-ZZ] [--zile 35] [--zona v,s,e,n] [--publicat semn] [pătrat ...]
Scrie: iarna-satelit.pmtiles, cu ziua imaginii pe fiecare dală z12 în metadate.
La o rulare nouă în același folder se refac doar pătratele în care o imagine nouă este mai bună decât cele folosite.

De ce L1C și nu L2A: corecția L2A luminează artificial versanții umbriți și șterge stâncile de pe ei. Aici nu se desenează nimic: se scade
doar ceața albastră a aerului și se strâng luminile, ca să se vadă și zăpada în soare, și versantul în umbră. O imagine cu ceață sau cu
nori pierde în fața uneia mai vechi, dar limpede; unde este zăpadă chiar acum spune pachetul zapada-acum."""
import argparse, datetime as dt, glob, io, json, os, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np, rasterio
from PIL import Image
from pmtiles.tile import TileType
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt, gaussian_filter, uniform_filter
from zapada_acum import B, D, MUNTE, N, O, PX, Relief, Z, get, grila, lucreaza, patratele, scene, scrie, semnul, ziua

G = "https://storage.googleapis.com/"; GB = "gcp-public-data-sentinel-2"; R = 32; C = N // R; IMAGINI = 3   # alegerea imaginii se face pe celule de 32 px
AER = np.array([.012, .030, .062], "float32")[:, None, None]; ALB = np.array([.93, 1.03, 1.05], "float32")[:, None, None]

def benzi(d):
    """Adresele B04, B03, B02 din L1C pentru o imagine cunoscută după numele L2A."""
    s, p, zi = d.split("/")[-2].split("_")[:3]; u = f"{G}storage/v1/b/{GB}/o?maxResults=500&fields=items(name)&prefix=tiles/{p[:2]}/{p[2]}/{p[3:]}/{s}_MSIL1C_{zi}"
    n = [i["name"] for i in json.loads(get(u)).get("items", []) if "/IMG_DATA/" in i["name"]]; g = sorted({x.split("/")[4] for x in n})
    return [next(x for x in n if x.split("/")[4] == g[-1] and x.endswith(f"_{b}.jp2")) for b in ("B04", "B03", "B02")] if g else None

def ton(a):
    """Reflectanță în culori de ecran, cu margine în jur pentru claritate."""
    a = np.clip((a - AER) * ALB, 0, None); g = a.mean(0) + 1e-4; t = (np.log1p(9 * g) / np.log1p(9 * 1.65)) ** .85
    t = t + .9 * (t - gaussian_filter(t, 1.5)) + .25 * (t - gaussian_filter(t, 18)); return (np.clip((1 + (a / g - 1) * .8) * t, 0, 1) * 254 + 1).astype("uint8")

lim = lambda x, y: (-O + x * D, O - (y + 1) * D, -O + (x + 1) * D, O - y * D); atinge = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
def patrat(a):
    nume, sc, ies, dale, azi = a
    f = f"{ies}/{nume}.foto.tif"; stiute, folosite = set(), []
    if os.path.exists(f):
        with rasterio.open(f) as o: stiute, folosite = set(o.tags().get("scene", "").split()), o.tags().get("folosite", "").split()
    if all(s[1] in stiute for s in sc): return nume, "nimic nou"
    # imaginea de acum rămâne în concurs și după ce iese din fereastra de zile
    sc = sc + [(v, d) for d in folosite if d not in {s[1] for s in sc} and (v := (azi - dt.datetime.strptime(d.split("/")[-2].split("_")[2], "%Y%m%d").date()).days) <= 90]
    if not sc: return nume, "nicio imagine"
    with rasterio.open(f"/vsicurl/{B}{sc[0][1]}SCL.tif") as s: b = transform_bounds(s.crs, "EPSG:3857", *s.bounds)   # marginile din descriere sunt doar ale părții fotografiate
    dale = [d for d in dale if atinge(lim(*d), b)]
    if not dale: return nume, "fără munți"
    xs, ys = [d[0] for d in dale], [d[1] for d in dale]; x0, y0 = min(xs), min(ys); W, H = (max(xs) - x0 + 1) * N, (max(ys) - y0 + 1) * N; T = from_origin(-O + x0 * D, O - y0 * D, PX, PX)
    vrt = lambda u, r: WarpedVRT(rasterio.open(u), crs="EPSG:3857", transform=T, width=W, height=H, resampling=r); are = np.zeros((H // N, W // N), bool); are[[y - y0 for y in ys], [x - x0 for x in xs]] = True; are = are.repeat(C, 0).repeat(C, 1)
    # întâi norii, din clasificarea L2A citită rar: se descarcă doar imaginile care merită
    L = tempfile.mkdtemp(dir=ies); c = []; adrese = {}
    for v, d, *_ in sc:
        adrese[d] = benzi(d)
        if not adrese[d]: continue   # încă nepusă în arhiva Google: se caută din nou data viitoare
        with rasterio.open(f"/vsicurl/{B}{d}SCL.tif") as s, WarpedVRT(s, crs="EPSG:3857", transform=T * T.scale(R / 4), width=W * 4 // R, height=H * 4 // R, resampling=Resampling.nearest) as q: s = q.read(1).reshape(H // R, 4, W // R, 4)
        c.append((v, d, np.isin(s, (3, 8, 9, 10)).mean((1, 3)) * .8 + (s == 0).mean((1, 3)) * 9))
    ales, best = [], np.full(are.shape, 9.)
    for _ in range(IMAGINI):   # pe rând, imaginea care îmbunătățește cel mai mult
        r = [(np.minimum(best, uniform_filter(k, 9) + v * .006)[are].mean(), i) for i, (v, _, k) in enumerate(c) if i not in ales]
        if not r: break
        m, i = min(r)
        if best[are].mean() - m < .004: break
        ales.append(i); best = np.minimum(best, uniform_filter(c[i][2], 9) + c[i][0] * .006)
    etichete = dict(scene=" ".join(s[1] for s in sc if adrese[s[1]]), folosite=" ".join(sorted(c[i][1] for i in ales)))
    if folosite and etichete["folosite"] == " ".join(sorted(folosite)):
        with rasterio.open(f, "r+") as o: o.update_tags(**etichete)
        shutil.rmtree(L); return nume, "imaginile noi nu sunt mai bune"
    V, cost = [], []
    for i in ales:
        v, d, k = c[i]; u = adrese[d]
        with ThreadPoolExecutor(3) as ex: list(ex.map(lambda b: subprocess.run(["curl", "-sf", "--retry", "5", "--retry-all-errors", "-o", f"{L}/{i}_{b[0]}.jp2", f"{G}{GB}/{b[1]}"], check=True), enumerate(u)))
        with ThreadPoolExecutor(3) as ex: a = np.stack(list(ex.map(lambda b: vrt(f"{L}/{i}_{b}.jp2", Resampling.cubic).read(1), range(3))))
        [os.remove(f"{L}/{i}_{b}.jp2") for b in range(3)]
        # ceața: cel mai întunecat loc din jur (umbră, pădure) nu mai este întunecat
        z = np.where(a[2, ::4, ::4] > 0, a[2, ::4, ::4] / 1e4 - .1, 9); q = 8 * R // 4; z = np.pad(z, ((0, -z.shape[0] % q), (0, -z.shape[1] % q)), mode="edge"); z = np.percentile(z.reshape(z.shape[0] // q, q, z.shape[1] // q, q), 2, (1, 3))
        z = np.asarray(Image.fromarray(z.astype("float32")).resize((W // R, H // R), Image.BILINEAR)); V.append((v, a)); cost.append(gaussian_filter(uniform_filter(k, 5) + np.clip(z - .10, 0, .3) * 5 + v * .006, 1.5))
    if not V: shutil.rmtree(L); return nume, "nicio imagine"
    al = np.argmin(cost, 0); g = [gaussian_filter((al == i).astype("float32"), 1.2) for i in range(len(V))]; zi = np.array([ziua(azi - dt.timedelta(v)) for v, _ in V], "uint8")
    with rasterio.open(f + ".part", "w", driver="GTiff", crs="EPSG:3857", transform=T, width=W, height=H, count=4, dtype="uint8", tiled=True, blockxsize=N, blockysize=N, compress="deflate", zlevel=1) as out:
        for x, y in dale:
            X, Y = (x - x0) * N, (y - y0) * N; w = Window(X - 64, Y - 64, N + 128, N + 128).intersection(Window(0, 0, W, H)); r0, c0 = int(w.row_off), int(w.col_off); h, l = int(w.height), int(w.width); im = np.zeros((3, h, l), "float32"); s = np.zeros((h, l), "float32")
            for (v, a), k in zip(V, g):
                p = a[:, r0:r0 + h, c0:c0 + l]; m = np.asarray(Image.fromarray(k).resize((l, h), Image.BILINEAR, box=(c0 / R, r0 / R, (c0 + l) / R, (r0 + h) / R))) * (p > 0).all(0) + 1e-4 * (p > 0).all(0)
                im += (p.astype("float32") - 1000) / 1e4 * m; s += m
            t = ton(im / np.maximum(s, 1e-6)); t[:, s == 0] = 0; t = t[:, Y - r0:Y - r0 + N, X - c0:X - c0 + N]
            q = zi[al[Y // R:Y // R + C, X // R:X // R + C]].repeat(R, 0).repeat(R, 1); out.write(np.concatenate([t, np.where(t.any(0), q, 0)[None].astype("uint8")]), window=Window(X, Y, N, N))
        out.update_tags(**etichete)
    os.rename(f + ".part", f); shutil.rmtree(L); return nume, [v for v, _ in V]

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); [ap.add_argument(k) for k in ("relief", "contur", "ies")]; ap.add_argument("--zi", default=dt.date.today().isoformat()); ap.add_argument("--zile", type=int, default=35); ap.add_argument("--zona"); ap.add_argument("--tip", default="avif", choices=("avif", "webp")); ap.add_argument("--calitate", type=int, default=50); ap.add_argument("--publicat"); ap.add_argument("patrate", nargs="*"); A = ap.parse_args()
    azi, ies = dt.date.fromisoformat(A.zi), A.ies; os.makedirs(ies, exist_ok=True)
    alt, MA, bucata, dale, *_ = grila(Relief(A.relief), A.contur, A.zona)
    ma = np.clip(1.5 - distance_transform_edt(alt <= MUNTE) / 12, 0, 1); dale = [d for d in dale if bucata(ma, *d).max() > .02]   # muntele și circa 2 km în jur, stins la margine
    S = []; pt = patratele(dale)
    with ThreadPoolExecutor(32) as ex:
        for p, _ in pt:
            nume = "".join(p.split("/")[1:4])
            if not A.patrate or nume in A.patrate: S.append((nume, scene(p, azi, A.zile, ex)[:12], ies, dale, azi))
    lucreaza(patrat, S, ies, ".foto.tif", int(os.environ.get("PROCESE", 2))); semnul(ies, ".foto.tif", "folosite", "iarna-satelit", A.publicat)
    F = [rasterio.open(f) for f in sorted(glob.glob(f"{ies}/*.foto.tif"))]; sat, zile = {}, {}
    def imagine(im): b = io.BytesIO(); (Image.fromarray(im[..., :3]) if im[..., 3].min() > 250 else Image.fromarray(im)).save(b, A.tip.upper(), quality=A.calitate, **({"speed": 6} if A.tip == "avif" else {"method": 4, "alpha_quality": 40})); return b.getvalue()
    def masca(x, y): return np.asarray(Image.fromarray(bucata(ma, x, y).astype("float32")).resize((N, N), Image.BILINEAR))
    n1 = {}
    for x, y in dale:
        im, g, v = np.zeros((3, N, N), "float32"), np.zeros((N, N), "float32"), []
        for f in F:
            c, r = round((-O + x * D - f.transform.c) / PX), round((f.transform.f - (O - y * D)) / PX)
            if c < 0 or r < 0 or c >= f.width or r >= f.height: continue
            d = f.read(window=Window(c, r, N, N)); m = d[3] > 0
            if m.any(): k = np.clip(gaussian_filter(m.astype("float32"), 24) * 2 - 1, .001, 1) * m; im += d[:3] * k; g += k; v.append((k.sum(), np.bincount(d[3][m]).argmax()))   # pătratele vecine se topesc unul în altul
        if v: n1[x, y] = np.dstack([(255 * (im / np.maximum(g, 1e-6) / 255) ** .75).astype("uint8").transpose(1, 2, 0), (masca(x, y) * (g > 0) * 255).astype("uint8")]); zile[f"{x},{y}"] = [(ziua(azi) - int(max(v)[1])) % 255 + 1, 0]
    ex = ThreadPoolExecutor(4); gata = lambda z, n: sat.update(zip([(z, *k) for k in n], ex.map(imagine, n.values())))
    gata(Z, n1)
    for z in range(Z - 1, 5, -1):
        s, h = {}, N // 2
        for (x, y), im in n1.items(): s.setdefault((x // 2, y // 2), np.zeros((N, N, 4), "uint8"))[y % 2 * h:y % 2 * h + h, x % 2 * h:x % 2 * h + h] = np.asarray(Image.fromarray(im).resize((h, h), Image.BOX))
        n1 = s; gata(z, n1)
    scrie(f"{ies}/iarna-satelit.pmtiles", sat, TileType.AVIF if A.tip == "avif" else TileType.WEBP, 6, "iarna-satelit", f"Conține date Copernicus Sentinel {azi.year}, prelucrate", zile={"facuta": azi.isoformat(), "z": Z, "dale": zile})
