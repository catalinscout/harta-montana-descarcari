"""Face site-ul web din versiunea publicată în Releases: python3 -I unelte/web.py <fișierele descărcate> <site>
Aplicația este aceeași ca în APK; se schimbă doar locul hărților, care pe web stau lângă ea, în harti/."""
import hashlib, json, os, pathlib, re, sys

GITHUB = b"https://github.com/catalinscout/harta-montana-descarcari/releases/download/proba"
# pachete care nu se pun pe web, dacă site-ul trece de limită
FARA_WEB: set[str] = set()
LIMITA = 1_000_000_000  # cât acceptă GitHub Pages pentru un site

sursa, site = map(pathlib.Path, sys.argv[1:3])
v = json.loads((sursa / "aplicatie.json").read_text())
aplicatie = (sursa / v["fisier"]).read_bytes()
if hashlib.sha256(aplicatie).hexdigest() != v["suma"]:
    sys.exit(f"{v['fisier']}: suma nu corespunde")

inlocuiri = 0
for cale, inceput, marime in v["fisiere"]:
    tinta = (site / cale).resolve()
    if not tinta.is_relative_to(site.resolve()):
        sys.exit(f"cale nepermisă: {cale}")
    continut = aplicatie[inceput:inceput + marime]
    if cale.endswith(".js"):
        inlocuiri += continut.count(GITHUB)
        continut = continut.replace(GITHUB, b"./harti")
    tinta.parent.mkdir(parents=True, exist_ok=True)
    tinta.write_bytes(continut)
if not inlocuiri:
    sys.exit("adresa hărților nu apare în aplicație; pe web nu s-ar încărca nicio hartă")

# Cheia Google pentru satelit e vizibilă oricui în pagină; o apără restricția la adresele site-ului, din Google Cloud.
cheie = os.environ.get("GOOGLE_MAPS_WEB_KEY", "").strip()
if cheie:
    if not re.fullmatch(r"[\w-]{20,100}", cheie):
        sys.exit("GOOGLE_MAPS_WEB_KEY nu arată ca o cheie Google; verifică să fie copiată întreagă, fără alt text")
    pagina = site / "index.html"
    html = pagina.read_text()
    if "<head>" not in html:
        sys.exit("index.html nu are <head>, deci cheia Google nu are unde fi pusă")
    pagina.write_text(html.replace("<head>", f'<head>\n<meta name="google-maps" content="{cheie}">', 1))
print("satelit Google:", "da" if cheie else "nu, lipsește secretul GOOGLE_MAPS_WEB_KEY")

# APK-ul nu are nevoie de sw.js; pe web, el face ca aplicația să pornească fără internet
if not (site / "sw.js").exists():
    fisiere = sorted(c for c, _, _ in v["fisiere"])
    suma = hashlib.sha256(b"".join(c.encode() + (site / c).read_bytes() for c in fisiere)).hexdigest()[:12]
    sw = pathlib.Path(__file__).with_name("sw.js").read_text()
    (site / "sw.js").write_text(sw.replace("__VERSIUNE__", suma).replace(
        "__FISIERE__", json.dumps(["./"] + [c for c in fisiere if c != "index.html"], ensure_ascii=False)))

# linkul scurt de descărcare, map.carpatrek.com/apk; nu depinde de aplicație și sw.js îl ocolește
(site / "apk.html").write_text(pathlib.Path(__file__).with_name("apk.html").read_text())

(site / "harti").mkdir(exist_ok=True)
catalog = json.loads((sursa / "catalog.json").read_text())
catalog["pachete"] = [p for p in catalog["pachete"] if p["id"] not in FARA_WEB]
(site / "harti" / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False))
for nume, marime in [(p["fisier"], p["marime"]) for p in catalog["pachete"]]:
    if marime is not None and (sursa / nume).stat().st_size != marime:
        sys.exit(f"{nume}: mărimea nu corespunde cu catalogul")
    os.link(sursa / nume, site / "harti" / nume)

total = sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
print(f"versiunea {v['versiune']}, {total / 1e6:.0f} MB")
if total > LIMITA:
    sys.exit("site-ul depășește limita GitHub Pages de 1 GB")
