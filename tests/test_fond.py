"""Ordres de fond en direct (trading/fond.py) : quand ils sont donnés, à quelle taille, comment leur stop remonte et comment ils finissent."""
import datetime as dt

import pandas as pd
import pytest

from trading import fond

UTC = dt.timezone.utc
MARDI = dt.datetime(2026, 6, 2, 8, 0, tzinfo=UTC)          # mardi 2 juin 2026, 10 h à Paris


def position(signal="2026-06-01", **k):
    return {"signal": signal, "attente": True, "entree": None, "distance": 6.0, "suivi": 8.0, "haut": None, "stop": None, "r": 0.0, "jours": 0,
            "renfort": 0, "mise": 1.0, **k}


def etat(*positions, **k):
    return {"famille": "Crypto", "action": False, "atr": 2.0, "cloture": 101.5, "jour": "2026-06-01", "positions": list(positions), "refus": None, **k}


def nouveaux(etats, journal=(), prix=102.0, ouvert=True, quand=MARDI):
    return fond.nouveaux(etats, list(journal), {t: {"prix": prix, "ouvert": ouvert} for t in etats}, quand)


# ---------------------------------------------------------------- donner un ordre

def test_ordre_donne_au_prix_du_moment_sans_objectif():
    l = nouveaux({"BTC-USD": etat(position())})
    assert len(l) == 1
    j = l[0]
    assert (j["ticker"], j["tf"], j["vers"], j["prix"], j["stop"]) == ("BTC-USD", "fond", "ACHAT", 102.0, 96.0)
    assert j["tp1"] is None and j["tp2"] is None and j["risque"] == pytest.approx(0.01) and j["resultat"] == "en_cours"
    assert j["id"] == "BTC-USD|2026-06-01" and not j["rejoint"] and j["nom"] == "Bitcoin"


def test_mise_selon_le_type_d_ordre():
    """Catch : action ou renfort donnés à pleine mise."""
    e = {"BTC-USD": etat(position(renfort=1, mise=0.5)), "NVDA": etat(position(mise=0.5), famille="Tech", action=True)}
    r = {j["ticker"]: (j["risque"], j["renfort"], j["nom"]) for j in nouveaux(e)}
    assert r == {"BTC-USD": (pytest.approx(0.005), 1, "Bitcoin"), "NVDA": (pytest.approx(0.005), 0, "Nvidia")}


def test_pas_d_ordre_marche_ferme_ni_la_nuit():
    """Catch : la leçon de l'or, donné un dimanche marché fermé ; et un ordre à 3 h du matin que personne ne peut prendre."""
    e = {"BTC-USD": etat(position())}
    assert not nouveaux(e, ouvert=False)
    assert not nouveaux(e, quand=MARDI.replace(hour=4, minute=59))      # 6 h 59 à Paris (heure d'été)
    assert nouveaux(e, quand=MARDI.replace(hour=5, minute=0))           # 7 h
    assert not nouveaux(e, quand=MARDI.replace(hour=20, minute=0))      # 22 h


def test_un_seul_ordre_par_signal():
    """Catch : ordre redonné à chaque passage, ou une deuxième fois après avoir touché son stop."""
    e = {"BTC-USD": etat(position())}
    j = nouveaux(e)[0]
    assert not nouveaux(e, [j])
    assert not nouveaux(e, [{**j, "resultat": "perdu"}])
    assert nouveaux({"BTC-USD": etat(position("2026-06-12"))}, [{**j, "resultat": "perdu"}], quand=MARDI + dt.timedelta(days=11))      # nouveau signal : nouvel ordre


def test_rejoindre_une_tendance_deja_lancee():
    """Position du portefeuille type ouverte sans que l'ordre ait été donné : au prix du moment, avec le stop du moment."""
    p = position("2026-05-28", attente=False, entree=100.0, haut=110.0, stop=98.0)
    j = nouveaux({"BTC-USD": etat(p)}, prix=108.0)[0]
    assert (j["prix"], j["stop"], j["haut"], j["rejoint"]) == (108.0, 98.0, 110.0, True)


def test_rejoindre_trop_tard_ou_trop_pres_du_stop():
    p = lambda jour, stop: {"BTC-USD": etat(position(jour, attente=False, entree=100.0, haut=110.0, stop=stop))}
    assert nouveaux(p("2026-05-12", 98.0), prix=108.0)                  # 21 jours : encore bon
    assert not nouveaux(p("2026-05-11", 98.0), prix=108.0)              # 22 jours : trop tard
    assert not nouveaux(p("2026-05-28", 105.1), prix=108.0)             # à moins de 1,5 ATR (3 points) du stop
    assert not nouveaux(p("2026-05-28", 109.0), prix=108.0)             # déjà sous le stop


