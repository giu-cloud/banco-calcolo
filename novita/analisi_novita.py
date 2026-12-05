#!/usr/bin/env python3
"""Novità di uno: dai file del pilota/archivio (mod_*.npz, era5_*.npz, ascat_*.npz) alle novità, ai casi e alle misure.
Definizioni: banco_di_prova/novita_di_uno_proposta_05_12.md, con le modifiche di Fable del 5/12
(banco_di_prova/novita_di_uno_risposta_fable_05_12.md):
  - analisi principale per famiglie: la novità è del modello principale della famiglia (IFS per ECMWF, GFS per NOAA), ed è
    "di una famiglia" se l'ultima corsa dell'altra famiglia (il suo voto: media dei suoi modelli) non la mostra;
    a quattro modelli come seconda tabella (novità di uno, di famiglia, condivisa);
  - consenso degli altri con un voto per famiglia (media dei modelli della famiglia, poi media delle famiglie);
  - controllo: la stessa p nelle coppie senza salto (stesso modello, area, anticipo); conta la differenza;
  - AIFS si giudica solo con ASCAT (ERA5 è mostrato, non usato per concludere);
  - buchi di vento: "il vento cala" (nuova sotto 6 nodi dove la vecchia ne dava almeno 10) e "il vento entra" separati;
    per "cala" anche la durata del buco nel vero (ERA5, ore di fila sotto 6 nodi nella scatola) quando aveva ragione.
p: la corsa nuova del modello più vicina al vero del consenso degli altri. a: parte del salto che si avvera (filone A).
Uso: python3 analisi_novita.py <cartella> [--aree TC,SIC] [--sigillo]
"""
import glob, json, os, sys, collections, datetime as dt
import numpy as np

KN = 1.943844
K4, K6, K8, K10 = 4 / KN, 6 / KN, 8 / KN, 10 / KN
DELAY = {"ifs": 8, "aifs": 8, "gfs": 5, "gefs": 6}
FAM = {"ifs": "E", "aifs": "E", "gfs": "N", "gefs": "N"}
MAIN = {"E": "ifs", "N": "gfs"}
MODELS = ["ifs", "aifs", "gfs", "gefs"]
NSTEP = 37
LEADS = [(3, 12, "3-12"), (15, 24, "12-24"), (27, 48, "24-48"), (51, 96, "48-96")]
TYPES = {1: "cala", 2: "entra", 3: "rotazione", 4: "forza"}
RNG = np.random.default_rng(20261205)


