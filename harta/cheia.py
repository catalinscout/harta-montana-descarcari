"""Verifică HARTA_TOKEN fără să pornească vreo construire: python3 harta/cheia.py
Citirea se probează pe codul și rulările depozitului privat; dreptul de a porni, cu o ramură care nu există: GitHub răspunde 422 dacă dreptul este, 403 dacă nu."""
import json, os, sys, urllib.error, urllib.request
P, T = os.environ["PRIVAT"], os.environ.get("HARTA_TOKEN", "")
if not T: sys.exit("secretul HARTA_TOKEN lipsește sau este gol")
if T != T.strip(): print("atenție: cheia are spații sau rânduri în plus")
def cere(cale, corp=None):
    q = urllib.request.Request(f"https://api.github.com/repos/{P}{cale}", json.dumps(corp).encode() if corp else None, {"authorization": f"Bearer {T.strip()}", "accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(q, timeout=30) as r: return r.status, r.headers
    except urllib.error.HTTPError as e: return e.code, e.headers
rele = []
for nume, bun, a in [("citește codul și fișierele construite (Contents)", 200, ("/contents/README.md",)), ("vede construirile (Actions)", 200, ("/actions/workflows/harti.yml/runs?per_page=1",)),
                     ("poate porni construirea (Actions, scriere)", 422, ("/actions/workflows/harti.yml/dispatches", {"ref": "ramura-care-nu-exista"}))]:
    cod, h = cere(*a); print("bine" if cod == bun else "NU", "|", nume, "|", cod)
    if cod != bun: rele.append(nume)
print("expiră:", h.get("github-authentication-token-expiration") or "nu are dată")
if rele: sys.exit("cheia nu este bună")
