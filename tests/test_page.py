"""Ce que la page reçoit (trading/page.py) : peu de données, déjà calculées, et les graphiques dans des fichiers à part."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from trading import page

MIDI = dt.datetime(2026, 6, 3, 12, 20, tzinfo=dt.timezone.utc)          # mercredi, 12 h 20


def heures(amplitudes, fin="2026-06-03 12:00", prix=100.0):
    """Bougies d'une heure, chacune haute de `amplitudes[i]` % du prix ; la dernière commence à `fin`."""
    a = np.array(amplitudes, float) * prix / 100
    return pd.DataFrame({"Open": prix, "High": prix + a / 2, "Low": prix - a / 2, "Close": prix, "Volume": 1.0},
                        index=pd.date_range(end=fin, periods=len(a), freq="1h"))


def test_nom_de_fichier():
    """La page applique la même règle : si l'une change sans l'autre, plus aucun graphique ne s'ouvre."""
    assert [page.nom_fichier(t) for t in ("^GSPC", "GC=F", "EURUSD=X", "BTC-USD")] == ["_GSPC", "GC_F", "EURUSD_X", "BTC-USD"]


def test_relief_une_heure_agitee_ressort():
    r = page.relief(heures([1.0] * 199 + [2.5]), MIDI)
    assert len(r) == 120 and r[-1] == 250 and set(r[:-1]) == {100}       # dernière case : l'heure en cours


def test_relief_marche_ferme_et_plafond():
    """Catch : heures fermées dessinées comme agitées, ou décalées dans le temps ; un pic qui écrase tout le dessin."""
    d = heures([1.0] * 60 + [40.0] + [1.0] * 59, fin="2026-06-03 09:00")
    r = page.relief(d, MIDI)
    assert r[-3:] == [0, 0, 0] and r[-4] == 100                           # fermé depuis 10 h
    assert max(r) == 500 and r.index(500) == 119 - 3 - 59
    assert page.relief(pd.DataFrame(), MIDI) == [0] * 120 and page.relief(None, MIDI) == [0] * 120


def test_agitation_d_une_heure():
    d = heures([1.0] * 120)
    d["Close"] = 100 * 1.01 ** np.arange(120)
    assert page.agitation(d) == pytest.approx(0.0001, rel=1e-3) and page.agitation(d.iloc[:20]) is None


def jours(variations, debut="2026-01-01"):
    c = 100 * np.cumprod(1 + np.array(variations, float))
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=pd.bdate_range(debut, periods=len(c)))


def test_liens_entre_marches():
    v = np.random.default_rng(1).normal(0, 0.01, 150)
    l = page.liens({"OR": jours(v), "ARGENT": jours(v * 2), "DOLLAR": jours(-v), "NEUF": jours(v[-30:]), "BRUIT": jours(np.random.default_rng(2).normal(0, 0.01, 150))})
    assert l["t"] == ["OR", "ARGENT", "DOLLAR", "NEUF", "BRUIT"]
    c = {(a, b): l["c"][i][k] for i, a in enumerate(l["t"]) for k, b in enumerate(l["t"])}
    assert c["OR", "ARGENT"] >= 99 and c["OR", "DOLLAR"] <= -99 and abs(c["OR", "BRUIT"]) < 30 and c["OR", "NEUF"] is None and c["OR", "OR"] is None
    assert c["ARGENT", "OR"] == c["OR", "ARGENT"]


def test_liens_jours_de_fermeture_differents():
    """Catch : lundi férié à New York mais pas à Paris : tous les jours suivants comparés avec un jour de décalage, liens faussés."""
    v = np.random.default_rng(1).normal(0, 0.01, 150)
    a = jours(v)
    l = page.liens({"A": a, "B": a.drop(a.index[70])})
    assert l["c"][0][1] >= 95


def test_pendant_ce_temps_depuis_le_premier_ordre():
    """« Acheté et gardé » part de la dernière clôture avant le premier ordre."""
    q = {"GC=F": pd.DataFrame({"Close": [100.0, 110.0, 121.0, 90.0]}, index=pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04"]))}
    j = [{"tf": "1h", "vers": "NEUTRE", "stop": None, "date": "2026-06-02T10:00+00:00"}, {"tf": "4h", "vers": "VENTE", "stop": 5, "date": "2026-06-03T10:00+00:00"}]
    p = page.pendant(j, q)
    assert p == {"depuis": "2026-06-03T10:00+00:00", "l": [["GC=F", pytest.approx(90 / 110 - 1, abs=1e-4)]]}
    assert page.pendant([], q) is None and page.pendant(j, {}) == {"depuis": "2026-06-03T10:00+00:00", "l": []}


def test_graphiques_dans_leurs_fichiers():
    """Catch : graphique 1 jour envoyé deux fois, ou une échelle oubliée."""
    g = lambda n: {"t": [n], "cours": [n]}
    actifs = [{"ticker": "GC=F", "prix": 1, "graphique": g(1), "echelles": {"1d": {"decision": "ACHAT", "graphique": g(9)}, "1h": {"decision": "VENTE", "graphique": g(2)}, "4h": {"decision": "NEUTRE"}}}]
    assert page.separer_graphes(actifs) == {"GC=F": {"1d": g(1), "1h": g(2)}}
    assert actifs == [{"ticker": "GC=F", "prix": 1, "echelles": {"1d": {"decision": "ACHAT"}, "1h": {"decision": "VENTE"}, "4h": {"decision": "NEUTRE"}}}]


def test_valeur_d_un_euro_dans_la_monnaie_du_marche():
    """Catch : 1 € pris pour 1 $ (quantités 7 % trop petites) ou pour 1 yen (quantités 170 fois trop petites)."""
    prix = lambda *c: pd.DataFrame({"Close": list(c)})
    q = {"EURUSD=X": prix(1.30, 1.25), "JPY=X": prix(150.0, 160.0)}
    assert [page.euro(t, q) for t in ("^FCHI", "^GDAXI", "GC=F", "BTC-USD", "EURUSD=X", "JPY=X")] == [1, 1, 1.25, 1.25, 1.25, 200]
    assert page.euro("GC=F", {}) is None and page.euro("GC=F", {"EURUSD=X": prix()}) is None and page.euro("JPY=X", {"EURUSD=X": prix(1.25)}) is None
