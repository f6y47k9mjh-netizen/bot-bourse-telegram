"""Laboratoire 14 : le système exactement comme il est codé (tendance.systeme), puis chaque réglage bougé d'un cran.
Un bon système ne dépend pas d'un réglage précis : tous les voisins doivent gagner aussi."""
import sys
import time

import numpy as np
import pandas as pd

from actions import telecharger
from commun import config
from trading import tendance


def dire(titre, r, detail=False):
    b, pris = r["bilan"], [x for x in r["trades"] if not x["attente"]]
    q = sorted(pris, key=lambda x: x["signal"]); m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    rf = [x["r"] for x in pris if x["renfort"]]; ac = [x["r"] for x in pris if x["ticker"] in config.ACTIONS]
    print(f"{titre:46s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% (gain {b['gain_moyen']:+.2f} perte {b['perte_moyenne']:+.2f}) moy={b['moyenne_r']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f} "
          f"{b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% ratio {-b['rendement_an']/b['pire_baisse']:.2f} | renforts {np.mean(rf) if rf else 0:+.2f}/{len(rf)} actions {np.mean(ac) if ac else 0:+.2f}/{len(ac)} "
          f"| 12 mois {b['m12']['perf']*100:+.0f}%/{b['m12']['n']} 36 mois {b['m36']['perf']*100:+.0f}%/{b['m36']['n']}")
    if detail:
        print("   " + " ".join(f"{x['an']}:{x['perf']*100:+.0f}%/{x['n']}" for x in b["par_an"]) + f" | pertes de suite {b['pertes_de_suite']}, durée {b['duree_jours']:.0f} j")
        par = {}
        for x in pris:
            par.setdefault(x["famille"], []).append(x["r"])
        print("   " + "  ".join(f"{k}: {np.mean(v):+.2f}/{len(v)}" for k, v in sorted(par.items(), key=lambda z: -np.mean(z[1]))))
        j = pd.date_range(min(x["signal"] for x in pris), max(x["fin"] for x in pris)); ex, risque, nb = pd.Series(0.0, j), pd.Series(0.0, j), pd.Series(0, j)
        for x in pris:
            libre = x["ticker"] in config.ACTIONS or x["famille"] == "Crypto"
            ex[x["signal"]:x["fin"]] += x["entree"] / x["distance"] * .01 * x["mise"] * (1 if libre else .1); nb[x["signal"]:x["fin"]] += 1; risque[x["signal"]:x["fin"]] += x["mise"]
        mois = [sum(x["signal"].to_period("M") == p for x in pris) for p in pd.period_range(j[0], j[-1], freq="M")]
        print(f"   positions : médiane {nb.median():.0f}, max {nb.max()} ; capital bloqué : médiane {ex.median()*100:.0f} %, 90e centile {ex.quantile(.9)*100:.0f} %, max {ex.max()*100:.0f} % ; risque en cours médian {risque.median():.1f} %, max {risque.max():.1f} %")
        print(f"   ordres par mois : {np.percentile(mois, [0, 10, 50, 90, 100])} ; mois sans ordre {100*np.mean(np.array(mois) == 0):.0f} % ; 24 derniers mois : {mois[-24:]}")
        top = sorted(pris, key=lambda x: -x["r"] * x["mise"])[:12]
        print("   meilleurs : " + ", ".join(f"{x['ticker']} {x['signal']:%m/%y} {x['r']:+.1f}" for x in top))
        sans = [x for x in pris if x not in top]
        print(f"   sans ces 12 meilleurs : moyenne {np.mean([x['r'] for x in sans]):+.3f} R sur {len(sans)}")


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(t):
            c = 100 * np.exp(np.cumsum(rng.normal(.0002, .013, 3200))); o = np.r_[c[0], c[:-1]]
            return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": rng.uniform(1, 100)}, pd.bdate_range(end="2026-12-20", periods=3200))
        S = {t: faux(t) for t in list(tendance.familles())[::2]}
    else:
        from trading import donnees
        S = {**{a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES) for a in config.ACTIFS}, **telecharger(list(config.ACTIONS))}
    print(f"{len(S)} marchés en {time.time()-t0:.0f} s")
    r = tendance.systeme(S)
    print("--- LE SYSTÈME TEL QU'IL EST CODÉ"); dire("officiel", r, True)
    for t, x in r["etat"].items():
        for p in x["positions"]:
            print(f"   ouverte : {t:8s} signal {p['signal']} attente={p['attente']} renfort={p['renfort']} mise={p['mise']} r={p['r']:+.2f} stop={p['stop']} prix={x['cloture']:.2f} atr={x['atr']:.2f}")
        if x["refus"]:
            print(f"   refusé  : {t} ({x['refus']})")
    print("   rangs : " + " ".join(f"{t}:{x['rang']}" for t, x in sorted(r["etat"].items(), key=lambda z: (z[1]['action'], z[1]['rang'] if z[1]['rang'] is not None else 99)) if x["rang"] is not None and x["rang"] < 20))
    print("--- CHAQUE RÉGLAGE BOUGÉ D'UN CRAN")
    for nom, valeurs in (("CASSURE", (15, 25, 30)), ("FILTRE", (150, 250)), ("STOP_ATR", (2.5, 3.5)), ("SUIVI_ATR", (3.5, 4.5, 5.0)), ("JOUR_SUIVI", (0, 1, 2, 4)), ("NB_FORTS", (6, 10, 13)),
                         ("NB_ACTIONS_FORTES", (7, 13, 20)), ("MAX_POSITIONS", (12, 15, 25)), ("MAX_FAMILLE", (2, 4, 5)), ("MAX_MARCHE", (1, 3)), ("MISE_ACTION", (.25, .75, 1.0)), ("MISE_RENFORT", (.25, .75, 1.0))):
        avant = getattr(tendance, nom)
        for v in valeurs:
            setattr(tendance, nom, v); dire(f"{nom} = {v} (au lieu de {avant})", tendance.systeme(S))
        setattr(tendance, nom, avant)
    print(f"terminé en {time.time()-t0:.0f} s")
