"""Laboratoire 11 : la règle des ordres courts (achat, fiabilité >= 99 %, au-dessus de la moyenne 200 jours) sur des actions
qu'elle n'a JAMAIS vues : elle a été trouvée sur 20 autres marchés. C'est le vrai test de sa solidité."""
import sys
import time
from multiprocessing import Pool
from types import SimpleNamespace

import numpy as np
import pandas as pd

from actions import LARGE, telecharger
from commun import REGLES, Serie, config, donnees
from final import juger
from simuler import porte

COUT = 0.0012          # par passage : 0,24 % aller-retour (prudent pour une grande action)


def un(arg):
    tk, h1, j = arg
    a = SimpleNamespace(ticker=tk, categorie="Actions")
    out = []
    S = {}
    for tf, d in (("1h", h1), ("4h", donnees.en_4h(h1))):
        d = d.iloc[:-1]
        if len(d) > 1000:
            s = Serie(a, tf, d)
            s.fin = 0.0                    # levier 1:1 : pas de frais de nuit sur les actions
            S[tf] = s
    dj, C = j.index.values.astype("datetime64[m]").astype(np.int64) + 22 * 60, j["Close"].to_numpy(float)
    mm = j["Close"].rolling(200).mean().to_numpy(float)
    for tf, s in S.items():
        T0, pas = s.n // 2, {"1h": 24, "4h": 6}[tf]
        for sens in (1, -1):
            en = s.entrees(s.P, sens, 756)
            if not len(en):
                continue
            tr = [s.trades(s.P, en, sens, r) for r in REGLES]
            cache = {}
            for x, i in enumerate(en):
                if i < T0:
                    continue
                T = i // pas * pas
                if T not in cache:
                    cache[T] = porte(tr, T, tf)
                e = cache[T]
                if e is None or not e[0]:
                    continue
                k = np.searchsorted(dj, s.t[i], side="right") - 1
                R, K, V = tr[e[1]]
                out.append((tf, "Actions", tk, sens, int(s.t[i]), int(s.t[K[x]]), float(R[x]), e[3], e[4], e[2], e[5], bool(k > 200 and s.C[i] > mm[k]), k))
    return out


if __name__ == "__main__":
    t0 = time.time()
    config.cout = lambda t: COUT
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0); J, H = {}, {}
        for t in LARGE[:12]:
            for D, n, f in ((J, 3200, "1D"), (H, 3500, "1h")):
                c = 100 * np.exp(np.cumsum(rng.normal(.0001, .006, n))); o = np.r_[c[0], c[:-1]]
                D[t] = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.002, "Low": np.minimum(o, c) * .998, "Close": c, "Volume": 1.0}, pd.date_range(end="2026-12-20", periods=n, freq=f))
    else:
        import yfinance as yf
        J = telecharger(LARGE)
        d = yf.download(LARGE, period="729d", interval="60m", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        d.index = d.index.tz_convert("UTC")
        H = {}
        for t in LARGE:
            try:
                x = donnees._normaliser(d[t].dropna(how="all"))
                if len(x) > 1500 and t in J:
                    H[t] = x
            except Exception:
                pass
    print(f"{len(H)} actions en 1 h ({np.median([len(x) for x in H.values()]):.0f} bougies) en {time.time()-t0:.0f} s")
    dv = pd.DataFrame({t: (x["Close"] * x["Volume"]).rolling(60, min_periods=40).mean() for t, x in J.items()}).sort_index().ffill(limit=6)
    rd = dv.rank(axis=1, ascending=False)
    with Pool(4) as p:
        l = [x for r in p.map(un, [(t, H[t], J[t]) for t in H], chunksize=2) for x in r]
    d = pd.DataFrame(l, columns=["tf", "cat", "ticker", "sens", "t", "sortie", "R", "pro", "pf", "n", "prec", "mm200", "k"])
    d["rang"] = [rd[t].asof(pd.Timestamp(m, unit="m")) for t, m in zip(d.ticker, d.t)]
    for nom, base in (("TOUTES les actions", d), ("les 50 plus échangées du jour", d[d.rang <= 50]), ("les 30 plus échangées du jour", d[d.rang <= 30])):
        print(f"\n--- {nom} ---")
        for sens, ns in ((1, "achats"), (-1, "ventes")):
            for seuil in (.95, .97, .99, .995):
                q = base[(base.sens == sens) & (base.pro >= seuil)]
                if len(q) > 5:
                    juger(q, f"{ns}, fiabilité >= {seuil}", detail=False)
                    if q.mm200.sum() > 5 and sens > 0:
                        juger(q[q.mm200], "      et au-dessus de la moyenne 200 jours", detail=seuil == .99)
    for tf in ("1h", "4h"):
        q = d[(d.sens > 0) & (d.pro >= .99) & d.mm200 & (d.tf == tf)]
        if len(q) > 5:
            juger(q, f"achats >= 0.99, au-dessus de la moyenne, {tf}", detail=False)
    print(f"\nterminé en {time.time()-t0:.0f} s")
