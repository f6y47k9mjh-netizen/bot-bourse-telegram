"""Laboratoire 5 : le VRAI code de l'appli (trading/tendance.py) rejoué sur les vrais prix, et ses points faibles."""
import sys
import time

import numpy as np
import pandas as pd

from commun import charger_tout, config
from trading import tendance


def montrer(titre, series, **k):
    for a, b in k.items():
        setattr(tendance, a, b)
    b = tendance.systeme(series)["bilan"]
    if b is None:
        print(f"{titre:44s} trop peu de trades"); return None
    print(f"{titre:44s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} R t={b['t']:+.2f} {b['rendement_an']*100:+5.1f}%/an pire baisse {b['pire_baisse']*100:.0f}%  12 mois {b['r12']:+.1f} R/{b['n12']}  36 mois {b['r36']:+.1f} R/{b['n36']}")
    return b


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(a):
            c = 100 * np.exp(np.cumsum(rng.normal(0, .01, 3000))); o = np.r_[c[0], c[:-1]]
            d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": 1.}, pd.date_range(end="2026-12-20", periods=3000))
            return d, d, d
        S = {k[0]: v for k, v in charger_tout(faux).items() if k[1] == "1d"}
    else:
        from trading import donnees
        S = {a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES) for a in config.ACTIFS}
    fam = {a.ticker: a.categorie for a in config.ACTIFS}
    b = montrer("OFFICIEL (réglages de l'appli)", S)
    if b:
        print("   par an : " + "  ".join(f"{x['an']}: {x['r']:+.1f} R/{x['n']}" for x in b["par_an"]))
        print(f"   gain moyen {b['gain_moyen']:+.2f} R, perte moyenne {b['perte_moyenne']:+.2f} R, durée {b['duree_jours']:.0f} jours, gains/pertes {b['pf']:.2f}")
    e = tendance.systeme(S)
    print("   en ce moment : " + ", ".join(f"{t} {'SIGNAL ' if x['signal'] else ''}rang {x['rang']}{' en position ' + format(x['position']['r'], '+.1f') + ' R' if x['position'] else ''}" for t, x in sorted(e["etat"].items(), key=lambda q: q[1]["rang"] if q[1]["rang"] is not None else 99)))
    par = {}
    for x in e["trades"]:
        par.setdefault(x["ticker"], []).append(x["r"])
    print("   par marché : " + "  ".join(f"{t}: {np.mean(r):+.2f}/{len(r)}" for t, r in sorted(par.items(), key=lambda q: -np.mean(q[1]))))
    print("\n--- Et si l'univers avait été moins flatteur ? ---")
    montrer("sans SOL ni DOGE", {t: d for t, d in S.items() if t not in ("SOL-USD", "DOGE-USD")})
    montrer("sans aucune crypto", {t: d for t, d in S.items() if fam[t] != "Crypto"})
    montrer("sans or ni argent", {t: d for t, d in S.items() if t not in ("GC=F", "SI=F", "GDX", "PL=F")})
    montrer("sans indices", {t: d for t, d in S.items() if fam[t] != "Indices actions"})
    montrer("cryptos seulement", {t: d for t, d in S.items() if fam[t] == "Crypto"})
    print("\n--- Réglages voisins (un vrai effet ne doit pas dépendre du réglage) ---")
    for c in (15, 20, 30, 40, 55):
        montrer(f"cassure {c} jours", S, CASSURE=c)
    tendance.CASSURE = 20
    for k in (2.0, 2.5, 3.0, 4.0, 5.0):
        montrer(f"stop suiveur {k} ATR", S, STOP_ATR=k)
    tendance.STOP_ATR = 3.0
    for k in (5, 6, 8, 10, 12, 20):
        montrer(f"{k} marchés les plus forts", S, NB_FORTS=k)
    tendance.NB_FORTS = 8
    for a, f in ((4, 2), (6, 2), (6, 3), (6, 6), (10, 4)):
        montrer(f"{a} positions au plus, {f} par famille", S, MAX_POSITIONS=a, MAX_FAMILLE=f)
    tendance.MAX_POSITIONS, tendance.MAX_FAMILLE = 6, 3
    vrai = config.cout
    for m in (1.5, 2.0, 3.0):
        config.cout = lambda t, m=m: vrai(t) * m
        montrer(f"frais x {m}", S)
    config.cout = vrai
    vf = config.financement
    config.financement = lambda c: vf(c) * 2
    montrer("financement de nuit x 2", S)
    config.financement = lambda c: 0.0
    montrer("SANS financement (levier 1:1)", S)
    config.financement = lambda c: vf(c) * .5
    montrer("financement / 2", S)
    config.financement = vf
    print("\n--- Périodes ---")
    for a, z in ((2015, 2018), (2018, 2021), (2021, 2024), (2024, 2027)):
        l = [x["r"] for x in e["trades"] if a <= x["signal"].year < z]
        print(f"   {a}-{z-1}: {np.mean(l) if l else 0:+.3f} R par ordre, {sum(l):+.1f} R en {len(l)} ordres")
    print(f"\nterminé en {time.time()-t0:.0f} s")
