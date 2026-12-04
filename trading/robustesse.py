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
PROFIT_FACTOR_MIN = 1.3
# Distances (stop loss, take profit) en multiples d'ATR, essayées pour chaque marché et chaque échelle.
GRILLE_SL_TP = ((1.0, 2.0), (1.5, 3.0), (2.0, 3.0), (2.0, 4.0), (3.0, 6.0))
DEFAUT_SL_TP = (2.0, 4.0)
DUREE_MAX = 120          # bougies : au-delà, le trade est clôturé au prix du moment
PART_RECENTE = 1 / 3      # le dernier tiers des trades testés doit lui aussi être gagnant en moyenne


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
    k_sl: float = 2.0         # stop loss retenu (× ATR)
    k_tp: float = 4.0         # take profit retenu (× ATR)

    def to_dict(self):
        return self.__dict__.copy()


def ensemble_walk_forward(df, positions, poids_fn, score_fn, pos_fn) -> pd.Series:
    """Positions de l'ensemble où les poids de chaque année n'utilisent QUE les années précédentes."""
    pos = pd.Series(0.0, index=df.index)
    for debut in range(DEBUT_WF, len(df), PAS_WF):
        poids, _ = poids_fn(df, positions, debut)
        p = pos_fn(score_fn(positions, poids))
        pos.iloc[debut:debut + PAS_WF] = p.iloc[debut:debut + PAS_WF].values
    return pos


def bootstrap_proba(rend: np.ndarray, n: int = N_BOOTSTRAP, graine: int = 0) -> float:
    if len(rend) == 0:
        return 0.0
    rng = np.random.default_rng(graine)
    moyennes = rng.choice(rend, size=(n, len(rend)), replace=True).mean(axis=1)
    return float((moyennes > 0).mean())


def trades_sl_tp(df, pos: pd.Series, sens: int, k_sl: float, k_tp: float, atr=None) -> np.ndarray:
    """Rejoue EXACTEMENT l'ordre conseillé : entrée à la clôture du signal, sortie au premier touché entre
    stop loss et take profit (les deux dans la même bougie = perte), sinon clôture après DUREE_MAX bougies.
    Renvoie les rendements nets (frais aller-retour déduits), dans l'ordre chronologique."""
    if pos is None or len(df) < 3:
        return np.array([])
    atr = ind.atr(df).values if atr is None else atr
    cout = 2 * df.attrs.get("cout", COUT_TRANSACTION)
    p = pos.reindex(df.index).fillna(0.0).values
    H, L, C = df["High"].values, df["Low"].values, df["Close"].values
    entrees = np.flatnonzero((p == sens) & (np.r_[0.0, p[:-1]] != sens))
    out = []
    for i in entrees:
        e, a = C[i], atr[i]
        if not (a > 0) or i + 1 >= len(df):
            continue
        sl, tp = e - sens * k_sl * a, e + sens * k_tp * a
        fin = min(len(df), i + 1 + DUREE_MAX)
        hs, ls = H[i + 1:fin], L[i + 1:fin]
        tsl = np.flatnonzero(ls <= sl if sens > 0 else hs >= sl)
        ttp = np.flatnonzero(hs >= tp if sens > 0 else ls <= tp)
        j_sl = tsl[0] if len(tsl) else np.inf
        j_tp = ttp[0] if len(ttp) else np.inf
        if j_sl == np.inf and j_tp == np.inf:
            r = sens * (C[fin - 1] / e - 1)
        elif j_sl <= j_tp:
            r = -k_sl * a / e
        else:
            r = k_tp * a / e
        out.append(r - cout)
    return np.array(out)


def choisir_sl_tp(df, pos: pd.Series, sens: int) -> tuple[float, float]:
    """Choisit les distances stop/take profit sur les 2 premiers tiers des trades seulement :
    le dernier tiers reste inédit et sert au contrôle « rentable récemment »."""
    atr = ind.atr(df).values
    meilleur, score = DEFAUT_SL_TP, -np.inf
    for k_sl, k_tp in GRILLE_SL_TP:
        r = trades_sl_tp(df, pos, sens, k_sl, k_tp, atr)
        debut = r[: int(len(r) * (1 - PART_RECENTE))]
        if len(debut) >= 10 and debut.mean() / max(k_sl, 1e-9) > score:
            meilleur, score = (k_sl, k_tp), debut.mean() / k_sl  # espérance par unité de risque
    return meilleur


def valider(df, pos_wf: pd.Series, sens: int, alertes: list[str]) -> Validation:
    k_sl, k_tp = choisir_sl_tp(df, pos_wf, sens)
    rend = trades_sl_tp(df, pos_wf, sens, k_sl, k_tp)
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
        k_sl=k_sl, k_tp=k_tp)
