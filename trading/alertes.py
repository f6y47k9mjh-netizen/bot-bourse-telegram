"""Alertes choisies dans l'appli : elles sonnent sur le téléphone même quand l'appli est fermée.

Le téléphone n'a aucun serveur à qui parler. Il chiffre donc la liste de ce qu'il surveille (alertes de prix, stop et objectif des
trades notés) avec une clé que lui et le robot sont seuls à connaître : elle vient du code « SIG1.… » déjà enregistré pour les
notifications. Il dépose le message sur un relais public (ntfy.sh) à une adresse secrète, tirée de la même clé. À chaque passage, le
robot relève la boîte, compare avec les prix, et envoie la notification. Le relais et le site publié ne voient qu'un message illisible.

La liste (JSON) : {"v": 1, "q": quand, "a": [[id, marché, 1 au-dessus / -1 en dessous, prix, créée le]],
                   "p": [[id, marché, 1 achat / -1 vente, stop, objectif, depuis]], "t": essai demandé le}   (dates en secondes)
"""
import base64
import hashlib
import json
import os
from pathlib import Path

import pandas as pd
import requests

from . import config, push

RELAIS = "https://ntfy.sh"                       # la page utilise la même adresse
PREFIXE = "SIA1."
GARDE_H = 12                                     # le relais garde un message 12 heures
NOMS = {a.ticker: a.nom.split(" (")[0] for a in config.ACTIFS}


# ---------- le message ----------
def _empreinte(usage: str, abo: dict) -> bytes:
    return hashlib.sha256(f"signaux|{usage}|{abo['d']}|{abo['a']}".encode()).digest()


def sujet(abo: dict) -> str:
    """L'adresse secrète de cet appareil sur le relais."""
    return "sig" + _empreinte("sujet", abo).hex()[:40]


def chiffrer(abo: dict, contenu: dict) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = os.urandom(12)
    clair = json.dumps(contenu, ensure_ascii=False, separators=(",", ":")).encode()
    return PREFIXE + base64.urlsafe_b64encode(iv + AESGCM(_empreinte("cle", abo)).encrypt(iv, clair, None)).decode().rstrip("=")


def dechiffrer(abo: dict, message: str) -> dict | None:
    """La liste, ou None si le message ne vient pas de cet appareil ou a été modifié."""
    if not message.startswith(PREFIXE):
        return None
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        m = message[len(PREFIXE):]
        brut = base64.urlsafe_b64decode(m + "=" * (-len(m) % 4))
        contenu = json.loads(AESGCM(_empreinte("cle", abo)).decrypt(brut[:12], brut[12:], None))
        return contenu if isinstance(contenu, dict) and isinstance(contenu.get("q"), int) else None
    except Exception:
        return None


def charger(source: str | None) -> dict:
    """Ce que le robot savait au passage précédent : {appareil: {"q", "c": liste chiffrée, "faites": {id: quand}, "t"}}."""
    try:
        return json.loads((Path(source) / "alertes.json").read_text(encoding="utf-8")) if source else {}
    except (OSError, ValueError):
        return {}


def relever(abos: list[dict], etat: dict, maintenant: int) -> dict:
    """Relève la boîte de chaque appareil : la liste la plus récente remplace la précédente. Relais en panne : on garde la dernière connue."""
    par_sujet = {sujet(a): a for a in abos}
    cles = {s: push.empreinte(a["e"]) for s, a in par_sujet.items()}
    out = {k: etat[k] for k in cles.values() if k in etat}
    if not abos:
        return out
    depuis = max(maintenant - GARDE_H * 3600, min(out.get(k, {}).get("q", 0) for k in cles.values()) - 600)
    try:
        r = requests.get(f"{RELAIS}/{','.join(par_sujet)}/json", params={"poll": 1, "since": depuis}, timeout=10)
        if not r.ok:
            print(f"  ⚠️ alertes de l'appli : le relais répond {r.status_code}")
            return out
        lignes = r.text.splitlines()
    except requests.RequestException as e:
        print(f"  ⚠️ alertes de l'appli : relais injoignable ({type(e).__name__})")
        return out
    for ligne in lignes:
        try:
            m = json.loads(ligne)
            s, texte = m["topic"], m["message"]
        except (ValueError, KeyError, TypeError):
            continue
        contenu = dechiffrer(par_sujet[s], texte) if s in par_sujet else None
        if contenu is None or contenu["q"] <= out.get(cles[s], {}).get("q", 0):   # une liste plus ancienne ne remplace jamais la dernière
            continue
        connus = {x[0] for k in ("a", "p") for x in contenu.get(k) or [] if x}
        ancien = out.get(cles[s], {})
        out[cles[s]] = {**ancien, "q": contenu["q"], "c": texte, "faites": {k: v for k, v in ancien.get("faites", {}).items() if k in connus}}
    return out


