"""Un passage complet du générateur, sans réseau : le vrai moteur, de l'analyse jusqu'à la notification."""
import datetime as dt
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

from trading import actualites, calendrier, config, donnees, moteur, page, push, relais, site

MARCHES = ("GC=F", "EURUSD=X", "BTC-USD")
LIRE_ANNONCES = calendrier.charger                                     # le vrai, avant que `installer` ne le remplace


def bougies(n, minutes, graine, prix=100.0):
    """Marché agité au hasard, dernière bougie en cours : marché ouvert."""
    fin = pd.Timestamp.now("UTC").tz_localize(None).floor(f"{minutes}min")
    c = prix * np.exp(np.cumsum(np.random.default_rng(graine).normal(0, 0.004, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.002, "Low": np.minimum(o, c) * 0.998, "Close": c, "Volume": 1.0},
                        index=pd.date_range(end=fin, periods=n, freq=f"{minutes}min"))


def journalier(graine, casse, n=420):
    """Un an et demi de jours finis : une hausse, une chute, un mois à plat, puis (ou non) une cassure du plus haut au dernier jour."""
    hier = pd.Timestamp.now("UTC").tz_localize(None).normalize() - pd.Timedelta(days=1)
    c = 60 * np.exp(np.cumsum(np.random.default_rng(graine).normal(0.0015, 0.008, n)))
    c[-40:] *= 0.93
    c[-26:] = c[-26]
    if casse:
        c[-1] *= 1.03
    return pd.DataFrame({"Open": c, "High": c * 1.004, "Low": c * 0.996, "Close": c, "Volume": 1e6}, index=pd.date_range(end=hier, periods=n))


def coupe(*a, **k):
    raise requests.ConnectionError("pas de réseau pendant les tests")


def installer(monkeypatch, tmp_path):
    """Trois marchés ; l'or vient de casser son plus haut. Rien ne sort sur le réseau : les envois sont notés dans `recus`."""
    quotidien = {"GC=F": journalier(1, True), "EURUSD=X": journalier(2, False) / 60, "BTC-USD": journalier(3, False)}
    fins = {t: float(d["Close"].iloc[-1]) for t, d in quotidien.items()}

    def rapide(t, minutes, n):
        d = bougies(n, minutes, len(t) + minutes)
        return d * fins[t] / d["Close"].iloc[-1]                       # même prix que la dernière clôture
    monkeypatch.setattr(config, "ACTIFS", [a for a in config.ACTIFS if a.ticker in MARCHES])
    monkeypatch.setattr(donnees, "CACHE", tmp_path / "cache")          # celui du moteur (conftest.py) sert à tous les tests : ses calculs sont longs
    monkeypatch.setattr(donnees, "charger", lambda t, *a, **k: quotidien.get(t, pd.DataFrame(columns=donnees.COLONNES)))
    monkeypatch.setattr(donnees, "charger_intraday", lambda t, intervalle="15m", *a, **k: donnees._normaliser(None) if t not in fins else rapide(t, 60, 4300) if intervalle == "60m" else rapide(t, 15, 1300))
    monkeypatch.setattr(donnees, "charger_crypto", lambda t, *a, **k: rapide(t, 15, 1300))
    monkeypatch.setattr(actualites, "recuperer", lambda *a, **k: [])
    monkeypatch.setattr(calendrier, "charger", lambda *a, **k: {"ok": True, "prochaines": [], "blocage": None})
    recus = {"telephone": [], "github": []}
    monkeypatch.setattr(push, "abonnements", lambda *a: [{"e": "https://exemple/1", "p": "p", "a": "a", "d": "d"}])
    monkeypatch.setattr(push, "_envoyer", lambda abo, titre, corps, *a: recus["telephone"].append((titre, corps)) or ("ok", 201, ""))
    monkeypatch.setattr(site, "alerter_github", lambda texte, url: recus["github"].append(texte) or True)
    monkeypatch.setattr(site, "notifier_ntfy", lambda *a: False)
    monkeypatch.setattr(requests, "get", coupe)                        # les relais des alertes : injoignables, sauf si le test en décide autrement
    monkeypatch.setattr(relais, "_connexion", coupe)
    dossier = tmp_path / "site"

    def passer():
        site.main(["--sortie", str(dossier), "--precedent", str(dossier), "--alertes-github"])
        return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in dossier.glob("*.json")}
    return passer, recus, dossier


@pytest.fixture
def monde(monkeypatch, tmp_path):
    return installer(monkeypatch, tmp_path)


def test_les_tests_ne_touchent_pas_aux_vrais_calculs(monde):
    """Catch (22/12/2026) : ces tests tournent au démarrage du robot, et rangeaient l'examen de leurs faux marchés à la place de ceux de l'or, de
    l'euro et du Bitcoin : le robot s'en servait ensuite pendant une heure."""
    vrais = Path.home() / ".cache" / "trading_or"
    dates = lambda: {str(f): f.stat().st_mtime_ns for f in vrais.rglob("*.*")}
    avant, (passer, *_) = dates(), monde
    passer()
    assert dates() == avant and len(list((moteur.CACHE / "lourd").glob("*.pkl"))) == 12
    assert vrais not in (moteur.CACHE, *moteur.CACHE.parents)


