"""Les calculs de la page (bloc <calculs> de modele_site.html), exécutés tels quels par Node."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from trading import config, page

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
    """Les formats préparés d'avance écrivent exactement comme toLocaleString, en bien plus vite."""
    v = [None, 0, 0.5, -0.5, 1.23456, 9.99999, 10, -10, 12.345, 1234.5, -98765.432, 1e7, "1234.5", "abc"]
    assert js("""D.v.map(x => [prix(x), euros(x), eurosS(x)])""", v=v) == js("""D.v.map(x => x == null || isNaN(x) ? ["–", "–", "–"] : [
        (+x).toLocaleString("fr-FR", {maximumFractionDigits: Math.abs(x) < 10 ? 4 : 2}), Math.round(x).toLocaleString("fr-FR") + " €",
        (Math.round(x) === 0 ? "" : x > 0 ? "+" : "−") + Math.abs(Math.round(x)).toLocaleString("fr-FR") + " €"])""", v=v)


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


# ---------------------------------------------------------------- quantités : le compte est en euros, les marchés en dollars ou en yens

@pytest.mark.parametrize("prix, stop, euro, unites", [(8000.0, 7920.0, 1.0, 1.25),           # CAC 40, en euros
                                                      (4000.0, 3960.0, 1.25, 3.125),         # or : 3,125 onces × 40 $ = 125 $ = 100 €
                                                      (160.0, 161.6, 200.0, 12500.0)])       # dollar contre yen : 12 500 $ × 1,60 yen = 20 000 yens = 100 €
def test_la_perte_au_stop_est_exactement_la_mise(prix, stop, euro, unites):
    """Catch : l'appli affiche 100 € de perte et Capital.com en retire 80, ou 0,50 sur le yen (erreur trouvée le 22/12/2026)."""
    a = {"prix": prix, "stop": stop, "tp1": 2 * prix - stop, "tp2": 3 * prix - 2 * stop, "euro": euro}
    p = js("calculerPlan(D.a, {capital: 10000, risque: 0.01, levier: 20})", a=a)
    assert p["unites"] == pytest.approx(unites) and p["perte"] == pytest.approx(100) and p["gainTotal"] == pytest.approx(200)
    assert p["montant"] == pytest.approx(unites * prix / euro) and p["marge"] == pytest.approx(p["montant"] / 20)


def test_la_marge_ne_depasse_jamais_le_capital():
    """Stop tout près du prix : la quantité est limitée par l'argent du compte, et la perte affichée est la vraie."""
    p = js("calculerPlan(D.a, {capital: 10000, risque: 0.01, levier: 1})", a={"prix": 4000.0, "stop": 3999.0, "tp1": None, "tp2": None, "euro": 1.25})
    assert p["marge"] == pytest.approx(10000) and p["unites"] == pytest.approx(3.125) and p["perte"] == pytest.approx(2.5) and p["gainTotal"] is None


def test_plan_impossible():
    calcul = "calculerPlan(D.a, {capital: 10000, risque: 0.01, levier: 20})"
    assert js(calcul, a={"prix": 100.0, "stop": 100.0}) is None and js(calcul, a={"prix": 100.0, "stop": None}) is None
    assert js(calcul, a={"prix": 100.0, "stop": 99.0})["perte"] == pytest.approx(100)          # anciennes données sans le cours de l'euro : comme avant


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
