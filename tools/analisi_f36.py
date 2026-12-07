"""F36 (7/12/2026): la rotta ideale contro un modello solo (Fable, B13 e F42).
Rimpianto = ore della barca meno ore della rotta migliore nel vento vero (oracolo, riga O, stessa partenza, vero e seme),
in ore su 50 ore di regata (rimpianto × 50 / ore dell'oracolo). Per ogni barca: media sfrondata (10 % per parte) e media
semplice sulle partenze-seme, la coda (media del 10 % delle partenze-seme peggiori), quante partenze-seme perdono più di
2 ore vere. Differenze di coda e di media con il bootstrap per regata (la vera e la spostata insieme), 2000 ricampionamenti.
Una partenza-seme entra in un confronto solo se tutte le barche del confronto sono arrivate e valide per lo spago (riga Q).
Uso: python3 analisi_f36.py <cartelle con i *_guida.csv ...>
"""
import collections, glob, math, os, re, sys
import numpy as np

RNG = np.random.default_rng(20261207)
pat = re.compile(r'(.+?)_([a-z0-9:]+)_([a-z]+)_([0-9.a-z]+)_s([0-9-]+)(_senza-[a-z-]+)?(_p-48)?_(.+)_guida\.csv$')
R = {}; Q = {}; O = collections.defaultdict(list)
for d in sys.argv[1:]:
    for f in glob.glob(os.path.join(d, '**', '*_guida.csv'), recursive=True):
        m = pat.match(os.path.basename(f))
        if not m:
            continue
        sp = m.group(7) is not None
        senza = m.group(6) or ''
        for l in open(f):
            p = l.rstrip('\n').split(';')
            if len(p) < 6:
                continue
            boat = p[3]
            if boat == 'A0' and senza == '_senza-gfs-gefs':
                boat = 'E'
            elif boat == 'A0' and senza == '_senza-ecmwf-gefs':
                boat = 'G'
            elif senza:
                continue
            key = (p[0], sp, p[1], int(p[4]))
            if p[2] == 'R':
                R[(key, boat)] = float(p[5]) if p[5] and p[6] == '1' else None
            elif p[2] == 'Q':
                Q[(key, boat)] = int(p[6]) > 0
            elif p[2] == 'O' and p[5]:
                O[key].append(float(p[5]))
orac = {k: float(np.median(v)) for k, v in O.items()}
spread = max((max(v) - min(v) for v in O.values()), default=0)
NAMES = {'A0': 'rotta ideale (campione, Neutro)', 'A0p': 'rotta ideale in Prudente', 'V': 'linea diretta', 'A0y': 'ieri, GEFS compreso',
         'E': 'solo ECMWF', 'G': 'solo GFS', 'A0nf': 'campione senza famiglie', 'A0y2': 'ieri, solo tra ECMWF e GFS'}


def valid(key, b):
    h = R.get((key, b))
    return h is not None and not Q.get((key, b), False)


def regrets(boats, truth):
    """Per le partenze-seme dove tutte le barche sono valide: {barca: {(code, sp, seed): (rimpianto su 50, rimpianto in ore)}}."""
    keys = sorted({k for (k, b) in R if k[2] == truth and b in boats})
    out = {b: {} for b in boats}; dropped = 0; tot = 0
    for k in keys:
        if not all((k, b) in R for b in boats) or k not in orac:
            continue
        tot += 1
        if not all(valid(k, b) for b in boats):
            dropped += 1
            continue
        o = orac[k]
        for b in boats:
            r = R[(k, b)] - o
            out[b][(k[0], k[1], k[3])] = (r * 50.0 / o, r)
    return out, tot, dropped


def tmean(x):
    x = np.sort(np.asarray(x)); k = int(math.floor(0.1 * len(x)))
    return float(np.mean(x[k:len(x) - k])) if len(x) - 2 * k > 0 else float('nan')


def tail(x):
    x = np.sort(np.asarray(x))[::-1]; k = max(1, int(round(0.1 * len(x))))
    return float(np.mean(x[:k]))


def stats(reg, b):
    v = list(reg[b].values())
    r50 = [a for a, _ in v]; rh = [h for _, h in v]
    return dict(n=len(v), tm=tmean(r50), mean=float(np.mean(r50)), tail=tail(r50), over2=sum(1 for h in rh if h > 2.0))


def boot(reg, a, b):
    """Differenze b − a (positivo: a meglio) di coda e media sfrondata, bootstrap per regata (codice)."""
    ks = sorted(reg[a]); races = sorted({k[0] for k in ks}); idx = {r: [i for i, k in enumerate(ks) if k[0] == r] for r in races}
    A = np.array([reg[a][k][0] for k in ks]); B = np.array([reg[b][k][0] for k in ks])
    dt = tail(B) - tail(A); dm = tmean(B) - tmean(A)
    bt, bm = [], []
    for _ in range(2000):
        pick = RNG.integers(0, len(races), len(races))
        ii = [i for j in pick for i in idx[races[j]]]
        bt.append(tail(B[ii]) - tail(A[ii])); bm.append(tmean(B[ii]) - tmean(A[ii]))
    return dt, np.percentile(bt, [2.5, 97.5]), dm, np.percentile(bm, [2.5, 97.5])


def f(x):
    return '—' if x is None or (isinstance(x, float) and math.isnan(x)) else f'{x:+.2f}'.replace('.', ',')


