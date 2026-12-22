"""Laboratoire 12 : le système complet (13 marchés + grandes actions, 3 par famille ou secteur). Combien de places, quelle distance de stop,
faut-il s'arrêter quand le marché général baisse ? On cherche un PLATEAU (des voisins aussi bons), pas la meilleure case."""
import sys
import time

import numpy as np
import pandas as pd

from actions import telecharger
from commun import config
from trading import tendance

FAM = {**{a.ticker: a.categorie for a in config.ACTIFS}, **{t: v[1] for t, v in config.ACTIONS.items()}}


def rangs(S, eligibles=None):
    f = pd.DataFrame({t: tendance.force(d) for t, d in S.items()}).sort_index().ffill(limit=6)
    if eligibles is not None:
        f = f.where(eligibles.reindex(f.index).ffill(limit=6).reindex(columns=f.columns).fillna(False).astype(bool))
    return f.rank(axis=1, ascending=False) - 1


def preparer(S, rg, nb, regime=None):
    tous = []
    for t, d in S.items():
        r = rg[t].reindex(d.index).to_numpy(float)
        ok = r < nb
        if regime is not None:
            ok &= regime(t).reindex(d.index).ffill().fillna(False).to_numpy(bool)
        l, _ = tendance.trades(d, config.cout(t), 0.0 if FAM[t] == "Crypto" or t in config.ACTIONS else 0.0002, ok)
        tous += [{**x, "ticker": t, "famille": FAM[t], "rang": float(r[d.index.get_loc(x["signal"])]), "action": t in config.ACTIONS} for x in l]
    return tous


def montrer(titre, tous, places, famille=3, detail=False, risque=.01):
    tendance.MAX_POSITIONS, tendance.MAX_FAMILLE = places, famille
    pris, courbe = tendance.portefeuille(tous, risque)
    b = tendance.bilan(pris, courbe)
    q = sorted(pris, key=lambda x: x["signal"]); m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    a = [x["r"] for x in pris if x["action"]]
    print(f"{titre:60s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f} {b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% "
          f"ratio {b['rendement_an']/-b['pire_baisse']:.2f} {b['duree_jours']:.0f}j | actions {np.mean(a) if a else 0:+.2f}/{len(a)} | 12 mois {b['r12']:+.0f}/{b['n12']} 36 mois {b['r36']:+.0f}/{b['n36']}")
    if detail:
        print("      " + " ".join(f"{str(x['an'])[2:]}:{x['r']:+.0f}/{x['n']}" for x in b["par_an"]))
        par = {}
        for x in pris:
            par.setdefault(x["famille"], []).append(x["r"])
        print("      " + "  ".join(f"{k}: {np.mean(v):+.2f}/{len(v)}" for k, v in sorted(par.items(), key=lambda z: -np.mean(z[1]))))
        j = pd.date_range(min(x["signal"] for x in pris), max(x["fin"] for x in pris)); ex = pd.Series(0.0, j); nb = pd.Series(0, j)
        for x in pris:
            ex[x["signal"]:x["fin"]] += x["entree"] / x["distance"] * risque * (1 if x["action"] or x["famille"] == "Crypto" else .1); nb[x["signal"]:x["fin"]] += 1
        print(f"      positions : médiane {nb.median():.0f}, max {nb.max()} ; capital bloqué : médiane {ex.median()*100:.0f} %, 90e centile {ex.quantile(.9)*100:.0f} %, max {ex.max()*100:.0f} % ; mois sans ordre : {100*np.mean([not any(x['signal'].to_period('M') == p for x in pris) for p in pd.period_range(j[0], j[-1], freq='M')]):.0f} %")
    return pris


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(t):
            c = 100 * np.exp(np.cumsum(rng.normal(.0002, .013, 3200))); o = np.r_[c[0], c[:-1]]
            return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": rng.uniform(1, 100)}, pd.bdate_range(end="2026-12-20", periods=3200))
        base, act = {a.ticker: faux(a) for a in config.ACTIFS}, {t: faux(t) for t in list(config.ACTIONS)[::3]}
    else:
        from trading import donnees
        base = {a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES).iloc[:-1] for a in config.ACTIFS}
        act = {t: d.iloc[:-1] for t, d in telecharger(list(config.ACTIONS)).items()}
    print(f"{len(act)} actions en {time.time()-t0:.0f} s ; absentes : {[t for t in config.ACTIONS if t not in act]}")
    M = {t: d for t, d in base.items() if FAM[t] in tendance.FAMILLES}
    dv = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in act.items()}).sort_index().ffill(limit=6).rank(axis=1, ascending=False)
    t1 = time.time(); rm = rangs(M); ra = {K: rangs(act, dv <= K) for K in (20, 30, 50, 80)}
    au = lambda t: base[t]["Close"] > base[t]["Close"].rolling(200).mean()
    sp, btc = au("^GSPC"), au("BTC-USD")
    P = {}
    for dist in (3.0, 4.0):
        tendance.SUIVI_ATR = dist
        P[dist, "m"] = preparer(M, rm, 8)
        for K in ra:
            P[dist, K] = preparer(act, ra[K], K // 2)
    print(f"calcul de toutes les variantes : {time.time()-t1:.0f} s")
    for dist in (4.0, 3.0):
        print(f"\n--- Stop suiveur à {dist:.0f} ATR : marchés seuls, puis avec la moitié la plus forte des K actions les plus échangées ---")
        montrer("13 marchés seuls, 6 places", P[dist, "m"], 6)
        for K in ra:
            for places in (8, 10, 12, 15, 20):
                montrer(f"+ {K//2} actions sur {K}, {places} places, 3 par secteur", P[dist, "m"] + P[dist, K], places, 3, detail=K == 50 and places in (10, 15))
    print("\n--- 2 ou 4 par famille / secteur (50 actions) ---")
    for dist in (4.0, 3.0):
        for f in (2, 4):
            for places in (10, 15):
                montrer(f"{dist:.0f} ATR, {places} places, {f} par secteur", P[dist, "m"] + P[dist, 50], places, f)
    print("\n--- Pas d'action quand le S&P 500 est sous sa moyenne 200 jours ---")
    for dist in (4.0, 3.0):
        tendance.SUIVI_ATR = dist
        a2 = preparer(act, ra[50], 25, lambda t: sp)
        m2 = preparer(M, rm, 8, lambda t: sp if FAM[t] == "Indices actions" else btc if FAM[t] == "Crypto" else pd.Series(True, base[t].index))
        for places in (10, 15):
            montrer(f"{dist:.0f} ATR, {places} places, filtre sur les actions", P[dist, "m"] + a2, places, 3, detail=places == 15)
            montrer(f"{dist:.0f} ATR, {places} places, filtre actions + indices + Bitcoin", m2 + a2, places, 3)
    print("\n--- Cassure 10 jours au lieu de 20 ; 55 jours ---")
    for c in (10, 55):
        tendance.CASSURE = c
        for dist in (4.0, 3.0):
            tendance.SUIVI_ATR = dist
            x = preparer(M, rm, 8) + preparer(act, ra[50], 25)
            for places in (10, 15):
                montrer(f"cassure {c} jours, {dist:.0f} ATR, {places} places", x, places, 3)
    tendance.CASSURE = 20
    print("\n--- Risque par ordre (15 places, 3 ATR et 4 ATR) ---")
    for dist in (4.0, 3.0):
        for r in (.005, .0075, .01):
            montrer(f"{dist:.0f} ATR, 15 places, risque {r*100:.2f} %", P[dist, "m"] + P[dist, 50], 15, 3, risque=r)
    print(f"terminé en {time.time()-t0:.0f} s")
