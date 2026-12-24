"""Notifications directes sur le téléphone (Web Push), sans appli à installer et sans serveur.

Sur iPhone : l'appli ajoutée à l'écran d'accueil (iOS 16.4 ou plus) peut recevoir de vraies notifications, même
fermée. Le téléphone crée lui-même sa paire de clés et son abonnement, puis affiche un code « SIG1.… » que
l'utilisateur colle UNE fois dans le secret GitHub PUSH_IPHONE (PUSH_IPHONE_2, _3 pour d'autres appareils).
Ce code permet seulement d'envoyer des notifications à cet appareil : aucun mot de passe, aucun compte.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import time

PREFIXE = "SIG1."
GARDER = 6 * 3600     # téléphone éteint : combien de secondes le service d'Apple ou de Google garde la notification
JOURNAL: dict = {}   # empreinte -> dernier envoi {date, resultat, code, raison}, publié pour l'appli (diagnostic)


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def empreinte(endpoint: str) -> str:
    """Identifiant court et public d'un appareil (l'appli s'en sert pour dire « cet appareil est enregistré »)."""
    return hashlib.sha256(endpoint.encode()).hexdigest()[:12]


def abonnements(texte: str | None = None) -> list[dict]:
    """Lit les codes « SIG1.… » (séparés par des espaces ou des retours à la ligne). Les codes illisibles sont ignorés."""
    if texte is None:   # un secret par appareil : PUSH_IPHONE, PUSH_IPHONE_2, PUSH_IPHONE_3
        texte = " ".join(os.environ.get(n, "") for n in ("PUSH_IPHONE", "PUSH_IPHONE_2", "PUSH_IPHONE_3"))
    out = []
    for morceau in texte.replace(",", " ").split():
        if not morceau.startswith(PREFIXE):
            continue
        try:
            d = json.loads(_b64(morceau[len(PREFIXE):]))
            if d.get("e", "").startswith("https://") and d.get("p") and d.get("a") and d.get("d"):
                out.append(d)
        except Exception:
            continue
    return out


def _sujet(url: str | None) -> str:
    """Le « sub » VAPID : une adresse https réduite à son nom de domaine (pas d'e-mail personnel)."""
    from urllib.parse import urlparse
    hote = urlparse(url or "").hostname
    return f"https://{hote}" if hote else "https://github.com"


def envoyer(abo: dict, titre: str, corps: str, url: str | None = None, tag: str | None = None,
            sujet: str | None = None, garder: int = GARDER) -> str:
    """Envoie une notification à un appareil. Renvoie "ok", "expire" (abonnement à refaire) ou "erreur".
    Le détail (code de réponse du service d'Apple ou de Google) est gardé dans JOURNAL."""
    res, code, raison = _envoyer(abo, titre, corps, url, tag, sujet, garder)
    JOURNAL[empreinte(abo["e"])] = {"date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "resultat": res,
                                     "code": code, "raison": raison, "titre": titre}
    return res


def _envoyer(abo, titre, corps, url, tag, sujet, garder):
    try:
        from py_vapid import Vapid02
        from pywebpush import WebPushException, webpush
    except ImportError:
        print("  ⚠️ notifications iPhone : module pywebpush absent")
        return "erreur", None, "module absent"
    try:
        r = webpush(subscription_info={"endpoint": abo["e"], "keys": {"p256dh": abo["p"], "auth": abo["a"]}},
                data=json.dumps({"title": titre, "body": corps, "url": url or "./", "tag": tag}, ensure_ascii=False),
                vapid_private_key=Vapid02.from_raw(abo["d"].encode()),   # clé brute en base64url
                # jeton valable 12 h (Apple refuse les jetons trop longs : 24 h est la limite absolue)
                vapid_claims={"sub": _sujet(sujet), "exp": int(time.time()) + 12 * 3600}, ttl=garder,
                headers={"Urgency": "high"}, timeout=15)
        code = getattr(r, "status_code", None)
        print(f"  📱 notification acceptée par le service ({code}) : {titre}")
        return "ok", code, ""
    except WebPushException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        texte = getattr(getattr(e, "response", None), "text", "") or str(e)
        print(f"  ⚠️ notification iPhone refusée ({code}) : {texte[:200]}")
        return ("expire" if code in (404, 410) else "erreur"), code, texte[:200]
    except Exception as e:
        print(f"  ⚠️ notification iPhone impossible : {e}")
        return "erreur", None, str(e)[:200]


def _p(x) -> str:
    if x is None:
        return "–"
    t = f"{x:,.4f}" if abs(x) < 10 else f"{x:,.2f}"
    return t.replace(",", " ").replace(".", ",")


NOMS_TF = {"15m": "15 min", "1h": "1 h", "4h": "4 h", "1d": "1 jour", "rebond": "rebond"}
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _paris(iso: str) -> dt.datetime:
    from zoneinfo import ZoneInfo
    return dt.datetime.fromisoformat(iso).astimezone(ZoneInfo("Europe/Paris"))


