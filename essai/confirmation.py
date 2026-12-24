"""Essai provisoire : attendre une confirmation (une grosse bougie dans le bon sens) avant d'entrer, est-ce que ça augmente les chances ?
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import pickle
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres
from commun import bilan as resume

CONF = {"sans confirmation": None, "une bougie dans le bon sens": 0., "bougie d'au moins 0,5 ATR": .5, "bougie d'au moins 1 ATR": 1., "bougie d'au moins 1,5 ATR": 1.5,
        "finit au-delà de la bougie d'avant": "cassure", "deux bougies de suite": "deux"}
STOPS = [("atr", 1.5, 3.0, False, None), ("atr", 2.0, 4.0, False, None), ("creux", 10, 2.0, False, None)]        # les mêmes pour tous : on compare des entrées, pas des réglages


def signaux(a):
    """Tous les signaux des douze méthodes ensemble, validés ou non : entrer tout de suite, ou à la première bougie qui confirme tant que le signal tient."""
    f = ordres.T / f"vue_{a.ticker}.pkl"
    if not f.exists():
        return []
    out = []
    for tf, s in pickle.loads(f.read_bytes()).items():
        if tf not in ("15m", "1h", "4h"):
            continue
        for sens in (1, -1):
            e0 = s.en[sens]
            if not len(e0):
                continue
            fins = [next((k for k in range(i + 1, s.n) if s.P[k] != sens), s.n) for i in e0]
            for nom, quoi in CONF.items():
                e = [i if quoi is None else next((k for k in range(i, min(q, s.n - 1)) if s.A[k] > 0 and s.confirme(k, sens, quoi)), -1) for i, q in zip(e0, fins)]
                ok = np.array([k >= 0 for k in e])
                for r in STOPS:
                    if not ok.any():
                        continue
                    R0 = s.trades(s.P, e0[ok], sens, r)[0]             # les mêmes signaux, pris tout de suite
                    R = s.trades(s.P, np.array(e)[ok], sens, r)[0]
                    out += [(tf, nom, a.ticker, int(s.t[k]), x, y, k - i) for k, i, x, y in zip(np.array(e)[ok], e0[ok], R, R0)]
    return out


def lancer(TOUS, t0):
    with Pool(4) as p:
        L = pd.DataFrame([x for l in p.imap_unordered(signaux, TOUS, chunksize=1) for x in l], columns=["tf", "conf", "ticker", "t", "R", "R0", "attente"])
        print(f"\n===== A. tous les signaux des méthodes, validés ou non ({time.time() - t0:.0f} s)")
        for tf in ("15m", "1h", "4h", "toutes"):
            d = L if tf == "toutes" else L[L.tf == tf]
            for nom in CONF:
                x = d[d.conf == nom]
                if len(x):
                    b, m = resume(x.R, x.t), x.t.median()
                    print(f"  {tf:6s} {nom:36s} n={len(x) // len(STOPS):6d}  gagnants={100 * b['win']:4.1f}%  moyenne={b['moy']:+.3f} R [{x.R[x.t < m].mean():+.3f} | {x.R[x.t >= m].mean():+.3f}]  t={b['t']:+.2f}"
                          f"  ; les mêmes signaux pris tout de suite : {100 * (x.R0 > 0).mean():4.1f}%  {x.R0.mean():+.3f} R ; attente médiane {x.attente.median():.0f} bougie(s)")
        jours = 548
        for titre, regles in (("B. les ordres de l'appli, ses règles exactes", {}),
                              ("C. des règles plus larges, pour avoir plus d'ordres à comparer", dict(pro=.90, pf=1.2, n=15, pro15=.92, n15=20, methodes=1, vol=False))):
            res = p.map(ordres.un_marche, [(a, {nom: {**regles, "conf": quoi} for nom, quoi in CONF.items()}, jours) for a in TOUS], chunksize=1)
            print(f"\n===== {titre}, sur 18 mois ({time.time() - t0:.0f} s)")
            for nom in CONF:
                d = pd.DataFrame([o for r in res for o in r.get(nom, [])], columns=ordres.COL)
                print("  " + ordres.bilan(d, jours, nom))
    print(f"terminé en {time.time() - t0:.0f} s")
