"""Divide i compiti delle liste in N pezzi, uno per lavoro: tutti i compiti di una partenza (regata e spostamento) nello
stesso pezzo, così la rotta ideale della partenza si calcola una volta sola; i pezzi bilanciati sul costo stimato
(ore della regata × barche × semi, più il ricalcolo della rotta ideale per S1-S3), i più cari per primi.
Uso: python3 tools/pezzi.py <file con l'elenco delle liste> <N> <k>   -> stampa le righe del pezzo k (da 0)
"""
import collections, os, sys

lists = [l.strip() for l in open(sys.argv[1]) if l.strip() and not l.startswith('#')]
N, K = int(sys.argv[2]), int(sys.argv[3])


def hours(code):
    f = f'cache/partenza_{code}.txt'
    if not os.path.exists(f):
        return 50.0
    pts = [l.split(';') for l in open(f) if l.startswith('I;')]
    return max(5.0, (int(pts[-1][4]) - int(pts[0][4])) / 3.6e6)


groups = collections.defaultdict(list)
for lf in lists:
    for l in open(lf):
        l = l.strip()
        if not l or l.startswith('#'):
            continue
        p = l.split()
        sp = p[8] if len(p) > 8 else '-'
        groups[(p[1], sp)].append((l, p))
cost = {}
for g, rows in groups.items():
    h = hours(g[0])
    c = 0.0
    for l, p in rows:
        c += h * len(p[3].split(',')) * len(p[6].split(','))
        if any(b in p[3] for b in ('A0r1', 'A0r2', 'A0r3')):
            c += 2 * h
    cost[g] = c
load = [0.0] * N; part = [[] for _ in range(N)]
for g in sorted(groups, key=lambda x: -cost[x]):
    i = min(range(N), key=lambda j: load[j])
    load[i] += cost[g]; part[i].append(g)
print('# notte regata vero barche disturbi durata semi [togli] [sposta]')
for g in part[K]:
    for l, _ in groups[g]:
        print(l)
sys.stderr.write(f'pezzo {K}: {len(part[K])} partenze, costo {load[K]:.0f} (massimo {max(load):.0f}, minimo {min(load):.0f})\n')
