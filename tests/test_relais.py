"""Les relais publics qui portent la liste chiffrée du téléphone jusqu'au robot : plusieurs à la fois, un seul qui marche suffit."""
import http.server
import json
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from trading import relais

A, B = "sig" + "a" * 40, "sig" + "b" * 40
PAGE = (Path(__file__).parents[1] / "trading" / "modele_site.html").read_text(encoding="utf-8")


# ---------- MQTT 5 lu d'après la norme : tout ce qui s'en écarte arrête l'essai ----------
def entier(b, i):
    n = rang = 0
    while True:
        o = b[i]
        n, rang, i = n | (o & 127) << rang, rang + 7, i + 1
        if not o & 128:
            return n, i


def ecrire(genre, corps):
    n, taille = len(corps), b""
    while True:
        n, o = divmod(n, 128)
        taille += bytes([o | (128 if n else 0)])
        if not n:
            return bytes([genre]) + taille + corps


def decoder(octets):
    out, i = [], 0
    while i < len(octets):
        genre = octets[i]
        n, i = entier(octets, i + 1)
        c, i = octets[i:i + n], i + n
        assert len(c) == n, "paquet coupé"

        def mot(k):
            f = k + 2 + int.from_bytes(c[k:k + 2], "big")
            assert f <= len(c)
            return c[k + 2:f].decode(), f
        if genre == 0x10:
            nom, k = mot(0)
            assert (nom, c[k]) == ("MQTT", 5) and entier(c, k + 4)[0] == 0
            qui, fin = mot(entier(c, k + 4)[1])
            assert fin == len(c) and qui
            out.append({"quoi": "bonjour", "neuf": c[k + 1] == 2, "qui": qui})
        elif genre >> 4 == 3:
            sujet, k = mot(0)
            qualite, numero = genre >> 1 & 3, None
            if qualite:
                numero, k = c[k:k + 2], k + 2
            p, k = entier(c, k)
            props, k = c[k:k + p], k + p
            assert props == b"" or (props[0] == 2 and len(props) == 5)
            out.append({"quoi": "depot", "sujet": sujet, "garde": bool(genre & 1), "qualite": qualite, "numero": numero, "expire": int.from_bytes(props[1:], "big"), "texte": c[k:].decode()})
        elif genre == 0x82:
            p, k = entier(c, 2)
            assert p == 0
            sujets = []
            while k < len(c):
                s, k = mot(k)
                assert c[k] == 0
                sujets.append(s)
                k += 1
            out.append({"quoi": "releve", "numero": c[:2], "sujets": sujets})
        elif genre == 0xE0:
            out.append({"quoi": "au revoir"})
        else:
            raise AssertionError(f"paquet inconnu {genre:#x}")
    return out


class Courtier:
    """Un relais MQTT 5 local. « gardes » : ce qu'il a en réserve ; « bavard » : des propriétés longues, comme les vrais ; « muet » : accepte la connexion et ne répond jamais."""
    def __init__(self, gardes=None, genre="normal"):
        self.gardes, self.genre, self.vus = dict(gardes or {}), genre, []
        self.s = socket.create_server(("127.0.0.1", 0))
        self.adresse = self.s.getsockname()
        threading.Thread(target=self.accueillir, daemon=True).start()

    def accueillir(self):
        while True:
            threading.Thread(target=self.servir, args=(self.s.accept()[0],), daemon=True).start()

    def servir(self, c):
        def lire(n):
            b = b""
            while len(b) < n:
                x = c.recv(n - len(b))
                if not x:
                    raise ConnectionError
                b += x
            return b
        while self.genre == "muet":
            time.sleep(1)
        try:
            while True:
                tete = lire(1)
                while len(tete) < 2 or tete[-1] & 128:
                    tete += lire(1)
                (x,) = decoder(tete + lire(entier(tete, 1)[0]))
                self.vus.append(x)
                props = b"\x1f" + (200).to_bytes(2, "big") + b"x" * 200 if self.genre == "bavard" else b""
                if x["quoi"] == "bonjour":
                    c.sendall(ecrire(0x20, bytes([0, 0x87 if self.genre == "refuse" else 0]) + ecrire(0, props)[1:]))
                elif x["quoi"] == "releve":
                    c.sendall(ecrire(0x90, x["numero"] + ecrire(0, props)[1:] + bytes(len(x["sujets"]))))
                    for s in x["sujets"]:
                        if s in self.gardes:
                            m = self.gardes[s]
                            p = ecrire(0x31, len(s).to_bytes(2, "big") + s.encode() + b"\x05\x02" + (99).to_bytes(4, "big") + (m if isinstance(m, bytes) else m.encode()))
                            for k in range(0, len(p), 7):                # en miettes, comme un réseau lent
                                c.sendall(p[k:k + 7])
        except (ConnectionError, OSError, AssertionError):
            c.close()


class Ntfy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.vus.append(self.path)
        corps = "\n".join(x if isinstance(x, str) else json.dumps(x) for x in self.server.lignes).encode()
        self.send_response(self.server.code)
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *a):
        pass


def ntfy(lignes, code=200):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ntfy)
    s.lignes, s.code, s.vus = lignes, code, []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    s.adresse = f"http://127.0.0.1:{s.server_port}"
    return s


