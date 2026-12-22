"""Les données de l'onglet Outils : quand chaque marché bouge (heures, jours, mois), et ce que l'examen dit d'un achat et d'une vente.

Rien ici ne décide d'un ordre : ce sont des mesures sur les prix passés, et une lecture des calculs déjà faits par le moteur.
Elles partent dans outils.json, que la page ouvre seulement quand on va dans l'outil.
"""
import datetime as dt
import hashlib
import pickle

import numpy as np
import pandas as pd

from . import moteur

PARIS = "Europe/Paris"
JOURS_MIN = 60                                   # en dessous de deux mois de bougies d'une heure, on ne dit rien
MOIS_VUS, MOIS_MIN = 120, 36                     # dix ans de mois terminés, au moins trois ans


def _amplitude(df: pd.DataFrame) -> np.ndarray:
    """Écart entre le plus haut et le plus bas de chaque bougie, en % du prix ; les prix aberrants sont ramenés au bord."""
    a = ((df["High"] - df["Low"]).abs() / df["Close"] * 100).to_numpy(float)
    return np.minimum(a, np.nanquantile(a, 0.995))


def heures(df: pd.DataFrame | None) -> dict | None:
    """Ce que bouge le marché à chaque heure de la journée, heure de Paris : {"h": 24 valeurs en % du prix, None = fermé, "jours": n}."""
    if df is None or df.empty:
        return None
    paris = df.index.tz_localize("UTC").tz_convert(PARIS)
    jours = len(np.unique(paris.strftime("%Y%m%d")))
    if jours < JOURS_MIN:
        return None
    g = pd.Series(_amplitude(df)).groupby(paris.hour)
    moyenne, nombre = g.mean(), g.count()
    ouverte = nombre >= nombre.max() / 3          # une heure cotée seulement quand Paris et New York ne changent pas d'heure ensemble ne compte pas
    return {"h": [round(float(moyenne[k]), 3) if k in moyenne.index and ouverte[k] else None for k in range(24)], "jours": jours}


def jours(df: pd.DataFrame | None) -> list | None:
    """Ce que bouge le marché chaque jour de la semaine (lundi en premier), en % du prix, sur deux ans."""
    if df is None or len(df) < 200:
        return None
    vue = df[df.index >= df.index[-1] - pd.Timedelta(days=730)]
    g = pd.Series(_amplitude(vue)).groupby(vue.index.weekday)
    moyenne, nombre = g.mean(), g.count()
    return [round(float(moyenne[k]), 2) if k in moyenne.index and nombre[k] >= nombre.max() / 3 else None for k in range(7)]


def saisons(df: pd.DataFrame | None, maintenant: dt.datetime) -> dict | None:
    """Ce qu'a fait le marché chaque mois terminé des dix dernières années : {"debut": "2016-12", "v": [en %…], "encours": le mois commencé}."""
    if df is None or df.empty:
        return None
    fins = df["Close"].groupby(df.index.to_period("M")).last()
    fins = fins.reindex(pd.period_range(fins.index[0], fins.index[-1], freq="M"))
    v = (fins / fins.shift(1) - 1) * 100
    mois = pd.Period(maintenant.strftime("%Y-%m"), "M")
    finis = v[v.index < mois].iloc[1:].iloc[-MOIS_VUS:]   # le tout premier mois est incomplet
    if len(finis) < MOIS_MIN:
        return None
    propre = lambda x: None if pd.isna(x) else round(float(x), 1)
    return {"debut": str(finis.index[0]), "v": [propre(x) for x in finis], "encours": propre(v[mois]) if mois in v.index else None}


def fichier_moteur(cle: str):
    """Où le moteur garde ses calculs lourds pour « GC=F|1h » (voir moteur._lourd_en_cache)."""
    return moteur.CACHE / "lourd" / (hashlib.md5(f"{moteur.VERSION_CALCUL}|{cle}".encode()).hexdigest() + ".pkl")


def examens(cle: str, durcir=None) -> dict | None:
    """L'examen du passé dans les deux sens, même quand il n'y a pas de signal : {"ACHAT": [réussi, chances en %, gains/pertes, trades, récents gagnants], "VENTE": …}."""
    try:
        v = pickle.loads(fichier_moteur(cle).read_bytes())["validations"]
    except Exception:
        return None
    out = {}
    for sens, nom in ((1, "ACHAT"), (-1, "VENTE")):
        x = v[sens]
        if durcir:
            durcir(x)
        out[nom] = [int(x.valide), int(100 * x.proba_esperance_pos), round(float(min(x.profit_factor, 99)), 2), int(x.nb_trades), int(x.esperance_recente > 0)]
    return out


def fichier(marches: dict[str, dict], maintenant: dt.datetime) -> dict:
    """Le contenu d'outils.json ; marches = {"GC=F": {"1h": bougies, "1d": bougies}}."""
    out = {"heures": {}, "saisons": {}}
    for t, m in marches.items():
        try:
            h, s = heures(m["1h"]), saisons(m["1d"], maintenant)
            j = jours(m["1d"]) if h else None
        except Exception as e:                       # des prix abîmés sur un marché ne privent pas les autres
            print(f"  ⚠️ heures et saisons de {t} : {e!r}")
            continue
        if h:
            out["heures"][t] = {**h, "j": j}
        if s:
            out["saisons"][t] = s
    return out
