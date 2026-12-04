import numpy as np
import pandas as pd
import pytest

from trading import actualites, config, intermarche
from trading import indicateurs as ind
from trading.backtest import evaluer, rendements_strategie
from trading.moteur import analyser_actif
from trading.strategies import STRATEGIES


def marche(n=2000, derive=0.0004, vol=0.01, graine=0):
    rng = np.random.default_rng(graine)
    close = 100 * np.exp(np.cumsum(rng.normal(derive, vol, n)))
    idx = pd.bdate_range("2015-01-01", periods=n)
    hi = close * (1 + rng.uniform(0, 0.01, n))
    lo = close * (1 - rng.uniform(0, 0.01, n))
    return pd.DataFrame({"Open": close, "High": hi, "Low": lo, "Close": close, "Volume": 1e6}, index=idx)


def test_rsi_bornes():
    r = ind.rsi(marche().Close).dropna()
    assert r.between(0, 100).all()


def test_rsi_tendance_pure():
    s = pd.Series(np.arange(1.0, 60.0))
    assert ind.rsi(s).iloc[-1] == 100


def test_atr_positif():
    assert (ind.atr(marche()).dropna() > 0).all()


@pytest.mark.parametrize("nom", list(STRATEGIES))
def test_strategies_positions_valides(nom):
    df = marche()
    pos = STRATEGIES[nom](df)
    assert len(pos) == len(df)
    assert set(np.unique(pos.dropna())) <= {-1.0, 0.0, 1.0}


def test_pas_de_biais_anticipation():
    """Une position décidée le jour t ne doit pas capter le rendement du jour t."""
    df = marche(300)
    pos = pd.Series(0.0, index=df.index)
    pos.iloc[100] = 1.0
    r = rendements_strategie(df, pos, cout=0)
    attendu = df.Close.pct_change().iloc[101]
    assert r.iloc[100] == 0 and r.iloc[101] == pytest.approx(attendu)


def test_tendance_haussiere_gagnante_pour_suivi_tendance():
    df = marche(derive=0.002, vol=0.005)
    pos = STRATEGIES["Croisement MM 50/200"](df)
    assert evaluer(rendements_strategie(df, pos), pos).rendement_annuel > 0.1


def test_moteur_tendance_haussiere_donne_achat():
    df = marche(derive=0.002, vol=0.005)
    actif = config.ACTIFS[0]
    s = analyser_actif(actif, df, {"dollar": 0, "taux": 0, "vix": 15}, avec_news=False)
    assert s.decision == "ACHAT"
    assert s.stop < s.prix < s.tp1 < s.tp2
    # risque = 1 % du capital
    assert (s.prix - s.stop) * s.taille == pytest.approx(config.CAPITAL_DEFAUT * config.RISQUE_PAR_TRADE, rel=1e-6)


def test_moteur_tendance_baissiere_donne_vente():
    df = marche(derive=-0.002, vol=0.005)
    s = analyser_actif(config.ACTIFS[0], df, {"dollar": 0, "taux": 0, "vix": 15}, avec_news=False)
    assert s.decision == "VENTE" and s.stop > s.prix > s.tp2


def test_intermarche_or_dollar_fort_negatif():
    sc, raisons = intermarche.score("Métaux précieux", "Or", {"dollar": 1, "taux": 1, "vix": 14})
    assert sc < 0 and raisons


def test_sentiment_news():
    res = actualites.analyser([{"titre": "Gold prices surge to record high as Fed signals rate cut", "lien": ""},
                               {"titre": "Gold slips on profit-taking", "lien": ""}],
                              config.OR_HAUSSIER, config.OR_BAISSIER)
    assert res["score"] > 0
    assert "FOMC / Fed" not in res["evenements"]
    assert actualites.analyser([{"titre": "FOMC meeting this week", "lien": ""}])["evenements"] == ["FOMC / Fed"]


