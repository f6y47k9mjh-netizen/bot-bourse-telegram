"""Les ordres « rebond » : S&P 500, Nasdaq 100, Dow Jones et Russell 2000, décidés à la clôture de Wall Street. De faux marchés dont on connaît la suite, et le robot qui
passe à l'heure qu'on veut : à chaque passage, il ne voit que le passé. Heures UTC ; en novembre, Wall Street ferme à 21 h (22 h à Paris)."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from test_passage import installer
from trading import config, donnees, push, rebond, site
from trading import indicateurs as ind

NOMS = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000"}
CYCLE = [-.6, -.5, -.7, 1.6, .4, -.3, .5, .2, -.4, .3]                 # variations en % : après chaque baisse de plusieurs jours, le prix rebondit
CALME = [.1, -.05, .1, -.05, .1, -.05, .1, -.05, .1, -.05]
TROIS_BAISSES = [.2, -.1, -.1, -.1]                                     # du lundi 16 au jeudi 19 novembre 2026 : le signal tombe le jeudi soir
JEUDI, VENDREDI, LUNDI, MARDI, MERCREDI = "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25"


class Horloge(dt.datetime):
    ici = dt.datetime(2026, 11, 16, tzinfo=dt.timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.ici.astimezone(tz) if tz else cls.ici.replace(tzinfo=None)


def seance(jour, ouverture, cloture):
    """Les bougies de 15 minutes d'une séance, de 9 h 30 à 16 h à New York (13 h la veille de Noël)."""
    n = 14 if jour.strftime("%m-%d") == "12-24" else 26
    p = np.linspace(ouverture, cloture, n + 1)
    t = pd.date_range(f"{jour:%Y-%m-%d} 09:30", periods=n, freq="15min", tz="America/New_York").tz_convert("UTC").tz_localize(None)
    return pd.DataFrame({"Open": p[:-1], "High": np.maximum(p[:-1], p[1:]) * 1.001, "Low": np.minimum(p[:-1], p[1:]) * .999, "Close": p[1:], "Volume": 1.0}, index=t)


def marche(suite, debut, cycle, depart):
    """Trois ans de séances qui suivent toujours le même cycle, puis les variations données à partir du jour `debut`."""
    v = np.r_[np.tile(cycle, 80), suite]
    c = depart * np.cumprod(1 + v / 100)
    ouvres = lambda j: j[j.strftime("%m-%d") != "12-25"]
    jours = ouvres(pd.bdate_range(end=pd.Timestamp(debut) - pd.offsets.BDay(1), periods=810))[-800:].append(ouvres(pd.bdate_range(debut, periods=len(suite) + 3))[:len(suite)])
    o = np.r_[depart, c[:-1]]
    quotidien = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.001, "Low": np.minimum(o, c) * .999, "Close": c, "Volume": 26.0}, index=jours)
    k = len(c) - len(suite) - 10
    return quotidien, pd.concat([seance(j, x, y) for j, x, y in zip(jours[k:], o[k:], c[k:])])


def indice_de_la_peur(*indices, vix=None):
    """Le VIX : 15 d'habitude, 30 les soirs où l'un des indices vient de beaucoup baisser. `vix` : ses clôtures à d'autres dates, ou à une autre valeur."""
    baisse = [(d.Close.diff() < 0).rolling(3).sum().eq(3) | (d.Close.pct_change() < -.02) for d in indices]
    c = pd.Series(np.where(np.any(baisse, axis=0), 30., 15.), indices[0].index)
    for jour, x in (vix or {}).items():
        c[jour] = x
    o = c.shift(1, fill_value=15.)
    return (pd.DataFrame({"Open": o, "High": np.maximum(o, c), "Low": np.minimum(o, c), "Close": c, "Volume": 0.0}),
            pd.concat([seance(j, x, y) for j, x, y in list(zip(c.index, o, c))[-22:]]))


class Monde:
    def __init__(self, monkeypatch, sp, nq=(), debut="2026-11-16", cycle=CYCLE, vix=None, dow=(), russell=()):
        monkeypatch.setattr(dt, "datetime", Horloge)
        plein = lambda v: list(v) + (CALME * 2)[:12 - len(v)]
        self.prix = {"^GSPC": marche(plein(sp), debut, cycle, 5000), "^NDX": marche(plein(nq), debut, cycle, 20000),
                     "^DJI": marche(plein(dow), debut, cycle, 45000), "^RUT": marche(plein(russell), debut, cycle, 2400)}
        self.prix["^VIX"] = indice_de_la_peur(*(p[0] for p in self.prix.values()), vix=vix)
        self.journal, self.avant, self.autres, self.lu, self.absents, self.retard = [], None, {}, None, (), {}

    def cloture(self, jour, t="^GSPC"):
        return self.prix[t][0].Close[jour]

    def atr(self, jour, t="^GSPC"):
        return ind.atr(self.prix[t][0])[jour]

    def e(self, t="^GSPC"):
        return next(a for a in self.avant["actifs"] if a["ticker"] == t)["echelles"]["rebond"]

    def vu(self, t, q):
        """Les prix connus à cet instant, et l'heure où ils ont été lus. La bougie du jour, gardée en mémoire par le robot, date d'avant la clôture."""
        lu = self.retard.get(t, self.lu)                               # la source répond en retard, pour tous ou pour un seul
        if lu == "panne":
            return donnees._normaliser(None), donnees._normaliser(None), None
        jour, quinze = self.prix[t]
        lu = pd.Timestamp(lu or q)
        quinze = quinze[quinze.index <= lu]
        vieille = quinze[(quinze.index >= q.normalize()) & (quinze.index < q - pd.Timedelta(hours=3))]
        return pd.concat([jour[jour.index < q.normalize()], donnees.journees(vieille)]), quinze, lu

    def passage(self, quand):
        """Une analyse du robot. Rend ce qui est nouveau : ordres donnés, ordres à fermer."""
        Horloge.ici, q = Horloge.fromisoformat(quand + "+00:00"), pd.Timestamp(quand)
        cours = {t: self.vu(t, q) for t in self.prix if t not in self.absents}
        actifs = [{"ticker": t, "nom": NOMS[t], "categorie": "Indices actions", "echelles": json.loads(json.dumps(self.autres.get(t, {})))} for t in cours if t in NOMS]
        self.journal, nouveaux, etats = site.decider(actifs, self.journal, self.avant, {t: c[1] for t, c in cours.items() if t in NOMS}, cours, [])
        self.avant, self.journal = (json.loads(site._json(x)) for x in ({"actifs": actifs, "etats": etats}, self.journal))
        return nouveaux

    def rappels(self, quand):
        """Les ventes à rappeler à cet instant, comme le robot les cherche après chaque analyse."""
        Horloge.ici = Horloge.fromisoformat(quand + "+00:00")
        return rebond.rappels(self.journal)

    def soir(self, jour, heure="21"):
        """Deux analyses de suite après la clôture : la deuxième confirme."""
        assert self.passage(f"{jour} {heure}:06") == []
        return self.passage(f"{jour} {heure}:08")


