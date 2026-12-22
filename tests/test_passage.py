"""Un passage complet du générateur, sans réseau : le vrai moteur des ordres courts et la stratégie des ordres longs, ensemble."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from trading import actualites, calendrier, config, donnees, fond, page, push, site

MARCHES = ("GC=F", "CL=F", "BTC-USD")


def bougies(n, minutes, graine, pente=0.0, prix=100.0):
    """Marché agité au hasard, dernière bougie en cours : marché ouvert."""
    fin = pd.Timestamp.now("UTC").tz_localize(None).floor(f"{minutes}min")
    c = prix * np.exp(np.cumsum(np.random.default_rng(graine).normal(pente, 0.004, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.002, "Low": np.minimum(o, c) * 0.998, "Close": c, "Volume": 1.0},
                        index=pd.date_range(end=fin, periods=n, freq=f"{minutes}min"))


def journalier(graine, casse, n=420):
    """Un an et demi de jours finis : une hausse, une chute (les anciennes positions sont fermées), un mois à plat, puis (ou non) une cassure
    au dernier jour."""
    hier = pd.Timestamp.now("UTC").tz_localize(None).normalize() - pd.Timedelta(days=1)
    c = 60 * np.exp(np.cumsum(np.random.default_rng(graine).normal(0.0015, 0.008, n)))
    c[-40:] *= 0.93
    c[-26:] = c[-26]
    if casse:
        c[-1] *= 1.03
    return pd.DataFrame({"Open": c, "High": c * 1.004, "Low": c * 0.996, "Close": c, "Volume": 1e6}, index=pd.date_range(end=hier, periods=n))


@pytest.fixture
def monde(monkeypatch, tmp_path):
    """Trois marchés et deux actions. L'or et Nvidia viennent de casser leur plus haut."""
    quotidien = {"GC=F": journalier(1, True), "CL=F": journalier(2, False), "BTC-USD": journalier(3, False), "NVDA": journalier(4, True), "META": journalier(5, False)}
    fins = {t: float(d["Close"].iloc[-1]) for t, d in quotidien.items()}

    def rapide(t, minutes, n):
        d = bougies(n, minutes, len(t) + minutes)
        return d * fins[t] / d["Close"].iloc[-1]                       # même prix que la dernière clôture
    monkeypatch.setattr(config, "ACTIFS", [a for a in config.ACTIFS if a.ticker in MARCHES])
    monkeypatch.setattr(config, "ACTIONS", {"NVDA": ("Nvidia", "Tech"), "META": ("Meta (Facebook)", "Internet et médias")})
    monkeypatch.setattr(donnees, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(donnees, "charger", lambda t, *a, **k: quotidien.get(t, pd.DataFrame(columns=donnees.COLONNES)))
    monkeypatch.setattr(donnees, "charger_intraday", lambda t, intervalle="15m", *a, **k: rapide(t, 60, 4300) if intervalle == "60m" else rapide(t, 15, 1300))
    monkeypatch.setattr(donnees, "charger_crypto", lambda t, *a, **k: rapide(t, 15, 1300))
    monkeypatch.setattr(donnees, "charger_lot", lambda tickers, intervalle, *a, **k: {t: quotidien[t] if intervalle == "1d" else rapide(t, 15, 130) for t in tickers})
    monkeypatch.setattr(actualites, "recuperer", lambda *a, **k: [])
    monkeypatch.setattr(calendrier, "charger", lambda *a, **k: {"ok": True, "prochaines": [], "blocage": None})
    monkeypatch.setattr(fond, "HEURES", range(24))
    recus = {"telephone": [], "github": []}
    monkeypatch.setattr(push, "abonnements", lambda *a: [{"e": "https://exemple/1", "p": "p", "a": "a", "d": "d"}])
    monkeypatch.setattr(push, "_envoyer", lambda abo, titre, corps, *a: recus["telephone"].append((titre, corps)) or ("ok", 201, ""))
    monkeypatch.setattr(site, "alerter_github", lambda texte, url: recus["github"].append(texte) or True)
    monkeypatch.setattr(site, "notifier_ntfy", lambda *a: False)
    dossier = tmp_path / "site"

    def passer():
        site.main(["--sortie", str(dossier), "--precedent", str(dossier), "--alertes-github"])
        return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in dossier.glob("*.json")}
    return passer, recus, dossier