def test_historique_corrige_pas_de_deuxieme_ordre():
    """Catch : Yahoo corrige une vieille bougie, le signal glisse d'un jour : l'appli redonnerait un ordre déjà pris (ou déjà fini)."""
    j = nouveaux({"BTC-USD": etat(position("2026-05-28", attente=False, entree=100.0, haut=110.0, stop=98.0))}, prix=108.0)[0]
    decale = {"BTC-USD": etat(position("2026-05-29", attente=False, entree=100.0, haut=110.0, stop=98.0))}
    assert not nouveaux(decale, [{**j, "resultat": "perdu"}], prix=108.0)
    renfort = {"BTC-USD": etat(position("2026-06-01", renfort=1, mise=0.5))}
    assert nouveaux(renfort, [j], prix=108.0)                           # un vrai renfort, lui, peut venir quelques jours après


def test_on_ne_rejoint_un_marche_qu_une_fois():
    """Catch : au lancement, deux ordres le même jour, au même prix, sur le même marché (la position et son renfort)."""
    p = [position("2026-05-20", attente=False, entree=100.0, haut=110.0, stop=98.0), position("2026-05-28", attente=False, entree=104.0, haut=110.0, stop=99.0, renfort=1, mise=0.5)]
    l = nouveaux({"BTC-USD": etat(*p)}, prix=108.0)
    assert [j["signal"] for j in l] == ["2026-05-20"]
    assert not nouveaux({"BTC-USD": etat(*p)}, l, prix=108.0)
    vieux = [{**p[0], "signal": "2026-03-02"}, p[1]]                     # la position de base est trop vieille : on rejoint par le renfort récent
    assert [j["signal"] for j in nouveaux({"BTC-USD": etat(*vieux)}, prix=108.0)] == ["2026-05-28"]


# ---------------------------------------------------------------- suivre un ordre

def ordre(prix=102.0, stop=96.0, quand=MARDI, **k):
    return {"id": "BTC-USD|2026-06-01", "signal": "2026-06-01", "renfort": 0, "date": quand.isoformat(timespec="minutes"), "ticker": "BTC-USD", "nom": "Bitcoin", "tf": "fond", "de": "NEUTRE", "vers": "ACHAT",
            "prix": prix, "stop": stop, "tp1": None, "tp2": None, "risque": 0.01, "suivi": 8.0, "haut": prix, "stop_actuel": stop, "releves": [], "resultat": "en_cours", "r_actuel": 0.0, **k}


def quinze(debut, *barres):
    """Bougies de 15 min (ouverture, haut, bas, clôture) à partir de `debut`."""
    idx = pd.date_range(debut, periods=len(barres), freq="15min")
    return pd.DataFrame(barres, columns=["Open", "High", "Low", "Close"], index=idx).astype(float).assign(Volume=1.0)


def jours(debut, *clotures):
    idx = pd.date_range(debut, periods=len(clotures))
    c = pd.Series(clotures, idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1.0})


SEMAINE = jours("2026-06-02", 105, 111, 112)               # mardi, mercredi, jeudi 4 juin : plus haute clôture 112 → stop à 104


def suivre(j, q, d=SEMAINE, quand="2026-06-05 07:00"):
    return fond.suivre([j], {"BTC-USD": q}, {"BTC-USD": d}, dt.datetime.fromisoformat(quand).replace(tzinfo=UTC))


def test_stop_remonte_le_vendredi_matin_une_seule_fois():
    j, q = ordre(), quinze("2026-06-05 05:45", (112, 113, 111, 112), (112, 113, 111, 112.5))
    assert suivre(j, q, quand="2026-06-05 05:50") == [] and j["stop_actuel"] == 96          # avant 6 h UTC : rien ne change
    ev = suivre(j, q)
    assert [(e["type"], e["de"], e["a"]) for e in ev] == [("stop", 96.0, 104.0)]
    assert j["stop_actuel"] == 104 and len(j["releves"]) == 1
    assert suivre(j, q) == []                                                              # pas deux fois le même message
    assert j["stop"] == 96 and j["resultat"] == "en_cours"                                 # le stop de départ reste la mesure du risque


