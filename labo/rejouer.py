"""Un passage du générateur, à un instant passé (horloge simulée par faketime), sur des prix gelés.
    faketime '2026-12-18 14:02:00' python rejouer.py <dépôt> <gel.pkl> <mémoire> <dossier du site> [large] [sans_tendance] [sans_peur]"""
import copy
import os
import pickle
import sys

depot, gel, memoire, dossier, *options = sys.argv[1:]
os.environ["TRADING_CACHE"] = memoire
sys.path.insert(0, depot)
import pandas as pd   # noqa: E402
from trading import actualites, calendrier, config, donnees, moteur, rebond, robustesse, site   # noqa: E402

G = pickle.load(open(gel, "rb"))
ICI = pd.Timestamp.now("UTC").tz_localize(None)
VIDE = pd.DataFrame(columns=donnees.COLONNES)


def vu(serie, t, jour=False):
    """Ce qui était connu à cet instant (la bougie en cours comprise, comme dans la vraie vie)."""
    d = G[serie].get(t)
    if d is None:
        return VIDE.copy()
    return d[d.index <= (ICI.normalize() if jour else ICI)].copy()


donnees.charger = lambda t, *a, **k: vu("jour", t, True)
donnees.charger_intraday = lambda t, intervalle="15m", *a, **k: vu(intervalle, t)
donnees.charger_crypto = lambda t, *a, **k: vu("crypto", t)
actualites.recuperer = lambda q, *a, **k: copy.deepcopy(G["actus"].get(q, []))
calendrier.charger = lambda *a, **k: copy.deepcopy(G["calendrier"])
donnees.lu_le = lambda *a, **k: ICI     # les prix gelés sont « lus » à l'instant même
moteur.CACHE_LOURD_MIN = 10 ** 7       # le calcul lourd, fait au premier instant par chaque version, sert pour les suivants
if "large" in options:                 # examen élargi : beaucoup d'ordres, pour éprouver tout leur chemin (donnés, suivis, terminés, mis en pause)
    for module in (robustesse, config, site):
        for nom, v in {"PROBA_MIN": 0.6, "PROFIT_FACTOR_MIN": 1.05, "PROBA_RECENTE_MIN": 0.3, "PROBA_MIN_15M": 0.6, "MIN_TRADES_15M": 20}.items():
            if hasattr(module, nom):
                setattr(module, nom, v)
if "sans_tendance" in options:         # pour vérifier que rien d'autre ne change
    site.suivre_tendance = lambda echelles: None
if "sans_peur" in options:             # la même chose pour les rebonds : toujours confirmés
    rebond.PEUR_MIN = -1.0
site.main(["--sortie", dossier, "--precedent", dossier])
