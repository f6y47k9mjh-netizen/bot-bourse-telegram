"""Laboratoire 15 : encaisser une partie du gain en route, ou remonter le stop à l'entrée, augmente-t-il les chances sans coûter cher ?"""
import sys
import time

import numpy as np
import pandas as pd

from actions import telecharger
from commun import config
from complet import dire
from trading import tendance
from trading import indicateurs as ind

PART, OBJECTIF, ZERO = 0.0, 0.0, 0.0       # part vendue, à combien de R ; stop à l'entrée dès une clôture à tant de R
officiel = tendance.trades


def trades(df, cout=0.0, financement=0.0, permis=None):
    n = len(df)
    if n < tendance.CHAUFFE + 2:
        return []
    C, L, H = (df[k].to_numpy(float) for k in ("Close", "Low", "High"))
    O = df["Open"].to_numpy(float); O = np.where(np.isfinite(O) & (O > 0), O, C)
    A = np.nan_to_num(ind.atr(df).to_numpy(float))
    S = tendance.signaux(df).to_numpy(bool) & (A > 0) & permis
    date, sem = df.index.values.astype("datetime64[D]").astype(np.int64), df.index.day_of_week.to_numpy()
    out = []
    for i in np.flatnonzero(S[:-1]):
        e, d = O[i + 1], tendance.STOP_ATR * A[i]
        ap = tendance.stops(C[i + 1:], sem[i + 1:], e, e - d, tendance.SUIVI_ATR * A[i])
        if ZERO:
            ap = np.maximum(ap, np.where(np.maximum.accumulate(C[i + 1:]) >= e + ZERO * d, e, -np.inf))
        vig = np.r_[e - d, ap[:-1]]
        t = np.flatnonzero(L[i + 1:] <= vig); ouvert = len(t) == 0
        j = len(vig) - 1 if ouvert else int(t[0]); k = i + 1 + j
        s = C[k] if ouvert else min(O[k], vig[j]); nuits = int(date[k] - date[i + 1])
        r = (s - e) / d
        if PART:
            q = np.flatnonzero(H[i + 1:k + (1 if ouvert else 0)] >= e + OBJECTIF * d)
            if len(q):
                r = PART * max(OBJECTIF, (O[i + 1 + q[0]] - e) / d) + (1 - PART) * r
        out.append({"signal": df.index[i], "fin": df.index[k], "entree": float(e), "distance": float(d), "suivi": 0.0, "ouvert": ouvert, "attente": False, "jours": nuits, "haut": 0.0,
                    "r": float(r - (2 * cout + financement * nuits) * e / d), "stop": 0.0})
    return out


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(t):
            c = 100 * np.exp(np.cumsum(rng.normal(.0002, .013, 3200))); o = np.r_[c[0], c[:-1]]
            return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": rng.uniform(1, 100)}, pd.bdate_range(end="2026-12-20", periods=3200))
        S = {t: faux(t) for t in list(tendance.familles())[::3]}
    else:
        from trading import donnees
        S = {**{a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES) for a in config.ACTIFS}, **telecharger(list(config.ACTIONS))}
    print(f"{len(S)} marchés en {time.time()-t0:.0f} s")
    dire("officiel", tendance.systeme(S))
    tendance.trades = trades
    dire("officiel (contrôle : même calcul ici)", tendance.systeme(S))
    for PART in (.33, .5):
        for OBJECTIF in (1.0, 1.5, 2.0, 3.0, 4.0):
            dire(f"vendre {PART*100:.0f} % à +{OBJECTIF:.1f} R", tendance.systeme(S), detail=PART == .5 and OBJECTIF == 2.0)
    PART = 0.0
    for ZERO in (1.0, 1.5, 2.0, 3.0):
        dire(f"stop à l'entrée dès une clôture à +{ZERO:.1f} R", tendance.systeme(S))
    print(f"terminé en {time.time()-t0:.0f} s")
