"""Les calculs des outils de la page (radar, heures, saisons, questions), exécutés tels quels par Node."""
import json
import shutil

import pytest

from trading import config

from test_modele_site import js
from test_passage import installer, valider_un_achat

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node absent")


# ---------- radar : ce qui manque à un ordre ----------
BON, RATE = [1, 98, 1.93, 60, 1], [0, 63, 1.05, 217, 1]


def marche(**e):
    """Un marché dont l'échelle 1 h a tout pour donner un ordre d'achat, sauf ce que `e` change."""
    base = {"decision": "ACHAT", "score": 0.5, "valide": False, "hausse": 4, "baisse": 0, "fiables": 5, "examens": {"ACHAT": BON, "VENTE": RATE},
            "prix": 4310.0, "cloture": 4305.0, "atr": 10.0, "mm200": 4290.0, "tendance": 1,
            "validation": {"sens": 1, "nb_trades": 60, "proba_esperance_pos": 0.98, "profit_factor": 1.93, "esperance_recente": 0.2, "valide": True, "motifs": []}}
    neutre = {"decision": "NEUTRE", "score": 0, "hausse": 0, "baisse": 0}
    return {"ticker": "GC=F", "categorie": "Métaux précieux", "echelles": {"15m": neutre, "1h": {**base, **e}, "4h": neutre, "1d": neutre}}


def manque(a, tf="1h", **ctx):
    c = js("conditions(D.a, D.tf, D.ctx)", a=a, tf=tf, ctx={"ouvert": True, **ctx})
    return c, [x["cle"] for x in c["l"] if not x["ok"]]


def test_un_ordre_valide_est_au_centre():
    c, m = manque(marche(valide=True, validation={"valide": True, "nb_trades": 60, "proba_esperance_pos": 0.91, "profit_factor": 1.3, "motifs": []}))
    assert m == [] and c["d"] == 0 and c["valide"] and c["sens"] == "ACHAT"     # un ordre déjà donné reste au centre, même s'il ne repasserait pas l'examen


def test_il_ne_manque_qu_un_signal():
    """Le cas le plus utile : l'examen est réussi, le marché n'attend qu'un signal. Catch : le radar qui dit seulement « rien »."""
    c, m = manque(marche(decision="NEUTRE", score=0.24, validation=None))
    signal = next(x for x in c["l"] if x["cle"] == "signal")
    assert m == ["signal"] and c["sens"] == "ACHAT" and "80 %" in signal["d"].replace("\u00a0", " ")
    loin, _ = manque(marche(decision="NEUTRE", score=0.03, validation=None))
    assert 0 < c["d"] < loin["d"] <= 1                                       # plus le signal monte, plus le point se rapproche


@pytest.mark.parametrize("change,ctx,attendu,mot", [
    ({"validation": {"valide": False, "nb_trades": 217, "proba_esperance_pos": 0.6326, "profit_factor": 1.05, "motifs": ["x"]}}, {}, "examen", "63 %"),
    ({"validation": {"valide": False, "nb_trades": 7, "proba_esperance_pos": 0.99, "profit_factor": 3, "motifs": ["x"]}}, {}, "examen", "7 trades, il en faut 10"),
    ({"hausse": 1}, {}, "methodes", "2"),
    ({"tendance": -1, "mm200": 4320.5}, {}, "longue", "sous sa moyenne des 200 dernières bougies"),
    ({}, {"ouvert": False}, "marche", "réouverture"),
    ({"joue": {"sens": "ACHAT", "fin": "objectif atteint"}}, {}, "feu", "déjà"),
    ({"parti": True}, {}, "feu", "parti"),
    ({"pause": True}, {}, "feu", "pause"),
    ({"en_attente": True}, {}, "feu", "confirm"),
    ({}, {"blocage": "Inflation américaine"}, "feu", "Inflation américaine"),
])
def test_chaque_raison_a_son_explication(change, ctx, attendu, mot):
    c, m = manque(marche(**change), **ctx)
    detail = next(x for x in c["l"] if x["cle"] == attendu)["d"].replace("\u00a0", " ")
    assert m == [attendu] and mot in detail and 0 < c["d"] <= 1