def test_site_detection_changements_et_json():
    import json
    from trading.site import _propre, detecter_changements
    e = lambda dec, ok: {"decision": dec, "valide": ok, "prix": 100.0, "stop": 95.0, "tp1": 105.0, "tp2": 110.0}
    actuels = [{"ticker": "GC=F", "nom": "Or", "echelles": {"1h": e("ACHAT", True), "5m": e("VENTE", False)}}]
    # premier passage : seul l'ordre validé déclenche une alerte (le 5 min non validé est ignoré)
    assert [(c["tf"], c["vers"]) for c in detecter_changements(actuels, None)[0]] == [("1h", "ACHAT")]
    prec = {"actifs": [{"ticker": "GC=F", "echelles": {"1h": e("ACHAT", True), "5m": e("VENTE", True)}}]}
    assert [(c["tf"], c["de"], c["vers"]) for c in detecter_changements(actuels, prec)[0]] == [("5m", "VENTE", "NEUTRE")]
    # pendant une annonce, le 5 min et le 1 h sont gelés : aucune alerte, état conservé
    chg, etats = detecter_changements(actuels, prec, gelees=("5m", "1h"))
    assert chg == [] and etats["GC=F|5m"] == "VENTE"
    assert json.dumps(_propre({"x": float("nan"), "y": [1.0, float("inf")]}), allow_nan=False)


def test_site_charge_etat_depuis_dossier(tmp_path):
    import json
    from trading.site import charger_precedent
    (tmp_path / "signaux.json").write_text(json.dumps({"actifs": [{"ticker": "GC=F", "decision": "VENTE"}]}))
    prec, journal = charger_precedent(str(tmp_path))
    assert prec["actifs"][0]["decision"] == "VENTE" and journal == []


def test_bootstrap_proba():
    from trading.robustesse import bootstrap_proba
    assert bootstrap_proba(np.array([0.01, 0.02, 0.03])) == 1.0
    assert bootstrap_proba(np.array([-0.01, -0.02])) == 0.0
    assert 0.3 < bootstrap_proba(np.array([0.02, -0.02] * 20)) < 0.7


def test_validation_tendance_forte_est_validee():
    df = marche(n=3000, derive=0.0015, vol=0.008)
    s = analyser_actif(config.ACTIFS[0], df, {"dollar": 0, "taux": 0, "vix": 15}, avec_news=False)
    assert s.decision == "ACHAT" and s.validation is not None
    assert s.validation.nb_trades >= 1 and 0 <= s.validation.taux_reussite <= 1


def test_marche_aleatoire_rarement_valide():
    """Sur des marchés sans tendance, l'examen doit refuser presque tous les ordres."""
    valides = 0
    for g in range(8):
        df = marche(n=3000, derive=0.0, vol=0.012, graine=100 + g)
        s = analyser_actif(config.ACTIFS[0], df, {"dollar": 0, "taux": 0, "vix": 15}, avec_news=False)
        valides += bool(s.validation and s.validation.valide)
    assert valides <= 1


def _intraday(n, freq, derive, graine=1, fin="2026-12-02 15:00"):
    rng = np.random.default_rng(graine)
    c = 100 * np.exp(np.cumsum(rng.normal(derive, 0.002, n)))
    idx = pd.date_range(end=fin, periods=n, freq=freq)
    return pd.DataFrame({"Open": c, "High": c * 1.001, "Low": c * 0.999, "Close": c, "Volume": 1}, index=idx)


def test_intraday_reperages_et_timing():
    from trading import intraday
    d15, d1h, jour = _intraday(600, "15min", 0.0003), _intraday(300, "1h", 0.0006), marche(400)
    r = intraday.analyser(d15, d1h, jour, "ACHAT", maintenant=pd.Timestamp("2026-12-02 15:05"))
    assert r["ouvert"] and r["timing"] in ("maintenant", "attendre")
    assert all(x["eta_min"] >= 15 for x in r["reperages"])
    assert len({x["type"] for x in r["reperages"]}) == len(r["reperages"])  # un repérage par type


def test_intraday_marche_ferme():
    from trading import intraday
    d15, d1h = _intraday(600, "15min", 0.0), _intraday(300, "1h", 0.0)
    r = intraday.analyser(d15, d1h, marche(400), "ACHAT", maintenant=pd.Timestamp("2026-12-03 09:00"))
    assert not r["ouvert"] and r["timing"] == "ferme" and r["reperages"] == []


def test_eta_texte():
    from trading.intraday import eta_texte
    assert eta_texte(20) == "d'ici 15 min environ" and eta_texte(40) == "d'ici 30 min environ"
    assert "plus tard" in eta_texte(10_000)


def test_bougies_4h():
    from trading.donnees import en_4h
    d = en_4h(_intraday(40, "1h", 0.0))
    assert len(d) == 10 and (d["High"] >= d["Close"]).all()


def test_message_capital_com():
    from trading.site import message_alerte
    m = message_alerte([{"ticker": "GC=F", "nom": "Or", "tf": "15m", "de": "NEUTRE", "vers": "ACHAT",
                         "prix": 3650.0, "stop": 3630.0, "tp1": 3670.0, "tp2": 3690.0}], None)
    assert "« Gold »" in m and "Stop loss 3 630,00" in m and "20:1" in m


