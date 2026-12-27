"""Compară hărțile făcute într-o probă cu cele publicate: compara.py <folder cu id.pmtiles> <folder cu catalog.json și hărțile publicate>
Spune câte dale lipsesc sau apar și cât diferă imaginea (0–255), ca o schimbare de program să se poată judeca fără publicare."""
import io, json, os, sys
import numpy as np
from PIL import Image
from pmtiles.reader import MmapSource, Reader, all_tiles
noi, vechi = sys.argv[1:3]
for p in json.load(open(f"{vechi}/catalog.json"))["pachete"]:
    f = f"{noi}/{p['id']}.pmtiles"
    if not os.path.exists(f): continue
    r = [Reader(MmapSource(open(x, "rb"))) for x in (f"{vechi}/{p['fisier']}", f)]; v, n = [dict(all_tiles(x.get_bytes)) for x in r]; d, zile = [], [x.metadata()["zile"] for x in r]
    for k in sorted(v.keys() & n.keys()):
        a, b = [np.asarray(Image.open(io.BytesIO(x[k])).convert("RGBA").resize((96, 96)), "float32") for x in (v, n)]; d.append((float(np.abs(a - b).mean()), k))
    d.sort(); print(f"{p['id']}: {len(v)} dale publicate, {len(n)} noi, lipsesc {len(v.keys() - n.keys())}, apar {len(n.keys() - v.keys())}; diferența mediană {d[len(d) // 2][0]:.2f}, medie {np.mean([x[0] for x in d]):.2f}")
    print("  cele mai schimbate:", [(k, round(x, 1)) for x, k in d[-6:]], "| făcute la", [z["facuta"] for z in zile], "| dale cu altă zi:", sum(zile[0]["dale"].get(k) != x for k, x in zile[1]["dale"].items()))
