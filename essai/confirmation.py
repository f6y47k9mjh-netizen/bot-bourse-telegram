"""Essai provisoire : attendre une confirmation dans le sens du trade avant d'entrer, est-ce que ça augmente les chances ?
Lancé par ordres.py. N'affiche que des résultats, jamais les prix."""
import pickle
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ordres
from commun import bilan as resume

STOPS = [("atr", 1.5, 3.0, False, None), ("atr", 2.0, 4.0, False, None), ("creux", 10, 2.0, False, None)]        # les mêmes pour tous : on compare des entrées, pas des réglages
SANS = "sans confirmation"


def signaux(a):
    """Tous les signaux des douze méthodes ensemble, validés ou non : entrer tout de suite, ou à la première bougie qui confirme tant que le signal tient."""
    f = ordres.T / f"vue_{a.ticker}.pkl"
    if not f.exists():
        return []
    out = []
    for tf, s in ordres.confirmer(pickle.loads(f.read_bytes())).items():
        if tf not in ordres.DESSUS:
            continue
        for q, sens in enumerate((1, -1)):
            e0 = s.en[sens]
            if not len(e0):
                continue
            fin = np.flatnonzero(s.P != sens)
            fins = np.r_[fin, s.n][np.searchsorted(fin, e0)]
            nombre = sum(s.conf[nom][q][e0].astype(int) for nom in ordres.SIGNES)
            for nom in (SANS, *s.conf):
                if nom == SANS:
                    e = e0
                else:
                    oui = np.flatnonzero(s.conf[nom][q] & (s.A > 0))
                    e = np.r_[oui, s.n][np.searchsorted(oui, e0)]         # la première bougie qui confirme, à partir du signal
                ok = e < np.minimum(fins, s.n - 1)
                for r in STOPS:
                    if ok.any():
                        R = s.trades(s.P, e[ok], sens, r)[0]
                        out += list(zip([tf] * len(R), [nom] * len(R), s.t[e[ok]], R, (e - e0)[ok], nombre[ok], [a.ticker] * len(R)))
    return out


def mieux(x, base, n=2000):
    """Probabilité que cette confirmation fasse mieux que d'entrer tout de suite (semaines tirées au hasard : les trades d'une même semaine se ressemblent)."""
    S = pd.concat({k: d.groupby(d.t // ordres.SEMAINE).R.agg(["sum", "count"]) for k, d in (("x", x), ("b", base))}, axis=1).fillna(0).to_numpy()
    T = S[np.random.default_rng(1).integers(0, len(S), (n, len(S)))].sum(1)
    d = T[:, 0] / np.maximum(T[:, 1], 1) - T[:, 2] / np.maximum(T[:, 3], 1)
    return (d > 0).mean()


def lancer(TOUS, t0):
    jours = 548
    with Pool(4) as p:
        L = pd.DataFrame([x for l in p.imap_unordered(signaux, TOUS, chunksize=1) for x in l], columns=["tf", "conf", "t", "R", "attente", "nombre", "ticker"])
        noms = list(dict.fromkeys(L.conf))
        print(f"\n===== A. tous les signaux des méthodes, validés ou non ({time.time() - t0:.0f} s)")
        for tf in ("toutes", "15m", "1h", "4h"):
            d = L if tf == "toutes" else L[L.tf == tf]
            base = d[d.conf == SANS]
            m = base.t.median()
            print(f"  --- {tf}")
            for nom in noms:
                x = d[d.conf == nom]
                if len(x) > 60:
                    print(f"  {nom:40s} n={len(x) // len(STOPS):6d}  gagnants={100 * (x.R > 0).mean():4.1f}%  moyenne={x.R.mean():+.3f} R [{x.R[x.t < m].mean():+.3f} | {x.R[x.t >= m].mean():+.3f}]"
                          + ("" if nom == SANS else f"  mieux que tout de suite : {100 * mieux(x, base):3.0f} chances sur 100 [{100 * mieux(x[x.t < m], base[base.t < m]):3.0f} | {100 * mieux(x[x.t >= m], base[base.t >= m]):3.0f}]  attente {x.attente.mean():.1f}"))
            for bas, haut in ((0, 2), (3, 4), (5, 6), (7, 10)):
                x = base[(base.nombre >= bas) & (base.nombre <= haut)]
                if len(x) > 60:
                    print(f"  {bas} à {haut} signes sur 10 au départ {'':17s} n={len(x) // len(STOPS):6d}  gagnants={100 * (x.R > 0).mean():4.1f}%  moyenne={x.R.mean():+.3f} R [{x.R[x.t < m].mean():+.3f} | {x.R[x.t >= m].mean():+.3f}]")
        for titre, regles in (("B. les ordres de l'appli, ses règles exactes", {}),
                              ("C. des règles plus larges, pour avoir plus d'ordres à comparer", dict(pro=.90, pf=1.2, n=15, pro15=.92, n15=20, methodes=1, vol=False)),
                              ("D. tous les ordres validés, même à plusieurs sur un marché", dict(un=False, pause=False))):
            res = p.map(ordres.un_marche, [(a, {nom: {**regles, "conf": None if nom == SANS else nom} for nom in noms}, jours) for a in TOUS], chunksize=1)
            print(f"\n===== {titre}, sur 18 mois ({time.time() - t0:.0f} s)")
            for nom in noms:
                d = pd.DataFrame([o for r in res for o in r.get(nom, [])], columns=ordres.COL)
                print("  " + ordres.bilan(d, jours, nom))
    print(f"terminé en {time.time() - t0:.0f} s")