def test_une_vente_ne_se_fait_que_sous_la_moyenne():
    """Le même calcul que le robot, dans les deux sens."""
    vente = {"decision": "VENTE", "hausse": 0, "baisse": 4, "examens": {"ACHAT": RATE, "VENTE": BON}}
    c, m = manque(marche(**vente))
    assert m == ["longue"] and "au-dessus de sa moyenne des 200 dernières bougies" in next(x for x in c["l"] if x["cle"] == "longue")["d"]
    c, m = manque(marche(**vente, tendance=-1, mm200=4320.0))
    assert "longue" not in m and "en dessous de sa moyenne" in next(x for x in c["l"] if x["cle"] == "longue")["d"]


def test_le_radar_dit_quel_prix_il_faut_repasser():
    c, _ = manque(marche(tendance=-1, mm200=4320.5))
    assert "(4 320,5)" in next(x for x in c["l"] if x["cle"] == "longue")["d"].replace("\u202f", " ").replace("\u00a0", " ")


def test_plus_le_prix_est_pres_de_sa_moyenne_plus_l_ordre_est_proche():
    pres, loin = (manque(marche(tendance=-1, mm200=m))[0]["d"] for m in (4306.0, 4400.0))
    assert 0 < pres < loin <= 1


def test_une_analyse_d_avant_la_regle_reste_lisible():
    """Un appareil peut garder un moment la dernière analyse de l'ancienne version, sans cette moyenne. Catch : « null » à l'écran, ou une condition inventée."""
    a = marche(valide=True)
    for k in ("tendance", "mm200"):
        del a["echelles"]["1h"][k]
    c, m = manque(a)
    assert m == [] and "longue" not in [x["cle"] for x in c["l"]]


def test_quinze_minutes_plus_exigeant():
    a = marche()
    a["echelles"]["15m"] = {**a["echelles"]["1h"], "validation": {"valide": False, "nb_trades": 57, "proba_esperance_pos": 0.9613, "profit_factor": 1.8, "motifs": ["échelle 15 min"]}}
    c, m = manque(a, "15m")
    assert m == ["examen"] and "97 %" in next(x for x in c["l"] if x["cle"] == "examen")["d"].replace("\u00a0", " ")


def test_seul_le_bitcoin_peut_dire_non():
    """Depuis le 27/12/2026, une échelle plus longue qui dit le contraire ne bloque plus un ordre : le radar ne doit plus la compter. Le Bitcoin, si,
    pour les autres cryptos : le robot ne le regarde que quand tout le reste est bon, le radar doit le voir avant."""
    a = marche(decision="NEUTRE", score=0.2, validation=None)
    a["echelles"]["4h"] = {"decision": "VENTE", "score": -0.5}
    assert manque(a)[1] == ["signal"] and manque(marche(contredit=True, hausse=1))[1] == ["methodes"]
    eth = {**marche(), "ticker": "ETH-USD", "categorie": "Crypto"}
    assert manque(eth, btc={"1h": "VENTE"})[1] == ["tendance"] and manque(eth, btc={"1h": "ACHAT"}, ouvert=False)[1] == ["feu"]    # une crypto n'est jamais fermée


def test_chaque_condition_se_lit_apres_il_manque():
    """Catch (24/12/2026) : « Il manque 1 chose pour une vente : rien ne le bloque. »"""
    c, _ = manque(marche())
    assert [x["t"] for x in c["l"]] == ["Un signal net", "Deux méthodes d'accord", "L'examen du passé", "La tendance longue", "Le marché ouvert", "La voie libre"]


def test_plus_il_manque_de_choses_plus_c_est_loin():
    un = manque(marche(hausse=1))[0]["d"]
    deux = manque(marche(hausse=1, tendance=-1))[0]["d"]
    trois = manque(marche(hausse=0, decision="NEUTRE", score=0.02, tendance=-1, validation=None))[0]["d"]
    assert un <= 1 < deux <= 2 < trois


def test_le_radar_dit_la_meme_chose_que_le_robot(tmp_path):
    """Sur un vrai passage : un ordre validé est au centre, et rien d'autre n'y est. Catch : un marché montré « prêt » alors que le robot l'a refusé."""
    with pytest.MonkeyPatch.context() as m:
        passer, *_ = installer(m, tmp_path)
        valider_un_achat(m)
        s = passer()["signaux"]
    r = js("D.a.flatMap(a => ['15m', '1h', '4h'].filter(tf => a.echelles[tf]).map(tf => { const c = conditions(a, tf, {ouvert: a.intraday.ouvert}); return [a.ticker + '|' + tf, c.valide, a.echelles[tf].valide, c.d, c.l.length, c.l.every(x => x.t && x.d && !/undefined|NaN|null/.test(x.d))]; }))", a=s["actifs"])
    assert len(r) == 9 and [x[0] for x in r if x[1]] == [x[0] for x in r if x[2]] == ["GC=F|1h"]
    assert all((x[3] == 0) == x[2] and x[4] == 6 and x[5] for x in r)


