"""Laboratoire 13 : un peu plus d'ordres sans baisser la qualité ?
A. le système officiel tel qu'il est codé ; B. plus d'actions ou plus de places, actions à demi-mise ;
C. RENFORCER : une nouvelle cassure pendant qu'on est déjà dans le marché ; D. REJOINDRE : entrer dans une position déjà ouverte."""
import sys
import time

import numpy as np
import pandas as pd

from actions import telecharger
from commun import config
from trading import tendance
from trading import indicateurs as ind


def empiles(df, cout, fin, permis, nb):
    """Comme tendance.trades, mais jusqu'à `nb` positions en même temps sur le marché : chaque nouvelle cassure est un ordre."""
    n = len(df)
    C, L = df["Close"].to_numpy(float), df["Low"].to_numpy(float)
    O = df["Open"].to_numpy(float); O = np.where(np.isfinite(O) & (O > 0), O, C)
    A = np.nan_to_num(ind.atr(df).to_numpy(float))
    S = tendance.signaux(df).to_numpy(bool) & (A > 0) & permis
    date, sem = df.index.values.astype("datetime64[D]").astype(np.int64), df.index.day_of_week.to_numpy()
    out, fins = [], []
    for i in np.flatnonzero(S[:-1]):
        fins = [f for f in fins if f > i]
        if len(fins) >= nb:
            continue
        e, d = O[i + 1], tendance.STOP_ATR * A[i]
        apres = tendance.stops(C[i + 1:], sem[i + 1:], e, e - d, tendance.SUIVI_ATR * A[i])
        vig = np.r_[e - d, apres[:-1]]
        t = np.flatnonzero(L[i + 1:] <= vig)
        ouvert = len(t) == 0
        j = len(vig) - 1 if ouvert else int(t[0]); k = i + 1 + j
        s = C[k] if ouvert else min(O[k], vig[j]); nuits = int(date[k] - date[i + 1])
        out.append({"signal": df.index[i], "fin": df.index[k], "entree": float(e), "distance": float(d), "ouvert": ouvert, "jours": nuits, "renfort": len(fins),
                    "r": float((s - e) / d - (2 * cout + fin * nuits) * e / d), "stop": 0.0})
        fins.append(k)
    return out


def rallier(df, cout, fin, permis, action):
    """Pour chaque lundi passé dans une position ouverte : que rapporte une entrée à l'ouverture suivante, stop au niveau du jour ?"""
    n = len(df)
    C, L = df["Close"].to_numpy(float), df["Low"].to_numpy(float)
    O = df["Open"].to_numpy(float); O = np.where(np.isfinite(O) & (O > 0), O, C)
    A = np.nan_to_num(ind.atr(df).to_numpy(float))
    S = tendance.signaux(df).to_numpy(bool) & (A > 0) & permis
    m200 = df["Close"].rolling(200).mean().to_numpy(float)
    date, sem = df.index.values.astype("datetime64[D]").astype(np.int64), df.index.day_of_week.to_numpy()
    out, i = [], 0
    while i < n - 1:
        if not S[i]:
            i += 1
            continue
        e, d = O[i + 1], tendance.STOP_ATR * A[i]
        apres = tendance.stops(C[i + 1:], sem[i + 1:], e, e - d, tendance.SUIVI_ATR * A[i]); vig = np.r_[e - d, apres[:-1]]
        t = np.flatnonzero(L[i + 1:] <= vig)
        ouvert = len(t) == 0
        j = len(vig) - 1 if ouvert else int(t[0]); k = i + 1 + j
        s = C[k] if ouvert else min(O[k], vig[j])
        for q in range(1, j):
            m = i + 1 + q
            if sem[m] != 0 or m + 1 > k:
                continue
            p, st = O[m + 1], apres[q]
            dist = p - st
            if dist <= 0.5 * A[m]:
                continue
            out.append({"trade": (id(df), i), "jour": df.index[m], "age": int(date[m] - date[i + 1]), "gain": (C[m] - e) / d, "dist": dist / A[m], "fort": bool(permis[m]), "haut": C[m] > m200[m],
                        "action": action, "r": (s - p) / dist - (2 * cout + fin * (date[k] - date[m + 1])) * p / dist})
        i = k
        if ouvert:
            break
    return out


