"""Les calculs de la page (bloc <calculs> de modele_site.html), exécutés tels quels par Node."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from trading import config, page, robustesse, site

HTML = (Path(__file__).parents[1] / "trading" / "modele_site.html").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node absent")


def js(expression: str, **d):
    """Valeur d'une expression JavaScript, calculée avec les fonctions de la page. `d` : les données, sous le nom D."""
    bloc = re.search(r"/\* <calculs> \*/(.*?)/\* </calculs> \*/", HTML, re.S).group(1)
    code = f'"use strict";{bloc}\nconst D = {json.dumps(d)};\nconsole.log(JSON.stringify({expression}) ?? "null")'
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_nom_de_fichier_comme_le_serveur():
    tous = [a.ticker for a in config.ACTIFS]
    assert js("D.t.map(nomFichier)", t=tous) == [page.nom_fichier(t) for t in tous]


def test_temps_des_bougies():
    g = {"t": [1000, 15, 15, 30], "dt": 1, "cours": [1, 2, 3, 4]}
    assert js("decoderTemps(decoderTemps(D.g))", g=g) == {"t": [1000, 1015, 1030, 1060], "cours": [1, 2, 3, 4]}   # une seule fois
    assert js("decoderTemps(D.g)", g={"t": [1000, 1015], "cours": [1, 2]}) == {"t": [1000, 1015], "cours": [1, 2]}
    assert js("decoderTemps(D.g)", g=None) is None


def test_nombres_rapides_identiques():
    """Les formats préparés d'avance écrivent exactement comme toLocaleString, en bien plus vite ; le « € » reste collé au nombre (espace insécable)."""
    v = [None, 0, 0.5, -0.5, 1.23456, 9.99999, 10, -10, 12.345, 1234.5, -98765.432, 1e7, "1234.5", "abc"]
    assert js("""D.v.map(prix)""", v=v) == js("""D.v.map(x => x == null || isNaN(x) ? "–" : (+x).toLocaleString("fr-FR", {maximumFractionDigits: Math.abs(x) < 10 ? 4 : 2}))""", v=v)
    v = [None, 0, 10, -12, 53.4, -98765.432, 1e7, "1234.5", "abc"]
    assert js("""D.v.map(x => [euros(x), eurosS(x)])""", v=v) == js("""D.v.map(x => x == null || isNaN(x) ? ["–", "–"] : [Math.round(x).toLocaleString("fr-FR") + "\\u00a0€",
        (Math.round(x) === 0 ? "" : x > 0 ? "+" : "−") + Math.abs(Math.round(x)).toLocaleString("fr-FR") + "\\u00a0€"])""", v=v)


def test_centimes_pour_les_petites_sommes():
    """Catch : avec 100 € de capital, une perte de 0,50 € affichée « −1 € » et un gain de 0,91 € affiché « +1 € » (22/12/2026)."""
    v = [0.913, -0.5, 4.288, 9.994, 9.996, 0.996, 5, -6, 0.004, -0.004, 0]
    assert js("D.v.map(x => eurosS(x).replace('\\u00a0', ' '))", v=v) == ["+0,91 €", "−0,50 €", "+4,29 €", "+9,99 €", "+10 €", "+1 €", "+5 €", "−6 €", "0 €", "0 €", "0 €"]
    assert js("D.v.map(x => euros(x).replace('\\u00a0', ' '))", v=[0.5, 1.5, 4.35, 12.35, 100, 0.001]) == ["0,50 €", "1,50 €", "4,35 €", "12 €", "100 €", "0 €"]


BOURSES = ["Europe/Paris", "America/New_York", "Asia/Tokyo", "Europe/Berlin"]


def test_heure_des_bourses():
    """Jour et minutes à l'heure de chaque bourse, y compris autour des changements d'heure."""
    t0 = [datetime(2026, 12, 22, 1, 44, tzinfo=timezone.utc), datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc), datetime(2026, 3, 29, 1, 0, tzinfo=timezone.utc),
          datetime(2026, 10, 25, 0, 59, 59, tzinfo=timezone.utc), datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc), datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc),
          datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc), datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc), datetime(2026, 6, 30, 23, 30, tzinfo=timezone.utc)]
    attendu = [[[(x := t.astimezone(ZoneInfo(z))).isoweekday() % 7, x.hour * 60 + x.minute] for t in t0] for z in BOURSES]
    ms = [int(t.timestamp() * 1000) for t in t0]
    assert js("D.z.map(z => D.t.map(t => { const h = heureLocale(z, t); return [h.jour, h.min]; }))", z=BOURSES, t=ms) == attendu
    assert js("D.t.map(jourParis)", t=ms) == [t.astimezone(ZoneInfo("Europe/Paris")).date().isoformat() for t in t0]


