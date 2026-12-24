"""Essai provisoire : chaque confirmation comparée sur le même marché (avec et sans), puis les ordres de l'appli selon ce qui était réuni au moment d'entrer.
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres
from confirmation import SANS, STOPS, signaux


def meme_marche(d, nom, mini=8):
    """Écart moyen de R avec la confirmation, marché par marché (pondéré par le nombre d'entrées confirmées), son erreur (en retirant un marché à la fois), et la part de marchés améliorés."""
    x, b = d[d.conf == nom].groupby("ticker").R.agg(["mean", "count"]), d[d.conf == SANS].groupby("ticker").R.mean()
    x = x[x["count"] >= mini * len(STOPS)]
    if len(x) < 4:
        return None
    e, w = (x["mean"] - b.reindex(x.index)).to_numpy(), x["count"].to_numpy(float)
    m = (e * w).sum() / w.sum()
    un = np.array([(np.delete(e, i) * np.delete(w, i)).sum() / np.delete(w, i).sum() for i in range(len(e))])
    k = len(e)
    return m, np.sqrt((k - 1) / k * ((un - un.mean()) ** 2).sum()), (e > 0).mean(), k, w.sum() / len(STOPS)


def lancer(TOUS, t0):
    jours = 548
    with Pool(4) as p:
        L = pd.DataFrame([x for l in p.imap_unordered(signaux, TOUS, chunksize=1) for x in l], columns=["tf", "conf", "t", "R", "attente", "nombre", "ticker"])
        noms = [n for n in dict.fromkeys(L.conf) if n != SANS]
        print(f"\n===== A. avec et sans confirmation, sur le même marché ({time.time() - t0:.0f} s)")
        for tf in ("15m", "1h", "4h", "1d"):
            d = L[L.tf == tf]
            m = d[d.conf == SANS].t.median()
            for nom in noms:
                r = meme_marche(d, nom)
                if r:
                    a, b = meme_marche(d[d.t < m], nom, 4), meme_marche(d[d.t >= m], nom, 4)
                    print(f"  {tf:4s} {nom:40s} n={r[4]:6.0f} écart={r[0]:+.3f} R (± {r[1]:.3f}) marchés améliorés {100 * r[2]:3.0f}% sur {r[3]:2d}  moitiés [{a[0] if a else np.nan:+.3f} | {b[0] if b else np.nan:+.3f}]")
        res = p.map(ordres.un_marche, [(a, {"base": {}, "large": dict(pro=.90, pf=1.2, n=15, pro15=.92, n15=20)}, jours) for a in TOUS], chunksize=1)
    for titre in ("base", "large"):
        d = pd.DataFrame([o for r in res for o in r.get(titre, [])], columns=ordres.COL)
        print(f"\n===== B. {titre} : {len(d)} ordres, selon ce qui était réuni ({time.time() - t0:.0f} s)")
        dire = lambda nom, x: print(f"  {titre} | {nom:48s} | n={len(x):4d} | gagnants={100 * (x.R > 0).mean() if len(x) else 0:5.1f}% | somme={x.R.sum():+8.2f}")
        dire("tous", d)
        for a, b in ((2, 2), (3, 3), (4, 5), (6, 12)):
            dire(f"méthodes d'accord : {a} à {b}", d[(d.methodes >= a) & (d.methodes <= b)])
        for a, b in ((0, 4), (5, 6), (7, 10)):
            dire(f"signes réunis : {a} à {b} sur 10", d[(d.signes >= a) & (d.signes <= b)])
        for s in ordres.SUIVIS:
            dire("avec : " + s, d[d[s]])
            dire("sans : " + s, d[~d[s]])
        for nom, m in (("mise d'aujourd'hui", d.mise), ("mise entière si 4 méthodes ou plus, sinon moitié", np.where(d.methodes >= 4, 1., .5)), ("mise entière si 7 signes ou plus, sinon moitié", np.where(d.signes >= 7, 1., .5)), ("toujours moitié", .5)):
            m = pd.Series(m, d.index)
            print(f"  {titre} | mise : {nom:48s} | risque engagé={m.sum():6.1f} | résultat={(d.R * m).sum():+7.2f} | par unité risquée={(d.R * m).sum() / max(m.sum(), 1e-9):+.3f}")
    print(f"terminé en {time.time() - t0:.0f} s")
