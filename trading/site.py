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

from . import calendrier, capital_api, config, donnees, intermarche, intraday, rapport
from . import indicateurs as ind
from .__main__ import charger_macro
from .moteur import Signal, analyser_actif

MODELE = Path(__file__).with_name("modele_site.html")
STATIQUE = Path(__file__).with_name("site_statique")  # icônes, manifeste et service worker (appli mobile)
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


def echelle_vers_dict(s: Signal, df) -> dict:
    """Résumé compact d'un signal à une échelle de temps donnée (site + alertes)."""
    v = s.validation
    debut = df.index[min(len(df) - 1, 756)]
    vue = df.iloc[-150:]
    fiables = [p for p, w in s.votes.values() if w > 0]
    return {
        "decision": s.decision, "prix": s.prix, "stop": s.stop, "tp1": s.tp1, "tp2": s.tp2, "atr": s.atr,
        "valide": bool(v and v.valide), "validation": v.to_dict() if v else None,
        "jours_testes": max(1, (df.index[-1] - debut).days), "alertes": s.alertes,
        "hausse": sum(p > 0 for p in fiables), "baisse": sum(p < 0 for p in fiables), "fiables": len(fiables),
        "heure": df.index[-1].isoformat(),
        "graphique": {"t": [int(d.timestamp() // 60) for d in vue.index],  # minutes UTC (JSON compact)
                      "cours": [float(f"{x:.6g}") for x in vue["Close"]]},
    }


ORDRE_TF = ["5m", "15m", "1h", "4h", "1d"]


def confirmer_echelles(echelles: dict) -> None:
    """Filtre de précision : un ordre validé n'est gardé que si les échelles plus longues ne le contredisent
    pas et qu'au moins l'une d'elles va dans le même sens (sauf pour l'échelle 1 jour, la plus longue)."""
    for i, tf in enumerate(ORDRE_TF):
        e = echelles.get(tf)
        if not e:
            continue
        e["valide_seul"] = e["valide"]
        sens = {"ACHAT": 1, "VENTE": -1}.get(e["decision"], 0)
        plus_longues = [echelles[t] for t in ORDRE_TF[i + 1:] if t in echelles]
        avis = [{"ACHAT": 1, "VENTE": -1}.get(x["decision"], 0) for x in plus_longues]
        e["contredit"] = any(a == -sens for a in avis) if sens else False
        e["confirme_par"] = [t for t, a in zip([t for t in ORDRE_TF[i + 1:] if t in echelles], avis) if sens and a == sens]
        if e["valide"] and plus_longues and (e["contredit"] or not e["confirme_par"]):
            e["valide"] = False


def etat(e: dict) -> str:
    """Ce qui déclenche une alerte : seuls les ordres validés comptent."""
    return e["decision"] if e.get("valide") else "NEUTRE"


ECHELLES_COURTES = ("5m", "15m", "1h")   # bloquées autour des grandes annonces économiques


def detecter_changements(actifs: list[dict], precedent: dict | None,
                         gelees: tuple = ()) -> tuple[list[dict], dict]:
    """Changements d'ordre validé, par marché et par échelle de temps.

    Renvoie aussi l'état d'alerte de chaque (marché, échelle), mémorisé d'un passage à l'autre.
    Les échelles `gelees` (pendant une annonce économique) gardent leur état : ni nouvel ordre,
    ni fausse alerte « n'est plus valable ».
    """
    precedent = precedent or {}
    avant = precedent.get("etats") or {f"{a['ticker']}|{tf}": etat(e) for a in precedent.get("actifs", [])
                                       for tf, e in a.get("echelles", {}).items()}
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    out, etats = [], {}
    for a in actifs:
        for tf, e in a["echelles"].items():
            cle = f"{a['ticker']}|{tf}"
            ancien = avant.get(cle, "NEUTRE")
            if tf in gelees:
                etats[cle] = ancien
                continue
            etats[cle] = nouveau = etat(e)
            if nouveau != ancien:
                out.append({"date": now, "ticker": a["ticker"], "nom": a["nom"], "tf": tf, "de": ancien,
                            "vers": nouveau, "prix": e["prix"], "stop": e["stop"], "tp1": e["tp1"], "tp2": e["tp2"]})
    return out, etats


def evaluer_journal(journal: list[dict], bougies: dict) -> list[dict]:
    """Bilan réel : pour chaque ordre envoyé, le take profit ou le stop loss a-t-il été touché en premier ?

    `bougies` : marché -> bougies 5 min. Si les deux sont touchés dans la même bougie, on compte une perte
    (hypothèse prudente). Un ordre ni gagné ni perdu après 10 jours est « expiré »."""
    maintenant = dt.datetime.now(dt.timezone.utc)
    for j in journal:
        if j.get("resultat") in ("gagne", "perdu", "expire") or j.get("vers") not in ("ACHAT", "VENTE"):
            continue
        if j.get("stop") is None or j.get("tp2") is None:
            continue
        df = bougies.get(j["ticker"])
        debut = dt.datetime.fromisoformat(j["date"])
        if df is None or df.empty:
            continue
        apres = df[df.index > debut.astimezone(dt.timezone.utc).replace(tzinfo=None)]
        if apres.empty:
            j["resultat"] = "en_cours"
            continue
        sens = 1 if j["vers"] == "ACHAT" else -1
        touche_tp = (apres["High"] >= j["tp2"]) if sens > 0 else (apres["Low"] <= j["tp2"])
        touche_sl = (apres["Low"] <= j["stop"]) if sens > 0 else (apres["High"] >= j["stop"])
        i_tp = touche_tp.values.argmax() if touche_tp.any() else None
        i_sl = touche_sl.values.argmax() if touche_sl.any() else None
        if i_sl is not None and (i_tp is None or i_sl <= i_tp):
            j["resultat"], j["fin"] = "perdu", apres.index[i_sl].isoformat()
        elif i_tp is not None:
            j["resultat"], j["fin"] = "gagne", apres.index[i_tp].isoformat()
        elif (maintenant - debut).days >= 10:
            j["resultat"] = "expire"
        else:
            j["resultat"] = "en_cours"
        j["dernier"] = float(apres["Close"].iloc[-1])
    return journal


def _p(x: float) -> str:
    texte = f"{x:,.4f}" if abs(x) < 10 else f"{x:,.2f}"
    return texte.replace(",", " ").replace(".", ",")  # format français : 1 253,20


NOMS_TF = {"5m": "5 min", "15m": "15 min", "1h": "1 heure", "4h": "4 heures", "1d": "1 jour"}


def message_alerte(changements: list[dict], url_site: str | None) -> str:
    """E-mail d'alerte : l'ordre à saisir sur Capital.com, en clair."""
    lignes = []
    for c in sorted(changements, key=lambda c: c["vers"] == "NEUTRE"):
        nom_cc, levier = config.CAPITAL_COM.get(c["ticker"], (c["nom"], 1))
        tf = NOMS_TF.get(c["tf"], c["tf"])
        if c["vers"] == "NEUTRE":
            lignes.append(f"⚪ *{c['nom']}* ({tf}) : l'ordre {c['de'].lower()} n'est plus valable. "
                          f"Si tu es en position, tu peux clôturer (prix {_p(c['prix'])}).")
        else:
            verbe = "ACHETER" if c["vers"] == "ACHAT" else "VENDRE"
            lignes += [f"{'🟢' if c['vers'] == 'ACHAT' else '🔴'} *{verbe} {c['nom']}* — échelle {tf}",
                       f"   Capital.com : « {nom_cc} » → {verbe.capitalize()} · prix {_p(c['prix'])}",
                       f"   Stop loss {_p(c['stop'])} · Take profit {_p(c['tp2'])} (levier max {levier}:1)"]
        lignes.append("")
    if url_site:
        lignes.append(f"👉 Quantité et marge calculées pour ton capital : {url_site}")
    lignes.append("_Aide à la décision, pas un conseil en investissement. Garde toujours ton stop loss._")
    return "\n".join(lignes)


def appliquer_intraday(d: dict, intra: dict | None) -> dict:
    """Met à jour prix et niveaux avec le dernier prix 15 min, et indique si c'est le moment d'agir."""
    d["intraday"] = intra
    v = d.get("validation") or {}
    d["maintenant"] = bool(v.get("valide") and intra and intra["timing"] == "maintenant")
    if intra and d["decision"] != "NEUTRE" and d.get("atr"):
        sens = 1 if d["decision"] == "ACHAT" else -1
        p, a = intra["prix"], d["atr"]
        k_sl, k_tp = v.get("k_sl", config.MULT_ATR_STOP), v.get("k_tp", config.MULT_ATR_TP2)
        d.update(prix=p, stop=p - sens * k_sl * a, tp1=p + sens * k_sl * a, tp2=p + sens * k_tp * a)
    elif intra:
        d["prix"] = intra["prix"]
    return d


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
    actifs, bougies_5m = [], {}
    cal = calendrier.charger()
    capital = capital_api.CapitalCom.depuis_env()   # prix temps réel Capital.com si les secrets existent
    print("💹 Prix : " + ("Capital.com en temps réel" if capital else "Yahoo (≈10 min de retard)"))

    def avec_capital(ticker, echelle, historique):
        if not capital:
            return historique
        try:
            return capital_api.recaler(historique, capital.bougies(ticker, echelle))
        except Exception as e:
            print(f"  ⚠️ Capital.com {ticker} {echelle} : {e}")
            return historique

    for actif in config.ACTIFS:
        print(f"⏳ {actif.nom}")
        df = avec_capital(actif.ticker, "1d", donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES))
        s = analyser_actif(actif, df, ctx, avec_news=not a.sans_news)
        if s:
            d15 = avec_capital(actif.ticker, "15m", donnees.charger_intraday(actif.ticker, "15m", 60))
            d1h = avec_capital(actif.ticker, "1h", donnees.charger_intraday(actif.ticker, "60m", 730))
            d = appliquer_intraday(signal_vers_dict(s, df), intraday.analyser(d15, d1h, df, s.decision))
            d["capital_com"], d["levier_max"] = config.CAPITAL_COM.get(actif.ticker, (actif.nom, 1))
            d["echelles"] = {"1d": echelle_vers_dict(s, df)}
            bougies_5m[actif.ticker] = d5 = avec_capital(actif.ticker, "5m",
                                                         donnees.charger_intraday(actif.ticker, "5m", 25))
            sources = {"5m": d5, "15m": d15, "1h": d1h,
                       "4h": donnees.en_4h(d1h)}
            for tf, dtf in sources.items():
                st = analyser_actif(actif, dtf, ctx, avec_news=False) if len(dtf) > 1000 else None
                if st:
                    d["echelles"][tf] = echelle_vers_dict(st, dtf)
            confirmer_echelles(d["echelles"])
            actifs.append(d)

    if not actifs:
        raise SystemExit("Aucune donnée de marché : le site n'est pas mis à jour.")

    gelees = ECHELLES_COURTES if cal["blocage"] else ()
    if gelees:
        print(f"📅 Annonce « {cal['blocage']['nom']} » : pas de nouvel ordre court terme")
    changements, etats = detecter_changements(actifs, precedent, gelees)
    journal = evaluer_journal((journal + changements)[-MAX_JOURNAL:], bougies_5m)
    data = {"genere_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "intervalle_min": 5,
            "etats": etats, "calendrier": cal, "source_prix": "capital" if capital else "yahoo",
            "contexte": ctx, "capital_defaut": config.CAPITAL_DEFAUT, "risque": config.RISQUE_PAR_TRADE,
            "actifs": actifs}

    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "signaux.json").write_text(json.dumps(_propre(data), ensure_ascii=False), encoding="utf-8")
    (sortie / "version.json").write_text(json.dumps({"genere_le": data["genere_le"]}), encoding="utf-8")
    (sortie / "journal.json").write_text(json.dumps(_propre(journal), ensure_ascii=False), encoding="utf-8")
    shutil.copy(MODELE, sortie / "index.html")
    for f in STATIQUE.iterdir():
        shutil.copy(f, sortie / f.name)
    (sortie / ".nojekyll").touch()
    print(f"✅ Site généré dans {sortie}/ — {len(changements)} changement(s) de signal")

    a_signaler = [c for c in changements if c["tf"] in config.ECHELLES_ALERTES]
    if a_signaler:
        message = message_alerte(a_signaler, url_site)
        if a.alertes_github:
            print("Alerte GitHub envoyée" if alerter_github(message.replace("*", "**"), url_site) else "Échec alerte GitHub")
        if a.telegram:
            rapport.envoyer_telegram(message)


if __name__ == "__main__":
    main()
