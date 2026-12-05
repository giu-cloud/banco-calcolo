#!/usr/bin/env python3
"""Novità di uno, passo 0: che cosa c'è davvero negli archivi aperti, mese per mese, e quanto pesa.
Solo elenchi e indici (niente dati scaricati, tranne una prova di velocità). Gira su GitHub (il banco non arriva ad Amazon).
Fonti: ECMWF open data (IFS e AIFS; Google, poi Amazon), NOAA GFS e GEFS (Amazon), ERA5 dell'archivio NSF NCAR (THREDDS),
ASCAT costiero di PO.DAAC (ricerca CMR, senza account)."""
import json, sys, time, datetime as dt, urllib.request, urllib.error

UA = {"User-Agent": "banco-shift/1.0"}
ECMWF_ROOTS = ["https://storage.googleapis.com/ecmwf-open-data", "https://ecmwf-forecasts.s3.amazonaws.com",
               "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"]
GFS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GEFS = "https://noaa-gefs-pds.s3.amazonaws.com"
CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
NCAR = "https://thredds.rda.ucar.edu/thredds/catalog/files/g/d633000/e5.oper.an.sfc"

def get(url, tries=3, timeout=40, head=False):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA, method="HEAD" if head else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, (b"" if head else r.read()), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return e.code, b"", {}
            time.sleep(2 + 3 * k)
        except Exception:
            time.sleep(2 + 3 * k)
    return 0, b"", {}

def ecmwf_index(day, hh, model, step):
    """model: ifs | aifs. Restituisce (percorso, byte di 10u+10v) o (None, 0)."""
    d = f"{day:%Y%m%d}"
    if model == "ifs":
        cands = [f"ifs/0p25/{s}" for s in (("oper", "scda") if hh in (6, 18) else ("oper",))] + \
                [f"0p4-beta/{s}" for s in (("oper", "scda") if hh in (6, 18) else ("oper",))]
    else:
        cands = ["aifs-single/0p25/oper", "aifs/0p25/oper"]
    for root in ECMWF_ROOTS:
        for c in cands:
            stream = c.split("/")[-1]
            url = f"{root}/{d}/{hh:02d}z/{c}/{d}{hh:02d}0000-{step}h-{stream}-fc.index"
            st, body, _ = get(url)
            if st == 200 and body:
                n = 0
                for l in body.decode().splitlines():
                    try:
                        j = json.loads(l)
                    except ValueError:
                        continue
                    if j.get("param") in ("10u", "10v"):
                        n += int(j.get("_length", 0))
                return c, n, root
            if st == 0:
                break   # questa copia non risponde: la prossima
    return None, 0, None

def noaa_idx(url):
    st, body, _ = get(url + ".idx")
    if st != 200 or not body:
        return None
    lines = body.decode().splitlines(); offs = [int(l.split(":")[1]) for l in lines]
    n = 0
    for i, l in enumerate(lines):
        if (":UGRD:10 m above ground:" in l or ":VGRD:10 m above ground:" in l) and i + 1 < len(lines):
            n += offs[i + 1] - offs[i]
    return n

def gfs(day, hh, step):
    return noaa_idx(f"{GFS}/gfs.{day:%Y%m%d}/{hh:02d}/atmos/gfs.t{hh:02d}z.pgrb2.0p25.f{step:03d}")

def gefs(day, hh, step):
    return noaa_idx(f"{GEFS}/gefs.{day:%Y%m%d}/{hh:02d}/atmos/pgrb2sp25/gec00.t{hh:02d}z.pgrb2s.0p25.f{step:03d}")

def ascat(sat, m0, m1):
    q = f"{CMR}?short_name=ASCAT{sat}-L2-Coastal&temporal={m0:%Y-%m-%d}T00:00:00Z,{m1:%Y-%m-%d}T23:59:59Z&bounding_box=2,34,20,46&page_size=1"
    st, body, h = get(q)
    if st != 200:
        return None, None
    hits = int(h.get("CMR-Hits", h.get("cmr-hits", "0")))
    size = None
    try:
        e = json.loads(body)["feed"]["entry"]
        if e:
            size = float(e[0].get("granule_size", 0) or 0)
    except Exception:
        pass
    return hits, size