def ligne(titre, tous, places, famille, detail=False):
    tendance.MAX_POSITIONS, tendance.MAX_FAMILLE = places, famille
    pris, courbe = tendance.portefeuille(tous)
    b = tendance.bilan(pris, courbe)
    q = sorted(pris, key=lambda x: x["signal"]); m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    a, rf = [x["r"] for x in pris if x["ticker"] in config.ACTIONS], [x["r"] for x in pris if x.get("renfort")]
    print(f"{titre:58s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% (gain {b['gain_moyen']:+.2f} perte {b['perte_moyenne']:+.2f}) moy={b['moyenne_r']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f} "
          f"{b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% ratio {-b['rendement_an']/b['pire_baisse']:.2f} | actions {np.mean(a) if a else 0:+.2f}/{len(a)} renforts {np.mean(rf) if rf else 0:+.2f}/{len(rf)} "
          f"| 12 mois {b['m12']['perf']*100:+.0f}%/{b['m12']['n']} 36 mois {b['m36']['perf']*100:+.0f}%/{b['m36']['n']}")
    if detail:
        print("      " + " ".join(f"{str(x['an'])[2:]}:{x['perf']*100:+.0f}%/{x['n']}" for x in b["par_an"]) + f" | pertes de suite {b['pertes_de_suite']}")
    return b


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
        base = {a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES) for a in config.ACTIFS}
        act = telecharger(list(config.ACTIONS))
    print(f"{len(act)} actions en {time.time()-t0:.0f} s")
    print("--- A. Le système officiel (tendance.systeme)")
    r = tendance.systeme({**base, **act}); b = r["bilan"]
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in b.items() if k not in ("courbe", "par_an")})
    print("   " + " ".join(f"{x['an']}:{x['perf']*100:+.0f}%/{x['n']}" for x in b["par_an"]))
    print("   positions ouvertes :", [(t, x["position"]["depuis"], round(x["position"]["r"], 2)) for t, x in r["etat"].items() if x["position"]])
    print("   signaux du jour :", [t for t, x in r["etat"].items() if x["signal"]])

    fam = tendance.familles()
    F = {t: tendance.bougies_finies(d, fam[t] == "Crypto") for t, d in {**base, **act}.items() if t in fam}
    F = {t: d for t, d in F.items() if len(d) > tendance.CHAUFFE + 2}
    M, X = {t: d for t, d in F.items() if t not in config.ACTIONS}, {t: d for t, d in F.items() if t in config.ACTIONS}
    rm = tendance.classement(M)
    dv = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in X.items()}).sort_index().ffill(limit=6).rank(axis=1, ascending=False)
    ra = {K: tendance.classement(X, dv <= K) for K in (20, 30, 50)}

    def lot(S, rg, nb, mise, empile=1):
        o = []
        for t, d in S.items():
            q = rg[t].reindex(d.index).to_numpy(float)
            l = empiles(d, config.cout(t), tendance.nuit(t), q < nb, empile)
            o += [{**x, "ticker": t, "famille": fam[t], "mise": mise if x["renfort"] == 0 else mise * .5, "rang": float(q[d.index.get_loc(x["signal"])]) + 100 * x["renfort"]} for x in l]
        return o
    print("--- B. Actions à demi-mise : combien d'actions, combien de places")
    m1 = lot(M, rm, 8, 1.0)
    for K in (20, 30, 50):
        for places in (12, 15, 20):
            ligne(f"+ {K//2} actions sur {K}, {places} places, 3 par secteur", m1 + lot(X, ra[K], K // 2, .5), places, 3, detail=places == 15)
    print("--- C. Renforcer une position gagnante (renfort à demi-mise)")
    for e in (2, 3):
        me, ae = lot(M, rm, 8, 1.0, e), lot(X, ra[20], 10, .5, e)
        ligne(f"marchés seuls, {e} par marché, 6 places", me, 6, 3)
        ligne(f"marchés seuls, {e} par marché, 10 places, 5 par famille", me, 10, 5)
        for places, f in ((15, 3), (20, 3), (20, 5), (25, 5)):
            ligne(f"marchés + actions, {e} par marché, {places} places, {f} par famille", me + ae, places, f, detail=places == 20)
    print("--- D. Rejoindre une position déjà ouverte (chaque lundi)")
    z = []
    for S, rg, nb, a in ((M, rm, 8, False), (X, ra[20], 10, True)):
        for t, d in S.items():
            z += rallier(d, config.cout(t), tendance.nuit(t), rg[t].reindex(d.index).to_numpy(float) < nb, a)
    z = pd.DataFrame(z)

    def dire(titre, q):
        if len(q) < 20:
            return
        g = q.groupby("trade").r.mean(); s = q.groupby(pd.Grouper(key="jour", freq="W")).r.mean().dropna()
        ac = s.rolling(8).mean().dropna().iloc[::8]
        print(f"{titre:52s} entrées {len(q):5d} dans {len(g):4d} positions : gagnants {100*(q.r > 0).mean():.0f}% moy {q.r.mean():+.3f} R (par position {g.mean():+.3f}, t={g.mean()/g.std()*np.sqrt(len(g)):+.2f} ; par tranches de 8 semaines t={ac.mean()/ac.std()*np.sqrt(len(ac)):+.2f})")
    for nom, q in (("marchés", z[~z.action]), ("actions", z[z.action])):
        dire(f"{nom} : toutes", q)
        dire(f"{nom} : encore parmi les plus forts", q[q.fort]); dire(f"{nom} : plus parmi les plus forts", q[~q.fort])
        for a, b in ((0, 7), (7, 21), (21, 45), (45, 90), (90, 999)):
            dire(f"{nom} : position ouverte depuis {a} à {b} jours", q[(q.age >= a) & (q.age < b) & q.fort])
        for a, b in ((.5, 1.5), (1.5, 2.5), (2.5, 3.5), (3.5, 5), (5, 99)):
            dire(f"{nom} : à {a} à {b} ATR du stop", q[(q.dist >= a) & (q.dist < b) & q.fort])
        for a, b in ((-9, 0), (0, 1), (1, 3), (3, 99)):
            dire(f"{nom} : gain déjà fait {a} à {b} R", q[(q.gain >= a) & (q.gain < b) & q.fort])
    print(f"terminé en {time.time()-t0:.0f} s")
