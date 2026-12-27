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
    assert ech["15m"]["valide"] and ech["15m"]["contredit"]           # le 1 jour dit l'inverse : montré, mais plus refusé (demandé le 27/12/2026)
    ech = {"15m": e("ACHAT"), "1h": e("ACHAT", False), "4h": e("NEUTRE"), "1d": e("NEUTRE")}
    confirmer_echelles(ech)
    assert ech["15m"]["valide"] and ech["15m"]["confirme_par"] == ["1h"]
    ech = {"15m": e("ACHAT"), "1h": e("NEUTRE"), "1d": e("NEUTRE")}
    confirmer_echelles(ech)
    assert ech["15m"]["valide"] and ech["15m"]["confirme_par"] == []  # personne ne contredit : gardé


@pytest.mark.parametrize("n,bon", [(9, False), (10, True), (19, True)])
def test_dix_trades_suffisent_a_l_examen(monkeypatch, n, bon):
    """Assoupli le 27/12/2026, à la demande de l'utilisateur. Le reste de l'examen ne bouge pas : 95 % de fiabilité, 1,4 fois plus de gains que de pertes."""
    from trading import robustesse
    monkeypatch.setattr(robustesse, "choisir_regle", lambda *a: ("atr", 1.0, 2.0, False))
    df = pd.DataFrame({"Close": 1.0}, index=pd.date_range("2024-01-01", periods=300))
    rejoue = lambda trades: monkeypatch.setattr(robustesse, "trades_sl_tp", lambda *a: np.array(trades[:n]))
    rejoue([1.5, 1.5, -1.0] * 7)
    v = robustesse.valider(df, df["Close"], 1, [])
    assert v.valide is bon and (bon or "minimum 10" in v.motifs[0])
    rejoue([1.0, -1.0] * 10)
    assert not robustesse.valider(df, df["Close"], 1, []).valide


def test_quinze_trades_en_15_minutes():
    from types import SimpleNamespace
    from trading.site import durcir_15m
    def reste(n, proba):
        v = SimpleNamespace(valide=True, nb_trades=n, proba_esperance_pos=proba, motifs=[])
        durcir_15m(v)
        return v.valide
    assert [reste(15, .97), reste(14, .99), reste(60, .96)] == [True, False, False]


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


def test_trades_sl_tp_rejoue_l_ordre():
    from trading.robustesse import trades_sl_tp
    idx = pd.date_range("2026-01-01", periods=6, freq="h")
    df = pd.DataFrame({"High": [100, 101, 103, 101, 99, 99], "Low": [100, 99.5, 100.5, 97, 96, 96],
                       "Close": [100, 100, 102, 98, 97, 97]}, index=idx)
    df.attrs["cout"] = 0.0
    atr = np.ones(6)
    pos = pd.Series([1, 1, 0, 0, 0, 0.0], index=idx)
    # résultats en R : entrée 100, stop 99 (1 ATR), TP 102 (2 ATR) touché bougie 2 -> +2 R
    assert trades_sl_tp(df, pos, 1, ("atr", 1.0, 2.0), atr) == pytest.approx([2.0])
    # stop serré à 0,4 ATR (99,6) : touché dès la bougie 1 -> −1 R
    assert trades_sl_tp(df, pos, 1, ("atr", 0.4, 2.0), atr) == pytest.approx([-1.0])
    # vente à 100 : stop 103 touché bougie 2 (haut = 103) avant le TP 96 -> −1 R
    pos_v = pd.Series([-1, 0, 0, 0, 0, 0.0], index=idx)
    assert trades_sl_tp(df, pos_v, -1, ("atr", 3.0, 4.0), atr) == pytest.approx([-1.0])
    # stop plus large (103,5) : le TP 96 est touché bougie 4 -> +4/3,5 R
    assert trades_sl_tp(df, pos_v, -1, ("atr", 3.5, 4.0), atr) == pytest.approx([4 / 3.5])


def test_stop_derriere_le_creux():
    from trading.robustesse import distances, MARGE_STOP
    H = np.array([105, 104, 103, 106, 107.0])
    L = np.array([100, 97, 99, 101, 103.0])
    # achat à 106 sur la dernière bougie, creux des 5 bougies = 97 -> stop à 97 − 0,25 ATR (ATR = 3)
    d_sl, d_tp = distances(H, L, 4, 106.0, 3.0, 1, ("creux", 5, 2.0))
    assert d_sl == pytest.approx(106 - 97 + MARGE_STOP * 3) and d_tp == pytest.approx(2 * d_sl)
    # vente à 102 : sommet des 3 dernières bougies = 107 -> stop à 107 + 0,25 ATR
    assert distances(H, L, 4, 102.0, 3.0, -1, ("creux", 3, 2.0))[0] == pytest.approx(107 - 102 + MARGE_STOP * 3)
    # distance bornée à 4 ATR
    assert distances(H, L, 4, 120.0, 2.0, 1, ("creux", 5, 2.0))[0] == pytest.approx(8.0)


def test_break_even():
    from trading.robustesse import trades_sl_tp
    idx = pd.date_range("2026-01-01", periods=6, freq="h")
    # achat à 100, stop 99, TP 103 : le prix monte à 101,5 (+1,5 R) puis redescend à 98
    df = pd.DataFrame({"High": [100, 101.5, 101, 100, 99, 99], "Low": [100, 100.2, 99.9, 98, 98, 98],
                       "Close": [100, 101, 100, 98, 98, 98]}, index=idx)
    df.attrs["cout"] = 0.0
    pos, atr = pd.Series([1, 0, 0, 0, 0, 0.0], index=idx), np.ones(6)
    assert trades_sl_tp(df, pos, 1, ("atr", 1.0, 3.0, False), atr) == pytest.approx([-1.0])  # stop fixe : perte
    assert trades_sl_tp(df, pos, 1, ("atr", 1.0, 3.0, True), atr) == pytest.approx([0.0])    # remonté : 0


def test_rapport_et_monte_carlo():
    from trading.site import monte_carlo, rapport_tests
    from trading.robustesse import Validation
    r = np.array([2.0, -1.0] * 30)                       # 50 % de réussite, gains 2 R : espérance +0,5 R
    mc = monte_carlo(r, 100, nb_sim=2000)
    assert mc["proba_gain"] > 0.9 and mc["p5"] < mc["mediane"] < mc["p95"] and mc["serie_pertes_p90"] >= 3
    v = Validation(1, 60, .5, 2, -1, .5, 2, .99, .5, 9, True, [], regle=["atr", 2, 4, False], regle_texte="x", trades=r)
    rap = rapport_tests([("Or", "1h", v, True), ("Or", "4h", None, False)])
    assert rap["global"]["n"] == 60 and rap["valides"]["esperance_r"] == pytest.approx(0.5) and len(rap["simulations"]) == 2
    assert monte_carlo(r[:5], 20) is None