@pytest.fixture
def monde(monkeypatch):
    return lambda *a, **k: Monde(monkeypatch, *a, **k)


# ---------- les heures de Wall Street ----------
def test_heures_de_wall_street():
    """Catch : une heure de Paris écrite en dur, fausse une semaine sur dix (changements d'heure décalés) et les veilles de fête."""
    ferme = lambda j: str(rebond.fermeture(pd.Timestamp(j)))[:16]
    assert [ferme(j) for j in ("2026-11-19", "2026-07-15", "2026-03-20", "2026-12-24", "2026-11-27", "2025-07-03")] == \
        ["2026-11-19 21:00", "2026-07-15 20:00", "2026-03-20 20:00", "2026-12-24 18:00", "2026-11-27 18:00", "2025-07-03 17:00"]
    ouvre = lambda j: str(rebond.ouverture_suivante(pd.Timestamp(j)))[:16]
    assert [ouvre(j) for j in ("2026-11-19", "2026-11-20", "2026-07-15", "2026-11-25", "2026-12-23", "2026-12-24")] == \
        ["2026-11-20 14:30", "2026-11-23 14:30", "2026-07-16 13:30", "2026-11-27 14:30", "2026-12-24 14:30", "2026-12-28 14:30"]
    # jours fériés américains : le 18 janvier 2027, et le 4 juillet 2026 (un samedi) pris le vendredi 3 ; le lundi de Pâques et le 1er mai, New York cote
    assert [ouvre(j) for j in ("2027-01-15", "2026-07-02", "2027-03-25", "2026-04-30")] == \
        ["2027-01-19 14:30", "2026-07-06 13:30", "2027-03-29 13:30", "2026-05-01 13:30"]
    fin = lambda j: str(rebond.derniere_sortie(pd.Timestamp(j)))[:16]                                 # trois séances plus tard, fêtes et week-ends sautés
    assert [fin(j) for j in ("2026-11-19", "2026-11-16", "2026-12-23", "2026-12-21")] == ["2026-11-24 21:00", "2026-11-19 21:00", "2026-12-29 21:00", "2026-12-24 18:00"]


# ---------- un ordre, de sa naissance à sa fin ----------
def test_un_rebond_du_soir_au_lendemain(monde):
    """Catch : un ordre donné avant la fin de la séance, sur la bougie du jour restée en mémoire, deux fois, ou annoncé « plus valable » le lendemain."""
    m = monde(TROIS_BAISSES + [.8])
    assert m.passage(f"{JEUDI} 20:50") == m.passage(f"{JEUDI} 21:02") == []      # la séance n'est pas finie ; puis le dernier prix peut encore bouger
    assert m.passage(f"{JEUDI} 21:06") == [] and m.e()["en_attente"] and not m.e()["valide"]
    (o,) = m.passage(f"{JEUDI} 21:08")
    prix, risque = m.cloture(JEUDI), 2 * m.atr(JEUDI)
    assert (o["ticker"], o["tf"], o["de"], o["vers"], o["be"], o["risque"], o["sortie"]) == ("^GSPC", "rebond", "NEUTRE", "ACHAT", False, .01, "rebond")
    assert [o["prix"], o["stop"], o["tp2"]] == pytest.approx([prix, prix - risque, prix + risque], rel=1e-5) and o["jusqua"].startswith(f"{VENDREDI}T14:30")
    assert m.e()["valide"] and m.e()["seance"] == JEUDI and m.e()["suite"] == 3 and m.e()["validation"]["nb_trades"] > 100
    assert m.e()["au_plus_tard"] == m.journal[0]["au_plus_tard"] == f"{MARDI}T21:00:00+00:00"
    assert m.passage(f"{JEUDI} 21:10") == m.passage(f"{VENDREDI} 09:00") == [] and not m.e()["trop_tard"]     # le lendemain matin, il se passe encore
    assert m.passage(f"{VENDREDI} 14:46") == [] and m.e()["trop_tard"] and m.e()["valide"] and m.journal[0]["resultat"] == "en_cours"
    assert m.passage(f"{VENDREDI} 20:50") == []
    (s,) = m.soir(VENDREDI)
    fin = m.cloture(VENDREDI)
    assert (s["de"], s["vers"], s["motif"]) == ("ACHAT", "NEUTRE", "le rebond a eu lieu") and s["sortie"] == pytest.approx(fin, rel=1e-5)
    j = m.journal[0]
    assert j["resultat"] == "sorti" and j["r"] == pytest.approx((fin - prix) / risque, abs=2e-3) and j["fin"].startswith(f"{VENDREDI}T21:08")
    assert m.passage(f"{VENDREDI} 21:10") == m.passage(f"{LUNDI} 09:00") == [] and not m.e()["valide"] and len(m.journal) == 2


def test_une_grosse_chute_suffit(monde):
    m = monde([.2, .1, .1, -3, .5])
    (o,) = m.soir(JEUDI)
    assert o["vers"] == "ACHAT" and m.e()["suite"] == 1 and m.e()["rsi2"] < 10


# ---------- la confirmation : la peur monte fort à Wall Street ----------
def test_pas_de_rebond_sans_confirmation(monde):
    """Demandé par l'utilisateur (24/12/2026) : sans elle, pas d'ordre. Chaque soir se juge à part : refusé le jeudi, donné le vendredi si la peur est là."""
    m = monde(TROIS_BAISSES + [-.1, .8], vix={JEUDI: 15})
    assert m.soir(JEUDI) == [] and (m.e()["decision"], m.e()["valide"], m.e()["en_attente"]) == ("NEUTRE", False, False)
    assert (m.e()["suite"], m.e()["signal"], m.e()["confirme"], m.e()["peur"]) == (3, True, False, 0)
    (o,) = m.soir(VENDREDI)
    assert o["prix"] == pytest.approx(m.cloture(VENDREDI), rel=1e-5) and (m.e()["signal"], m.e()["confirme"]) == (True, True)
    assert m.e()["peur"] == pytest.approx(30 / 16.5 - 1, abs=1e-3)                                    # 30, contre 16,5 en moyenne sur dix séances