def test_passage_complet_courts_et_longs(monde):
    """Catch : un passage qui publie la page puis s'arrête avant d'envoyer les notifications (vu le 22/12 pendant l'essai à blanc)."""
    passer, recus, dossier = monde
    p = passer()
    longs = [j for j in p["journal"] if j["tf"] == "fond"]
    assert sorted(j["ticker"] for j in longs) == ["GC=F", "NVDA"]
    assert {t for t, _ in recus["telephone"]} >= {"🟢 ACHETER Or (Gold)", "🟢 ACHETER Nvidia"}
    assert len(recus["github"]) == 1 and "ACHETER Nvidia" in recus["github"][0]
    assert (dossier / "index.html").exists() and (dossier / "sw.js").exists()
    n = len(recus["telephone"])
    p = passer()                                                       # deux minutes plus tard : rien de nouveau, rien de renvoyé
    assert len([j for j in p["journal"] if j["tf"] == "fond"]) == 2 and not any("ACHETER Nvidia" in t for t, _ in recus["telephone"][n:])


def test_donnees_legeres_de_la_page(monde):
    """Catch : un graphique resté dans signaux.json (téléchargé toutes les deux minutes), ou un marché sans fichier de graphique."""
    passer, _, dossier = monde
    p = passer()
    s = p["signaux"]
    assert "graphique" not in json.dumps(s) and s["liens"]["t"] == [*MARCHES, "META", "NVDA"]
    for a in s["actifs"]:
        assert len(a["relief"]) == 120 and max(a["relief"]) >= 100 and a["v1h"] > 0 and len(a["mini"]) == 60 and a["prix"]
        assert set(a["cours"]) == {"prix", "ouvert", "var", "heure"} and "ouvert" not in a       # « ouvert » : date d'un ordre court, pas l'état du marché
        g = json.loads((dossier / "graphes" / f"{page.nom_fichier(a['ticker'])}.json").read_text())
        assert set(g) == {"1d", "15m", "1h", "4h"} and len(g["1d"]["haut20"]) == len(g["1d"]["cours"]) == 180
    assert [a["ticker"] for a in s["actions"]] == ["META", "NVDA"] and p["preuve"] is not None
    (dossier / "graphes" / "VIEILLE.json").write_text("{}")
    passer()
    assert not (dossier / "graphes" / "VIEILLE.json").exists() and (dossier / "graphes" / "NVDA.json").exists()


def test_les_ordres_courts_sont_toujours_la():
    """Demande de l'utilisateur, 22/12/2026 : les ordres 15 min, 1 h et 4 h restent, avec la même méthode."""
    assert config.ECHELLES_ORDRES == ("15m", "1h", "4h") == config.ECHELLES_ALERTES


def test_une_panne_des_longs_n_arrete_pas_les_courts(monde, monkeypatch, capsys):
    """Catch : une réponse bizarre de Yahoo sur une action américaine, et plus aucun ordre court n'est publié ni envoyé."""
    passer, recus, dossier = monde
    avant = passer()
    sain = site.strategie_de_fond
    monkeypatch.setattr(site, "strategie_de_fond", lambda *a: 1 / 0)
    p = passer()
    assert p["signaux"]["genere_le"] and [a["ticker"] for a in p["signaux"]["actifs"]] == list(MARCHES)
    assert p["signaux"]["actions"] == avant["signaux"]["actions"] and p["signaux"]["regles"] == avant["signaux"]["regles"]      # derniers connus
    assert p["signaux"]["actifs"][0]["fond"] == avant["signaux"]["actifs"][0]["fond"] and p["preuve"] == avant["preuve"]
    assert (dossier / "graphes" / "NVDA.json").exists() and (dossier / "graphes" / "GC_F.json").exists()
    assert len([j for j in p["journal"] if j["tf"] == "fond" and j["resultat"] == "en_cours"]) == 2                             # rien de perdu
    assert "ZeroDivisionError" in capsys.readouterr().out                                                                       # la panne se voit dans le journal du robot
    monkeypatch.setattr(site, "strategie_de_fond", sain)
    assert len([j for j in passer()["journal"] if j["tf"] == "fond"]) == 2