# ---------- heures et saisons ----------
def test_la_meilleure_plage_d_un_marche():
    h = [None] * 9 + [1, 1, 1, 1, 1, 2, 3, 4, 3, 1] + [None] * 5
    p = js("plageForte(D.h)", h=h)
    assert (p["de"], p["a"]) == (15, 18) and p["fois"] == pytest.approx((10 / 3) / 1.8, abs=0.01)
    nuit = [4, 3] + [1] * 21 + [5]
    assert [js("plageForte(D.h)", h=nuit)[k] for k in ("de", "a")] == [23, 2]          # une plage peut passer minuit
    assert js("plageForte(D.h)", h=[None] * 24) is None and js("plageForte(D.h)", h=[None] * 23 + [2])["de"] == 23


def test_les_mois_d_un_marche():
    v = [float(k % 12 + 1) if k % 24 < 12 else -float(k % 12 + 1) for k in range(1, 121)]  # une année en hausse, une en baisse
    m = js("saisonDe(D.s)", s={"debut": "2016-02", "v": v, "encours": 1.5})
    assert len(m) == 12 and [x["n"] for x in m] == [10] * 12 and [x["haut"] + x["bas"] for x in m] == [10] * 12
    assert m[1]["v"][0] == [2016, 2.0] and m[0]["v"][0] == [2017, -1.0] and m[0]["v"][-1] == [2026, 1.0] and m[1]["moy"] == pytest.approx(0.0)