# ---------------------------------------------------------------- la mise tapée : le compte est en euros, les marchés en dollars ou en yens

@pytest.mark.parametrize("prix, stop, euro, levier, unites, perte", [(8000.0, 7920.0, 1.0, 20, .25, 20),             # CAC 40, en euros : 100 € × 20 = 2 000 €, un stop à 1 %
                                                                     (4000.0, 3960.0, 1.25, 20, .625, 20),          # or, en dollars : 2 500 $
                                                                     (160.0, 161.6, 200.0, 30, 3750, 30),           # dollar contre yen : 600 000 yens
                                                                     (27774.39, 27208.31, 1.17, 20, .08425, 40.76)])  # le trade du 28/12 sur le Nasdaq
def test_ce_que_la_mise_peut_perdre_ou_gagner(prix, stop, euro, levier, unites, perte):
    """Catch : l'appli annonce 20 € de perte et Capital.com en retire 16, ou 0,10 sur le yen (erreur trouvée le 22/12/2026)."""
    a = {"prix": prix, "stop": stop, "tp1": 2 * prix - stop, "tp2": 3 * prix - 2 * stop, "euro": euro}
    p = js(f"calculerPlan(D.a, {{mise: 100, levier: {levier}}})", a=a)
    assert p["unites"] == pytest.approx(unites, rel=1e-3) and p["perte"] == pytest.approx(perte, rel=1e-3) and p["gain"] == pytest.approx(2 * perte, rel=1e-3)
    assert p["mise"] == 100 and p["unites"] * prix / euro == pytest.approx(100 * levier)


def test_plan_impossible():
    calcul = "calculerPlan(D.a, {mise: 100, levier: 20})"
    assert js(calcul, a={"prix": 100.0, "stop": 100.0}) is None and js(calcul, a={"prix": 100.0, "stop": None}) is None
    p = js(calcul, a={"prix": 100.0, "stop": 99.0})                                            # anciennes données sans le cours de l'euro, ni objectif
    assert p["perte"] == pytest.approx(20) and p["gain"] is None


def test_quantite_approchee():
    """Catch : « 0,0758 » à recopier au dix-millième (« je suis jamais ce détail-là », 28/12/2026)."""
    assert js("D.v.map(environ)", v=[0.0758, 0.0842, 0.625, 3.14, 12.7, 3750, 0.00123]) == ["0,076", "0,084", "0,63", "3,1", "13", "3\u202f800", "0,0012"]


# ---------------------------------------------------------------- le solde de Capital.com : le seul vrai résultat

def test_montant_tape_comme_on_veut():
    v = ["112,40", "112.4", " 1 250,5 € ", "1\u202f250", "0", "", "abc", "-5", "12,3,4", None, 87]
    assert js("D.v.map(lireEuros)", v=v) == [112.4, 112.4, 1250.5, 1250, 0, None, None, None, None, None, 87]


def test_gain_du_solde_sans_compter_les_depots():
    """Catch : 50 € ajoutés sur le compte affichés comme un gain."""
    l = [{"t": 1, "v": 100, "m": 0}, {"t": 5, "v": 112.4, "m": 0}, {"t": 9, "v": 150, "m": 50}, {"t": 20, "v": 120, "m": -20}]
    assert js("gainSoldes(D.l)", l=l) == pytest.approx(-10)                                    # 100 + 50 − 20 = 130 € mis, 120 € restants
    assert js("gainSoldes(D.l, 5)", l=l) == pytest.approx(-22.4) and js("gainSoldes(D.l, 2, 6)", l=l) == pytest.approx(12.4)
    assert js("[gainSoldes([]), gainSoldes(D.l.slice(0, 1)), gainSoldes(D.l, 20), gainSoldes(D.l, 6, 8)]", l=l) == [None] * 4        # rien de noté à ce moment-là : pas de « 0 € » inventé


