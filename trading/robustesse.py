"""Validation statistique des signaux : walk-forward (sans regarder le futur) + bootstrap sur les trades.

Objectif : ne qualifier un ordre de « validé » que si la méthode, appliquée année après année avec
uniquement l'information disponible à l'époque, a produit suffisamment de trades gagnants dans ce sens
pour que le hasard soit une explication très improbable.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import indicateurs as ind
from .config import COUT_TRANSACTION

DEBUT_WF = 756           # 3 ans d'apprentissage minimum avant le premier trade testé
PAS_WF = 252             # poids réappris chaque année
N_BOOTSTRAP = 10_000
MIN_TRADES = 20
PROBA_MIN = 0.95
PROFIT_FACTOR_MIN = 1.4
# Règles de stop loss / take profit essayées pour chaque marché et chaque échelle :
#  ("atr", k_sl, k_tp)  : stop à k_sl × ATR du prix d'entrée, objectif à k_tp × ATR ;
#  ("creux", n, R)      : stop juste derrière le creux (achat) ou le sommet (vente) des n dernières bougies,
#                         + une marge de MARGE_STOP × ATR (là où les mèches viennent chercher les stops trop serrés),
#                         objectif à R fois la distance du stop.
# Chaque règle existe en deux versions : stop fixe, ou stop remonté au prix d'entrée dès que le trade
# a gagné 1 R (« break-even »). La version retenue est celle qui a le mieux marché : c'est elle qui décide
# si l'appli te conseille, pendant le trade, de déplacer ton stop.
_BASES = (("atr", 1.0, 2.0), ("atr", 1.5, 3.0), ("atr", 2.0, 3.0), ("atr", 2.0, 4.0), ("atr", 3.0, 6.0),
          ("creux", 10, 1.5), ("creux", 10, 2.0), ("creux", 20, 2.0), ("creux", 20, 3.0))
REGLES_STOP = tuple(b + (be,) for b in _BASES for be in (False, True))
# Sortie anticipée : les traders n'attendent pas toujours l'objectif. Chaque règle de stop/objectif est aussi essayée
# avec une sortie AVANT, à la clôture de la bougie où la raison du trade disparaît :
#  "neutre"  : les méthodes d'analyse ne vont plus dans le sens du trade (signal technique retombé à neutre) ;
#  "inverse" : elles se retournent carrément dans l'autre sens.
# La sortie n'est retenue que si elle a fait mieux que de tenir jusqu'au stop ou à l'objectif, sur les 2 premiers
# tiers des trades ; le dernier tiers reste un examen à l'aveugle, comme pour le stop.
SORTIES = ("neutre", "inverse")
GAIN_SORTIE_MIN = 0.02   # en R par trade : la sortie anticipée doit faire nettement mieux, pas à un cheveu près
REGLE_DEFAUT = ("atr", 2.0, 4.0, False)
MARGE_STOP = 0.25        # × ATR au-delà du creux / sommet
STOP_MIN, STOP_MAX = 0.5, 4.0   # distance du stop bornée (× ATR) : ni collé au prix, ni démesuré
DUREE_MAX_H = None       # plus de limite de durée : le trade va jusqu'au stop loss, au take profit ou à la sortie
DUREE_MAX = 120          # bougies, pour les séries dont on ne connaît pas l'intervalle


def duree_max_bougies(df) -> int:
    """Nombre de bougies correspondant à DUREE_MAX_H, d'après l'intervalle des bougies (sans limite : toutes)."""
    if DUREE_MAX_H is None:
        return max(1, len(df))
    if len(df) < 3 or not isinstance(df.index, pd.DatetimeIndex):
        return DUREE_MAX
    pas = pd.Series(df.index[-200:]).diff().median()
    if pd.isna(pas) or pas <= pd.Timedelta(0):
        return DUREE_MAX
    return max(1, int(pd.Timedelta(hours=DUREE_MAX_H) / pas))
PART_RECENTE = 1 / 3      # le dernier tiers des trades testés doit lui aussi être gagnant en moyenne
PROBA_RECENTE_MIN = 0.75  # examen à l'aveugle : ce tiers n'a jamais servi à choisir le réglage du stop (choisi parmi 18
                          # sur les 2 premiers tiers). En dessous de 75 % : l'ordre reste proposé, mais à demi-mise.


@dataclass
class Validation:
    sens: int                 # +1 achat, -1 vente
    nb_trades: int
    taux_reussite: float      # part des trades gagnants
    gain_moyen: float         # rendement moyen d'un trade gagnant
    perte_moyenne: float      # rendement moyen d'un trade perdant (négatif)
    esperance: float          # rendement moyen par trade
    profit_factor: float      # somme des gains / somme des pertes
    esperance_recente: float  # rendement moyen du dernier tiers des trades
    proba_esperance_pos: float  # bootstrap : P(espérance > 0)
    annees_testees: float
    valide: bool
    motifs: list
    regle: list = None        # règle de stop/objectif retenue (voir REGLES_STOP)
    regle_texte: str = ""
    k_sl: float = 2.0         # distance actuelle du stop loss (× ATR), calculée par le moteur
    k_tp: float = 4.0         # distance actuelle du take profit (× ATR)
    trades: object = None     # résultats en R de chaque trade testé (pour le rapport, non publiés)
    proba_recente: float = 0.0  # bootstrap sur le dernier tiers seulement (jamais vu lors du choix du réglage)
    sortie: str = ""          # sortie anticipée retenue : "" (tenir jusqu'au stop/objectif), "neutre" ou "inverse"
    gain_sortie: float = 0.0  # gain moyen en R par trade apporté par cette sortie anticipée, dans les tests

    def to_dict(self):
        d = self.__dict__.copy()
        d.pop("trades", None)
        return d


def ensemble_walk_forward(df, positions, poids_fn, score_fn, pos_fn) -> pd.Series:
    """Positions de l'ensemble où les poids de chaque année n'utilisent QUE les années précédentes."""
    pos = pd.Series(0.0, index=df.index)
    pas = max(PAS_WF, (len(df) - DEBUT_WF) // 30)   # longues séries (crypto 15 min sur 1 an) : ~30 réapprentissages
    for debut in range(DEBUT_WF, len(df), pas):
        poids, _ = poids_fn(df, positions, debut)
        p = pos_fn(score_fn(positions, poids))
        pos.iloc[debut:debut + pas] = p.iloc[debut:debut + pas].values
    return pos


def bootstrap_proba(rend: np.ndarray, n: int = N_BOOTSTRAP, graine: int = 0) -> float:
    if len(rend) == 0:
        return 0.0
    rng = np.random.default_rng(graine)
    moyennes = rng.choice(rend, size=(n, len(rend)), replace=True).mean(axis=1)
    return float((moyennes > 0).mean())


def distances(H, L, i: int, e: float, a: float, sens: int, regle: tuple) -> tuple[float, float]:
    """Distance du stop loss et du take profit (en prix) pour une entrée à `e` sur la bougie `i`."""
    if regle[0] == "creux":
        n, mult = int(regle[1]), regle[2]
        debut = max(0, i - n + 1)
        extreme = L[debut:i + 1].min() if sens > 0 else H[debut:i + 1].max()
        d = sens * (e - extreme) + MARGE_STOP * a
        d = min(max(d, STOP_MIN * a), STOP_MAX * a)
        return d, mult * d
    return regle[1] * a, regle[2] * a


def trades_sl_tp(df, pos: pd.Series, sens: int, regle: tuple, atr=None) -> np.ndarray:
    """Rejoue EXACTEMENT l'ordre conseillé : entrée à la clôture du signal, sortie au premier touché entre
    stop loss et take profit (les deux dans la même bougie = perte). Pas de limite de durée : un trade encore
    ouvert à la fin des données est compté au dernier prix.
    Renvoie les résultats en « R » (1 R = la perte si le stop est touché), frais déduits, dans l'ordre
    chronologique. Le R est la bonne mesure : la mise est toujours calculée pour risquer 1 % au stop."""
    if pos is None or len(df) < 3:
        return np.array([])
    atr = ind.atr(df).values if atr is None else atr
    cout = 2 * df.attrs.get("cout", COUT_TRANSACTION)
    p = pos.reindex(df.index).fillna(0.0).values
    H, L, C = df["High"].values, df["Low"].values, df["Close"].values
    entrees = np.flatnonzero((p == sens) & (np.r_[0.0, p[:-1]] != sens))
    duree = duree_max_bougies(df)
    out = []
    for i in entrees:
        e, a = C[i], atr[i]
        if not (a > 0) or i + 1 >= len(df):
            continue
        d_sl, d_tp = distances(H, L, i, e, a, sens, regle)
        sl, tp = e - sens * d_sl, e + sens * d_tp
        fin = min(len(df), i + 1 + duree)
        hs, ls = H[i + 1:fin], L[i + 1:fin]
        premier = lambda m: (np.flatnonzero(m)[0] if m.any() else np.inf)
        j_sl = premier(ls <= sl if sens > 0 else hs >= sl)
        j_tp = premier(hs >= tp if sens > 0 else ls <= tp)
        perte_stop = -1.0
        if len(regle) > 3 and regle[3]:  # break-even : à +1 R, le stop remonte au prix d'entrée
            j_be = premier(hs >= e + d_sl if sens > 0 else ls <= e - d_sl)
            if j_be < j_sl and j_be < j_tp:
                k = int(j_be) + 1
                retour = premier(ls[k:] <= e if sens > 0 else hs[k:] >= e)
                if retour + k < j_tp:
                    j_sl, perte_stop = retour + k, 0.0
        sortie = regle[4] if len(regle) > 4 else None
        j_out = np.inf
        if sortie:   # sortie à la clôture de la bougie où le signal n'est plus dans le sens du trade
            ps = p[i + 1:fin]
            j_out = premier(ps != sens if sortie == "neutre" else ps == -sens)
        if j_out < j_sl and j_out < j_tp:   # stop ou objectif touché pendant la bougie : ils passent avant
            r = sens * (C[i + 1 + int(j_out)] - e) / d_sl
        elif j_sl == np.inf and j_tp == np.inf:
            r = sens * (C[fin - 1] - e) / d_sl
        elif j_sl <= j_tp:
            r = perte_stop
        else:
            r = d_tp / d_sl
        out.append(r - cout * e / d_sl)
    return np.array(out)


def choisir_regle(df, pos: pd.Series, sens: int) -> tuple:
    """Choisit la règle de stop/objectif sur les 2 premiers tiers des trades seulement :
    le dernier tiers reste inédit et sert au contrôle « rentable récemment ».
    Chaque règle est essayée telle quelle (tenir jusqu'au stop ou à l'objectif) et avec une sortie anticipée ;
    la sortie anticipée n'est retenue que si elle fait mieux d'au moins GAIN_SORTIE_MIN R par trade."""
    atr = ind.atr(df).values
    meilleures = {False: (REGLE_DEFAUT, -np.inf), True: (REGLE_DEFAUT, -np.inf)}
    for base in REGLES_STOP:
        for regle in (base,) + tuple(base + (s,) for s in SORTIES):
            r = trades_sl_tp(df, pos, sens, regle, atr)
            debut = r[: int(len(r) * (1 - PART_RECENTE))]
            avec_sortie = len(regle) > 4
            if len(debut) >= 10 and debut.mean() > meilleures[avec_sortie][1]:
                meilleures[avec_sortie] = (regle, debut.mean())
    (tenir, s_tenir), (sortir, s_sortir) = meilleures[False], meilleures[True]
    return sortir if s_sortir > s_tenir + GAIN_SORTIE_MIN else tenir


def niveaux_actuels(df, sens: int, regle: tuple) -> tuple[float, float] | None:
    """Distances (en prix) du stop et de l'objectif pour une entrée sur la dernière bougie."""
    a = float(ind.atr(df).iloc[-1])
    if not a > 0:
        return None
    return distances(df["High"].values, df["Low"].values, len(df) - 1, float(df["Close"].iloc[-1]), a, sens, regle)