# ---------- demande-moi ----------
QUESTIONS = [
    # l'ordre, le vide
    ("Pourquoi j'ai pas d'ordre ?", "pas_ordre", None), ("pk ya pas dordre", "pas_ordre", None), ("Claude j'ai plus rien là depuis 2 jours", "pas_ordre", None),
    ("toujours rien ??", "pas_ordre", None), ("pourquoi pas d'ordre sur l'or", "pas_ordre", "GC=F"), ("Pq le bitcoin a pas de signal", "pas_ordre", "BTC-USD"),
    ("je fais quoi là ?", "que_faire", None), ("qu'est-ce que je dois faire maintenant", "que_faire", None), ("y a un ordre ?", "que_faire", None), ("jachete quoi", "que_faire", None),
    ("quel est le prochain ordre", "proche", None), ("c'est quoi le plus proche d'un ordre ?", "proche", None),
    ("je peux acheter de l'or ?", "puis_je", "GC=F"), ("est ce que je vend le petrole brent", "puis_je", "BZ=F"), ("bon moment pour acheter du solana ?", "puis_je", "SOL-USD"), ("Faut acheter l'argent ou pas", "puis_je", "SI=F"),
    # les trades
    ("où en est mon trade ?", "mes_trades", None), ("mes positions", "mes_trades", None), ("jv voir mes trades en cours", "mes_trades", None),
    ("je sors ou pas ?", "sortir", None), ("quand sortir du trade", "sortir", None), ("est-ce que je dois fermer ma position", "sortir", None),
    # les marchés
    ("l'or est ouvert ?", "ouvert", "GC=F"), ("L'or est fermé non ?", "ouvert", "GC=F"), ("a quelle heure ouvre le cac 40", "ouvert", "^FCHI"), ("quels marchés sont ouverts", "ouvert", None),
    ("prix du bitcoin", "prix", "BTC-USD"), ("c combien le petrol", "prix", "CL=F"), ("combien vaut l'argent", "prix", "SI=F"), ("ethereum", "prix", "ETH-USD"), ("s&p 500 ?", "prix", "^GSPC"),
    ("est-ce que l'or va monter ?", "tendance", "GC=F"), ("le nasdaq baisse ?", "tendance", "^NDX"), ("tendance du dogecoin", "tendance", "DOGE-USD"),
    ("qu'est-ce qui monte le plus aujourd'hui ?", "podium", None), ("la plus grosse baisse", "podium", None),
    # l'argent
    ("j'ai gagné combien ?", "resultats", None), ("resultat de la semaine", "resultats", None), ("combien ça rapporte", "resultats", None),
    ("pourquoi j'ai perdu ?", "perte", None), ("pk jperd tt le temps", "perte", None),
    ("je mets combien ?", "risque", None), ("combien je peux perdre au max", "risque", None), ("quelle quantité pour l'or", "risque", "GC=F"),
    ("est-ce que c'est fiable ?", "fiable", None), ("je peux te faire confiance", "fiable", None), ("je vais vraiment gagner de l'argent ?", "fiable", None),
    # les mots
    ("c'est quoi un stop loss ?", "mot", None), ("ça veut dire quoi R", "mot", None), ("explique moi mm50", "mot", None), ("c quoi le levier", "mot", None),
    # l'agenda
    ("y a des annonces aujourd'hui ?", "annonces", None), ("actu sur le pétrole", "actus", "CL=F"), ("c'est ouvert à Noël ?", "feries", None), ("les jours fériés", "feries", None),
    ("quelle est la meilleure heure pour l'or ?", "heures", "GC=F"), ("quand est-ce que ça bouge le plus", "heures", None),
    ("quel mois l'or baisse le plus ?", "saison", "GC=F"), ("le bitcoin en janvier ça donne quoi", "saison", "BTC-USD"), ("est-ce que les prix vont baisser après Noël", "saison", None),
    # l'appli
    ("je reçois pas les notifications", "notifs", None), ("mes alertes", "alertes", None), ("ça marche pas", "maj", None), ("c'est à jour ?", "maj", None),
    ("change mon capital", "reglages", None), ("mode sombre", "reglages", None), ("qui bouge avec l'or ?", "liens", "GC=F"),
    ("salut", "salut", None), ("merci frérot", "merci", None), ("tu sais faire quoi ?", "aide", None),
    ("quelle est la capitale du Pérou", "perdu", None), ("", "perdu", None),
    # d'autres façons de le dire (essai du 22/12/2026, phrases écrites sans regarder les règles)
    ("y a quoi de bon aujourd'hui", "que_faire", None), ("donne moi un trade", "que_faire", None), ("je veux un trade maintenant", "que_faire", None), ("rien de rien aujourd'hui c'est abusé", "pas_ordre", None),
    ("ca fait 3 jours que j'ai pas d'ordre", "pas_ordre", None), ("pourquoi tu me donnes jamais rien", "pas_ordre", None), ("c'est quand le prochain trade", "proche", None),
    ("l'or il va faire quoi", "tendance", "GC=F"), ("gold ca monte ou ca descend", "tendance", "GC=F"), ("pourquoi l'or baisse", "tendance", "GC=F"), ("le btc est a combien", "prix", "BTC-USD"), ("nasdak", "prix", "^NDX"),
    ("bitcion ca dit quoi", "prix", "BTC-USD"), ("argent", "prix", "SI=F"), ("combien vaut 1 euro en dollar", "prix", "EURUSD=X"), ("cac40 il est ou", "prix", "^FCHI"),
    ("la bourse ouvre a quelle heure", "ouvert", None), ("wall street ferme a quelle heure", "ouvert", "^GSPC"), ("c'est ouvert demain ?", "ouvert", None), ("le petrole c'est ouvert le dimanche ?", "ouvert", "CL=F"), ("le 25 decembre c'est ouvert", "feries", None), ("demain c'est ferie ?", "feries", None),
    ("a quelle heure trader le dax", "heures", "^GDAXI"), ("quand est ce que l'or bouge le plus", "heures", "GC=F"), ("historiquement le ble monte en juillet ?", "saison", "ZW=F"),
    ("mon stop est trop loin ?", "mes_trades", None), ("je garde mon trade ou pas", "mes_trades", None), ("on est a combien de pertes", "resultats", None), ("taux de reussite", "resultats", None), ("combien j'ai perdu depuis le debut", "resultats", None),
    ("c'est rentable ou pas", "fiable", None), ("est ce que je vais devenir riche", "fiable", None), ("quel levier mettre", "risque", None), ("quel est le risque", "risque", None), ("si je mets 500 euros je gagne combien", "risque", None),
    ("ca sert a quoi le stop", "mot", None), ("que veut dire echelle 4h", "mot", None), ("la fed parle quand", "annonces", None), ("il se passe quoi sur le petrole", "actus", "CL=F"), ("la semaine prochaine ca donne quoi", "avenir", None),
    ("previens moi quand y a un ordre", "notifs", None), ("envoie moi une notif si le gaz passe 5", "alerte", "NG=F"), ("enleve mes alertes", "alertes", None), ("change la couleur", "reglages", None), ("ca bug", "maj", None), ("l'appli est en retard", "maj", None),
    ("salut ca va ?", "salut", None), ("salut l'or est ouvert ?", "ouvert", "GC=F"), ("t'es la ?", "salut", None), ("t'es une ia ?", "qui", None), ("c'est quoi ton avis sur solana", "puis_je", "SOL-USD"), ("tu me conseilles quoi", "que_faire", None),
    ("combien de temps dure un trade", "duree", None), ("comment je passe un ordre sur capital", "passer", None), ("comment on achète", "passer", None), ("y a combien de frais", "mot", None),
    ("c'est quoi un rebond ?", "mot", None), ("explique moi les rebonds", "mot", None), ("ça veut dire quoi ordre rebond", "mot", None), ("y a un rebond ?", "rebond", None), ("pourquoi pas de rebond sur le nasdaq", "rebond", "^NDX"),
    ("c'est quand le prochain rebond", "rebond", None), ("combien de temps dure un rebond", "duree", None), ("je sors du rebond ?", "sortir", None), ("le s&p va rebondir ?", "tendance", "^GSPC"),
    ("c'est quoi le vix ?", "mot", None), ("explique moi le vix", "mot", None), ("c'est quoi l'indice de la peur", "mot", None), ("c'est quoi une confirmation ?", "mot", None), ("c'est quoi la confirmation d'un rebond", "mot", None),
    ("le vix est à combien ?", "rebond", None), ("y a une confirmation ?", "rebond", None), ("pourquoi le rebond est pas confirmé", "rebond", None), ("j'ai peur de tout perdre", "perdu", None),
]


