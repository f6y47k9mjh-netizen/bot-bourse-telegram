"""Stratégie de fond (trading/tendance.py) : chaque règle vérifiée sur des prix écrits à la main."""
import numpy as np
import pandas as pd
import pytest

from trading import tendance

LUNDI = pd.Timestamp("2026-06-01")          # un lundi : la suite des jours se lit facilement


def plat(n=300, prix=100.0, fin=LUNDI):
    """`n` jours ouvrés à `prix`, bougies de 2 points de haut : l'ATR vaut exactement 2. Le dernier jour précède `fin`."""
    idx = pd.bdate_range(end=fin - pd.Timedelta(days=1), periods=n)
    return pd.DataFrame({"Open": prix, "High": prix + 1, "Low": prix - 1, "Close": prix, "Volume": 1.0}, index=idx)


def suite(df, bougies):
    """Ajoute des bougies (ouverture, haut, bas, clôture) à partir du lundi 1er juin 2026."""
    idx = pd.bdate_range(LUNDI, periods=len(bougies))
    plus = pd.DataFrame(bougies, columns=["Open", "High", "Low", "Close"], index=idx).assign(Volume=1.0)
    return pd.concat([df, plus]).astype(float)


CASSE = (100.0, 101.6, 99.6, 101.5)         # lundi : clôture à 101,5, au-dessus du plus haut des 20 jours (101) ; ATR toujours à 2


def test_stop_remonte_une_fois_par_semaine_sous_la_plus_haute_cloture():
    """Catch : stop remonté tous les jours, calculé sur les mèches, ou redescendu."""
    #            mar  mer  jeu  ven  lun  mar  mer  jeu  ven
    clotures = [103, 110, 107, 112, 111, 105, 104, 103, 101]
    jours = [1, 2, 3, 4, 0, 1, 2, 3, 4]
    s = tendance.stops(np.array(clotures, float), np.array(jours), entree=100.0, depart=94.0, suivi=8.0)
    assert list(s) == [94, 94, 102, 102, 102, 102, 102, 104, 104]   # jeudi : 110 − 8, puis jeudi suivant : 112 − 8
    baisse = tendance.stops(np.array([99.0, 98, 97]), np.array([2, 3, 4]), entree=100.0, depart=94.0, suivi=8.0)
    assert list(baisse) == [94, 94, 94]                             # 100 − 8 = 92 : le stop ne descend jamais
    serre = tendance.stops(np.array([99.0, 98, 97]), np.array([2, 3, 4]), entree=100.0, depart=94.0, suivi=5.0)
    assert list(serre) == [94, 95, 95]                              # le prix d'entrée compte comme premier plus haut


def test_trade_complet_jusquau_stop_suiveur():
    df = suite(plat(), [CASSE,                       # lun : signal
                        (102, 103, 101, 102),        # mar : entrée à l'ouverture, 102 ; stop de départ 102 − 3 × 2 = 96
                        (102, 112, 102, 111),        # mer
                        (111, 121, 110, 120),        # jeu : plus haute clôture 120 → stop à 120 − 4 × 2 = 112
                        (120, 131, 119, 118),        # ven : la mèche à 131 ne compte pas
                        (118, 119, 111, 113)])       # lun : 112 touché
    l = tendance.trades(df)
    assert len(l) == 1
    x = l[0]
    assert (x["signal"], x["fin"]) == (pd.Timestamp("2026-06-01"), pd.Timestamp("2026-06-08"))
    assert x["entree"] == 102 and x["distance"] == pytest.approx(6) and not x["ouvert"]
    assert x["r"] == pytest.approx((112 - 102) / 6)


def test_ouverture_sous_le_stop_coute_plus_cher():
    """Catch : perte comptée à −1 R alors que le marché a rouvert bien plus bas (week-end)."""
    df = suite(plat(), [CASSE, (102, 103, 101, 102), (90, 91, 88, 89), (89, 90, 88, 89)])
    assert tendance.trades(df)[0]["r"] == pytest.approx((90 - 102) / 6)


