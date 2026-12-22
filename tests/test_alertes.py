"""Alertes choisies dans l'appli : le téléphone les envoie chiffrées, le robot les surveille et fait sonner l'iPhone, même appli fermée."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from trading import alertes, push

from test_passage import installer

ABO = {"e": "https://web.push.apple.com/abc", "p": "BPubliqueDuTelephone", "a": "secretPartage", "d": "clePriveeVapid"}
AUTRE = {**ABO, "e": "https://web.push.apple.com/autre", "a": "unAutreSecret", "d": "uneAutreCle"}
T0 = 1766412000                                                        # 22/12/2025 14:00:00 UTC, un début de bougie


def bougies(*hauts_bas, debut=T0):
    """Bougies de 15 min : (plus haut, plus bas) l'une après l'autre."""
    return pd.DataFrame({"Open": 100.0, "High": [float(h) for h, _ in hauts_bas], "Low": [float(b) for _, b in hauts_bas], "Close": 100.0, "Volume": 1.0},
                        index=pd.date_range(pd.Timestamp(debut, unit="s"), periods=len(hauts_bas), freq="15min"))


def liste(*alertes_, positions=(), q=T0 + 60, **k):
    return {"v": 1, "q": q, "a": list(alertes_), "p": list(positions), **k}


# ---------- le message chiffré ----------
def test_seul_le_robot_lit_le_message():
    c = liste(["x1", "GC=F", 1, 3650.5, T0])
    m = alertes.chiffrer(ABO, c)
    assert alertes.dechiffrer(ABO, m) == c and "GC=F" not in m and "3650" not in m
    assert alertes.chiffrer(ABO, c) != m                                 # jamais deux fois le même message
    assert alertes.dechiffrer(AUTRE, m) is None                          # un autre appareil
    assert alertes.dechiffrer(ABO, m[:-3] + "abc") is None and alertes.dechiffrer(ABO, "bonjour") is None and alertes.dechiffrer(ABO, "") is None


def test_sujet_secret_et_different_pour_chaque_appareil():
    a, b = alertes.sujet(ABO), alertes.sujet(AUTRE)
    assert a != b and re.fullmatch(r"sig[0-9a-f]{40}", a)
    assert not any(ABO[k] in a for k in "epad")


@pytest.mark.skipif(not shutil.which("node"), reason="Node absent")
def test_le_telephone_et_le_robot_se_comprennent():
    """Catch : l'appli et le robot qui ne calculent pas la même clé : les alertes partent dans le vide sans que personne ne le voie."""
    html = (Path(__file__).parents[1] / "trading" / "modele_site.html").read_text(encoding="utf-8")
    bloc = re.search(r"/\* <calculs> \*/(.*?)/\* </calculs> \*/", html, re.S).group(1)
    c = liste(["x1", "GC=F", 1, 3650.5, T0], positions=[["p1", "CL=F", -1, 88.2, 80.1, T0]])
    code = f'"use strict";{bloc}\n(async () => console.log(JSON.stringify([await sujetRelais(D.abo), await chiffrer(D.abo, D.c)])))()'.replace("D.abo", json.dumps(ABO)).replace("D.c", json.dumps(c))
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    nom, message = json.loads(r.stdout)
    assert nom == alertes.sujet(ABO) and alertes.dechiffrer(ABO, message) == c


# ---------- ce qui est touché ----------
def noms(contenu, prix, b, faites=()):
    return [(x["id"], x["genre"]) for x in alertes.touchees(contenu, faites, {"GC=F": prix}, {"GC=F": b})]


def test_prix_atteint():
    dessus, dessous = ["h", "GC=F", 1, 110, T0], ["b", "GC=F", -1, 95, T0]
    assert noms(liste(dessus, dessous), 100, bougies((101, 99))) == []
    assert noms(liste(dessus, dessous), 110, bougies((101, 99))) == [("h", "prix")]
    assert noms(liste(dessus, dessous), 94.9, bougies((101, 99))) == [("b", "prix")]
    assert noms(liste(dessus), 110, bougies((101, 99)), faites={"h"}) == []      # déjà sonnée


