"""Télécharge une seule fois tout ce que le robot lit : les rejeux travaillent ensuite sur ces mêmes prix, gelés."""
import pickle
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))


def geler(fichier: Path) -> dict:
    if not fichier.exists():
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
        fichier.write_bytes(pickle.dumps(g))
    return pickle.loads(fichier.read_bytes())
