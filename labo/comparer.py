"""Avant une mise à jour : l'appli en ligne (branche main) et cette version rejouent les mêmes instants, sur les mêmes vrais prix, chacune avec son propre
journal. Trois passages à chaque instant : l'appli en ligne ; cette version sans ses deux nouvelles règles, où tout doit être identique, ordre par ordre,
chiffre par chiffre ; cette version telle quelle, où la première différence sur un marché doit être un ordre refusé : contre la tendance longue ou, pour un
rebond, parce que la peur ne monte pas assez.
    python comparer.py <dépôt en ligne> <dossier> <premier jour> <dernier jour> [large]      (heures : voir HEURES, en UTC)
« large » : examen élargi de la même façon partout, pour comparer sur beaucoup d'ordres et pas seulement sur les rares qui passent."""
import collections
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from gel import geler, horloge

ICI, MAIN, T = Path(__file__).resolve().parent, Path(sys.argv[1]), Path(sys.argv[2])
VERSIONS = {"en_ligne": (MAIN, ()), "sans_regle": (ICI.parent, ("sans_tendance", "sans_peur")), "nouvelle": (ICI.parent, ())}
# des clôtures de bougies 15 min, 1 h et 4 h, bourses européennes et américaines ouvertes ou non ; le soir, les deux analyses qui décident des rebonds
# (heure d'hiver de New York) ; le week-end, seules les cryptos bougent
HEURES = {True: ("08:02:00", "14:47:00", "16:02:00", "21:07:00", "21:09:00"), False: ("12:02:00",)}
JOURS = [dt.date.fromisoformat(sys.argv[3]) + dt.timedelta(days=k) for k in range((dt.date.fromisoformat(sys.argv[4]) - dt.date.fromisoformat(sys.argv[3])).days + 1)]
INSTANTS = [f"{j} {h}" for j in JOURS for h in HEURES[j.weekday() < 5]]
IGNORES = {"calcule_le", "genere_le"}                                   # les heures de calcul
AJOUTS = set()                                                          # ce que la nouvelle version publie en plus : montré à la fin, ce n'est pas un écart
SENS = {"ACHAT": 1, "VENTE": -1}
TEXTE = (" si la peur (VIX) monte fort ; vente", " vente")             # la règle des rebonds, dite avec sa confirmation : seul texte changé exprès


def propre(x):
    if isinstance(x, dict):
        return {k: propre(v) for k, v in x.items() if k not in IGNORES}
    return [propre(v) for v in x] if isinstance(x, list) else x.replace(*TEXTE) if isinstance(x, str) else x


