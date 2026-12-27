"""Génère le site web statique (GitHub Pages) et envoie les alertes Telegram quand un signal change.

    python -m trading.site --sortie site --precedent https://<compte>.github.io/<depot>/ --telegram
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from . import actualites, alertes, calendrier, push, capital_api, config, donnees, intermarche, intraday, outils, page, rapport, rebond
from . import indicateurs as ind
from .__main__ import charger_macro
from .moteur import Signal, analyser_actif
from .robustesse import PROBA_RECENTE_MIN

MODELE = Path(__file__).with_name("modele_site.html")
STATIQUE = Path(__file__).with_name("site_statique")  # icônes, manifeste et service worker (appli mobile)
MAX_JOURNAL = 300


def _propre(x):
    """Remplace NaN/inf par None pour produire un JSON valide (et les types numpy par des types Python)."""
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else round(x, 6)
    if isinstance(x, dict):
        return {k: _propre(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_propre(v) for v in x]
    return x


def _json(x) -> str:
    return json.dumps(_propre(x), ensure_ascii=False, separators=(",", ":"))


def _perf(r):
    return {"cagr": r.rendement_annuel, "sharpe": r.sharpe, "maxdd": r.max_drawdown, "trades": r.nb_trades}


def _n(x) -> float | None:
    """Nombre compact pour la page (6 chiffres significatifs) ; NaN -> None."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else float(f"{x:.6g}")


def bougies_page(vue, **series) -> dict:
    """Bougies pour les graphiques de la page, compactes : ouverture / haut / bas / clôture à 6 chiffres, et temps
    en minutes UTC codés en écarts (« dt » : la page additionne : t[i] = t[0] + écarts)."""
    t = [int(d.timestamp() // 60) for d in vue.index]
    out = {"t": t[:1] + [b - a for a, b in zip(t, t[1:])], "dt": 1,
           "o": [_n(x) for x in vue["Open"]], "h": [_n(x) for x in vue["High"]], "l": [_n(x) for x in vue["Low"]],
           "cours": [_n(x) for x in vue["Close"]]}
    out.update({k: [_n(x) for x in v] for k, v in series.items()})
    return out


def signal_vers_dict(s: Signal, df) -> dict:
    vue = df.iloc[-180:]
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
        "graphique": bougies_page(vue, mm50=ind.sma(df["Close"], 50).loc[vue.index],
                                  mm200=ind.sma(df["Close"], 200).loc[vue.index]),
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


def sans_risque(calcul, *a):
    """Un calcul qui ne sert qu'à l'affichage : en panne, il ne doit jamais empêcher un ordre de partir."""
    try:
        return calcul(*a)
    except Exception as e:
        print(f"  ⚠️ {getattr(calcul, '__name__', 'calcul')} : {e!r}")
        return None


MOYENNE_LONGUE = 200   # bougies


def echelle_vers_dict(s: Signal, df) -> dict:
    """Résumé compact d'un signal à une échelle de temps donnée (site + alertes)."""
    v = s.validation
    debut = df.index[min(len(df) - 1, 756)]
    vue = df.iloc[-120:]
    fiables = [p for p, w in s.votes.values() if w > 0]
    moyenne = float(df["Close"].iloc[-MOYENNE_LONGUE:].mean())
    return {
        "decision": s.decision, "score": round(float(s.score), 3),   # score : la page montre à quel point un marché est proche d'un signal
        "prix": s.prix, "stop": s.stop, "tp1": s.tp1, "tp2": s.tp2, "atr": s.atr,
        "valide": bool(v and v.valide), "validation": v.to_dict() if v else None,
        # mise : 1 % si très sûr (≥ 97 %), 0,5 % si sûr (95-97 %)
        # mise pleine seulement si très sûr ET réussi à l'examen à l'aveugle (derniers trades jamais utilisés pour
        # régler la méthode) : 18 réglages essayés, la fiabilité globale est flatteuse ; sinon demi-mise
        "risque": config.RISQUE_PAR_TRADE if (v and v.proba_esperance_pos >= config.PROBA_TRES_SUR
                                              and getattr(v, "proba_recente", 1.0) >= PROBA_RECENTE_MIN
                                              and len(df) and (df.index[-1] - df.index[0]).days > 120)
                  else config.RISQUE_REDUIT,   # 15 min (historique court) : toujours mise réduite
        "be": bool(v and v.regle and len(v.regle) > 3 and v.regle[3]),
        # sortie anticipée retenue par les tests (voir robustesse.SORTIES) et position technique du moment
        "sortie": (v.regle[4] if v and v.regle and len(v.regle) > 4 else None),
        "sorties": {"ACHAT": getattr(s, "sorties", {}).get(1), "VENTE": getattr(s, "sorties", {}).get(-1)},
        "pos_tech": _position(getattr(s, "score_technique", None)),
        "mm200": _n(moyenne), "tendance": (s.prix > moyenne) - (s.prix < moyenne),   # tendance longue de cette échelle, voir suivre_tendance
        "jours_testes": max(1, (df.index[-1] - debut).days), "alertes": s.alertes,
        "hausse": sum(p > 0 for p in fiables), "baisse": sum(p < 0 for p in fiables), "fiables": len(fiables),
        "heure": df.index[-1].isoformat(),
        "graphique": bougies_page(vue),   # 150 bougies, minutes UTC (JSON compact)
    }


def _position(tech) -> int | None:
    """Position des méthodes d'analyse seules (+1 hausse, -1 baisse, 0 neutre), comme dans les tests."""
    if tech is None:
        return None
    return 1 if tech > config.SEUIL_ACHAT else -1 if tech < -config.SEUIL_ACHAT else 0


ORDRE_TF = ["15m", "1h", "4h", "1d"]


def confirmer_echelles(echelles: dict) -> None:
    """Ce que disent les échelles plus longues : dans le même sens (« confirmé par… ») ou dans le sens opposé (« contredit »). Montré, jamais
    refusé : depuis le 27/12/2026, une échelle plus longue qui dit le contraire n'arrête plus un ordre (plus d'ordres, même gain moyen dans les
    tests). La tendance longue, elle, reste obligatoire (voir suivre_tendance)."""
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


PROBA_MAINTIEN, PF_MAINTIEN = 0.90, 1.2      # un ordre affiché reste tant qu'il ne tombe pas sous ces seuils
PROBA_PRESQUE, TRADES_PRESQUE = 0.85, 8     # « presque validés » : à surveiller, pas à trader


def stabiliser(actifs: list[dict], precedent: dict | None) -> None:
    """Évite les ordres qui « clignotent » d'une analyse à l'autre.

    - un nouvel ordre n'est affiché qu'après avoir été validé 2 analyses de suite ;
    - un ordre affiché le reste tant que le signal garde le même sens et que sa fiabilité ne se dégrade
      pas nettement (probabilité ≥ 90 %, gains/pertes ≥ 1,2) ;
    - les signaux qui ratent l'examen de peu sont marqués « presque »."""
    avant = {(a["ticker"], tf): e for a in (precedent or {}).get("actifs", [])
             for tf, e in a.get("echelles", {}).items()}
    for a in actifs:
        for tf, e in a["echelles"].items():
            p = avant.get((a["ticker"], tf), {})
            meme_sens = p.get("decision") == e["decision"] and e["decision"] != "NEUTRE"
            brut = e["valide"]
            e["serie"] = (p.get("serie", 0) + 1) if (brut and meme_sens) else (1 if brut else 0)
            v = e.get("validation") or {}
            solide = v.get("proba_esperance_pos", 0) >= PROBA_MAINTIEN and v.get("profit_factor", 0) >= PF_MAINTIEN
            if brut:
                e["valide"] = e["serie"] >= 2 or (p.get("valide") and meme_sens)
                e["en_attente"] = not e["valide"]          # validé une fois : confirmation à l'analyse suivante
            else:
                e["valide"] = bool(p.get("valide") and meme_sens and solide and not e.get("pause"))
            e["presque"] = (not e["valide"] and e["decision"] != "NEUTRE" and bool(v)
                            and v.get("proba_esperance_pos", 0) >= PROBA_PRESQUE
                            and v.get("nb_trades", 0) >= TRADES_PRESQUE)


def durcir_15m(v) -> None:
    """15 min : historique court, donc examen plus strict (≥ 15 trades, probabilité ≥ 97 %)."""
    if v is None or not v.valide:
        return
    if v.nb_trades < config.MIN_TRADES_15M or v.proba_esperance_pos < config.PROBA_MIN_15M:
        v.valide = False
        v.motifs.append(f"échelle 15 min : historique court, il faut ≥ {config.MIN_TRADES_15M} trades "
                        f"et ≥ {config.PROBA_MIN_15M:.0%} (ici {v.nb_trades} trades, {v.proba_esperance_pos:.0%})")


def filtre_bitcoin(actifs: list[dict]) -> None:
    """Les autres cryptos suivent le Bitcoin : pas d'achat d'une crypto quand le Bitcoin est vendeur sur la même
    échelle (ni l'inverse)."""
    btc = next((a for a in actifs if a["ticker"] == "BTC-USD"), None)
    if not btc:
        return
    for a in actifs:
        if a.get("categorie") != "Crypto" or a["ticker"] == "BTC-USD":
            continue
        for tf, e in a["echelles"].items():
            b = btc["echelles"].get(tf, {}).get("decision")
            if e.get("valide") and b in ("ACHAT", "VENTE") and b != e["decision"]:
                e["valide"] = False
                v = e.get("validation") or {}
                v.setdefault("motifs", []).insert(0, f"contre la tendance du Bitcoin ({b.lower()} en {tf})")


def etat(e: dict) -> str:
    """Ce qui déclenche une alerte : seuls les ordres validés comptent."""
    return e["decision"] if e.get("valide") else "NEUTRE"


ECHELLES_COURTES = ("15m", "1h")   # bloquées autour des grandes annonces économiques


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
    out, etats = [], {k: x for k, x in avant.items() if k.endswith(f"|{rebond.TF}")}   # marché absent de ce passage : son rebond ne sonnera pas deux fois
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
                            "vers": nouveau, "prix": e["prix"], "stop": e["stop"], "tp1": e["tp1"], "tp2": e["tp2"],
                            "be": e.get("be", False), "risque": e.get("risque")})
                if nouveau in ("ACHAT", "VENTE"):
                    out[-1].update(sortie=e.get("sortie"), pos_tech=e.get("pos_tech"))
                    if e.get("jusqua"):
                        out[-1].update(jusqua=e["jusqua"], au_plus_tard=e["au_plus_tard"])
                if nouveau in ("ACHAT", "VENTE"):           # contexte du signal, pour analyser les résultats plus tard
                    v = e.get("validation") or {}
                    out[-1]["contexte"] = {
                        "proba": v.get("proba_esperance_pos"), "pf": v.get("profit_factor"), "tests": v.get("nb_trades"),
                        "regle": v.get("regle_texte"), "hausse": e.get("hausse"), "baisse": e.get("baisse"),
                        "confirme_par": e.get("confirme_par"), "alertes": e.get("alertes"), "serie": e.get("serie"),
                        "rsi15": (a.get("intraday") or {}).get("rsi15"), "news": a.get("news")}
                if nouveau == "NEUTRE" and e.get("annule"):
                    out[-1]["joue"] = "annulé : il avait été donné marché fermé"
                if nouveau == "NEUTRE" and e.get("joue") and e["joue"]["sens"] == ancien:
                    out[-1]["joue"] = ISSUES.get(e["joue"]["resultat"], "terminé")
                    if e["joue"]["resultat"] == "sorti":
                        out[-1]["sortie"] = e["joue"].get("sortie")
    return out, etats


