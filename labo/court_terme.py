"""Laboratoire 6 : ordres courts (1 h, 4 h) alignés sur leurs tests. Les garde-fous de l'appli aident-ils vraiment ?"""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

from commun import REGLES, Serie, charger_tout, config
from final import juger
from simuler import porte


def un(arg):
    tk, dfs = arg
    a = next(x for x in config.ACTIFS if x.ticker == tk)
    S = {tf: Serie(a, tf, d) for tf, d in dfs.items()}
    out = []
    for tf in ("1h", "4h"):
        if tf not in S:
            continue
        s, T0, pas = S[tf], S[tf].n // 2, {"1h": 24, "4h": 6}[tf]
        longs = [S[x] for x in (("4h", "1d") if tf == "1h" else ("1d",)) if x in S]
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
                w = s.poids(i)
                nb = int(((w > 0) & (s.pos[i] == sens)).sum())
                contre = any(q.P[np.searchsorted(q.t, s.t[i], side="right") - 1] == -sens for q in longs)
                accord = any(q.P[np.searchsorted(q.t, s.t[i], side="right") - 1] == sens for q in longs)
                d = S.get("1d")
                k = np.searchsorted(d.t, s.t[i], side="right") - 1 if d else -1
                mm = d.C[max(0, k - 199):k + 1].mean() if k > 200 else np.nan
                R, K, V = tr[e[1]]
                out.append((tf, a.categorie, tk, sens, int(s.t[i]), int(s.t[K[x]]), float(R[x]), e[3], e[4], e[2], e[5], nb, contre, accord, bool(s.C[i] > mm)))
    return pd.DataFrame(out, columns=["tf", "cat", "ticker", "sens", "t", "sortie", "R", "pro", "pf", "n", "prec", "nb", "contre", "accord", "mm200"])


if __name__ == "__main__":
    t0 = time.time()
    dfs = charger_tout()
    with Pool(4) as p:
        d = pd.concat(p.map(un, [(a.ticker, {tf: dfs[(a.ticker, tf)] for tf in ("1h", "4h", "1d") if (a.ticker, tf) in dfs}) for a in config.ACTIFS], chunksize=1)).reset_index(drop=True)
    for seuil in (.95, .99):
        a = d[(d.sens > 0) & (d.pro >= seuil)]
        print(f"\n--- achats, fiabilité >= {seuil}")
        juger(a, "sans garde-fou")
        for nom, q in (("au moins 2 méthodes d'accord", a.nb >= 2), ("au moins 3 méthodes d'accord", a.nb >= 3), ("pas contredit par une échelle longue", ~a.contre),
                       ("confirmé par une échelle longue", a.accord), ("au-dessus de la moyenne 200 jours", a.mm200), ("2 méthodes + pas contredit", (a.nb >= 2) & ~a.contre),
                       ("sans crypto", a.cat != "Crypto"), ("métaux précieux", a.cat == "Métaux précieux"), ("examen à l'aveugle >= 75 %", a.prec >= .75), ("2 mois sans", a.t < a.t.max() - 60 * 1440)):
            if q.sum() > 5:
                juger(a[q], "   " + nom, detail=False)
    print(f"\nterminé en {time.time()-t0:.0f} s")
