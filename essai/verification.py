"""Essai provisoire : « quatre méthodes d'accord » (et les autres pistes retenues) tient-il sur des marchés et des années qui n'ont pas servi à le trouver ?
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres
from confirmation import SANS, STOPS, mieux, signaux

PISTES = (SANS, "3 méthodes d'accord", "4 méthodes d'accord", "5 méthodes d'accord", "score d'au moins 0,6", "bougie d'au moins 1 ATR", "bougie d'au moins 1,5 ATR", "longue mèche de rejet",
          "volume fort dans le bon sens", "MACD qui accélère", "tendance forte (ADX 25)", "l'échelle du dessus d'accord", "au moins 7 signes sur 10")
LARGE = dict(pro=.90, pf=1.2, n=15, pro15=.92, n15=20)
REGLES = {"les règles d'aujourd'hui (2 méthodes)": {}, "aujourd'hui, 3 méthodes": dict(methodes=3), "aujourd'hui, 4 méthodes": dict(methodes=4), "aujourd'hui, 5 méthodes": dict(methodes=5),
          "examen plus large, 2 méthodes": LARGE, "examen plus large, 3 méthodes": dict(LARGE, methodes=3), "examen plus large, 4 méthodes": dict(LARGE, methodes=4), "examen plus large, 5 méthodes": dict(LARGE, methodes=5),
          "sans examen, 2 méthodes": dict(pro=0, pf=0, n=10, pro15=0, n15=10, recent=False), "sans examen, 4 méthodes": dict(pro=0, pf=0, n=10, pro15=0, n15=10, recent=False, methodes=4)}


def lancer(TOUS, t0):
    jours = 548
    with Pool(4) as p:
        L = pd.DataFrame([x for l in p.imap_unordered(signaux, TOUS, chunksize=1) for x in l], columns=["tf", "conf", "t", "R", "attente", "nombre"])
        L = L[L.conf.isin(PISTES)]
        print(f"\n===== A. tous les signaux des méthodes, validés ou non ({time.time() - t0:.0f} s)")
        for tf in ("15m", "1h", "4h", "1d"):
            d = L[L.tf == tf]
            base = d[d.conf == SANS]
            m = base.t.median()
            print(f"  --- {tf}")
            for nom in PISTES:
                x = d[d.conf == nom]
                if len(x) > 60:
                    print(f"  {nom:40s} n={len(x) // len(STOPS):6d}  gagnants={100 * (x.R > 0).mean():4.1f}%  moyenne={x.R.mean():+.3f} R [{x.R[x.t < m].mean():+.3f} | {x.R[x.t >= m].mean():+.3f}]"
                          + ("" if nom == SANS else f"  mieux que tout de suite : {100 * mieux(x, base):3.0f} chances sur 100 [{100 * mieux(x[x.t < m], base[base.t < m]):3.0f} | {100 * mieux(x[x.t >= m], base[base.t >= m]):3.0f}]"))
        res = p.map(ordres.un_marche, [(a, REGLES, jours) for a in TOUS], chunksize=1)
        print(f"\n===== B. les ordres de l'appli sur 18 mois ({time.time() - t0:.0f} s)")
        for nom in REGLES:
            d = pd.DataFrame([o for r in res for o in r.get(nom, [])], columns=ordres.COL)
            print("  " + ordres.bilan(d, jours, nom))
            print("    par échelle : " + "  ".join(f"{tf} n={len(x)} gagnants={100 * (x.R > 0).mean():.0f}% moy={x.R.mean():+.2f}" for tf, x in d.groupby("tf")))
    print(f"terminé en {time.time() - t0:.0f} s")
