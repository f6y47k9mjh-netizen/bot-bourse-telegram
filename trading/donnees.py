"""Récupération des cours : Yahoo Finance en priorité, Stooq en secours, cache disque."""
import datetime as dt
import io
import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

CACHE = Path(os.environ.get("TRADING_CACHE", Path.home() / ".cache" / "trading_or"))
COLONNES = ["Open", "High", "Low", "Close", "Volume"]
APRES_REFUS_MIN = 5    # le calendrier bloque 5 minutes ceux qui le relisent trop ; insister ne ferait que ralentir l'analyse


def garder(quoi: str, fichier: str, minutes: float, lire, maintenant: dt.datetime | None = None) -> tuple:
    """Ce que renvoie `lire()`, relu au plus une fois toutes les `minutes` et gardé sur disque entre deux analyses : une source
    relue à chaque analyse finit par refuser. Si la lecture échoue, la dernière réussie sert encore, et on réessaie 5 minutes
    plus tard. Renvoie (contenu, âge en minutes), ou (None, infini) si aucune lecture n'a jamais réussi."""
    maintenant, copie = maintenant or dt.datetime.now(dt.timezone.utc), CACHE / fichier

    def depuis(quand):
        return (maintenant - dt.datetime.fromisoformat(quand)).total_seconds() / 60 if quand else float("inf")
    try:
        lu = json.loads(copie.read_text(encoding="utf-8"))
        garde, age, refus = {"lu": lu["lu"], "contenu": lu["contenu"]}, depuis(lu["lu"]), depuis(lu["refus"])
    except Exception:                                    # pas encore de copie, ou copie abîmée
        garde, age, refus = {"lu": None, "contenu": None}, float("inf"), float("inf")
    if 0 <= age < minutes or 0 <= refus < APRES_REFUS_MIN:
        return garde["contenu"], age
    try:
        garde, age = {"lu": maintenant.isoformat(), "refus": None, "contenu": lire()}, 0.0
    except Exception as e:
        garde["refus"] = maintenant.isoformat()
        print(f"  ⚠️ {quoi} : lecture refusée ({e})" + (f", celle d'il y a {age:.0f} min sert encore" if garde["lu"] else ""))
    try:
        copie.parent.mkdir(parents=True, exist_ok=True)
        copie.write_text(json.dumps(garde), encoding="utf-8")
    except OSError:
        pass
    return garde["contenu"], age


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


def charger_intraday(ticker: str, intervalle: str = "15m", jours: int = 30, max_age_min: float = 1) -> pd.DataFrame:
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


def lu_le(ticker: str, intervalle: str) -> pd.Timestamp | None:
    """Quand ces bougies ont été lues à la source (UTC). Une source qui refuse laisse resservir les anciennes : à la clôture, il faut le savoir."""
    fichier = CACHE / f"{ticker.replace('^', '_').replace('=', '_')}_{intervalle}.csv"
    return pd.Timestamp(fichier.stat().st_mtime, unit="s") if fichier.exists() else None


OUBLI_MAX_J = 7        # un trou plus ancien est un jour férié, pas un oubli


def journees(bougies: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par jour de cotation, refaite avec des bougies plus courtes."""
    return bougies.groupby(bougies.index.normalize()).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})


def combler(jour: pd.DataFrame, heures: pd.DataFrame | None, maintenant: dt.datetime | None = None) -> pd.DataFrame:
    """Yahoo oublie parfois la journée de la veille pendant toute la séance suivante (vu le 23/12/2026 sur les cinq marchés de config.BOURSES) :
    on la refait avec ses bougies d'une heure. La journée en cours, elle, n'est jamais ajoutée."""
    if heures is None or heures.empty or jour.empty:
        return jour
    auj = pd.Timestamp(maintenant or dt.datetime.now(dt.timezone.utc)).tz_localize(None).normalize()
    refaites = journees(heures[(heures.index < auj) & (heures.index >= auj - pd.Timedelta(days=OUBLI_MAX_J))])
    manquent = refaites[~refaites.index.isin(jour.index)]
    return pd.concat([jour, manquent]).sort_index() if len(manquent) else jour


def en_4h(df1h: pd.DataFrame) -> pd.DataFrame:
    """Reconstitue des bougies 4 h à partir des bougies 1 h."""
    if df1h.empty:
        return df1h
    return df1h.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last",
                                    "Volume": "sum"}).dropna(subset=["Close"])


# ---- Crypto : historique long et temps réel via l'API publique de Coinbase (sans compte, sans clé) ----
COINBASE = "https://api.exchange.coinbase.com/products/{produit}/candles"
PRODUITS_COINBASE = {t: t for t in ("BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD")}
MAX_BOUGIES = 300   # limite de Coinbase par requête


def _coinbase_page(produit: str, debut: pd.Timestamp, fin: pd.Timestamp, granularite: int, session=None) -> pd.DataFrame:
    http = session or requests
    r = http.get(COINBASE.format(produit=produit), timeout=20,
                 params={"granularity": granularite, "start": debut.isoformat() + "Z", "end": fin.isoformat() + "Z"})
    r.raise_for_status()
    lignes = r.json()  # [[temps, bas, haut, ouverture, clôture, volume], ...] du plus récent au plus ancien
    if not lignes:
        return pd.DataFrame(columns=COLONNES)
    df = pd.DataFrame(lignes, columns=["t", "Low", "High", "Open", "Close", "Volume"])
    df.index = pd.to_datetime(df.pop("t"), unit="s")
    return df[COLONNES]


def charger_crypto(ticker: str, minutes: int = 15, jours: int = 365, session=None) -> pd.DataFrame:
    """Bougies crypto en temps réel sur `jours` jours. L'historique est gardé en cache : après le premier
    téléchargement (~120 requêtes pour un an en 15 min), seules les bougies récentes sont redemandées."""
    produit = PRODUITS_COINBASE.get(ticker)
    if not produit:
        return pd.DataFrame(columns=COLONNES)
    CACHE.mkdir(parents=True, exist_ok=True)
    fichier = CACHE / f"coinbase_{produit}_{minutes}m.csv"
    df = _normaliser(pd.read_csv(fichier, index_col=0, parse_dates=True)) if fichier.exists() else \
        pd.DataFrame(columns=COLONNES)
    pas = pd.Timedelta(minutes=minutes)
    fin = pd.Timestamp.now("UTC").tz_localize(None).floor(f"{minutes}min")
    debut = max(fin - pd.Timedelta(days=jours), df.index[-1] - 2 * pas) if len(df) else fin - pd.Timedelta(days=jours)
    morceaux = [df]
    try:
        t = debut
        while t < fin:
            t2 = min(t + pas * MAX_BOUGIES, fin + pas)
            morceaux.append(_coinbase_page(produit, t, t2, minutes * 60, session))
            t = t2
            time.sleep(0.12)   # Coinbase : ~10 requêtes par seconde au maximum
    except Exception as e:
        print(f"  ⚠️ Coinbase {produit} : {e}")
    tout = pd.concat([m for m in morceaux if len(m)]) if any(len(m) for m in morceaux) else df
    tout = _normaliser(tout)
    tout = tout[tout.index >= fin - pd.Timedelta(days=jours)]
    if len(tout):
        tout.to_csv(fichier)
    return tout
