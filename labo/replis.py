"""Laboratoire 10 : acheter le REPLI d'une grande action en tendance haussière, sortir au rebond. Plus d'ordres, plus souvent gagnants ?

Signal à la clôture, achat à l'ouverture suivante, sortie à l'ouverture qui suit le rebond (faisable par un particulier prévenu par
une notification vers 15 h 45), stop à 3 ATR surveillé en séance, écarts d'ouverture compris. Univers : les plus échangées du jour."""
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

from actions import INDICES, LARGE, telecharger
from trading import indicateurs as ind
from trading import tendance


@njit(cache=True)
def rejouer(O, H, L, C, A, S, X, limite, kstop, duree, repli):
    """S : signal à la clôture i ; X : condition de sortie à la clôture. repli > 0 : ordre à cours limité à C - repli*ATR, valable 1 jour."""
    n = len(C); out = []
    i = 0
    while i < n - 2:
        if not S[i] or not A[i] > 0:
            i += 1; continue
        e = O[i + 1]
        if repli > 0:
            lim = C[i] - repli * A[i]
            if L[i + 1] > lim:
                i += 1; continue
            e = min(O[i + 1], lim)
        d = kstop * A[i]; stop = e - d
        k = i + 1; s = np.nan
        while True:
            if L[k] <= stop:
                s = min(O[k], stop) if k > i + 1 else stop
                break
            if k == n - 1:
                s = C[k]; break
            if X[k] or k - i >= duree:
                k += 1; s = O[k]; break
            k += 1
        out.append((i, k, e, d, s))
        i = k
    return out


def rsi2(c):
    return ind.rsi(c, 2)


def trades(S, F, cout, signal, sortie, kstop=3.0, duree=10, repli=0.0, elig=None, tri=None):
    tous = []
    for t, d in S.items():
        c = d["Close"]
        s = signal(d) & (c > c.rolling(200).mean())
        if elig is not None:
            s &= elig[t].reindex(d.index).fillna(False).astype(bool)
        x = sortie(d)
        o = d["Open"].to_numpy(float); C = c.to_numpy(float); o = np.where(np.isfinite(o) & (o > 0), o, C)
        q = (tri(d) if tri else rsi2(c)).to_numpy(float)
        for i, k, e, dd, sx in rejouer(o, d["High"].to_numpy(float), d["Low"].to_numpy(float), C, np.nan_to_num(ind.atr(d).to_numpy(float)), s.to_numpy(bool), x.to_numpy(bool), 0, kstop, duree, repli):
            g = (sx - e) / e - 2 * cout
            tous.append({"signal": d.index[i], "fin": d.index[k], "entree": e, "distance": dd, "r": g * e / dd, "g": g, "ouvert": False, "jours": (d.index[k] - d.index[i + 1]).days,
                         "ticker": t, "famille": F, "rang": q[i], "stop": 0})
    return tous


def montrer(titre, tous, places=4, detail=False):
    tendance.MAX_POSITIONS = tendance.MAX_FAMILLE = places
    pris, courbe = tendance.portefeuille(tous)
    b = tendance.bilan(pris, courbe)
    if b is None:
        print(f"{titre:70s} trop peu"); return pris
    q = sorted(pris, key=lambda x: x["signal"]); m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    print(f"{titre:70s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} R ({np.mean([x['g'] for x in pris])*100:+.2f} %) [{h[0]:+.3f}|{h[1]:+.3f}] t={b['t']:+.2f} "
          f"{b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% {b['duree_jours']:.0f}j | 12 mois {b['r12']:+.1f}/{b['n12']} 36 mois {b['r36']:+.1f}/{b['n36']}")
    if detail:
        print("      " + " ".join(f"{str(x['an'])[2:]}:{x['r']:+.0f}/{x['n']}" for x in b["par_an"]))
    return pris


