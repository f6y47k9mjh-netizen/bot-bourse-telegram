"""Mise en forme des signaux (texte / Markdown) et envoi Telegram optionnel."""
import os

import requests

from .moteur import Signal

EMOJI = {"ACHAT": "🟢", "VENTE": "🔴", "NEUTRE": "⚪"}


def _fmt(x: float) -> str:
    if x != x:  # NaN
        return "-"
    return f"{x:,.4f}" if abs(x) < 10 else f"{x:,.2f}"


def fiche(s: Signal, detail: bool = True) -> str:
    l = [f"{EMOJI[s.decision]} *{s.actif.nom}* : *{s.decision}* (score {s.score:+.2f}, confiance {s.confiance})",
         f"Prix {_fmt(s.prix)} au {s.date:%d/%m/%Y}"]
    v = s.validation
    if v is not None:
        if v.valide:
            l.append(f"✅ *ORDRE VALIDÉ* : {v.taux_reussite:.0%} de trades gagnants sur {v.nb_trades} testés "
                     f"({v.annees_testees:.0f} ans sans regarder le futur), probabilité d'espérance positive "
                     f"{v.proba_esperance_pos:.0%}")
        else:
            l.append("⛔ Ordre NON validé : " + " ; ".join(v.motifs))
    if s.decision != "NEUTRE":
        sens = "ACHETER" if s.decision == "ACHAT" else "VENDRE"
        l.append(f"🧾 Ordre : {sens} à cours limité {_fmt(s.prix)}, stop {_fmt(s.stop)}, "
                 f"objectif {_fmt(s.tp2)} (50 % à {_fmt(s.tp1)})")
        l += [f"🛑 Stop {_fmt(s.stop)} | 🎯 TP1 {_fmt(s.tp1)} (sécuriser 50 %) | 🎯 TP2 {_fmt(s.tp2)}",
              f"📏 Taille conseillée : {s.taille:,.4f} unités ≈ {s.montant:,.0f} € (risque 1 % du capital)",
              f"🏦 Comment : {s.actif.comment_trader}"]
    if detail:
        l.append(f"Technique {s.score_technique:+.2f} | Intermarché {s.score_intermarche:+.2f} | "
                 f"Actus {s.score_news:+.2f} ({s.news.get('nb', 0)} articles)")
        pour = [k for k, (p, w) in s.votes.items() if w > 0 and p > 0]
        contre = [k for k, (p, w) in s.votes.items() if w > 0 and p < 0]
        if pour:
            l.append("⬆️ " + ", ".join(pour))
        if contre:
            l.append("⬇️ " + ", ".join(contre))
        l += s.raisons
        for a in s.news.get("top", [])[:2]:
            l.append(f"📰 {a['titre'][:110]}")
        l.append(f"🧪 Validation 12 derniers mois : ensemble {s.perf_ensemble_oos.rendement_annuel:+.1%} "
                 f"(Sharpe {s.perf_ensemble_oos.sharpe:.2f}) vs achat-conservation "
                 f"{s.perf_buy_hold_oos.rendement_annuel:+.1%}")
    l += [f"⚠️ {a}" for a in s.alertes]
    return "\n".join(l)


def synthese(signaux: list[Signal]) -> str:
    tries = sorted(signaux, key=lambda s: abs(s.score), reverse=True)
    actifs = [s for s in tries if s.decision != "NEUTRE"]
    l = ["📊 *SIGNAUX DE TRADING*", ""]
    l += [fiche(s) + "\n" for s in actifs] or ["Aucun signal franc aujourd'hui : rester à l'écart est aussi une position.\n"]
    neutres = [s for s in tries if s.decision == "NEUTRE"]
    if neutres:
        l.append("⚪ Neutres : " + ", ".join(f"{s.actif.nom} ({s.score:+.2f})" for s in neutres))
    l += ["", "_Outil d'aide à la décision, pas un conseil en investissement. Les performances passées "
          "ne préjugent pas des performances futures._"]
    return "\n".join(l)


def envoyer_telegram(texte: str) -> bool:
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Telegram non configuré (TELEGRAM_TOKEN / TELEGRAM_CHAT_ID).")
        return False
    ok = True
    morceaux, courant = [], ""
    for bloc in texte.split("\n\n"):  # limite Telegram : 4096 caractères
        if len(courant) + len(bloc) > 3800:
            morceaux.append(courant)
            courant = ""
        courant += bloc + "\n\n"
    morceaux.append(courant)
    for m in filter(str.strip, morceaux):
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": m, "parse_mode": "Markdown",
                                "disable_web_page_preview": True}, timeout=20)
        if not r.json().get("ok"):  # Markdown cassé par un titre d'article : on renvoie en texte brut
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": chat, "text": m}, timeout=20)
        ok &= bool(r.json().get("ok"))
    return ok