def test_frais_et_nuits_deduits():
    df = suite(plat(), [CASSE, (102, 103, 101, 102), (102, 103, 95, 96), (96, 97, 95, 96)])   # stop 96 touché mercredi
    sans = tendance.trades(df)[0]["r"]
    avec = tendance.trades(df, cout=0.001, financement=0.0002)[0]["r"]
    assert sans == pytest.approx(-1)
    assert avec == pytest.approx(-1 - (2 * 0.001 + 0.0002) * 102 / 6)       # aller-retour + 1 nuit (mardi → mercredi), en part du risque


def test_signal_premiere_cloture_au_dessus_seulement():
    df = suite(plat(), [(100, 104, 99, 100.9),       # lun : seule la mèche dépasse 101 : rien
                        (101, 104.6, 101, 104.5),    # mar : clôture au-dessus du plus haut (104) : signal
                        (104, 107, 104, 106)])       # mer : encore au-dessus, mais ce n'est plus la première fois
    assert list(tendance.signaux(df).iloc[-3:]) == [False, True, False]


def test_signal_du_dernier_jour_en_attente_d_ouverture():
    """Catch : le signal du soir oublié, ou compté comme un trade avec un prix d'entrée inventé."""
    x = tendance.trades(suite(plat(), [CASSE]))
    assert len(x) == 1 and x[0]["attente"] and x[0]["ouvert"] and x[0]["entree"] is None and x[0]["signal"] == LUNDI


def test_chaque_nouvelle_cassure_est_un_trade_meme_position_ouverte():
    """Catch : cassure ignorée parce qu'on est déjà dans le marché (c'est elle qui permet de renforcer)."""
    df = suite(plat(), [CASSE, (102, 103, 101, 102), (102, 103, 100, 100.5),     # mer : repasse sous 101,6
                        (101, 105, 100.5, 104.5), (104, 106, 103, 105)])          # jeu : nouvelle première clôture au-dessus de 103
    l = tendance.trades(df)
    assert [x["signal"].day for x in l] == [1, 4] and all(x["ouvert"] for x in l)
    assert l[1]["entree"] == 104


def test_pas_de_signal_sous_la_moyenne_200_jours():
    haut = plat(200, 150.0, LUNDI - pd.Timedelta(days=140))
    df = suite(pd.concat([haut, plat(100)]), [CASSE])          # cassure à 101,5 mais moyenne 200 jours vers 125
    assert not tendance.signaux(df).iloc[-1]


def test_la_journee_en_cours_ne_compte_pas():
    df = suite(plat(), [CASSE])
    fini = lambda heure, crypto: len(tendance.bougies_finies(df, crypto, pd.Timestamp(f"2026-06-01 {heure}"))) == len(df)
    assert not fini("21:59", False) and fini("22:01", False)   # New York ferme à 22 h UTC au plus tard
    assert not fini("23:59", True)                             # une crypto cote jusqu'à minuit UTC


# ---------------------------------------------------------------- le système complet : paniers, places, mises

def hausse(pente, n=300, volume=1.0, casse=False, fin=LUNDI):
    """Marché qui monte (ou baisse) régulièrement ; `casse` : le dernier jour, première clôture au-dessus du plus haut des 20 jours."""
    c = 100 * (1 + pente) ** np.arange(n)
    if casse:
        c[-21:-1] = c[-21]                       # vingt jours à plat…
        c[-1] = c[-21] * 1.02                    # … puis cassure
    idx = pd.bdate_range(end=fin - pd.Timedelta(days=1), periods=n)
    b = np.random.default_rng(int(abs(pente) * 1e7)).uniform(0.999, 1.001, n)      # un peu d'agitation : l'élan se divise par elle
    c = c * b
    return pd.DataFrame({"Open": c, "High": c * 1.005, "Low": c * 0.995, "Close": c, "Volume": volume}, index=idx)


@pytest.fixture
def actions(monkeypatch):
    """24 actions fictives, réparties dans 8 secteurs."""
    from trading import config
    noms = {f"A{i:02d}": (f"Action {i}", f"Secteur {i % 8}") for i in range(24)}
    monkeypatch.setattr(config, "ACTIONS", noms)
    return noms


SAMEDI = LUNDI - pd.Timedelta(days=2)       # après la dernière bougie (vendredi), avant la suivante


