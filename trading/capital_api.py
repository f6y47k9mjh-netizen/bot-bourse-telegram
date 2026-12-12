"""Prix en temps réel depuis l'API officielle de Capital.com (lecture seule : ce module ne passe AUCUN ordre).

Identifiants lus dans les variables d'environnement (secrets GitHub) :
    CAPITAL_API_KEY       clé API générée dans Capital.com (Paramètres > Intégrations API)
    CAPITAL_IDENTIFIANT   e-mail du compte Capital.com
    CAPITAL_MOT_DE_PASSE  mot de passe personnalisé choisi à la création de la clé API
    CAPITAL_DEMO          "1" pour utiliser le serveur du compte démo
Sans ces variables, le module est inactif et l'appli garde les prix gratuits (Yahoo, ~10 min de retard).
"""
import json
import os

import pandas as pd
import requests

from . import config
from .donnees import CACHE

SERVEUR_REEL = "https://api-capital.backend-capital.com/api/v1"
SERVEUR_DEMO = "https://demo-api-capital.backend-capital.com/api/v1"
RESOLUTIONS = {"5m": "MINUTE_5", "15m": "MINUTE_15", "1h": "HOUR", "1d": "DAY"}

# Codes (« epics ») probables sur Capital.com ; vérifiés et corrigés par recherche si besoin.
EPICS = {"GC=F": "GOLD", "SI=F": "SILVER", "PL=F": "PLATINUM", "HG=F": "COPPER", "CL=F": "OIL_CRUDE",
         "BZ=F": "OIL_BRENT", "NG=F": "NATURALGAS", "ZW=F": "WHEAT", "ZC=F": "CORN", "^GSPC": "US500",
         "^NDX": "US100", "^FCHI": "FR40", "^GDAXI": "DE40", "EURUSD=X": "EURUSD", "JPY=X": "USDJPY",
         "BTC-USD": "BTCUSD", "ETH-USD": "ETHUSD", "GDX": "GDX",
         "SOL-USD": "SOLUSD", "XRP-USD": "XRPUSD", "DOGE-USD": "DOGEUSD", "ADA-USD": "ADAUSD", "LINK-USD": "LINKUSD"}


class CapitalCom:
    def __init__(self, cle: str, identifiant: str, mot_de_passe: str, demo: bool = False, session=None):
        self.base = SERVEUR_DEMO if demo else SERVEUR_REEL
        self.http = session or requests.Session()
        r = self.http.post(f"{self.base}/session", headers={"X-CAP-API-KEY": cle},
                           json={"identifier": identifiant, "password": mot_de_passe}, timeout=20)
        r.raise_for_status()
        self.http.headers.update({"CST": r.headers["CST"], "X-SECURITY-TOKEN": r.headers["X-SECURITY-TOKEN"]})
        self._fichier_epics = CACHE / "capital_epics.json"
        try:
            self._epics = json.loads(self._fichier_epics.read_text())
        except Exception:
            self._epics = {}

    @classmethod
    def depuis_env(cls) -> "CapitalCom | None":
        cle, ident, mdp = (os.environ.get(k) for k in ("CAPITAL_API_KEY", "CAPITAL_IDENTIFIANT",
                                                        "CAPITAL_MOT_DE_PASSE"))
        if not (cle and ident and mdp):
            return None
        try:
            return cls(cle, ident, mdp, demo=os.environ.get("CAPITAL_DEMO") == "1")
        except Exception as e:
            print(f"⚠️ connexion Capital.com impossible ({e}) : prix gratuits utilisés")
            return None

    def epic(self, ticker: str) -> str | None:
        """Code Capital.com du marché : celui connu, sinon recherche par nom (mémorisée)."""
        if ticker in self._epics:
            return self._epics[ticker]
        candidat = EPICS.get(ticker)
        if candidat and self.http.get(f"{self.base}/markets/{candidat}", timeout=15).ok:
            trouve = candidat
        else:
            nom = config.CAPITAL_COM.get(ticker, (ticker,))[0]
            r = self.http.get(f"{self.base}/markets", params={"searchTerm": nom}, timeout=15)
            marches = r.json().get("markets", []) if r.ok else []
            exact = [m for m in marches if m.get("instrumentName", "").lower() == nom.lower()]
            trouve = (exact or marches or [{}])[0].get("epic")
        self._epics[ticker] = trouve
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
            self._fichier_epics.write_text(json.dumps(self._epics))
        except Exception:
            pass
        return trouve

    def bougies(self, ticker: str, echelle: str, nombre: int = 1000) -> pd.DataFrame:
        """Bougies Capital.com (prix milieu entre achat et vente), index en UTC sans fuseau."""
        epic = self.epic(ticker)
        if not epic:
            return pd.DataFrame()
        r = self.http.get(f"{self.base}/prices/{epic}", params={"resolution": RESOLUTIONS[echelle],
                                                                "max": nombre}, timeout=20)
        if not r.ok:
            return pd.DataFrame()
        return convertir(r.json().get("prices", []))


def convertir(prix: list[dict]) -> pd.DataFrame:
    def milieu(p, cle):
        v = p.get(cle) or {}
        b, a = v.get("bid"), v.get("ask")
        return (b + a) / 2 if b is not None and a is not None else (b if b is not None else a)
    lignes = [{"t": pd.Timestamp(p["snapshotTimeUTC"]), "Open": milieu(p, "openPrice"),
               "High": milieu(p, "highPrice"), "Low": milieu(p, "lowPrice"), "Close": milieu(p, "closePrice"),
               "Volume": p.get("lastTradedVolume", 0)} for p in prix if p.get("snapshotTimeUTC")]
    if not lignes:
        return pd.DataFrame()
    df = pd.DataFrame(lignes).set_index("t").sort_index()
    df.index = df.index.tz_localize(None) if df.index.tz is not None else df.index
    return df.dropna(subset=["Close"])


def recaler(historique: pd.DataFrame, recent: pd.DataFrame) -> pd.DataFrame:
    """Colle l'historique long (Yahoo) et les bougies récentes Capital.com.

    Les prix Yahoo (souvent des contrats à terme) diffèrent légèrement des prix Capital.com : l'historique
    est mis à l'échelle sur la première bougie commune, pour que tout soit exprimé en prix Capital.com."""
    if recent is None or recent.empty:
        return historique
    if historique is None or historique.empty:
        out = recent.copy()
    else:
        debut = recent.index[0]
        avant = historique[historique.index < debut]
        commun = historique.index[historique.index <= debut]
        if len(commun):
            ratio = recent["Close"].iloc[0] / historique.loc[commun[-1], "Close"]
            avant = avant.copy()
            avant[["Open", "High", "Low", "Close"]] *= ratio
        out = pd.concat([avant, recent])
    out.attrs["source"] = "capital"
    return out[~out.index.duplicated(keep="last")]