def test_panne_au_milieu_rien_n_est_perdu(monde, monkeypatch):
    """Catch : le stop est noté « remonté » dans le journal, puis la panne arrive avant l'envoi du message : l'utilisateur n'est jamais prévenu."""
    passer, recus, _ = monde
    passer()
    sain = fond.passage

    def casse(syst, quinze, journal, maintenant):
        next(j for j in journal if j["tf"] == "fond")["stop_actuel"] = 99999.0
        raise KeyError("panne")
    monkeypatch.setattr(fond, "passage", casse)
    assert all(j["stop_actuel"] < 1000 for j in passer()["journal"] if j["tf"] == "fond")
    monkeypatch.setattr(fond, "passage", sain)
    assert all(j["stop_actuel"] < 1000 for j in passer()["journal"] if j["tf"] == "fond")


def test_panne_des_longs_des_le_premier_passage(monde, monkeypatch):
    """Catch : juste après la mise à jour, l'ancienne page n'a ni « actions » ni « fond » : la panne ne doit pas en causer une deuxième."""
    passer, *_ = monde
    monkeypatch.setattr(site, "strategie_de_fond", lambda *a: 1 / 0)
    s = passer()["signaux"]
    assert s["actions"] == [] and all(a["fond"] is None for a in s["actifs"])


def ligne(ticker="GC=F", tf="fond", vers="ACHAT", resultat="en_cours", il_y_a_h=5.0, **k):
    """Une ligne du journal, comme celles que le générateur écrit."""
    quand = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=il_y_a_h)
    return {"date": quand.isoformat(timespec="minutes"), "ticker": ticker, "tf": tf, "vers": vers, "prix": 100.0, "stop": 95.0,
            "tp1": None if tf == "fond" else 105.0, "tp2": None if tf == "fond" else 110.0, "resultat": resultat, **k}


def test_un_ordre_long_ouvert_ne_bloque_pas_les_courts():
    """Catch : un achat long gardé trois mois sur l'or empêcherait tout ordre 15 min, 1 h ou 4 h sur l'or pendant trois mois."""
    def marche():
        return [{"ticker": "GC=F", "echelles": {"1h": {"decision": "VENTE", "valide": True, "validation": {"motifs": []}}}}]
    m = marche()
    site.un_ordre_par_marche(m, [ligne()])
    assert m[0]["echelles"]["1h"]["valide"]
    m = marche()
    site.un_ordre_par_marche(m, [ligne(), ligne(tf="15m")])            # la règle des courts entre eux ne change pas
    assert not m[0]["echelles"]["1h"]["valide"]


def test_les_pertes_des_longs_ne_mettent_aucun_court_en_pause():
    perdus = [ligne(resultat="perdu", r=-1.0, il_y_a_h=h) for h in (50, 40, 30, 20)]
    assert site.pauses_reelles(perdus) == {}
    assert set(site.pauses_reelles([*perdus, *[{**j, "tf": "4h"} for j in perdus]])) == {("GC=F", "4h", "ACHAT")}


def test_les_longs_ne_raccourcissent_pas_l_historique_des_courts():
    """Catch : 40 ordres longs terminés chasseraient 40 ordres courts de l'historique, donc de leurs résultats."""
    courts = [ligne(tf="1h", resultat="gagne", n=i) for i in range(12)]
    vieux, finis = ligne(n="ouvert depuis longtemps"), [ligne(resultat="perdu", n=f"long {i}") for i in range(20)]
    j = fond.raccourcir([vieux, *courts[:6], *finis, *courts[6:]], 10)
    assert [x["n"] for x in j if x["tf"] == "1h"] == list(range(2, 12))                       # exactement les 10 derniers, comme sans les longs
    assert vieux in j and [x["n"] for x in j if x["tf"] == "fond" and x["resultat"] == "perdu"] == [f"long {i}" for i in range(10, 20)]
    assert j.index(finis[-1]) < j.index(courts[6]) and j[0] is vieux                          # l'ordre des dates est gardé