print('# F36: la rotta ideale contro un modello solo\n')
print(f'Oracoli: {len(orac)} partenze-seme-vero; scarto massimo tra i processi sulla stessa partenza-seme: {spread:.3f} ore.\n')
for truth, lab in (('era5', 'vero A (ERA5, semi 1-4)'), ('media:gfs', 'vero M (ERA5 + GFS, semi 3-4)')):
    print(f'## {lab}\n')
    for boats, title in ((['A0', 'E', 'G', 'A0y'], 'le 30 partenze con ECMWF e GFS'), (['A0', 'A0p'], 'tutte le partenze: Prudente'), (['A0', 'V'], 'tutte le partenze: linea diretta')):
        if not any((k, b) in R for (k, b) in R if b in boats[1:]):
            continue
        reg, tot, dr = regrets(boats, truth)
        if not reg[boats[0]]:
            continue
        print(f'### {title}\n\nPartenze-seme: {tot}, tolte {dr} (una barca non arriva o non passa lo spago); restano {len(reg[boats[0]])}.\n')
        print('| barca | partenze-seme | rimpianto, media sfrondata (ore su 50) | media | coda: 10 % peggiori | oltre 2 ore vere |')
        print('|---|---|---|---|---|---|')
        for b in boats:
            s = stats(reg, b)
            print(f"| {NAMES[b]} | {s['n']} | {f(s['tm'])} | {f(s['mean'])} | {f(s['tail'])} | {s['over2']} |")
        print()
        for b in boats[1:]:
            dt, ct, dm, cm = boot(reg, 'A0', b)
            print(f'- {NAMES[b]} meno rotta ideale: coda {f(dt)} [{f(ct[0])}; {f(ct[1])}], media sfrondata {f(dm)} [{f(cm[0])}; {f(cm[1])}]')
        print()
# F42: il campione senza famiglie, e "ieri" solo tra ECMWF e GFS (solo se ci sono le corse)


def dep_diff(reg, a, b):
    """Come il registro: per partenza la media sui semi di (rimpianto di a − rimpianto di b) in ore su 50, cioè quanto prima
    arriva b; media sfrondata sulle partenze, bootstrap per regata."""
    per = collections.defaultdict(list)
    for k in reg[a]:
        per[(k[0], k[1])].append(reg[a][k][0] - reg[b][k][0])
    deps = sorted(per); x = np.array([np.mean(per[d]) for d in deps])
    races = sorted({d[0] for d in deps}); idx = {r: [i for i, d in enumerate(deps) if d[0] == r] for r in races}
    bs = []
    for _ in range(2000):
        pick = RNG.integers(0, len(races), len(races))
        bs.append(tmean(x[[i for j in pick for i in idx[races[j]]]]))
    return len(deps), tmean(x), np.percentile(bs, [2.5, 97.5]), float(np.median(x)), float(np.mean(x > 1 / 12.0)), float(np.mean(x < -1 / 12.0))


if any(b == 'A0nf' for (_, b) in R) or any(b == 'A0y2' for (_, b) in R):
    print('## F42: il giro piccolo\n')
    for truth, lab in (('era5', 'vero A (ERA5, semi 1-4)'), ('media:gfs', 'vero M (ERA5 + GFS, semi 3-4)')):
        reg, tot, dr = regrets(['A0', 'A0nf'], truth)
        if reg['A0']:
            n, tm, ci, med, win, lose = dep_diff(reg, 'A0', 'A0nf')
            s0, s1 = stats(reg, 'A0'), stats(reg, 'A0nf')
            print(f'- **{lab}, campione senza famiglie meno campione** (positivo: senza famiglie arriva prima): {f(tm)} ore su 50 [{f(ci[0])}; {f(ci[1])}], '
                  f'mediana {f(med)}, {n} partenze ({tot} partenze-seme, tolte {dr}); senza famiglie davanti di oltre 5 minuti nel {100 * win:.0f} %, dietro nel {100 * lose:.0f} %. '
                  f'Coda: campione {f(s0["tail"])}, senza famiglie {f(s1["tail"])}.')
        reg, tot, dr = regrets(['A0', 'E', 'G', 'A0y', 'A0y2'], truth)
        if reg['A0']:
            print(f'\n  **{lab}, le cinque barche** ({len(reg["A0"])} partenze-seme, tolte {dr}):\n')
            print('  | barca | rimpianto, media sfrondata | coda | oltre 2 ore |')
            print('  |---|---|---|---|')
            for b in ['A0', 'E', 'G', 'A0y', 'A0y2']:
                st = stats(reg, b)
                print(f"  | {NAMES[b]} | {f(st['tm'])} | {f(st['tail'])} | {st['over2']} |")
            print()
            for b in ['E', 'G', 'A0y', 'A0y2']:
                dt_, ct, dm, cm = boot(reg, 'A0', b)
                print(f'  - {NAMES[b]} meno rotta ideale: coda {f(dt_)} [{f(ct[0])}; {f(ct[1])}], media sfrondata {f(dm)} [{f(cm[0])}; {f(cm[1])}]')
            print()
    print()
# le barche che non arrivano
miss = collections.Counter((k[0] + ('_p-48' if k[1] else ''), k[2], b) for (k, b), h in R.items() if h is None)
print('## Corse che non arrivano\n')
for (dep, t, b), n in sorted(miss.items()):
    print(f'- {dep}, {t}, {NAMES.get(b, b)}: {n}')
nq = collections.Counter((k[0] + ('_p-48' if k[1] else ''), b) for (k, b), v in Q.items() if v)
print('\n## Nulle per lo spago\n')
for (dep, b), n in sorted(nq.items()):
    print(f'- {dep}, {NAMES.get(b, b)}: {n}')
