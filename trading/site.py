"""Génère le site web statique (GitHub Pages) et envoie les alertes Telegram quand un signal change.

    python -m trading.site --sortie site --precedent https://<compte>.github.io/<depot>/ --telegram
"""
import argparse
import datetime as dt
import json
import math
import os
import shutil
from pathlib import Path

import requests

from . import config, donnees, intermarche, rapport
from . import indicateurs as ind
from .__main__ import charger_macro
from .moteur import Signal, analyser_actif

MODELE = Path(__file__).with_name("modele_site.html")
MAX_JOURNAL = 300


def _propre(x):
    """Remplace NaN/inf par None pour produire un JSON valide."""
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else round(x, 6)
    if isinstance(x, dict):
        return {k: _propre(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_propre(v) for v in x]
    return x


def _perf(r):
    return {"cagr": r.rendement_annuel, "sharpe": r.sharpe, "maxdd": r.max_drawdown, "trades": r.nb_trades}


def signal_vers_dict(s: Signal, df) -> dict:
    vue = df.iloc[-260:]
    return {
        "ticker": s.actif.ticker, "nom": s.actif.nom, "categorie": s.actif.categorie,
        "decision": s.decision, "score": s.score, "confiance": s.confiance, "date": f"{s.date:%Y-%m-%d}",
        "prix": s.prix, "stop": s.stop, "tp1": s.tp1, "tp2": s.tp2, "atr": s.atr,
        "technique": s.score_technique, "intermarche": s.score_intermarche, "news": s.score_news,
        "comment": s.actif.comment_trader, "raisons": s.raisons, "alertes": s.alertes,
        "votes": [{"strategie": k, "position": p, "poids": w, **_perf(s.perf_strategies[k])}
                  for k, (p, w) in s.votes.items()],
        "oos": _perf(s.perf_ensemble_oos), "buy_hold": _perf(s.perf_buy_hold_oos),
        "actus": [{"titre": a["titre"], "lien": a["lien"], "note": a["note"]} for a in s.news.get("top", [])],
        "nb_actus": s.news.get("nb", 0), "evenements": s.news.get("evenements", []),
        "graphique": {
            "dates": [f"{d:%Y-%m-%d}" for d in vue.index],
            "cours": vue["Close"].tolist(),
            "mm50": ind.sma(df["Close"], 50).loc[vue.index].tolist(),
            "mm200": ind.sma(df["Close"], 200).loc[vue.index].tolist(),
        },
    }


def charger_precedent(url: str | None) -> tuple[dict | None, list]:
    """Récupère l'état publié lors du dernier passage (sert de mémoire, sans base de données)."""
    if not url:
        return None, []
    base = url.rstrip("/") + "/"
    try:
        prec = requests.get(base + "signaux.json", timeout=20)
        jour = requests.get(base + "journal.json", timeout=20)
        return (prec.json() if prec.ok else None), (jour.json() if jour.ok else [])
    except Exception as e:
        print(f"Pas d'état précédent ({e})")
        return None, []


def detecter_changements(actuels: list[dict], precedent: dict | None) -> list[dict]:
    avant = {a["ticker"]: a["decision"] for a in (precedent or {}).get("actifs", [])}
    changements = []
    for a in actuels:
        ancien = avant.get(a["ticker"], "NEUTRE")  # 1er passage : chaque signal actif est une alerte
        if a["decision"] != ancien:
            changements.append({"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                                "ticker": a["ticker"], "nom": a["nom"], "de": ancien, "vers": a["decision"],
                                "prix": a["prix"], "stop": a["stop"], "tp1": a["tp1"], "tp2": a["tp2"]})
    return changements


def message_alerte(changements: list[dict], signaux: dict[str, Signal], url_site: str | None) -> str:
    lignes = ["🚨 *ALERTE SIGNAUX*", ""]
    for c in changements:
        if c["vers"] == "NEUTRE":
            lignes.append(f"⚪ *{c['nom']}* : fin du signal {c['de']} → *sortir / alléger* (prix {c['prix']:,.2f})\n")
        else:
            lignes.append(rapport.fiche(signaux[c["ticker"]], detail=False) + "\n")
    if url_site:
        lignes.append(f"🌐 Détails et graphiques : {url_site}")
    lignes.append("_Aide à la décision, pas un conseil en investissement._")
    return "\n".join(lignes)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--sortie", default="site")
    p.add_argument("--precedent", help="URL du site publié (pour détecter les changements de signal)")
    p.add_argument("--telegram", action="store_true")
    p.add_argument("--sans-news", action="store_true")
    a = p.parse_args(argv)

    url_site = a.precedent or os.environ.get("URL_SITE")
    precedent, journal = charger_precedent(url_site)

    macro = charger_macro()
    ctx = intermarche.contexte(macro)
    actifs, signaux = [], {}
    for actif in config.ACTIFS:
        print(f"⏳ {actif.nom}")
        df = donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES)
        s = analyser_actif(actif, df, ctx, avec_news=not a.sans_news)
        if s:
            signaux[actif.ticker] = s
            actifs.append(signal_vers_dict(s, df))

    if not actifs:
        raise SystemExit("Aucune donnée de marché : le site n'est pas mis à jour.")

    changements = detecter_changements(actifs, precedent)
    journal = (journal + changements)[-MAX_JOURNAL:]
    data = {"genere_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "contexte": ctx, "capital_defaut": config.CAPITAL_DEFAUT, "risque": config.RISQUE_PAR_TRADE,
            "actifs": actifs}

    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "signaux.json").write_text(json.dumps(_propre(data), ensure_ascii=False), encoding="utf-8")
    (sortie / "journal.json").write_text(json.dumps(_propre(journal), ensure_ascii=False), encoding="utf-8")
    shutil.copy(MODELE, sortie / "index.html")
    (sortie / ".nojekyll").touch()
    print(f"✅ Site généré dans {sortie}/ — {len(changements)} changement(s) de signal")

    if a.telegram and changements:
        rapport.envoyer_telegram(message_alerte(changements, signaux, url_site))


if __name__ == "__main__":
    main()
