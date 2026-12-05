#!/usr/bin/env python3
"""Novità di uno, pilota e archivio: scarica le corse dei modelli globali, ERA5 e ASCAT e tiene solo i 771 punti al largo
delle nove aree (aree.json, approvate da Giano il 5/12). Solo dati aperti.

  python3 pilota.py modelli DA A [--corse 0,12]   ECMWF IFS (0,4° nel 2023, poi 0,25°), AIFS, GFS, GEFS controllo:
        10u e 10v, passi 0-108 ogni 3 ore (AIFS ogni 6), corse delle 00 e 12. Un file per modello e mese:
        mod_<modello>_<AAAA-MM>.npz con corse (ore dal 2020-01-01), passi, u e v (int16, cm/s; -32768 = manca).
  python3 pilota.py era5 DA A        ERA5 orario (NSF NCAR, THREDDS, senza account) -> era5_<AAAA-MM>.npz
  python3 pilota.py ascat DA A       ASCAT costiero KNMI (Metop-B e C): elenco delle orbite sul riquadro da CMR (NASA,
        senza account), file dalla KNMI Data Platform con la chiave anonima pubblica. Si tengono le celle buone che
        cadono nel quadrato di 0,25° di un punto al largo (e non toccano la costa) -> ascat_<AAAA-MM>.npz
Ogni comando scrive i tempi in tempi_<comando>.json (per la stima di tempo e spazio).
"""
import datetime as dt, gzip, io, json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
import numpy as np

UA = {"User-Agent": "banco-shift/1.0"}
E0 = dt.datetime(2020, 1, 1)
HERE = os.path.dirname(os.path.abspath(__file__))
A = json.load(open(os.path.join(HERE, "aree.json")))
PTS = np.array([p for s in A["scatole"] for p in s["punti"]], dtype=float)          # (771, 2) lat, lon
ECMWF_ROOTS = ["https://storage.googleapis.com/ecmwf-open-data", "https://ecmwf-forecasts.s3.amazonaws.com",
               "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"]
GFS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GEFS = "https://noaa-gefs-pds.s3.amazonaws.com"
STAT = {"richieste": 0, "byte": 0, "campi": 0, "mancanti": 0, "secondi_rete": 0.0, "secondi_decodifica": 0.0}


def get(url, headers=None, tries=4, timeout=60):
    for k in range(tries):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            STAT["richieste"] += 1; STAT["byte"] += len(b); STAT["secondi_rete"] += time.time() - t0
            return b
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            time.sleep(2 + 4 * k)
        except Exception:
            time.sleep(2 + 4 * k)
    return None


# ------------------------------------------------------------------ decodifica e punti
def decode_points(msg):
    """Un messaggio GRIB2 (griglia regolare lat-lon) -> valori ai 771 punti, interpolazione bilineare."""
    import eccodes as ec
    t0 = time.time()
    h = ec.codes_new_from_message(msg)
    try:
        ni, nj = ec.codes_get(h, "Ni"), ec.codes_get(h, "Nj")
        la1 = ec.codes_get(h, "latitudeOfFirstGridPointInDegrees"); lo1 = ec.codes_get(h, "longitudeOfFirstGridPointInDegrees")
        di = ec.codes_get(h, "iDirectionIncrementInDegrees"); dj = ec.codes_get(h, "jDirectionIncrementInDegrees")
        jpos = ec.codes_get(h, "jScansPositively")
        f = ec.codes_get_values(h).reshape(nj, ni)
    finally:
        ec.codes_release(h)
    lat, lon = PTS[:, 0], PTS[:, 1]
    y = (lat - la1) / dj if jpos else (la1 - lat) / dj
    x = ((lon - lo1) % 360.0) / di
    glob = bool(ni * di > 359.0)
    j0 = np.floor(y).astype(int); i0 = np.floor(x).astype(int)
    wy = y - j0; wx = x - i0
    out = (j0 < 0) | (j0 > nj - 1)
    if not glob:
        out = out | (i0 < 0) | (i0 > ni - 1)
    j0 = np.clip(j0, 0, nj - 1); i0 = np.clip(i0, 0, ni - 1)
    j1 = np.minimum(j0 + 1, nj - 1); i1 = (i0 + 1) % ni if glob else np.minimum(i0 + 1, ni - 1)
    v = (f[j0, i0] * (1 - wx) * (1 - wy) + f[j0, i1] * wx * (1 - wy) + f[j1, i0] * (1 - wx) * wy + f[j1, i1] * wx * wy)
    v[out] = np.nan
    STAT["secondi_decodifica"] += time.time() - t0; STAT["campi"] += 1
    return v


