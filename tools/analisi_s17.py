"""S17 (7/12/2026): giri corti di B12 e della guardia sul nucleo 2719e5e.
B12: campione sul nucleo nuovo (A0n) contro il campione di F36 (A0v, nucleo 0bc0913). Guardia: A0r9b (A0g) contro A0n.
Misura: per partenza la media sui semi di (ore della vecchia − ore della nuova) × 50 / ore dell'oracolo: positivo = la nuova
arriva prima. Media sfrondata (10 % per parte) sulle partenze, intervallo 95 % con il ricampionamento per regata (2000).
"Se non perde": media sfrondata non sotto −0,10 e intervallo non tutto sotto zero, nel vero A e nel vero M.
Uso: python3 s17.py <cartella F36> <cartelle conferma...>"""
import collections, glob, math, os, re, sys, csv
import numpy as np
RNG = np.random.default_rng(20261207)
pat = re.compile(r'(.+?)_([a-z0-9:]+)_([a-z]+)_([0-9.a-z]+)_s([0-9-]+)(_senza-[a-z-]+)?(_p-48)?_(.+)_guida\.csv$')
R = {}; Q = {}; O = collections.defaultdict(list)
def load(d, ren):
    for f in glob.glob(os.path.join(d, '**', '*_guida.csv'), recursive=True):
        m = pat.match(os.path.basename(f))
        if not m or m.group(6): continue
        sp = m.group(7) is not None
        for l in open(f):
            p = l.rstrip('\n').split(';')
            if len(p) < 6: continue
            key = (p[0], sp, p[1], int(p[4]))
            if p[2] == 'O' and p[5]: O[key].append(float(p[5])); continue
            b = ren.get(p[3])
            if b is None: continue
            if p[2] == 'R': R[(key, b)] = float(p[5]) if p[5] and p[6] == '1' else None
            elif p[2] == 'Q': Q[(key, b)] = int(p[6]) > 0
load(sys.argv[1], {'A0': 'A0v'})
for d in sys.argv[2:]: load(d, {'A0': 'A0n', 'A0r9b': 'A0g'})
LAB = {}
for f in ['/home/claude/prova_ind/f50/etichette.csv']:
    for r in csv.reader(open(f), delimiter=';'): LAB.setdefault((r[0], r[1] != '-'), r[5])
def valid(k, b): return R.get((k, b)) is not None and not Q.get((k, b), False)
def tmean(x):
    x = np.sort(np.asarray(x)); k = int(math.floor(0.1 * len(x)))
    return float(np.mean(x[k:len(x) - k])) if len(x) - 2 * k > 0 else float('nan')
def comp(old, new, truth, filt=None):
    per = collections.defaultdict(list); tot = 0; dr = 0; moved = 0
    for (k, b) in list(R):
        if b != new or k[2] != truth: continue
        if (k, old) not in R or k not in O: continue
        if filt and not filt(LAB.get((k[0], k[1]), '?')): continue
        tot += 1
        if not (valid(k, old) and valid(k, new)): dr += 1; continue
        o = float(np.median(O[k])); d = (R[(k, old)] - R[(k, new)]) * 50.0 / o
        if abs(R[(k, old)] - R[(k, new)]) > 1e-3: moved += 1
        per[(k[0], k[1])].append(d)
    deps = sorted(per)
    if not deps: return None
    x = np.array([np.mean(per[d]) for d in deps])
    races = sorted({d[0] for d in deps}); idx = {r: [i for i, d in enumerate(deps) if d[0] == r] for r in races}
    bs = [tmean(x[[i for j in RNG.integers(0, len(races), len(races)) for i in idx[races[j]]]]) for _ in range(2000)]
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return dict(n=len(deps), runs=sum(len(v) for v in per.values()), tot=tot, dr=dr, moved=moved, tm=tmean(x), lo=lo, hi=hi,
                mean=float(np.mean(x)), worst=float(np.min(x)), best=float(np.max(x)), wdep=deps[int(np.argmin(x))])
def fm(v): return f'{v:+.2f}'.replace('.', ',')
for name, old, new in (('B12: nucleo nuovo contro F36', 'A0v', 'A0n'), ('La guardia contro il campione sul nucleo nuovo', 'A0n', 'A0g')):
    print(f'## {name}')
    for truth, lab in (('era5', 'vero A, semi 1-4'), ('media:gfs', 'vero M, semi 3-4')):
        for fl, fn in ((None, 'tutte'), (lambda l: l in ('altura', 'misto'), 'altura e misto'), (lambda l: l == 'costa', 'costa')):
            r = comp(old, new, truth, fl)
            if not r: continue
            ok = '' if fl else ('  → NON PERDE' if (r['tm'] >= -0.10 and r['hi'] >= 0) else '  → PERDE')
            print(f"{lab:18s} {fn:15s} partenze {r['n']:2d} corse {r['runs']:3d} (tolte {r['dr']}, cambiate {r['moved']}): media sfrondata {fm(r['tm'])} [{fm(r['lo'])}; {fm(r['hi'])}], media {fm(r['mean'])}, peggiore {fm(r['worst'])} {r['wdep']}, migliore {fm(r['best'])}{ok}")
    print()
if os.environ.get('DETTAGLI'):
    for name, old, new in (('B12', 'A0v', 'A0n'), ('guardia', 'A0n', 'A0g')):
        for truth in ('era5', 'media:gfs'):
            per = collections.defaultdict(list)
            for (k, b) in list(R):
                if b != new or k[2] != truth or (k, old) not in R or k not in O: continue
                if not (valid(k, old) and valid(k, new)): continue
                d = (R[(k, old)] - R[(k, new)]) * 50.0 / float(np.median(O[k]))
                per[(k[0], k[1])].append((k[3], round(d, 2)))
            for dep, v in sorted(per.items()):
                if any(abs(x) > 0.005 for _, x in v): print(name, truth, dep, LAB.get(dep), v)
