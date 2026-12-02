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

from . import config, donnees, intermarche, intraday, rapport
from . import indicateurs as ind
from .__main__ import charger_macro
from .moteur import Signal, analyser_actif

MODELE = Path(__file__).with_name("modele_site.html")
STATIQUE = Path(__file__).with_name("site_statique")  # icônes, manifeste et service worker (appli mobile)
MAX_JOURNAL = 300
DELAI_RAPPEL_H = 6  # pas deux e-mails « maintenant » pour le même marché en moins de 6 h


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
        "validation": s.validation.to_dict() if s.validation else None,
        "nb_actus": s.news.get("nb", 0), "evenements": s.news.get("evenements", []),
        "graphique": {
            "dates": [f"{d:%Y-%m-%d}" for d in vue.index],
            "cours": vue["Close"].tolist(),
            "mm50": ind.sma(df["Close"], 50).loc[vue.index].tolist(),
            "mm200": ind.sma(df["Close"], 200).loc[vue.index].tolist(),
        },
    }


def charger_precedent(source: str | None) -> tuple[dict | None, list]:
    """Récupère l'état publié lors du dernier passage (dossier local ou URL du site) : c'est la mémoire du site."""
    if not source:
        return None, []
    dossier = Path(source)
    if dossier.is_dir():
        lire = lambda n: json.loads((dossier / n).read_text(encoding="utf-8")) if (dossier / n).exists() else None
        return lire("signaux.json"), lire("journal.json") or []
    base = source.rstrip("/") + "/"
    try:
        prec = requests.get(base + "signaux.json", timeout=20)
        jour = requests.get(base + "journal.json", timeout=20)
        return (prec.json() if prec.ok else None), (jour.json() if jour.ok else [])
    except Exception as e:
        print(f"Pas d'état précédent ({e})")
        return None, []


def alerter_github(texte: str, url_site: str | None) -> bool:
    """Publie l'alerte en commentaire d'un ticket GitHub : GitHub l'envoie par e-mail et sur l'appli mobile."""
    token, depot = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not depot:
        print("Alertes GitHub non configurées (GITHUB_TOKEN / GITHUB_REPOSITORY).")
        return False
    api, h = f"https://api.github.com/repos/{depot}", {"Authorization": f"Bearer {token}",
                                                       "Accept": "application/vnd.github+json"}
    titre = "🚨 Alertes de trading"
    tickets = requests.get(f"{api}/issues", headers=h, params={"state": "open", "per_page": 100}, timeout=20).json()
    numero = next((t["number"] for t in tickets if isinstance(t, dict) and t.get("title") == titre), None)
    if numero is None:
        corps = ("Chaque nouveau signal de trading est publié ici en commentaire : GitHub vous l'envoie par e-mail "
                 "et sur l'application GitHub.\n\n" + (f"🌐 Site : {url_site}" if url_site else ""))
        numero = requests.post(f"{api}/issues", headers=h, json={"title": titre, "body": corps}, timeout=20).json()["number"]
    proprietaire = os.environ.get("GITHUB_REPOSITORY_OWNER")
    texte = (f"@{proprietaire}\n\n" if proprietaire else "") + texte
    r = requests.post(f"{api}/issues/{numero}/comments", headers=h, json={"body": texte}, timeout=20)
    return r.ok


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


def _p(x: float) -> str:
    texte = f"{x:,.4f}" if abs(x) < 10 else f"{x:,.2f}"
    return texte.replace(",", " ").replace(".", ",")  # format français : 1 253,20


def message_alerte(changements: list[dict], signaux: dict[str, Signal], url_site: str | None,
                   maintenant: list[dict] | None = None) -> str:
    """E-mail d'alerte en français simple : quoi faire, à quel prix, combien on risque."""
    def valide(c):
        s = signaux.get(c["ticker"])
        return bool(s and s.validation and s.validation.valide)

    tries = sorted(changements, key=lambda c: not valide(c))
    lignes = []
    for a in maintenant or []:
        verbe = "ACHÈTE" if a["decision"] == "ACHAT" else "VENDS (si tu en as)"
        lignes += [f"⚡ *C'EST LE MOMENT : {verbe} — {a['nom']}*",
                   f"   Prix : {_p(a['prix'])} · Sécurité : {_p(a['stop'])} · Objectif : {_p(a['tp2'])}", ""]
    if tries:
        lignes += ["✅ *Nouveau conseil sûr*" if any(map(valide, tries)) else "🔔 *Du changement sur tes marchés*", ""]
    for c in tries:
        s, nom = signaux.get(c["ticker"]), c["nom"]
        if c["vers"] == "NEUTRE":
            lignes.append(f"⚪ *{nom}* : le signal « {c['de'].lower()} » est terminé. Si tu avais suivi ce conseil, "
                          f"tu peux encaisser maintenant (prix {_p(c['prix'])}).")
        elif valide(c):
            if c["vers"] == "ACHAT":
                lignes += [f"🟢 *Achète : {nom}* (prix actuel {_p(c['prix'])})",
                           f"   1. Achète pour environ {s.montant:,.0f} €".replace(",", " "),
                           f"   2. Sécurité : si le prix tombe à {_p(c['stop'])}, vends tout",
                           f"   3. Vends la moitié à {_p(c['tp1'])}, le reste à {_p(c['tp2'])}"]
            else:
                lignes.append(f"🔴 *Vends : {nom}* si tu en as (prix actuel {_p(c['prix'])}). Sinon, ne fais rien.")
        else:
            sens = "pourrait monter" if c["vers"] == "ACHAT" else "pourrait baisser"
            lignes.append(f"🟡 *{nom}* {sens}, mais ce n'est pas assez sûr : attends.")
        lignes.append("")
    if url_site:
        lignes.append(f"👉 Tout le détail sur l'appli : {url_site}")
    lignes.append("_Aide à la décision, pas un conseil en investissement. Garde toujours ta sécurité (stop)._")
    return "\n".join(lignes)


