"""Pornește construirea hărții în depozitul privat, așteaptă să se termine și aduce fișierele: construieste.py <folder>
HARTA_TOKEN: cheie GitHub doar pentru depozitul privat, cu Actions (scriere) și Contents (citire)."""
import json, os, subprocess, sys, time
D = sys.argv[1]; P = os.environ["PRIVAT"]; ID = f"{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
if not os.environ.get("GH_TOKEN"): sys.exit("lipsește secretul HARTA_TOKEN: vezi README, „Harta de bază”")
def gh(*a, incercari=6):
    for i in range(incercari):
        r = subprocess.run(["gh", *a], capture_output=True, text=True)
        if not r.returncode: return r.stdout
        if "HTTP 401" in r.stderr: sys.exit("HARTA_TOKEN nu mai este valabil: trebuie făcut altul")
        if i < incercari - 1: time.sleep(10 * (i + 1))
    sys.exit(f"gh {' '.join(a[:2])}: {r.stderr.strip()}")
# o singură încercare: o a doua pornire ar consuma minute de două ori
gh("workflow", "run", "harti.yml", "-R", P, "--ref", "main", "-f", f"id={ID}", incercari=1)
def rularea():
    l = json.loads(gh("api", f"repos/{P}/actions/workflows/harti.yml/runs?event=workflow_dispatch&per_page=20"))["workflow_runs"]
    return next((r for r in l if ID in r["display_title"]), None)
t0 = time.time()
while not (r := rularea()):
    if time.time() - t0 > 300: sys.exit("depozitul privat nu a pornit construirea")
    time.sleep(10)
while r["status"] != "completed":
    if time.time() - t0 > 80 * 60: sys.exit("construirea ține prea mult")
    time.sleep(30); r = json.loads(gh("api", f"repos/{P}/actions/runs/{r['id']}"))
print("construirea:", r["conclusion"], round((time.time() - t0) / 60), "min")
if r["conclusion"] != "success": sys.exit("construirea nu a reușit; jurnalul este în depozitul privat, la Actions")
gh("release", "download", "harta", "-R", P, "-D", D, "--clobber", "-p", "*.pmtiles", "-p", "info.json")
