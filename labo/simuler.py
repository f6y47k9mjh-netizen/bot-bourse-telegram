"""Laboratoire : l'appli aurait-elle gagné ? Rejeu du processus COMPLET (choix du réglage, examen, ordre) sur le passé,
sans jamais regarder l'avenir, et recherche de ce qui marche vraiment, échelle par échelle.

A. Carte des avantages : chaque méthode × échelle × sortie, sur 20 marchés, 1re moitié contre 2e moitié du temps.
B. Processus complet : l'appli telle qu'elle est (V0), alignée sur ses tests (V1), sans examen (V2).
C. Ce qui distingue les bons trades des mauvais (tendance de fond, agitation, heure…)."""
import sys
import time
from math import erf, sqrt
from multiprocessing import Pool

import numpy as np
import pandas as pd

from commun import (MIN_TF, NOMS_STRAT, REGLES, Serie, bilan, charger_tout, config, contexte_macro, ligne, rejouer,
                    regle_num, score_macro)

RA = [("atr", 1.5, 3.0, False, None), ("atr", 2.0, 4.0, False, None), ("atr", 3.0, 6.0, False, None),
      ("creux", 20, 2.0, False, None), ("atr", 2.0, 2.0, False, None), ("atr", 2.0, 4.0, False, "neutre"),
      ("atr", 3.0, 1000.0, False, "neutre"), ("atr", 3.0, 1000.0, False, "inverse")]
NOMS_RA = ["1.5/3", "2/4", "3/6", "creux", "2/2", "2/4n", "3/∞n", "3/∞i"]
SEMAINE = 7 * 1440
S0 = 2280    # indice de semaine (~2013)
NS = 760
phi = lambda z: 0.5 * (1 + erf(z / sqrt(2)))


