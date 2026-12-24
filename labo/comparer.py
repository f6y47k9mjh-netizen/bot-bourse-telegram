"""Preuve que les ordres sont inchangés : l'appli en ligne (branche main) et cette version rejouent les mêmes instants, sur les mêmes
vrais prix, chacune avec son propre journal. Tout doit être identique, ordre par ordre, chiffre par chiffre.
    python comparer.py <dépôt en ligne> <dossier> <premier jour> <dernier jour> [large]      (heures : voir HEURES, en UTC)
« large » : examen élargi de la même façon des deux côtés, pour comparer sur beaucoup d'ordres et pas seulement sur les rares qui passent."""
import collections
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gel import geler

ICI, MAIN, T = Path(__file__).resolve().parent, Path(sys.argv[1]), Path(sys.argv[2])
# des clôtures de bougies 15 min, 1 h et 4 h, bourses européennes et américaines ouvertes ou non ; le soir, les deux analyses qui décident des rebonds
# (heure d'hiver de New York) ; le week-end, seules les cryptos bougent
HEURES = {True: ("08:02:00", "14:47:00", "16:02:00", "21:07:00", "21:09:00"), False: ("12:02:00",)}
JOURS = [dt.date.fromisoformat(sys.argv[3]) + dt.timedelta(days=k) for k in range((dt.date.fromisoformat(sys.argv[4]) - dt.date.fromisoformat(sys.argv[3])).days + 1)]
INSTANTS = [f"{j} {h}" for j in JOURS for h in HEURES[j.weekday() < 5]]
IGNORES = {"calcule_le", "genere_le", "relief"}                         # les heures de calcul ; le dessin retiré de l'accueil le 22/12/2026
AFFICHAGE = ("variation_jour", "reperages", "prix_ideal", "timing")       # corrigés le 23/12/2026 (la veille manquait) : montrés à part, aucun ordre n'en dépend
RESUMES = ("global", "valides", "simulations", "simulations_toutes")      # tout le rapport résumé en quelques chiffres : les soirs de rebond, ses tests s'y ajoutent
AJOUTS = set()                                                          # ce que la nouvelle version publie en plus : montré à la fin, ce n'est pas un écart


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


def sans_rebonds(l):
    """Les ordres « rebond » n'existent que dans la nouvelle version : ils ont leur propre essai (rebonds.py)."""
    return {k: x for k, x in l.items() if not k.endswith("|rebond")} if isinstance(l, dict) else [x for x in l if x.get("tf") != "rebond"]


t0 = time.time()
geler(T / "gel.pkl")
print(f"prix gelés en {time.time() - t0:.0f} s")
total, vus, melanges, rebonds, donnes = 0, 0, 0, set(), {}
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
    rebonds |= {(j["ticker"], j["date"]) for j in jb if j["tf"] == "rebond" and j["vers"] == "ACHAT"}
    ra, rb = lire("en_ligne", "rapport.json"), lire("nouvelle", "rapport.json")
    if len(sans_rebonds(rb["lignes"])) < len(rb["lignes"]):             # sans rebond, tout le rapport doit rester identique ; avec, chaque ligne des autres ordres
        ra, rb, melanges = {k: v for k, v in ra.items() if k not in RESUMES}, {k: v for k, v in rb.items() if k not in RESUMES}, melanges + 1
    jb, rb["lignes"] = sans_rebonds(jb), sans_rebonds(rb["lignes"])
    e = ecarts(a["etats"], sans_rebonds(b["etats"]), "états") + ecarts(propre(ja), propre(jb), "journal") + ecarts(propre(ra), propre(rb), "rapport")
    e += ecarts(sorted(x["ticker"] for x in a["actifs"]), sorted(x["ticker"] for x in b["actifs"]), "marchés")
    for x, y in zip(a["actifs"], b["actifs"]):
        nom = "graphes/" + "".join(c if c.isalnum() and c.isascii() or c == "-" else "_" for c in x["ticker"]) + ".json"
        e += ecarts(propre(x), propre(y), x["ticker"]) + ecarts(lire("en_ligne", nom), lire("nouvelle", nom), x["ticker"] + " graphiques")
    vue = [x for x in e if any(m in x.split(" : ")[0] for m in AFFICHAGE)]
    e = [x for x in e if x not in vue]
    total, vus = total + len(e), vus + len(vue)
    donnes.update({(j["ticker"], j["tf"], j["date"]): j.get("resultat") for j in ja if j["vers"] != "NEUTRE"})
    valides = [f"{x['ticker']} {tf} {v['decision']}" for x in b["actifs"] for tf, v in x["echelles"].items() if v["valide"]]
    print(f"{instant} : {time.time() - t0:.0f} s, {len(e)} écart(s), {len(vue)} à l'affichage ; lignes au journal {len(ja)} = {len(jb)} ; affichés : {valides}")
    for x in e[:12]:
        print("     ÉCART", x)
print(f"===== {len(INSTANTS)} instants, {len(donnes)} ordres donnés {dict(collections.Counter(donnes.values()))} : {total} écart(s) ; affichage (variation du jour, repères) : {vus}")
print("===== en plus dans la nouvelle version :", sorted(AJOUTS) or "rien", f"; rebonds, comptés dans les résumés du rapport à {melanges} instants :", sorted(rebonds) or "aucun")
sys.exit(1 if total else 0)