# ---------- ce qui est touché ----------
def _bougies_depuis(b: pd.DataFrame | None, quand: int) -> list[tuple[float, float]]:
    """(plus haut, plus bas) des bougies commencées après la création : dans celle en cours à ce moment-là, la pointe a pu avoir lieu avant."""
    if b is None or not len(b):
        return []
    b = b[b.index >= pd.Timestamp(quand, unit="s")]
    return list(zip(b["High"].astype(float), b["Low"].astype(float)))


def touchees(contenu: dict, faites, prix: dict[str, float], bougies: dict[str, pd.DataFrame]) -> list[dict]:
    """Ce qui a été touché depuis la création, y compris entre deux passages."""
    out = []
    for x in contenu.get("a") or []:
        try:
            ident, t, sens, niveau, cree = x
            vus = [(prix[t], prix[t])] + _bougies_depuis(bougies.get(t), cree)
            if ident not in faites and any(h >= niveau if sens > 0 else b <= niveau for h, b in vus):
                out.append({"id": ident, "genre": "prix", "ticker": t, "sens": sens, "niveau": niveau})
        except (ValueError, TypeError, KeyError):
            continue
    for x in contenu.get("p") or []:
        try:
            ident, t, sens, stop, objectif, depuis = x
            if ident in faites:
                continue
            for haut, bas in _bougies_depuis(bougies.get(t), depuis) + [(prix[t], prix[t])]:
                pire, mieux = (bas, haut) if sens > 0 else (haut, bas)
                if stop is not None and sens * (pire - stop) <= 0:
                    genre, niveau = "stop", stop
                elif objectif is not None and sens * (mieux - objectif) >= 0:
                    genre, niveau = "objectif", objectif
                else:
                    continue
                out.append({"id": ident, "genre": genre, "ticker": t, "sens": sens, "niveau": niveau})
                break
        except (ValueError, TypeError, KeyError):
            continue
    return out


def texte(x: dict, prix: float) -> tuple[str, str]:
    """Titre et texte de la notification."""
    nom, trade = NOMS.get(x["ticker"], x["ticker"]), "Ton achat" if x["sens"] > 0 else "Ta vente"
    if x["genre"] == "stop":
        return f"🛑 {nom} : ton stop est touché", f"{trade} a dû se fermer vers {push._p(x['niveau'])}. Vérifie sur Capital.com, puis note-le dans Positions."
    if x["genre"] == "objectif":
        return f"🎯 {nom} : objectif atteint", f"{trade} a touché {push._p(x['niveau'])}. Vérifie sur Capital.com, puis note-le dans Positions."
    return f"🔔 {nom} : prix atteint", f"Passé {'au-dessus' if x['sens'] > 0 else 'en dessous'} de {push._p(x['niveau'])}. Prix du moment : {push._p(prix)}."


def surveiller(abos: list[dict], etat: dict, prix: dict, bougies: dict, url: str | None, maintenant: int) -> dict:
    """Relève les listes, envoie chaque alerte touchée une seule fois à tous les appareils. Rend l'état à garder pour le passage suivant."""
    etat = relever(abos, etat, maintenant)
    listes = [(a, etat[k], dechiffrer(a, etat[k]["c"]) or {}) for a in abos if (k := push.empreinte(a["e"])) in etat]
    envoyer = lambda abo, titre, corps, tag: push.envoyer(abo, titre, corps, url=url, tag=tag, sujet=url)
    sonnees = {}
    for abo, e, contenu in listes:
        for x in touchees(contenu, e["faites"], prix, bougies):
            if x["id"] not in sonnees:           # le même trade noté sur deux appareils ne sonne qu'une fois
                resultats = [envoyer(a, *texte(x, prix[x["ticker"]]), f"alerte-{x['id']}") for a in abos]
                sonnees[x["id"]] = "ok" in resultats
                print(f"  🔔 alerte touchée ({x['genre']}) : {'envoyée' if sonnees[x['id']] else 'pas partie, nouvel essai au prochain passage'}")
            if sonnees[x["id"]]:
                e["faites"] = {**e["faites"], x["id"]: maintenant}
        if contenu.get("t") and contenu["t"] != e.get("t"):
            envoyer(abo, "🔔 Essai réussi", "Tes alertes arrivent bien ici, même quand l'appli est fermée.", "essai-alerte")
            e["t"] = contenu["t"]
    return etat


def pour_la_page(etat: dict) -> dict:
    """Ce que l'appli a besoin de savoir : sa liste est bien arrivée (q), et ce qui a déjà sonné."""
    return {k: {"q": e["q"], "faites": sorted(e["faites"])} for k, e in etat.items()}
