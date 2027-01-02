"""Hotărăște dacă se face acum o hartă nouă: la cererea administratorului sau, o dată pe lună, singură.
Rulează la fiecare câteva minute. Scrie „motiv=...” în GITHUB_OUTPUT când e ceva de pornit."""
import json, os, subprocess, sys, urllib.request
from datetime import datetime, timedelta, timezone

DUPA = timedelta(hours=6)       # 1 ale lunii, ora 6 UTC: minutele GitHub ale lunii noi sunt sigur la zi
DIN_NOU = timedelta(hours=20)   # după o încercare lunară nereușită se mai încearcă o dată pe zi
INCERCARI = 3                   # de atâtea ori pe lună, singură; apoi doar la cerere, ca să nu se consume minutele degeaba

def ora(t): return datetime.fromisoformat(t.replace("Z", "+00:00")) if t else None
def hotaraste(acum, versiune, ceruta, rulari):
    """versiune = data hărții publicate; ceruta = ultima cerere; rulari = [(pornită, stare, rezultat)], cea mai nouă întâi."""
    if any(stare != "completed" for _, stare, _ in rulari): return None
    ultima = rulari[0][0] if rulari else None
    if ceruta and ceruta <= acum and (not ultima or ceruta > ultima): return "cerere"
    luna = (acum - DUPA).strftime("%Y-%m")
    if versiune[:7] >= luna or ultima and acum - ultima < DIN_NOU: return None
    return "lunar" if sum(p.strftime("%Y-%m") == acum.strftime("%Y-%m") and r != "success" for p, _, r in rulari) < INCERCARI else None

def gh(*a): return subprocess.run(["gh", *a], check=True, capture_output=True, text=True).stdout
def cererea():
    q = urllib.request.Request(os.environ["SERVER"] + "/rest/v1/rpc/harta_ceruta", b"{}", {"apikey": os.environ["CHEIE"], "content-type": "application/json"})
    try:
        with urllib.request.urlopen(q, timeout=20) as r: return ora(json.load(r))
    except (OSError, ValueError) as e:   # serverul nu răspunde: actualizarea lunară merge și fără el
        print("cererea nu s-a putut citi:", e, file=sys.stderr); return None
if __name__ == "__main__":
    R = os.environ["GITHUB_REPOSITORY"]
    baza = next(p for p in json.loads(gh("release", "download", "proba", "-R", R, "-p", "catalog.json", "-O", "-"))["pachete"] if p["id"] == "baza")
    l = json.loads(gh("api", f"repos/{R}/actions/workflows/harta.yml/runs?branch=main&per_page=30"))["workflow_runs"]
    m = hotaraste(datetime.now(timezone.utc), baza["versiune"], cererea(), [(ora(r["created_at"]), r["status"], r["conclusion"]) for r in l])
    print("harta publicată:", baza["versiune"], "| de pornit:", m or "nimic")
    if m:
        with open(os.environ["GITHUB_OUTPUT"], "a") as f: f.write(f"motiv={m}\n")