def test_un_sommet_d_avant_l_entree_ne_compte_pas():
    """Catch : stop remonté sous un plus haut que la position n'a jamais connu (elle sortirait aussitôt)."""
    j = ordre()
    suivre(j, quinze("2026-06-05 06:00", (112, 113, 111, 112)), jours("2026-05-28", 130, 130, 130, 130, 130, 105, 111, 112))
    assert j["stop_actuel"] == 104


def test_les_bougies_de_15_minutes_priment_sur_la_journee():
    """Catch : fin datée de minuit et au prix d'ouverture de la journée, alors que l'heure et le prix exacts sont connus."""
    j = ordre()
    q = quinze("2026-06-03 08:00", (102, 103, 101, 102), (97, 98, 95, 97))
    suivre(j, q, jours("2026-06-02", 101, 96, 97), quand="2026-06-05 05:00")
    assert (j["fin"], j["sortie_prix"]) == ("2026-06-03T08:15:00", 96.0)


def test_le_nouveau_stop_ne_vaut_pas_pour_la_nuit_d_avant():
    """Catch : ordre déclaré fini parce que le prix est passé, jeudi soir, sous un stop que personne n'avait encore remonté."""
    j = ordre()
    q = quinze("2026-06-05 05:30", (105, 106, 103, 105), (105, 106, 104.5, 105), (105, 106, 104.5, 105))
    suivre(j, q)
    assert j["resultat"] == "en_cours" and j["stop_actuel"] == 104


def test_stop_touche_gain_mesure_en_risque_de_depart():
    j = ordre()
    ev = suivre(j, quinze("2026-06-05 06:00", (106, 107, 105, 105), (105, 105, 103, 104)))
    assert (j["resultat"], j["r"], j["sortie_prix"]) == ("gagne", pytest.approx((104 - 102) / 6, abs=1e-3), 104.0)
    assert j["fin"].startswith("2026-06-05T06:15") and "r_actuel" not in j
    assert [e["type"] for e in ev] == ["stop", "fin"]


def test_courbe_d_un_ordre_fini():
    """La page montre un ordre fini des mois plus tard : ses prix sont gardés avec lui, un par jour, du mois d'avant l'entrée jusqu'à la sortie."""
    j = ordre()
    avant = jours("2026-03-28", *range(40, 106))                          # clôtures connues du 28 mars au 1er juin
    j["date"] = "2026-06-01T08:00+00:00"
    j["vu"] = "2026-06-01T08:00:00"
    suivre(j, quinze("2026-06-02 06:00", (99, 100, 90, 95)), avant, quand="2026-06-02 08:00")
    assert j["resultat"] == "perdu"
    c = j["courbe"]
    jour = lambda m: pd.Timestamp(m * 60, unit="s")
    assert len(c["t"]) == len(c["c"]) and jour(c["t"][0]) == pd.Timestamp("2026-05-04") and c["c"][-1] == 105
    assert jour(c["t"][-1]) == pd.Timestamp("2026-06-01")


def test_longue_courbe_reste_legere():
    """Catch : un ordre de deux ans qui alourdit le journal, téléchargé toutes les deux minutes ; ou la fin du trade coupée."""
    d = jours("2024-01-01", *range(100, 700))
    c = fond.courbe(d, "2024-02-20T08:00+00:00")
    assert len(c["t"]) <= 120 and c["c"][-1] == 699 and pd.Timestamp(c["t"][0] * 60, unit="s") < pd.Timestamp("2024-02-01")
    assert fond.courbe(None, "2024-02-20T08:00+00:00") is None and fond.courbe(d.iloc[:1], "2024-02-20T08:00+00:00") is None


def test_ouverture_sous_le_stop_au_prix_d_ouverture():
    j = ordre()
    suivre(j, quinze("2026-06-03 08:00", (90, 91, 89, 90)), jours("2026-06-02", 101), quand="2026-06-03 08:10")
    assert (j["resultat"], j["r"], j["sortie_prix"]) == ("perdu", -2.0, 90.0)


def test_petit_relevement_ignore():
    """Catch : déranger l'utilisateur pour quelques centimes (moins de 0,1 R)."""
    j = ordre()
    assert suivre(j, quinze("2026-06-05 06:00", (104, 105, 103, 104)), jours("2026-06-02", 104, 104.5, 104.5)) == []       # 104,5 − 8 = 96,5
    assert j["stop_actuel"] == 96