mm = lambda c, n: c.rolling(n).mean()
SIG = {"RSI2<10": lambda d: rsi2(d["Close"]) < 10, "RSI2<5": lambda d: rsi2(d["Close"]) < 5, "RSI2<2": lambda d: rsi2(d["Close"]) < 2,
       "plus bas 7 j": lambda d: d["Close"] <= d["Close"].rolling(7).min(), "plus bas 10 j": lambda d: d["Close"] <= d["Close"].rolling(10).min(),
       "3 baisses + RSI2<10": lambda d: (d["Close"].diff() < 0).rolling(3).sum().eq(3) & (rsi2(d["Close"]) < 10),
       "RSI2<10 et clôture en bas": lambda d: (rsi2(d["Close"]) < 10) & ((d["Close"] - d["Low"]) / (d["High"] - d["Low"]).replace(0, np.nan) < .25)}
SOR = {"clôture > MM5": lambda d: d["Close"] > mm(d["Close"], 5), "RSI2>65": lambda d: rsi2(d["Close"]) > 65, "RSI2>90": lambda d: rsi2(d["Close"]) > 90,
       "plus haut de la veille": lambda d: d["Close"] > d["High"].shift(1), "MM10": lambda d: d["Close"] > mm(d["Close"], 10)}

if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0); act = {}
        for t in LARGE[:60]:
            c = 100 * np.exp(np.cumsum(rng.normal(.0002, .015, 3200))); o = np.r_[c[0], c[:-1]]
            act[t] = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": rng.uniform(1, 100)}, pd.bdate_range(end="2026-12-20", periods=3200))
        ix = {k: act[t] for k, t in zip(INDICES, LARGE)}
    else:
        act = {t: d.iloc[:-1] for t, d in telecharger(LARGE).items()}
        ix = {t: d.iloc[:-1] for t, d in telecharger(["^GSPC", "^NDX", "^GDAXI", "^FCHI"] + list(INDICES)).items()}
    dv = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in act.items()}).sort_index().ffill(limit=6)
    rd = dv.rank(axis=1, ascending=False)
    fo = pd.DataFrame({t: tendance.force(d) for t, d in act.items()}).sort_index().ffill(limit=6)
    print(f"{len(act)} actions en {time.time()-t0:.0f} s")
    C = 0.0012
    print("\n--- Signal × sortie : 50 plus échangées, 4 places, les plus survendues d'abord ---")
    for ns, s in SIG.items():
        for nx, x in SOR.items():
            montrer(f"{ns} → {nx}", trades(act, "Actions", C, s, x, elig=rd <= 50))
    print("\n--- Univers (RSI2<5 → clôture > MM5) ---")
    base = lambda **k: trades(act, "Actions", k.pop("cout", C), SIG["RSI2<5"], SOR["clôture > MM5"], **k)
    for K in (20, 30, 50, 80):
        montrer(f"{K} plus échangées", base(elig=rd <= K), detail=True)
    f2 = fo.where(rd <= 50); r2 = f2.rank(axis=1, ascending=False)
    for nb in (10, 20, 30):
        montrer(f"50 plus échangées ET parmi les {nb} plus fortes", base(elig=r2 <= nb), detail=nb == 20)
    print("\n--- Stop, durée, ordre à cours limité, frais ---")
    for ks in (1.5, 2.0, 3.0, 5.0):
        montrer(f"stop {ks} ATR", base(elig=rd <= 50, kstop=ks))
    for du in (5, 10, 20):
        montrer(f"durée max {du} jours", base(elig=rd <= 50, duree=du))
    for rp in (0.25, 0.5, 1.0):
        montrer(f"achat à cours limité {rp} ATR plus bas", base(elig=rd <= 50, repli=rp), detail=rp == .5)
    for c in (0.0, 0.0006, 0.0012, 0.002):
        montrer(f"frais {c*2*100:.2f} % aller-retour", base(elig=rd <= 50, cout=c))
    for p in (1, 2, 3, 6, 10):
        montrer(f"{p} places", base(elig=rd <= 50), places=p)
    print("\n--- Indices (frais 0,06 % aller-retour, sans frais de nuit) ---")
    for ns in ("RSI2<10", "RSI2<5", "plus bas 7 j"):
        for nx in ("clôture > MM5", "RSI2>65"):
            montrer(f"indices : {ns} → {nx}", trades(ix, "Indices", 0.0003, SIG[ns], SOR[nx]), detail=ns == "RSI2<5")
    print(f"\nterminé en {time.time()-t0:.0f} s")
