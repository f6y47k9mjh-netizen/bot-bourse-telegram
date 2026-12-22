"""Laboratoire 7 : la stratégie de fond dans les conditions réelles d'un particulier (frais de nuit, retard, levier 1:1)."""
import inspect
import sys
import time

import numpy as np
import pandas as pd

from commun import charger_tout, config
from trading import tendance

SOURCE = inspect.getsource(tendance.trades)


def variante(remplacements):
    """Même code que l'appli, avec une seule ligne changée : on mesure l'effet de CETTE ligne."""
    s = SOURCE
    for a, b in remplacements:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    ns = dict(vars(tendance))
    exec(s, ns)
    return ns["trades"]


def montrer(titre, S, **k):
    b = tendance.systeme(S)["bilan"]
    if b is None:
        print(f"{titre:52s} trop peu de trades")
        return
    print(f"{titre:52s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} R t={b['t']:+.2f} {b['rendement_an']*100:+5.1f}%/an "
          f"pire baisse {b['pire_baisse']*100:.0f}%  12 mois {b['r12']:+.1f} R/{b['n12']}  36 mois {b['r36']:+.1f} R/{b['n36']}")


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
    sans_crypto = {t: d for t, d in S.items() if fam[t] != "Crypto"}
    cryptos = {t: d for t, d in S.items() if fam[t] == "Crypto"}
    vf, vt = config.financement, tendance.trades
    print("--- Frais de nuit : tous marchés / sans crypto / cryptos ---")
    for nom, f in (("frais de nuit normaux", vf), ("frais de nuit / 2", lambda c: vf(c) / 2), ("AUCUN frais de nuit (levier 1:1)", lambda c: 0.0),
                   ("aucun sur les cryptos seulement", lambda c: 0.0 if c == "Crypto" else vf(c))):
        config.financement = f
        montrer(nom + " · 20 marchés", S)
        montrer(nom + " · sans crypto", sans_crypto)
        montrer(nom + " · cryptos", cryptos)
    for nom, f in (("normaux", vf), ("sans frais de nuit", lambda c: 0.0)):
        config.financement = f
        print(f"\n--- Exécution réelle, frais {nom} ---")
        montrer("référence (ouverture suivante)", S)
        for titre, r in (("entrée un jour plus tard (clôture suivante)", [("e, d = O[i + 1], STOP_ATR * A[i]", "e, d = C[i + 1], STOP_ATR * A[i]"), ("haut, k, r, ouvert = e - d, e, i + 1, None, False", "haut, k, r, ouvert = e - d, e, i + 2, None, False"), ("while True:", "while k < n:"), ("r -= (2", "if r is None: break\n        r -= (2")]),
                         ("stop suiveur en continu (pire ordre des prix)", [("if L[k] <= stop:", "stop = max(stop, H[k] - d) if k > i + 1 else stop\n            if L[k] <= stop:")]),
                         ("stop remonté une fois par semaine seulement", [("stop = max(stop, haut - d)", "stop = max(stop, haut - d) if (k - i) % 5 == 0 else stop")])):
            try:
                tendance.trades = variante(r)
                montrer(titre, S)
            except Exception as ex:
                print(titre, "erreur", ex)
            tendance.trades = vt
        for nb in (5, 8, 20):
            tendance.NB_FORTS = nb
            montrer(f"{nb} marchés les plus forts", S)
        tendance.NB_FORTS = 8
        for k in (2.0, 2.5, 4.0):
            tendance.STOP_ATR = k
            montrer(f"stop suiveur {k} ATR", S)
        tendance.STOP_ATR = 3.0
    config.financement = lambda c: 0.0
    print("\n--- Combien de capital faut-il sans levier ? (1 % risqué par ordre) ---")
    pris = tendance.systeme(S)["trades"]
    p = np.array([.01 * x["entree"] / x["distance"] for x in pris])
    ev = sorted([(x["signal"], q) for x, q in zip(pris, p)] + [(x["fin"], -q) for x, q in zip(pris, p)], key=lambda z: z[0])
    tot = np.cumsum([q for _, q in ev])
    print(f"   par ordre : médiane {np.median(p)*100:.0f} % du capital, 90e centile {np.percentile(p, 90)*100:.0f} %, max {p.max()*100:.0f} %")
    print(f"   total engagé : médiane {np.median(tot)*100:.0f} %, 90e centile {np.percentile(tot, 90)*100:.0f} %, max {tot.max()*100:.0f} %")
    par = {}
    for x, q in zip(pris, p):
        par.setdefault(x["ticker"], []).append(q)
    print("   par marché : " + "  ".join(f"{t}: {np.median(v)*100:.0f}%" for t, v in par.items()))
    print("\n--- Et par famille, sans frais de nuit ---")
    fa = {}
    for x in pris:
        fa.setdefault(x["famille"], []).append(x["r"])
    for f, r in fa.items():
        print(f"   {f:22s} {np.mean(r):+.3f} R sur {len(r)} ordres")
    par2 = {}
    for x in pris:
        par2.setdefault(x["ticker"], []).append(x["r"])
    print("   par marché : " + "  ".join(f"{t}: {np.mean(v):+.2f}/{len(v)}" for t, v in sorted(par2.items(), key=lambda q: -np.mean(q[1]))))
    print(f"\nterminé en {time.time()-t0:.0f} s")
