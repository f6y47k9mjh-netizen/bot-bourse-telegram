"""Preuve que les ordres sont inchangés : l'appli en ligne (branche main) et cette version rejouent les mêmes instants, sur les mêmes
vrais prix, chacune avec son propre journal. Tout doit être identique, ordre par ordre, chiffre par chiffre.
    python comparer.py <dépôt en ligne> <dossier> <premier jour> <dernier jour> [large]      (heures : voir HEURES, en UTC)
« large » : examen élargi de la même façon des deux côtés, pour comparer sur beaucoup d'ordres et pas seulement sur les rares qui passent."""
import base64
import collections
import datetime as dt
import io
import json
import os
import pickle
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ICI, MAIN, T = Path(__file__).resolve().parent, Path(sys.argv[1]), Path(sys.argv[2])
# des clôtures de bougies 15 min, 1 h et 4 h, bourses européennes et américaines ouvertes ou non ; le week-end, seules les cryptos bougent
HEURES = {True: ("08:02:00", "14:47:00", "16:02:00"), False: ("12:02:00",)}
JOURS = [dt.date.fromisoformat(sys.argv[3]) + dt.timedelta(days=k) for k in range((dt.date.fromisoformat(sys.argv[4]) - dt.date.fromisoformat(sys.argv[3])).days + 1)]
INSTANTS = [f"{j} {h}" for j in JOURS for h in HEURES[j.weekday() < 5]]
IGNORES = {"calcule_le", "genere_le", "relief"}                         # les heures de calcul ; le dessin retiré de l'accueil le 22/12/2026
AJOUTS = set()                                                          # ce que la nouvelle version publie en plus : montré à la fin, ce n'est pas un écart


def geler():
    """Télécharge tout une seule fois."""
    sys.path.insert(0, str(ICI.parent))
    from trading import actualites, calendrier, config, donnees
    g = {"jour": {}, "15m": {}, "60m": {}, "crypto": {}, "actus": {}, "calendrier": calendrier.charger()}
    for a in config.ACTIFS:
        g["jour"][a.ticker] = donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES)
        g["15m"][a.ticker] = donnees.charger_intraday(a.ticker, "15m", 60)
        g["60m"][a.ticker] = donnees.charger_intraday(a.ticker, "60m", 730)
        if a.ticker in donnees.PRODUITS_COINBASE:
            g["crypto"][a.ticker] = donnees.charger_crypto(a.ticker, 15, 3 * 365)
        g["actus"][a.requete_news] = actualites.recuperer(a.requete_news)
    for t, s in config.MACRO.values():
        g["jour"][t] = donnees.charger(t, s, config.HISTORIQUE_ANNEES)
    pickle.dump(g, open(T / "gel.pkl", "wb"))


def propre(x):
    if isinstance(x, dict):
        return {k: propre(v) for k, v in x.items() if k not in IGNORES}
    return [propre(v) for v in x] if isinstance(x, list) else x


def ecarts(a, b, ou=""):
    """Tous les endroits où deux résultats diffèrent."""
    if isinstance(a, dict) and isinstance(b, dict):
        if not ou.startswith(("états", "journal")):                     # une ligne en plus au journal, elle, est toujours un écart
            AJOUTS.update(k for k in b if k not in a)
            b = {k: v for k, v in b.items() if k in a}
        return [e for k in {**a, **b} for e in (ecarts(a[k], b[k], f"{ou}.{k}") if k in a and k in b else [f"{ou}.{k} : absent d'un côté"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [e for i, (x, y) in enumerate(zip(a, b)) for e in ecarts(x, y, f"{ou}[{i}]")]
    return [] if a == b else [f"{ou} : {str(a)[:80]} / {str(b)[:80]}"]


def lire(d, n):
    return json.loads((T / d / n).read_text())


if not (T / "gel.pkl").exists():
    t0 = time.time()
    geler()
    print(f"prix gelés en {time.time() - t0:.0f} s")
total, donnes = 0, {}
for d in ("en_ligne", "nouvelle"):
    shutil.rmtree(T / d, ignore_errors=True)
for instant in INSTANTS:
    t0 = time.time()
    p = [subprocess.Popen(["faketime", instant, sys.executable, str(ICI / "rejouer.py"), str(depot), str(T / "gel.pkl"), str(T / f"memoire_{d}"), str(T / d), *sys.argv[5:]],
                          stdout=open(T / f"{d}.log", "w"), stderr=subprocess.STDOUT, env={**os.environ, "TZ": "UTC"})
         for d, depot in (("en_ligne", MAIN), ("nouvelle", ICI.parent))]
    codes = [x.wait() for x in p]
    if any(codes):
        print("ÉCHEC", codes, *[(T / f"{d}.log").read_text()[-1500:] for d in ("en_ligne", "nouvelle")])
        sys.exit(1)
    a, b = lire("en_ligne", "signaux.json"), lire("nouvelle", "signaux.json")
    ja, jb = lire("en_ligne", "journal.json"), lire("nouvelle", "journal.json")
    e = ecarts(a["etats"], b["etats"], "états") + ecarts(propre(ja), propre(jb), "journal") + ecarts(propre(lire("en_ligne", "rapport.json")), propre(lire("nouvelle", "rapport.json")), "rapport")
    e += ecarts(sorted(x["ticker"] for x in a["actifs"]), sorted(x["ticker"] for x in b["actifs"]), "marchés")
    for x, y in zip(a["actifs"], b["actifs"]):
        nom = "graphes/" + "".join(c if c.isalnum() and c.isascii() or c == "-" else "_" for c in x["ticker"]) + ".json"
        e += ecarts(propre(x), propre(y), x["ticker"]) + ecarts(lire("en_ligne", nom), lire("nouvelle", nom), x["ticker"] + " graphiques")
    total += len(e)
    donnes.update({(j["ticker"], j["tf"], j["date"]): j.get("resultat") for j in ja if j["vers"] != "NEUTRE"})
    valides = [f"{x['ticker']} {tf} {v['decision']}" for x in b["actifs"] for tf, v in x["echelles"].items() if v["valide"]]
    print(f"{instant} : {time.time() - t0:.0f} s, {len(e)} écart(s) ; lignes au journal {len(ja)} = {len(jb)} ; affichés : {valides}")
    for x in e[:12]:
        print("     ÉCART", x)
print(f"===== {len(INSTANTS)} instants, {len(donnes)} ordres donnés {dict(collections.Counter(donnes.values()))} : {total} écart(s)")
print("===== en plus dans la nouvelle version :", sorted(AJOUTS) or "rien")
# état final de la nouvelle version, sur de vrais prix : sert à travailler la page
b = io.BytesIO()
with tarfile.open(fileobj=b, mode="w:xz") as t:
    for f in ("signaux.json", "journal.json", "rapport.json", "version.json", "outils.json", "graphes"):
        t.add(T / "nouvelle" / f, f)
x = base64.b64encode(b.getvalue()).decode()
for i in range(0, len(x), 200):
    print("@@" + x[i:i + 200])
sys.exit(1 if total else 0)
