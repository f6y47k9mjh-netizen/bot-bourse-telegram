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


def fibonacci_retracement(df, n: int = 50):
    """Retracement de Fibonacci : dans une tendance (MM100), achat quand le prix revient dans la zone 50-61,8 %
    du dernier mouvement puis rebondit ; sortie au sommet précédent, invalidation sous 78,6 %. Symétrique en vente."""
    c, h, l = df["Close"], df["High"].rolling(n, min_periods=n).max(), df["Low"].rolling(n, min_periods=n).min()
    amp = h - l
    tendance = ind.sma(c, 100)
    hausse, baisse = c > tendance, c < tendance
    entree_l = hausse & (df["Low"] <= h - 0.5 * amp) & (c > h - 0.618 * amp) & (c > c.shift(1))
    sortie_l = (c >= h.shift(1)) | (c < h - 0.786 * amp)
    entree_s = baisse & (df["High"] >= l + 0.5 * amp) & (c < l + 0.618 * amp) & (c < c.shift(1))
    sortie_s = (c <= l.shift(1)) | (c > l + 0.786 * amp)
    return _etat_persistant(entree_l, sortie_l, entree_s, sortie_s)


def ichimoku(df):
    """Ichimoku : au-dessus du nuage et tenkan > kijun = achat ; en dessous et tenkan < kijun = vente."""
    milieu = lambda k: (df["High"].rolling(k, min_periods=k).max() + df["Low"].rolling(k, min_periods=k).min()) / 2
    tenkan, kijun = milieu(9), milieu(26)
    span_a, span_b = ((tenkan + kijun) / 2).shift(26), milieu(52).shift(26)
    haut, bas = np.maximum(span_a, span_b), np.minimum(span_a, span_b)
    c = df["Close"]
    pos = np.where((c > haut) & (tenkan > kijun), 1.0, np.where((c < bas) & (tenkan < kijun), -1.0, 0.0))
    return pd.Series(pos, index=df.index)


def ema_9_21(df):
    """Croisement EMA 9 / 21 dans le sens de l'EMA 50 (classique du trading court terme)."""
    c = df["Close"]
    e9, e21, e50 = ind.ema(c, 9), ind.ema(c, 21), ind.ema(c, 50)
    pos = np.where((e9 > e21) & (c > e50), 1.0, np.where((e9 < e21) & (c < e50), -1.0, 0.0))
    return pd.Series(pos, index=df.index)


def bollinger_squeeze(df):
    """Cassure après compression : bandes de Bollinger très resserrées (20 % les plus étroites sur 120 bougies),
    puis clôture hors des bandes ; sortie au retour sur la moyenne."""
    c = df["Close"]
    haut, milieu, bas = ind.bollinger(c)
    largeur = (haut - bas) / milieu
    compresse = (largeur <= largeur.rolling(120, min_periods=60).quantile(0.2)).shift(1).fillna(False).astype(bool)
    return _etat_persistant(compresse & (c > haut), c < milieu, compresse & (c < bas), c > milieu)


STRATEGIES = {
    "Croisement MM 50/200": croisement_moyennes,
    "Turtle Donchian 55/20": turtle_donchian,
    "Momentum 12-1 mois": momentum_12_1,
    "MACD + filtre EMA100": macd_tendance,
    "RSI(2) Connors": rsi2_connors,
    "Bollinger retour moyenne": bollinger_retour_moyenne,
    "ADX directionnel": adx_directionnel,
    "Supertrend": supertrend_strat,
    "Fibonacci retracement": fibonacci_retracement,
    "Ichimoku": ichimoku,
    "EMA 9/21": ema_9_21,
    "Bollinger squeeze": bollinger_squeeze,
}
