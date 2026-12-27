"""Les ordres « rebond » sur de vrais prix : l'examen du robot, puis les deux derniers mois rejoués soir par soir avec le vrai générateur (horloge
simulée, prix gelés, deux analyses après chaque clôture de Wall Street, une troisième à 9 h le matin d'une vente à faire), comparés à la même règle
rejouée d'un coup sur l'historique.
N'affiche que des résultats, jamais les prix.
    python rebonds.py <dossier> [nombre de soirs, les derniers]"""
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from gel import ICI, geler, horloge

T = Path(sys.argv[1])
T.mkdir(parents=True, exist_ok=True)
t0 = time.time()
G = geler(T / "gel.pkl")
print(f"prix gelés en {time.time() - t0:.0f} s")
from trading import calendrier, config, donnees, rebond   # noqa: E402

D = {t: donnees.combler(G["jour"][t], G["60m"].get(t, G["15m"][t])) for t in (*rebond.MARCHES, rebond.PEUR)}
D = {t: d[d.index < (dt.datetime.now() if rebond.fermeture(d.index[-1]) + rebond.MARGE < dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) else d.index[-1])] for t, d in D.items()}
VIX, SEUIL = D.pop(rebond.PEUR)["Close"], rebond.PEUR_MIN
for nom, rebond.PEUR_MIN in (("sans la confirmation", -1.0), ("examen", SEUIL)):                       # la vraie règle en dernier : elle sert à toute la suite
    v = rebond.examen(D, VIX)
    print(f"===== {nom} : {v.nb_trades} rebonds en {v.annees_testees:.1f} ans, {v.taux_reussite:.1%} gagnants, gain moyen {v.gain_moyen:+.3f} R, perte moyenne {v.perte_moyenne:+.3f} R, espérance {v.esperance:+.3f} R, "
          f"facteur de profit {v.profit_factor:.2f}, solidité {v.proba_esperance_pos:.2%}, récents {v.esperance_recente:+.3f} R (à {v.proba_recente:.1%}), stop {(v.trades < -.99).mean():.0%}, valide : {v.valide} {v.motifs}")
    par_an = {}
    for t, d in D.items():
        for j, r in rebond.rejouer(t, d, VIX):
            par_an.setdefault(j.year, []).append(r)
    print("par année (nombre, total en R) :", {a: (len(r), round(float(sum(r)), 1)) for a, r in sorted(par_an.items())})

L = []                                                                  # le capital, avec la vraie mise : 1 % à partager entre les rebonds du soir et ceux qui courent encore
for t, d in D.items():
    monte = (d["Close"].diff() > 0).to_numpy()
    for j, r in rebond.rejouer(t, d, VIX):
        i = d.index.get_loc(j)
        k = next((k for k in range(i + 1, min(i + rebond.SEANCES_MAX, len(d))) if monte[k]), min(i + rebond.SEANCES_MAX, len(d) - 1))
        L.append((j, t, r, d.index[k]))
for nom, marches in (("S&P 500 et Nasdaq 100", rebond.MARCHES[:2]), ("les quatre indices", rebond.MARCHES)):
    for mise in ("par soir", "avec ceux qui courent encore"):
        x, points = [o for o in L if o[1] in marches], []
        for j, t, r, fin in x:
            n = sum(o[0] == j or mise != "par soir" and o[0] < j < o[3] for o in x)
            points.append((fin, r / n))
        s = pd.Series([p[1] for p in points], [p[0] for p in points]).sort_index()
        c, an = s.cumsum(), s.groupby(s.index.year).sum()
        print(f"===== mise partagée {mise}, {nom} : {len(x) / v.annees_testees / 12:.2f} rebonds par mois, {np.mean([o[2] > 0 for o in x]):.1%} gagnants, {np.mean([o[2] for o in x]):+.3f} R, "
              f"{s.sum() / v.annees_testees:+.2f} % du capital par an, pire baisse {(c.cummax().clip(lower=0) - c).max():.1f} %, pire année {an.min():+.1f} %")

for t, d in D.items():                                                  # le plus haut et le plus bas publiés de chaque journée ont-ils vraiment été vus dans les bougies d'une heure ?
    h = G["60m"][t]
    h, atr = h.groupby(h.index.normalize()).agg({"High": "max", "Low": "min", "Close": "size"}), rebond.mesures(d, VIX)["atr"]
    j = d.index.intersection(h.index[h.Close >= 7])
    haut, bas = (d.High[j] - h.High[j]) / atr[j], (h.Low[j] - d.Low[j]) / atr[j]
    fin = d.assign(High=d["Close"], Low=d["Close"], Open=d["Close"])
    r, c = (np.array([x[1] for x in rebond.rejouer(t, x, VIX)]) for x in (d, fin))
    print(f"===== {t} : sur {len(j)} journées, plus haut publié au-dessus des bougies de {haut.mean():.2f} ATR en moyenne (de plus de 0,2 ATR : {(haut > .2).mean():.0%}), plus bas en dessous de {bas.mean():.2f} ({(bas > .2).mean():.0%}) ; "
          f"rebonds : {r.mean():+.3f} R (objectif {(r > .95).mean():.0%}, stop {(r < -.95).mean():.0%}), en ne regardant que les clôtures {c.mean():+.3f} R")

