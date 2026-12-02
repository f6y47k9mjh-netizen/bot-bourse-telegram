"""Récupération des cours : Yahoo Finance en priorité, Stooq en secours, cache disque."""
import io
import os
import time
from pathlib import Path

import pandas as pd
import requests

CACHE = Path(os.environ.get("TRADING_CACHE", Path.home() / ".cache" / "trading_or"))
COLONNES = ["Open", "High", "Low", "Close", "Volume"]


def _normaliser(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=COLONNES)
    if isinstance(df.columns, pd.MultiIndex):
        df = df.droplevel(1, axis=1) if df.columns.nlevels > 1 else df
    df = df.rename(columns=str.title)
    for c in COLONNES:
        if c not in df.columns:
            df[c] = df["Close"] if c != "Volume" else 0.0
    df = df[COLONNES].apply(pd.to_numeric, errors="coerce").dropna(subset=["Close"])
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df[~df.index.duplicated()].sort_index()


def _yahoo(ticker: str, annees: int) -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(ticker, period=f"{annees}y", interval="1d", auto_adjust=True, progress=False, threads=False)
    return _normaliser(df)


def _stooq(symbole: str) -> pd.DataFrame:
    if not symbole:
        return pd.DataFrame(columns=COLONNES)
    r = requests.get(f"https://stooq.com/q/d/l/?s={symbole}&i=d", timeout=20)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), parse_dates=["Date"], index_col="Date")
    return _normaliser(df)


def charger(ticker: str, stooq: str = "", annees: int = 12, max_age_h: float = 6) -> pd.DataFrame:
    """Charge l'historique quotidien OHLCV. Utilise le cache s'il a moins de `max_age_h` heures."""
    CACHE.mkdir(parents=True, exist_ok=True)
    fichier = CACHE / f"{ticker.replace('^', '_').replace('=', '_')}.csv"
    if fichier.exists() and time.time() - fichier.stat().st_mtime < max_age_h * 3600:
        return _normaliser(pd.read_csv(fichier, index_col=0, parse_dates=True))

    df = pd.DataFrame(columns=COLONNES)
    for source in (lambda: _yahoo(ticker, annees), lambda: _stooq(stooq)):
        try:
            df = source()
            if len(df) > 250:
                break
        except Exception as e:  # réseau, quota, format…
            print(f"  ⚠️ source indisponible pour {ticker} : {e}")
    if not df.empty:
        df.to_csv(fichier)
    elif fichier.exists():  # cache périmé plutôt que rien
        df = _normaliser(pd.read_csv(fichier, index_col=0, parse_dates=True))
    return df


def charger_intraday(ticker: str, intervalle: str = "15m", jours: int = 30, max_age_min: float = 10) -> pd.DataFrame:
    """Bougies intraday (15 min ou 1 h) depuis Yahoo Finance — pas de source de secours gratuite."""
    CACHE.mkdir(parents=True, exist_ok=True)
    fichier = CACHE / f"{ticker.replace('^', '_').replace('=', '_')}_{intervalle}.csv"
    if fichier.exists() and time.time() - fichier.stat().st_mtime < max_age_min * 60:
        return _normaliser(pd.read_csv(fichier, index_col=0, parse_dates=True))
    try:
        import yfinance as yf
        df = yf.download(ticker, period=f"{jours}d", interval=intervalle, auto_adjust=True, progress=False,
                         threads=False)
        if isinstance(df.columns, pd.MultiIndex):
            df = df.droplevel(1, axis=1)
        if df.index.tz is not None:
            df.index = df.index.tz_convert("UTC")
        df = _normaliser(df)
    except Exception as e:
        print(f"  ⚠️ intraday indisponible pour {ticker} : {e}")
        df = pd.DataFrame(columns=COLONNES)
    if not df.empty:
        df.to_csv(fichier)
    elif fichier.exists():
        df = _normaliser(pd.read_csv(fichier, index_col=0, parse_dates=True))
    return df


def en_4h(df1h: pd.DataFrame) -> pd.DataFrame:
    """Reconstitue des bougies 4 h à partir des bougies 1 h."""
    if df1h.empty:
        return df1h
    return df1h.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last",
                                    "Volume": "sum"}).dropna(subset=["Close"])