def test_stabilisation_anti_clignotement():
    from trading.site import stabiliser
    v_ok = {"proba_esperance_pos": 0.98, "profit_factor": 2.0, "nb_trades": 30}
    v_bof = {"proba_esperance_pos": 0.93, "profit_factor": 1.5, "nb_trades": 30}
    v_mauvais = {"proba_esperance_pos": 0.60, "profit_factor": 0.9, "nb_trades": 30}
    act = lambda valide, v, dec="VENTE": [{"ticker": "SI=F", "echelles": {"1h": {"decision": dec, "valide": valide, "validation": v}}}]
    a1 = act(True, v_ok); stabiliser(a1, None)
    e = a1[0]["echelles"]["1h"]; assert not e["valide"] and e["en_attente"]          # 1re fois : on attend
    a2 = act(True, v_ok); stabiliser(a2, {"actifs": a1})
    assert a2[0]["echelles"]["1h"]["valide"]                                         # 2e fois de suite : affiché
    a3 = act(False, v_bof); stabiliser(a3, {"actifs": a2})
    assert a3[0]["echelles"]["1h"]["valide"]                                         # léger recul : reste affiché
    a4 = act(False, v_mauvais); stabiliser(a4, {"actifs": a3})
    assert not a4[0]["echelles"]["1h"]["valide"]                                     # nette dégradation : retiré
    a5 = act(False, v_ok, "ACHAT"); stabiliser(a5, {"actifs": a3})
    assert not a5[0]["echelles"]["1h"]["valide"] and a5[0]["echelles"]["1h"]["presque"]  # sens inversé : retiré


def test_notification_ntfy(monkeypatch):
    from trading import site
    envoye = {}
    class Rep:
        ok = True
    monkeypatch.setattr(site.requests, "post", lambda url, json=None, timeout=None: envoye.update(url=url, **json) or Rep())
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    assert site.notifier_ntfy("x", None) is False
    monkeypatch.setenv("NTFY_TOPIC", "sujet-test")
    assert site.notifier_ntfy("🔴 *VENDRE Argent* — échelle 1 heure\nStop 45", "https://site/")
    assert envoye["topic"] == "sujet-test" and envoye["title"] == "🔴 VENDRE Argent — échelle 1 heure" and envoye["click"] == "https://site/"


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


def test_mise_selon_surete():
    from trading.site import echelle_vers_dict
    from trading import config
    df = marche(n=3000, derive=0.0015, vol=0.008)
    s = analyser_actif(config.ACTIFS[0], df, {"dollar": 0, "taux": 0, "vix": 15}, avec_news=False)
    d = echelle_vers_dict(s, df)
    attendu = config.RISQUE_PAR_TRADE if s.validation.proba_esperance_pos >= config.PROBA_TRES_SUR else config.RISQUE_REDUIT
    assert d["risque"] == attendu


def test_examen_plus_strict_en_15m():
    from trading.site import durcir_15m
    from trading.robustesse import Validation
    base = dict(sens=-1, taux_reussite=.5, gain_moyen=2, perte_moyenne=-1, esperance=.3, profit_factor=1.8,
                proba_esperance_pos=.98, esperance_recente=.2, annees_testees=.2, valide=True)
    v = Validation(nb_trades=12, motifs=[], **base)
    durcir_15m(v)
    assert not v.valide and "15 min" in v.motifs[-1]
    v2 = Validation(nb_trades=18, motifs=[], **base)
    durcir_15m(v2)
    assert v2.valide


def test_performances_reelles_du_journal():
    from trading.site import evaluer_journal
    # dates relatives à aujourd'hui : un ordre sans stop ni objectif touché reste « en cours »
    debut = pd.Timestamp.now("UTC").floor("15min") - pd.Timedelta(hours=2)
    idx = pd.date_range(debut.tz_localize(None), periods=6, freq="15min")
    df = pd.DataFrame({"High": [101, 102, 103, 106, 104, 104], "Low": [99, 100, 101, 102, 97, 97],
                       "Close": [100, 101, 102, 105, 98, 98]}, index=idx)
    base = {"ticker": "X", "tf": "1h", "date": (debut - pd.Timedelta(minutes=1)).isoformat(timespec="minutes"),
            "prix": 100.0}
    j = evaluer_journal([dict(base, vers="ACHAT", stop=98.0, tp2=105.0),             # TP 105 touché à 10:45 -> +2,5 R
                         dict(base, vers="VENTE", stop=103.0, tp2=96.0),             # stop 103 touché à 10:30 -> −1 R
                         dict(base, vers="ACHAT", stop=98.5, tp2=110.0, be=True),    # +1 R (101,5) atteint, puis retour à 100 -> 0 R
                         dict(base, vers="ACHAT", stop=90.0, tp2=120.0),             # rien encore
                         dict(base, tf=None, vers="ACHAT", stop=90.0, tp2=120.0)],   # ancien format : ignoré
                        {"X": df})
    assert [x.get("resultat") for x in j] == ["gagne", "perdu", "neutre", "en_cours", None]
    assert j[0]["r"] == pytest.approx(2.5) and j[1]["r"] == -1.0 and j[2]["r"] == 0.0
    assert len(j[0]["courbe"]["t"]) == len(j[0]["courbe"]["c"]) == 6 and "courbe" not in j[4]   # courbe pour la page


def test_crypto_coinbase_pagination_et_cache(tmp_path, monkeypatch):
    from trading import donnees
    monkeypatch.setattr(donnees, "CACHE", tmp_path)
    monkeypatch.setattr(donnees.time, "sleep", lambda s: None)
    appels = []

    class Session:
        def get(self, url, params=None, timeout=None):
            appels.append(params)
            d, f = pd.Timestamp(params["start"][:-1]), pd.Timestamp(params["end"][:-1])
            ts = pd.date_range(d, f, freq="15min", inclusive="left")
            class R:
                def raise_for_status(self): pass
                def json(self):   # du plus récent au plus ancien, comme Coinbase
                    return [[int(t.timestamp()), 99, 101, 100, 100.5, 3] for t in reversed(ts)]
            return R()

    df = donnees.charger_crypto("ETH-USD", 15, 10, session=Session())
    assert len(appels) == 4 and 900 <= len(df) <= 962 and df.index.is_monotonic_increasing   # 10 jours = 960 bougies
    n = len(appels)
    df2 = donnees.charger_crypto("ETH-USD", 15, 10, session=Session())
    assert len(appels) - n == 1 and len(df2) >= len(df) - 1                                  # ensuite : 1 seule requête
    assert donnees.charger_crypto("GC=F", 15, 10, session=Session()).empty


def test_trades_sans_limite_de_duree():
    from trading.robustesse import trades_sl_tp
    # achat à 100, stop 90, TP 110 : ni l'un ni l'autre pendant 48 h, puis le TP est touché à la bougie 60 -> +1 R
    idx = pd.date_range("2026-01-01", periods=80, freq="1h")
    c = np.full(80, 100.0); c[60:] = 111.0
    df = pd.DataFrame({"High": c + 0.5, "Low": c - 0.5, "Close": c}, index=idx)
    df.attrs["cout"] = 0.0
    pos = pd.Series(0.0, index=idx); pos.iloc[0] = 1
    assert trades_sl_tp(df, pos, 1, ("atr", 10.0, 10.0), np.ones(80)) == pytest.approx([1.0])