def ecarts(a, b, ou=""):
    """Tous les endroits où deux résultats diffèrent."""
    if isinstance(a, dict) and isinstance(b, dict):
        if not ou.startswith(("états", "journal")):                     # une ligne en plus au journal, elle, est toujours un écart
            AJOUTS.update(k for k in b if k not in a)
            b = {k: v for k, v in b.items() if k in a}
        return [e for k in {**a, **b} for e in (ecarts(a[k], b[k], f"{ou}.{k}") if k in a and k in b else [f"{ou}.{k} : absent d'un côté"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [e for i, (x, y) in enumerate(zip(a, b)) for e in ecarts(x, y, f"{ou}[{i}]")]
    return [] if a == b else [f"{ou} : {str(a)[:80]} / {str(b)[:80]}"]


def lire(d, n):
    return json.loads((T / d / f"{n}.json").read_text())


def tendance(t, tf, instant):
    """La tendance longue, recalculée à part sur les prix gelés : la dernière bougie finie à cet instant, face à la moyenne des 200 dernières."""
    fin, minutes = pd.Timestamp(instant), 15 if tf == "15m" else 60
    c = G["15m" if tf == "15m" else "60m"][t]["Close"]
    if tf == "15m" and t in G["crypto"] and (G["crypto"][t].index <= fin).sum() >= 5000:      # la même série que le robot
        c = G["crypto"][t]["Close"]
    c = c[c.index + pd.Timedelta(minutes=minutes) <= fin]
    if tf == "4h":
        c = c.groupby(c.index.floor("4h")).last()
        c = c[c.index + pd.Timedelta(hours=4) <= fin]
    c = c.iloc[-200:]
    return int(c.iloc[-1] > c.mean()) - int(c.iloc[-1] < c.mean())


def peur(instant):
    """Le VIX, refait à part sur les prix gelés : le dernier connu ce jour-là, face à la moyenne des 10 dernières séances (celle-ci comprise)."""
    jour, quinze = G["jour"]["^VIX"]["Close"], G["15m"]["^VIX"]["Close"].loc[:pd.Timestamp(instant)]
    c = pd.concat([jour[jour.index < quinze.index[-1].normalize()], quinze.iloc[-1:]]).iloc[-10:]
    return c.iloc[-1] / c.mean() - 1


def ordres(d, instant):
    """Les ordres donnés à cet instant : (marché, échelle, sens)."""
    ici = f"{instant[:10]}T{instant[11:16]}+00:00"
    return {(j["ticker"], j["tf"], j["vers"]) for j in lire(d, "journal") if j["date"] == ici and j["vers"] in SENS}


def bilan(l):
    r = [j["r"] for j in l if j.get("r") is not None]
    return f"{len(l)} ordres, {len(r)} finis, {sum(x > 0 for x in r)} gagnés, {sum(r):+.1f} R"


t0 = time.time()
G = geler(T / "gel.pkl")
print(f"prix gelés en {time.time() - t0:.0f} s")
total, donnes, relues, refuses, suites, touches, avant = 0, {}, 0, [], 0, set(), None
for d in VERSIONS:
    shutil.rmtree(T / d, ignore_errors=True)
for instant in INSTANTS:
    t0 = time.time()
    p = [subprocess.Popen([*horloge(pd.Timestamp(instant)), sys.executable, str(ICI / "rejouer.py"), str(depot), str(T / "gel.pkl"), str(T / f"memoire_{d}"), str(T / d), *sys.argv[5:], *options],
                          stdout=open(T / f"{d}.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "TZ": "UTC"})
         for d, (depot, options) in VERSIONS.items()]
    codes = [x.wait() for x in p]
    if any(codes):
        print("ÉCHEC", codes, *[(T / f"{d}.log").read_text()[-1500:] for d in VERSIONS])
        sys.exit(1)
    # 1. sans la règle : la même chose que l'appli en ligne
    a, b, ja = lire("en_ligne", "signaux"), lire("sans_regle", "signaux"), lire("en_ligne", "journal")
    e = ecarts(a["etats"], b["etats"], "états") + ecarts(propre(ja), propre(lire("sans_regle", "journal")), "journal") + ecarts(propre(lire("en_ligne", "rapport")), propre(lire("sans_regle", "rapport")), "rapport")
    e += ecarts(sorted(x["ticker"] for x in a["actifs"]), sorted(x["ticker"] for x in b["actifs"]), "marchés")
    for x, y in zip(a["actifs"], b["actifs"]):
        nom = "graphes/" + "".join(c if c.isalnum() and c.isascii() or c == "-" else "_" for c in x["ticker"])
        e += ecarts(propre(x), propre(y), x["ticker"]) + ecarts(lire("en_ligne", nom), lire("sans_regle", nom), x["ticker"] + " graphiques")
    # 2. la tendance publiée est la bonne, sur chaque marché et chaque échelle
    c = lire("nouvelle", "signaux")
    for x in c["actifs"]:
        for tf in ("15m", "1h", "4h"):
            if tf in x["echelles"]:
                relues += 1
                if x["echelles"][tf]["tendance"] != tendance(x["ticker"], tf, instant):
                    e.append(f"tendance de {x['ticker']} {tf} : {x['echelles'][tf]['tendance']} publié")
    # 3. avec la règle : aucun ordre contre la tendance, et rien d'autre ne change
    sans, avec = ordres("sans_regle", instant), ordres("nouvelle", instant)
    e += [f"ordre donné contre la tendance : {o}" for o in avec if o[1] != "rebond" and tendance(o[0], o[1], instant) != SENS[o[2]]]
    e += [f"rebond donné sans la peur ({peur(instant):+.1%}) : {o}" for o in avec if o[1] == "rebond" and peur(instant) <= .15]
    for o in sorted(sans ^ avec):
        # un ordre part quand il est vu à deux analyses de suite : contre la tendance à l'une des deux, il est refusé ou retardé
        if o in sans and (peur(instant) <= .15 if o[1] == "rebond" else any(tendance(o[0], o[1], i) != SENS[o[2]] for i in (instant, avant) if i)):
            refuses.append((*o, instant))
            touches.add(o[0])
        elif o[0] in touches:                                           # la suite d'un refus : ce marché est libre plus tôt, ou plus tard
            suites += 1
        else:
            e.append(f"ordre différent sans raison : {o}, donné {'sans' if o in sans else 'avec'} la règle")
    avant, total = instant, total + len(e)
    donnes.update({(j["ticker"], j["tf"], j["date"]): j.get("resultat") for j in ja if j["vers"] in SENS})
    print(f"{instant} : {time.time() - t0:.0f} s, {len(e)} écart(s) ; ordres {sorted(sans)}, avec les deux règles {sorted(avec)}")
    for x in e[:12]:
        print("     ÉCART", x)
print(f"===== {len(INSTANTS)} instants, {len(donnes)} ordres donnés {dict(collections.Counter(donnes.values()))} : {total} écart(s) ; {relues} tendances relues")
print(f"===== refusés ou retardés : {sum(x[1] != 'rebond' for x in refuses)} contre la tendance, {sum(x[1] == 'rebond' for x in refuses)} rebonds sans la peur ; ordres changés ensuite sur ces marchés : {suites}")
for x in refuses:
    j = next(j for j in lire("sans_regle", "journal") if (j["ticker"], j["tf"], j["vers"], j["date"][:16]) == (*x[:3], f"{x[3][:10]}T{x[3][11:16]}"))
    print("     refusé", *x, ":", j.get("resultat"), j.get("r") if j.get("r") is None else round(j["r"], 2))
for d in ("sans_regle", "nouvelle"):
    print(f"===== {'avec' if d == 'nouvelle' else 'sans'} les deux règles : {bilan([j for j in lire(d, 'journal') if j['vers'] in SENS])}")
print("===== en plus dans la nouvelle version :", sorted(AJOUTS) or "rien")
sys.exit(1 if total else 0)
