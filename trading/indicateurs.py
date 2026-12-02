"""Indicateurs techniques classiques, implémentés en pandas pur (pas de dépendance TA-Lib)."""
import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    perte = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / perte.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(perte != 0, 100.0).where(gain.notna())


def macd(close: pd.Series, rapide=12, lent=26, signal=9):
    ligne = ema(close, rapide) - ema(close, lent)
    sig = ema(ligne, signal)
    return ligne, sig, ligne - sig


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["Close"].shift(1)
    return pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()],
                     axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(df: pd.DataFrame, n: int = 14):
    """Retourne (ADX, +DI, -DI) selon Wilder."""
    haut, bas = df["High"], df["Low"]
    up, down = haut.diff(), -bas.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr = true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    minus_di = 100 * minus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), plus_di, minus_di


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    milieu = sma(close, n)
    ecart = close.rolling(n, min_periods=n).std()
    return milieu + k * ecart, milieu, milieu - k * ecart


def donchian(df: pd.DataFrame, n: int):
    """Plus haut / plus bas des n séances PRÉCÉDENTES (exclut la séance courante)."""
    return df["High"].rolling(n, min_periods=n).max().shift(1), df["Low"].rolling(n, min_periods=n).min().shift(1)


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0) -> pd.Series:
    """Direction du Supertrend : +1 haussier, -1 baissier."""
    a = atr(df, n)
    hl2 = (df["High"] + df["Low"]) / 2
    haut_base, bas_base = (hl2 + mult * a).values, (hl2 - mult * a).values
    close = df["Close"].values
    haut, bas = haut_base.copy(), bas_base.copy()
    direction = np.zeros(len(df))
    for i in range(1, len(df)):
        if np.isnan(haut_base[i]):
            continue
        if not np.isnan(haut[i - 1]):
            haut[i] = haut_base[i] if (haut_base[i] < haut[i - 1] or close[i - 1] > haut[i - 1]) else haut[i - 1]
            bas[i] = bas_base[i] if (bas_base[i] > bas[i - 1] or close[i - 1] < bas[i - 1]) else bas[i - 1]
        prev = direction[i - 1] if direction[i - 1] != 0 else 1
        bandes_dispo = not np.isnan(haut[i - 1])
        if bandes_dispo and close[i] > haut[i - 1]:
            direction[i] = 1
        elif bandes_dispo and close[i] < bas[i - 1]:
            direction[i] = -1
        else:
            direction[i] = prev
    return pd.Series(direction, index=df.index)
