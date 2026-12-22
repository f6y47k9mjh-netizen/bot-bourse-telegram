"""Laboratoire 8 : comment remonter le stop ? (fréquence, distance, plus haut ou clôture), avec les vrais frais d'un particulier :
cryptos et actions au levier 1:1 (pas de financement de nuit chez Capital.com), le reste avec financement."""
import sys
import time

import numpy as np
import pandas as pd

from commun import charger_tout, config
from trading import indicateurs as ind
from trading import tendance

REEL = lambda c: 0.0 if c == "Crypto" else 0.0002


def fabrique(jours=None, pas=1, dist=3.0, base="haut", stop0=3.0):
    """jours : jours de la semaine où le stop remonte (0 = lundi) ; pas : sinon toutes les `pas` bougies."""
    def trades(df, cout=0.0, financement=0.0):
        n = len(df)
        if n < tendance.CHAUFFE + 2:
            return [], False
        C, H, L = (df[k].to_numpy(float) for k in ("Close", "High", "Low"))
        O = df["Open"].to_numpy(float)
        O = np.where(np.isfinite(O) & (O > 0), O, C)
        A, S = np.nan_to_num(ind.atr(df).to_numpy(float)), tendance.signaux(df).to_numpy(bool)
        J, W = df.index.values.astype("datetime64[D]").astype(np.int64), df.index.dayofweek.to_numpy()
        out, i = [], 0
        while i < n - 1:
            if not S[i] or not A[i] > 0:
                i += 1
                continue
            e, d, ds = O[i + 1], stop0 * A[i], dist * A[i]
            stop, haut, k, ouvert = e - d, e, i + 1, False
            while True:
                if L[k] <= stop:
                    s = min(O[k], stop) if k > i + 1 else stop
                    break
                haut = max(haut, H[k] if base == "haut" else C[k])
                if k == n - 1:
                    s, ouvert = C[k], True
                    break
                if (W[k] in jours) if jours is not None else ((k - i) % pas == 0):
                    stop = max(stop, haut - ds)
                k += 1
            r = (s - e) / d - (2 * cout + financement * (J[k] - J[i])) * e / d
            out.append({"signal": df.index[i], "fin": df.index[k], "entree": float(e), "distance": float(d), "r": float(r), "ouvert": ouvert,
                        "haut": float(haut), "stop": float(stop), "jours": int(J[k] - J[i])})
            if ouvert:
                return out, False
            i = k
        return out, bool(S[n - 1] and A[n - 1] > 0)
    return trades


def montrer(titre, S, detail=False):
    e = tendance.systeme(S)
    b, tr = e["bilan"], e["trades"]
    if b is None:
        print(f"{titre:58s} trop peu")
        return
    q = sorted(tr, key=lambda x: x["signal"])
    m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    nc = [x["r"] for x in tr if x["famille"] != "Crypto"]
    print(f"{titre:58s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f} "
          f"{b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% {b['duree_jours']:.0f}j | hors crypto {np.mean(nc) if nc else 0:+.3f}/{len(nc)} | 12 mois {b['r12']:+.1f}/{b['n12']} 36 mois {b['r36']:+.1f}/{b['n36']}")
    if detail:
        print("      " + " ".join(f"{str(x['an'])[2:]}:{x['r']:+.0f}/{x['n']}" for x in b["par_an"]))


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
    config.financement = REEL
    print("--- Fréquence et distance (stop de départ 3 ATR, cryptos au levier 1:1) ---")
    for base in ("haut", "cloture"):
        for dist in (3.0, 4.0, 5.0, 6.0):
            for nom, k in (("chaque jour", {}), ("tous les 3 jours", dict(pas=3)), ("jeudi", dict(jours=(3,))), ("tous les 10 jours", dict(pas=10))):
                tendance.trades = fabrique(dist=dist, base=base, **k)
                montrer(f"sous le plus haut ({base}) - {dist:.0f} ATR, {nom}", S)
    print("\n--- Quel jour de la semaine ? (ne devrait rien changer) ---")
    for dist in (3.0, 4.0):
        for j, nom in enumerate(("lundi", "mardi", "mercredi", "jeudi", "vendredi")):
            tendance.trades = fabrique(dist=dist, jours=(j,))
            montrer(f"{dist:.0f} ATR, chaque {nom}", S)
    print("\n--- Univers (raison économique de monter ?), jeudi ---")
    for dist in (3.0, 4.0):
        tendance.trades = fabrique(dist=dist, jours=(3,))
        for nom, f in (("20 marchés", lambda c: True), ("sans forex", lambda c: c != "Forex"), ("sans forex ni énergie ni agricole", lambda c: c not in ("Forex", "Énergie", "Agricole")),
                       ("sans crypto", lambda c: c != "Crypto"), ("cryptos", lambda c: c == "Crypto")):
            u = {t: d for t, d in S.items() if f(fam[t])}
            for nb in (5, 8):
                tendance.NB_FORTS = nb
                montrer(f"{dist:.0f} ATR, {nom}, {nb} plus forts", u, detail=nb == 8 and nom.startswith("sans forex"))
        tendance.NB_FORTS = 8
    print("\n--- Stop de départ et cassure, jeudi, suivi 4 ATR ---")
    for s0 in (2.0, 2.5, 3.0, 4.0):
        for c in (20, 55):
            tendance.CASSURE = c
            tendance.trades = fabrique(dist=4.0, jours=(3,), stop0=s0)
            montrer(f"départ {s0} ATR, cassure {c} jours", S)
    tendance.CASSURE = 20
    print("\n--- Frais ---")
    for nom, f in (("frais de nuit partout", lambda c: 0.0006 if c == "Crypto" else 0.0002), ("aucun frais de nuit", lambda c: 0.0), ("frais x1,5 hors crypto", lambda c: 0.0 if c == "Crypto" else 0.0003)):
        config.financement = f
        for dist in (3.0, 4.0):
            tendance.trades = fabrique(dist=dist, jours=(3,))
            montrer(f"{nom}, jeudi, {dist:.0f} ATR", S)
    print(f"\nterminé en {time.time()-t0:.0f} s")
