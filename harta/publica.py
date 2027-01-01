"""Publică harta de bază și rețeaua de poteci în Releases, „proba”: publica.py <folder cu baza.pmtiles, retea.pmtiles, info.json> <versiune>
Le publică împreună sau deloc. În catalog.json schimbă doar aceste două hărți. Fișierele vechi se șterg, afară de ultimul: cine descarcă acum îl termină."""
import hashlib, json, os, re, subprocess, sys, time
D, V = sys.argv[1:3]; R = os.environ["GITHUB_REPOSITORY"]; B = 8 * 1024 * 1024; IDURI = ("baza", "retea"); PASTREZ = 1
SITE = 975_000_000              # cât pot avea toate hărțile: site-ul are cel mult 1 GB, iar aplicația are și ea loc în el
CRESTERE = (.95, 1.12)          # față de harta publicată; dincolo de atât e o greșeală, nu o lună de modificări în OSM
# Rețeaua din 2026-12-26 avea și drumuri de peste graniță, pe care extrasul Geofabrik nu le are: prima înlocuire iese cu ~12% mai mică (măsurat).
CRESTERE_DE_LA = {("retea", "2026-12-26"): (.86, 1.12)}

def gh(*a):
    for i in range(4):
        r = subprocess.run(["gh", *a, "-R", R], capture_output=True, text=True)
        if not r.returncode: return r.stdout
        time.sleep(5 * (i + 1))
    sys.exit(f"gh {a[0]} {a[1]}: {r.stderr}")
def catalogul(): return json.loads(gh("release", "download", "proba", "-p", "catalog.json", "-O", "-"))

info, acum, noi = json.load(open(f"{D}/info.json")), {p["id"]: p for p in catalogul()["pachete"]}, {}
for id in IDURI:   # întâi toate verificările, apoi prima publicare
    f = f"{D}/{id}.pmtiles"; marime, vechi = os.path.getsize(f), acum[id]["marime"]
    with open(f, "rb") as h: intreg, sume = hashlib.sha256(), []; [(intreg.update(b), sume.append(hashlib.sha256(b).hexdigest())) for b in iter(lambda: h.read(B), b"")]
    if intreg.hexdigest() != info["sume"][id]: sys.exit(f"{id}: suma nu corespunde cu harta construită")
    jos, sus = CRESTERE_DE_LA.get((id, acum[id]["versiune"]), CRESTERE)
    if not jos < marime / vechi < sus: sys.exit(f"{id}: {marime} octeți față de {vechi}; se verifică de om, nu se publică singură")
    noi[id] = {"versiune": V, "fisier": f"CarpatrekMapApp-{id}-{V}.pmtiles", "marime": marime, "bucata": B, "sume": sume, **({"osm": info["osm"]} if info.get("osm") else {})}
total = sum(noi.get(i, p)["marime"] for i, p in acum.items())
if total > SITE: sys.exit(f"hărțile ar avea {total / 1e6:.0f} MB, nu mai încap pe site")
for id, n in noi.items(): os.rename(f"{D}/{id}.pmtiles", f"{D}/{n['fisier']}"); gh("release", "upload", "proba", f"{D}/{n['fisier']}", "--clobber")

# catalogul se ia din nou chiar înainte de scriere: între timp putea fi publicată și altă hartă
c = catalogul(); c["pachete"] = [{**p, **noi.get(p["id"], {})} for p in c["pachete"]]
with open(f"{D}/catalog.json", "w") as h: json.dump(c, h, ensure_ascii=False, indent=1)
gh("release", "upload", "proba", f"{D}/catalog.json", "--clobber")
c = catalogul(); folosite = {p["fisier"] for p in c["pachete"]}
if not all(n["fisier"] in folosite for n in noi.values()): sys.exit("catalogul a fost înlocuit între timp; harta nouă nu se vede încă")

fisiere = sorted(json.loads(gh("release", "view", "proba", "--json", "assets"))["assets"], key=lambda a: a["createdAt"], reverse=True)
for id in IDURI:
    vechi = [a["name"] for a in fisiere if re.fullmatch(rf"CarpatrekMapApp-{id}-[\d-]+\.pmtiles", a["name"]) and a["name"] not in folosite]
    for n in vechi[PASTREZ:]: gh("release", "delete-asset", "proba", n, "--yes"); print("șters", n)
print("publicat:", *(n["fisier"] for n in noi.values()), "| toate hărțile:", total // 1_000_000, "MB")