def test_pause_sur_resultats_reels():
    import datetime as dt
    from trading.site import appliquer_pauses, pauses_reelles
    maint = dt.datetime.now(dt.timezone.utc)
    o = lambda jours, r, tick="ETH-USD": {"ticker": tick, "tf": "15m", "vers": "VENTE", "resultat": "perdu" if r < 0 else "gagne",
                                          "r": r, "date": (maint - dt.timedelta(days=jours)).isoformat()}
    j = [o(1, -1), o(2, -1), o(3, -1), o(4, 2), o(5, -1), o(30, -1), o(1, -1, "BTC-USD")]
    p = pauses_reelles(j)
    assert p == {("ETH-USD", "15m", "VENTE"): (5, -2.0)}        # BTC : 1 seul ordre ; l'ordre de 30 jours ne compte pas
    ech = {"15m": {"decision": "VENTE", "valide": True, "validation": {"motifs": []}},
           "1h": {"decision": "VENTE", "valide": True, "validation": {"motifs": []}}}
    appliquer_pauses("ETH-USD", ech, p)
    assert not ech["15m"]["valide"] and ech["15m"]["pause"] and "en pause" in ech["15m"]["validation"]["motifs"][0]
    assert ech["1h"]["valide"]


def test_pause_prime_sur_anti_clignotement():
    from trading.site import stabiliser
    v = {"proba_esperance_pos": 0.98, "profit_factor": 2.0, "nb_trades": 30}
    avant = [{"ticker": "X", "echelles": {"1h": {"decision": "VENTE", "valide": True, "validation": v}}}]
    apres = [{"ticker": "X", "echelles": {"1h": {"decision": "VENTE", "valide": False, "pause": True, "validation": v}}}]
    stabiliser(apres, {"actifs": avant})
    assert not apres[0]["echelles"]["1h"]["valide"]


def test_filtre_bitcoin():
    from trading.site import filtre_bitcoin
    e = lambda d, v=True: {"decision": d, "valide": v, "validation": {"motifs": []}}
    act = [{"ticker": "BTC-USD", "categorie": "Crypto", "echelles": {"1h": e("VENTE", False), "4h": e("ACHAT", False)}},
           {"ticker": "SOL-USD", "categorie": "Crypto", "echelles": {"1h": e("ACHAT"), "4h": e("ACHAT")}},
           {"ticker": "GC=F", "categorie": "Métaux précieux", "echelles": {"1h": e("ACHAT")}}]
    filtre_bitcoin(act)
    assert not act[1]["echelles"]["1h"]["valide"] and "Bitcoin" in act[1]["echelles"]["1h"]["validation"]["motifs"][0]
    assert act[1]["echelles"]["4h"]["valide"] and act[2]["echelles"]["1h"]["valide"]


def test_ordre_suivi_au_dela_de_48h():
    from trading.site import evaluer_journal
    debut = pd.Timestamp.now("UTC").floor("15min").tz_localize(None) - pd.Timedelta(hours=60)
    idx = pd.date_range(debut, periods=240, freq="15min")     # 60 h de bougies, le stop n'est touché qu'à 50 h
    low = np.full(240, 99.5); low[200] = 97.0
    df = pd.DataFrame({"High": 100.5, "Low": low, "Close": 100.2}, index=idx)
    j = evaluer_journal([{"ticker": "X", "tf": "4h", "date": (debut - pd.Timedelta(minutes=1)).isoformat() + "+00:00",
                          "vers": "ACHAT", "prix": 100.0, "stop": 98.0, "tp1": 102.0, "tp2": 104.0}], {"X": df})[0]
    assert j["resultat"] == "perdu" and j["r"] == -1.0   # plus de clôture à 48 h : le stop touché à 50 h compte


def _echelle(decision="VENTE", valide=True, prix=83.84):
    return {"decision": decision, "valide": valide, "prix": prix, "stop": prix + 1.1, "tp1": prix - 1.1,
            "tp2": prix - 2.2, "be": False, "validation": {"motifs": []}}


def test_ordre_termine_ne_revient_pas():
    """Cas réel (Brent 4 h, 16/12) : vente à 82,32, stop touché, mais le marché reste « vente ».
    L'ordre ne doit pas être reproposé avec de nouveaux niveaux."""
    import datetime as dt
    from trading.site import suivre_ordres, detecter_changements, message_alerte
    t0 = dt.datetime(2026, 12, 16, 13, 0, tzinfo=dt.timezone.utc)
    journal = [{"date": "2026-12-16T05:28+00:00", "ticker": "BZ=F", "nom": "Brent", "tf": "4h", "de": "NEUTRE",
                "vers": "VENTE", "prix": 82.32, "stop": 83.41, "tp1": 81.23, "tp2": 80.13, "resultat": "perdu",
                "r": -1.0, "fin": "2026-12-16T12:45:00"}]
    prec = {"etats": {"BZ=F|4h": "VENTE"}, "actifs": [{"ticker": "BZ=F", "echelles": {"4h": _echelle()}}]}
    act = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle()}}]
    suivre_ordres(act, journal, prec, t0)
    e = act[0]["echelles"]["4h"]
    assert not e["valide"] and e["joue"]["resultat"] == "perdu" and "déjà joué" in e["validation"]["motifs"][0]
    chg, etats = detecter_changements(act, prec)
    assert etats["BZ=F|4h"] == "NEUTRE" and chg[0]["joue"] == "stop touché"
    assert "Ne le reprends pas" in message_alerte(chg, None)
    # passes suivantes : toujours « vente » sur le marché -> toujours bloqué (le verrou est mémorisé)
    journal2 = journal + chg
    for h in (1, 30):
        act2 = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle(prix=84.5)}}]
        suivre_ordres(act2, journal2, {"actifs": act}, t0 + dt.timedelta(hours=h))
        assert not act2[0]["echelles"]["4h"]["valide"]
        act = act2
    # la direction change trop tôt (< 4 bougies après la fin) puis revient : toujours bloqué
    act3 = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle("NEUTRE", False)}}]
    suivre_ordres(act3, journal2, {"actifs": act}, t0 + dt.timedelta(hours=2))
    act4 = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle()}}]
    suivre_ordres(act4, journal2, {"actifs": act3}, t0 + dt.timedelta(hours=3))
    assert not act4[0]["echelles"]["4h"]["valide"]
    # direction changée ET 16 h passées (4 bougies de 4 h) : un nouveau signal de vente est de nouveau permis
    act5 = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle("NEUTRE", False)}}]
    suivre_ordres(act5, journal2, {"actifs": act4}, t0 + dt.timedelta(hours=17))
    act6 = [{"ticker": "BZ=F", "nom": "Brent", "echelles": {"4h": _echelle()}}]
    suivre_ordres(act6, journal2, {"actifs": act5}, t0 + dt.timedelta(hours=18))
    assert act6[0]["echelles"]["4h"]["valide"] and "joue" not in act6[0]["echelles"]["4h"]