def test_actions_seulement_les_plus_echangees_en_dollars(actions):
    """Catch : classement sur toutes les actions (test flatteur), ou en nombre de titres au lieu de dollars."""
    s = {t: hausse(0.001 + i * 1e-5, volume=1000.0 + i) for i, t in enumerate(actions)}
    s["A23"] = s["A23"].assign(Volume=1.0)                         # la plus forte, mais presque pas échangée
    s["A00"] = s["A00"].assign(**{k: s["A00"][k] / 100 for k in ("Open", "High", "Low", "Close")}, Volume=2000.0)   # beaucoup de titres, peu de dollars
    e = tendance.systeme(s, SAMEDI)["etat"]
    retenues = {t for t, x in e.items() if x["rang"] is not None}
    assert len(retenues) == tendance.NB_ACTIONS == 20
    assert not retenues & {"A23", "A00"}


def test_seule_la_moitie_la_plus_forte_peut_donner_un_ordre(actions):
    s = {t: hausse(0.0005 + i * 1e-4, volume=1000.0, casse=True) for i, t in enumerate(list(actions)[:20])}
    e = tendance.systeme(s, SAMEDI)["etat"]
    donnes = sorted(t for t, x in e.items() if x["signal"])
    assert donnes == [f"A{i:02d}" for i in range(10, 20)]          # toutes cassent leur plus haut, seules les 10 plus fortes comptent
    assert all(e[t]["positions"][0]["attente"] and e[t]["positions"][0]["mise"] == tendance.MISE_ACTION for t in donnes)


def test_secteur_complet_les_plus_fortes_d_abord(actions, monkeypatch):
    """Catch : dix ordres le même jour sur dix valeurs du même secteur (un seul pari, dix fois)."""
    from trading import config
    monkeypatch.setattr(config, "ACTIONS", {t: (n, "Tech") for t, (n, _) in actions.items()})
    s = {t: hausse(0.0005 + i * 1e-4, volume=1000.0, casse=True) for i, t in enumerate(list(actions)[:20])}
    e = tendance.systeme(s, SAMEDI)["etat"]
    pris = [t for t, x in e.items() if x["positions"]]
    assert sorted(pris, key=lambda t: e[t]["rang"]) == sorted((t for t, x in e.items() if x["signal"]), key=lambda t: e[t]["rang"])[:3]
    assert {x["refus"] for t, x in e.items() if x["signal"] and t not in pris} == {"famille"}


def test_marches_sans_raison_de_monter_exclus():
    """Catch : ordre de fond sur une monnaie, le pétrole ou une céréale."""
    s = {t: hausse(0.001, casse=True) for t in ("EURUSD=X", "CL=F", "ZC=F", "GC=F", "BTC-USD")}
    e = tendance.systeme(s, SAMEDI)["etat"]
    assert {t for t, x in e.items() if x["signal"]} == {"GC=F", "BTC-USD"}


def _x(jour, duree, famille, rang, r=1.0, **k):
    d = pd.Timestamp("2026-01-01") + pd.Timedelta(days=jour)
    return {"signal": d, "fin": d + pd.Timedelta(days=duree), "famille": famille, "rang": rang, "r": r, "ticker": f"{famille}{rang}", "jours": duree, "ouvert": False, **k}


def test_places_limitees_les_plus_forts_d_abord():
    tous = [_x(0, 10, "Crypto", r) for r in (3, 1, 0, 2)]
    pris, _ = tendance.portefeuille(tous)
    assert [x["rang"] for x in pris] == [0, 1, 2]                   # 3 par famille, dans l'ordre du classement
    encore = _x(5, 10, "Crypto", 4), _x(12, 10, "Crypto", 5)
    assert [x["rang"] for x in tendance.portefeuille(tous + list(encore))[0]] == [0, 1, 2, 5]    # la place se libère au bout de 10 jours
    foule = [_x(0, 10, f"F{i}", i) for i in range(40)]
    assert len(tendance.portefeuille(foule)[0]) == tendance.MAX_POSITIONS