def test_les_questions_comme_on_les_ecrit():
    r = js("D.q.map(q => { const c = comprendre(q, D.t); return [c.i, c.t]; })", q=[q for q, *_ in QUESTIONS], t=[a.ticker for a in config.ACTIFS])
    rates = [f"{q!r} : {x} au lieu de {[i, t]}" for (q, i, t), x in zip(QUESTIONS, r) if x != [i, t]]
    assert not rates, "\n".join(rates)


@pytest.mark.parametrize("q,t,n,sens", [
    ("préviens-moi si l'or passe 4300", "GC=F", 4300, None), ("alerte bitcoin 95 000", "BTC-USD", 95000, None), ("sonne quand le btc atteint 100k", "BTC-USD", 100000, None),
    ("dis-moi si l'argent descend sous 38,5", "SI=F", 38.5, -1), ("alerte moi si l'euro dollar dépasse 1.0835", "EURUSD=X", 1.0835, 1), ("previens moi quand le cac 40 monte à 8 000 points", "^FCHI", 8000, 1),
    ("alerte s&p 500 à 7000", "^GSPC", 7000, None), ("crée une alerte", None, None, None), ("mets une alerte sur le gaz", "NG=F", None, None),
])
def test_creer_une_alerte_en_l_ecrivant(q, t, n, sens):
    """Catch : le 40 de « CAC 40 » ou le 500 de « S&P 500 » pris pour le prix de l'alerte."""
    c = js("comprendre(D.q, D.t)", q=q, t=[a.ticker for a in config.ACTIFS])
    assert (c["i"], c["t"], c.get("n"), c.get("sens")) == ("alerte", t, n, sens)


def test_argent_et_mais_ne_sont_pas_toujours_des_marches():
    """Catch : « j'ai perdu de l'argent » compris comme le cours du métal, « mais » pris pour le maïs."""
    f = lambda q: js("comprendre(D.q, D.t).t", q=q, t=[a.ticker for a in config.ACTIFS])
    assert [f(q) for q in ("j'ai perdu de l'argent", "combien d'argent je risque", "mon argent", "mais pourquoi y a rien", "ça vaut 20 euros")] == [None] * 5
    assert [f(q) for q in ("comment gagner de l'argent", "j'ai peur de perdre de l'argent", "l'argent que j'ai perdu", "tu fais de l'argent avec quoi")] == [None] * 4
    assert [f(q) for q in ("l'argent est ouvert ?", "je veux l'argent", "une commande sur l'argent", "prix de l'argent", "vendre de l'argent", "alerte 40 l'argent", "l'argent")] == ["SI=F"] * 7
    assert [f(q) for q in ("le maïs est ouvert ?", "prix du mais", "les mines d'or", "le pétrole", "acheter de l'argent", "l'euro")] == ["ZC=F", "ZC=F", "GDX", "CL=F", "SI=F", "EURUSD=X"]