def test_confirmation_multi_echelles():
    from trading.site import confirmer_echelles
    e = lambda d, v=True: {"decision": d, "valide": v}
    ech = {"15m": e("ACHAT"), "1h": e("ACHAT", False), "4h": e("NEUTRE"), "1d": e("VENTE", False)}
    confirmer_echelles(ech)
    assert ech["15m"]["valide"] is False and ech["15m"]["contredit"]  # le 1 jour dit l'inverse
    ech = {"15m": e("ACHAT"), "1h": e("ACHAT", False), "4h": e("NEUTRE"), "1d": e("NEUTRE")}
    confirmer_echelles(ech)
    assert ech["15m"]["valide"] and ech["15m"]["confirme_par"] == ["1h"]
    ech = {"15m": e("ACHAT"), "1h": e("NEUTRE"), "1d": e("NEUTRE")}
    confirmer_echelles(ech)
    assert not ech["15m"]["valide"]  # personne ne confirme


def test_cout_par_produit():
    from trading.backtest import rendements_strategie
    df = marche(300)
    pos = pd.Series(1.0, index=df.index)
    df.attrs["cout"] = 0.01
    cher = rendements_strategie(df, pos).iloc[1]
    df.attrs["cout"] = 0.0
    assert cher == pytest.approx(rendements_strategie(df, pos).iloc[1] - 0.01)
    assert config.cout("BTC-USD") > config.cout("GC=F")


def test_validation_refuse_si_recemment_perdant(monkeypatch):
    from trading import robustesse
    gains = [0.02] * 30 + [-0.01] * 12        # très bon par le passé, perdant sur la fin
    monkeypatch.setattr(robustesse, "trades_sl_tp", lambda *a, **k: np.array(gains))
    v = robustesse.valider(marche(100), None, 1, [])
    assert not v.valide and any("récents" in m for m in v.motifs)


def test_calendrier_blocage():
    import datetime as dt
    from trading import calendrier
    t0 = dt.datetime(2026, 12, 4, 13, 0, tzinfo=dt.timezone.utc)
    evs = [{"title": "CPI m/m", "country": "USD", "impact": "High", "date": "2026-12-04T08:30:00-05:00"},
           {"title": "Bank Holiday", "country": "JPY", "impact": "High", "date": "2026-12-04T09:00:00-05:00"},
           {"title": "ISM Services PMI", "country": "USD", "impact": "High", "date": "2026-12-04T15:00:00-05:00"}]
    c = calendrier.charger(t0, evs)
    assert c["blocage"]["nom"] == "inflation" and c["blocage"]["dans_min"] == 30
    assert [e["nom"] for e in c["prochaines"]] == ["inflation", "activité ISM"]
    assert calendrier.charger(t0 + dt.timedelta(hours=2), evs)["blocage"] is None


def test_bilan_reel_du_journal():
    from trading.site import evaluer_journal
    idx = pd.date_range("2026-12-01 10:00", periods=6, freq="5min")
    df = pd.DataFrame({"High": [101, 102, 103, 106, 104, 104], "Low": [99, 100, 101, 102, 97, 97],
                       "Close": [100, 101, 102, 105, 98, 98]}, index=idx)
    base = {"ticker": "X", "date": "2026-12-01T10:00+00:00", "prix": 100.0}
    j = evaluer_journal([dict(base, vers="ACHAT", stop=98.0, tp2=105.0),     # TP touché à 10:15 avant le stop
                         dict(base, vers="VENTE", stop=103.0, tp2=96.0),     # stop touché à 10:10
                         dict(base, vers="ACHAT", stop=90.0, tp2=120.0)],    # rien encore
                        {"X": df})
    assert [x["resultat"] for x in j] == ["gagne", "perdu", "en_cours"]


