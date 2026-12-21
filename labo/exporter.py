"""Laboratoire : exporte l'historique réel (prix publics) pour rejouer toute la méthode hors ligne.
Lecture seule : aucun identifiant, aucune publication, aucun ordre."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trading import config, donnees  # noqa: E402

SORTIE = Path("labo_donnees")
SORTIE.mkdir(exist_ok=True)


def nom(t):
    return t.replace("^", "_").replace("=", "_")


def ecrire(df, fichier):
    if df is None or df.empty:
        print("vide :", fichier)
        return
    df[["Open", "High", "Low", "Close"]].to_csv(SORTIE / fichier, float_format="%.7g", compression="gzip")
    print(f"{fichier}: {len(df)} bougies, {df.index[0]} -> {df.index[-1]}")


for a in config.ACTIFS:
    ecrire(donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES), f"{nom(a.ticker)}_1d.csv.gz")
    ecrire(donnees.charger_intraday(a.ticker, "60m", 729), f"{nom(a.ticker)}_1h.csv.gz")
    if a.ticker not in donnees.PRODUITS_COINBASE:
        ecrire(donnees.charger_intraday(a.ticker, "15m", 59), f"{nom(a.ticker)}_15m.csv.gz")
for cle, (t, s) in config.MACRO.items():
    ecrire(donnees.charger(t, s, config.HISTORIQUE_ANNEES), f"macro_{cle}_1d.csv.gz")
with ThreadPoolExecutor(2) as ex:   # Coinbase : ~10 requêtes par seconde au maximum
    for t, df in zip(donnees.PRODUITS_COINBASE, ex.map(lambda t: donnees.charger_crypto(t, 15, 3 * 365), donnees.PRODUITS_COINBASE)):
        ecrire(df, f"{nom(t)}_15m.csv.gz")
