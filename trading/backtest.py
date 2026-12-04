"""Backtest vectorisé et métriques de performance."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import COUT_TRANSACTION

JOURS_AN = 252


@dataclass
class Resultat:
    rendement_annuel: float
    volatilite: float
    sharpe: float
    max_drawdown: float
    taux_reussite: float
    nb_trades: int
    exposition: float

    def resume(self) -> str:
        return (f"CAGR {self.rendement_annuel:+.1%} | Sharpe {self.sharpe:.2f} | MaxDD {self.max_drawdown:.1%} | "
                f"Trades {self.nb_trades} | Réussite {self.taux_reussite:.0%}")


def rendements_strategie(df: pd.DataFrame, positions: pd.Series, cout: float | None = None) -> pd.Series:
    """Position décidée à la clôture t, appliquée au rendement de t+1, frais à chaque changement.
    Sans `cout` explicite, on prend celui du produit (df.attrs["cout"], posé par le moteur)."""
    cout = df.attrs.get("cout", COUT_TRANSACTION) if cout is None else cout
    r = df["Close"].pct_change().fillna(0.0)
    pos = positions.reindex(df.index).fillna(0.0).shift(1).fillna(0.0)
    frais = pos.diff().abs().fillna(pos.abs()) * cout
    return pos * r - frais


def evaluer(rend: pd.Series, positions: pd.Series | None = None) -> Resultat:
    rend = rend.dropna()
    if len(rend) < 20 or rend.std() == 0:
        return Resultat(0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0)
    equity = (1 + rend).cumprod()
    annees = len(rend) / JOURS_AN
    cagr = equity.iloc[-1] ** (1 / annees) - 1 if equity.iloc[-1] > 0 else -1.0
    vol = rend.std() * np.sqrt(JOURS_AN)
    sharpe = rend.mean() / rend.std() * np.sqrt(JOURS_AN)
    mdd = (equity / equity.cummax() - 1).min()

    nb_trades, gagnants, expo = 0, 0, 0.0
    if positions is not None:
        pos = positions.reindex(rend.index).fillna(0.0).shift(1).fillna(0.0)
        expo = float((pos != 0).mean())
        bloc = (pos != pos.shift()).cumsum()
        for _, seg in rend.groupby(bloc):
            if pos.loc[seg.index[0]] != 0:
                nb_trades += 1
                gagnants += (1 + seg).prod() > 1
    return Resultat(float(cagr), float(vol), float(sharpe), float(mdd),
                    gagnants / nb_trades if nb_trades else 0.0, nb_trades, expo)