@pytest.mark.parametrize("vix, confirme", [(17.54, False), (17.55, True)])
def test_la_peur_doit_depasser_sa_moyenne_de_15_pour_cent(monde, vix, confirme):
    """Neuf séances à 15, puis ce soir-là. Catch : la moyenne calculée sans la séance du soir (17,5 suffirait), un autre seuil que celui des tests, ou un
    chiffre trop arrondi pour l'appli (14,99 % publié « 15 % » : refusé, et pourtant à la hauteur)."""
    m = monde(TROIS_BAISSES + [.8], vix={JEUDI: vix})
    assert len(m.soir(JEUDI)) == confirme == m.e()["confirme"] == (m.e()["peur"] >= .15) and m.e()["peur"] == pytest.approx(vix / (13.5 + vix / 10) - 1, abs=6e-5)


def test_la_peur_seule_ne_suffit_pas(monde):
    m = monde(CALME, CALME, vix={JEUDI: 40})
    assert m.soir(JEUDI) == [] and (m.e()["signal"], m.e()["confirme"], m.e()["decision"]) == (False, True, "NEUTRE")


def test_sans_le_vix_pas_d_achat(monde):
    """Catch : la source ne donne pas le VIX, ou s'arrête à celui de l'après-midi ou de la veille, et l'ordre part sans confirmation."""
    for panne in ("panne", f"{JEUDI} 20:58", f"{JEUDI} 10:00"):
        m = monde(TROIS_BAISSES + [.8])
        m.retard = {"^VIX": panne}
        assert m.soir(JEUDI) == [] and not m.e()["en_attente"] and (m.e()["signal"], m.e()["confirme"], m.e()["peur"]) == (True, False, None)
        m.retard = {}
        assert m.passage(f"{JEUDI} 21:20") == [] and [o["risque"] for o in m.passage(f"{JEUDI} 21:22")] == [.01]      # dès qu'il est là, l'ordre peut partir
    m = monde(TROIS_BAISSES + [.8])
    m.absents = ("^VIX",)
    assert m.soir(JEUDI) == [] and m.e()["signal"]


def test_sans_le_vix_la_vente_part_quand_meme(monde):
    """Catch : la peur ne sert qu'à acheter ; sans elle, un ordre en cours ne doit ni disparaître, ni rester ouvert."""
    m = monde(TROIS_BAISSES + [.8, -.3])
    m.soir(JEUDI)
    tests = m.e()["validation"]["nb_trades"]
    m.retard = {"^VIX": "panne"}
    assert m.passage(f"{JEUDI} 21:10") == [] and m.e()["valide"] and m.e()["validation"]["nb_trades"] == tests > 100
    (s,) = m.soir(VENDREDI)
    assert s["motif"] == "le rebond a eu lieu" and len(m.rappels(f"{LUNDI} 08:00")) == 1


def test_rien_quand_le_marche_est_calme(monde):
    m = monde(CALME, [.2, -.1, -.1, .1])
    for jour in ("2026-11-17", "2026-11-18", JEUDI, VENDREDI):
        assert m.soir(jour) == [] and m.e()["decision"] == m.e("^NDX")["decision"] == "NEUTRE"


def test_trois_seances_au_plus(monde):
    """Le prix continue de baisser un peu : on sort à la troisième séance, sans racheter le soir même."""
    m = monde(TROIS_BAISSES + [-.1] * 5)
    assert len(m.soir(JEUDI)) == 1
    assert m.soir(VENDREDI) == m.soir(LUNDI) == [] and m.e()["valide"]
    (s,) = m.soir(MARDI)
    assert s["motif"] == "3 séances sans rebond" and m.journal[0]["r"] < 0 and m.journal[0]["au_plus_tard"][:10] == m.journal[0]["fin"][:10] == MARDI
    assert m.passage(f"{MARDI} 21:10") == m.passage(f"{MERCREDI} 09:00") == []                       # le signal est encore là, mais on vient de vendre
    assert [x["vers"] for x in m.soir(MERCREDI)] == ["ACHAT"]                                         # le lendemain, un nouvel ordre est possible


def test_le_stop_passe_avant(monde):
    m = monde(TROIS_BAISSES + [-5, -.5])
    m.soir(JEUDI)
    (s,) = m.passage(f"{VENDREDI} 19:00")
    assert (s["vers"], s["joue"]) == ("NEUTRE", "stop touché") and m.journal[0]["r"] == -1
    assert m.soir(VENDREDI) == []                                                                     # forte baisse, mais pas de rachat le soir d'une perte
    assert [x["vers"] for x in m.soir(LUNDI)] == ["ACHAT"]


# ---------- le rappel du matin ----------
def test_un_rappel_le_matin_du_dernier_jour(monde):
    """La vente est donnée vers 22 h : un seul rappel, à 9 h à Paris, le jour où il faut vendre avant 15 h 30. Catch : le samedi pour le lundi, deux fois, ou une fois l'heure passée."""
    m = monde(TROIS_BAISSES + [.8, -.3])
    m.soir(JEUDI)
    assert m.rappels(f"{VENDREDI} 08:00") == []                                                      # l'ordre est en cours : rien à vendre
    m.soir(VENDREDI)
    avant = [m.rappels(q) for q in (f"{VENDREDI} 21:10", "2026-11-21 08:00", "2026-11-22 08:00", f"{LUNDI} 07:58")]
    assert avant == [[], [], [], []] and "rappel" not in m.journal[0]
    (r,) = m.rappels(f"{LUNDI} 08:00")
    assert (r["ticker"], r["nom"], r["tf"], r["vers"], r["jusqua"][:16]) == ("^GSPC", "S&P 500", "rebond", "RAPPEL", f"{LUNDI}T14:30")
    assert m.rappels(f"{LUNDI} 08:02") == [] and m.journal[0]["rappel"][:16] == f"{LUNDI}T08:00" and len(m.journal) == 2
    assert m.rappels(f"{LUNDI} 14:28") == []
    m.journal[0].pop("rappel")                                                                         # le robot est resté en panne toute la matinée
    assert m.rappels(f"{LUNDI} 14:30") == [] and len(m.rappels(f"{LUNDI} 14:28")) == 1                # à 15 h 30, trop tard ; deux minutes avant, il part encore


