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