def test_trades_sl_tp_rejoue_l_ordre():
    from trading.robustesse import trades_sl_tp
    idx = pd.date_range("2026-01-01", periods=6, freq="h")
    df = pd.DataFrame({"High": [100, 101, 103, 101, 99, 99], "Low": [100, 99.5, 100.5, 97, 96, 96],
                       "Close": [100, 100, 102, 98, 97, 97]}, index=idx)
    df.attrs["cout"] = 0.0
    atr = np.ones(6)
    pos = pd.Series([1, 1, 0, 0, 0, 0.0], index=idx)
    # entrée à 100 : stop 99 (1 ATR) ; la bougie 1 touche 99,5 -> pas de stop ; bougie 2 touche 103 >= TP 102
    assert trades_sl_tp(df, pos, 1, 1.0, 2.0, atr) == pytest.approx([0.02])
    # stop serré à 0,4 ATR (99,6) : touché dès la bougie 1 -> perte
    assert trades_sl_tp(df, pos, 1, 0.4, 2.0, atr) == pytest.approx([-0.004])
    # vente à découvert à 100 : stop 103 touché bougie 2 (haut = 103) avant le TP 96 -> perte
    pos_v = pd.Series([-1, 0, 0, 0, 0, 0.0], index=idx)
    assert trades_sl_tp(df, pos_v, -1, 3.0, 4.0, atr) == pytest.approx([-0.03])
    # stop plus large (103,5) : le TP 96 est touché bougie 4 -> gain
    assert trades_sl_tp(df, pos_v, -1, 3.5, 4.0, atr) == pytest.approx([0.04])


def test_capital_conversion_et_recalage():
    from trading import capital_api
    prix = [{"snapshotTimeUTC": f"2026-12-04T10:0{i}:00", "openPrice": {"bid": 99 + i, "ask": 101 + i},
             "highPrice": {"bid": 101 + i, "ask": 103 + i}, "lowPrice": {"bid": 97 + i, "ask": 99 + i},
             "closePrice": {"bid": 99 + i, "ask": 101 + i}, "lastTradedVolume": 5} for i in range(3)]
    recent = capital_api.convertir(prix)
    assert list(recent["Close"]) == [100, 101, 102] and recent.index.tz is None
    idx = pd.date_range("2026-12-04 09:55", periods=7, freq="min")
    yahoo = pd.DataFrame({c: 50.0 for c in ("Open", "High", "Low", "Close")} | {"Volume": 1}, index=idx)
    fusion = capital_api.recaler(yahoo, recent)
    # l'historique Yahoo est remis à l'échelle Capital.com (50 -> 100) et les bougies récentes sont celles de Capital.com
    assert fusion["Close"].iloc[0] == pytest.approx(100) and list(fusion["Close"].iloc[-3:]) == [100, 101, 102]
    assert fusion.attrs["source"] == "capital"


def test_capital_inactif_sans_secrets(monkeypatch):
    from trading.capital_api import CapitalCom
    for k in ("CAPITAL_API_KEY", "CAPITAL_IDENTIFIANT", "CAPITAL_MOT_DE_PASSE"):
        monkeypatch.delenv(k, raising=False)
    assert CapitalCom.depuis_env() is None


def test_capital_session_et_recherche_epic(tmp_path, monkeypatch):
    from trading import capital_api
    monkeypatch.setattr(capital_api, "CACHE", tmp_path)

    class Rep:
        def __init__(self, ok=True, data=None, headers=None):
            self.ok, self._d, self.headers = ok, data or {}, headers or {}
        def json(self):
            return self._d
        def raise_for_status(self):
            pass

    class Session:
        headers = {}
        appels = []
        def post(self, url, headers=None, json=None, timeout=None):
            assert url.endswith("/session") and headers["X-CAP-API-KEY"] == "k"
            return Rep(headers={"CST": "c", "X-SECURITY-TOKEN": "t"})
        def get(self, url, params=None, timeout=None):
            self.appels.append(url)
            if url.endswith("/markets/GDX"):
                return Rep(ok=False)                       # code deviné faux -> recherche par nom
            if url.endswith("/markets"):
                return Rep(data={"markets": [{"epic": "AUTRE", "instrumentName": "Autre"},
                                             {"epic": "GDX.US", "instrumentName": "VanEck Vectors Gold Miners ETF"}]})
            if "/prices/GDX.US" in url:
                assert params["resolution"] == "MINUTE_5"
                return Rep(data={"prices": [{"snapshotTimeUTC": "2026-12-04T15:30:00",
                                             "closePrice": {"bid": 79.9, "ask": 80.1}, "openPrice": {"bid": 79.9, "ask": 80.1},
                                             "highPrice": {"bid": 80.4, "ask": 80.6}, "lowPrice": {"bid": 79.4, "ask": 79.6}}]})
            return Rep(ok=False)

    c = capital_api.CapitalCom("k", "moi", "mdp", demo=True, session=Session())
    assert c.base == capital_api.SERVEUR_DEMO and c.http.headers["CST"] == "c"
    b = c.bougies("GDX", "5m")
    assert b["Close"].iloc[0] == pytest.approx(80.0) and c.epic("GDX") == "GDX.US"
