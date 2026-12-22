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


def test_trade_complet_jusquau_stop_suiveur():
    df = suite(plat(), [CASSE,                       # lun : signal
                        (102, 103, 101, 102),        # mar : entrée à l'ouverture, 102 ; stop de départ 102 − 3 × 2 = 96
                        (102, 112, 102, 111),        # mer
                        (111, 121, 110, 120),        # jeu : plus haute clôture 120 → stop à 120 − 4 × 2 = 112
                        (120, 131, 119, 118),        # ven : la mèche à 131 ne compte pas
                        (118, 119, 111, 113)])       # lun : 112 touché
    l, frais = tendance.trades(df)
    assert len(l) == 1 and not frais
    x = l[0]
    assert (x["signal"], x["fin"]) == (pd.Timestamp("2026-06-01"), pd.Timestamp("2026-06-08"))
    assert x["entree"] == 102 and x["distance"] == pytest.approx(6) and not x["ouvert"]
    assert x["r"] == pytest.approx((112 - 102) / 6)


def test_ouverture_sous_le_stop_coute_plus_cher():
    """Catch : perte comptée à −1 R alors que le marché a rouvert bien plus bas (week-end)."""
    df = suite(plat(), [CASSE, (102, 103, 101, 102), (90, 91, 88, 89), (89, 90, 88, 89)])
    assert tendance.trades(df)[0][0]["r"] == pytest.approx((90 - 102) / 6)


def test_frais_et_nuits_deduits():
    df = suite(plat(), [CASSE, (102, 103, 101, 102), (102, 103, 95, 96), (96, 97, 95, 96)])   # stop 96 touché mercredi
    sans = tendance.trades(df)[0][0]["r"]
    avec = tendance.trades(df, cout=0.001, financement=0.0002)[0][0]["r"]
    assert sans == pytest.approx(-1)
    assert avec == pytest.approx(-1 - (2 * 0.001 + 0.0002) * 102 / 6)       # aller-retour + 1 nuit (mardi → mercredi), en part du risque


def test_signal_premiere_cloture_au_dessus_seulement():
    df = suite(plat(), [(100, 104, 99, 100.9),       # lun : seule la mèche dépasse 101 : rien
                        (101, 104.6, 101, 104.5),    # mar : clôture au-dessus du plus haut (104) : signal
                        (104, 107, 104, 106)])       # mer : encore au-dessus, mais ce n'est plus la première fois
    assert list(tendance.signaux(df).iloc[-3:]) == [False, True, False]


def test_pas_de_signal_sous_la_moyenne_200_jours():
    haut = plat(200, 150.0, LUNDI - pd.Timedelta(days=140))
    df = suite(pd.concat([haut, plat(100)]), [CASSE])          # cassure à 101,5 mais moyenne 200 jours vers 125
    assert not tendance.signaux(df).iloc[-1]


def test_la_journee_en_cours_ne_compte_pas():
    df = suite(plat(), [CASSE])
    fini = lambda heure, crypto: len(tendance.bougies_finies(df, crypto, pd.Timestamp(f"2026-06-01 {heure}"))) == len(df)
    assert not fini("21:59", False) and fini("22:01", False)   # New York ferme à 22 h UTC au plus tard
    assert not fini("23:59", True)                             # une crypto cote jusqu'à minuit UTC