def test_pas_de_rappel_juste_apres_la_vente(monde):
    """Catch : le robot revient à 8 h 52, dit de vendre, et répète la même chose à 9 h."""
    m = monde(TROIS_BAISSES + [.8, -.3])
    m.soir(JEUDI)
    m.passage(f"{LUNDI} 07:50")
    assert len(m.passage(f"{LUNDI} 07:52")) == 1 and m.rappels(f"{LUNDI} 08:00") == m.rappels(f"{LUNDI} 09:50") == [] and len(m.rappels(f"{LUNDI} 09:52")) == 1


def test_pas_de_rappel_sans_vente_a_faire(monde):
    """Catch : un rappel pour un ordre déjà coupé par son stop, ou pour une vente sans heure limite."""
    m = monde(TROIS_BAISSES + [-5, -.5])
    m.soir(JEUDI)
    m.passage(f"{VENDREDI} 19:00")
    assert m.rappels(f"{LUNDI} 08:00") == []
    j = {"ticker": "GC=F", "nom": "Or", "tf": "1h", "vers": "ACHAT", "resultat": "sorti", "fin": f"{VENDREDI}T10:00+00:00"}
    m.journal = [j, {**j, "ticker": "^GSPC", "tf": "rebond", "ferme_avant": None}]
    assert m.rappels(f"{LUNDI} 08:00") == []


# ---------- le robot arrêté, la source en panne ----------
def test_robot_arrete_toute_la_soiree(monde):
    """Catch : l'ordre du soir perdu, ou annulé (« donné marché fermé »), alors que le lendemain matin donne d'aussi bons résultats."""
    m = monde(TROIS_BAISSES + [.8])
    assert m.passage(f"{VENDREDI} 08:00") == []
    (o,) = m.passage(f"{VENDREDI} 08:02")
    assert o["prix"] == pytest.approx(m.cloture(JEUDI), rel=1e-5)
    assert m.passage(f"{VENDREDI} 08:04") == [] and m.journal[0]["resultat"] == "en_cours"
    m = monde(TROIS_BAISSES + [.8])
    assert m.passage(f"{VENDREDI} 14:32") == m.passage(f"{VENDREDI} 15:10") == m.passage(f"{VENDREDI} 15:12") == []        # Wall Street a rouvert : trop tard


def test_sortie_donnee_en_retard_plutot_que_jamais(monde):
    m = monde(TROIS_BAISSES + [.8, -.3])
    m.soir(JEUDI)
    assert m.passage("2026-11-21 09:00") == []
    (s,) = m.passage("2026-11-21 09:02")
    assert s["motif"] == "le rebond a eu lieu" and s["sortie"] == pytest.approx(m.cloture(VENDREDI), rel=1e-5) and s["jusqua"].startswith(f"{LUNDI}T14:30")
    m = monde(TROIS_BAISSES + [.8, -.3])
    m.soir(JEUDI)
    m.passage(f"{LUNDI} 15:20")                                                                        # Wall Street a rouvert : plus de « avant 15 h 30 »
    (s,) = m.passage(f"{LUNDI} 15:22")
    assert s["motif"] == "le rebond a eu lieu" and "jusqua" not in s and push.message(s)[1].endswith("maintenant.")


def test_source_en_panne_pas_d_ordre_en_double(monde):
    """Catch : pendant un passage sans prix, l'état de l'ordre se perd, et il sonne une deuxième fois au passage suivant."""
    m = monde(TROIS_BAISSES + [.8])
    m.soir(JEUDI)
    m.lu = "panne"
    assert m.passage(f"{JEUDI} 21:10") == [] and m.e()["valide"]
    m.lu = None
    assert m.passage(f"{JEUDI} 21:12") == [] and len(m.journal) == 1


def test_marche_absent_pendant_un_passage(monde):
    """Catch : la source refuse un marché, il disparaît d'un passage, et son ordre sonne une deuxième fois à son retour (même si les prix du rebond manquent encore)."""
    m = monde(TROIS_BAISSES + [.8])
    m.soir(JEUDI)
    m.absents = ("^GSPC",)
    assert m.passage(f"{JEUDI} 21:10") == []
    m.absents, m.lu = (), "panne"
    assert m.passage(f"{JEUDI} 21:12") == [] and m.e()["valide"] and m.e()["entree"] == m.journal[0]["prix"]
    m.lu = None
    assert m.passage(f"{JEUDI} 21:14") == [] and len(m.journal) == 1


def test_prix_lus_avant_la_cloture(monde):
    """Catch : la source refuse deux lectures de suite juste après la clôture, et l'ordre part sur des prix gardés en mémoire, lus à 21 h 58 (heure de Paris)."""
    m = monde(TROIS_BAISSES + [.8])
    m.lu = f"{JEUDI} 20:58"
    assert m.soir(JEUDI) == [] and not m.e()["en_attente"]
    m.lu = None
    assert m.passage(f"{JEUDI} 21:10") == [] and len(m.passage(f"{JEUDI} 21:12")) == 1


def test_les_deux_indices_sont_necessaires(monde):
    """Catch : un seul indice lu, et l'examen, comme la mise, se décident sans l'autre."""
    m = monde(TROIS_BAISSES + [.8], TROIS_BAISSES + [.8])
    m.absents = ("^NDX",)
    assert m.soir(JEUDI) == [] and not m.e()["en_attente"]
    m.absents = ()
    assert m.passage(f"{JEUDI} 21:10") == [] and [o["risque"] for o in m.passage(f"{JEUDI} 21:12")] == [.005, .005]


def test_derniere_bougie_en_retard(monde):
    """Catch : la source a un quart d'heure de retard à la clôture, et l'ordre part sur un prix de 21 h 30."""
    m = monde(TROIS_BAISSES + [.8])
    jour, quinze = m.prix["^GSPC"]
    m.prix["^GSPC"] = (jour, quinze.drop(pd.Timestamp(f"{JEUDI} 20:45")))
    assert m.soir(JEUDI) == []
    m.prix["^GSPC"] = (jour, quinze)
    assert m.passage(f"{JEUDI} 21:20") == [] and len(m.passage(f"{JEUDI} 21:22")) == 1
    m = monde(TROIS_BAISSES + [.8], TROIS_BAISSES + [.8])                                              # l'autre indice en retard : la mise dépend de lui, on l'attend
    jour, quinze = m.prix["^NDX"]
    m.prix["^NDX"] = (jour, quinze.drop(pd.Timestamp(f"{JEUDI} 20:45")))
    assert m.soir(JEUDI) == [] and not m.e()["en_attente"]
    m.prix["^NDX"] = (jour, quinze)
    assert m.passage(f"{JEUDI} 21:20") == [] and [o["risque"] for o in m.passage(f"{JEUDI} 21:22")] == [.005, .005]


