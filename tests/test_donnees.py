"""Prix des actions, téléchargés d'un coup et gardés en mémoire (trading/donnees.py)."""
import numpy as np
import pandas as pd
import pytest

from trading import donnees


def lot(tickers, n=400, prix=100.0):
    """Réponse de yfinance pour plusieurs tickers : colonnes (ticker, champ)."""
    idx = pd.bdate_range(end="2026-06-01", periods=n)
    return pd.concat({t: pd.DataFrame({k: prix for k in ("Open", "High", "Low", "Close", "Volume")}, index=idx) for t in tickers}, axis=1)


@pytest.fixture
def yahoo(monkeypatch, tmp_path):
    import yfinance
    monkeypatch.setattr(donnees, "CACHE", tmp_path)
    appels = []

    def telecharger(tickers, **k):
        appels.append(list(tickers))
        r = yahoo_repond["fait"]
        if isinstance(r, Exception):
            raise r
        return r(tickers)
    yahoo_repond = {"fait": lot}
    monkeypatch.setattr(yfinance, "download", telecharger)
    return appels, yahoo_repond


def test_lot_telecharge_une_fois_puis_garde(yahoo):
    appels, _ = yahoo
    d = donnees.charger_lot(["AAPL", "NVDA"], "1d", "13y", max_age_min=60)
    assert set(d) == {"AAPL", "NVDA"} and list(d["AAPL"].columns) == donnees.COLONNES and len(d["AAPL"]) == 400
    assert set(donnees.charger_lot(["AAPL", "NVDA"], "1d", "13y", max_age_min=60)) == {"AAPL", "NVDA"} and len(appels) == 1
    donnees.charger_lot(["AAPL", "NVDA", "META"], "1d", "13y", max_age_min=60)
    assert appels[-1] == ["META"]                                # seul le nouveau est demandé


def test_lot_en_panne_garde_les_anciens_prix(yahoo):
    """Catch : Yahoo ne répond pas pendant un passage : toutes les actions disparaissent de la page et leurs ordres ne sont plus suivis."""
    _, repond = yahoo
    donnees.charger_lot(["AAPL", "NVDA"], "1d", "13y", max_age_min=60)
    repond["fait"] = ConnectionError("en panne")
    assert set(donnees.charger_lot(["AAPL", "NVDA"], "1d", "13y", max_age_min=0)) == {"AAPL", "NVDA"}
    repond["fait"] = lambda t: lot(["AAPL"], prix=200.0).reindex(columns=pd.MultiIndex.from_product([t, donnees.COLONNES]))        # NVDA revient vide
    d = donnees.charger_lot(["AAPL", "NVDA"], "1d", "13y", max_age_min=0)
    assert d["AAPL"]["Close"].iloc[-1] == 200 and d["NVDA"]["Close"].iloc[-1] == 100


def test_lot_vide_sans_appel(yahoo):
    appels, _ = yahoo
    assert donnees.charger_lot([], "15m", "5d", max_age_min=1) == {} and appels == []


def test_heures_en_temps_universel(yahoo):
    """Catch : bougies de New York lues à l'heure de New York : un ordre suivi avec 5 heures de décalage."""
    _, repond = yahoo

    def ny(tickers):
        x = lot(tickers, 30)
        x.index = pd.date_range("2026-06-01 09:30", periods=30, freq="15min", tz="America/New_York")
        return x
    repond["fait"] = ny
    d = donnees.charger_lot(["AAPL"], "15m", "5d", max_age_min=1, minimum=1)
    assert d["AAPL"].index[0] == pd.Timestamp("2026-06-01 13:30") and d["AAPL"].index.tz is None