def test_ordre_en_cours_garde_ses_niveaux():
    import datetime as dt
    from trading.site import suivre_ordres
    journal = [{"date": "2026-12-16T05:28+00:00", "ticker": "BZ=F", "tf": "4h", "vers": "VENTE", "prix": 82.32,
                "stop": 83.41, "tp1": 81.23, "tp2": 80.13, "resultat": "en_cours"}]
    for prix, tard in ((82.50, False), (81.70, True), (82.90, True)):
        act = [{"ticker": "BZ=F", "echelles": {"4h": _echelle(prix=prix)}}]
        suivre_ordres(act, journal, None, dt.datetime(2026, 12, 16, 9, tzinfo=dt.timezone.utc))
        e = act[0]["echelles"]["4h"]
        assert (e["stop"], e["tp2"], e["entree"]) == (83.41, 80.13, 82.32)   # niveaux de l'ordre, pas recalculés
        assert e["valide"] and e["trop_tard"] is tard


def test_signaux_sur_bougies_fermees():
    """Cas réel (Brent 4 h, 17/12) : signal de vente affiché puis retiré 2 min après, car décidé sur une bougie
    pas encore fermée. Les signaux ne se décident plus que sur des bougies fermées."""
    from trading.site import bougies_fermees
    idx = pd.date_range("2026-12-17 00:00", periods=6, freq="1h")
    df = pd.DataFrame({"Close": range(6)}, index=idx)
    assert len(bougies_fermees(df, 60, pd.Timestamp("2026-12-17 05:30"))) == 5   # bougie de 5 h en cours : retirée
    assert len(bougies_fermees(df, 60, pd.Timestamp("2026-12-17 06:00"))) == 6   # fermée : gardée
    d4 = pd.DataFrame({"Close": range(2)}, index=pd.date_range("2026-12-17 00:00", periods=2, freq="4h"))
    assert len(bougies_fermees(d4, 240, pd.Timestamp("2026-12-17 05:03"))) == 1  # la 4 h de 4 h-8 h n'est pas finie


def test_ordre_au_prix_actuel_et_trop_tard():
    import datetime as dt
    from trading.site import au_prix_actuel, suivre_ordres
    e = _echelle(prix=100.0); e.update(stop=101.0, tp1=99.0, tp2=98.0)
    au_prix_actuel(e, 100.2)                     # le prix a bougé de 0,2 R depuis la clôture : mêmes écarts
    assert (e["prix"], e["cloture"]) == (100.2, 100.0) and e["stop"] == pytest.approx(101.2) and not e["parti"]
    e2 = _echelle(prix=100.0); e2.update(stop=101.0, tp1=99.0, tp2=98.0)
    au_prix_actuel(e2, 99.4)                     # déjà parti de 0,6 R vers l'objectif : pas de nouvel ordre
    act = [{"ticker": "X", "echelles": {"4h": e2}}]
    suivre_ordres(act, [], None, dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc))
    assert e2["parti"] and not e2["valide"] and "trop tard" in e2["validation"]["motifs"][0]
    # mais un ordre DÉJÀ donné n'est pas retiré pour autant : il reste suivi avec ses niveaux
    e3 = _echelle(prix=100.0); e3.update(stop=101.0, tp1=99.0, tp2=98.0); au_prix_actuel(e3, 99.4)
    j = [{"date": "2026-12-17T04:00+00:00", "ticker": "X", "tf": "4h", "vers": "VENTE", "prix": 100.0, "stop": 101.0,
          "tp1": 99.0, "tp2": 98.0, "resultat": "en_cours"}]
    suivre_ordres([{"ticker": "X", "echelles": {"4h": e3}}], j, None, dt.datetime(2026, 12, 17, 5, tzinfo=dt.timezone.utc))
    assert e3["valide"] and e3["trop_tard"] and e3["stop"] == 101.0


def test_coupe_circuit_deux_pertes_de_suite():
    """Leçon du Brent (16-17/12) : après 2 pertes réelles d'affilée, la combinaison est mise en pause."""
    import datetime as dt
    from trading.site import pauses_reelles
    m = dt.datetime.now(dt.timezone.utc)
    o = lambda h, r: {"ticker": "BZ=F", "tf": "4h", "vers": "VENTE", "resultat": "perdu" if r < 0 else "gagne", "r": r,
                      "date": (m - dt.timedelta(hours=h)).isoformat(), "fin": (m - dt.timedelta(hours=h - 5)).isoformat()}
    assert pauses_reelles([o(200, 2), o(150, 2), o(80, -1), o(60, -1)]) == {("BZ=F", "4h", "VENTE"): (2, -2.0)}
    assert pauses_reelles([o(200, -1), o(80, -1), o(60, 2)]) == {}     # une perte puis un gain : pas de pause


def test_lecons_marche_ferme_methode_unique_actualite():
    from trading.site import lecons
    e = lambda **k: {"decision": "VENTE", "valide": True, "hausse": 0, "baisse": 3, "alertes": [],
                     "risque": 0.01, "validation": {"motifs": []}, **k}
    d = {"intraday": {"ouvert": True}, "echelles": {
        "4h": e(baisse=1),                                                     # Brent 16/12 : une seule méthode
        "1h": e(alertes=["Événements dans l'actualité : Géopolitique"]),       # grosse actualité : mise réduite
        "15m": e()}}
    lecons(d)
    assert not d["echelles"]["4h"]["valide"] and "trop fragile" in d["echelles"]["4h"]["validation"]["motifs"][0]
    assert d["echelles"]["1h"]["valide"] and d["echelles"]["1h"]["risque"] == 0.005
    assert d["echelles"]["15m"]["valide"] and d["echelles"]["15m"]["risque"] == 0.01
    ferme = {"intraday": {"ouvert": False}, "echelles": {"4h": e()}}          # or, dimanche 20/12
    lecons(ferme)
    assert not ferme["echelles"]["4h"]["valide"] and "marché fermé" in ferme["echelles"]["4h"]["validation"]["motifs"][0]


def test_ordre_deja_donne_reste_quand_le_marche_ferme():
    from trading.site import lecons, stabiliser
    v = {"proba_esperance_pos": 0.98, "profit_factor": 2.0, "nb_trades": 30, "motifs": []}
    avant = [{"ticker": "GC=F", "echelles": {"4h": {"decision": "VENTE", "valide": True, "validation": v}}}]
    d = {"ticker": "GC=F", "intraday": {"ouvert": False}, "echelles": {"4h": {"decision": "VENTE", "valide": True,
         "hausse": 0, "baisse": 5, "alertes": [], "validation": dict(v, motifs=[])}}}
    lecons(d)
    stabiliser([d], {"actifs": avant})
    assert d["echelles"]["4h"]["valide"]       # déjà donné vendredi : toujours suivi pendant le week-end