POINTS_COURBE = 120
MARCHE_FERME_MIN = 90     # ordre donné plus de 90 min après la dernière bougie : marché fermé, ordre annulé
DUREE_MAX_H = None        # plus de limite de durée : un ordre va jusqu'au stop loss ou au take profit


def courbe_trade(df, debut, fin) -> dict | None:
    """Prix de clôture de 2 h avant l'entrée à 2 h après la fin du trade (≤ 120 points), pour la page."""
    marge = pd.Timedelta(hours=2)
    c = df[(df.index >= debut - marge) & (df.index <= fin + marge)]["Close"]
    if len(c) < 2:
        return None
    if len(c) > POINTS_COURBE:
        c = c.iloc[::-(-len(c) // POINTS_COURBE)]
    return {"t": [int(t.timestamp() // 60) for t in c.index], "c": [float(f"{x:.6g}") for x in c]}


def evaluer_journal(journal: list[dict], bougies: dict) -> list[dict]:
    """Performances réelles de l'appli : pour chaque ordre validé envoyé, que s'est-il passé ensuite ?

    On rejoue l'ordre sur les bougies 15 min réelles qui ont suivi : take profit ou stop loss touché en
    premier (les deux dans la même bougie = perte, par prudence), avec le stop remonté au prix d'entrée
    à +1 R si l'ordre le prévoyait. Résultat en R (1 R = la perte au stop). Pas de limite de durée : l'ordre
    reste « en cours » jusqu'au stop loss ou au take profit."""
    maintenant = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    for j in journal:
        if not j.get("tf") or j.get("vers") not in ("ACHAT", "VENTE") or j.get("stop") is None or j.get("tp2") is None:
            continue
        df = bougies.get(j["ticker"])
        debut = dt.datetime.fromisoformat(j["date"]).astimezone(dt.timezone.utc).replace(tzinfo=None)
        if j.get("resultat") == "annule":
            continue
        if j.get("resultat") in ("gagne", "perdu", "neutre", "expire", "sorti"):
            if "courbe" not in j and df is not None and not df.empty:   # anciens trades : courbe rattrapée
                fin = pd.Timestamp(j["fin"]).tz_localize(None) if j.get("fin") else debut + pd.Timedelta(hours=48)
                j["courbe"] = courbe_trade(df, pd.Timestamp(debut), fin)
            continue
        if df is None or df.empty:
            continue
        avant = df[df.index <= debut]
        if j["tf"] != rebond.TF and not avant.empty and (debut - avant.index[-1]) > dt.timedelta(minutes=MARCHE_FERME_MIN):
            # dernière bougie bien avant l'ordre : il a été donné marché fermé (leçon de l'or, dimanche 20/12)
            j.update(resultat="annule", motif="donné marché fermé, au prix de la dernière séance")
            continue
        limite = debut + dt.timedelta(hours=DUREE_MAX_H) if DUREE_MAX_H else None
        apres = df[(df.index > debut) & (df.index <= limite)] if limite else df[df.index > debut]
        if apres.empty:
            j["resultat"] = "en_cours"
            continue
        sens, e = (1 if j["vers"] == "ACHAT" else -1), j["prix"]
        risque = abs(e - j["stop"])
        if not risque:
            continue
        H, L = apres["High"].values, apres["Low"].values
        premier = lambda m: int(np.flatnonzero(m)[0]) if m.any() else None
        i_tp = premier(H >= j["tp2"] if sens > 0 else L <= j["tp2"])
        i_sl = premier(L <= j["stop"] if sens > 0 else H >= j["stop"])
        perte = -1.0
        if j.get("be"):
            i_be = premier(H >= e + risque if sens > 0 else L <= e - risque)
            if i_be is not None and (i_sl is None or i_be < i_sl) and (i_tp is None or i_be < i_tp):
                retour = premier(L[i_be + 1:] <= e if sens > 0 else H[i_be + 1:] >= e)
                if retour is not None:
                    i_sl, perte = i_be + 1 + retour, 0.0
        fin_t = apres.index[i_sl] if i_sl is not None and (i_tp is None or i_sl <= i_tp) else \
            (apres.index[i_tp] if i_tp is not None else apres.index[-1])
        j["courbe"] = courbe_trade(df, pd.Timestamp(debut), fin_t)
        if i_sl is not None and (i_tp is None or i_sl <= i_tp):
            j.update(resultat="perdu" if perte < 0 else "neutre", r=perte, fin=apres.index[i_sl].isoformat())
        elif i_tp is not None:
            j.update(resultat="gagne", r=abs(j["tp2"] - e) / risque, fin=apres.index[i_tp].isoformat())
        else:
            dernier = float(apres["Close"].iloc[-1])
            j["r_actuel"] = sens * (dernier - e) / risque
            j["resultat"] = "expire" if limite and maintenant >= limite else "en_cours"
            if j["resultat"] == "expire":
                j.update(r=j["r_actuel"], fin=apres.index[-1].isoformat())
    return journal


TERMINES = ("gagne", "perdu", "neutre", "expire", "sorti")
ISSUES = {"gagne": "objectif atteint", "perdu": "stop touché", "neutre": "sorti à zéro", "expire": "expiré",
          "sorti": "sorti avant l'objectif"}
MINUTES_TF = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}
ATTENTE_BOUGIES = 4     # après un ordre terminé : au moins 4 bougies avant d'en reprendre un dans le même sens
TROP_TARD_R = 0.4       # ordre en cours : au-delà de 0,4 R d'écart avec le prix de l'ordre, on n'entre plus


def bougies_fermees(df, minutes: int, maintenant=None):
    """Retire la bougie encore en formation : un signal ne se décide que sur des bougies FERMÉES, comme dans les
    tests. Sinon une bougie 4 h à moitié formée peut donner un signal qui disparaît 2 minutes plus tard."""
    if df is None or df.empty:
        return df
    now = maintenant if maintenant is not None else pd.Timestamp.now("UTC").tz_localize(None)
    return df.iloc[:-1] if df.index[-1] + pd.Timedelta(minutes=minutes) > now else df


def au_prix_actuel(e: dict, actuel: float) -> None:
    """Le signal est décidé à la clôture de la dernière bougie fermée ; l'ordre se passe au prix actuel, avec les
    mêmes écarts de stop et d'objectif. Si le prix est déjà parti de plus de 0,4 R depuis cette clôture, on note
    « parti » : pas de nouvel ordre (trop tard), voir suivre_ordres."""
    cloture = e.get("prix")
    if not cloture or not actuel:
        return
    e["cloture"], e["prix"] = cloture, actuel
    if e.get("stop") is None:
        return
    d, risque = actuel - cloture, abs(cloture - e["stop"])
    e.update(stop=e["stop"] + d, tp1=e["tp1"] + d, tp2=e["tp2"] + d)
    e["parti"] = bool(risque and abs(d) / risque > TROP_TARD_R)


def un_ordre_par_marche(actifs: list[dict], journal: list[dict]) -> None:
    """Leçon de tous les trades réels (4-17/12) : la moitié des ordres ont été donnés alors qu'un ordre sur le même
    marché était encore ouvert (Ethereum ×4 le 5/12, gaz ×3 le 9/12, argent ×2, Brent ×2…) : une seule erreur coûtait
    2 à 4 fois la mise. Ordres « empilés » : −1,8 R ; ordres seuls : +0,8 R.
    Règle : un seul ordre ouvert par marché, toutes échelles confondues. Tant qu'il n'est pas terminé (stop ou
    objectif), pas de nouvel ordre sur ce marché ; et si plusieurs échelles valident en même temps, on garde la plus sûre."""
    dernier = {(j["ticker"], j["tf"]): j for j in journal if j.get("tf")}
    ouverts, limite = {}, dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=14)
    for j in journal:
        if j.get("tf") and j.get("vers") in ("ACHAT", "VENTE") and j.get("stop") is not None \
                and j.get("resultat") in (None, "en_cours") and _utc(j["date"]) > limite:
            ouverts.setdefault(j["ticker"], []).append(j)
    noms = {"15m": "15 min", "1h": "1 h", "4h": "4 h", "1d": "1 jour", "rebond": "rebond"}
    for a in actifs:
        candidats = []
        for tf, e in a["echelles"].items():
            if not e.get("valide"):
                continue
            d = dernier.get((a["ticker"], tf))
            suivi = d is not None and d.get("vers") == e["decision"] and d.get("resultat") in (None, "en_cours")
            if suivi:
                continue                                    # c'est l'ordre en cours lui-même : il reste affiché
            autre = next((o for o in ouverts.get(a["ticker"], [])), None)
            if autre:
                e.update(valide=False, en_attente=False)
                (e.get("validation") or {}).setdefault("motifs", []).insert(
                    0, f"un ordre est déjà en cours sur ce marché ({noms.get(autre['tf'], autre['tf'])}) : "
                       "on ne double pas le risque")
            else:
                candidats.append((tf, e))
        if len(candidats) > 1:                              # nouveaux ordres simultanés : le plus sûr seulement
            candidats.sort(key=lambda x: -((x[1].get("validation") or {}).get("proba_esperance_pos", 0)))
            for tf, e in candidats[1:]:
                e.update(valide=False, en_attente=False)
                (e.get("validation") or {}).setdefault("motifs", []).insert(
                    0, f"ordre déjà donné sur l'échelle {noms.get(candidats[0][0], candidats[0][0])} pour ce marché")


def derniers_ordres(journal: list[dict]) -> dict:
    """Dernier ORDRE (achat ou vente avec stop) de chaque (marché, échelle) : les simples changements d'état
    (« n'est plus proposé », « sors maintenant ») inscrits ensuite au journal ne le masquent pas."""
    return {(j["ticker"], j["tf"]): j for j in journal
            if j.get("tf") and j.get("vers") in ("ACHAT", "VENTE") and j.get("stop") is not None}


def _utc(iso: str) -> dt.datetime:
    d = dt.datetime.fromisoformat(iso)
    return d.replace(tzinfo=dt.timezone.utc) if d.tzinfo is None else d.astimezone(dt.timezone.utc)


def suivre_ordres(actifs: list[dict], journal: list[dict], precedent: dict | None,
                  maintenant: dt.datetime | None = None) -> None:
    """Un ordre donné est UN trade, pas un signal qu'on peut reprendre en boucle.

    - ordre terminé (stop ou objectif) : il n'est plus affiché, même si le marché garde la même direction.
      Il faut un nouveau signal : la direction doit d'abord changer, et au moins 4 bougies doivent passer ;
    - ordre en cours : on garde ses niveaux d'origine (prix, stop, objectif) au lieu de les recalculer sur le
      prix du moment ; si le prix s'est éloigné de plus de 0,4 R du prix de l'ordre, il est « trop tard »."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    dernier = {(j["ticker"], j["tf"]): j for j in journal if j.get("tf")}
    avant = {(a["ticker"], tf): e for a in (precedent or {}).get("actifs", [])
             for tf, e in a.get("echelles", {}).items()}
    for a in actifs:
        for tf, e in a["echelles"].items():
            j = dernier.get((a["ticker"], tf))
            ordre = j if j and j.get("vers") in ("ACHAT", "VENTE") and j.get("stop") is not None else None
            verrou = avant.get((a["ticker"], tf), {}).get("joue")
            if ordre and ordre.get("resultat") in TERMINES:
                verrou = {"sens": ordre["vers"], "resultat": ordre["resultat"], "fin": ordre.get("fin") or ordre["date"],
                          "date": ordre["date"], "prix": ordre["prix"]}
                if ordre["resultat"] == "sorti":
                    verrou.update(sortie=ordre.get("sortie_prix"), r=ordre.get("r"))
            if verrou and e["decision"] != verrou["sens"]:
                pause = dt.timedelta(minutes=ATTENTE_BOUGIES * MINUTES_TF.get(tf, 60))
                if maintenant >= _utc(verrou["fin"]) + pause:
                    verrou = None
            if ordre and ordre.get("resultat") == "annule" and e["decision"] == ordre["vers"] and not verrou:
                e.update(valide=False, en_attente=False, annule=True)
                (e.get("validation") or {}).setdefault("motifs", []).insert(
                    0, "ordre annulé : donné marché fermé ; un nouvel ordre sera donné au vrai prix après la réouverture")
                continue
            if verrou:
                e["joue"] = verrou
                if e["decision"] == verrou["sens"]:
                    e.update(valide=False, presque=False, en_attente=False)
                    issue = ISSUES.get(verrou["resultat"], "terminé")
                    (e.get("validation") or {}).setdefault("motifs", []).insert(
                        0, f"ordre déjà joué ({issue}) : on attend un nouveau signal")
                continue
            if ordre and e.get("valide") and e["decision"] == ordre["vers"] and ordre.get("tp2") is not None:
                risque = abs(ordre["prix"] - ordre["stop"])
                sens = 1 if ordre["vers"] == "ACHAT" else -1
                e.update(stop=ordre["stop"], tp1=ordre["tp1"], tp2=ordre["tp2"], be=ordre.get("be", e.get("be")),
                         entree=ordre["prix"], ouvert=ordre["date"])
                e["avance_r"] = round(sens * (e["prix"] - ordre["prix"]) / risque, 3) if risque else 0.0
                e["trop_tard"] = bool(abs(e["avance_r"]) > TROP_TARD_R)
            elif e.get("parti") and e.get("valide"):
                e.update(valide=False, en_attente=False)
                (e.get("validation") or {}).setdefault("motifs", []).insert(
                    0, "le prix est déjà parti depuis la clôture de la bougie : trop tard pour ce signal")


CONFIRMATION_SORTIE = 2   # la condition de sortie doit être vue 2 analyses de suite (pas de sortie sur un « clignotement »)


def sorties_anticipees(actifs: list[dict], journal: list[dict], maintenant: dt.datetime | None = None) -> list[dict]:
    """Sortir AVANT l'objectif, comme le font les traders quand la raison du trade disparaît.

    Pour chaque ordre en cours dont la règle testée prévoit une sortie anticipée (voir robustesse.SORTIES) :
    - « neutre » : dès que les méthodes d'analyse ne vont plus dans le sens du trade (après y être allées) ;
    - « inverse » : dès qu'elles se retournent dans l'autre sens.
    La décision se prend sur la dernière bougie FERMÉE de l'échelle de l'ordre, comme dans les tests, et doit être
    confirmée 2 analyses de suite. L'ordre est alors terminé au prix du moment (résultat « sorti », en R réel) :
    les résultats comptent ce que tu aurais vraiment obtenu en sortant, pas seulement stop ou objectif."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    echelles = {(a["ticker"], tf): e for a in actifs for tf, e in a["echelles"].items()}
    dernier = derniers_ordres(journal)
    sorties = []
    for (ticker, tf), j in dernier.items():
        e = echelles.get((ticker, tf))
        if not e or j.get("vers") not in ("ACHAT", "VENTE") or j.get("stop") is None \
                or j.get("resultat") not in (None, "en_cours"):
            continue
        # règle mémorisée avec l'ordre ; ordres plus anciens : règle testée aujourd'hui pour ce sens
        regle = j["sortie"] if "sortie" in j else (e.get("sorties") or {}).get(j["vers"])
        pos, sens = e.get("pos_tech"), (1 if j["vers"] == "ACHAT" else -1)
        if not regle or pos is None:
            continue
        if pos == sens:
            j["vu_dans_le_sens"] = True
        retombe = pos != sens and (j.get("vu_dans_le_sens") or j.get("pos_tech") == sens)
        condition = pos == -sens if regle == "inverse" else retombe
        if not condition:
            j.pop("sortie_vue", None)
            continue
        j["sortie_vue"] = j.get("sortie_vue", 0) + 1
        if j["sortie_vue"] < CONFIRMATION_SORTIE:
            continue
        risque = abs(j["prix"] - j["stop"])
        prix = e.get("prix")
        if not risque or not prix:
            continue
        r = sens * (prix - j["prix"]) / risque
        j.update(resultat="sorti", r=round(r, 3), sortie_prix=prix, fin=maintenant.isoformat(timespec="minutes"),
                 motif=("le signal s'est retourné" if pos == -sens else "le signal est retombé : la raison du trade a disparu"))
        j.pop("r_actuel", None)
        sorties.append(j)
    return sorties


def evenement_sortie(j: dict, actifs: list[dict]) -> dict:
    """Changement « sors maintenant » pour les alertes et le fil, à partir de l'ordre terminé par une sortie."""
    plus = {n: j[k] for k, n in (("motif", "motif"), ("ferme_avant", "jusqua")) if j["tf"] == rebond.TF and j.get(k)}
    nom = next((a["nom"] for a in actifs if a["ticker"] == j["ticker"]), j.get("nom", j["ticker"]))
    return {"date": j["fin"], "ticker": j["ticker"], "nom": nom, "tf": j["tf"], "de": j["vers"], "vers": "NEUTRE",
            "prix": j["sortie_prix"], "stop": None, "tp1": None, "tp2": None, "joue": ISSUES["sorti"],
            "sortie": j["sortie_prix"], "r": j["r"], "ouvert": j["date"], **plus}


PAUSE_JOURS, PAUSE_MIN_ORDRES, PAUSE_SEUIL_R = 14, 4, -2.0
PERTES_DE_SUITE = 2      # coupe-circuit : 2 pertes réelles d'affilée = pause


def pauses_reelles(journal: list[dict]) -> dict:
    """Apprentissage sur les résultats RÉELS : une combinaison (marché, échelle, sens) dont les ordres conseillés
    des 14 derniers jours ont perdu au moins 2 R (sur au moins 4 ordres terminés) est mise en pause.
    Coupe-circuit (leçon du Brent, 16-17/12) : 2 pertes réelles D'AFFILÉE suffisent aussi à la mettre en pause.
    La pause se lève d'elle-même quand ces ordres sortent de la fenêtre de 14 jours."""
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=PAUSE_JOURS)
    bilan, suites = {}, {}
    for j in sorted(journal, key=lambda j: j.get("fin") or j["date"]):
        if j.get("resultat") not in TERMINES or j.get("tf") in (None, rebond.TF):   # rebonds : s'arrêter après deux pertes fait moins bien (mesuré)
            continue
        if dt.datetime.fromisoformat(j["date"]) < limite:
            continue
        cle = (j["ticker"], j["tf"], j["vers"])
        n, r = bilan.get(cle, (0, 0.0))
        bilan[cle] = (n + 1, r + (j.get("r") or 0.0))
        suites.setdefault(cle, []).append(j.get("r") or 0.0)
    pauses = {cle: v for cle, v in bilan.items() if v[0] >= PAUSE_MIN_ORDRES and v[1] <= PAUSE_SEUIL_R}
    for cle, rs in suites.items():
        if cle not in pauses and len(rs) >= PERTES_DE_SUITE and all(r < 0 for r in rs[-PERTES_DE_SUITE:]):
            pauses[cle] = (PERTES_DE_SUITE, sum(rs[-PERTES_DE_SUITE:]))
    return pauses


MIN_METHODES = 2   # leçon du Brent : un ordre ne repose jamais sur une seule méthode d'analyse


def lecons(d: dict, feries: dict | None = None) -> None:
    """Garde-fous tirés des pertes réelles :
    - marché fermé (week-end, hors séance) : pas de NOUVEL ordre (leçon de l'or, dimanche 20/12) ;
    - au moins 2 méthodes d'analyse fiables dans le sens de l'ordre (leçon du Brent, 16-17/12 : une seule) ;
    - grosse actualité sur le marché (géopolitique, OPEP, banque centrale…) : mise réduite de moitié.
    - jour férié des marchés (Noël, Jour de l'an, Thanksgiving…) : pas de nouvel ordre, sauf cryptos ;
    - fêtes de fin d'année (20/12 → 2/1) et jours fériés : marchés au ralenti, mise réduite de moitié.
    Un ordre déjà donné n'est pas retiré pour autant (voir stabiliser)."""
    ouvert = (d.get("intraday") or {}).get("ouvert", True)
    feries = feries or {}
    ferie = feries.get("aujourdhui")
    crypto = d.get("categorie") == "Crypto"
    for tf, e in d["echelles"].items():
        if any(str(a).startswith("Événements dans l'actualité") for a in e.get("alertes") or []):
            e["risque"] = min(e.get("risque") or config.RISQUE_REDUIT, config.RISQUE_REDUIT)
        if feries.get("fetes") or ferie:
            e["risque"] = min(e.get("risque") or config.RISQUE_REDUIT, config.RISQUE_REDUIT)
            e.setdefault("alertes", []).append(
                "Fêtes de fin d'année : marchés au ralenti, mise réduite de moitié" if feries.get("fetes")
                else f"Jour férié ({ferie['nom']}) : marchés au ralenti, mise réduite de moitié")
        if not e.get("valide"):
            continue
        dans_le_sens = e.get("hausse", 0) if e["decision"] == "ACHAT" else e.get("baisse", 0)
        motif = ("marché fermé : pas de nouvel ordre avant la réouverture" if not ouvert else
                 f"jour férié ({ferie['nom']}) : séance fermée ou écourtée, pas de nouvel ordre aujourd'hui"
                 if ferie and not crypto else
                 f"seulement {dans_le_sens} méthode d'analyse dans ce sens : trop fragile (il en faut {MIN_METHODES})"
                 if dans_le_sens < MIN_METHODES else None)
        if motif:
            e["valide"] = False
            (e.get("validation") or {}).setdefault("motifs", []).insert(0, motif)


def suivre_tendance(echelles: dict) -> None:
    """Jamais de NOUVEL ordre contre la tendance longue : acheter seulement si le prix est au-dessus de sa moyenne des 200 dernières bougies de
    l'échelle, vendre seulement s'il est en dessous. Des 28 confirmations essayées sur les vrais prix (24/12/2026), la seule qui ait aidé partout.
    Un ordre déjà donné n'est pas retiré pour autant (voir stabiliser), et les rebonds ont leur propre règle."""
    for e in echelles.values():
        achat = e["decision"] == "ACHAT"
        if e.get("valide") and e["tendance"] != (1 if achat else -1):
            e["valide"] = False
            (e.get("validation") or {}).setdefault("motifs", []).insert(
                0, f"contre la tendance longue : le prix est {'sous' if achat else 'au-dessus de'} sa moyenne des {MOYENNE_LONGUE} dernières bougies")


def appliquer_pauses(ticker: str, echelles: dict, pauses: dict) -> None:
    for tf, e in echelles.items():
        p = pauses.get((ticker, tf, e.get("decision")))
        if p and e.get("valide"):
            e["valide"] = False
            e["pause"] = True
            v = e.get("validation") or {}
            v.setdefault("motifs", []).insert(0, f"en pause : ses {p[0]} derniers ordres réels ont perdu "
                                                f"{abs(p[1]):.1f} R (14 jours)".replace(".", ","))


def _stats(r) -> dict:
    r = np.asarray(r, dtype=float)
    if not len(r):
        return {"n": 0}
    g, p = r[r > 0], r[r <= 0]
    return {"n": int(len(r)), "reussite": float((r > 0).mean()), "esperance_r": float(r.mean()),
            "profit_factor": float(min(g.sum() / abs(p.sum()), 99)) if p.sum() else 99.0}


def monte_carlo(r, nb_trades: int, nb_sim: int = 10_000, risque: float = config.RISQUE_PAR_TRADE, graine: int = 1):
    """Tire au hasard `nb_trades` trades parmi ceux testés, 10 000 fois, en risquant 1 % à chaque trade."""
    r = np.asarray(r, dtype=float)
    if len(r) < 10:
        return None
    tirages = np.random.default_rng(graine).choice(r, size=(nb_sim, nb_trades))
    capital = np.cumprod(1 + risque * tirages, axis=1)
    final = capital[:, -1] - 1
    baisse = (capital / np.maximum.accumulate(capital, axis=1) - 1).min(axis=1)
    serie, pire = np.zeros(nb_sim, int), np.zeros(nb_sim, int)
    for k in range(nb_trades):
        serie = np.where(tirages[:, k] < 0, serie + 1, 0)
        pire = np.maximum(pire, serie)
    return {"nb_trades": nb_trades, "nb_sim": nb_sim, "proba_gain": float((final > 0).mean()),
            "mediane": float(np.median(final)), "p5": float(np.percentile(final, 5)),
            "p95": float(np.percentile(final, 95)), "baisse_mediane": float(np.median(baisse)),
            "serie_pertes_p90": int(np.percentile(pire, 90))}


def rapport_tests(tests: list) -> dict:
    """tests : (marché, échelle, validation, ordre validé ?) pour chaque analyse avec un signal."""
    lignes, tous, valides = [], [], []
    for nom, tf, v, ok in tests:
        r = v.trades if v is not None and v.trades is not None else []
        if not len(r):
            continue
        tous.extend(r)
        if ok:
            valides.extend(r)
        lignes.append({"nom": nom, "tf": tf, "sens": v.sens, "valide": ok, "regle": v.regle_texte,
                       "sortie": getattr(v, "sortie", ""), "gain_sortie": getattr(v, "gain_sortie", 0.0), **_stats(r)})
    lignes.sort(key=lambda x: (not x["valide"], -x.get("esperance_r", 0)))
    return {"genere_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "global": _stats(tous), "valides": _stats(valides),
            "simulations": [m for m in (monte_carlo(valides, 20), monte_carlo(valides, 100)) if m],
            "simulations_toutes": [m for m in (monte_carlo(tous, 20), monte_carlo(tous, 100)) if m],
            "sorties": _bilan_sorties(lignes), "lignes": lignes}


def _bilan_sorties(lignes: list[dict]) -> dict:
    """Combien de méthodes testées gagnent à sortir avant l'objectif, et combien ça rapporte en moyenne. Pas les rebonds : la vente avant l'objectif est leur règle."""
    lignes = [l for l in lignes if l["tf"] != rebond.TF]
    avec = [l for l in lignes if l.get("sortie")]
    return {"n": len(avec), "sur": len(lignes),
            "gain_moyen_r": float(np.mean([l["gain_sortie"] for l in avec])) if avec else 0.0,
            "valides": sum(1 for l in avec if l["valide"])}


def _p(x: float) -> str:
    texte = f"{x:,.4f}" if abs(x) < 10 else f"{x:,.2f}"
    return texte.replace(",", " ").replace(".", ",")  # format français : 1 253,20


NOMS_TF = {"5m": "5 min", "15m": "15 min", "1h": "1 heure", "4h": "4 heures", "1d": "1 jour", "rebond": "rebond"}


def message_alerte(changements: list[dict], url_site: str | None) -> str:
    """E-mail d'alerte : l'ordre à saisir sur Capital.com, en clair."""
    lignes = []
    for c in sorted(changements, key=lambda c: c["vers"] == "NEUTRE"):
        nom_cc, levier = config.CAPITAL_COM.get(c["ticker"], (c["nom"], 1))
        tf = NOMS_TF.get(c["tf"], c["tf"])
        if c["vers"] == "RAPPEL":
            lignes.append(f"🟡 *RAPPEL : vends ton {c['nom']}* ({tf}). {push.rappel(c)}")
        elif c["vers"] == "NEUTRE" and c.get("joue") == ISSUES["sorti"]:
            sortie = c.get("sortie") or c["prix"]
            lignes.append(f"🟡 *SORS MAINTENANT — {c['nom']}* ({tf}) : ferme ta position {c['de'].lower()} "
                          f"(prix {_p(sortie)}). " + (f"{push.phrase(c['motif'])}. À faire {push.delai(c)}." if c.get("motif") else
                                                      "Le signal s'est arrêté : les tests montrent qu'il vaut mieux sortir que d'attendre l'objectif."))
        elif c["vers"] == "NEUTRE" and c.get("joue"):
            lignes.append(f"⚪ *{c['nom']}* ({tf}) : ordre {c['de'].lower()} terminé ({c['joue']}). "
                          f"Ne le reprends pas : j'attends un nouveau signal.")
        elif c["vers"] == "NEUTRE":
            lignes.append(f"⚪ *{c['nom']}* ({tf}) : l'ordre {c['de'].lower()} n'est plus proposé. "
                          f"Si tu es déjà en position, garde ton stop et ton objectif : je te préviens s'il faut sortir avant.")
        else:
            verbe = "ACHETER" if c["vers"] == "ACHAT" else "VENDRE"
            lignes += [f"{'🟢' if c['vers'] == 'ACHAT' else '🔴'} *{verbe} {c['nom']}* — {tf if c['tf'] == rebond.TF else 'échelle ' + tf}",
                       f"   Capital.com : « {nom_cc} » → {verbe.capitalize()} · prix {_p(c['prix'])}",
                       f"   Stop loss {_p(c['stop'])} · Take profit {_p(c['tp2'])} (levier max {levier}:1)"]
            if c.get("jusqua"):
                lignes.append(f"   À passer le plus tôt possible, avant {push.quand(c['jusqua'])} : plus tu attends, moins il reste à gagner. "
                              f"Je te dirai quand revendre : à la première séance de hausse, "
                              f"au plus tard après {rebond.SEANCES_MAX} séances.")
        lignes.append("")
    if url_site:
        lignes.append(f"👉 Quantité et marge calculées pour ton capital : {url_site}")
    lignes.append("_Aide à la décision, pas un conseil en investissement. Garde toujours ton stop loss._")
    return "\n".join(lignes)


def notifier_ntfy(texte: str, url_site: str | None) -> bool:
    """Notification instantanée sur le téléphone via ntfy (appli gratuite, sans compte) : NTFY_TOPIC = le sujet."""
    sujet = os.environ.get("NTFY_TOPIC")
    if not sujet:
        return False
    propre = texte.replace("*", "").replace("_", "")
    premiere = propre.strip().splitlines()[0][:120] if propre.strip() else "Signaux de trading"
    corps = {"topic": sujet, "title": premiere, "message": propre, "priority": 4, "tags": ["chart_with_upwards_trend"]}
    if url_site:
        corps["click"] = url_site
    try:  # publication JSON : accents et émojis passent sans problème
        r = requests.post("https://ntfy.sh/", json=corps, timeout=15)
        return r.ok
    except Exception as e:
        print(f"⚠️ notification ntfy impossible : {e}")
        return False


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


JOURS_CRYPTO_15M = 3 * 365   # 3 ans d'historique 15 min pour les cryptos (Coinbase), gardé en cache


def precharger(actifs, avec_news: bool = True, en_plus=()) -> dict:
    """Télécharge tous les prix (et les actualités) EN PARALLÈLE avant l'analyse : quelques secondes au lieu
    d'une à deux minutes. Les cryptos passent par Coinbase une par une (limite de requêtes)."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()

    def prix(actif):
        donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES)
        donnees.charger_intraday(actif.ticker, "60m", 730)
        if actif.ticker not in donnees.PRODUITS_COINBASE:
            donnees.charger_intraday(actif.ticker, "15m", 60)

    def cryptos():
        for t in donnees.PRODUITS_COINBASE:
            donnees.charger_crypto(t, 15, JOURS_CRYPTO_15M)

    def nouvelles(actif):
        return actif.ticker, actualites.analyser(actualites.recuperer(actif.requete_news),
                                                 actif.mots_cles_haussiers, actif.mots_cles_baissiers)

    with ThreadPoolExecutor(max_workers=8) as ex:
        attente = [ex.submit(cryptos), ex.submit(donnees.charger_intraday, rebond.PEUR, "15m", 60)] + [ex.submit(prix, x) for x in [*actifs, *en_plus]]
        res_news = list(ex.map(nouvelles, actifs)) if avec_news else []
        for f in attente:
            try:
                f.result()
            except Exception as e:
                print(f"  ⚠️ préchargement : {e}")
    print(f"⚡ Prix et actualités préchargés en {time.time() - t0:.0f} s")
    return dict(res_news)


def indice_a_rebond(actif, jour: pd.DataFrame, d15: pd.DataFrame, d1h: pd.DataFrame) -> dict | None:
    """Le Dow Jones et le Russell 2000 : ce que l'appli montre d'un marché suivi seulement pour les rebonds. Ni score, ni ordre des autres méthodes."""
    i = intraday.analyser(d15, d1h, jour, "NEUTRE")
    if not i or len(jour) < MOYENNE_LONGUE:
        return None
    nom, levier = config.CAPITAL_COM[actif.ticker]
    return {"ticker": actif.ticker, "nom": actif.nom, "categorie": actif.categorie, "comment": actif.comment_trader, "capital_com": nom, "levier_max": levier,
            "decision": "NEUTRE", "prix": i["prix"], "atr": float(ind.atr(jour).iloc[-1]), "intraday": {**i, "reperages": []}, "echelles": {},
            "raisons": [], "alertes": [], "votes": [], "actus": [], "validation": None, "v1h": sans_risque(page.agitation, bougies_fermees(d1h, 60)),
            "graphique": bougies_page(jour.iloc[-180:]), "graphique_1h": bougies_page(bougies_fermees(d1h, 60).iloc[-120:])}


def lire_peur(macro: dict) -> tuple:
    """L'indice de la peur à Wall Street (le VIX), qui confirme les rebonds : (journées, bougies de 15 minutes, heure de lecture)."""
    quinze = donnees.charger_intraday(rebond.PEUR, "15m", 60)
    return donnees.combler(macro["vix"], quinze), quinze, donnees.lu_le(rebond.PEUR, "15m")


def decider(actifs: list[dict], journal: list[dict], precedent: dict | None, bougies: dict, cours: dict, tests: list, gelees: tuple = ()) -> tuple[list, list, dict]:
    """De l'analyse aux ordres : suit ceux qui sont en cours, décide des nouveaux. Rend le journal à jour, ce qui vient de changer, et l'état de chaque échelle."""
    filtre_bitcoin(actifs)
    stabiliser(actifs, precedent)
    journal = evaluer_journal(journal[-MAX_JOURNAL:], bougies)       # issue à jour des ordres déjà donnés
    sorties = sorties_anticipees(actifs, journal)
    suivre_ordres(actifs, journal, precedent)
    un_ordre_par_marche(actifs, journal)
    sorties += sans_risque(rebond.appliquer, actifs, journal, precedent, cours, tests) or []
    for j in sorties:
        print(f"🟡 Sortie anticipée : {j['ticker']} {j['tf']} {j['vers']} à {j['sortie_prix']} ({j['r']:+.2f} R)")
    changements, etats = detecter_changements(actifs, precedent, gelees)
    deja = {(j["ticker"], j["tf"]) for j in sorties}
    changements = [c for c in changements if (c["ticker"], c["tf"]) not in deja or c["vers"] != "NEUTRE"]
    changements += [evenement_sortie(j, actifs) for j in sorties]     # « sors maintenant » : toujours signalé
    return evaluer_journal((journal + changements)[-MAX_JOURNAL:], bougies), changements, etats


def page_accueil() -> tuple[str, str]:
    """La page et sa version, écrite dedans et dans version.json : un appareil resté sur l'ancienne se met à jour tout seul."""
    html = MODELE.read_text(encoding="utf-8")
    version = hashlib.sha256(html.encode()).hexdigest()[:10]
    return html.replace('<html lang="fr">', f'<html lang="fr" data-page="{version}">', 1), version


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
    if precedent:                                    # le robot suit tous les marchés ensemble ; l'appli reçoit à part ceux des rebonds
        precedent["actifs"] = precedent.get("actifs", []) + precedent.get("rebonds", [])

    macro = charger_macro()
    ctx = intermarche.contexte(macro)
    actifs, tests, bougies_15m, quotidien, horaire, cours = [], [], {}, {}, {}, {}
    pauses = pauses_reelles(journal)
    if pauses:
        print("⏸️ En pause (résultats réels) :", ", ".join(f"{t} {tf} {s}" for t, tf, s in pauses))
    cal = calendrier.charger()
    feries = calendrier.feries()
    if feries["aujourdhui"] or feries["fetes"]:
        print(f"🎄 {feries['aujourdhui']['nom'] if feries['aujourdhui'] else 'Fêtes de fin d’année'} : prudence")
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

    news_pre = precharger(config.ACTIFS, avec_news=not a.sans_news, en_plus=config.A_REBOND)
    for actif in config.ACTIFS:
        print(f"⏳ {actif.nom}")
        jour = donnees.charger(actif.ticker, actif.stooq, config.HISTORIQUE_ANNEES)
        if actif.ticker in config.BOURSES:
            jour = donnees.combler(jour, donnees.charger_intraday(actif.ticker, "60m", 730))
        df = avec_capital(actif.ticker, "1d", jour)
        quotidien[actif.ticker] = df
        s = analyser_actif(actif, df, ctx, avec_news=False, news=news_pre.get(actif.ticker),
                           cle_cache=f"{actif.ticker}|1d")
        if s:
            if actif.ticker in donnees.PRODUITS_COINBASE:   # crypto : 1 an d'historique 15 min, en temps réel
                d15 = donnees.charger_crypto(actif.ticker, 15, JOURS_CRYPTO_15M)
                if len(d15) < 5000:
                    d15 = donnees.charger_intraday(actif.ticker, "15m", 60)
            else:
                d15 = donnees.charger_intraday(actif.ticker, "15m", 60)
                cours[actif.ticker] = (jour, d15, donnees.lu_le(actif.ticker, "15m"))       # pour les rebonds
                d15 = avec_capital(actif.ticker, "15m", d15)
            bougies_15m[actif.ticker] = d15
            d1h = avec_capital(actif.ticker, "1h", donnees.charger_intraday(actif.ticker, "60m", 730))
            d = appliquer_intraday(signal_vers_dict(s, df), intraday.analyser(d15, d1h, df, s.decision))
            d["capital_com"], d["levier_max"] = config.CAPITAL_COM.get(actif.ticker, (actif.nom, 1))
            d["echelles"] = {"1d": echelle_vers_dict(s, df)}
            validations = {"1d": s.validation}
            h1 = horaire[actif.ticker] = bougies_fermees(d1h, 60)
            sources = {"15m": d15, "1h": d1h, "4h": donnees.en_4h(h1)}
            d["mini"] = d["graphique"]["cours"][-60:]
            d["v1h"] = sans_risque(page.agitation, h1)
            actuel = float((d15 if len(d15) else d1h)["Close"].iloc[-1]) if len(d15) or len(d1h) else None
            for tf, dtf in sources.items():
                dtf = bougies_fermees(dtf, MINUTES_TF[tf])   # signaux sur bougies fermées uniquement
                # même lecture des actualités et du contexte macro qu'en 1 jour, pour chaque échelle
                st = analyser_actif(actif, dtf, ctx, avec_news=False, news=s.news,
                                    cle_cache=f"{actif.ticker}|{tf}") if len(dtf) > 1000 else None
                if st and tf == "15m":
                    durcir_15m(st.validation)
                if st:
                    d["echelles"][tf] = echelle_vers_dict(st, dtf)
                    au_prix_actuel(d["echelles"][tf], actuel)
                    d["echelles"][tf]["examens"] = sans_risque(outils.examens, f"{actif.ticker}|{tf}", durcir_15m if tf == "15m" else None)
                    validations[tf] = st.validation
            confirmer_echelles(d["echelles"])
            appliquer_pauses(actif.ticker, d["echelles"], pauses)
            lecons(d, feries)
            suivre_tendance(d["echelles"])
            for tf, e in d["echelles"].items():   # 1 jour : sert à confirmer, jamais d'ordre
                if tf not in config.ECHELLES_ORDRES:
                    e["valide"] = False
            tests += [(actif.nom, tf, v, d["echelles"][tf]["valide"]) for tf, v in validations.items() if v]
            actifs.append(d)

    if not actifs:
        raise SystemExit("Aucune donnée de marché : le site n'est pas mis à jour.")

    a_rebond = []
    for actif in config.A_REBOND:
        t = actif.ticker
        try:
            d1h, d15 = donnees.charger_intraday(t, "60m", 730), donnees.charger_intraday(t, "15m", 60)
            jour = donnees.combler(donnees.charger(t, actif.stooq, config.HISTORIQUE_ANNEES), d1h)
            d = indice_a_rebond(actif, jour, d15, d1h)
        except Exception as e:                       # jamais au prix des autres marchés
            print(f"  ⚠️ {actif.nom} : {e!r}")
            continue
        if d:
            a_rebond.append(d)
            quotidien[t], bougies_15m[t], cours[t] = jour, d15, (jour, d15, donnees.lu_le(t, "15m"))
    tous = actifs + a_rebond

    gelees = ECHELLES_COURTES if cal["blocage"] else ()
    if gelees:
        print(f"📅 Annonce « {cal['blocage']['nom']} » : pas de nouvel ordre court terme")
    peur = sans_risque(lire_peur, macro)
    if peur:                                                         # sinon : pas de nouveau rebond, mais tout le reste continue
        cours[rebond.PEUR] = peur
    journal, changements, etats = decider(tous, journal, precedent, bougies_15m, cours, tests, gelees)
    rappels = sans_risque(rebond.rappels, journal) or []             # une vente décidée hier soir, à faire avant l'ouverture de Wall Street
    for c in rappels:
        print(f"🔔 Rappel : vendre {c['ticker']} avant {c['jusqua']}")
    abos = push.abonnements()   # notifications directes sur le téléphone (secret PUSH_IPHONE)
    appareils = [push.empreinte(x["e"]) for x in abos]
    if abos:
        deja = ((precedent or {}).get("push") or {}).get("appareils", [])
        nouveaux = push.bienvenue(abos, deja, url_site)
        if nouveaux:
            print(f"📱 Notification d'essai envoyée à {len(nouveaux)} nouvel(s) appareil(s)")
        if push.essai_demande(abos, url_site):
            print("📱 Notification d'essai demandée : envoyée")
    connus = {x["ticker"]: x.get("euro") for x in (precedent or {}).get("actifs", [])}
    for d in tous:                                   # cours absent pendant un passage : le dernier connu
        d["euro"] = page.euro(d["ticker"], quotidien) or connus.get(d["ticker"])
    expires = [x for x in ((precedent or {}).get("push") or {}).get("expires", []) if x in appareils]
    choisies = alertes.charger(a.precedent)          # alertes de prix et trades que l'appli demande de surveiller
    try:
        choisies = alertes.surveiller([x for x in abos if push.empreinte(x["e"]) not in expires], choisies,
                                      {d["ticker"]: d["prix"] for d in tous}, bougies_15m, url_site, int(time.time()))
    except Exception as e:                           # jamais au prix d'un ordre
        print(f"  ⚠️ alertes de l'appli : {e!r}")
    accueil, version = page_accueil()
    data = {"genere_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "intervalle_min": 2, "page": version,
            "push": {"appareils": appareils, "expires": expires, "alertes": alertes.pour_la_page(choisies),
                     "envois": {k: v for k, v in {**(((precedent or {}).get("push") or {}).get("envois") or {}),
                                                  **push.JOURNAL}.items() if k in appareils}},
            "etats": etats, "calendrier": cal, "feries": feries, "source_prix": "capital" if capital else "yahoo",
            "contexte": ctx, "capital_defaut": config.CAPITAL_DEFAUT, "risque": config.RISQUE_PAR_TRADE,
            "actifs": actifs, "rebonds": a_rebond, "liens": page.liens(quotidien), "pendant": page.pendant(journal, quotidien)}
    graphes = {page.nom_fichier(t): g for t, g in page.separer_graphes(tous).items()}

    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "signaux.json").write_text(_json(data), encoding="utf-8")
    (sortie / "graphes").mkdir(exist_ok=True)
    for vieux in [x for x in (sortie / "graphes").glob("*.json") if x.stem not in graphes]:
        vieux.unlink()                       # marché retiré de l'appli
    for nom, g in graphes.items():
        (sortie / "graphes" / f"{nom}.json").write_text(_json(g), encoding="utf-8")
    (sortie / "rapport.json").write_text(json.dumps(_propre(rapport_tests(tests)), ensure_ascii=False),
                                         encoding="utf-8")
    heures_saisons = sans_risque(outils.fichier, {t: {"1h": h, "1d": quotidien[t]} for t, h in horaire.items()}, dt.datetime.now(dt.timezone.utc))
    if heures_saisons:                               # sinon, le fichier du passage précédent reste en place
        (sortie / "outils.json").write_text(_json(heures_saisons), encoding="utf-8")
    (sortie / "alertes.json").write_text(_json(choisies), encoding="utf-8")   # chiffrées : seuls le téléphone et le robot peuvent les lire
    (sortie / "version.json").write_text(json.dumps({"genere_le": data["genere_le"], "page": version}), encoding="utf-8")
    (sortie / "journal.json").write_text(json.dumps(_propre(journal), ensure_ascii=False), encoding="utf-8")
    (sortie / "index.html").write_text(accueil, encoding="utf-8")
    for f in STATIQUE.iterdir():
        shutil.copy(f, sortie / f.name)
    (sortie / ".nojekyll").touch()
    print(f"✅ Site généré dans {sortie}/ — {len(changements)} changement(s) de signal")

    a_signaler = [c for c in changements if c["tf"] in (*config.ECHELLES_ALERTES, rebond.TF)] + rappels
    if a_signaler and abos:
        b = push.notifier(a_signaler, url_site, abos)
        print(f"📱 Notifications iPhone envoyées : {b['ok']}")
        if b["expire"]:   # abonnement à refaire : l'appli le dira sur l'appareil concerné
            data["push"]["expires"] = sorted(set(data["push"]["expires"]) | b["expire"])
        if b["ok"] or b["expire"] or push.JOURNAL:
            data["push"]["envois"].update({k: v for k, v in push.JOURNAL.items() if k in appareils})
            (sortie / "signaux.json").write_text(_json(data), encoding="utf-8")
    if a_signaler:
        message = message_alerte(a_signaler, url_site)
        print("Notification téléphone envoyée" if notifier_ntfy(message, url_site) else "Pas de notification téléphone")
        if a.alertes_github:
            print("Alerte GitHub envoyée" if alerter_github(message.replace("*", "**"), url_site) else "Échec alerte GitHub")
        if a.telegram:
            rapport.envoyer_telegram(message)


if __name__ == "__main__":
    main()