def test_prix_touche_entre_deux_passages():
    """Catch : une pointe à 111 entre deux analyses, revenue à 100 : l'alerte à 110 ne sonne jamais."""
    assert noms(liste(["h", "GC=F", 1, 110, T0 + 60]), 100, bougies((101, 99), (111, 99), (101, 99))) == [("h", "prix")]


def test_un_sommet_d_avant_l_alerte_ne_compte_pas():
    """Catch : l'alerte sonne tout de suite, à cause d'une pointe qui a eu lieu avant qu'elle soit créée."""
    b = bougies((120, 99), (120, 99), (101, 99))
    assert noms(liste(["h", "GC=F", 1, 110, T0 + 20 * 60]), 100, b) == []        # créée dans la 2e bougie : on ne sait pas si la pointe est d'avant
    assert noms(liste(["h", "GC=F", 1, 110, T0 + 20 * 60]), 100, bougies((120, 99), (120, 99), (112, 99))) == [("h", "prix")]


def test_stop_et_objectif_de_tes_trades():
    achat, vente = ["a", "GC=F", 1, 95, 110, T0], ["v", "GC=F", -1, 105, 90, T0]
    assert noms(liste(positions=[achat]), 100, bougies((101, 99), (110.5, 100))) == [("a", "objectif")]
    assert noms(liste(positions=[achat]), 94, bougies((101, 99))) == [("a", "stop")]
    assert noms(liste(positions=[vente]), 100, bougies((101, 99), (106, 99))) == [("v", "stop")]
    assert noms(liste(positions=[vente]), 89.9, bougies((101, 99))) == [("v", "objectif")]
    assert noms(liste(positions=[["s", "GC=F", 1, 95, None, T0]]), 500, bougies((101, 99))) == []      # sans objectif


def test_le_premier_touche_gagne():
    achat = ["a", "GC=F", 1, 95, 110, T0 + 60]
    assert noms(liste(positions=[achat]), 94, bougies((101, 99), (111, 99), (100, 94))) == [("a", "objectif")]
    assert noms(liste(positions=[achat]), 111, bougies((101, 99), (111, 94))) == [("a", "stop")]        # les deux dans la même bougie : le plus prudent


def test_une_liste_abimee_ne_bloque_rien():
    """Catch : un marché retiré de l'appli, ou une ligne illisible, qui empêche toutes les autres alertes de sonner."""
    c = liste(["z", "DISPARU", 1, 110, T0], ["y", "GC=F", 1, None, T0], ["x"], ["h", "GC=F", 1, 110, T0], positions=[["q"], None])
    assert noms(c, 110, bougies((101, 99))) == [("h", "prix")]


# ---------- le relais ----------
class Reponse:
    def __init__(self, lignes, ok=True, code=200):
        self.text, self.ok, self.status_code = "\n".join(json.dumps(x) if isinstance(x, dict) else x for x in lignes), ok, code


def message(abo, contenu, t=T0):
    return {"id": "i", "time": t, "event": "message", "topic": alertes.sujet(abo), "message": alertes.chiffrer(abo, contenu)}


def test_la_derniere_liste_gagne(monkeypatch):
    """Catch : une vieille liste renvoyée (par erreur ou exprès) qui remet des alertes supprimées."""
    vus = []
    monkeypatch.setattr(alertes.requests, "get", lambda url, **k: vus.append((url, k["params"])) or Reponse(
        [{"event": "open", "topic": alertes.sujet(ABO)}, message(ABO, liste(q=T0 + 90), T0 + 90), message(ABO, liste(["x", "GC=F", 1, 110, T0], q=T0 + 50), T0 + 95), "pas du json"]))
    e = alertes.relever([ABO, AUTRE], {}, T0 + 100)
    n = push.empreinte(ABO["e"])
    assert set(e) == {n} and alertes.dechiffrer(ABO, e[n]["c"]) == liste(q=T0 + 90) and e[n]["q"] == T0 + 90
    url, params = vus[0]
    assert len(vus) == 1 and all(alertes.sujet(a) in url for a in (ABO, AUTRE)) and params["poll"] == 1