def test_la_tendance_longue_est_celle_des_200_dernieres_bougies():
    """Prix au-dessus de sa moyenne des 200 dernières bougies de l'échelle : +1 ; en dessous : −1. Catch : une bougie de trop, ou une de moins."""
    from types import SimpleNamespace
    from trading.site import echelle_vers_dict

    def lu(prix, premiere=80.0):                                              # la plus ancienne des 200 compte, l'ancien niveau d'avant (500) ne compte plus
        cours = np.r_[np.full(600, 500.0), premiere, np.full(198, 100.0), prix]
        df = pd.DataFrame({c: cours for c in ("Open", "High", "Low", "Close")}, index=pd.date_range("2026-01-01", periods=800, freq="h"))
        e = echelle_vers_dict(SimpleNamespace(validation=None, votes={}, decision="NEUTRE", score=0.0, prix=prix, stop=None, tp1=None, tp2=None, atr=1.0, alertes=[]), df)
        return e["tendance"], e["mm200"]
    assert lu(101.0) == (1, pytest.approx(99.905)) and lu(99.0) == (-1, pytest.approx(99.895)) and lu(100.0, 100.0) == (0, 100.0)


@pytest.mark.parametrize("sens,tendance,garde", [("ACHAT", 1, True), ("VENTE", -1, True), ("ACHAT", -1, False), ("VENTE", 1, False), ("ACHAT", 0, False), ("VENTE", 0, False)])
def test_jamais_contre_la_tendance_longue(sens, tendance, garde):
    """Choisi par l'utilisateur le 24/12/2026 : acheter seulement au-dessus de la moyenne des 200 dernières bougies, vendre seulement en dessous."""
    from trading.site import suivre_tendance
    e = {"decision": sens, "valide": True, "tendance": tendance, "validation": {"motifs": ["autre"]}}
    suivre_tendance({"4h": e})
    assert e["valide"] is garde
    assert garde or ("tendance longue" in e["validation"]["motifs"][0] and ("sous" if sens == "ACHAT" else "au-dessus de") in e["validation"]["motifs"][0])


def test_la_tendance_longue_ne_touche_pas_aux_ordres_deja_refuses_ni_aux_marches_neutres():
    from trading.site import suivre_tendance
    refuse = {"decision": "ACHAT", "valide": False, "tendance": -1, "validation": {"motifs": ["trop peu de tests"]}}
    neutre = {"decision": "NEUTRE", "valide": False, "tendance": -1, "validation": None}
    suivre_tendance({"1h": refuse, "4h": neutre})
    assert refuse["validation"]["motifs"] == ["trop peu de tests"] and neutre["validation"] is None      # la vraie raison reste affichée


def test_un_ordre_deja_donne_reste_quand_la_tendance_longue_change():
    """La règle choisit les NOUVEAUX ordres : elle ne fait pas sortir d'un trade en cours."""
    from trading.site import stabiliser, suivre_tendance
    v = {"proba_esperance_pos": 0.98, "profit_factor": 2.0, "nb_trades": 30, "motifs": []}
    avant = [{"ticker": "GC=F", "echelles": {"4h": {"decision": "ACHAT", "valide": True, "validation": v}}}]
    d = {"ticker": "GC=F", "echelles": {"4h": {"decision": "ACHAT", "valide": True, "tendance": -1, "validation": dict(v, motifs=[])}}}
    suivre_tendance(d["echelles"])
    stabiliser([d], {"actifs": avant})
    assert d["echelles"]["4h"]["valide"]


def test_ordre_donne_marche_ferme_annule():
    """Leçon de l'or (dimanche 20/12) : un ordre donné longtemps après la dernière bougie (marché fermé) est annulé,
    n'est pas compté dans les résultats, et n'est plus affiché."""
    import datetime as dt
    from trading.site import evaluer_journal, suivre_ordres, detecter_changements
    idx = pd.date_range("2026-12-18 18:00", "2026-12-18 21:45", freq="15min")   # vendredi, puis week-end
    df = pd.DataFrame({"High": 3680.0, "Low": 3670.0, "Close": 3677.9}, index=idx)
    j = evaluer_journal([{"ticker": "GC=F", "tf": "4h", "date": "2026-12-20T08:32+00:00", "vers": "VENTE", "prix": 3677.9,
                          "stop": 3709.0, "tp1": 3646.8, "tp2": 3615.6, "resultat": "en_cours"}], {"GC=F": df})
    assert j[0]["resultat"] == "annule" and "marché fermé" in j[0]["motif"]
    e = _echelle(prix=3677.9)
    act = [{"ticker": "GC=F", "nom": "Or", "echelles": {"4h": e}}]
    prec = {"etats": {"GC=F|4h": "VENTE"}, "actifs": [{"ticker": "GC=F", "echelles": {"4h": _echelle(prix=3677.9)}}]}
    suivre_ordres(act, j, prec, dt.datetime(2026, 12, 20, 13, tzinfo=dt.timezone.utc))
    assert not e["valide"] and e["annule"] and "annulé" in e["validation"]["motifs"][0]
    chg, _ = detecter_changements(act, prec)
    assert chg[0]["vers"] == "NEUTRE" and "marché fermé" in chg[0]["joue"]
    # un ordre donné marché ouvert (dernière bougie 10 min avant) n'est pas annulé
    j2 = evaluer_journal([{"ticker": "GC=F", "tf": "4h", "date": "2026-12-18T21:55+00:00", "vers": "VENTE", "prix": 3677.9,
                           "stop": 3709.0, "tp1": 3646.8, "tp2": 3615.6}], {"GC=F": df})
    assert j2[0]["resultat"] != "annule"


def test_un_seul_ordre_ouvert_par_marche():
    """Leçon des trades réels : ordres « empilés » sur le même marché = −1,8 R, ordres seuls = +0,8 R."""
    from trading.site import un_ordre_par_marche
    v = lambda p: {"proba_esperance_pos": p, "motifs": []}
    ouvert = {"date": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="minutes"), "ticker": "ETH-USD", "tf": "15m", "vers": "VENTE", "prix": 1400.0,
              "stop": 1460.0, "tp2": 1280.0, "resultat": "en_cours"}
    neutre = {"date": "2026-12-05T12:40+00:00", "ticker": "ETH-USD", "tf": "15m", "de": "VENTE", "vers": "NEUTRE"}
    # 1) l'ordre en cours est toujours affiché ; 2) un nouveau signal (après un passage à neutre) ou une autre échelle : bloqués
    act = [{"ticker": "ETH-USD", "echelles": {"15m": {"decision": "VENTE", "valide": True, "validation": v(.99)},
                                               "1h": {"decision": "VENTE", "valide": True, "validation": v(.99)}}}]
    un_ordre_par_marche(act, [ouvert])
    assert act[0]["echelles"]["15m"]["valide"] and not act[0]["echelles"]["1h"]["valide"]
    assert "déjà en cours" in act[0]["echelles"]["1h"]["validation"]["motifs"][0]
    act2 = [{"ticker": "ETH-USD", "echelles": {"15m": {"decision": "VENTE", "valide": True, "validation": v(.99)}}}]
    un_ordre_par_marche(act2, [ouvert, neutre])          # 5/12 : nouvelle vente alors que la 1re court encore
    assert not act2[0]["echelles"]["15m"]["valide"]
    # 3) ordre terminé : un nouveau est permis ; deux échelles en même temps : la plus sûre seulement
    fini = dict(ouvert, resultat="perdu")
    act3 = [{"ticker": "ETH-USD", "echelles": {"15m": {"decision": "VENTE", "valide": True, "validation": v(.97)},
                                                "4h": {"decision": "VENTE", "valide": True, "validation": v(.995)}}}]
    un_ordre_par_marche(act3, [fini, neutre])
    assert act3[0]["echelles"]["4h"]["valide"] and not act3[0]["echelles"]["15m"]["valide"]
    # 4) un autre marché n'est pas concerné
    act4 = [{"ticker": "BTC-USD", "echelles": {"1h": {"decision": "VENTE", "valide": True, "validation": v(.99)}}}]
    un_ordre_par_marche(act4, [ouvert])
    assert act4[0]["echelles"]["1h"]["valide"]