def quand(iso: str) -> str:
    """« vendredi 15 h 30 », à l'heure de Paris."""
    d = _paris(iso)
    return f"{JOURS[d.weekday()]} {d.hour} h {d.minute:02d}"


def delai(c: dict) -> str:
    """Un rebond décidé à la clôture se passe jusqu'à l'ouverture suivante de Wall Street."""
    return f"avant {quand(c['jusqua'])}" if c.get("jusqua") else "maintenant"


def rappel(c: dict) -> str:
    """Le deuxième message d'une vente, envoyé le jour même de l'heure limite."""
    d = _paris(c["jusqua"])
    return f"Ferme ton achat au prix du moment, aujourd'hui avant {d.hour} h {d.minute:02d}. Déjà fait ? Ignore ce message."


def phrase(s: str) -> str:
    return s[0].upper() + s[1:]


def message(c: dict) -> tuple[str, str, str] | None:
    """(titre, texte, étiquette) d'une notification pour un changement : nouvel ordre, « sors maintenant », ou son rappel du matin.
    Les autres changements (ordre qui n'est plus proposé…) ne réveillent pas le téléphone."""
    tf = NOMS_TF.get(c["tf"], c["tf"])
    if c.get("vers") in ("ACHAT", "VENTE"):
        verbe = "🟢 ACHETER" if c["vers"] == "ACHAT" else "🔴 VENDRE"
        return (f"{verbe} {c['nom']} · {tf}",
                f"Prix {_p(c['prix'])} · stop {_p(c['stop'])} · objectif {_p(c['tp2'])}. "
                + (f"À passer le plus tôt possible, avant {quand(c['jusqua'])}. " if c.get("jusqua") else "") + "Ouvre l'appli pour la quantité.",
                f"ordre-{c['ticker']}-{c['tf']}")
    if c.get("vers") == "RAPPEL":
        return f"🟡 RAPPEL · vends ton {c['nom']}", rappel(c), f"rappel-{c['ticker']}-{c['tf']}"
    if c.get("vers") == "NEUTRE" and c.get("sortie") is not None and c.get("r") is not None:
        if c.get("motif"):                                  # un rebond : la raison est connue
            return (f"🟡 SORS MAINTENANT · {c['nom']}",
                    f"{phrase(c['motif'])} : ferme ton achat au prix du moment (≈ {_p(c['sortie'])}) {delai(c)}.",
                    f"sortie-{c['ticker']}-{c['tf']}")
        sens = "d'achat" if c["de"] == "ACHAT" else "de vente"
        return (f"🟡 SORS MAINTENANT · {c['nom']}",
                f"Ferme ta position {sens} ({tf}) au prix du moment (≈ {_p(c['sortie'])}). Le signal s'est arrêté.",
                f"sortie-{c['ticker']}-{c['tf']}")
    return None


def notifier(changements: list[dict], url_site: str | None, abos: list[dict] | None = None) -> dict:
    """Envoie chaque nouvel ordre et chaque « sors maintenant » à tous les appareils enregistrés."""
    abos = abonnements() if abos is None else abos
    bilan = {"ok": 0, "expire": set()}
    for c in changements:
        m = message(c)
        if not m:
            continue
        reste = int((dt.datetime.fromisoformat(c["jusqua"]) - dt.datetime.now(dt.timezone.utc)).total_seconds()) if c.get("jusqua") else 0
        garder = reste if c.get("vers") == "RAPPEL" else max(GARDER, reste)       # un rappel n'arrive jamais après l'heure qu'il annonce
        for abo in abos:
            r = envoyer(abo, *m[:2], url=url_site, tag=m[2], sujet=url_site, garder=garder)
            bilan["ok"] += r == "ok"
            if r == "expire":
                bilan["expire"].add(empreinte(abo["e"]))
    return bilan


def bienvenue(abos: list[dict], deja: list[str], url_site: str | None) -> list[str]:
    """Notification d'essai pour chaque appareil qui vient d'être ajouté. Renvoie les empreintes concernées."""
    nouveaux = [a for a in abos if empreinte(a["e"]) not in deja]
    for a in nouveaux:
        envoyer(a, "✅ Notifications activées",
                "Tu seras prévenu ici à chaque nouvel ordre et à chaque « Sors maintenant », même appli fermée.",
                url=url_site, tag="bienvenue", sujet=url_site)
    return [empreinte(a["e"]) for a in nouveaux]


MARQUE_TEST = "/tmp/signaux_push_test_fait"


def essai_demande(abos: list[dict], url_site: str | None) -> bool:
    """Notification d'essai à la demande (relance manuelle avec « test_iphone »), une seule fois par relance."""
    if os.environ.get("PUSH_TEST", "").lower() not in ("true", "1") or os.path.exists(MARQUE_TEST) or not abos:
        return False
    for a in abos:
        envoyer(a, "🔔 Notification d'essai", "Si tu lis ceci, les alertes de trading arrivent bien sur ce téléphone.",
                url=url_site, tag="essai", sujet=url_site)
    open(MARQUE_TEST, "w").close()
    return True
