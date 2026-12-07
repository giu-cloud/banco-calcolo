#!/usr/bin/env python3
"""Coordinatore del banco (F43, 7/12/2026). Dopo un giro del flusso f36: raccoglie i risultati di tutti i giri (rami
f36/<giro>/<pezzo>), calcola le tabelle (tools/analisi_f36.py), legge la regola scritta prima (F35, B13, F42) e scrive una
riga nel diario. Lancia solo l'estensione ai semi 5-8, l'unico passo del banco che la regola fa partire da sola, e solo se
A_SECCO non è "no". Numeri sì, verdetti no: la lettura resta alle chat.

La regola (banco_di_prova/rotta_ideale_contro_modello_solo_piano.md):
- miglior modello singolo = quello tra "solo ECMWF" e "solo GFS" con la coda più corta nel vero M (lettura del banco, B15);
- coda della rotta ideale più corta di almeno 0,3 con l'intervallo che comprende lo zero, e semi 5-8 non ancora fatti:
  l'estensione, una volta;
- una barca sola ("solo ECMWF", "solo GFS", "ieri") con la coda più corta della rotta ideale di almeno 0,3 e l'intervallo
  sotto zero: FERMO, riga rossa, la legge una chat e Giano;
- differenza sotto 0,3 in un senso o nell'altro: pari, niente da lanciare;
- il resto (in mezzo): niente da lanciare, la legge una chat.
Tetti (F43): al massimo 150 ore di macchina in un giorno nel deposito, contate dalle corse delle ultime 24 ore; il flusso f36
usa al massimo 10 posti; due guasti di fila: fermo.
"""
import datetime as dt, glob, json, os, re, subprocess, sys, tarfile, urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "giu-cloud/banco-calcolo")
TOKEN = os.environ.get("GH_TOKEN", "")
A_SECCO = os.environ.get("A_SECCO", "sì") != "no"
GIRO = os.environ.get("GIRO", "")
RUN_ID = os.environ.get("RUN_ID", ""); RUN_CONCL = os.environ.get("RUN_CONCL", "success")
DIARIO = "diario/coordinatore.md"
now = dt.datetime.now(dt.timezone.utc)


def api(path):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def ore_macchina_24h():
    """Ore di macchina delle corse del deposito nelle ultime 24 ore (somma delle durate dei lavori)."""
    tot = 0.0; since = now - dt.timedelta(hours=24)
    runs = api(f"actions/runs?per_page=50&created=>{since:%Y-%m-%dT%H:%M:%SZ}").get("workflow_runs", [])
    for r in runs:
        page = 1
        while True:
            js = api(f"actions/runs/{r['id']}/jobs?per_page=100&page={page}").get("jobs", [])
            for j in js:
                if j.get("started_at") and j.get("completed_at"):
                    a = dt.datetime.fromisoformat(j["started_at"].replace("Z", "+00:00")); b = dt.datetime.fromisoformat(j["completed_at"].replace("Z", "+00:00"))
                    tot += max(0.0, (b - a).total_seconds()) / 3600
                elif j.get("started_at"):
                    a = dt.datetime.fromisoformat(j["started_at"].replace("Z", "+00:00")); tot += (now - a).total_seconds() / 3600
            if len(js) < 100:
                break
            page += 1
    return tot


def raccogli():
    subprocess.run(["git", "fetch", "-q", "origin", "refs/heads/f36/*:refs/remotes/origin/f36/*"], check=False)
    refs = subprocess.run(["git", "branch", "-r", "--list", "origin/f36/*"], capture_output=True, text=True).stdout.split()
    giri = set()
    for ref in refs:
        m = re.match(r"origin/f36/(\d+)/(\d+)$", ref)
        if not m:
            continue
        g, k = m.groups(); giri.add(int(g))
        d = f"ris/g{g}/p{k}"; os.makedirs(d, exist_ok=True)
        blob = subprocess.run(["git", "show", f"{ref}:pezzo_{k}.tar.gz"], capture_output=True).stdout
        if blob:
            open("/tmp/p.tgz", "wb").write(blob)
            with tarfile.open("/tmp/p.tgz") as t:
                t.extractall(d, filter="data")
    return sorted(giri)


def numero(x):
    return float(x.replace(",", ".").replace("−", "-"))


def leggi(md):
    """Dalle tabelle: per il vero M, per ogni barca, (coda meno rotta ideale, basso, alto)."""
    out = {}; sez = None
    for l in md.splitlines():
        if l.startswith("## vero"):
            sez = "M" if "vero M" in l else "A"
        m = re.match(r"\s*- (.+?) meno rotta ideale: coda ([+\-−]?[\d,]+) \[([+\-−]?[\d,]+); ([+\-−]?[\d,]+)\]", l)
        if m and sez == "M":
            out.setdefault(m.group(1), (numero(m.group(2)), numero(m.group(3)), numero(m.group(4))))
    return out


def semi_58():
    return any(re.search(r"_s5-6-7-8_", os.path.basename(f)) for f in glob.glob("ris/**/*_guida.csv", recursive=True))