def test_contexte_du_signal_memorise():
    from trading.site import detecter_changements
    e = {"decision": "VENTE", "valide": True, "prix": 100.0, "stop": 101.0, "tp1": 99.0, "tp2": 98.0, "hausse": 0,
         "baisse": 4, "validation": {"proba_esperance_pos": .98, "profit_factor": 2.1, "nb_trades": 40, "regle_texte": "x"}}
    chg, _ = detecter_changements([{"ticker": "X", "nom": "X", "news": -.2, "echelles": {"4h": e}}], None)
    assert chg[0]["contexte"]["proba"] == .98 and chg[0]["contexte"]["baisse"] == 4


def test_examen_a_l_aveugle_dose_la_mise(monkeypatch):
    """Le réglage du stop est choisi parmi 18 sur les 2 premiers tiers : la fiabilité globale est flatteuse.
    Le dernier tiers (jamais vu lors du choix) sert d'examen à l'aveugle : il ne bloque pas l'ordre (le nombre
    d'ordres ne baisse pas), il dose la mise : mise pleine seulement s'il est réussi, sinon demi-mise."""
    from types import SimpleNamespace
    from trading import robustesse as rb
    from trading.site import echelle_vers_dict
    rng = np.random.default_rng(3)
    debut = rng.choice([2.0, -1.0], size=40, p=[.6, .4])                 # 2 premiers tiers : très bons
    fragile = np.array([2.0, -1, -1, 2.0, -1, -1, 2.0, -1, -1, 2.0, -1, -1, 2.0, -1, -1, 2.0, -1, -1, 2.1, -1])
    solide = np.array([2.0, -1, 2.0, 2.0, -1, 2.0, -1, 2.0, 2.0, -1, 2.0, -1, 2.0, 2.0, -1, 2.0, 2.0, -1, 2.0, 2.0])
    monkeypatch.setattr(rb, "choisir_regle", lambda df, pos, sens: ("atr", 2.0, 4.0, False))
    df = pd.DataFrame({c: [1.0] * 300 for c in ("Open", "High", "Low", "Close")}, index=pd.date_range("2020-01-01", periods=300))
    monkeypatch.setattr(rb, "trades_sl_tp", lambda *a, **k: np.r_[debut, fragile])
    v = rb.valider(df, pd.Series(0.0, index=df.index), 1, [])
    assert fragile.mean() > 0 and v.proba_recente < rb.PROBA_RECENTE_MIN
    assert not any("jamais utilisés" in m for m in v.motifs)              # pas bloqué pour autant
    monkeypatch.setattr(rb, "trades_sl_tp", lambda *a, **k: np.r_[debut, solide])
    v2 = rb.valider(df, pd.Series(0.0, index=df.index), 1, [])
    assert v2.proba_recente >= rb.PROBA_RECENTE_MIN
    # la mise : demi-mise si l'examen à l'aveugle est moyen, même avec une fiabilité globale de 99 %
    sig = lambda val: SimpleNamespace(validation=val, votes={}, decision="ACHAT", score=.4, prix=1.0, stop=.9, tp1=1.1, tp2=1.2,
                                      atr=.05, alertes=[])
    for val in (v, v2):
        val.proba_esperance_pos, val.valide = 0.99, True
    assert echelle_vers_dict(sig(v), df)["risque"] == 0.005
    assert echelle_vers_dict(sig(v2), df)["risque"] == 0.01


def test_sortie_anticipee_dans_les_tests():
    """Sortie avant l'objectif : à la clôture de la bougie où le signal n'est plus dans le sens du trade."""
    from trading.robustesse import trades_sl_tp
    idx = pd.date_range("2026-01-01", periods=40, freq="1h")
    c = np.full(40, 100.0); c[5:] = 104.0; c[20:] = 95.0     # monte à +0,4 R, puis s'effondre jusqu'au stop
    df = pd.DataFrame({"High": c + 0.2, "Low": c - 0.2, "Close": c}, index=idx)
    df.attrs["cout"] = 0.0
    pos = pd.Series(0.0, index=idx); pos.iloc[0:10] = 1               # signal d'achat de la bougie 0 à 9
    atr = np.ones(40)
    tenir = trades_sl_tp(df, pos, 1, ("atr", 10.0, 20.0, False), atr)
    sortir = trades_sl_tp(df, pos, 1, ("atr", 10.0, 20.0, False, "neutre"), atr)
    assert tenir == pytest.approx([-0.5])            # pas de stop (90) ni d'objectif (120) : dernier prix 95
    assert sortir == pytest.approx([0.4])            # sorti à 104 dès que le signal retombe (bougie 10)
    # « inverse » : on ne sort que si le signal se retourne (ici il retombe à neutre seulement -> on tient)
    assert trades_sl_tp(df, pos, 1, ("atr", 10.0, 20.0, False, "inverse"), atr) == pytest.approx([-0.5])
    pos.iloc[10:] = -1
    assert trades_sl_tp(df, pos, 1, ("atr", 10.0, 20.0, False, "inverse"), atr) == pytest.approx([0.4])
    # stop touché pendant la bougie où le signal retombe : le stop passe avant la sortie
    pos2 = pd.Series(0.0, index=idx); pos2.iloc[0:20] = 1
    assert trades_sl_tp(df, pos2, 1, ("atr", 5.0, 20.0, False, "neutre"), atr) == pytest.approx([-1.0])


