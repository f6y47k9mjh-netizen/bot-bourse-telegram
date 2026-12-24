"""Essai provisoire : « jamais contre la tendance longue ». D'autres longueurs et d'autres façons de la mesurer donnent-elles la même chose ? Puis la règle posée sur les ordres de l'appli.
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres
import detail

LONGUEURS = (50, 100, 150, 200, 250, 300, 400)
NOMS = (*(f"prix et moyenne {n}" for n in LONGUEURS), "moyenne 200 et sa pente", "moyennes 50 et 200", "prix et moyenne 50 jours", "prix et moyenne 200 jours", "élan sur 3 mois", "élan sur 12 mois")
LARGE = dict(pro=.90, pf=1.2, n=15, pro15=.92, n15=20)
_confirmer = ordres.confirmer


def confirmer(S):
    """Ajoute les tendances à chaque série : oui pour un achat quand elle monte, oui pour une vente quand elle baisse. Tout est connu à la clôture de la bougie."""
    _confirmer(S)
    j = S.get("1d")
    for tf, s in S.items():
        if tf not in ordres.DESSUS:
            continue
        C = pd.Series(s.C)
        m = {n: C.rolling(n).mean() for n in LONGUEURS}
        x = {**{f"prix et moyenne {n}": C - m[n] for n in LONGUEURS}, "moyenne 200 et sa pente": m[200] - m[200].shift(20), "moyennes 50 et 200": m[50] - m[200]}
        if j is not None:
            D, k = pd.Series(j.C), np.maximum(np.searchsorted(j.t, s.t, side="right") - 1, 0)
            for nom, v in {"prix et moyenne 50 jours": D - D.rolling(50).mean(), "prix et moyenne 200 jours": D - D.rolling(200).mean(), "élan sur 3 mois": D - D.shift(63), "élan sur 12 mois": D - D.shift(252)}.items():
                x[nom] = pd.Series(v.to_numpy()[k])
        for nom in NOMS:
            v = x[nom].to_numpy(float) if nom in x else np.full(s.n, np.nan)
            s.conf[nom] = [v > 0, v < 0]
    return S


ordres.confirmer = confirmer
ordres.SUIVIS = NOMS
ordres.COL = [*ordres.COL[:18], *NOMS]


def lancer(TOUS, t0):
    detail.lancer(TOUS, t0)
    jours = 548
    V = {f"{t} | {nom or 'sans filtre'}": {**r, "conf": nom} for t, r in (("base", {}), ("large", LARGE)) for nom in (None, *NOMS)}
    with Pool(4) as p:
        res = p.map(ordres.un_marche, [(a, V, jours) for a in TOUS], chunksize=1)
    print(f"\n===== C. la règle posée sur les ordres de l'appli ({time.time() - t0:.0f} s)")
    for nom in V:
        d = pd.DataFrame([o for r in res for o in r.get(nom, [])], columns=ordres.COL)
        m = d.t.min() + (d.t.max() - d.t.min()) / 2 if len(d) else 0
        print(f"  filtre | {nom:40s} | n={len(d):4d} | gagnants={100 * (d.R > 0).mean() if len(d) else 0:5.1f}% | somme={d.R.sum():+8.2f} | moitiés={d.R[d.t < m].sum():+7.2f} {d.R[d.t >= m].sum():+7.2f} | mise={(d.R * d.mise).sum():+7.2f}")
    print(f"terminé en {time.time() - t0:.0f} s")
