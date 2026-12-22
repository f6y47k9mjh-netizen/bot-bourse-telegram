"""Un passage du générateur, à un instant passé (horloge simulée par faketime), sur des prix gelés.
    faketime '2026-12-18 14:02:00' python rejouer.py <dépôt> <gel.pkl> <mémoire> <dossier du site>"""
import copy
import os
import pickle
import sys

depot, gel, memoire, dossier = sys.argv[1:]
os.environ["TRADING_CACHE"] = memoire
sys.path.insert(0, depot)
import pandas as pd   # noqa: E402
from trading import actualites, calendrier, donnees, moteur, site   # noqa: E402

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
donnees.charger_lot = lambda tickers, intervalle, *a, **k: {t: x for t in tickers if len(x := vu(f"lot {intervalle}", t, intervalle == "1d"))}
actualites.recuperer = lambda q, *a, **k: copy.deepcopy(G["actus"].get(q, []))
calendrier.charger = lambda *a, **k: copy.deepcopy(G["calendrier"])
moteur.CACHE_LOURD_MIN = 10 ** 7       # le calcul lourd, fait au premier instant par chaque version, sert pour les suivants
site.main(["--sortie", dossier, "--precedent", dossier])