def test_deux_analyses_de_la_meme_seance(monde):
    """Catch : vu une fois jeudi soir, une fois vendredi soir, et compté comme confirmé."""
    m = monde(TROIS_BAISSES + [-.1, .8])
    assert m.passage(f"{JEUDI} 21:06") == [] and m.e()["en_attente"]
    assert m.soir(VENDREDI)[0]["prix"] == pytest.approx(m.cloture(VENDREDI), rel=1e-5)


# ---------- la mise ----------
def test_mise(monde):
    """1 % seul ; 0,5 % chacun quand les deux indices sont pris en même temps : ils montent et baissent ensemble."""
    m = monde(TROIS_BAISSES + [-.1, .8], TROIS_BAISSES + [-.1, .8])
    assert [(o["ticker"], o["risque"]) for o in m.soir(JEUDI)] == [("^GSPC", .005), ("^NDX", .005)]
    m = monde(TROIS_BAISSES + [-.1, .8], [.2, .2, -.1, -.1, -.1, .8])
    assert [o["risque"] for o in m.soir(JEUDI)] == [.01]
    assert [(o["ticker"], o["risque"]) for o in m.soir(VENDREDI)] == [("^NDX", .005)]                 # le S&P 500 est encore ouvert


def test_un_pour_cent_par_soir_a_partager(monde):
    """Catch : quatre indices qui montent et baissent ensemble, et 0,5 % chacun : 2 % risqués sur un seul pari."""
    bas = TROIS_BAISSES + [-.1, .8]
    m = monde(bas, bas, dow=bas, russell=bas)
    ordres = m.soir(JEUDI)
    assert [o["ticker"] for o in ordres] == ["^GSPC", "^NDX", "^DJI", "^RUT"] and [o["risque"] for o in ordres] == [.0025] * 4
    m = monde(bas, bas, dow=bas)
    assert [o["risque"] for o in m.soir(JEUDI)] == [.0033] * 3                                       # arrondi vers le bas : jamais plus de 1 %
    m = monde(bas, bas, dow=[.2, .2, -.1, -.1, -.1, .8])
    m.soir(JEUDI)
    assert [(o["ticker"], o["risque"]) for o in m.soir(VENDREDI)] == [("^DJI", .0033)]                 # les deux de la veille courent encore
    m = monde([-.1, -.1, -.1, .8], [-.1, -.1, -.1, .8], debut="2026-12-21")
    assert [o["risque"] for o in m.soir("2026-12-23")] == [.0025] * 2                                  # pendant les fêtes : la moitié


def test_un_rebond_sur_le_dow_jones_ou_le_russell(monde):
    """Mêmes règles, même suivi que pour le S&P 500 : l'ordre du soir, puis la vente le lendemain."""
    m = monde([], dow=TROIS_BAISSES + [.8])
    (o,) = m.soir(JEUDI)
    assert (o["ticker"], o["nom"], o["vers"], o["risque"]) == ("^DJI", "Dow Jones", "ACHAT", .01)
    (s,) = m.soir(VENDREDI)
    assert (s["ticker"], s["motif"]) == ("^DJI", "le rebond a eu lieu")
    assert [x["ticker"] for x in monde([], russell=TROIS_BAISSES + [.8]).soir(JEUDI)] == ["^RUT"]


def test_fetes_de_fin_d_annee(monde):
    """Mise réduite de moitié du 20 décembre au 2 janvier, pas de nouvel ordre un jour férié ; mais la sortie, elle, est donnée, même la veille de Noël
    où Wall Street ferme à 19 h (heure de Paris)."""
    m = monde([-.1, -.1, -.1, .8], debut="2026-12-21")
    assert [o["risque"] for o in m.soir("2026-12-23")] == [.005]
    (s,) = m.soir("2026-12-24", "18")
    assert s["motif"] == "le rebond a eu lieu"
    m = monde([.2, -.1, -.1, -.1, .8], debut="2026-12-21")
    assert m.soir("2026-12-24", "18") == [] and "férié" in m.e()["validation"]["motifs"][0]


# ---------- les garde-fous ----------
def test_regle_arretee_si_elle_ne_gagne_plus(monde):
    """Catch : la règle continue alors que les rebonds ne marchent plus : l'examen est refait à chaque clôture sur tout l'historique."""
    m = monde(TROIS_BAISSES + [.8], cycle=[-.6, -.5, -.7, -1.6, 1.4, 1.2, .5, .2, -.4, .5])
    assert m.soir(JEUDI) == [] and not m.e()["valide"] and m.e()["validation"]["motifs"]


def ordre_1h(m, jour, **k):
    p = m.cloture(jour)
    return {"date": f"{jour}T15:00+00:00", "ticker": "^GSPC", "nom": "S&P 500", "tf": "1h", "de": "NEUTRE", "vers": "ACHAT", "prix": p, "stop": p * .9,
            "tp1": p * 1.1, "tp2": p * 1.2, "be": False, "risque": .01, "sortie": None, "resultat": "en_cours", **k}


def test_un_seul_ordre_par_marche_dans_les_deux_sens(monde):
    m = monde(TROIS_BAISSES + [.8], TROIS_BAISSES + [.8])
    m.journal = [ordre_1h(m, JEUDI)]
    (o,) = m.soir(JEUDI)
    assert (o["ticker"], o["risque"]) == ("^NDX", .01) and "déjà en cours sur ce marché (1 h)" in m.e()["validation"]["motifs"][0]
    p = m.cloture(JEUDI, "^NDX")
    e = {"decision": "ACHAT", "valide": True, "prix": p, "stop": p * .98, "validation": {"proba_esperance_pos": .99, "motifs": []}}
    Horloge.ici = Horloge.fromisoformat(f"{VENDREDI}T15:00+00:00")
    site.un_ordre_par_marche([{"ticker": "^NDX", "echelles": {"1h": e}}], m.journal)
    assert not e["valide"] and "déjà en cours sur ce marché (rebond)" in e["validation"]["motifs"][0]


