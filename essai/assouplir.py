"""Essai provisoire : assouplir un peu les règles pour avoir plus d'ordres. Combien d'ordres en plus, et que valent ceux qui s'ajoutent ? La règle « jamais contre la tendance longue » reste partout.
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres

JOURS, T200 = 548, "bon côté de la MM200"
ex = lambda pro, pf, n, pro15, n15, **k: dict(pro=pro, pf=pf, n=n, pro15=pro15, n15=n15, **k)
V = {"actuel": {},
     # tout l'examen, de plus en plus souple
     "examen 93": ex(.93, 1.3, 18, .95, 25), "examen 90": ex(.90, 1.2, 15, .92, 20), "examen 87": ex(.87, 1.2, 15, .90, 20), "examen 85": ex(.85, 1.15, 15, .88, 20), "examen 80": ex(.80, 1.1, 15, .85, 20),
     # une seule règle à la fois
     "fiabilite 90": dict(pro=.90, pro15=.92), "fiabilite 85": dict(pro=.85, pro15=.88), "gains/pertes 1,2": dict(pf=1.2), "15 essais": dict(n=15, n15=20), "10 essais": dict(n=10, n15=15),
     "une seule methode": dict(methodes=1), "echelle longue contraire permise": dict(contre=False), "sans pause": dict(pause=False), "volatilite permise": dict(vol=False), "recent perdant permis": dict(recent=False),
     "plusieurs ordres par marche": dict(un=False), "meme sens repris": dict(verrou=False), "sans filtre bitcoin": dict(btc=False),
     # examen souple, mais plus exigeant ailleurs
     "examen 90, 3 methodes": ex(.90, 1.2, 15, .92, 20, methodes=3), "examen 85, 3 methodes": ex(.85, 1.15, 15, .88, 20, methodes=3), "examen 80, 4 methodes": ex(.80, 1.1, 15, .85, 20, methodes=4),
     "examen 90, sans 15 min": ex(.90, 1.2, 15, .92, 20, tfs=("1h", "4h")), "examen 85, sans 15 min": ex(.85, 1.15, 15, .88, 20, tfs=("1h", "4h")),
     "examen 90, plusieurs ordres": ex(.90, 1.2, 15, .92, 20, un=False), "examen 90, volatilite permise": ex(.90, 1.2, 15, .92, 20, vol=False)}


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