@pytest.fixture
def brancher(monkeypatch):
    """Les vrais échanges, sur des relais locaux : seul le chiffrement de la connexion est retiré."""
    monkeypatch.setattr(relais, "_connexion", lambda hote, port, delai: socket.create_connection((hote, port), delai))

    def faire(https=(), mqtt=()):
        monkeypatch.setattr(relais, "NTFY", tuple(s if isinstance(s, str) else s.adresse for s in https))
        monkeypatch.setattr(relais, "MQTT", tuple(c if isinstance(c, tuple) else c.adresse for c in mqtt))
    return faire


ligne = lambda sujet, texte: {"id": "i", "event": "message", "topic": sujet, "message": texte}


# ---------- la relève ----------
def test_tous_les_relais_sont_releves(brancher):
    a = ntfy([{"event": "open", "topic": A}, ligne(A, "un"), "pas du json", ligne(A, "deux")])
    b, c = Courtier({A: "trois"}), Courtier({A: "quatre é", B: "cinq"}, "bavard")
    brancher([a], [b, c])
    messages, pannes = relais.relever([A, B], 1000)
    assert sorted(messages) == sorted([(A, "un"), (A, "deux"), (A, "trois"), (A, "quatre é"), (B, "cinq")]) and pannes == []
    assert a.vus == [f"/{A},{B}/json?poll=1&since=1000"]
    assert [x["quoi"] for x in b.vus[:2]] == ["bonjour", "releve"] and b.vus[0]["neuf"] and b.vus[1]["sujets"] == [A, B]


def test_un_relais_en_panne_ne_prive_pas_des_autres(brancher, monkeypatch):
    """Catch : ntfy.sh qui refuse les serveurs de GitHub : tes alertes « appli fermée » n'auraient jamais sonné."""
    monkeypatch.setattr(relais, "DELAI", 1.5)
    partis = [socket.create_server(("127.0.0.1", 0)) for _ in range(2)]
    libres = [s.getsockname() for s in partis]
    [s.close() for s in partis]                                          # plus personne à ces adresses
    brancher([ntfy(['{"error":"blocked"}'], 403), f"http://127.0.0.1:{libres[0][1]}"], [Courtier({A: "reçu"}), libres[1], Courtier({A: "x"}, "muet"), Courtier({A: "x"}, "refuse")])
    t0 = time.monotonic()
    messages, pannes = relais.relever([A], 0)
    assert messages == [(A, "reçu")] and len(pannes) == 5 and time.monotonic() - t0 < 4
    assert any("403" in p for p in pannes) and not any(A in p for p in pannes)   # le journal du robot est public : jamais l'adresse secrète


def test_une_boite_vide_ne_ralentit_pas_l_analyse(brancher):
    brancher([ntfy([])], [Courtier(), Courtier({B: "x"})])
    t0 = time.monotonic()
    assert relais.relever([A, B], 0) == ([(B, "x")], []) and time.monotonic() - t0 < 3.5


def test_un_message_geant_ou_illisible_est_laisse(brancher):
    """Catch : n'importe qui peut écrire sur un relais public. Un message énorme ou illisible ne doit rien bloquer."""
    brancher([], [Courtier({A: b"\xff\xfe\x00"}), Courtier({A: "x" * 200_000}), Courtier({A: "bon"})])
    messages, _ = relais.relever([A], 0)
    assert (A, "bon") in messages and all(len(t) < 10_000 for _, t in messages)


# ---------- le téléphone parle la même langue ----------
def test_la_page_et_le_robot_utilisent_les_memes_relais():
    liste = json.loads(re.search(r"const RELAIS = (\[.*?\])", PAGE).group(1))
    hote = lambda u: re.match(r"(?:https|wss)://([^:/]+)", u).group(1)
    assert [u for u in liste if u.startswith("https")] == [f"{u}/" for u in relais.NTFY]
    assert [hote(u) for u in liste if u.startswith("wss")] == [h for h, _ in relais.MQTT]
    assert len(liste) >= 3 and relais.NTFY and relais.MQTT and not any(x in u for u in liste for x in ("ntfy.sh", "emqx"))   # l'un refuse les serveurs de GitHub, l'autre accepte sans garder


@pytest.mark.skipif(not shutil.which("node"), reason="Node absent")
def test_le_depot_du_telephone_suit_la_norme():
    """Bonjour, puis le message : gardé pour le robot, effacé tout seul au bout de 24 heures."""
    bloc = re.search(r"/\* <calculs> \*/(.*?)/\* </calculs> \*/", PAGE, re.S).group(1)
    for texte in ("SIA1.court", "SIA1." + "é" * 60, "SIA1." + "x" * 3500):
        r = subprocess.run(["node", "-e", f'"use strict";{bloc}\nconsole.log(JSON.stringify([[...bonjourMqtt("s12")], [...depotMqtt({json.dumps(A)}, {json.dumps(texte)})]]))'], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        bonjour, depot = (decoder(bytes(x)) for x in json.loads(r.stdout))
        assert bonjour == [{"quoi": "bonjour", "neuf": True, "qui": "s12"}]
        assert depot == [{"quoi": "depot", "sujet": A, "garde": True, "qualite": 1, "numero": b"\x00\x01", "expire": 86400, "texte": texte}]
