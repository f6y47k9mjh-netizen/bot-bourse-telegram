"""Validation statistique des signaux : walk-forward (sans regarder le futur) + bootstrap sur les trades.

Objectif : ne qualifier un ordre de « validé » que si la méthode, appliquée année après année avec
uniquement l'information disponible à l'époque, a produit suffisamment de trades gagnants dans ce sens
pour que le hasard soit une explication très improbable.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .backtest import rendements_strategie

DEBUT_WF = 756           # 3 ans d'apprentissage minimum avant le premier trade testé
PAS_WF = 252             # poids réappris chaque année
N_BOOTSTRAP = 10_000
MIN_TRADES = 20
PROBA_MIN = 0.95
PROFIT_FACTOR_MIN = 1.3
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


def extraire_trades(df, pos: pd.Series) -> list[tuple[int, float]]:
    """Liste (sens, rendement net du trade) — frais inclus, positions appliquées le lendemain."""
    r = rendements_strategie(df, pos)
    active = pos.shift(1).fillna(0.0)
    bloc = (active != active.shift()).cumsum()
    trades = []
    for _, idx in r.groupby(bloc).groups.items():
        sens = int(active.loc[idx[0]])
        if sens != 0:
            trades.append((sens, float((1 + r.loc[idx]).prod() - 1)))
    return trades


def bootstrap_proba(rend: np.ndarray, n: int = N_BOOTSTRAP, graine: int = 0) -> float:
    if len(rend) == 0:
        return 0.0
    rng = np.random.default_rng(graine)
    moyennes = rng.choice(rend, size=(n, len(rend)), replace=True).mean(axis=1)
    return float((moyennes > 0).mean())


def valider(df, pos_wf: pd.Series, sens: int, alertes: list[str]) -> Validation:
    trades = [r for s, r in extraire_trades(df, pos_wf) if s == sens]
    rend = np.array(trades)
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
        annees_testees=max(0.0, (len(df) - DEBUT_WF) / 252), valide=not motifs, motifs=motifs)