def test_les_pertes_d_un_rebond_ne_mettent_rien_en_pause():
    """Mesuré sur 36 ans : s'arrêter 14 jours après deux pertes fait rater les meilleurs rebonds."""
    hier = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
    perte = {"date": hier, "fin": hier, "ticker": "^NDX", "vers": "ACHAT", "resultat": "perdu", "r": -1.0}
    assert list(site.pauses_reelles([{**perte, "tf": t} for t in ("rebond", "rebond", "1h", "1h")])) == [("^NDX", "1h", "ACHAT")]


def test_seuls_les_rebonds_se_donnent_marche_ferme():
    """Catch : la leçon de l'or (ordre donné un dimanche, au prix du vendredi) oubliée pour les autres ordres."""
    b = seance(pd.Timestamp(JEUDI), 100, 101)
    donne = lambda tf: site.evaluer_journal([{"date": f"{VENDREDI}T06:00+00:00", "ticker": "X", "tf": tf, "vers": "ACHAT", "prix": 101, "stop": 99, "tp2": 103}], {"X": b})[0]
    assert donne("1h")["resultat"] == "annule" and donne("rebond")["resultat"] == "en_cours"


# ---------- l'examen ----------
def test_trades_rejoues_comme_l_ordre():
    """Catch : l'examen rejoue une autre règle que celle des ordres (prix, stop, sortie, frais, rachat le soir même)."""
    jour, _ = marche(TROIS_BAISSES + [-.1, .8, .1, .1], "2026-11-16", CYCLE, 5000)
    vix = lambda d, **k: indice_de_la_peur(d, **k)[0].Close
    t = dict(rebond.rejouer("^GSPC", jour, vix(jour)))
    entree, risque = jour.Close[JEUDI], 2 * ind.atr(jour)[JEUDI]
    frais = lambda nuits: (2 * config.cout("^GSPC") + nuits * rebond.NUIT) * entree / risque
    assert t[pd.Timestamp(JEUDI)] == pytest.approx((jour.Close[LUNDI] - entree) / risque - frais(4))      # du jeudi au lundi : quatre nuits
    assert pd.Timestamp(VENDREDI) not in t and pd.Timestamp(LUNDI) not in t
    jour.loc[VENDREDI, ["Open", "High", "Low", "Close"]] = [entree - 3 * risque, entree - 2 * risque, entree - 4 * risque, entree - 3 * risque]
    assert dict(rebond.rejouer("^GSPC", jour, vix(jour)))[pd.Timestamp(JEUDI)] == pytest.approx(-3 - frais(1))      # ouverture sous le stop : la perte dépasse 1 R

    # trois séances sans rebond : vendu le mardi, pas de rachat le soir même ; et pas d'achat un jour férié (le 24 décembre)
    jour = marche(TROIS_BAISSES + [-.1] * 5 + [.8], "2026-11-16", CYCLE, 5000)[0]
    depuis = lambda **k: [str(j)[:10] for j in dict(rebond.rejouer("^GSPC", jour, vix(jour, **k))) if j >= pd.Timestamp(JEUDI)]
    assert depuis() == [JEUDI, MERCREDI]
    assert depuis(vix={JEUDI: 15}) == [VENDREDI] and depuis(vix={JEUDI: 15, VENDREDI: 15, LUNDI: 15}) == [MARDI]      # sans la peur, pas d'achat ce soir-là
    noel = marche(TROIS_BAISSES + [.8, .1], "2026-12-21", CYCLE, 5000)[0]
    assert max(dict(rebond.rejouer("^GSPC", noel, vix(noel)))) < pd.Timestamp("2026-12-20")


@pytest.mark.parametrize("trades, mot", [([-.1] * 40 + [.5, -.5] * 20 + [.1] * 40, "probabilité"), ([1.] * 80 + [-.1] * 40, "plus récents"), ([.5] * 99, "seulement 99")])
def test_examen_severe(monkeypatch, trades, mot):
    """Catch : une règle qui gagne par chance, qui a cessé de marcher, ou qui n'a pas assez d'exemples, est quand même gardée."""
    monkeypatch.setattr(rebond, "rejouer", lambda t, d, vix: [(pd.Timestamp("2020-01-01") + pd.Timedelta(days=i), r) for i, r in enumerate(trades)])
    v = rebond.examen({"^GSPC": pd.DataFrame(index=range(500))}, None)
    assert not v.valide and len(v.motifs) == 1 and mot in v.motifs[0]


def test_examen_sans_aucun_rebond():
    calme, agite = (marche(CALME, "2026-11-16", c, 5000)[0] for c in (CALME, CYCLE))
    v = rebond.examen({"^GSPC": calme}, indice_de_la_peur(calme)[0].Close)
    assert not v.valide and v.nb_trades == 0 and "seulement 0" in v.motifs[0]
    v = rebond.examen({"^GSPC": agite, "^NDX": agite}, indice_de_la_peur(agite)[0].Close * 0 + 15)     # des baisses, mais jamais de peur : aucun achat, donc aucune preuve
    assert not v.valide and v.nb_trades == 0
    v = rebond.examen({"^GSPC": agite, "^NDX": agite}, indice_de_la_peur(agite)[0].Close)
    assert v.valide and v.nb_trades > 100 and "peur" in v.regle_texte


# ---------- ce que tu reçois ----------
def test_la_vente_d_un_rebond_n_est_pas_une_sortie_retenue_apres_test():
    """Catch : « Sortie avant l'objectif : retenue pour N méthodes sur M. Ailleurs, l'appli garde le stop et l'objectif » comptait le rebond parmi les autres."""
    from trading.robustesse import Validation
    v = Validation(1, 60, .5, 2, -1, .5, 2, .99, .5, 9, True, [], regle_texte="x", trades=np.array([2., -1.] * 30))
    seul, avec = (site.rapport_tests([("Or", "1h", v, False), *plus]) for plus in ([], [("S&P 500", rebond.TF, v, True)]))
    assert avec["sorties"] == seul["sorties"] and avec["sorties"]["sur"] == 1 and len(avec["lignes"]) == 2


