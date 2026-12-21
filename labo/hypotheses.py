"""Laboratoire 2 : stratégies ayant une raison économique documentée, par famille de marchés.

Découverte = 60 % premiers du temps ; confirmation = 40 % derniers. On choisit sur la première, on juge sur la seconde."""
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd
from numba import njit

from commun import FIN_DEFAUT, FINANCEMENT, MIN_TF, bilan, charger_tout, config, ind

INF = 1e9


@njit(cache=True)
def jouer(O, H, L, C, A, ent, sor, sens, k_sl, k_tp, trail, tmax):
    """Une position à la fois. Entrée à la clôture du signal ; stop initial (ou suiveur), objectif, sortie sur signal ou durée."""
    n = len(C)
    I, K, R, D = np.empty(n, np.int64), np.empty(n, np.int64), np.empty(n), np.empty(n)
    m = 0
    i = 0
    while i < n - 1:
        if not ent[i] or not A[i] > 0:
            i += 1
            continue
        e, d = C[i], k_sl * A[i]
        sl, tp, ext = e - sens * d, e + sens * k_tp * A[i], C[i]
        k = i + 1
        r = 0.0
        while True:
            if sens > 0:
                if L[k] <= sl:
                    r = (min(O[k], sl) - e) / d; break
                if H[k] >= tp:
                    r = (max(O[k], tp) - e) / d; break
                ext = max(ext, H[k])
            else:
                if H[k] >= sl:
                    r = (e - max(O[k], sl)) / d; break
                if L[k] <= tp:
                    r = (e - min(O[k], tp)) / d; break
                ext = min(ext, L[k])
            if sor[k] or k - i >= tmax or k == n - 1:
                r = sens * (C[k] - e) / d; break
            if trail > 0:
                s2 = ext - sens * trail * A[k]
                sl = max(sl, s2) if sens > 0 else min(sl, s2)
            k += 1
        I[m], K[m], R[m], D[m] = i, k, r, d
        m += 1
        i = k
    return I[:m], K[:m], R[:m], D[:m]


def reglages(df, tf):
    """nom -> (entrée achat, sortie achat, entrée vente, sortie vente, stop ATR, objectif ATR, suiveur ATR, durée max)"""
    c, h, l, o = df["Close"], df["High"], df["Low"], df["Open"]
    m5, m10, m20, m50, m100, m200 = (c.rolling(n).mean() for n in (5, 10, 20, 50, 100, 200))
    r2 = ind.rsi(c, 2)
    ibs = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    non = pd.Series(False, df.index)
    croise = lambda x: x & ~x.shift(1, fill_value=False)
    S = {}
    for s in (5, 10, 20):
        S[f"creux RSI2<{s}, sortie MM5"] = ((r2 < s) & (c > m200), c > m5, (r2 > 100 - s) & (c < m200), c < m5, 3, INF, 0, 10)
    S["creux RSI2<10, stop 2"] = ((r2 < 10) & (c > m200), c > m5, (r2 > 90) & (c < m200), c < m5, 2, INF, 0, 10)
    S["creux RSI2<10 sans filtre"] = (r2 < 10, c > m5, r2 > 90, c < m5, 3, INF, 0, 10)
    S["creux IBS<0,2"] = ((ibs < .2) & (c > m200), c > h.shift(1), (ibs > .8) & (c < m200), c < l.shift(1), 3, INF, 0, 5)
    S["double 7"] = ((c <= c.rolling(7).min()) & (c > m200), c >= c.rolling(7).max(), (c >= c.rolling(7).max()) & (c < m200), c <= c.rolling(7).min(), 3, INF, 0, 15)
    b3 = (c < c.shift(1)) & (c.shift(1) < c.shift(2)) & (c.shift(2) < c.shift(3))
    h3 = (c > c.shift(1)) & (c.shift(1) > c.shift(2)) & (c.shift(2) > c.shift(3))
    S["3 baisses de suite"] = (b3 & (c > m200), c > c.shift(1), h3 & (c < m200), c < c.shift(1), 3, INF, 0, 5)
    for a, b in ((20, 10), (55, 20), (100, 50)):
        S[f"cassure {a}/{b}"] = (croise(c > h.rolling(a).max().shift(1)), c < l.rolling(b).min().shift(1),
                                 croise(c < l.rolling(a).min().shift(1)), c > h.rolling(b).max().shift(1), 2, INF, 0, 10 ** 6)
    S["cassure 20, suiveur 3"] = (croise(c > h.rolling(20).max().shift(1)), non, croise(c < l.rolling(20).min().shift(1)), non, 3, INF, 3, 10 ** 6)
    S["cassure 55, suiveur 4"] = (croise(c > h.rolling(55).max().shift(1)), non, croise(c < l.rolling(55).min().shift(1)), non, 4, INF, 4, 10 ** 6)
    S["cassure 20 + tendance, suiveur 3"] = (croise(c > h.rolling(20).max().shift(1)) & (m50 > m200), non, croise(c < l.rolling(20).min().shift(1)) & (m50 < m200), non, 3, INF, 3, 10 ** 6)
    larg = (4 * c.rolling(20).std() / m20)
    serre = (larg <= larg.rolling(120, min_periods=60).quantile(.25)).shift(1, fill_value=False)
    S["cassure 20 après calme, suiveur 3"] = (croise(c > h.rolling(20).max().shift(1)) & serre, non, croise(c < l.rolling(20).min().shift(1)) & serre, non, 3, INF, 3, 10 ** 6)
    for a, b in ((10, 50), (20, 100), (50, 200)):
        x, y = c.rolling(a).mean(), c.rolling(b).mean()
        S[f"moyennes {a}/{b}"] = (croise(x > y), x < y, croise(x < y), x > y, 3, INF, 0, 10 ** 6)
    for q in (63, 126, 252):
        x = c / c.shift(q) - 1
        S[f"élan {q}"] = (croise(x > 0), x < 0, croise(x < 0), x > 0, 3, INF, 0, 10 ** 6)
    repli = (c > m50) & (m50 > m200) & (l <= m20) & (c > m20) & (c > o)
    repv = (c < m50) & (m50 < m200) & (h >= m20) & (c < m20) & (c < o)
    S["repli sur MM20 en tendance, suiveur 3"] = (repli, non, repv, non, 3, INF, 3, 10 ** 6)
    S["repli sur MM20 en tendance, 2/4"] = (repli, non, repv, non, 2, 4, 0, 10 ** 6)
    if tf == "1d":
        j = pd.Series(df.index, df.index)
        reste = j.groupby([j.dt.year, j.dt.month]).transform("size") - j.groupby([j.dt.year, j.dt.month]).cumcount() - 1
        rang = j.groupby([j.dt.year, j.dt.month]).cumcount() + 1
        S["fin de mois (J-4 à J+3)"] = ((reste == 4), (rang == 3), non, non, 3, INF, 0, 9)
        S["fin de mois + tendance"] = ((reste == 4) & (c > m200), (rang == 3), non, non, 3, INF, 0, 9)
    return S