def it(x):
    return f"{x:+.2f}".replace(".", ",")


def decidi(d, fatti58):
    """Dalla tabella del vero M alla riga della regola: (righe, lancio, rossa)."""
    righe = []; lancio = "nessuno"; rossa = False
    sing = {b: v for b, v in d.items() if b in ("solo ECMWF", "solo GFS")}
    if len(sing) < 2:
        return ["nel vero M mancano i confronti con i modelli soli: niente da leggere"], lancio, rossa
    best = min(sing, key=lambda b: sing[b][0])
    dd, lo, hi = sing[best]
    righe.append(f"vero M, coda: miglior modello singolo \"{best}\", differenza dalla rotta ideale {it(dd)} [{it(lo)}; {it(hi)}] ore su 50")
    fermo = [b for b, (x, a, z) in d.items() if b in ("solo ECMWF", "solo GFS", "ieri, GEFS compreso", "ieri, solo tra ECMWF e GFS") and x <= -0.3 and z < 0]
    if fermo:
        righe.append("RIGA ROSSA: " + ", ".join(fermo) + " con la coda più corta della rotta ideale di almeno 0,3 e l'intervallo sotto zero: \"un modello solo fa meglio\", FERMO, la legge una chat e Giano"); rossa = True
    elif abs(dd) < 0.3:
        righe.append("riga della regola: pari (sotto 0,3), niente da lanciare")
    elif dd >= 0.3 and lo <= 0 and not fatti58:
        righe.append("riga della regola: coda più corta di almeno 0,3 con l'intervallo che comprende lo zero, semi 5-8 non ancora fatti: l'estensione")
        lancio = "estensione ai semi 5-8 (compiti/f36_estensione_M.txt)"
    elif dd >= 0.3 and lo > 0:
        righe.append("riga della regola: coda più corta di almeno 0,3 con l'intervallo sopra zero; la media la legge una chat, niente da lanciare")
    else:
        righe.append("riga della regola: in mezzo, niente da lanciare, la legge una chat")
    return righe, lancio, rossa


def main():
    os.makedirs("diario", exist_ok=True); os.makedirs("tabelle", exist_ok=True)
    if not os.path.exists(DIARIO):
        open(DIARIO, "w").write("# Diario del Coordinatore del banco (F43)\n\nUna riga per ogni giro finito del flusso f36. Per fermarlo: scheda Actions, \"Coordinatore\", tre puntini, \"Disable workflow\".\n\n")
    giri = raccogli()
    g = GIRO or (str(max(giri)) if giri else "?")
    tab = f"tabelle/f36_dopo_giro_{g}.md"
    r = subprocess.run([sys.executable, "tools/analisi_f36.py"] + [f"ris/g{x}" for x in giri], capture_output=True, text=True)
    open(tab, "w").write(r.stdout + ("\n\nErrori:\n" + r.stderr[-2000:] if r.returncode else ""))
    d = leggi(r.stdout)
    righe = []; lancio = "nessuno"; rossa = False
    if RUN_CONCL != "success":
        prec = [x for x in api("actions/workflows/f36.yml/runs?per_page=3").get("workflow_runs", []) if str(x["id"]) != RUN_ID][:1]
        due = prec and prec[0].get("conclusion") not in ("success", None)
        righe.append(f"il giro è finito con \"{RUN_CONCL}\"" + ("; anche il giro prima: due guasti di fila, FERMO" if due else ""))
        rossa = bool(due)
    r2, lancio, rossa2 = decidi(d, semi_58())
    righe += r2; rossa = rossa or rossa2
    ore = None
    if lancio != "nessuno" and not rossa:
        try:
            ore = ore_macchina_24h()
        except Exception as e:
            righe.append(f"ore di macchina non lette ({e.__class__.__name__}): non lancio"); lancio = "nessuno"
        if ore is not None and ore + 25 > 150:
            righe.append(f"ore di macchina nelle ultime 24 ore {ore:.0f} (+25 per l'estensione) oltre 150: aspetto"); lancio = "nessuno"
    fatto = "nessuno"
    if lancio != "nessuno" and not rossa:
        if A_SECCO:
            fatto = f"a secco: avrei lanciato {lancio}"
        else:
            open("compiti/da_fare_f36.txt", "w").write(f"# Coordinatore ({now:%d/%m %H:%M} UTC): estensione ai semi 5-8 secondo la regola, dopo il giro {g}.\ncompiti/f36_estensione_M.txt\n")
            open("/tmp/lancia", "w").write("f36\n")   # il passo dopo del flusso lo fa partire (una spinta con il token del flusso non basta)
            fatto = f"lanciato: {lancio}"
    riga = f"- {now:%Y-%m-%d %H:%M} UTC · finito f36 giro {g} (corsa {RUN_ID or '-'}, {RUN_CONCL}) · tabelle in `{tab}` · " + " · ".join(righe) + f" · lancio: {fatto}" + (f" · ore di macchina 24 h: {ore:.0f}" if ore is not None else "") + "\n"
    open(DIARIO, "a").write(riga)
    print(riga)


if __name__ == "__main__":
    main()