def test_messages():
    o = {"date": "2026-11-19T21:08+00:00", "ticker": "^GSPC", "nom": "S&P 500", "tf": "rebond", "de": "NEUTRE", "vers": "ACHAT", "prix": 7335.15, "stop": 7086.23,
         "tp2": 7584.07, "jusqua": "2026-11-20T14:30:00+00:00"}
    titre, texte, _ = push.message(o)
    assert titre == "🟢 ACHETER S&P 500 · rebond"
    assert texte == "Prix 7 335,15 · stop 7 086,23 · objectif 7 584,07. À passer le plus tôt possible, avant vendredi 15 h 30. Ouvre l'appli pour la quantité."
    s = {**o, "de": "ACHAT", "vers": "NEUTRE", "sortie": 7412.3, "r": .31, "joue": site.ISSUES["sorti"], "motif": "le rebond a eu lieu", "jusqua": "2026-11-23T14:30:00+00:00"}
    titre, texte, _ = push.message(s)
    assert titre == "🟡 SORS MAINTENANT · S&P 500" and texte == "Le rebond a eu lieu : ferme ton achat au prix du moment (≈ 7 412,30) avant lundi 15 h 30."
    mail = site.message_alerte([o, s], None)
    assert "ACHETER S&P 500* — rebond" in mail and "À passer le plus tôt possible, avant vendredi 15 h 30 : plus tu attends, moins il reste à gagner." in mail and "3 séances" in mail
    assert "SORS MAINTENANT — S&P 500* (rebond)" in mail and "Le rebond a eu lieu. À faire avant lundi 15 h 30." in mail and "Le signal s'est arrêté" not in mail


def test_message_du_rappel():
    r = {"date": "2026-11-23T08:00+00:00", "ticker": "^GSPC", "nom": "S&P 500", "tf": "rebond", "de": "ACHAT", "vers": "RAPPEL", "jusqua": "2026-11-23T14:30:00+00:00"}
    titre, texte, etiquette = push.message(r)
    assert titre == "🟡 RAPPEL · vends ton S&P 500" and texte == "Ferme ton achat au prix du moment, aujourd'hui avant 15 h 30. Déjà fait ? Ignore ce message."
    assert etiquette not in ("sortie-^GSPC-rebond", "ordre-^GSPC-rebond")                             # il s'ajoute à celui de la veille, il ne le remplace pas en silence
    mail = site.message_alerte([r], None)
    assert "🟡 *RAPPEL : vends ton S&P 500*" in mail and "aujourd'hui avant 15 h 30" in mail and "n'est plus proposé" not in mail