def test_sortie_retenue_seulement_si_meilleure():
    from trading.robustesse import choisir_regle, decrire_regle, valider
    rng = np.random.default_rng(3)
    n = 3000
    idx = pd.date_range("2020-01-01", periods=n, freq="1h")
    pos = pd.Series(0.0, index=idx)
    c = np.full(n, 100.0)
    # trades : le prix monte de 0,9 pendant le signal (10 bougies), puis retombe de 6 après -> sortir est meilleur
    for k in range(50, n - 40, 40):
        pos.iloc[k:k + 10] = 1
        c[k + 1:k + 11] = c[k] + np.linspace(0.09, 0.9, 10)
        c[k + 11:k + 40] = c[k] + 0.9 - np.linspace(0.3, 6, 29)
        c[k + 40:] = c[k + 39]
    c += rng.normal(0, 0.01, n)
    # bougies larges (ATR ≈ 2) : l'objectif n'est jamais atteint pendant la hausse, le stop l'est pendant la chute
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1.0}, index=idx)
    df.attrs["cout"] = 0.0
    regle = choisir_regle(df, pos, 1)
    assert len(regle) == 5 and regle[4] == "neutre"
    assert "sortie avant l'objectif" in decrire_regle(regle, 1)
    v = valider(df, pos, 1, [])
    assert v.sortie == "neutre" and v.gain_sortie > 0


def test_sortie_anticipee_en_direct():
    import datetime as dt
    from trading.site import sorties_anticipees, evenement_sortie, message_alerte, suivre_ordres
    t0 = dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc)
    ordre = {"date": "2026-12-21T08:00+00:00", "ticker": "GC=F", "nom": "Or", "tf": "1h", "vers": "ACHAT",
             "prix": 100.0, "stop": 98.0, "tp1": 102.0, "tp2": 104.0, "resultat": "en_cours", "sortie": "neutre",
             "pos_tech": 1}
    neutre = "le signal est retombé"
    journal = [ordre, {"date": "2026-12-21T09:00+00:00", "ticker": "GC=F", "tf": "1h", "de": "ACHAT", "vers": "NEUTRE"}]
    ech = lambda pos, prix=101.0: [{"ticker": "GC=F", "nom": "Or", "echelles": {"1h": {
        "decision": "NEUTRE", "valide": False, "prix": prix, "pos_tech": pos, "sorties": {"ACHAT": "neutre"},
        "validation": {"motifs": []}}}}]
    assert sorties_anticipees(ech(1), journal, t0) == [] and ordre["vu_dans_le_sens"]
    assert sorties_anticipees(ech(0), journal, t0) == []          # 1re fois : on attend la confirmation
    assert sorties_anticipees(ech(1), journal, t0) == []          # le signal revient : compteur remis à zéro
    assert sorties_anticipees(ech(0), journal, t0) == []
    act = ech(0, 101.5)
    s = sorties_anticipees(act, journal, t0)                       # 2e fois de suite : on sort
    assert s == [ordre] and ordre["resultat"] == "sorti" and ordre["r"] == pytest.approx(0.75)
    assert neutre in ordre["motif"] and ordre["sortie_prix"] == 101.5
    ev = evenement_sortie(ordre, act)
    texte = message_alerte([ev], None)
    assert "SORS MAINTENANT" in texte and "101" in texte
    # l'ordre sorti verrouille le marché comme un ordre terminé
    act2 = [{"ticker": "GC=F", "nom": "Or", "echelles": {"1h": {"decision": "ACHAT", "valide": True, "prix": 101.0,
                                                               "validation": {"motifs": []}}}}]
    suivre_ordres(act2, [ordre], None, t0)
    assert not act2[0]["echelles"]["1h"]["valide"] and "sorti avant l'objectif" in act2[0]["echelles"]["1h"]["validation"]["motifs"][0]


def test_sortie_anticipee_sans_regle_ou_signal_jamais_dans_le_sens():
    import datetime as dt
    from trading.site import sorties_anticipees
    t0 = dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc)
    base = {"date": "2026-12-21T08:00+00:00", "ticker": "GC=F", "tf": "1h", "vers": "ACHAT", "prix": 100.0,
            "stop": 98.0, "tp2": 104.0, "resultat": "en_cours"}
    act = [{"ticker": "GC=F", "echelles": {"1h": {"decision": "NEUTRE", "prix": 99.0, "pos_tech": 0,
                                                    "sorties": {"ACHAT": None}}}}]
    sans = dict(base, sortie=None)
    for _ in range(3):
        assert sorties_anticipees(act, [sans], t0) == []            # règle testée : tenir jusqu'au bout
    # ordre donné grâce aux actualités alors que la technique n'était pas dans le sens : pas de sortie « neutre »
    news = dict(base, sortie="neutre", pos_tech=0)
    for _ in range(3):
        assert sorties_anticipees(act, [news], t0) == []
    # ancien ordre (sans règle mémorisée) : règle du moment pour ce sens
    ancien = dict(base, pos_tech=1)
    act[0]["echelles"]["1h"]["sorties"] = {"ACHAT": "neutre"}
    sorties_anticipees(act, [ancien], t0)
    assert sorties_anticipees(act, [ancien], t0) == [ancien] and ancien["r"] == pytest.approx(-0.5)


def test_jours_feries_des_marches():
    import datetime as dt
    from trading import calendrier
    from trading.site import lecons
    noel = calendrier.feries(dt.datetime(2026, 12, 24, 23, 30, tzinfo=dt.timezone.utc))   # 25/12 à Paris
    assert noel["aujourdhui"] == {"nom": "Noël", "ferme": True} and noel["fetes"]
    assert calendrier.paques(2027) == dt.date(2027, 3, 28)
    assert calendrier.feries(dt.datetime(2027, 3, 26, 12, tzinfo=dt.timezone.utc))["aujourdhui"]["nom"] == "Vendredi saint"
    assert not calendrier.feries(dt.datetime(2027, 1, 5, 12, tzinfo=dt.timezone.utc))["fetes"]
    e = lambda: {"decision": "ACHAT", "valide": True, "hausse": 3, "baisse": 0, "risque": 0.01, "validation": {"motifs": []}}
    or_ = {"categorie": "Métaux précieux", "intraday": {"ouvert": True}, "echelles": {"1h": e()}}
    btc = {"categorie": "Crypto", "intraday": {"ouvert": True}, "echelles": {"1h": e()}}
    lecons(or_, noel); lecons(btc, noel)
    assert not or_["echelles"]["1h"]["valide"] and "jour férié (Noël)" in or_["echelles"]["1h"]["validation"]["motifs"][0]
    assert btc["echelles"]["1h"]["valide"] and btc["echelles"]["1h"]["risque"] == 0.005
    # pendant les fêtes (jour normal) : ordre permis, mais demi-mise
    fetes = calendrier.feries(dt.datetime(2026, 12, 22, 12, tzinfo=dt.timezone.utc))
    or2 = {"categorie": "Métaux précieux", "intraday": {"ouvert": True}, "echelles": {"1h": e()}}
    lecons(or2, fetes)
    assert or2["echelles"]["1h"]["valide"] and or2["echelles"]["1h"]["risque"] == 0.005
    assert any("Fêtes" in a for a in or2["echelles"]["1h"]["alertes"])


