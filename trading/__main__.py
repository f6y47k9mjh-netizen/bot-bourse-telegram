"""Ligne de commande.

    python -m trading                 # analyse tous les actifs et affiche les signaux
    python -m trading --actif or      # un seul actif (recherche dans le nom)
    python -m trading --backtest      # tableau de performance de chaque stratégie
    python -m trading --telegram      # envoie aussi la synthèse sur Telegram
"""
import argparse
import os
import re

from . import config, donnees, intermarche, rapport
from .moteur import analyser_actif


def _sans_markdown(t: str) -> str:
    return re.sub(r"[*_]", "", t)


def charger_macro() -> dict:
    return {k: donnees.charger(t, s, config.HISTORIQUE_ANNEES) for k, (t, s) in config.MACRO.items()}


def main(argv=None):
    p = argparse.ArgumentParser(description="Signaux de trading : or, matières premières, indices, forex, crypto")
    p.add_argument("--actif", help="filtre sur le nom (ex. or, bitcoin, cac)")
    p.add_argument("--capital", type=float, default=float(os.environ.get("CAPITAL", config.CAPITAL_DEFAUT)))
    p.add_argument("--sans-news", action="store_true", help="ne pas interroger Google News")
    p.add_argument("--backtest", action="store_true", help="afficher la performance historique par stratégie")
    p.add_argument("--telegram", action="store_true", help="envoyer la synthèse sur Telegram")
    a = p.parse_args(argv)

    actifs = [x for x in config.ACTIFS if not a.actif or a.actif.lower() in x.nom.lower()]
    print("⏳ Chargement du contexte macro (dollar, taux, VIX)…")
    ctx = intermarche.contexte(charger_macro())
    signaux = []
    for actif in actifs:
        print(f"⏳ {actif.nom}…")
        df = donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES)
        s = analyser_actif(actif, df, ctx, avec_news=not a.sans_news, capital=a.capital)
        if s is None:
            print(f"  ⚠️ données insuffisantes pour {actif.nom}")
            continue
        signaux.append(s)
        if a.backtest:
            print(f"\n=== {actif.nom} — backtest {len(df) / 252:.0f} ans ===")
            for nom, r in sorted(s.perf_strategies.items(), key=lambda kv: -kv[1].sharpe):
                print(f"  {nom:<26} {r.resume()}")
            print(f"  {'ENSEMBLE (12 mois hors échantillon)':<26} {s.perf_ensemble_oos.resume()}")
            print(f"  {'Achat-conservation (12 mois)':<26} {s.perf_buy_hold_oos.resume()}\n")

    texte = rapport.synthese(signaux)
    print("\n" + _sans_markdown(texte))
    if a.telegram:
        rapport.envoyer_telegram(texte)


if __name__ == "__main__":
    main()
