"""Essai à blanc du vrai générateur sur de vrais prix : rien n'est publié, aucun message ne part (pas de secrets ici).
1) un passage normal ; 2) un deuxième, juste après, qui ne doit redonner aucun ordre ; 3) un aperçu « comme en pleine journée » pour l'interface."""
import base64
import io
import json
import shutil
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, "..")
from trading import donnees, fond, moteur, site, tendance   # noqa: E402

DUREES = {}


def chronometrer(module, nom):
    f = getattr(module, nom)

    def mesure(*a, **k):
        t0 = time.time()
        try:
            return f(*a, **k)
        finally:
            DUREES[nom] = DUREES.get(nom, 0) + time.time() - t0
    setattr(module, nom, mesure)


for m, n in ((site, "precharger"), (site, "charger_actions"), (site, "strategie_de_fond"), (tendance, "systeme"), (fond, "preuve"), (moteur, "_calcul_lourd"),
             (moteur, "calculer_positions"), (site, "evaluer_journal"), (donnees, "charger_lot"), (site, "charger_macro")):
    chronometrer(m, n)

URL = "https://f6y47k9mjh-netizen.github.io/bot-bourse-telegram/"
D = Path("/tmp/site")


def passage(titre, sortie, precedent):
    t0 = time.time()
    DUREES.clear()
    print(f"===== {titre}")
    site.main(["--sortie", str(sortie), "--precedent", str(precedent)])
    j = [x for x in json.loads((sortie / "journal.json").read_text()) if x.get("tf") == "fond"]
    print(f"===== {time.time()-t0:.0f} s ; ordres de fond au journal : {[(x['id'], x['prix'], x['stop'], x['risque'], x['rejoint'], x['resultat']) for x in j]}")
    print("durées :", {k: round(v, 1) for k, v in DUREES.items()})
    print("courts :", [(x["ticker"], x.get("tf"), x["vers"], x["date"][:16], x.get("resultat")) for x in json.loads((sortie / "journal.json").read_text()) if x.get("tf") != "fond" and x["vers"] != "NEUTRE"][-8:])
    print("tailles :", {f.name: f.stat().st_size for f in sortie.iterdir() if f.is_file()}, "graphes", sum(f.stat().st_size for f in (sortie / "graphes").iterdir()), len(list((sortie / "graphes").iterdir())))


passage("PASSAGE NORMAL", D, URL)
passage("DEUXIÈME PASSAGE", D, D)
fond.HEURES, fond.FERME_MIN = range(24), 5 * 24 * 60
shutil.copytree(D, "/tmp/apercu")
passage("APERÇU EN PLEINE JOURNÉE", Path("/tmp/apercu"), D)
passage("APERÇU, PASSAGE SUIVANT", Path("/tmp/apercu"), Path("/tmp/apercu"))
b = io.BytesIO()
with tarfile.open(fileobj=b, mode="w:xz") as t:
    for f in ("signaux.json", "journal.json", "preuve.json", "rapport.json", "version.json", "graphes"):
        t.add(f"/tmp/apercu/{f}", f)
x = base64.b64encode(b.getvalue()).decode()
print(len(x), "caractères")
for i in range(0, len(x), 200):
    print("@@" + x[i:i + 200])