def test_un_solde_s_ecrit_au_centime():
    """Catch : un compte à 112,40 € affiché 112 € (« pas assez pointilleux »)."""
    v = [112.4, 100, 1250.55, 0.1 + 0.2, -12.4, 99.999]
    assert js("D.v.map(x => eurosC(x).replace(/\\s/g, ' '))", v=v) == ["112,40 €", "100 €", "1 250,55 €", "0,30 €", "−12,40 €", "100 €"]
    assert js("D.v.map(x => eurosCS(x).replace(/\\s/g, ' '))", v=[12.4, -12.4, 0, 0.001, 30]) == ["+12,40 €", "−12,40 €", "0 €", "0 €", "+30 €"]


def test_un_r_nul_n_est_pas_negatif():
    assert js("[rr(-0.001), rr(0), rr(-1), rrCourt(-0.96), rrCourt(1.5), rrCourt(-0.01)].map(x => x.replace(/\\s/g, ' '))") == ["0,00 R", "0,00 R", "−1,00 R", "−1,0 R", "+1,5 R", "0 R"]


def test_resultat_d_une_position_en_euros():
    vente = {"sens": -1, "entree": 160.0, "qte": 12500}
    assert js("[gainEuros(D.p, 158.4, 200), gainEuros(D.p, 161.6, 200), gainEuros({...D.p, sens: 1}, 161, undefined)]", p=vente) == pytest.approx([100, -100, 12500])


def test_simulateur_leger():
    """2 000 avenirs résumés en 60 étapes au plus (l'écran n'en montre pas davantage), et une courbe qui finit au résultat annoncé."""
    r = js("simuler(D.st, 340, 10000)", st={"p": 0.36, "e": -0.03})
    b = r["bandes"]
    assert r["etapes"][0] == 0 and r["etapes"][-1] == 340 and len(r["etapes"]) <= 61 and all(len(v) == len(r["etapes"]) for v in b.values())
    assert [b[k][0] for k in b] == [10000] * 5 and [b["q05"][-1], b["q50"][-1], b["q95"][-1]] == [r["p05"], r["med"], r["p95"]]
    assert js("simuler(D.st, 4, 10000).etapes", st={"p": 0.36, "e": -0.03}) == [0, 1, 2, 3, 4]


def test_unites_et_ponctuation_jamais_seules():
    """Catch : dans « Passer l'ordre », le grand « 125 » en fin de ligne et son « € » tout seul sur la suivante."""
    assert js("[euros(1250), eurosS(-53), pct(.018), pc(.84), rr(-1), euro2(1.4)].map(x => / /.test(x))") == [False] * 6
    assert js("typo(D.h)", h='<b class="a b">Or : 3 %</b> « Gold » ! 5 € ? a ; b') == '<b class="a b">Or\u00a0: 3\u00a0%</b> «\u00a0Gold\u00a0»\u00a0! 5\u00a0€\u00a0? a\u00a0; b'
    assert js("typo('Ça commence dans 18 h 46, soit 1 h 05 min.')") == "Ça commence dans 18\u00a0h\u00a046, soit 1\u00a0h\u00a005\u00a0min."      # « 18 h » en bout de ligne, « 46 » tout seul dessous


def test_ordre_arrete_sans_date_de_fin():
    """Catch : un vieil ordre arrêté par l'ancienne règle des 48 h, sans date de fin, compté dans le bilan mais absent des semaines et de l'objectif du mois."""
    vieux = {"date": "2026-12-06T11:34+00:00", "resultat": "expire", "r": 0.39}
    autres = [{"date": "2026-12-20T23:13+00:00", "resultat": "en_cours"}, {"date": "2026-12-20T08:32+00:00", "resultat": "annule"}, {"date": "2026-12-04T17:45+00:00"},
              {"date": "2026-12-07T12:42+00:00", "resultat": "perdu", "fin": "2026-12-08T02:30:00"}]
    assert js("avecFin(D.l)", l=[vieux, *autres]) == [{**vieux, "fin": "2026-12-08T11:34:00"}, *autres]