def ecmwf_step(model, run, step):
    d = f"{run:%Y%m%d}"; hh = run.hour
    if model == "ifs":
        cands = (["ifs/0p25/oper", "0p4-beta/oper"] if hh in (0, 12) else ["ifs/0p25/scda", "0p4-beta/scda"])
    else:
        cands = ["aifs-single/0p25/oper", "aifs/0p25/oper"]
    for root in ECMWF_ROOTS:
        for c in cands:
            stream = c.split("/")[-1]
            base = f"{root}/{d}/{hh:02d}z/{c}/{d}{hh:02d}0000-{step}h-{stream}-fc"
            idx = get(base + ".index", tries=2)
            if not idx:
                continue
            out = {}
            for l in idx.decode().splitlines():
                try:
                    j = json.loads(l)
                except ValueError:
                    continue
                if j.get("param") in ("10u", "10v") and j.get("param") not in out:
                    a, n = int(j["_offset"]), int(j["_length"])
                    b = get(base + ".grib2", headers={"Range": f"bytes={a}-{a + n - 1}"})
                    if b:
                        out[j["param"]] = decode_points(b)
            if len(out) == 2:
                return out["10u"], out["10v"]
    return None


def noaa_step(model, run, step):
    if model == "gfs":
        url = f"{GFS}/gfs.{run:%Y%m%d}/{run.hour:02d}/atmos/gfs.t{run.hour:02d}z.pgrb2.0p25.f{step:03d}"
    else:
        url = f"{GEFS}/gefs.{run:%Y%m%d}/{run.hour:02d}/atmos/pgrb2sp25/gec00.t{run.hour:02d}z.pgrb2s.0p25.f{step:03d}"
    idx = get(url + ".idx", tries=3)
    if not idx:
        return None
    lines = idx.decode().splitlines(); offs = [int(l.split(":")[1]) for l in lines]
    out = {}
    for i, l in enumerate(lines):
        for key, name in ((":UGRD:10 m above ground:", "u"), (":VGRD:10 m above ground:", "v")):
            if key in l and name not in out:
                end = f"{offs[i + 1] - 1}" if i + 1 < len(lines) else ""
                b = get(url, headers={"Range": f"bytes={offs[i]}-{end}"})
                if b:
                    out[name] = decode_points(b)
    return (out["u"], out["v"]) if len(out) == 2 else None


MODELS = {"ifs": (ecmwf_step, 3), "aifs": (ecmwf_step, 6), "gfs": (noaa_step, 3), "gefs": (noaa_step, 3)}
STEPS_MAX = 108


def months(da, a):
    m = da.replace(day=1)
    while m <= a:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield m, nxt
        m = nxt


def cmd_modelli(da, a, corse):
    t_all = time.time()
    for model, (fn, dstep) in MODELS.items():
        steps = list(range(0, STEPS_MAX + 1, dstep))
        for m0, m1 in months(da, a):
            lo = max(da, m0); hi = min(a, m1 - dt.timedelta(days=1))
            runs = [dt.datetime(d.year, d.month, d.day, h) for d in (lo + dt.timedelta(days=k) for k in range((hi - lo).days + 1)) for h in corse]
            U = np.full((len(runs), len(steps), len(PTS)), -32768, np.int16); V = U.copy()
            tasks = [(i, j, r, s) for i, r in enumerate(runs) for j, s in enumerate(steps)]
            def work(t):
                i, j, r, s = t
                try:
                    return i, j, (fn(model, r, s) if fn is noaa_step else fn(model, r, s))
                except Exception as e:
                    return i, j, None
            t0 = time.time()
            with ThreadPoolExecutor(24) as ex:
                for i, j, res in ex.map(work, tasks):
                    if res is None:
                        STAT["mancanti"] += 1; continue
                    for X, r_ in ((U, res[0]), (V, res[1])):
                        q = np.clip(np.round(np.nan_to_num(r_ * 100, nan=-99999)), -32000, 32000)
                        q[~np.isfinite(r_)] = -32768
                        X[i, j] = q
            name = f"mod_{model}_{m0:%Y-%m}.npz"
            np.savez_compressed(name, corse=np.array([(r - E0).total_seconds() / 3600 for r in runs]), passi=np.array(steps), u=U, v=V)
            miss = int((U[:, :, 0] == -32768).sum())
            print(f"{name}: {len(runs)} corse x {len(steps)} passi, mancanti {miss}, {time.time() - t0:.0f} s, {os.path.getsize(name) / 1e6:.1f} MB", flush=True)
    STAT["secondi_totali"] = time.time() - t_all
    json.dump(STAT, open("tempi_modelli.json", "w"), indent=1)