def test_notification_gardee_toute_la_nuit(monkeypatch):
    """Catch : téléphone éteint pour la nuit : le service d'Apple oubliait la notification au bout de 6 heures, alors que l'ordre vaut jusqu'à 15 h 30."""
    import pywebpush
    from cryptography.hazmat.primitives.asymmetric import ec
    durees = []
    monkeypatch.setattr(pywebpush, "webpush", lambda **k: durees.append(k["ttl"]) or type("Reponse", (), {"status_code": 201}))
    monkeypatch.setattr(dt, "datetime", Horloge)
    Horloge.ici = Horloge.fromisoformat(f"{JEUDI}T21:08+00:00")
    cle = push.base64.urlsafe_b64encode(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
    o = {"ticker": "^GSPC", "nom": "S&P 500", "tf": "1h", "de": "NEUTRE", "vers": "ACHAT", "prix": 1.0, "stop": .9, "tp2": 1.2}
    push.notifier([o, {**o, "tf": "rebond", "jusqua": f"{VENDREDI}T14:30:00+00:00"}], None, [{"e": "https://exemple/1", "p": "p", "a": "a", "d": cle}])
    assert durees == [6 * 3600, 17 * 3600 + 22 * 60]
    Horloge.ici = Horloge.fromisoformat(f"{VENDREDI}T13:00+00:00")      # un rappel n'arrive jamais après l'heure qu'il annonce
    push.notifier([{**o, "tf": "rebond", "de": "ACHAT", "vers": "RAPPEL", "jusqua": f"{VENDREDI}T14:30:00+00:00"}], None, [{"e": "https://exemple/1", "p": "p", "a": "a", "d": cle}])
    assert durees[2:] == [90 * 60]


# ---------- le robot en entier ----------
@pytest.fixture
def robot(monkeypatch, tmp_path):
    """Le vrai passage du robot, de la lecture des prix à la notification, sur nos faux indices et à l'heure qu'on veut."""
    indices = [a for a in config.ACTIFS if a.ticker in NOMS]
    _, recus, dossier = installer(monkeypatch, tmp_path)
    m = Monde(monkeypatch, TROIS_BAISSES + [.8])
    m.oubliee, m.dow = None, m.prix["^DJI"]                            # une journée que la source ne donne pas
    vu = lambda t: m.vu(t, pd.Timestamp(Horloge.ici).tz_localize(None)) if t in m.prix and t != getattr(m, "absent", None) else (donnees._normaliser(None),) * 2 + (None,)
    lire = lambda t, i="15m", *a, **k: vu(t)[1] if i == "15m" else vu(t)[1].resample("60min", offset="30min").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
    monkeypatch.setattr(config, "ACTIFS", indices)
    monkeypatch.setattr(donnees, "charger", lambda t, *a, **k: vu(t)[0].drop(pd.to_datetime([m.oubliee] if m.oubliee else []), errors="ignore"))
    monkeypatch.setattr(donnees, "charger_intraday", lire)
    monkeypatch.setattr(donnees, "lu_le", lambda t, i: vu(t)[2])

    def passer(quand):
        Horloge.ici = Horloge.fromisoformat(quand + "+00:00")
        for boite in recus.values():
            boite.clear()
        site.main(["--sortie", str(dossier), "--precedent", str(dossier), "--alertes-github"])
        lu = {f: json.loads((dossier / f"{f}.json").read_text(encoding="utf-8")) for f in ("signaux", "journal", "rapport")}
        return lu, [titre for titre, _ in recus["telephone"] if "Notifications activées" not in titre], list(recus["github"])
    return m, passer


def test_de_la_cloture_au_telephone(robot):
    """Catch : le rebond décidé mais jamais envoyé (les alertes ne regardaient que 15 min, 1 h et 4 h), ou envoyé à chaque passage ; et la variation du
    jour et la vente fausses quand Yahoo oublie la veille."""
    m, passer = robot
    m.lu = f"{JEUDI} 20:58"                                            # la source refuse : les prix d'avant la clôture resservent
    assert passer(f"{JEUDI} 21:05")[1:] == passer(f"{JEUDI} 21:07")[1:] == ([], [])
    m.lu = None
    assert passer(f"{JEUDI} 21:07")[1:] == ([], [])
    lu, telephone, mails = passer(f"{JEUDI} 21:08")
    assert telephone == ["🟢 ACHETER S&P 500 · rebond"] and len(mails) == 1 and "À passer le plus tôt possible, avant vendredi 15 h 30" in mails[0]
    assert [(j["ticker"], j["tf"], j["vers"]) for j in lu["journal"]] == [("^GSPC", "rebond", "ACHAT")]
    (ligne,) = [x for x in lu["rapport"]["lignes"] if x["tf"] == "rebond"]
    assert ligne["valide"] and ligne["n"] > 100 and lu["rapport"]["valides"]["n"] == ligne["n"]
    assert passer(f"{JEUDI} 21:10")[1:] == ([], [])
    m.oubliee = JEUDI
    lu, telephone, _ = passer(f"{VENDREDI} 21:06")
    sp = next(a for a in lu["signaux"]["actifs"] if a["ticker"] == "^GSPC")
    assert telephone == [] and sp["intraday"]["variation_jour"] == pytest.approx(.008, abs=1e-4)
    assert sp["echelles"]["rebond"]["peur"] == pytest.approx(15 / 16.5 - 1, abs=1e-3)                  # le VIX aussi a perdu sa veille : 30, refait avec ses bougies de 15 minutes
    assert passer(f"{VENDREDI} 21:08")[1] == ["🟡 SORS MAINTENANT · S&P 500"]
    assert passer(f"{VENDREDI} 21:10")[1:] == ([], [])
    m.oubliee = None
    assert passer(f"{LUNDI} 07:58")[1:] == ([], [])
    lu, telephone, mails = passer(f"{LUNDI} 08:00")                    # le lendemain matin, une deuxième chance de vendre à temps
    assert telephone == ["🟡 RAPPEL · vends ton S&P 500"] and len(mails) == 1 and "aujourd'hui avant 15 h 30" in mails[0]
    assert [j["vers"] for j in lu["journal"]] == ["ACHAT", "NEUTRE"] and passer(f"{LUNDI} 08:02")[1:] == ([], [])


def test_le_dow_jones_et_le_russell_sont_a_part(robot, tmp_path):
    """Catch : deux marchés de plus dans la liste, le radar ou les ordres des autres méthodes, alors qu'ils n'ont été testés que pour les rebonds ;
    ou un rebond du Dow Jones que l'appli ne sait ni dessiner, ni suivre, ni vendre."""
    m, passer = robot
    m.prix["^DJI"], m.prix["^GSPC"] = m.prix["^GSPC"], m.dow           # trois baisses pour le Dow Jones, le calme pour le S&P 500
    passer(f"{JEUDI} 21:06")
    lu, telephone, mails = passer(f"{JEUDI} 21:08")
    s = lu["signaux"]
    assert telephone == ["🟢 ACHETER Dow Jones · rebond"] and "« US Wall Street 30 »" in mails[0]
    assert [a["ticker"] for a in s["actifs"]] == ["^GSPC", "^NDX"] and s["liens"]["t"][:2] == ["^GSPC", "^NDX"]
    dow, russell = s["rebonds"]
    assert (dow["ticker"], dow["nom"], dow["levier_max"], russell["ticker"], russell["capital_com"], russell["levier_max"]) == ("^DJI", "Dow Jones", 20, "^RUT", "US Russell 2000", 10)
    assert list(dow["echelles"]) == list(russell["echelles"]) == ["rebond"] and dow["echelles"]["rebond"]["valide"] and not russell["echelles"]["rebond"]["valide"]
    assert dow["prix"] == pytest.approx(m.cloture(JEUDI, "^DJI"), rel=1e-4) and not dow["intraday"]["ouvert"] and "graphique" not in str(dow)
    g = json.loads((tmp_path / "site" / "graphes" / "_DJI.json").read_text(encoding="utf-8"))
    assert set(g) == {"1h", "1d"} and len(g["1h"]["cours"]) > 60
    (ligne,) = [x for x in lu["rapport"]["lignes"] if x["tf"] == "rebond"]
    assert ligne["nom"] == "Rebonds : S&P 500, Nasdaq 100, Dow Jones, Russell 2000"
    assert passer(f"{JEUDI} 21:10")[1:] == ([], []) and passer(f"{VENDREDI} 21:06")[1] == []          # la mémoire d'un passage à l'autre
    assert passer(f"{VENDREDI} 21:08")[1] == ["🟡 SORS MAINTENANT · Dow Jones"]
    assert passer(f"{LUNDI} 08:00")[1] == ["🟡 RAPPEL · vends ton Dow Jones"]


def test_un_dow_jones_illisible_n_arrete_pas_le_robot(robot):
    """Catch : le Dow Jones manque, et tout le passage avec lui ; ou un rebond en cours oublié, puis annoncé une deuxième fois."""
    m, passer = robot
    m.prix["^DJI"], m.prix["^GSPC"] = m.prix["^GSPC"], m.dow
    passer(f"{JEUDI} 21:06")
    passer(f"{JEUDI} 21:08")
    m.absent = "^DJI"
    lu, telephone, _ = passer(f"{JEUDI} 21:10")
    assert telephone == [] and [a["ticker"] for a in lu["signaux"]["rebonds"]] == ["^RUT"] and len(lu["signaux"]["actifs"]) == 2
    m.absent = None
    lu, telephone, _ = passer(f"{JEUDI} 21:12")
    assert telephone == [] and lu["signaux"]["rebonds"][0]["echelles"]["rebond"]["valide"]


def test_le_vix_en_panne_n_arrete_pas_le_robot(robot, monkeypatch, capsys):
    """Catch : la lecture du VIX échoue, et tout le passage avec elle : plus aucun ordre, sur aucun marché."""
    m, passer = robot
    lire = donnees.charger_intraday

    def refuser(t, *a, **k):
        if t == "^VIX":
            raise ConnectionError("refusé")
        return lire(t, *a, **k)
    monkeypatch.setattr(donnees, "charger_intraday", refuser)
    assert passer(f"{JEUDI} 21:06")[1:] == passer(f"{JEUDI} 21:08")[1:] == ([], [])
    sp = next(a for a in passer(f"{JEUDI} 21:10")[0]["signaux"]["actifs"] if a["ticker"] == "^GSPC")["echelles"]["rebond"]
    assert (sp["signal"], sp["peur"], sp["valide"]) == (True, None, False) and "refusé" in capsys.readouterr().out
    monkeypatch.setattr(donnees, "charger_intraday", lire)
    assert passer(f"{JEUDI} 21:12")[1] == [] and passer(f"{JEUDI} 21:14")[1] == ["🟢 ACHETER S&P 500 · rebond"]
