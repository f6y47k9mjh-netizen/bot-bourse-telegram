"""Les relais : des boîtes aux lettres publiques et gratuites, sans compte, où le téléphone dépose sa liste chiffrée pour le robot (voir alertes.py).

Aucune n'est garantie : ntfy.sh refuse les serveurs de GitHub, où tourne le robot ; broker.emqx.io accepte un message puis, certains jours, ne le
garde pas. Le téléphone dépose donc partout et le robot relève partout, en même temps : une seule qui marche suffit. La page utilise les mêmes
(« RELAIS » dans modele_site.html), et dit quand le robot n'a rien confirmé. Deux familles :
  - ntfy, en https : garde environ 12 heures tous les messages reçus à une adresse ;
  - MQTT 5 : garde le dernier message reçu à une adresse, aussi longtemps que l'expéditeur le demande (24 heures ici)."""
import json
import queue
import secrets
import socket
import ssl
import threading
import time

import requests

NTFY = ("https://ntfy.hostux.net", "https://ntfy.adminforge.de")
MQTT = (("broker.hivemq.com", 8883),)
DELAI = 8                                        # secondes laissées à chaque relais pour tout faire
CALME = 2                                        # un message gardé arrive juste après l'accord du relais ; au-delà, il n'y en a pas
PLUS_GROS = 65536                                # la liste fait moins de 4 Ko : un paquet géant n'est pas de nous


class Refus(Exception):
    """Réponse négative d'un relais, sans rien de secret dans son texte."""


def relever(sujets: list[str], depuis: int) -> tuple[list[tuple[str, str]], list[str]]:
    """Tous les messages (adresse, texte) gardés par les relais, et les relais en panne. Jamais plus de DELAI + 1 secondes."""
    boites = [(u.split("//")[1], _ntfy, (u, sujets, depuis)) for u in NTFY] + [(f"{h}:{p}", _mqtt, (h, p, sujets)) for h, p in MQTT]
    arrivees = queue.Queue()

    def lire(nom, f, a):
        try:
            arrivees.put((nom, f(*a), None))
        except Exception as e:                   # le journal est public et le texte d'une erreur contient l'adresse secrète : son nom seulement
            arrivees.put((nom, [], str(e) if isinstance(e, Refus) else type(e).__name__))

    for x in boites:
        threading.Thread(target=lire, args=x, daemon=True).start()
    messages, etats, fin = [], {nom: "trop long" for nom, _, _ in boites}, time.monotonic() + DELAI + 1
    for _ in boites:
        try:
            nom, lus, etats[nom] = arrivees.get(timeout=max(0, fin - time.monotonic()))
            messages += lus
        except queue.Empty:
            break
    return messages, [f"{nom} ({panne})" for nom, panne in etats.items() if panne]


# ---------- ntfy ----------
def _ntfy(adresse: str, sujets: list[str], depuis: int) -> list[tuple[str, str]]:
    r = requests.get(f"{adresse}/{','.join(sujets)}/json", params={"poll": 1, "since": depuis}, timeout=DELAI)
    if not r.ok:
        raise Refus(f"répond {r.status_code}")
    out = []
    for ligne in r.text.splitlines():
        try:
            m = json.loads(ligne)
            out.append((m["topic"], m["message"]))
        except (ValueError, KeyError, TypeError):   # ligne de service
            continue
    return out


# ---------- MQTT 5 : juste ce qu'il faut pour demander les messages gardés ----------
def _connexion(hote: str, port: int, delai: float) -> socket.socket:
    return ssl.create_default_context().wrap_socket(socket.create_connection((hote, port), delai), server_hostname=hote)


def _texte(s: str) -> bytes:
    b = s.encode()
    return len(b).to_bytes(2, "big") + b


def _entier(octet) -> int:
    """Un entier à taille variable ; « octet() » donne l'octet suivant."""
    n = rang = 0
    while True:
        o = octet()
        n |= (o & 127) << rang
        if not o & 128:
            return n
        rang += 7
        if rang > 21:
            raise Refus("message illisible")


def _paquet(genre: int, corps: bytes) -> bytes:
    n, taille = len(corps), b""
    while True:
        n, o = divmod(n, 128)
        taille += bytes([o | (128 if n else 0)])
        if not n:
            return bytes([genre]) + taille + corps


def _mqtt(hote: str, port: int, sujets: list[str]) -> list[tuple[str, str]]:
    fin, recus = time.monotonic() + DELAI, {}
    with _connexion(hote, port, DELAI) as s:
        def octets(n):
            b = b""
            while len(b) < n:
                s.settimeout(max(.01, fin - time.monotonic()))
                x = s.recv(n - len(b))
                if not x:
                    raise Refus("coupe la connexion")
                b += x
            return b

        def suivant():
            genre, n = octets(1)[0], _entier(lambda: octets(1)[0])
            if n > PLUS_GROS:
                raise Refus("message géant")
            return genre, octets(n)

        s.sendall(_paquet(0x10, _texte("MQTT") + bytes([5, 2, 0, 60, 0]) + _texte("s" + secrets.token_hex(8))))
        genre, corps = suivant()
        if genre != 0x20 or corps[1]:
            raise Refus("refuse la connexion")
        s.sendall(_paquet(0x82, b"\0\1\0" + b"".join(_texte(x) + b"\0" for x in sujets)))
        accord = False
        while len(recus) < len(sujets):
            try:
                genre, corps = suivant()
            except TimeoutError:
                if accord:                       # rien d'autre en réserve
                    break
                raise
            if genre >> 4 == 9:
                accord, fin = True, min(fin, time.monotonic() + CALME)
            elif genre >> 4 == 3:
                n = 2 + int.from_bytes(corps[:2], "big")
                reste = iter(corps[n + (2 if genre & 6 else 0):])
                for _ in range(_entier(lambda: next(reste))):   # les propriétés du message, dont sa durée de garde
                    next(reste)
                recus[corps[2:n].decode("utf-8", "replace")] = bytes(reste).decode("utf-8", "replace")
        s.sendall(b"\xe0\0")                     # au revoir
    return list(recus.items())
