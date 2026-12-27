"""Essai provisoire : assouplir un peu les règles pour avoir plus d'ordres. Combien d'ordres en plus, et que valent ceux qui s'ajoutent ? La règle « jamais contre la tendance longue » reste partout.
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres

JOURS, T200 = 548, "bon côté de la MM200"
ex = lambda pro, pf, n, pro15, n15, **k: dict(pro=pro, pf=pf, n=n, pro15=pro15, n15=n15, **k)
N = lambda n, m: dict(n=n, n15=m)
V = {"actuel": {}, "8 essais": N(8, 12), "10 essais": N(10, 15), "12 essais": N(12, 18), "15 essais": N(15, 20), "contraire permise": dict(contre=False),
     "8 essais + contraire": dict(**N(8, 12), contre=False), "10 essais + contraire": dict(**N(10, 15), contre=False), "12 essais + contraire": dict(**N(12, 18), contre=False), "15 essais + contraire": dict(**N(15, 20), contre=False),
     "10 essais + plusieurs": dict(**N(10, 15), un=False), "10 essais + contraire + plusieurs": dict(**N(10, 15), contre=False, un=False),
     "10 essais + fiabilite 93": dict(**N(10, 15), pro=.93, pro15=.95), "10 essais + fiabilite 90": dict(**N(10, 15), pro=.90, pro15=.92), "10 essais + fiabilite 85": dict(**N(10, 15), pro=.85, pro15=.88),
     "10 essais + 3 methodes": dict(**N(10, 15), methodes=3), "10 essais + contraire + fiab 90": dict(**N(10, 15), contre=False, pro=.90, pro15=.92),
     "10 essais + contraire + fiab 85": dict(**N(10, 15), contre=False, pro=.85, pro15=.88)}


def lancer(TOUS, t0):
    with Pool(4) as p:
        res = p.map(ordres.un_marche, [(a, {k: {**v, "conf": T200} for k, v in V.items()}, JOURS) for a in TOUS], chunksize=1)
    base = None
    for nom in V:
        d = pd.DataFrame([o for r in res for o in r.get(nom, [])], columns=ordres.COL)
        cle = set(zip(d.ticker, d.tf, d.sens, d.t))
        if base is None:
            base = cle
        plus = d[[k not in base for k in zip(d.ticker, d.tf, d.sens, d.t)]]
        m = d.t.max() - JOURS * 720
        c = d.sort_values("sortie"); cum = (c.R * c.mise).cumsum(); creux = float((cum - cum.cummax().clip(lower=0)).min())
        f = lambda x: f"{len(x)};{int((x.R > 0).sum())};{x.R.sum():.2f}"
        print("RES|" + "|".join([nom, f(d), f(plus), f(d[d.t < m]), f(d[d.t >= m]), f"{(d.R * d.mise).sum():.2f};{creux:.2f}", *(f(d[d.tf == x]) for x in ("15m", "1h", "4h"))]))
    print(f"terminé en {time.time() - t0:.0f} s")