def test_variation_nulle_sans_signe_ni_couleur():
    """Catch : « −0,0 % » en rouge pour un marché qui n'a pas bougé."""
    assert js("[-0.0003, 0, 0.0004, 0.0006, -0.017].map(pct)") == ["0,0\u00a0%", "0,0\u00a0%", "0,0\u00a0%", "+0,1\u00a0%", "−1,7\u00a0%"]
    assert js("[-0.0003, 0, 0.0006, -0.017].map(ton)") == ["", "", "gain", "perte"]


def test_textes_fixes_sans_unite_seule():
    """Catch : « 1 » en fin de ligne et « h » au début de la suivante. Les textes écrits d'avance suivent la même règle que ceux des données (`typo`)."""
    corps = HTML[HTML.index("<body"):]
    corps = corps[:corps.index("<script")]
    assert re.findall(r"\d (?:h|min)\b|\d [%€]| [:;?!»€%](?![\w-])|« ", " ".join(re.findall(r">([^<>]+)<", corps))) == []


def test_aucune_formule_que_les_vieux_safari_refusent():
    """Catch : « (?<!…) » n'existe que depuis iOS 16.4. Avant, une seule de ces formules et toute l'appli reste blanche."""
    assert re.findall(r"\(\?<[=!][^)]*\)", HTML) == []


def test_etiquettes_de_prix_ecartees():
    """Catch : sur un graphique, l'étiquette du prix cachait celle du niveau voisin. Elles s'écartent juste assez, dans l'ordre des prix, sans sortir du cadre."""
    assert js("ecarter([50, 100], 19, 14, 300)") == [50, 100]                 # assez loin : rien ne bouge
    assert js("ecarter([100, 104], 19, 14, 300)") == [92.5, 111.5]            # chacune fait la moitié du chemin
    assert js("ecarter([200, 105, 100], 19, 14, 300)") == [200, 112, 93]      # rendues dans l'ordre reçu, placées dans l'ordre des prix
    assert js("[ecarter([16, 18], 19, 14, 300), ecarter([299, 298], 19, 14, 300)]") == [[14, 33], [300, 281]]     # jamais au-dehors
    assert js("[ecarter([10, 10, 10], 19, 0, 20), ecarter([], 19, 0, 20)]") == [[0, 10, 20], []]                  # trop serré : la place est partagée


def test_bougie_en_cours():
    """Le graphique finit au prix affiché : la bougie qui se forme est ajoutée aux bougies fermées. Catch : un graphique 4 h en retard de plusieurs heures."""
    g = {"t": [0, 240], "o": [10, 11], "h": [12, 13], "l": [9, 10], "cours": [11, 12]}
    q = {"t": [465, 480, 495], "o": [12, 12.1, 12.6], "h": [12.3, 12.9, 12.8], "l": [11.8, 12.0, 12.4], "cours": [12.1, 12.6, 12.5]}
    assert js("avecBougieEnCours(D.g, D.q, 240, 12.2, 512)", g=g, q=q) == {"t": [0, 240, 480], "o": [10, 11, 12.1], "h": [12, 13, 12.9], "l": [9, 10, 12], "cours": [11, 12, 12.2]}
    assert js("avecBougieEnCours(D.g, null, 240, 12.7, 512)", g=g) == {"t": [0, 240, 480], "o": [10, 11, 12], "h": [12, 13, 12.7], "l": [9, 10, 12], "cours": [11, 12, 12.7]}    # sans détail plus fin


def test_bougie_en_cours_deja_dans_le_graphique():
    """Le jour en cours est déjà là : il suit le prix, sans être compté deux fois ; les moyennes gardent leur longueur."""
    j = {"t": [0, 1440], "o": [10, 11], "h": [12, 13], "l": [9, 10.5], "cours": [11, 12], "mm50": [None, 10.5]}
    assert js("avecBougieEnCours(D.j, null, 1440, 13.4, 2000)", j=j) == {**j, "h": [12, 13.4], "cours": [11, 13.4]}
    assert js("avecBougieEnCours(D.j, null, 1440, 12.5, 3000).mm50", j=j) == [None, 10.5, None]
    assert js("[avecBougieEnCours(D.j, null, 1440, null, 3000), avecBougieEnCours({t: [0], cours: [1]}, null, 60, 2, 90)]", j=j) == [j, {"t": [0], "cours": [1]}]       # pas de prix, ou simple ligne : inchangé