def test_le_relais_en_panne_ne_perd_rien(monkeypatch):
    n = push.empreinte(ABO["e"])
    avant = {n: {"q": T0, "c": alertes.chiffrer(ABO, liste(q=T0)), "faites": {"x": T0}}}

    def panne(*a, **k):
        raise alertes.requests.ConnectionError("coupé")
    monkeypatch.setattr(alertes.requests, "get", panne)
    assert alertes.relever([ABO], avant, T0 + 100) == avant
    monkeypatch.setattr(alertes.requests, "get", lambda *a, **k: Reponse(["trop de demandes"], ok=False, code=429))
    assert alertes.relever([ABO], avant, T0 + 100) == avant
    assert alertes.relever([], avant, T0 + 100) == {}                                # appareil retiré : sa liste part avec lui


def test_une_nouvelle_liste_oublie_les_alertes_retirees(monkeypatch):
    n = push.empreinte(ABO["e"])
    avant = {n: {"q": T0, "c": "", "faites": {"x": T0, "vieille": T0}}}
    monkeypatch.setattr(alertes.requests, "get", lambda *a, **k: Reponse([message(ABO, liste(["x", "GC=F", 1, 110, T0], q=T0 + 5))]))
    assert alertes.relever([ABO], avant, T0 + 100)[n]["faites"] == {"x": T0}


# ---------- un passage complet ----------
def test_une_alerte_sonne_une_seule_fois_sur_tous_les_appareils(monkeypatch, tmp_path):
    """De l'appli fermée à la notification : le vrai générateur, seul le réseau est remplacé."""
    passer, recus, dossier = installer(monkeypatch, tmp_path)
    monkeypatch.setattr(push, "abonnements", lambda *a: [ABO, AUTRE])
    s = passer()["signaux"]
    prix = {a["ticker"]: a["prix"] for a in s["actifs"]}
    maintenant = int(pd.Timestamp.now("UTC").timestamp())
    c = liste(["haut01", "BTC-USD", -1, prix["BTC-USD"] * 1.5, maintenant], ["loin01", "GC=F", 1, prix["GC=F"] * 3, maintenant],
              positions=[["pos001", "GC=F", 1, prix["GC=F"] * 1.2, prix["GC=F"] * 2, maintenant]], q=maintenant)
    boite = [message(ABO, c, maintenant)]
    monkeypatch.setattr(alertes.requests, "get", lambda *a, **k: Reponse(boite))
    avant = len(recus["telephone"])
    p = passer()
    titres = [t for t, _ in recus["telephone"][avant:]]
    assert sorted(titres) == sorted(2 * ["🔔 Bitcoin : prix atteint", "🛑 Or : ton stop est touché"])
    n = push.empreinte(ABO["e"])
    assert p["signaux"]["push"]["alertes"][n]["q"] == maintenant and sorted(p["signaux"]["push"]["alertes"][n]["faites"]) == ["haut01", "pos001"]
    avant = len(recus["telephone"])
    passer()
    assert len(recus["telephone"]) == avant                                        # une seule fois
    publie = "".join(f.read_text(encoding="utf-8") for f in dossier.glob("*.json"))
    assert "loin01" not in publie and str(round(prix["GC=F"] * 3, 6)) not in publie   # ce que tu surveilles n'est jamais publié en clair


def test_essai_demande_depuis_l_appli(monkeypatch, tmp_path):
    passer, recus, _ = installer(monkeypatch, tmp_path)
    monkeypatch.setattr(push, "abonnements", lambda *a: [ABO, AUTRE])
    passer()
    boite = [message(ABO, liste(t=T0 + 60))]
    monkeypatch.setattr(alertes.requests, "get", lambda *a, **k: Reponse(boite))
    avant = len(recus["telephone"])
    passer(), passer()
    assert [t for t, _ in recus["telephone"][avant:]] == ["🔔 Essai réussi"]              # seulement sur l'appareil qui l'a demandé, une fois


def test_une_panne_des_alertes_n_arrete_jamais_les_ordres(monkeypatch, tmp_path):
    passer, _, dossier = installer(monkeypatch, tmp_path)

    def panne(*a, **k):
        raise RuntimeError("imprévu")
    monkeypatch.setattr(alertes, "relever", panne)
    assert passer()["signaux"]["actifs"] and (dossier / "index.html").exists()