def valider_un_achat(monkeypatch, ticker="GC=F", tf="1h"):
    """L'examen valide un achat ; tout le reste du passage est réel."""
    sain = site.stabiliser

    def stabiliser(actifs, precedent):
        sain(actifs, precedent)
        e = next(a for a in actifs if a["ticker"] == ticker)["echelles"][tf]
        p = e["prix"]
        e.update(decision="ACHAT", valide=True, stop=p * 0.98, tp1=p * 1.02, tp2=p * 1.04, be=False, sortie=None, parti=False,
                 validation={"sens": 1, "nb_trades": 60, "taux_reussite": 0.55, "esperance": 0.4, "profit_factor": 1.9, "proba_esperance_pos": 0.98,
                             "annees_testees": 6.0, "valide": True, "motifs": [], "regle": ["atr", 1.0, 2.0, False], "regle_texte": "stop à 1,0 ATR"})
    monkeypatch.setattr(site, "stabiliser", stabiliser)


def test_un_ordre_du_signal_a_la_notification(monde, monkeypatch):
    """Catch : un passage qui publie la page puis s'arrête avant d'envoyer les notifications, ou qui renvoie le même ordre toutes les deux minutes."""
    passer, recus, dossier = monde
    valider_un_achat(monkeypatch)
    p = passer()
    assert [(j["ticker"], j["tf"], j["vers"]) for j in p["journal"]] == [("GC=F", "1h", "ACHAT")]
    assert "🟢 ACHETER Or (Gold) · 1 h" in [t for t, _ in recus["telephone"]]
    assert len(recus["github"]) == 1 and "Or (Gold)" in recus["github"][0]
    assert (dossier / "index.html").exists() and (dossier / "sw.js").exists()
    envois = len(recus["telephone"])
    p = passer()                                                       # deux minutes plus tard
    assert len(p["journal"]) == 1 and len(recus["telephone"]) == envois and len(recus["github"]) == 1


@pytest.mark.parametrize("sens", ["ACHAT", "VENTE"])
def test_un_ordre_ne_sort_que_dans_le_sens_de_la_tendance_longue(monde, monkeypatch, sens):
    """Catch : la règle écrite, mais oubliée dans le vrai passage ; ou lue sur la mauvaise échelle, ou sur une bougie pas finie."""
    passer, recus, _ = monde
    sain = site.lecons

    def lecons(d, feries=None):                                        # l'examen valide cet ordre, tout le reste du passage est réel
        if d["ticker"] == "BTC-USD":
            e = d["echelles"]["1h"]
            e.update(decision=sens, valide=True, hausse=4, baisse=4, stop=e["prix"] * (0.98 if sens == "ACHAT" else 1.02), parti=False, sortie=None,
                     tp1=e["prix"] * (1.02 if sens == "ACHAT" else 0.98), tp2=e["prix"] * (1.04 if sens == "ACHAT" else 0.96),
                     validation={"sens": 1, "nb_trades": 60, "taux_reussite": 0.55, "esperance": 0.4, "profit_factor": 1.9, "proba_esperance_pos": 0.98,
                                 "annees_testees": 6.0, "valide": True, "motifs": [], "regle": ["atr", 1.0, 2.0, False], "regle_texte": "stop à 1,0 ATR"})
        sain(d, feries)
    monkeypatch.setattr(site, "lecons", lecons)
    c = site.bougies_fermees(donnees.charger_intraday("BTC-USD", "60m"), 60)["Close"]
    monte = c.iloc[-1] > c.iloc[-200:].mean()
    for _ in range(2):                                                 # vu à deux analyses de suite : l'ordre part
        p = passer()
    attendu = [("BTC-USD", "1h", sens)] if (sens == "ACHAT") == monte else []
    assert [(j["ticker"], j["tf"], j["vers"]) for j in p["journal"]] == attendu
    assert len(recus["github"]) == len(attendu)
    e = next(a for a in p["signaux"]["actifs"] if a["ticker"] == "BTC-USD")["echelles"]["1h"]
    assert e["tendance"] == (1 if monte else -1) and (attendu or "tendance longue" in e["validation"]["motifs"][0])