def test_bougie_en_formation_relue_au_passage_suivant():
    """Catch : bougie de 15 min lue à moitié formée puis jamais relue : un stop touché passerait inaperçu."""
    j = ordre()
    suivre(j, quinze("2026-06-03 08:00", (102, 103, 101, 102)), jours("2026-06-02", 101), quand="2026-06-03 08:05")
    assert j["resultat"] == "en_cours" and j["r_actuel"] == 0
    suivre(j, quinze("2026-06-03 08:00", (102, 103, 95.5, 97)), jours("2026-06-02", 101), quand="2026-06-03 08:14")
    assert j["resultat"] == "perdu"


def test_sans_bougies_15_min_la_journee_suffit():
    """Catch : panne de plusieurs jours, un stop touché entre-temps jamais vu."""
    j = ordre()
    fond.suivre([j], {}, {"BTC-USD": jours("2026-06-02", 101, 99, 90, 91)}, dt.datetime(2026, 6, 6, 7, tzinfo=UTC))
    assert j["resultat"] == "perdu" and j["fin"].startswith("2026-06-04") and j["sortie_prix"] == 90


def test_l_ordre_ne_regarde_pas_avant_son_entree():
    j = ordre()
    suivre(j, quinze("2026-06-02 07:30", (95, 96, 90, 95), (95, 96, 90, 95), (102, 103, 101, 102), (102, 103, 101, 103.5)), jours("2026-06-02"), quand="2026-06-02 08:20")
    assert j["resultat"] == "en_cours" and j["r_actuel"] == pytest.approx(0.25)


def test_les_autres_ordres_du_journal_ne_sont_pas_touches():
    autre = {"ticker": "GC=F", "tf": "4h", "vers": "VENTE", "date": MARDI.isoformat(), "prix": 100.0, "stop": 101.0, "tp2": 95.0, "resultat": "en_cours"}
    copie = dict(autre)
    fond.suivre([autre], {"GC=F": quinze("2026-06-03 08:00", (100, 120, 99, 119))}, {}, MARDI + dt.timedelta(days=2))
    assert autre == copie


def test_journal_raccourci_sans_perdre_un_ordre_ouvert():
    """Catch : une position de six mois effacée du journal par 300 lignes plus récentes : plus jamais de message pour elle."""
    vieux = ordre()
    j = [vieux, ordre(resultat="perdu")] + [ordre(resultat="gagne")] * 300
    assert fond.raccourcir(j, 300) == [vieux] + j[2:]


# ---------------------------------------------------------------- division d'action (« split ») : le prix change d'échelle, pas la position

def test_division_d_action_l_ordre_suit():
    """Catch : action divisée par 10 dans la nuit, comptée comme une perte de 12 R."""
    j = ordre(1020.0, 960.0, suivi=80.0, repere=["2026-06-01", 1015.0])
    d = jours("2026-06-01", 101.5, 105, 111, 112)                            # tout l'historique est recalculé par la Bourse : 1015 est devenu 101,5
    suivre(j, quinze("2026-06-05 06:00", (112, 113, 111, 112)), d)
    assert j["resultat"] == "en_cours"
    assert (j["prix"], j["stop"], j["stop_actuel"]) == (pytest.approx(102), pytest.approx(96), pytest.approx(104))
    assert j["repere"] == ["2026-06-01", 101.5] and j["r_actuel"] == pytest.approx(10 / 6, abs=1e-3)


def test_dividende_ne_change_pas_l_ordre():
    j = ordre(repere=["2026-06-01", 101.5])
    suivre(j, quinze("2026-06-03 08:00", (102, 103, 101, 102)), jours("2026-06-01", 101.1, 101), quand="2026-06-03 08:10")      # 0,4 % de dividende retiré du passé
    assert (j["prix"], j["stop"]) == (102.0, 96.0)


def test_prix_et_historique_pas_encore_a_la_meme_echelle():
    """Catch : bougies de 15 min déjà divisées par 10, historique journalier encore en mémoire à l'ancien prix : on attend."""
    j = ordre(1020.0, 960.0, suivi=80.0, repere=["2026-06-01", 1015.0])
    d = jours("2026-06-01", 1015, 1050)
    assert suivre(j, quinze("2026-06-03 08:00", (105, 106, 104, 105)), d, quand="2026-06-03 08:10") == []
    assert j["resultat"] == "en_cours" and j["prix"] == 1020
    e = {"NVDA": etat(position(), action=True, cloture=1050.0)}
    assert not nouveaux(e, prix=105.0) and nouveaux(e, prix=1049.0)