def test_deux_positions_par_marche_renfort_a_demi_mise():
    """Catch : troisième position sur le même marché, renfort à pleine mise, ou renfort servi avant un nouveau marché."""
    tous = [_x(0, 50, "A", 0, ticker="OR"), _x(10, 50, "A", 0, ticker="OR"), _x(20, 50, "A", 0, ticker="OR"),
            _x(10, 50, "B", 5, ticker="BTC", mise=0.5), _x(20, 50, "B", 5, ticker="BTC", mise=0.5)]
    pris, _ = tendance.portefeuille(tous)
    assert [(x["ticker"], x["renfort"], x["mise"]) for x in pris] == [("OR", 0, 1.0), ("BTC", 0, 0.5), ("OR", 1, 0.5), ("BTC", 1, 0.25)]
    assert tous[2]["refus"] == "marche"


def test_position_encore_ouverte_garde_sa_place():
    """Catch : ce soir, trois cryptos sont déjà ouvertes ; leur dernière bougie est celle d'aujourd'hui, elles ne sont pas finies pour autant."""
    tous = [_x(0, 10, "Crypto", i, 0.5, ouvert=True) for i in range(3)] + [_x(10, 1, "Crypto", 9, 0.0, ouvert=True, attente=True)]
    pris, courbe = tendance.portefeuille(tous)
    assert len(pris) == 3 and tous[3]["refus"] == "famille"
    assert courbe[-1][1] == pytest.approx(1.005 ** 3)               # et leur gain du moment compte dans le capital


def test_capital_compose_avec_la_mise_de_chaque_ordre():
    pris, courbe = tendance.portefeuille([_x(0, 5, "A", 0, 2.0), _x(1, 9, "B", 1, -1.0, mise=0.5)], risque=0.01)
    assert [c for _, c in courbe] == pytest.approx([1.02, 1.02 * 0.995])


def test_aucun_regard_sur_l_avenir():
    """Catch : tout calcul qui utiliserait une donnée future. Couper la fin de l'historique ne doit rien changer au passé."""
    rng = np.random.default_rng(5)
    idx = pd.bdate_range("2021-01-04", periods=1300)
    s = {}
    marches = [t for t in tendance.familles() if t not in tendance.config.ACTIONS]
    assert len(marches) > tendance.NB_FORTS                        # sinon le classement ne sert à rien, et sa triche passerait inaperçue
    for t in marches:
        c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, len(idx))))
        s[t] = pd.DataFrame({"Open": np.r_[c[0], c[:-1]], "High": c * 1.006, "Low": c * 0.994, "Close": c, "Volume": 1.0}, index=idx)
    cle = lambda r, fin: [(x["ticker"], x["signal"], x["fin"], round(x["r"], 9)) for x in r["trades"] if x["fin"] < fin]
    entier = tendance.systeme(s, pd.Timestamp("2027-01-01"))
    for coupe in (700, 1000):
        fin = idx[coupe]
        court = tendance.systeme({t: d.iloc[:coupe + 1] for t, d in s.items()}, pd.Timestamp("2027-01-01"))
        assert len(cle(court, fin)) > 5 and cle(court, fin) == cle(entier, fin)


def test_bilan_annonce_la_pire_baisse_et_chaque_annee():
    l = [_x(i * 40, 10, f"F{i}", 0, r) for i, r in enumerate([2, -1, -1, -1, 3, -1, 2, -1, -1, 4, -1, 1])]
    pris, courbe = tendance.portefeuille(l, risque=0.01)
    b = tendance.bilan(pris + [_x(500, 1, "Z", 0, 0.0, attente=True)], courbe)      # le signal de ce soir n'est pas encore un trade
    assert b["n"] == 12 and b["reussite"] == pytest.approx(5 / 12) and b["moyenne_r"] == pytest.approx(5 / 12)
    assert b["pire_baisse"] == pytest.approx(0.99 ** 3 - 1) and b["pertes_de_suite"] == 3      # les trois pertes d'affilée du début
    total = np.prod([1 + 0.01 * r for r in (2, -1, -1, -1, 3, -1, 2, -1, -1, 4, -1, 1)])
    assert np.prod([1 + a["perf"] for a in b["par_an"]]) == pytest.approx(total)      # les années, mises bout à bout, redonnent le total
    assert sum(a["n"] for a in b["par_an"]) == 12