@pytest.mark.parametrize("avant,q,attendu", [
    ({"i": "ouvert", "t": "GC=F"}, "et le bitcoin ?", ["ouvert", "BTC-USD"]), ({"i": "pas_ordre", "t": "GC=F"}, "l'argent", ["pas_ordre", "SI=F"]), ({"i": "puis_je", "t": "GC=F"}, "et le nasdaq", ["puis_je", "^NDX"]),
    ({"i": "prix", "t": "GC=F"}, "il est ouvert ?", ["ouvert", "GC=F"]), ({"i": "prix", "t": "GC=F"}, "il va monter ?", ["tendance", "GC=F"]), ({"i": "ouvert", "t": "GC=F"}, "ça monte ou ça descend ?", ["tendance", "GC=F"]),
    ({"i": "puis_je", "t": "GC=F"}, "pourquoi ?", ["pas_ordre", "GC=F"]), ({"i": "tendance", "t": "BTC-USD"}, "pourquoi pas ?", ["pas_ordre", "BTC-USD"]),
    ({"i": "ouvert", "t": "^FCHI"}, "et demain ?", ["ouvert", "^FCHI"]), ({"i": "saison", "t": "GC=F", "mois": 11}, "et en janvier ?", ["saison", "GC=F"]), ({"i": "saison", "t": "GC=F", "mois": 11}, "et l'argent ?", ["saison", "SI=F"]),
    # ce qui n'a rien à voir avec le marché d'avant reste général
    ({"i": "prix", "t": "GC=F"}, "ça marche pas", ["maj", None]), ({"i": "prix", "t": "GC=F"}, "mes trades", ["mes_trades", None]), ({"i": "prix", "t": "GC=F"}, "pourquoi il y a pas d'ordre ?", ["pas_ordre", None]),
    ({"i": "prix", "t": "GC=F"}, "il y a des annonces ?", ["annonces", None]), ({"i": "ouvert", "t": "GC=F"}, "quels marchés sont ouverts", ["ouvert", None]), ({"i": "prix", "t": "GC=F"}, "c'est quoi le levier", ["mot", None]),
    ({"i": "ouvert", "t": "BTC-USD"}, "il est à combien ?", ["prix", "BTC-USD"]), ({"i": "tendance", "t": "GC=F"}, "et il vaut combien ?", ["prix", "GC=F"]), ({"i": "ouvert", "t": "GC=F"}, "il fait beau aujourd'hui", ["perdu", None]),
    ({"i": "resultats", "t": None}, "et le bitcoin ?", ["prix", "BTC-USD"]), (None, "et le bitcoin ?", ["prix", "BTC-USD"]), (None, "il est ouvert ?", ["ouvert", None]), ({"i": "ouvert", "t": "GC=F"}, "prix du bitcoin", ["prix", "BTC-USD"]),
])
def test_une_conversation_se_suit(avant, q, attendu):
    """« Et le bitcoin ? » juste après « l'or est ouvert ? » : on parle encore de l'ouverture."""
    c = js("suiteDe(D.q, D.t, D.avant)", q=q, t=[a.ticker for a in config.ACTIFS], avant=avant)
    assert [c["i"], c["t"]] == attendu


def test_la_suite_garde_ou_change_le_mois():
    t = [a.ticker for a in config.ACTIFS]
    assert js("suiteDe(\"et l'argent ?\", D.t, {i: 'saison', t: 'GC=F', mois: 11}).mois", t=t) == 11 and js("suiteDe('et en janvier ?', D.t, {i: 'saison', t: 'GC=F', mois: 11}).mois", t=t) == 0
    assert js("suiteDe('et demain ?', D.t, {i: 'ouvert', t: '^FCHI'}).demain", t=t) is True