def travailler(arg):
    (tk, tf), df = arg
    a = next(x for x in config.ACTIFS if x.ticker == tk)
    O, H, L, C = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    O = np.where(np.isfinite(O), O, C)
    A = np.nan_to_num(ind.atr(df).to_numpy(float))
    t = df.index.values.astype("datetime64[m]").astype(np.int64) + MIN_TF[tf]
    cout, fin = config.cout(tk), FINANCEMENT.get(a.categorie, FIN_DEFAUT)
    out = []
    for nom, (ea, sa, ev, sv, ks, kt, tr, tm) in reglages(df, tf).items():
        for sens, e, s in ((1, ea, sa), (-1, ev, sv)):
            e, s = e.fillna(False).to_numpy(bool).copy(), s.fillna(False).to_numpy(bool)
            e[:260] = False
            I, K, R, D = jouer(O, H, L, C, A, e, s, sens, float(ks), float(kt), float(tr), int(tm))
            if len(I):
                R = R - (2 * cout + fin * (t[K] - t[I]) / 1440) * C[I] / D
                out.append(pd.DataFrame({"tf": tf, "cat": a.categorie, "ticker": tk, "nom": nom, "sens": sens, "t": t[I],
                                         "tk": t[K], "R": R, "x": (t[I] - t[260]) / (t[-1] - t[260])}))
    return pd.concat(out) if out else None


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(a):
            def f(n, pas):
                c = 100 * np.exp(np.cumsum(rng.normal(0, .01, n))); o = np.r_[c[0], c[:-1]]
                return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": 1.}, pd.date_range(end="2026-12-21", periods=n, freq=pas))
            return f(3000, "15min"), f(6000, "1h"), f(3000, "1D")
        dfs = charger_tout(faux)
    else:
        dfs = charger_tout()
    with Pool(4) as p:
        d = pd.concat([x for x in p.map(travailler, [(k, v) for k, v in dfs.items() if k[1] != "15m"], chunksize=1) if x is not None])
    cats = ["Indices actions", "Métaux précieux", "Métaux industriels", "Énergie", "Agricole", "Forex", "Crypto"]
    print(f"{len(d)} trades, {time.time()-t0:.0f} s. Case = R net moyen découverte | confirmation (t hebdo sur tout) n")
    for tf in ("1d", "4h", "1h"):
        for sens in (1, -1):
            print(f"\n==== {tf} {'ACHATS' if sens > 0 else 'VENTES'} ====\n{'':36s}" + "".join(f"{c[:20]:>30s}" for c in cats) + f"{'TOUS':>30s}")
            y = d[(d.tf == tf) & (d.sens == sens)]
            for nom in dict.fromkeys(y.nom):
                z = y[y.nom == nom]
                cell = []
                for c in cats + [None]:
                    w = z if c is None else z[z.cat == c]
                    if len(w) < 8:
                        cell.append("-"); continue
                    a, b = w[w.x < .6].R, w[w.x >= .6].R
                    cell.append(f"{a.mean() if len(a) else 0:+.2f}|{b.mean() if len(b) else 0:+.2f}({bilan(w.R, w.t)['t']:+.1f}) {len(w)}")
                print(f"{nom:36s}" + "".join(f"{c:>30s}" for c in cell))
    # par marché, pour les pistes principales
    print("\n==== Détail par marché (1d achats) ====")
    y = d[(d.tf == "1d") & (d.sens == 1)]
    for nom in ("creux RSI2<10, sortie MM5", "creux IBS<0,2", "double 7", "3 baisses de suite", "cassure 55, suiveur 4", "cassure 20, suiveur 3", "fin de mois (J-4 à J+3)", "moyennes 20/100"):
        print(nom)
        for tk, w in y[y.nom == nom].groupby("ticker"):
            b = bilan(w.R, w.t)
            print(f"   {tk:9s} n={b['n']:4d} gagnants={b['win']*100:4.0f}%  découverte {w[w.x<.6].R.mean():+.3f}  confirmation {w[w.x>=.6].R.mean():+.3f}  t={b['t']:+.2f}  durée {((w.tk-w.t)/1440).mean():.1f} j")
    print(f"\nterminé en {time.time()-t0:.0f} s")
