import json, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from aree import maschera_largo, AREE, NM
d = json.load(open("aree.json"))
lats, lons, land, dist = maschera_largo(d=0.02)
fig, ax = plt.subplots(figsize=(11, 8.2), dpi=130)
from matplotlib.colors import ListedColormap
ax.imshow(np.where(land, 1.0, np.nan), extent=(lons[0], lons[-1], lats[0], lats[-1]), origin="lower", cmap=ListedColormap(["#c9c1a9"]), interpolation="nearest", aspect="auto")
ax.contour(lons, lats, land.astype(float), levels=[0.5], colors=["#6b6658"], linewidths=0.5)
ax.contour(lons, lats, np.where(land, 0, dist), levels=[NM], colors=["#9aa7b5"], linewidths=0.6, linestyles="dashed")
col = {"LEO": "#4e79a7", "LIG": "#f28e2b", "SAR": "#59a14f", "CSA": "#b07aa1", "TN": "#e15759", "TC": "#76b7b2",
       "TS": "#edc948", "SIC": "#ff9da7", "ION": "#9c755f"}
cnt = {}
for s in d["scatole"]:
    cnt[s["area"]] = cnt.get(s["area"], 0) + 1
    for la, lo in s["punti"]:
        ax.add_patch(Rectangle((lo, la), 0.25, 0.25, facecolor=col[s["area"]], alpha=0.75, lw=0))
    ax.add_patch(Rectangle((s["lon0"], s["lat0"]), 0.75, 0.75, facecolor="none", edgecolor=col[s["area"]], lw=0.9))
for nome, sig, a, b, c, dd in AREE:
    xs = [s["lon0"] + 0.375 for s in d["scatole"] if s["area"] == sig]; ys = [s["lat0"] + 0.375 for s in d["scatole"] if s["area"] == sig]
    ax.text(np.mean(xs), np.mean(ys), f"{nome}\n{cnt.get(sig, 0)} scatole", ha="center", va="center", fontsize=8.5,
            fontweight="bold", color="#1d1d1d", bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=col[sig], alpha=0.85))
ax.set_xlim(2.5, 19.5); ax.set_ylim(34.5, 45.0); ax.set_aspect(1 / np.cos(np.radians(40)))
ax.set_xticks(range(3, 20)); ax.set_yticks(range(35, 46)); ax.grid(color="#e6e6e6", lw=0.4)
ax.tick_params(labelsize=7)
ax.set_title("Novità di uno: le nove aree al largo (proposta del banco, 5/12)", fontsize=10)
ax.text(2.7, 34.65, "tratteggio: 15 miglia dalla costa (5 dalle isole piccole) · riquadri: scatole di 0,75° · celle colorate: punti a 0,25° usati nella media", fontsize=7, color="#555555")
fig.tight_layout(); fig.savefig("aree_novita_di_uno.png")
print(cnt)