def test_pas_d_ordre_pendant_une_annonce_meme_si_la_source_refuse(monde, monkeypatch):
    """Catch (23/12/2026) : la source des annonces refusait plus d'une lecture sur deux, et la pause des ordres 15 min et 1 h sautait à chaque fois."""
    passer, recus, _ = monde
    valider_un_achat(monkeypatch)
    monkeypatch.setattr(calendrier, "charger", LIRE_ANNONCES)
    maintenant = dt.datetime.now(dt.timezone.utc)

    def inflation(minutes):                                            # liste lue il y a deux heures ; depuis, plus de réponse
        donnees.CACHE.mkdir(exist_ok=True)
        (donnees.CACHE / "calendrier.json").write_text(json.dumps({"lu": (maintenant - dt.timedelta(hours=2)).isoformat(), "refus": None, "contenu": [
            {"title": "CPI m/m", "country": "USD", "impact": "High", "date": (maintenant + dt.timedelta(minutes=minutes)).isoformat()}]}))
    inflation(10)
    p = passer()
    assert p["journal"] == [] and not any("ACHETER" in titre for titre, _ in recus["telephone"])
    assert p["signaux"]["calendrier"]["blocage"]["nom"] == "inflation"
    inflation(-50)                                                     # la pause est finie : l'ordre part
    assert [(j["ticker"], j["tf"], j["vers"]) for j in passer()["journal"]] == [("GC=F", "1h", "ACHAT")]


def test_aucun_ordre_long(monde):
    """Décision de l'utilisateur, 22/12/2026 : « Je veux pas d'ordre long ». L'or casse son plus haut : aucun ordre de plusieurs semaines, rien à ce sujet
    dans la page, aucune notification."""
    passer, recus, _ = monde
    p = passer()
    assert {j["tf"] for j in p["journal"]} <= {"15m", "1h", "4h"}
    assert "preuve" not in p and not {"actions", "regles"} & set(p["signaux"]) and "fond" not in p["signaux"]["actifs"][0]
    assert not any("ACHETER" in titre for titre, _ in recus["telephone"])


def test_les_ordres_courts_sont_toujours_la():
    """Demande de l'utilisateur, 22/12/2026 : les ordres 15 min, 1 h et 4 h restent, avec la même méthode."""
    assert config.ECHELLES_ORDRES == ("15m", "1h", "4h") == config.ECHELLES_ALERTES


def test_donnees_legeres_de_la_page(monde):
    """Catch : un graphique resté dans signaux.json (téléchargé toutes les deux minutes), ou un marché sans fichier de graphique."""
    passer, _, dossier = monde
    s = passer()["signaux"]
    assert "graphique" not in json.dumps(s) and s["liens"]["t"] == list(MARCHES)
    for a in s["actifs"]:
        g = json.loads((dossier / "graphes" / f"{page.nom_fichier(a['ticker'])}.json").read_text())
        assert set(g) == {"1d", "15m", "1h", "4h"} and len(g["1d"]["cours"]) == 180
        assert "relief" not in a and a["v1h"] > 0 and a["mini"] == g["1d"]["cours"][-60:] and a["prix"]
    (dossier / "graphes" / "VIEILLE.json").write_text("{}")
    passer()
    assert not (dossier / "graphes" / "VIEILLE.json").exists() and (dossier / "graphes" / "GC_F.json").exists()       # marché retiré : son graphique part aussi


def test_version_de_la_page(monde, monkeypatch, tmp_path):
    """Catch : une nouvelle page publiée sans que les appareils ouverts le sachent, ou un rechargement à chaque analyse alors que rien n'a changé."""
    passer, _, dossier = monde
    lire = lambda: re.search(r'<html lang="fr" data-page="(\w+)">', (dossier / "index.html").read_text(encoding="utf-8")).group(1)
    p = passer()
    v = lire()
    assert len(v) == 10 and p["version"] == {"genere_le": p["signaux"]["genere_le"], "page": v} and p["signaux"]["page"] == v
    assert passer()["version"]["page"] == lire() == v
    autre = tmp_path / "autre.html"
    autre.write_text(site.MODELE.read_text(encoding="utf-8").replace("<title>Signaux</title>", "<title>Autre</title>"), encoding="utf-8")
    monkeypatch.setattr(site, "MODELE", autre)
    assert passer()["version"]["page"] == lire() != v


def test_appli_complete_hors_ligne(monde):
    """Catch : un fichier oublié dans la liste du service worker : il ne s'installe plus du tout, donc plus de mode hors ligne ni de notifications."""
    passer, _, dossier = monde
    passer()
    liste = json.loads(re.search(r"COQUILLE = (\[.*?\]);", (dossier / "sw.js").read_text(encoding="utf-8"), re.S).group(1))
    assert "./" in liste and {"inter.woff2", "inter-tight.woff2"} < set(liste)
    assert [f for f in liste if not (dossier / (f if f != "./" else "index.html")).exists()] == []


def test_cours_de_l_euro_pour_chaque_marche(monde, monkeypatch):
    """Catch : le cours de l'euro manque pendant un passage : quantités fausses pendant deux minutes au lieu de garder le dernier connu."""
    passer, *_ = monde
    s = passer()["signaux"]
    euro = {a["ticker"]: a["euro"] for a in s["actifs"]}
    assert euro["GC=F"] == euro["BTC-USD"] == next(a["prix"] for a in s["actifs"] if a["ticker"] == "EURUSD=X")
    monkeypatch.setattr(page, "euro", lambda *a: None)
    assert {a["ticker"]: a["euro"] for a in passer()["signaux"]["actifs"]} == euro