def test_la_suite_garde_le_jour():
    """« L'or est ouvert le dimanche ? » puis « et le bitcoin ? » : on parle encore du dimanche."""
    t = [a.ticker for a in config.ACTIFS]
    assert [js("comprendre(D.q, D.t).jour ?? null", q=q, t=t) for q in ("l'or est ouvert le dimanche ?", "le gaz est ouvert le week-end ?", "l'or est ouvert ?")] == ["dimanche", "week-end", None]
    assert js("suiteDe('et le bitcoin ?', D.t, {i: 'ouvert', t: 'GC=F', jour: 'dimanche'}).jour", t=t) == "dimanche"


@pytest.mark.parametrize("q,sens", [("qu'est-ce qui monte le plus", 1), ("la plus grosse baisse", -1), ("quel marché chute le plus", -1), ("le top du jour", 1), ("le pire marché", -1)])
def test_le_podium_dans_le_bon_sens(q, sens):
    c = js("comprendre(D.q, D.t)", q=q, t=[a.ticker for a in config.ACTIFS])
    assert (c["i"], c["sens"]) == ("podium", sens)


@pytest.mark.parametrize("q,attendu", [("préviens-moi si l'or baisse de 2 %", [2, True, -1]), ("alerte si le bitcoin prend 5%", [5, True, None]), ("préviens-moi si le gaz monte de 3 pour cent", [3, True, 1]), ("préviens-moi si l'or passe 4300", [4300, None, None])])
def test_une_alerte_en_pourcentage(q, attendu):
    """Catch : « si l'or baisse de 2 % » qui crée une alerte au prix de 2 dollars."""
    c = js("comprendre(D.q, D.t)", q=q, t=[a.ticker for a in config.ACTIFS])
    assert c["i"] == "alerte" and [c["n"], c.get("pc"), c.get("sens")] == attendu


@pytest.mark.parametrize("c,cur,attendu", [({"n": 1083, "n2": 1.083}, 1.07, 1.083), ({"n": 43816, "n2": 43.816}, 45000, 43816), ({"n": 4300}, 4210, 4300), ({"n": 2, "pc": True, "sens": -1}, 4000, 3920), ({"n": 2, "pc": True, "sens": None}, 4000, 4080)])
def test_le_nombre_dit_est_lu_comme_un_prix_de_ce_marche(c, cur, attendu):
    """« 1.083 » : mille quatre-vingt-trois pour l'or, un virgule zéro quatre-vingt-trois pour l'euro."""
    assert js("prixDit(D.c, D.cur)", c=c, cur=cur) == pytest.approx(attendu)


def test_les_questions_que_l_appli_propose_sont_comprises():
    """Les suites proposées sous une réponse sont écrites par l'appli, avec le nom de chaque marché : elle doit se comprendre elle-même."""
    import re
    page = (config.RACINE / "trading" / "modele_site.html").read_text(encoding="utf-8") if hasattr(config, "RACINE") else open("trading/modele_site.html", encoding="utf-8").read()
    noms = dict(re.findall(r'"([^"]+)":"([^"]+)"', re.search(r"const NOMS = \{(.*?)\};", page, re.S).group(1)))
    r = js("""Object.entries(D.noms).flatMap(([t, nom]) => { nom = nom.replace(' (métal)', ''); return suitesMarche(nom).map(([i, q]) => { const c = comprendre(q, D.t); return [q, i, t, c.i, c.t]; }); })""", noms=noms, t=[a.ticker for a in config.ACTIFS + config.A_REBOND])
    assert len(noms) == 22 and len(r) >= 22 * 5
    rates = [f"{q!r} : {i2, t2} au lieu de {i, t}" for q, i, t, i2, t2 in r if (i, t) != (i2, t2)]
    assert not rates, "\n".join(rates)


@pytest.mark.parametrize("dit,t", [("le dow jones il monte ?", "^DJI"), ("prix du dow", "^DJI"), ("us30", "^DJI"), ("wall street 30", "^DJI"), ("russell 2000", "^RUT"), ("le russel ça vaut combien", "^RUT"),
                                   ("us 2000", "^RUT"), ("wall street", "^GSPC"), ("prix du s&p 500", "^GSPC"), ("us500", "^GSPC")])
def test_les_quatre_indices_americains(dit, t):
    assert js("comprendre(D.q, D.t)", q=dit, t=["^GSPC", "^NDX", "^DJI", "^RUT"])["t"] == t


