"""Novità di uno: le nove aree al largo (oltre 15 miglia dalla costa) e le scatole di 0,75° che ci stanno dentro.
Scatole come nel filone A: 0,75° di lato, origine 34 N 2 E (stessi bordi dell'origine 34 N 5 E dei GRIB delle regate),
punti della griglia a 0,25° (3 x 3 per scatola). Un punto è "al largo" se dista più di 15 miglia dalle terre
grandi (oltre 1.000 km²) e più di 5 dalle isole piccole (maschera a 1 km, global-land-mask). Una scatola entra se almeno 3 dei suoi 9 punti sono al largo (la media usa solo quelli); va all'area
che contiene il suo centro (le aree si guardano nell'ordine scritto: vince la prima)."""
import numpy as np, json
from global_land_mask import globe
from scipy.ndimage import distance_transform_edt

LAT0, LON0, STEP, BOX = 34.0, 2.0, 0.25, 0.75
AREE = [  # nome, sigla, lat min, lat max, lon min, lon max (bordi delle scatole)
    ("Golfo del Leone", "LEO", 41.50, 43.75, 3.50, 6.50),
    ("Mar Ligure", "LIG", 43.00, 44.50, 6.50, 10.25),
    ("Mar di Sardegna", "SAR", 38.50, 43.00, 5.00, 8.00),
    ("Canale di Sicilia", "SIC", 35.50, 37.75, 11.00, 15.50),
    ("Canale di Sardegna", "CSA", 37.00, 38.50, 8.00, 12.50),
    ("Tirreno nord", "TN", 41.50, 43.75, 9.50, 12.50),
    ("Tirreno centrale", "TC", 39.25, 41.50, 9.50, 14.00),
    ("Tirreno sud", "TS", 37.75, 40.00, 12.50, 16.25),
    ("Ionio e uscita dello Stretto", "ION", 36.25, 39.25, 15.50, 18.50),
]
NM = 15.0
NM_ISOLE = 5.0
MINPT = 3

def maschera_largo(lat_min=33.5, lat_max=46.5, lon_min=1.5, lon_max=20.5, d=0.02):
    lats = np.arange(lat_min, lat_max + d / 2, d); lons = np.arange(lon_min, lon_max + d / 2, d)
    LO, LA = np.meshgrid(lons, lats)
    land = globe.is_land(LA, LO)
    # terre grandi (oltre 1.000 km²: continente, Sicilia, Sardegna, Corsica, Maiorca) e isole piccole (Eolie, Egadi,
    # Ustica, Pantelleria, Malta, Lampedusa, arcipelago toscano, Ponza...): dalle grandi 15 miglia, dalle piccole 5
    from scipy.ndimage import label
    lab, n = label(land)
    km2 = (d * 111.2) ** 2 * np.cos(np.radians(LA))
    area = np.bincount(lab.ravel(), weights=km2.ravel())
    big = np.isin(lab, np.nonzero(area > 1000)[0]) & land
    small = land & ~big
    samp = (d * 60, d * 60 * np.cos(np.radians(40)))
    dist_big = distance_transform_edt(~big, sampling=samp)
    dist_small = distance_transform_edt(~small, sampling=samp) if small.any() else np.full(land.shape, 1e9)
    # "dist" in miglia equivalenti: al largo se > 15, cioè oltre 15 miglia dalle grandi e oltre 5 dalle piccole
    dist = np.minimum(dist_big, dist_small * NM / NM_ISOLE)
    return lats, lons, land, dist

def scatole():
    lats, lons, land, dist = maschera_largo()
    def largo(la, lo):
        i = int(round((la - lats[0]) / (lats[1] - lats[0]))); j = int(round((lo - lons[0]) / (lons[1] - lons[0])))
        return (not land[i, j]) and dist[i, j] > NM
    out = []
    for bi, la0 in enumerate(np.arange(LAT0, 46.0, BOX)):
        for bj, lo0 in enumerate(np.arange(LON0, 20.0, BOX)):
            # punti della griglia a 0,25° dentro la scatola: i nodi la0, la0+0,25, la0+0,5 (come nel filone A)
            pts = [(la0 + STEP * k, lo0 + STEP * m) for k in range(3) for m in range(3)]
            ok = [p for p in pts if largo(*p)]
            if len(ok) < MINPT:
                continue
            cla, clo = la0 + BOX / 2, lo0 + BOX / 2
            for nome, sig, a, b, c, dd in AREE:
                if a <= cla < b and c <= clo < dd:
                    out.append(dict(area=sig, lat0=round(la0, 2), lon0=round(lo0, 2), punti=[[round(x, 3), round(y, 3)] for x, y in ok]))
                    break
    return out, (lats, lons, land, dist)

if __name__ == "__main__":
    sc, _ = scatole()
    json.dump(dict(aree=[dict(nome=n, sigla=s, lat=[a, b], lon=[c, d]) for n, s, a, b, c, d in AREE], miglia=NM, scatole=sc),
              open("aree.json", "w"), indent=0)
    from collections import Counter
    print(Counter(s["area"] for s in sc))