def test_sortie_pas_retenue_si_tenir_est_mieux():
    from trading.robustesse import choisir_regle
    n = 3000
    idx = pd.date_range("2020-01-01", periods=n, freq="1h")
    pos = pd.Series(0.0, index=idx)
    c = np.full(n, 100.0)
    for k in range(50, n - 40, 40):   # le signal s'arrête tôt mais la hausse continue jusqu'à l'objectif
        pos.iloc[k:k + 3] = 1
        c[k + 1:k + 40] = c[k] + np.linspace(0.2, 8, 39)
        c[k + 40:] = c[k + 39]
    df = pd.DataFrame({"Open": c, "High": c + 0.3, "Low": c - 0.3, "Close": c, "Volume": 1.0}, index=idx)
    df.attrs["cout"] = 0.0
    assert len(choisir_regle(df, pos, 1)) == 4


def test_notifications_iphone_codes_et_messages(monkeypatch):
    import base64, json
    from trading import push
    code = lambda e: "SIG1." + base64.urlsafe_b64encode(json.dumps({"e": e, "p": "pk", "a": "au", "d": "dd"}).encode()).decode().rstrip("=")
    monkeypatch.setenv("PUSH_IPHONE", code("https://web.push.apple.com/abc"))
    monkeypatch.setenv("PUSH_IPHONE_2", code("https://fcm.googleapis.com/x") + "\nn'importe quoi SIG1.%%%")
    abos = push.abonnements()
    assert [a["e"] for a in abos] == ["https://web.push.apple.com/abc", "https://fcm.googleapis.com/x"]
    assert push.abonnements("SIG1." + base64.urlsafe_b64encode(b'{"e":"http://x"}').decode()) == []
    assert len(push.empreinte("https://web.push.apple.com/abc")) == 12
    ordre = {"tf": "1h", "ticker": "GC=F", "nom": "Or", "vers": "ACHAT", "de": "NEUTRE", "prix": 3650.5, "stop": 3620.0, "tp2": 3710.25}
    titre, corps, tag = push.message(ordre)
    assert titre.startswith("🟢 ACHETER Or") and "3 620,00" in corps and tag == "ordre-GC=F-1h"
    sortie = {"tf": "4h", "ticker": "GC=F", "nom": "Or", "vers": "NEUTRE", "de": "VENTE", "prix": 3650.0, "sortie": 3650.0, "r": 0.4}
    assert "SORS MAINTENANT" in push.message(sortie)[0] and "de vente" in push.message(sortie)[1]
    assert push.message({"tf": "1h", "ticker": "GC=F", "nom": "Or", "vers": "NEUTRE", "de": "ACHAT", "prix": 1.0}) is None
    envois = []
    monkeypatch.setattr(push, "envoyer", lambda abo, titre, corps, **k: envois.append((abo["e"], titre)) or
                        ("expire" if "fcm" in abo["e"] else "ok"))
    b = push.notifier([ordre, sortie], "https://site/", abos)
    assert b["ok"] == 2 and b["expire"] == {push.empreinte("https://fcm.googleapis.com/x")} and len(envois) == 4
    envois.clear()
    assert push.bienvenue(abos, [push.empreinte(abos[0]["e"])], None) == [push.empreinte(abos[1]["e"])] and len(envois) == 1


def test_notification_iphone_vraie_signature():
    """Le code créé par l'iPhone (clé privée brute P-256) suffit pour signer l'envoi (VAPID)."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from py_vapid import Vapid02
    k = ec.generate_private_key(ec.SECP256R1())
    d = base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
    from trading.push import _b64, _sujet
    v = Vapid02.from_raw(d.encode())
    assert v.private_key.private_numbers().private_value == k.private_numbers().private_value
    assert _sujet("https://exemple.github.io/bot/") == "https://exemple.github.io"
    entetes = v.sign({"sub": _sujet("https://exemple.github.io/bot/"), "aud": "https://web.push.apple.com"})
    assert entetes["Authorization"].startswith("vapid t=") and ",k=" in entetes["Authorization"].replace(" ", "")   # RFC 8292 (Apple)


def test_notification_iphone_chiffree_et_lisible(monkeypatch):
    """Bout en bout sans réseau : l'envoi est signé (VAPID) et chiffré pour l'appareil, qui sait le déchiffrer."""
    import base64, json
    import http_ece
    import pywebpush
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from trading import push
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    appareil = ec.generate_private_key(ec.SECP256R1())            # clés de l'abonnement (côté iPhone)
    pub = appareil.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = b"0123456789abcdef"
    vapid = ec.generate_private_key(ec.SECP256R1())                # clé créée par la page (JWK « d »)
    d = vapid.private_numbers().private_value.to_bytes(32, "big")
    abo = {"e": "https://web.push.apple.com/abc", "p": b64(pub), "a": b64(auth), "d": b64(d)}
    envoi = {}

    class Rep:
        status_code, text, content, headers = 201, "", b"", {}

    def faux_post(url, data=None, headers=None, timeout=None, **k):
        envoi.update(url=url, data=data, headers=headers)
        return Rep()
    monkeypatch.setattr(pywebpush.requests, "post", faux_post)
    assert push.envoyer(abo, "🟢 ACHETER Or · 1 h", "Prix 3 650", url="https://moi.github.io/app/", tag="t") == "ok"
    assert envoi["url"] == abo["e"] and envoi["headers"]["Urgency"] == "high"
    assert envoi["headers"]["Authorization"].startswith("vapid t=")
    # la clé publique annoncée est exactement celle que l'iPhone a donnée en s'abonnant (applicationServerKey)
    pub_vapid = vapid.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    assert envoi["headers"]["Authorization"].replace(" ", "").endswith("k=" + b64(pub_vapid))
    clair = http_ece.decrypt(envoi["data"], private_key=appareil, auth_secret=auth, version="aes128gcm")
    assert json.loads(clair) == {"title": "🟢 ACHETER Or · 1 h", "body": "Prix 3 650", "url": "https://moi.github.io/app/", "tag": "t"}


def test_notification_iphone_journal_et_essai(monkeypatch, tmp_path):
    from trading import push
    abo = {"e": "https://web.push.apple.com/x", "p": "p", "a": "a", "d": "d"}
    monkeypatch.setattr(push, "_envoyer", lambda *a: ("erreur", 403, "BadJwtToken"))
    assert push.envoyer(abo, "t", "c") == "erreur"
    j = push.JOURNAL[push.empreinte(abo["e"])]
    assert j["code"] == 403 and j["raison"] == "BadJwtToken" and j["resultat"] == "erreur"
    monkeypatch.setattr(push, "MARQUE_TEST", str(tmp_path / "fait"))
    monkeypatch.setenv("PUSH_TEST", "true")
    envois = []
    monkeypatch.setattr(push, "envoyer", lambda a, t, c, **k: envois.append(t) or "ok")
    assert push.essai_demande([abo], None) and not push.essai_demande([abo], None) and len(envois) == 1
    monkeypatch.setenv("PUSH_TEST", "")
    (tmp_path / "fait").unlink()
    assert not push.essai_demande([abo], None)