def load(folder, aree_path):
    A = json.load(open(aree_path))
    pts = [p for s in A["scatole"] for p in s["punti"]]
    P = len(pts); boxes = []; k = 0
    for s in A["scatole"]:
        n = len(s["punti"]); boxes.append((s["area"], list(range(k, k + n)))); k += n
    W = np.zeros((P, len(boxes)), np.float32)
    for b, (_, idx) in enumerate(boxes):
        W[idx, b] = 1.0 / len(idx)
    M = {}
    for m in MODELS:
        fs = sorted(glob.glob(os.path.join(folder, f"mod_{m}_*.npz")))
        if not fs:
            continue
        runs, U, V = [], [], []
        for f in fs:
            z = np.load(f)
            st = list(z["passi"]); u = z["u"].astype(np.float32); v = z["v"].astype(np.float32)
            miss = (z["u"] == -32768) | (z["v"] == -32768)
            u[miss] = np.nan; v[miss] = np.nan; u /= 100; v /= 100
            uu = np.full((len(z["corse"]), NSTEP, P), np.nan, np.float32); vv = uu.copy()
            for j, s in enumerate(st):
                if s % 3 == 0 and s // 3 < NSTEP:
                    uu[:, s // 3] = u[:, j]; vv[:, s // 3] = v[:, j]
            runs += list(z["corse"]); U.append(uu); V.append(vv)
        runs = np.array(runs); U = np.concatenate(U); V = np.concatenate(V)
        o = np.argsort(runs); runs, U, V = runs[o], U[o], V[o]
        S = np.hypot(U, V)
        bad = np.isnan(U).astype(np.float32) @ (W > 0).astype(np.float32) > 0

        def bm(X):
            Y = np.nan_to_num(X) @ W; Y[bad] = np.nan; return Y
        M[m] = dict(runs=runs, idx={int(r): i for i, r in enumerate(runs)}, U=U, V=V, BU=bm(U), BV=bm(V), BS=bm(S))
    E = None
    fs = sorted(glob.glob(os.path.join(folder, "era5_*.npz")))
    if fs:
        h = np.concatenate([np.load(f)["ore"] for f in fs])
        u = np.concatenate([np.load(f)["u"] for f in fs]) / 100.0; v = np.concatenate([np.load(f)["v"] for f in fs]) / 100.0
        E = dict(ore={int(x): i for i, x in enumerate(h)}, u=u, v=v, s=np.hypot(u, v))
    S_ = None
    fs = sorted(glob.glob(os.path.join(folder, "ascat_*.npz")))
    if fs:
        S_ = {k: np.concatenate([np.load(f)[k] for f in fs]) for k in ("ore", "punto", "u", "v", "sat")}
    return A, boxes, W, M, E, S_


def ascat_boxes(S_, boxes):
    """ASCAT per finestra di 3 ore (centrata sulle ore sinottiche) e scatola, con almeno 8 celle:
    {(V, b): (u, v, pesi per punto)}."""
    out = {}
    if S_ is None:
        return out
    p2b = {p: b for b, (_, idx) in enumerate(boxes) for p in idx}
    Vw = (np.round(S_["ore"] / 3.0) * 3.0).astype(int)
    groups = collections.defaultdict(list)
    for k in range(len(Vw)):
        b = p2b.get(int(S_["punto"][k]))
        if b is not None:
            groups[(int(Vw[k]), b)].append(k)
    for key, ks in groups.items():
        if len(ks) >= 8:
            ks = np.array(ks)
            out[key] = (S_["u"][ks].mean() / 100.0, S_["v"][ks].mean() / 100.0, collections.Counter(S_["punto"][ks].astype(int)))
    return out


def angle(u1, v1, u2, v2):
    a = np.degrees(np.arctan2(u1, v1) - np.arctan2(u2, v2))
    return np.abs((a + 180) % 360 - 180)


def classify(new, old):
    sn, so = new[2], old[2]
    cala = (sn < K6) & (so >= K10); entra = (sn >= K10) & (so < K6)
    rot = (angle(new[0], new[1], old[0], old[1]) >= 20) & (sn >= K6) & (so >= K6)
    ratio = sn / np.maximum(so, 1e-6)
    hole = ((sn < K4) & (so >= K8)) | ((so < K4) & (sn >= K8))
    frz = ((ratio < 0.77) | (ratio > 1.30)) & (np.maximum(sn, so) >= K6) & ~hole
    typ = np.where(cala, 1, np.where(entra, 2, np.where(rot, 3, np.where(frz, 4, 0))))
    nojump = (angle(new[0], new[1], old[0], old[1]) < 20) & (sn >= K6) & (so >= K6) & (ratio >= 0.77) & (ratio <= 1.30)
    return typ, nojump


def latest(M, x, lim):
    rx = M[x]["runs"]; j = np.searchsorted(rx, lim, side="right") - 1
    return j if j >= 0 else None


def model_at(M, x, j, Vt, pts_w=None, b=None, W=None):
    """Valore (u, v) del modello x, corsa j, all'ora Vt: media di scatola (b) o media pesata sui punti (pts_w)."""
    if j is None:
        return None
    kx = int(round((Vt - M[x]["runs"][j]) / 3))
    if kx < 0 or kx >= NSTEP:
        return None
    if pts_w is not None:
        p = np.array(list(pts_w.keys())); w = np.array(list(pts_w.values()), float)
        u = M[x]["U"][j, kx, p]; v = M[x]["V"][j, kx, p]
        if np.isnan(u).any():
            return None
        return float((u * w).sum() / w.sum()), float((v * w).sum() / w.sum())
    u = M[x]["BU"][j, kx, b]; v = M[x]["BV"][j, kx, b]
    return None if np.isnan(u) else (float(u), float(v))


def run(folder, areas_sel, seal):
    A, boxes, W, M, E, S_ = load(folder, os.path.join(os.path.dirname(os.path.abspath(__file__)), "aree.json"))
    areas_sel = areas_sel or {a for a, _ in boxes}
    asc = ascat_boxes(S_, boxes)
    bsel = np.array([a in areas_sel for a, _ in boxes])
    # casi: chiave -> elenco di misure per membro
    # analisi "fam" (per famiglie, modello principale) e "q" (a quattro modelli)
    cases = collections.defaultdict(list)
    nco = collections.Counter()
    for m in M:
        R = M[m]
        for i, T in enumerate(R["runs"]):
            io = R["idx"].get(int(T - 12))
            if io is None:
                continue
            others = {x: latest(M, x, T + DELAY[m] - DELAY[x]) for x in M if x != m}
            for lo, hi, lc in LEADS:
                for step in range(lo, hi + 1, 3):
                    k = step // 3; Vt = T + step
                    new = (R["BU"][i, k], R["BV"][i, k], R["BS"][i, k]); old = (R["BU"][io, k + 4], R["BV"][io, k + 4], R["BS"][io, k + 4])
                    ok = bsel & np.isfinite(new[0]) & np.isfinite(old[0])
                    if not ok.any():
                        continue
                    typ, nojump = classify(new, old)
                    for b in np.nonzero(ok & ((typ > 0) | nojump))[0]:
                        # voti degli altri modelli nella scatola
                        ov = {}
                        for x, j in others.items():
                            val = model_at(M, x, j, Vt, b=b)
                            if val is not None:
                                ov[x] = val
                        fams = {FAM[x] for x in ov}
                        other_fam = "N" if FAM[m] == "E" else "E"
                        if len(ov) < 2 or other_fam not in fams:
                            continue
                        nb, ob = (new[0][b], new[1][b]), (old[0][b], old[1][b])
                        shows = {x for x, val in ov.items() if np.hypot(val[0] - nb[0], val[1] - nb[1]) < np.hypot(val[0] - ob[0], val[1] - ob[1])}
                        # famiglia: voto dell'altra famiglia = media dei suoi modelli
                        of = [ov[x] for x in ov if FAM[x] == other_fam]
                        ofv = (np.mean([v[0] for v in of]), np.mean([v[1] for v in of]))
                        fam_shows = np.hypot(ofv[0] - nb[0], ofv[1] - nb[1]) < np.hypot(ofv[0] - ob[0], ofv[1] - ob[1])
                        t = int(typ[b]) if typ[b] > 0 else 0
                        if t == 0:
                            cat_q = cat_f = "controllo"
                        else:
                            cat_q = "uno" if not shows else ("famiglia" if all(FAM[x] == FAM[m] for x in shows) else "condivisa")
                            cat_f = "di una famiglia" if not fam_shows else "condivisa"
                        # le misure con i due veri
                        meas = {}
                        for truth in ("ascat", "era5"):
                            if truth == "ascat":
                                if step < 12 or (int(Vt), int(b)) not in asc:
                                    continue
                                tu, tv, pw = asc[(int(Vt), int(b))]
                                mn = model_at(M, m, i, Vt, pts_w=pw); mo = model_at(M, m, io, Vt, pts_w=pw)
                                vot = {x: model_at(M, x, j, Vt, pts_w=pw) for x, j in others.items() if x in ov}
                            else:
                                if E is None:
                                    continue
                                ii = [E["ore"].get(int(Vt + d)) for d in (-1, 0, 1)]
                                if any(q is None for q in ii):
                                    continue
                                idx = boxes[b][1]
                                tu = float(E["u"][ii][:, idx].mean()); tv = float(E["v"][ii][:, idx].mean())
                                mn, mo = nb, ob; vot = {x: ov[x] for x in ov}
                            vot = {x: v for x, v in vot.items() if v is not None}
                            if mn is None or mo is None or len(vot) < 1:
                                continue
                            # consenso degli altri: un voto per famiglia
                            fv = collections.defaultdict(list)
                            for x, v in vot.items():
                                fv[FAM[x]].append(v)
                            fvote = [(np.mean([v[0] for v in L]), np.mean([v[1] for v in L])) for L in fv.values()]
                            cons = (np.mean([v[0] for v in fvote]), np.mean([v[1] for v in fvote]))
                            ofam = fv.get(other_fam)
                            ocons = (np.mean([v[0] for v in ofam]), np.mean([v[1] for v in ofam])) if ofam else None
                            dn = np.hypot(mn[0] - tu, mn[1] - tv)
                            hit_q = dn < np.hypot(cons[0] - tu, cons[1] - tv)
                            hit_f = (dn < np.hypot(ocons[0] - tu, ocons[1] - tv)) if ocons else None
                            du, dv = mn[0] - mo[0], mn[1] - mo[1]
                            num = (tu - mo[0]) * du + (tv - mo[1]) * dv; den = du * du + dv * dv
                            side = None
                            if t in (1, 2):
                                ts = np.hypot(tu, tv)
                                side = (ts < K8) if t == 1 else (ts >= K8)
                            dur = None
                            if t == 1 and truth == "era5" and side:
                                # durata del buco nel vero: ore di fila sotto 6 nodi nella scatola, attorno all'ora valida
                                idx = boxes[b][1]; h0 = int(Vt); n_ = 0
                                for dirn in (-1, 1):
                                    hh = h0 + (dirn if dirn > 0 else 0)
                                    while True:
                                        q = E["ore"].get(hh)
                                        if q is None or E["s"][q, idx].mean() >= K6 or abs(hh - h0) > 72:
                                            break
                                        n_ += 1; hh += dirn
                                dur = n_
                            meas[truth] = (hit_q, hit_f, num, den, side, dur)
                        if not meas and t == 0:
                            continue
                        week = int(T // 168)
                        cases[("q", m, int(T), boxes[b][0], lc, t, cat_q)].append((week, meas))
                        if m == MAIN[FAM[m]]:
                            cases[("f", m, int(T), boxes[b][0], lc, t, cat_f)].append((week, meas))
                        nco[(m, t)] += 1
    return M, cases, asc, boxes, areas_sel


def summarize(cases, kind, truth, which):
    """Per (modello, categoria, filtro): p sui casi, a, n casi, settimane. which: 'q' usa hit_q, 'f' usa hit_f."""
    agg = collections.defaultdict(list)       # chiave -> [(settimana, p_caso, num, den)]
    for (k, m, T, area, lc, t, cat), mem in cases.items():
        if k != kind:
            continue
        hs = []; num = den = 0.0
        for week, meas in mem:
            if truth not in meas:
                continue
            hq, hf, nu, de, side, dur = meas[truth]
            h = hq if which == "q" else hf
            if h is None:
                continue
            hs.append(h); num += nu; den += de
        if hs:
            agg[(m, cat, lc, t)].append((mem[0][0], float(np.mean(hs)), num, den))
    return agg


def pick(agg, m, cat, leads=None, types=None):
    rows = []
    for (mm, c, lc, t), L in agg.items():
        if mm == m and c == cat and (leads is None or lc in leads) and (types is None or t in types):
            rows += L
    return rows


def boot(rows, rows_ctrl=None, B=2000):
    """p media sui casi, intervallo a blocchi di settimana; con il controllo, la differenza."""
    if not rows:
        return None
    wk = collections.defaultdict(list)
    for r in rows:
        wk[r[0]].append(r)
    wkc = collections.defaultdict(list)
    for r in rows_ctrl or []:
        wkc[r[0]].append(r)
    weeks = sorted(set(wk) | set(wkc))
    p = np.mean([r[1] for r in rows]); a = sum(r[2] for r in rows) / max(sum(r[3] for r in rows), 1e-9)
    pc = np.mean([r[1] for r in rows_ctrl]) if rows_ctrl else None
    bs = []; bd = []
    for _ in range(B):
        ws = [weeks[j] for j in RNG.integers(0, len(weeks), len(weeks))]
        x = [r[1] for w in ws for r in wk.get(w, [])]
        if not x:
            continue
        bs.append(np.mean(x))
        if rows_ctrl:
            y = [r[1] for w in ws for r in wkc.get(w, [])]
            if y:
                bd.append(np.mean(x) - np.mean(y))
    out = dict(n=len(rows), weeks=len(wk), p=p, lo=np.percentile(bs, 2.5), hi=np.percentile(bs, 97.5), a=a)
    if rows_ctrl:
        out.update(pc=pc, nc=len(rows_ctrl), d=p - pc, dlo=np.percentile(bd, 2.5) if bd else np.nan, dhi=np.percentile(bd, 97.5) if bd else np.nan)
    return out


def pct(x):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.0f}"


def main():
    folder = sys.argv[1]; seal = "--sigillo" in sys.argv
    sel = set(sys.argv[sys.argv.index("--aree") + 1].split(",")) if "--aree" in sys.argv else None
    M, cases, asc, boxes, areas_sel = run(folder, sel, seal)
    print(f"# Novità di uno: {folder}, aree {', '.join(sorted(areas_sel))}\n")
    print(f"Modelli: {', '.join(f'{m} ({len(M[m][chr(114) + chr(117) + chr(110) + chr(115)])} corse)' for m in M)}. "
          f"Finestre ASCAT con almeno 8 celle nelle aree: {sum(1 for (V, b) in asc if boxes[b][0] in areas_sel)}.\n")
    # conteggi
    cnt = collections.Counter((k, m, cat) for (k, m, T, a, lc, t, cat) in cases)
    print("| analisi | modello | " + " | ".join(["novità di una famiglia / di uno", "di famiglia", "condivise", "casi di controllo"]) + " |")
    print("|---|---|---|---|---|---|")
    for m in M:
        if m == MAIN[FAM[m]]:
            print(f"| per famiglie | {m} | {cnt[('f', m, 'di una famiglia')]} | — | {cnt[('f', m, 'condivisa')]} | {cnt[('f', m, 'controllo')]} |")
    for m in M:
        print(f"| a quattro modelli | {m} | {cnt[('q', m, 'uno')]} | {cnt[('q', m, 'famiglia')]} | {cnt[('q', m, 'condivisa')]} | {cnt[('q', m, 'controllo')]} |")
    if seal:
        print("\n(sigillo)"); return
    L1248 = {"12-24", "24-48"}
    for truth in ("ascat", "era5"):
        print(f"\n## Vero: {truth.upper()}{' (tetto per ECMWF; per AIFS solo da mostrare)' if truth == 'era5' else ''}\n")
        for kind, which, cats, lab in (("f", "f", ["di una famiglia", "condivisa"], "per famiglie (contro il voto dell'altra famiglia)"),
                                        ("q", "q", ["uno", "famiglia", "condivisa"], "a quattro modelli (contro il consenso, un voto per famiglia)")):
            agg = summarize(cases, kind, truth, which)
            print(f"**{lab}**, anticipo 12-48 ore, tutti i tipi\n")
            print("| modello | categoria | casi | settimane | p con novità [95 %] | p di controllo | differenza [95 %] | a |")
            print("|---|---|---|---|---|---|---|---|")
            for m in M:
                if kind == "f" and m != MAIN[FAM[m]]:
                    continue
                ctrl = pick(agg, m, "controllo", L1248)
                for cat in cats:
                    st = boot(pick(agg, m, cat, L1248), ctrl)
                    if not st:
                        continue
                    flag = "" if st["n"] >= 100 else " (non si sa: meno di 100 casi)"
                    print(f"| {m} | {cat} | {st['n']}{flag} | {st['weeks']} | {pct(st['p'])} % [{pct(st['lo'])}; {pct(st['hi'])}] | "
                          f"{pct(st.get('pc'))} % | {100 * st.get('d', np.nan):+.0f} [{100 * st.get('dlo', np.nan):+.0f}; {100 * st.get('dhi', np.nan):+.0f}] | {st['a']:.2f} |")
            print()
        # buchi di vento (per famiglie, tutte le corse, tutti gli anticipi oltre 12 ore)
        print("**Buchi di vento, per famiglie, novità di una famiglia, anticipo 12-96 ore**\n")
        print("| modello | tipo | casi | il vero sta dalla parte della nuova | durata mediana del buco nel vero (ore, ERA5) |")
        print("|---|---|---|---|---|")
        for m in ("ifs", "gfs"):
            for t in (1, 2):
                sides = []; durs = []
                for (k, mm, T, a, lc, tt, cat), mem in cases.items():
                    if k != "f" or mm != m or tt != t or cat != "di una famiglia" or lc == "3-12":
                        continue
                    s = [meas[truth][4] for w, meas in mem if truth in meas and meas[truth][4] is not None]
                    if s:
                        sides.append(np.mean(s))
                    if truth == "era5":
                        d = [meas["era5"][5] for w, meas in mem if "era5" in meas and meas["era5"][5] is not None]
                        if d:
                            durs.append(np.median(d))
                if sides:
                    print(f"| {m} | {TYPES[t]} | {len(sides)}{'' if len(sides) >= 100 else ' (non si sa)'} | {100 * np.mean(sides):.0f} % | "
                          f"{np.median(durs) if durs else '—'} |")
        print()


if __name__ == "__main__":
    main()
