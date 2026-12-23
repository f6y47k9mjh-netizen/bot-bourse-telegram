"""Essai à blanc du vrai générateur sur de vrais prix : rien n'est publié, aucun message ne part (pas de secrets ici).
Un passage normal, puis un deuxième juste après, qui ne doit redonner aucun ordre."""
import base64
import io
import json
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, "..")
from trading import actualites, calendrier, config, moteur, site   # noqa: E402

URL = "https://f6y47k9mjh-netizen.github.io/bot-bourse-telegram/"
D, DUREES = Path("/tmp/site"), {}


def chronometrer(module, nom):
    f = getattr(module, nom)

    def mesure(*a, **k):
        t0 = time.time()
        try:
            return f(*a, **k)
        finally:
            DUREES[nom] = DUREES.get(nom, 0) + time.time() - t0
    setattr(module, nom, mesure)


for m, n in ((site, "precharger"), (moteur, "_calcul_lourd"), (moteur, "calculer_positions"), (site, "evaluer_journal"), (site, "charger_macro")):
    chronometrer(m, n)


def passage(titre, precedent):
    t0 = time.time()
    DUREES.clear()
    print(f"===== {titre}")
    site.main(["--sortie", str(D), "--precedent", str(precedent)])
    j = [x for x in json.loads((D / "journal.json").read_text()) if x["vers"] != "NEUTRE"]
    print(f"===== {time.time() - t0:.0f} s ; {len(j)} ordres au journal, derniers :", [(x["ticker"], x.get("tf"), x["vers"], x["date"][:16], x.get("resultat")) for x in j[-8:]])
    print("durées :", {k: round(v, 1) for k, v in DUREES.items()})
    print("tailles :", {f.name: f.stat().st_size for f in D.iterdir() if f.is_file()}, "graphes", sum(f.stat().st_size for f in (D / "graphes").iterdir()), len(list((D / "graphes").iterdir())))
    return j


j1, j2 = passage("PASSAGE NORMAL", URL), passage("DEUXIÈME PASSAGE", D)
print("===== ordres redonnés au deuxième passage :", [x for x in j2 if (x["ticker"], x.get("tf"), x["date"]) not in {(y["ticker"], y.get("tf"), y["date"]) for y in j1}])
LUS = {"annonces": 0, "actualités": 0}


def compter(module, nom, quoi):
    lire = getattr(module, nom)

    def lecture(*a, **k):
        LUS[quoi] += 1
        return lire(*a, **k)
    setattr(module, nom, lecture)


compter(calendrier.requests, "get", "annonces")
compter(actualites.feedparser, "parse", "actualités")
connues = [(calendrier.charger(), sum(bool(actualites.recuperer(a.requete_news)) for a in config.ACTIFS)) for _ in range(10)]
print("===== dix analyses de suite : annonces connues", sum(c["ok"] for c, _ in connues), "fois sur 10 ; marchés avec actualités", [n for _, n in connues],
      "; lectures des sources", LUS, "; à venir :", [(x["nom"], x["date"]) for x in connues[-1][0]["prochaines"]])
b = io.BytesIO()                       # le résultat, imprimé en texte : sert à travailler la page
with tarfile.open(fileobj=b, mode="w:xz") as t:
    for f in ("signaux.json", "journal.json", "rapport.json", "version.json", "outils.json", "graphes"):
        t.add(D / f, f)
x = base64.b64encode(b.getvalue()).decode()
for i in range(0, len(x), 200):
    print("@@" + x[i:i + 200])