def appliquer_intraday(d: dict, intra: dict | None) -> dict:
    """Met à jour prix et niveaux avec le dernier prix 15 min, et indique si c'est le moment d'agir."""
    d["intraday"] = intra
    v = d.get("validation") or {}
    d["maintenant"] = bool(v.get("valide") and intra and intra["timing"] == "maintenant")
    if intra and d["decision"] != "NEUTRE" and d.get("atr"):
        sens = 1 if d["decision"] == "ACHAT" else -1
        p, a = intra["prix"], d["atr"]
        d.update(prix=p, stop=p - sens * config.MULT_ATR_STOP * a, tp1=p + sens * config.MULT_ATR_TP1 * a,
                 tp2=p + sens * config.MULT_ATR_TP2 * a)
    elif intra:
        d["prix"] = intra["prix"]
    return d


def nouveaux_maintenant(actifs: list[dict], precedent: dict | None) -> tuple[list[dict], dict]:
    """Marchés qui viennent de passer en « agir maintenant » (avec un délai anti-spam par marché)."""
    rappels = dict((precedent or {}).get("rappels", {}))
    avant = {a["ticker"] for a in (precedent or {}).get("actifs", []) if a.get("maintenant")}
    now = dt.datetime.now(dt.timezone.utc)
    nouveaux = []
    for a in actifs:
        if not a.get("maintenant") or a["ticker"] in avant:
            continue
        dernier = rappels.get(a["ticker"])
        if dernier and now - dt.datetime.fromisoformat(dernier) < dt.timedelta(hours=DELAI_RAPPEL_H):
            continue
        rappels[a["ticker"]] = now.isoformat(timespec="minutes")
        nouveaux.append(a)
    return nouveaux, rappels


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--sortie", default="site")
    p.add_argument("--precedent", help="dossier ou URL de la dernière version publiée (détection des changements)")
    p.add_argument("--url-site", help="adresse publique du site, citée dans les alertes")
    p.add_argument("--alertes-github", action="store_true", help="alertes par e-mail via un ticket GitHub")
    p.add_argument("--telegram", action="store_true")
    p.add_argument("--sans-news", action="store_true")
    a = p.parse_args(argv)

    url_site = a.url_site or os.environ.get("URL_SITE")
    precedent, journal = charger_precedent(a.precedent)

    macro = charger_macro()
    ctx = intermarche.contexte(macro)
    actifs, signaux = [], {}
    for actif in config.ACTIFS:
        print(f"⏳ {actif.nom}")
        df = donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES)
        s = analyser_actif(actif, df, ctx, avec_news=not a.sans_news)
        if s:
            signaux[actif.ticker] = s
            intra = intraday.analyser(donnees.charger_intraday(actif.ticker, "15m", 30),
                                      donnees.charger_intraday(actif.ticker, "60m", 60), df, s.decision)
            actifs.append(appliquer_intraday(signal_vers_dict(s, df), intra))

    if not actifs:
        raise SystemExit("Aucune donnée de marché : le site n'est pas mis à jour.")

    changements = detecter_changements(actifs, precedent)
    journal = (journal + changements)[-MAX_JOURNAL:]
    maintenant, rappels = nouveaux_maintenant(actifs, precedent)
    data = {"genere_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "intervalle_min": 15, "rappels": rappels,
            "contexte": ctx, "capital_defaut": config.CAPITAL_DEFAUT, "risque": config.RISQUE_PAR_TRADE,
            "actifs": actifs}

    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "signaux.json").write_text(json.dumps(_propre(data), ensure_ascii=False), encoding="utf-8")
    (sortie / "journal.json").write_text(json.dumps(_propre(journal), ensure_ascii=False), encoding="utf-8")
    shutil.copy(MODELE, sortie / "index.html")
    for f in STATIQUE.iterdir():
        shutil.copy(f, sortie / f.name)
    (sortie / ".nojekyll").touch()
    print(f"✅ Site généré dans {sortie}/ — {len(changements)} changement(s) de signal")

    if changements or maintenant:
        message = message_alerte(changements, signaux, url_site, maintenant)
        if a.alertes_github:
            print("Alerte GitHub envoyée" if alerter_github(message.replace("*", "**"), url_site) else "Échec alerte GitHub")
        if a.telegram:
            rapport.envoyer_telegram(message)


if __name__ == "__main__":
    main()