def porte(tr, T, tf):
    """L'examen de l'appli à la date T (robustesse.valider) : réglage choisi sur les 2 premiers tiers, puis examen."""
    best = {False: (None, -np.inf), True: (None, -np.inf)}
    for j, (R, K, _) in enumerate(tr):
        r = R[K < T]
        d = r[: int(len(r) * 2 / 3)]
        if len(d) >= 10:
            s = REGLES[j][4] is not None
            if d.mean() > best[s][1]:
                best[s] = (j, d.mean())
    (jt, st), (js, ss) = best[False], best[True]
    j = js if js is not None and ss > st + 0.02 else jt
    if j is None:
        return None
    R, K, _ = tr[j]
    r = R[K < T]
    n, m, sd = len(r), r.mean(), r.std()
    pro = phi(m / (sd / sqrt(n))) if sd > 0 else 0.0
    g, p = r[r > 0].sum(), -r[r <= 0].sum()
    pf = g / p if p > 0 else 99.0
    rec = r[-max(5, n // 3):]
    prec = phi(rec.mean() / (rec.std() / sqrt(len(rec)))) if rec.std() > 0 else 0.0
    ok = n >= 20 and pro >= 0.95 and pf >= 1.4 and rec.mean() > 0
    if tf == "15m":
        ok = ok and n >= 30 and pro >= 0.97
    return ok, j, n, pro, pf, prec, m


def travailler(arg):
    ticker, dfs, macro = arg
    actif = next(a for a in config.ACTIFS if a.ticker == ticker)
    t0 = time.time()
    S = {tf: Serie(actif, tf, df) for tf, df in dfs.items()}
    A, ordres, traits = {}, [], []
    P1d = (S["1d"].t, S["1d"].P) if "1d" in S else None
    P4 = (S["4h"].t, S["4h"].P) if "4h" in S else None
    vu = lambda q, t: float(q[1][np.searchsorted(q[0], t, side="right") - 1]) if q and t >= q[0][0] else 0.0
    d1 = S.get("1d")
    if d1 is not None:
        c = pd.Series(d1.C)
        mm200, mm50 = c.rolling(200).mean().to_numpy(), c.rolling(50).mean().to_numpy()
        m12, m3 = (c / c.shift(252) - 1).to_numpy(), (c / c.shift(63) - 1).to_numpy()
    for tf, s in S.items():
        milieu = (s.t[min(756, s.n - 1)] + s.t[-1]) / 2
        # ---- A
        for q in range(13):
            P = s.P if q == 12 else s.pos[:, q]
            for sens in (1, -1):
                en = s.entrees(P, sens, 756)
                for j, r in enumerate(RA):
                    R, K, V = s.trades(P, en, sens, r)
                    h = (s.t[en] >= milieu).astype(int)
                    for m in (0, 1):
                        x = R[h == m]
                        w = np.bincount(np.clip(s.t[en][h == m] // SEMAINE - S0, 0, NS - 1), x, NS) if len(x) else np.zeros(NS)
                        A[(tf, q, sens, j, m)] = (len(x), x.sum(), (x > 0).sum(), w.astype(np.float32))
        # ---- B : examen à chaque date, ordre au signal (V1) ou dès que « validé » (V0)
        T0 = {"15m": 756 + (s.n - 756) // 3, "1h": s.n // 2, "4h": s.n // 2, "1d": 756 + (s.n - 756) // 3}[tf]
        pas = {"15m": 96, "1h": 24, "4h": 6, "1d": 5}[tf]
        inter = score_macro(actif, macro, s.t) if macro is not None else np.zeros(s.n)
        rsi = None
        for sens in (1, -1):
            en = s.entrees(s.P, sens, 756)
            tr = [s.trades(s.P, en, sens, r) for r in REGLES]
            cache = {}

            def examen(i):
                T = i // pas * pas
                if T not in cache:
                    cache[T] = porte(tr, T, tf) if len(en) else None
                return cache[T]
            for x, i in enumerate(en):
                if i < T0:
                    continue
                e = examen(i)
                base = s.trades(s.P, [i], sens, ("atr", 2.0, 4.0, False, None))
                if e is not None:
                    R, K, V = tr[e[1]]
                    ordres.append(("V1" if e[0] else "refus", ticker, tf, sens, int(s.t[i]), int(s.t[K[x]]), float(R[x]), e[3], e[4], e[2], e[5]))
                ordres.append(("V2", ticker, tf, sens, int(s.t[i]), int(s.t[base[1][0]]), float(base[0][0]), 0, 0, 0, 0))
                # ---- C : traits au moment du signal
                if d1 is not None:
                    k = np.searchsorted(d1.t, s.t[i], side="right") - 1
                    if k > 260:
                        px = s.C[i]
                        fen = s.A[max(0, i - 250):i + 1] / s.C[max(0, i - 250):i + 1]
                        traits.append((tf, sens, int(s.t[i]), float(base[0][0]), vu(P1d, s.t[i]) * sens, vu(P4, s.t[i]) * sens,
                                       np.sign(px - mm200[k]) * sens, np.sign(px - mm50[k]) * sens, np.sign(m12[k]) * sens,
                                       np.sign(m3[k]) * sens, float((fen < fen[-1]).mean()), abs(float(s.score[i])),
                                       (s.t[i] // 60) % 24, float(s.t[i] >= milieu), actif.categorie))
            # V0 : l'appli actuelle (score avec macro, ordre dès que l'examen est réussi, puis verrou)
            i, verrou, fin_verrou = T0, False, -1
            while i < s.n - 1 and len(en):
                w = s.poids(i // pas * pas)
                tot = w.sum()
                tech = float(s.pos[i] @ w / tot) if tot > 0 else 0.0
                nb = int((w > 0).sum())
                if nb < 3:
                    tech *= nb / 3
                sc = config.POIDS_TECHNIQUE * tech + config.POIDS_INTERMARCHE * inter[i]
                dec = 1 if sc >= 0.30 else -1 if sc <= -0.30 else 0
                if verrou:
                    if dec != sens and i >= fin_verrou + 4:
                        verrou = False
                elif dec == sens and int(((w > 0) & (s.pos[i] == sens)).sum()) >= 2:
                    e = examen(i)
                    if e is not None and e[0] and s.A[i] > 0:
                        R, K, V = s.trades(s.P, [i], sens, REGLES[e[1]])
                        ordres.append(("V0", ticker, tf, sens, int(s.t[i]), int(s.t[K[0]]), float(R[0]), e[3], e[4], e[2], e[5]))
                        verrou, fin_verrou = True, int(K[0])
                        i = int(K[0])
                i += 1
    return ticker, A, ordres, traits, {tf: s.n for tf, s in S.items()}, time.time() - t0


def un_par_marche(o):
    """Un seul ordre ouvert par marché, toutes échelles confondues (règle de l'appli)."""
    garde, fin = [], {}
    for x in o.sort_values("t").itertuples():
        if fin.get(x.ticker, 0) <= x.t:
            garde.append(x.Index)
            fin[x.ticker] = x.sortie
    return o.loc[garde]


def afficher(res):
    print("\n==== Bougies ====")
    for tk, _, _, _, n, dt in res:
        print(tk, n, f"{dt:.0f}s")
    A = {}
    for _, a, *_ in res:
        for k, (n, tot, g, w) in a.items():
            x = A.setdefault(k, [0, 0.0, 0, np.zeros(NS)])
            x[0] += n; x[1] += tot; x[2] += g; x[3] = x[3] + w
    print("\n==== A. Carte des avantages : R net moyen par trade, 1re moitié | 2e moitié (t hebdomadaire sur tout) ====")
    for tf in MIN_TF:
        print(f"\n--- {tf} ---\n{'méthode':26s}" + "".join(f"{x:>22s}" for x in NOMS_RA) + "   n")
        for q in range(13):
            cols, nb = [], 0
            for j in range(len(RA)):
                v = [[A.get((tf, q, s, j, m)) for s in (1, -1)] for m in (0, 1)]
                if any(x is None for y in v for x in y):
                    cols.append("-"); continue
                moy = [sum(x[1] for x in y) / max(1, sum(x[0] for x in y)) for y in v]
                w = sum(x[3] for y in v for x in y)
                nz = np.flatnonzero(w)
                w = w[nz[0]:nz[-1] + 1] if len(nz) else w
                t = w.mean() / w.std() * sqrt(len(w)) if w.std() > 0 else 0
                cols.append(f"{moy[0]:+.3f}|{moy[1]:+.3f}({t:+.1f})")
                nb = sum(x[0] for y in v for x in y)
            print(f"{(NOMS_STRAT + ['ENSEMBLE'])[q]:26s}" + "".join(f"{c:>22s}" for c in cols) + f"   {nb}")
        for s in (1, -1):
            v = [A.get((tf, 12, s, 1, m)) for m in (0, 1)]
            if all(v):
                print(f"   ensemble 2/4 {'achats' if s > 0 else 'ventes'} : {v[0][1]/max(1,v[0][0]):+.3f} | {v[1][1]/max(1,v[1][0]):+.3f}  (n={v[0][0]}+{v[1][0]})")
    o = pd.DataFrame([x for r in res for x in r[2]], columns=["v", "ticker", "tf", "sens", "t", "sortie", "R", "pro", "pf", "n", "prec"])
    print("\n==== B. Processus complet, hors échantillon ====")
    for v, nom in (("V0", "V0 appli actuelle (macro, ordre dès validé)"), ("V1", "V1 alignée sur les tests, examen réussi"),
                   ("refus", "signaux refusés par l'examen"), ("V2", "V2 tous les signaux, stop 2 / objectif 4")):
        x = o[o.v == v]
        print("\n" + ligne(nom, bilan(x.R, x.t)))
        for tf in MIN_TF:
            y = x[x.tf == tf]
            if len(y):
                mois = (y.t.max() - y.t.min()) / 1440 / 30.4
                print(ligne(f"   {tf} ({len(y)/max(mois,.1):.0f}/mois)", bilan(y.R, y.t)))
                for s in (1, -1):
                    z = y[y.sens == s]
                    print(ligne(f"        {'achats' if s > 0 else 'ventes'}", bilan(z.R, z.t)))
        z = x[x.tf.isin(["15m", "1h", "4h"])]
        z = un_par_marche(z)
        print(ligne("   -> 15m+1h+4h, un ordre par marché", bilan(z.R, z.t)))
        z = x[x.tf.isin(["1h", "4h"])]
        z = un_par_marche(z)
        print(ligne("   -> 1h+4h, un ordre par marché", bilan(z.R, z.t)))
    x = o[(o.v == "V1") | (o.v == "refus")]
    print("\nL'examen prédit-il l'avenir ? (R moyen des trades suivants selon la note passée)")
    for tf in MIN_TF:
        y = x[x.tf == tf]
        for lo, hi in ((0, .5), (.5, .8), (.8, .95), (.95, .99), (.99, 1.01)):
            z = y[(y.pro >= lo) & (y.pro < hi)]
            print(ligne(f"   {tf} fiabilité passée {lo:.2f}-{hi:.2f}", bilan(z.R, z.t)))
    c = pd.DataFrame([x for r in res for x in r[3]], columns=["tf", "sens", "t", "R", "p1d", "p4h", "mm200", "mm50", "m12", "m3", "vol", "force", "h", "moitie", "cat"])
    print("\n==== C. Ce qui distingue les trades (signal d'ensemble, stop 2 / objectif 4) : 1re | 2e moitié ====")
    c["vol3"] = pd.cut(c.vol, [-.01, .33, .66, 1.01], labels=["calme", "moyen", "agité"])
    c["force3"] = pd.cut(c.force, [0, .4, .6, 1.01], labels=["faible", "moyen", "fort"])
    c["h6"] = (c.h // 4) * 4
    for tf in MIN_TF:
        y = c[c.tf == tf]
        if not len(y):
            continue
        print(f"\n--- {tf} ---")
        for col in ("p1d", "p4h", "mm200", "mm50", "m12", "m3", "vol3", "force3", "h6", "cat", "sens"):
            for val, g in y.groupby(col, observed=True):
                a, b = g[g.moitie == 0], g[g.moitie == 1]
                bt = bilan(g.R, g.t)
                print(f"   {col:7s} {str(val):18s} n={len(g):5d}  {a.R.mean() if len(a) else 0:+.3f} | {b.R.mean() if len(b) else 0:+.3f}   t={bt['t']:+.2f}")


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:         # essai du code sur des prix fabriqués (aucune conclusion possible)
        rng = np.random.default_rng(0)

        def faux(a):
            def f(n, pas):
                c = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
                o = np.r_[c[0], c[:-1]]
                h, b = np.maximum(o, c) * (1 + abs(rng.normal(0, .001, n))), np.minimum(o, c) * (1 - abs(rng.normal(0, .001, n)))
                return pd.DataFrame({"Open": o, "High": h, "Low": b, "Close": c, "Volume": 1.0}, pd.date_range(end="2026-12-21", periods=n, freq=pas))
            return f(9000, "15min"), f(9000, "1h"), f(2500, "1D")
        dfs, macro = charger_tout(faux), None
        choix = [a.ticker for a in config.ACTIFS][:4]
    else:
        dfs, macro = charger_tout(), contexte_macro()
        choix = [a.ticker for a in config.ACTIFS]
    print(f"données : {len(dfs)} séries en {time.time()-t0:.0f} s")
    taches = [(tk, {tf: dfs[(tk, tf)] for tf in MIN_TF if (tk, tf) in dfs}, macro) for tk in choix]
    taches.sort(key=lambda x: -sum(len(d) for d in x[1].values()))
    with Pool(4) as p:
        res = p.map(travailler, [x for x in taches if x[1]], chunksize=1)
    afficher(res)
    print(f"\nterminé en {time.time()-t0:.0f} s")