def test_ordre_garde_un_repere_de_prix():
    j = nouveaux({"NVDA": etat(position(), action=True, cloture=101.5, jour="2026-06-01")})[0]
    assert j["repere"] == ["2026-06-01", 101.5]


# ---------------------------------------------------------------- ce que reçoit le téléphone

def test_notification_d_un_nouvel_ordre():
    from trading import push
    j = nouveaux({"NVDA": etat(position(mise=0.5), action=True)})[0]
    titre, corps, tag = push.message(j)
    assert titre == "🟢 ACHETER Nvidia" and "102,00" in corps and "96,00" in corps and "objectif" not in corps and tag == "ordre-NVDA|2026-06-01"
    assert push.message({**j, "renfort": 1})[0] == "🟢 RENFORCER Nvidia"


def test_stops_a_remonter_dans_un_seul_message():
    """Catch : une notification par position le vendredi matin, ou un stop à remonter sur une position déjà fermée."""
    from trading import push
    a, b, c = ordre(nom="Or"), ordre(nom="Nvidia"), ordre(nom="Apple", resultat="gagne", r=1.25, sortie_prix=104.0, fin="2026-06-05T06:15:00")
    m = fond.messages([{"type": "stop", "ordre": a, "de": 96.0, "a": 104.0}, {"type": "stop", "ordre": b, "de": 50.0, "a": 55.5},
                       {"type": "stop", "ordre": c, "de": 96.0, "a": 104.0}, {"type": "fin", "ordre": c}])
    assert [x["type"] for x in m] == ["stops", "fin"] and all(x["tf"] == "fond" for x in m)
    titre, corps, _ = push.message(m[0])
    assert titre == "⬆️ Remonte 2 stops" and corps.splitlines()[:2] == ["Or : 96,00 → 104,00", "Nvidia : 50,00 → 55,50"] and "Apple" not in corps
    titre, corps, _ = push.message(m[1])
    assert titre == "🏁 Apple : +1,2 R" and "104,00" in corps


def test_e_mail_des_ordres_de_fond():
    from trading.site import message_alerte
    j = nouveaux({"NVDA": etat(position(mise=0.5), action=True)})[0]
    m = message_alerte([j, *fond.messages([{"type": "stop", "ordre": ordre(nom="Or"), "de": 96.0, "a": 104.0}, {"type": "fin", "ordre": ordre(nom="Apple", resultat="perdu", r=-1.0, sortie_prix=96.0, fin="2026-06-05T06:15:00")}])], None)
    assert "ACHETER Nvidia" in m and "Stop loss 96,00" in m and "Take profit" not in m and "1:1" in m
    assert "Or : 96,00 → 104,00" in m and "Apple" in m and "−1,0 R" in m


# ---------------------------------------------------------------- un passage complet

def test_passage_complet_de_l_ordre_a_la_sortie():
    from tests.test_tendance import hausse
    from trading import tendance
    vendredi = dt.datetime(2026, 5, 29, 22, 30, tzinfo=UTC)
    q = {"GC=F": hausse(0.001, casse=True), "^GSPC": hausse(0.0008)}
    s = tendance.systeme(q, vendredi.replace(tzinfo=None))
    assert fond.a_suivre(s["etat"], []) == []                                   # aucune action ici : rien de plus à télécharger
    p = float(q["GC=F"]["Close"].iloc[-1])
    lundi = dt.datetime(2026, 6, 1, 8, 5, tzinfo=UTC)
    q15 = {"GC=F": quinze("2026-06-01 07:45", (p, p + 1, p - 1, p), (p, p + 1, p - 1, p + 0.5)), "^GSPC": quinze("2026-05-29 19:45", (1, 1, 1, 1))}
    r = fond.passage(s, q15, [], lundi)
    assert [(j["ticker"], j["prix"]) for j in r["nouveaux"]] == [("GC=F", p + 0.5)]
    assert r["cours"]["GC=F"]["ouvert"] and not r["cours"]["^GSPC"]["ouvert"]   # dernière bougie vendredi soir : fermé
    assert r["cours"]["GC=F"]["var"] == pytest.approx((p + 0.5) / p - 1)
    journal = r["nouveaux"]
    assert fond.passage(s, q15, journal, lundi)["nouveaux"] == []
    bas = p * 0.8
    r = fond.passage(s, {"GC=F": quinze("2026-06-01 08:15", (p, p, bas, bas))}, journal, lundi + dt.timedelta(minutes=20))
    assert journal[0]["resultat"] == "perdu" and [x["type"] for x in r["annonces"]] == ["fin"]