debut = max(G["15m"][t].index[0].normalize() for t in rebond.MARCHES) + dt.timedelta(days=11)       # il faut dix jours de bougies derrière soi
soirs = [j for j in D["^GSPC"].index if j >= debut and not calendrier.wall_street_fermee(j.date())]
if len(sys.argv) > 2:
    soirs = soirs[-int(sys.argv[2]):]
    debut = soirs[0]
def passer(instant):
    """Une analyse complète du robot à cet instant ; rend son journal."""
    x = subprocess.run([*horloge(instant), sys.executable, str(ICI / "rejouer.py"), str(ICI.parent), str(T / "gel.pkl"), str(T / "memoire"), str(T / "site")],
                       capture_output=True, text=True, env={**os.environ, "TZ": "UTC"})
    if x.returncode:
        sys.exit(f"ÉCHEC à {instant}\n{(x.stdout + x.stderr)[-1500:]}")
    return json.loads((T / "site" / "journal.json").read_text())


neuf_heures = lambda j: dt.datetime.fromisoformat(j["ferme_avant"]).astimezone(ZoneInfo("Europe/Paris")).replace(hour=9, minute=0).astimezone(dt.timezone.utc)
for soir in soirs:
    for minutes in (7, 9):
        journal = passer(rebond.fermeture(soir) + dt.timedelta(minutes=minutes))
    for matin in sorted({neuf_heures(j) for j in journal if j.get("ferme_avant") and not j.get("rappel")}):      # une vente à faire : le rappel du matin
        if matin < dt.datetime.now(dt.timezone.utc):
            journal = passer(matin)
print(f"{len(soirs)} soirs rejoués, du {soirs[0]:%d/%m} au {soirs[-1]:%d/%m}, en {time.time() - t0:.0f} s")
ordres = {(j["ticker"], j["date"][:10]): j for j in journal if j.get("tf") == "rebond" and j["vers"] == "ACHAT"}
config.cout, rebond.NUIT = (lambda t: 0.0), 0.0                         # le journal compte sans les frais
prevus = {(t, f"{j:%Y-%m-%d}"): r for t, d in D.items() for j, r in rebond.rejouer(t, d, VIX) if j >= debut}
for t, d in D.items():                                                  # les soirs où il y avait assez de baisse, mais pas assez de peur
    m = rebond.mesures(d, VIX).loc[debut:]
    print(f"  {t} : {int(m.signal.sum())} soirs avec une baisse suffisante ; refusés faute de peur :", [f"{j:%d/%m} ({p:+.0%})" for j, p in m.peur[m.signal & ~m.confirme].items()])
rates = 0
for cle in sorted({*ordres, *prevus}, key=lambda c: c[::-1]):
    j, r = ordres.get(cle), prevus.get(cle)
    if j and r is not None and j["resultat"] in ("gagne", "perdu"):     # le marché a sauté par-dessus l'objectif ou le stop : la règle compte le prix d'ouverture, le journal le niveau de l'ordre
        r = max(-1.0, min(1.0, r))
    vus = G["15m"][cle[0]].loc[j["date"][:16].replace("T", " "):(j.get("fin") or "2100")[:16].replace("T", " ")] if j else None
    if j and r is not None and abs(r) > .999999 and j["resultat"] == "sorti":
        risque, officiel = j["prix"] - j["stop"], D[cle[0]].Close[cle[1]]
        print("  ", *cle, f": prix de l'ordre à {(j['prix'] - officiel) / risque:+.3f} R de la clôture officielle ; au plus haut, {(vus.High.max() - j['prix']) / risque:+.3f} R dans les bougies de 15 minutes")
    if j and r is not None and abs(r) > .999999 and j["resultat"] == "sorti" and vus.High.max() < j["tp2"] and vus.Low.min() > j["stop"]:
        print("  ", *cle, f": niveau touché dans la journée publiée ({r:+.0f} R), jamais dans les bougies de 15 minutes ; le robot a vendu à la clôture ({j['r']:+.2f} R)")
        r = j["r"]
    ok = bool(j) and (j["resultat"] == "en_cours" if r is None else abs((j.get("r") or 0) - r) < .03)
    rates += not ok
    print("  " if ok else "ÉCART", *cle, "robot :", j and (j["resultat"], j.get("r"), j.get("motif"), f"mise {j['risque']:.2%}", "donné", j["date"][11:16], "vendu", (j.get("fin") or "")[:16], "limite", (j.get("jusqua") or "")[:16]),
          "; règle d'un coup :", r and round(r, 3))
ventes = [j for j in journal if j.get("ferme_avant") and neuf_heures(j) < dt.datetime.now(dt.timezone.utc)]
oublies = [(j["ticker"], j["fin"], j.get("rappel")) for j in ventes if (j.get("rappel") or "")[:16] != f"{neuf_heures(j):%Y-%m-%dT%H:%M}"]
print(f"===== {len(ventes)} ventes, {len(ventes) - len(oublies)} rappelées à 9 h le matin du dernier jour {oublies or ''}")
rates += len(oublies)
finis = [j for j in ordres.values() if j.get("r") is not None]
print(f"===== sur ces {len(soirs)} soirs : {sum(j['r'] > 0 for j in finis)} gagnants sur {len(finis)}, {sum(j['r'] for j in finis):+.2f} R, {sum(j['r'] * j['risque'] for j in finis):+.2%} du capital, sans les frais")
print(f"===== {len(ordres)} ordres donnés par le robot, {len(prevus)} prévus par la règle, {rates} écart(s)")
sys.exit(bool(rates))
