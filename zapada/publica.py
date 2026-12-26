"""Publică hărțile de iarnă în Releases, „proba”: publica.py <folder cu id.pmtiles și id.semn> <versiune>
Schimbă în catalog.json doar hărțile din folder. Fișierele vechi se șterg, afară de ultimele două: cine descarcă acum le termină."""
import hashlib, json, os, re, subprocess, sys, time
D, V = sys.argv[1:3]; R = os.environ["GITHUB_REPOSITORY"]; B = 8 * 1024 * 1024; IDURI = ("zapada-acum", "iarna-satelit"); PASTREZ = 2; LIMITA = 230_000_000   # cât încap amândouă pe site, care are cel mult 1 GB

def gh(*a):
    for i in range(4):
        r = subprocess.run(["gh", *a, "-R", R], capture_output=True, text=True)
        if not r.returncode: return r.stdout
        time.sleep(5 * (i + 1))
    sys.exit(f"gh {a[0]} {a[1]}: {r.stderr}")
def catalogul(): return json.loads(gh("release", "download", "proba", "-p", "catalog.json", "-O", "-"))

noi, acum = {}, {p["id"]: p for p in catalogul()["pachete"]}
for id in IDURI:
    f = f"{D}/{id}.pmtiles"
    if not os.path.exists(f): continue
    marime, vechi = os.path.getsize(f), acum[id]
    if marime + sum(p["marime"] for i, p in acum.items() if i in IDURI and i != id) > LIMITA: sys.exit(f"{id}: {marime} octeți, nu mai încape pe site")
    # o hartă brusc mult mai mică are goluri, una mult mai mare nu mai încape pe site
    if not .6 < marime / vechi["marime"] < 1.5: sys.exit(f"{id}: {marime} octeți față de {vechi['marime']}, nu se publică singură")
    with open(f, "rb") as h: sume = [hashlib.sha256(b).hexdigest() for b in iter(lambda: h.read(B), b"")]
    nume = f"CarpatrekMapApp-{id}-{V}.pmtiles"; os.rename(f, f"{D}/{nume}"); gh("release", "upload", "proba", f"{D}/{nume}", "--clobber")
    noi[id] = {"versiune": V, "fisier": nume, "marime": marime, "bucata": B, "sume": sume, "imagini": open(f"{D}/{id}.semn").read()}
if not noi: sys.exit("nimic de publicat")

# catalogul se ia din nou chiar înainte de scriere: între timp putea fi publicată și altă hartă
c = catalogul(); c["pachete"] = [{**p, **noi.get(p["id"], {})} for p in c["pachete"]]
with open(f"{D}/catalog.json", "w") as h: json.dump(c, h, ensure_ascii=False, indent=1)
gh("release", "upload", "proba", f"{D}/catalog.json", "--clobber")
c = catalogul(); folosite = {p["fisier"] for p in c["pachete"]}
if not all(n["fisier"] in folosite for n in noi.values()): sys.exit("catalogul a fost înlocuit între timp; rularea următoare îl repară")

fisiere = sorted(json.loads(gh("release", "view", "proba", "--json", "assets"))["assets"], key=lambda a: a["createdAt"], reverse=True)
for id in IDURI:
    vechi = [a["name"] for a in fisiere if re.fullmatch(rf"CarpatrekMapApp-{id}-[\d-]+\.pmtiles", a["name"]) and a["name"] not in folosite]
    for n in vechi[PASTREZ:]: gh("release", "delete-asset", "proba", n, "--yes"); print("șters", n)
print("publicat:", *(n["fisier"] for n in noi.values()))