def cmd_era5(da, a):
    import netCDF4
    t_all = time.time()
    RDA = "https://thredds.rda.ucar.edu/thredds/ncss/grid/files/g"
    for m0, m1 in months(da, a):
        last = m1 - dt.timedelta(days=1); lo = max(da, m0); hi = min(a, last)
        res = {}
        for code, var in (("128_165_10u", "VAR_10U"), ("128_166_10v", "VAR_10V")):
            url = (f"{RDA}/d633000/e5.oper.an.sfc/{m0:%Y%m}/e5.oper.an.sfc.{code}.ll025sc.{m0:%Y%m}0100_{last:%Y%m%d}23.nc?"
                   f"var={var}&north=46&south=34&west=2&east=20&horizStride=1&time_start={lo}T00:00:00Z&time_end={hi}T23:00:00Z&accept=netcdf3")
            data = None
            for k in range(8):
                data = get(url, tries=1, timeout=600)
                if data:
                    break
                time.sleep(30 * (k + 1))
            ds = netCDF4.Dataset("x", memory=data)
            la = np.asarray(ds["latitude"][:]); lo_ = np.asarray(ds["longitude"][:]) % 360
            tv = ds["time"]; times = netCDF4.num2date(tv[:], tv.units, only_use_cftime_datetimes=False)
            F = np.asarray(ds[var][:]); ds.close()
            jj = np.array([int(np.argmin(np.abs(la - p))) for p in PTS[:, 0]]); ii = np.array([int(np.argmin(np.abs(lo_ - (p % 360)))) for p in PTS[:, 1]])
            res[var] = F[:, jj, ii]
            res["t"] = np.array([(dt.datetime(t.year, t.month, t.day, t.hour) - E0).total_seconds() / 3600 for t in times])
        name = f"era5_{m0:%Y-%m}.npz"
        np.savez_compressed(name, ore=res["t"], u=np.round(res["VAR_10U"] * 100).astype(np.int16), v=np.round(res["VAR_10V"] * 100).astype(np.int16))
        print(f"{name}: {len(res['t'])} ore, {os.path.getsize(name) / 1e6:.1f} MB", flush=True)
    STAT["secondi_totali"] = time.time() - t_all
    json.dump(STAT, open("tempi_era5.json", "w"), indent=1)


# ------------------------------------------------------------------ ASCAT
KDP = "https://api.dataplatform.knmi.nl/open-data/v1"
ANON_KEY = os.environ.get("KNMI_API_KEY") or "eyJvcmciOiI1ZTU1NGUxOTI3NGE5NjAwMDEyYTNlYjEiLCJpZCI6IjUzYTg1ZDBhMmQ5YzRkYzJiYWNlNzQ4NTQ2Zjk4ODExIiwiaCI6Im11cm11cjEyOCJ9"
SATS = {"metopb": ("osisaf_ascat_b_coa", "nrt", 1, "ASCATB-L2-Coastal"), "metopc": ("osisaf_ascat_c_coa", "nrt", 2, "ASCATC-L2-Coastal")}
REJECT = ("knmi_quality_control_fails", "variational_quality_control_fails", "some_portion_of_wvc_is_over_ice",
          "not_enough_good_sigma0_for_wind_retrieval", "wind_inversion_not_successful", "rain_detected",
          "product_monitoring_event_flag")
LAND = "some_portion_of_wvc_is_over_land"


def cmr_names(short, d0, d1):
    out, page = [], 1
    while page < 30:
        q = (f"https://cmr.earthdata.nasa.gov/search/granules.json?short_name={short}&page_size=200&page_num={page}"
             f"&temporal={d0:%Y-%m-%d}T00:00:00Z,{d1:%Y-%m-%d}T23:59:59Z&bounding_box=2,34,20,46&sort_key=start_date")
        b = get(q)
        es = json.loads(b)["feed"]["entry"] if b else []
        for g in es:
            out.append(g.get("producer_granule_id") or g.get("title"))
        if len(es) < 200:
            break
        page += 1
    return out


def kdp_file(dataset, version, fname):
    for k in range(6):
        b = get(f"{KDP}/datasets/{dataset}/versions/{version}/files/{fname}/url", headers={"Authorization": ANON_KEY}, tries=1)
        if b:
            url = json.loads(b)["temporaryDownloadUrl"]
            return get(url, timeout=180)
        time.sleep(15 * (k + 1))
    return None