def era5(m):
    st, body, _ = get(f"{NCAR}/{m:%Y%m}/catalog.xml")
    return st == 200 and b"10u" in body

def main(da, a):
    m = dt.date.fromisoformat(da).replace(day=1); end = dt.date.fromisoformat(a)
    rows = []; sizes = {}
    while m <= end:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = nxt - dt.timedelta(days=1)
        r = {"mese": f"{m:%Y-%m}"}
        for name, days in (("g1", m), ("g15", m.replace(day=15))):
            if days > end:
                continue
            for hh in (0, 6, 12, 18):
                for model in ("ifs", "aifs"):
                    c, n, root = ecmwf_index(days, hh, model, 24)
                    r[f"{model}_{hh:02d}_{name}"] = c or "-"
                    if n:
                        sizes.setdefault(f"{model}:{c}", []).append(n)
                    if root:
                        r["copia_ecmwf"] = root.split("//")[1].split("/")[0]
                n = gfs(days, hh, 24); r[f"gfs_{hh:02d}_{name}"] = "si" if n else "-"
                if n:
                    sizes.setdefault("gfs", []).append(n)
                n = gefs(days, hh, 24); r[f"gefs_{hh:02d}_{name}"] = "si" if n else "-"
                if n:
                    sizes.setdefault("gefs", []).append(n)
        for sat in ("B", "C"):
            hits, sz = ascat(sat, m, min(last, end)); r[f"ascat{sat}"] = hits
            if sz:
                sizes.setdefault(f"ascat{sat}_MB", []).append(sz)
        r["era5"] = "si" if era5(m) else "-"
        rows.append(r); print(json.dumps(r), flush=True)
        m = nxt
    # prova di velocità: un passo intero di 10u+10v di ECMWF e di GFS
    speed = {}
    for label, fn in (("ifs", lambda: ecmwf_speed()), ("gfs", lambda: gfs_speed())):
        try:
            speed[label] = fn()
        except Exception as e:
            speed[label] = str(e)
    json.dump({"righe": rows, "byte_10m_per_passo": {k: sum(v) / len(v) for k, v in sizes.items()}, "velocita": speed},
              open("inventario.json", "w"), indent=1)

def ecmwf_speed():
    day = dt.date.today() - dt.timedelta(days=30)
    for root in ECMWF_ROOTS:
        d = f"{day:%Y%m%d}"; base = f"{root}/{d}/00z/ifs/0p25/oper/{d}000000-24h-oper-fc"
        st, body, _ = get(base + ".index")
        if st != 200:
            continue
        t0 = time.time(); tot = 0
        for l in body.decode().splitlines():
            j = json.loads(l)
            if j.get("param") in ("10u", "10v"):
                a, n = int(j["_offset"]), int(j["_length"])
                req = urllib.request.Request(base + ".grib2", headers={**UA, "Range": f"bytes={a}-{a + n - 1}"})
                tot += len(urllib.request.urlopen(req, timeout=60).read())
        return {"copia": root, "byte": tot, "secondi": round(time.time() - t0, 2)}
    return None

def gfs_speed():
    day = dt.date.today() - dt.timedelta(days=30)
    url = f"{GFS}/gfs.{day:%Y%m%d}/00/atmos/gfs.t00z.pgrb2.0p25.f024"
    st, body, _ = get(url + ".idx"); lines = body.decode().splitlines(); offs = [int(l.split(":")[1]) for l in lines]
    t0 = time.time(); tot = 0
    for i, l in enumerate(lines):
        if ":UGRD:10 m above ground:" in l or ":VGRD:10 m above ground:" in l:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={offs[i]}-{offs[i + 1] - 1}"})
            tot += len(urllib.request.urlopen(req, timeout=60).read())
    return {"byte": tot, "secondi": round(time.time() - t0, 2)}

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