def decrire_regle(regle: tuple, sens: int) -> str:
    if regle[0] == "creux":
        t = (f"stop juste derrière le {'creux' if sens > 0 else 'sommet'} des {regle[1]} dernières bougies, "
             f"objectif à {str(regle[2]).replace('.', ',')} fois le risque")
    else:
        t = f"stop à {str(regle[1]).replace('.', ',')} ATR, objectif à {str(regle[2]).replace('.', ',')} ATR"
    t += ", stop remonté au prix d'entrée dès +1 fois le risque" if len(regle) > 3 and regle[3] else ""
    if len(regle) > 4 and regle[4]:
        t += (", sortie avant l'objectif si le signal retombe" if regle[4] == "neutre"
              else ", sortie avant l'objectif si le signal se retourne")
    return t


def valider(df, pos_wf: pd.Series, sens: int, alertes: list[str]) -> Validation:
    regle = choisir_regle(df, pos_wf, sens)
    rend = trades_sl_tp(df, pos_wf, sens, regle)
    sortie = regle[4] if len(regle) > 4 else ""
    # effet de la sortie anticipée sur TOUS les trades testés (comparé à tenir jusqu'au stop ou à l'objectif)
    gain_sortie = float(rend.mean() - trades_sl_tp(df, pos_wf, sens, regle[:4]).mean()) if sortie and len(rend) else 0.0
    gains, pertes = rend[rend > 0], rend[rend <= 0]
    pf = gains.sum() / abs(pertes.sum()) if len(pertes) and pertes.sum() != 0 else (np.inf if len(gains) else 0.0)
    proba = bootstrap_proba(rend)
    motifs = []
    if len(rend) < MIN_TRADES:
        motifs.append(f"seulement {len(rend)} trades testés dans ce sens (minimum {MIN_TRADES})")
    if proba < PROBA_MIN:
        motifs.append(f"probabilité d'espérance positive {proba:.0%} (< {PROBA_MIN:.0%})")
    if pf < PROFIT_FACTOR_MIN:
        motifs.append(f"gains / pertes = {pf:.2f} (< {PROFIT_FACTOR_MIN})")
    recents = rend[-max(5, int(len(rend) * PART_RECENTE)):]
    proba_rec = bootstrap_proba(recents, graine=1) if len(rend) else 0.0
    if len(rend) >= MIN_TRADES and recents.mean() <= 0:
        motifs.append(f"perd de l'argent sur ses {len(recents)} trades les plus récents (le marché a changé)")
    if any("Volatilité" in a for a in alertes):
        motifs.append("volatilité extrême en ce moment")
    return Validation(
        sens=sens, nb_trades=len(rend),
        taux_reussite=float((rend > 0).mean()) if len(rend) else 0.0,
        gain_moyen=float(gains.mean()) if len(gains) else 0.0,
        perte_moyenne=float(pertes.mean()) if len(pertes) else 0.0,
        esperance=float(rend.mean()) if len(rend) else 0.0,
        profit_factor=float(min(pf, 99.0)), proba_esperance_pos=proba,
        esperance_recente=float(recents.mean()) if len(rend) else 0.0,
        annees_testees=max(0.0, (len(df) - DEBUT_WF) / 252), valide=not motifs, motifs=motifs,
        regle=list(regle), regle_texte=decrire_regle(regle, sens), trades=rend, proba_recente=proba_rec,
        sortie=sortie, gain_sortie=gain_sortie)