def test_un_marche_absent_de_l_appli_n_est_pas_invente():
    assert js("comprendre('prix du xrp', D.t)", t=["GC=F"])["t"] is None and js("comprendre('prix du bitcoin', D.t)", t=["GC=F"])["t"] is None


# ---------------------------------------------------------------- la place de chaque marché sur le radar

FAMILLES = {"Métaux": ["GC=F", "SI=F", "PL=F", "GDX", "HG=F"], "Énergie": ["CL=F", "BZ=F", "NG=F"], "Agricole": ["ZW=F", "ZC=F"],
            "Indices": ["^GSPC", "^NDX", "^FCHI", "^GDAXI"], "Devises": ["EURUSD=X", "JPY=X"], "Crypto": ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD"]}
VINGT = [(t, f) for f, l in FAMILLES.items() for t in l]


def _places(ds):
    return js("placesRadar(D.l)", l=[{"t": t, "cat": f, "d": d} for (t, f), d in zip(VINGT, ds)])


def test_chaque_marche_garde_son_cap_sur_le_radar():
    """L'angle dit quel marché c'est : il ne doit jamais dépendre de ce qu'il manque, sinon tout saute à chaque analyse."""
    a, b = _places([2] * 20), _places([(i * 7 % 13) / 3 for i in range(20)])
    assert [p["angle"] for p in a["points"]] == [p["angle"] for p in b["points"]]
    angles = [p["angle"] for p in a["points"]]
    assert angles == sorted(angles) and 0 < angles[0] and angles[-1] < 360 and min(y - x for x, y in zip(angles, angles[1:])) > 10
    assert [f["nom"] for f in a["familles"]] == list(FAMILLES)
    for f in a["familles"]:
        assert all(f["de"] < p["angle"] < f["a"] for p in a["points"] if p["cat"] == f["nom"])


def test_plus_il_manque_de_choses_plus_le_point_est_loin_du_centre():
    r = js("[0, .2, .9, 1, 1.4, 2, 2.6, 3, 4, 5.9].map(rayonRadar)")
    assert r == sorted(r) and r[0] <= .12 and r[-1] <= 1 and len(set(r)) == len(r)
    p = _places([0] + [3] * 19)["points"]
    assert abs(p[0]["x"]) < .13 and abs(p[0]["y"]) < .13                                   # un ordre validé est au centre
    assert all(abs((q["x"] ** 2 + q["y"] ** 2) ** .5 - r[7]) < 1e-6 for q in p[1:])


def test_les_noms_du_radar_ne_se_chevauchent_jamais():
    """Catch : vingt noms les uns sur les autres. Les plus proches d'abord ; celui que tu as touché est toujours écrit."""
    code = """D.cas.map(ds => { const P = placesRadar(D.l.map((x, i) => ({...x, d: ds[i]}))).points.map((p, i) => ({...p, x: p.x * 150, y: p.y * 150, w: 30 + (i * 17 % 40), sel: i === 13}));
      return {P, N: nomsRadar(P, {l: 187, h: 12})}; })"""
    cas = [[2] * 20, [(i * 7 % 13) / 3 for i in range(20)], [0] * 20, [1 + (i % 3) * .1 for i in range(20)], [5.9] * 20]
    for r in js(code, l=[{"t": t, "cat": f} for t, f in VINGT], cas=cas):
        noms, pts = r["N"], r["P"]
        assert any(n["t"] == "^GDAXI" for n in noms) and len(noms) >= 5
        boites = [(n["x"], n["y"] - 6, n["x"] + n["w"], n["y"] + 6) for n in noms]
        for i, a in enumerate(boites):
            assert -187 <= a[0] and a[2] <= 187
            for b in boites[i + 1:]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)
        libres = [n for n in noms if n["t"] != "^GDAXI"]
        for n in libres:                                                                # un nom ne cache le point d'aucun autre marché
            assert not any(n["x"] - 3 < p["x"] < n["x"] + n["w"] + 3 and abs(n["y"] - p["y"]) < 9 for p in pts if p["t"] != n["t"]), n


def test_la_seance_et_le_jour_ferie_bloquent_aussi():
    c, absents = manque(marche(), attente="Jour férié : pas de nouvel ordre.")
    assert absents == ["feu"] and c["l"][-1]["d"] == "Jour férié : pas de nouvel ordre."
