"""Stratégies de trading reconnues et documentées dans la littérature / la pratique.

Chaque stratégie renvoie une série de positions décidées à la clôture du jour t :
+1 = acheteur, -1 = vendeur (short), 0 = hors marché. Le backtest applique la position
à partir du jour t+1 (pas de biais d'anticipation).
"""
import numpy as np
import pandas as pd

from . import indicateurs as ind


def _etat_persistant(entree_long, sortie_long, entree_short=None, sortie_short=None) -> pd.Series:
    """Machine à états : garde la position jusqu'au signal de sortie."""
    idx = entree_long.index
    el, sl = entree_long.fillna(False).values, sortie_long.fillna(False).values
    es = entree_short.fillna(False).values if entree_short is not None else np.zeros(len(idx), bool)
    ss = sortie_short.fillna(False).values if sortie_short is not None else np.zeros(len(idx), bool)
    pos = np.zeros(len(idx))
    cur = 0
    for i in range(len(idx)):
        if cur == 1 and sl[i]:
            cur = 0
        elif cur == -1 and ss[i]:
            cur = 0
        if cur == 0:
            if el[i]:
                cur = 1
            elif es[i]:
                cur = -1
        pos[i] = cur
    return pd.Series(pos, index=idx)


def croisement_moyennes(df):
    """Golden/Death cross 50/200 : suivi de tendance de long terme."""
    c = df["Close"]
    m50, m200 = ind.sma(c, 50), ind.sma(c, 200)
    return pd.Series(np.where(m50 > m200, 1.0, -1.0), index=df.index).where(m200.notna(), 0.0)


def turtle_donchian(df):
    """Système Turtle (Richard Dennis) : cassure des plus hauts 55 j, sortie sur 20 j."""
    h55, b55 = ind.donchian(df, 55)
    h20, b20 = ind.donchian(df, 20)
    c = df["Close"]
    return _etat_persistant(c > h55, c < b20, c < b55, c > h20)


def momentum_12_1(df):
    """Time-series momentum (Moskowitz, Ooi, Pedersen 2012) : signe du rendement 12 mois hors dernier mois."""
    c = df["Close"]
    r = c.shift(21) / c.shift(252) - 1
    return np.sign(r).fillna(0.0)


def macd_tendance(df):
    """MACD au-dessus de son signal et filtre EMA 100."""
    c = df["Close"]
    ligne, sig, _ = ind.macd(c)
    filtre = ind.ema(c, 100)
    pos = np.where((ligne > sig) & (c > filtre), 1.0, np.where((ligne < sig) & (c < filtre), -1.0, 0.0))
    return pd.Series(pos, index=df.index)


def rsi2_connors(df):
    """RSI(2) de Larry Connors : achat des excès de baisse dans une tendance haussière (MM200)."""
    c = df["Close"]
    r2, m200, m5 = ind.rsi(c, 2), ind.sma(c, 200), ind.sma(c, 5)
    return _etat_persistant((r2 < 10) & (c > m200), c > m5, (r2 > 90) & (c < m200), c < m5)


def bollinger_retour_moyenne(df):
    """Retour à la moyenne sur bandes de Bollinger, uniquement en marché sans tendance (ADX < 20)."""
    c = df["Close"]
    haut, milieu, bas = ind.bollinger(c)
    a, _, _ = ind.adx(df)
    sans_tendance = a < 20
    return _etat_persistant((c < bas) & sans_tendance, c > milieu, (c > haut) & sans_tendance, c < milieu)


def adx_directionnel(df):
    """Tendance forte (ADX > 25) dans le sens de +DI / -DI."""
    a, pdi, mdi = ind.adx(df)
    pos = np.where(a > 25, np.where(pdi > mdi, 1.0, -1.0), 0.0)
    return pd.Series(pos, index=df.index)


def supertrend_strat(df):
    """Supertrend (ATR 10, multiplicateur 3)."""
    return ind.supertrend(df, 10, 3.0)


STRATEGIES = {
    "Croisement MM 50/200": croisement_moyennes,
    "Turtle Donchian 55/20": turtle_donchian,
    "Momentum 12-1 mois": momentum_12_1,
    "MACD + filtre EMA100": macd_tendance,
    "RSI(2) Connors": rsi2_connors,
    "Bollinger retour moyenne": bollinger_retour_moyenne,
    "ADX directionnel": adx_directionnel,
    "Supertrend": supertrend_strat,
}