def test_raisons_en_francais_simple():
    """Pourquoi il n'y a pas d'ordre, dit sans jargon. Catch : « probabilité d'espérance positive 74% (< 95%) » affiché tel quel."""
    m = ["probabilité d'espérance positive 74% (< 95%)", "gains / pertes = 1.08 (< 1.4)", "seulement 15 trades testés dans ce sens (minimum 20)",
         "perd de l'argent sur ses 16 trades les plus récents (le marché a changé)", "volatilité extrême en ce moment",
         "échelle 15 min : historique court, il faut ≥ 30 trades et ≥ 98% (ici 12 trades, 91%)", "contredit par une échelle plus longue"]
    assert js("D.m.map(m => motif(m).replaceAll('\\u00a0', ' '))", m=m) == [
        "pas assez fiable dans les tests (74 %, il faut 95 %)", "les tests gagnent trop peu (1,08 € gagné pour 1 € perdu, il faut 1,40 €)", "trop peu de tests pour juger (15, il en faut 20)",
        "perdant sur ses 16 derniers tests, le marché a changé", "le marché bouge trop fort en ce moment",
        "sur 15 min, il faut 30 tests et 98 % de fiabilité (ici 12 et 91 %)", "contredit par une échelle plus longue"]


def test_aucune_raison_du_serveur_oubliee(monkeypatch):
    """Les raisons que le serveur écrit vraiment ont toutes leur phrase simple. Catch : une raison reformulée d'un côté et plus reconnue de l'autre."""
    monkeypatch.setattr(robustesse, "choisir_regle", lambda *a: robustesse.REGLE_DEFAUT)
    raisons = []
    for rendements in (np.full(5, -1.0), np.full(40, -1.0)):           # trop peu de tests, puis assez mais perdants
        monkeypatch.setattr(robustesse, "trades_sl_tp", lambda *a, r=rendements: r)
        raisons += robustesse.valider(range(300), None, 1, ["Volatilité extrême"]).motifs
    court = SimpleNamespace(valide=True, nb_trades=12, proba_esperance_pos=.91, motifs=[])
    site.durcir_15m(court)
    raisons += court.motifs
    assert len(set(raisons)) == 6
    assert [r for r, dite in zip(raisons, js("D.m.map(motif)", m=raisons)) if r == dite or re.search(r"[<≥=]|espérance", dite)] == []


def test_les_delais_d_un_rebond_a_l_heure_de_paris():
    """Catch : « avant vendredi 14 h 30 » (heure universelle) ou « demain » dit après minuit, quand c'est déjà le jour même."""
    avant = lambda t, m: js("avantLe(Date.parse(D.t), Date.parse(D.m)).replaceAll('\\u00a0', ' ')", t=t, m=m)
    ouverture = "2026-11-20T14:30Z"                                    # Wall Street ouvre à 15 h 30 à Paris
    assert [avant(ouverture, m) for m in ("2026-11-19T21:08Z", "2026-11-19T23:30Z", "2026-11-20T08:00Z")] == ["demain 15 h 30", "15 h 30", "15 h 30"]
    assert [avant("2026-11-23T14:30Z", m) for m in ("2026-11-20T21:08Z", "2026-11-22T22:59Z", "2026-11-22T23:01Z")] == ["lundi 15 h 30", "demain 15 h 30", "15 h 30"]
    assert avant("2027-03-16T13:30Z", "2027-03-15T20:08Z") == "demain 14 h 30"                       # New York est déjà à l'heure d'été, pas Paris

    tard = lambda t, m: js("auPlusTard(Date.parse(D.t), Date.parse(D.m)).replaceAll('\\u00a0', ' ')", t=t, m=m)
    assert [tard("2026-11-24T21:00Z", m) for m in ("2026-11-19T21:08Z", "2026-11-23T21:08Z", "2026-11-24T08:00Z")] == ["mardi 24 novembre vers 22 h", "demain vers 22 h", "ce soir vers 22 h"]
    assert tard("2026-12-01T21:00Z", "2026-11-26T21:08Z") == "mardi 1er décembre vers 22 h" and tard("2026-12-24T18:00Z", "2026-12-23T21:08Z") == "demain vers 19 h"