def cmd_ascat(da, a):
    import netCDF4
    t_all = time.time()
    # punto al largo per quadrato di 0,25°: chiave (riga, colonna) del nodo
    node = {(int(round(la * 4)), int(round(lo * 4))): k for k, (la, lo) in enumerate(PTS)}
    for m0, m1 in months(da, a):
        lo_d = max(da, m0); hi_d = min(a, m1 - dt.timedelta(days=1))
        recs = []; files_ok = files_bad = 0
        for sat, (dataset, version, code, short) in SATS.items():
            names = cmr_names(short, lo_d, hi_d)
            print(f"{sat} {m0:%Y-%m}: {len(names)} orbite sul riquadro", flush=True)
            for gname in names:
                fname = gname.replace(".gz", "")
                data = kdp_file(dataset, version, fname) or kdp_file(dataset, version, gname)
                if not data:
                    files_bad += 1; continue
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                try:
                    ds = netCDF4.Dataset("p", memory=data)
                    lat = np.ma.filled(ds["lat"][:].astype(float), np.nan); lon = np.ma.filled(ds["lon"][:].astype(float), np.nan)
                    lon = np.where(lon > 180, lon - 360, lon)
                    spd = np.ma.filled(ds["wind_speed"][:].astype(float), np.nan); wdir = np.ma.filled(ds["wind_dir"][:].astype(float), np.nan)
                    tsec = np.ma.filled(ds["time"][:].astype(float), np.nan)
                    fl = np.ma.filled(ds["wvc_quality_flag"][:], 0).astype(np.int64)
                    fv = ds["wvc_quality_flag"]; bits = dict(zip(fv.getncattr("flag_meanings").split(), np.atleast_1d(fv.getncattr("flag_masks")).astype(np.int64)))
                    tunits = ds["time"].units
                    conv = " ".join(str(ds["wind_dir"].getncattr(x)) for x in ds["wind_dir"].ncattrs()).lower()
                    ds.close()
                except Exception as e:
                    files_bad += 1; continue
                files_ok += 1
                toward = not ("meteorological convention" in conv or "coming from" in conv or "from which" in conv)
                bad = np.zeros(fl.shape, bool)
                for n in REJECT + (LAND,):
                    if n in bits:
                        bad |= (fl & bits[n]) != 0
                ok = ~bad & np.isfinite(spd) & np.isfinite(wdir) & np.isfinite(tsec) & (lat > 33.8) & (lat < 46.2) & (lon > 1.8) & (lon < 20.6)
                if not ok.any():
                    continue
                la, lo_, s_, w_, t_ = lat[ok], lon[ok], spd[ok], wdir[ok], tsec[ok]
                # la cella va al punto il cui quadrato di 0,25° (dal nodo verso nord-est, come le scatole) la contiene
                key_r = np.floor(la * 4).astype(int); key_c = np.floor(lo_ * 4).astype(int)
                kk = np.array([node.get((r, c), -1) for r, c in zip(key_r, key_c)])
                sel = kk >= 0
                if not sel.any():
                    continue
                th = np.radians(w_[sel] if toward else w_[sel] + 180.0)
                ref = netCDF4.num2date(0, tunits, only_use_cftime_datetimes=False)
                ref = dt.datetime(ref.year, ref.month, ref.day, ref.hour, ref.minute)
                hours = (t_[sel] / 3600.0) + (ref - E0).total_seconds() / 3600.0
                for k_, h_, u_, v_ in zip(kk[sel], hours, s_[sel] * np.sin(th), s_[sel] * np.cos(th)):
                    recs.append((h_, k_, u_, v_, code))
        R = np.array(recs, dtype=float) if recs else np.zeros((0, 5))
        name = f"ascat_{m0:%Y-%m}.npz"
        np.savez_compressed(name, ore=R[:, 0], punto=R[:, 1].astype(np.int16), u=np.round(R[:, 2] * 100).astype(np.int16),
                            v=np.round(R[:, 3] * 100).astype(np.int16), sat=R[:, 4].astype(np.int8))
        print(f"{name}: {len(R)} celle, orbite lette {files_ok}, non lette {files_bad}, {os.path.getsize(name) / 1e6:.1f} MB", flush=True)
    STAT["secondi_totali"] = time.time() - t_all
    json.dump(STAT, open("tempi_ascat.json", "w"), indent=1)


if __name__ == "__main__":
    cmd = sys.argv[1]; da = dt.date.fromisoformat(sys.argv[2]); a = dt.date.fromisoformat(sys.argv[3])
    if cmd == "modelli":
        corse = [int(x) for x in (sys.argv[5] if len(sys.argv) > 5 and sys.argv[4] == "--corse" else "0,12").split(",")]
        cmd_modelli(da, a, corse)
    elif cmd == "era5":
        cmd_era5(da, a)
    elif cmd == "ascat":
        cmd_ascat(da, a)