def test_actions_a_suivre_de_pres():
    e = {"AAPL": etat(action=True, rang=3), "NVDA": etat(action=True, rang=None), "TSLA": etat(position(attente=False), action=True, rang=None), "GC=F": etat(rang=0),
         "META": etat(action=True, rang=None)}
    assert fond.a_suivre(e, [{**ordre(), "ticker": "META"}, {**ordre(resultat="perdu"), "ticker": "NVDA"}]) == ["AAPL", "META", "TSLA"]


# ---------------------------------------------------------------- ce que la page affiche

def test_fiche_d_un_marche():
    from tests.test_tendance import hausse
    d = hausse(0.001)
    e = etat(position(attente=False, haut=110.0, stop=98.0, entree=100.0), action=True, rang=2, sur=20, fort=True, signal=False, plus_haut=104.123456, mm200=88.0, au_dessus=False, famille="Tech")
    f = fond.fiche("NVDA", e, {"prix": 100.0, "ouvert": True, "var": 0.01, "heure": "x"}, d)
    assert (f["ticker"], f["nom"], f["categorie"], f["capital_com"], f["levier"]) == ("NVDA", "Nvidia", "Tech", "Nvidia", 1)
    assert f["cours"] == {"prix": 100.0, "ouvert": True, "var": 0.01, "heure": "x"}
    assert len(f["mini"]) == 60 and f["mini"][-1] == pytest.approx(d["Close"].iloc[-1], rel=1e-3)
    assert f["fond"]["rang"] == 2 and f["fond"]["positions"][0]["stop"] == 98.0
    or_ = fond.fiche("GC=F", etat(famille="Métaux précieux"), {"prix": 1.0}, d)
    assert or_["capital_com"] == "Gold" and or_["levier"] == 20 and fond.fiche("BTC-USD", etat(), {"prix": 1.0}, d)["levier"] == 1


def test_preuve_redonne_le_capital_du_test():
    """La page recalcule le parcours avec le capital de l'utilisateur : les trades publiés doivent suffire à retrouver la courbe."""
    from tests.test_tendance import hausse
    import numpy as np
    from trading import tendance
    rng = np.random.default_rng(3)
    q = {}
    for t in ("GC=F", "SI=F", "^GSPC", "BTC-USD", "ETH-USD"):
        d = hausse(0.0005, n=1500)
        c = 100 * np.exp(np.cumsum(rng.normal(0.0006, 0.012, 1500)))
        q[t] = d.assign(Open=np.r_[c[0], c[:-1]], High=c * 1.005, Low=c * 0.995, Close=c)
    s = tendance.systeme(q, pd.Timestamp("2026-06-01"))
    p = fond.preuve(s)
    assert p["bilan"]["n"] == len(p["trades"]) > 20
    cap = 1.0
    for ticker, debut, fin, r, mise, renfort in sorted(p["trades"], key=lambda x: x[2]):
        cap *= 1 + 0.01 * mise * r
    ans = (pd.Timestamp(p["bilan"]["fin"]) - pd.Timestamp(p["bilan"]["debut"])).days / 365.25
    assert cap ** (1 / ans) - 1 == pytest.approx(p["bilan"]["rendement_an"], abs=2e-3)
    assert set(p["noms"]) == {t[0] for t in p["trades"]} and p["noms"]["GC=F"] == "Or (Gold)"
    # la Bourse américaine simplement achetée et gardée, mois par mois, sur la même période
    t, c = p["reference"]["t"], p["reference"]["c"]
    jour = lambda n: pd.Timestamp("1970-01-01") + pd.Timedelta(days=n)
    assert jour(t[0]) == pd.Timestamp(p["bilan"]["debut"]) and len(t) == len(c) and t == sorted(set(t))
    fin = q["^GSPC"]["Close"].iloc[-1]
    assert c[0] == 1 and c[-1] == pytest.approx(fin / q["^GSPC"]["Close"].asof(jour(t[0])), rel=1e-3) and 40 <= len(t) <= 80


def test_preuve_sans_la_bourse_americaine():
    from tests.test_tendance import hausse
    from trading import tendance
    s = tendance.systeme({"GC=F": hausse(0.0005, n=1500)}, pd.Timestamp("2026-06-01"))
    assert fond.preuve(s)["reference"] is None
