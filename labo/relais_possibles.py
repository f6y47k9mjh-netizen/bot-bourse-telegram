"""Quels relais publics et gratuits répondent, depuis un serveur de GitHub (le robot) et depuis un navigateur (le téléphone) ?
Dépose un texte sans intérêt à une adresse tirée au hasard, puis le relit. Aucun secret, aucun compte.
    python relais_possibles.py"""
import json
import os
import secrets
import socket
import ssl
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import requests

NTFY = ["ntfy.sh", "ntfy.adminforge.de", "ntfy.envs.net", "ntfy.hostux.net", "ntfy.tedomum.net", "ntfy.jae.fi", "ntfy.mzte.de"]
MQTT = [("broker.hivemq.com", 8883, "wss://broker.hivemq.com:8884/mqtt"), ("broker.emqx.io", 8883, "wss://broker.emqx.io:8084/mqtt"),
        ("test.mosquitto.org", 8886, "wss://test.mosquitto.org:8081/mqtt"), ("mqtt.eclipseprojects.io", 8883, "wss://mqtt.eclipseprojects.io:443/mqtt")]
TEXTE = "SIA1." + secrets.token_urlsafe(260)
SUJET = "sig" + secrets.token_hex(20)


def essayer(f, *a):
    t = time.time()
    try:
        r = f(*a)
    except Exception as e:
        r = f"{type(e).__name__} : {str(e)[:260]}"
    return r, round(time.time() - t, 1)


# ---------- les relais ntfy ----------
def ntfy(hote):
    r = requests.post(f"https://{hote}/{SUJET}", data=TEXTE.encode(), headers={"Origin": "https://example.com", "Content-Type": "text/plain;charset=UTF-8"}, timeout=12)
    ligne = f"dépôt {r.status_code}, cors {r.headers.get('access-control-allow-origin')}, serveur {r.headers.get('server')}"
    if not r.ok:
        return ligne + " " + r.text[:160].replace("\n", " ")
    x = requests.get(f"https://{hote}/{SUJET}/json", params={"poll": 1, "since": int(time.time()) - 600}, timeout=12)
    lus = [json.loads(l).get("message") for l in x.text.splitlines() if l.strip()] if x.ok else []
    return ligne + f", relu {x.status_code} {'IDENTIQUE' if TEXTE in lus else lus[:1]}"


# ---------- MQTT, écrit à la main : CONNECT, PUBLISH gardé, puis SUBSCRIBE dans une autre connexion ----------
chaine = lambda s: len(s.encode()).to_bytes(2, "big") + s.encode()


def paquet(genre, corps):
    n, taille = len(corps), b""
    while True:
        n, o = divmod(n, 128)
        taille += bytes([o | (128 if n else 0)])
        if not n:
            return bytes([genre]) + taille + corps


def recevoir(s):
    def lire(n):
        b = b""
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x:
                raise ConnectionError("fermé")
            b += x
        return b
    genre, n, k = lire(1)[0], 0, 0
    while True:
        o = lire(1)[0]
        n |= (o & 127) << (7 * k)
        k += 1
        if not o & 128:
            return genre, lire(n)


def connexion(hote, port):
    s = ssl.create_default_context().wrap_socket(socket.create_connection((hote, port), 8), server_hostname=hote)
    s.settimeout(8)
    s.sendall(paquet(0x10, chaine("MQTT") + bytes([4, 2, 0, 30]) + chaine("s" + secrets.token_hex(8))))
    genre, corps = recevoir(s)
    assert genre == 0x20 and corps[1] == 0, (genre, corps)
    return s


def lire_mqtt(hote, port, sujet):
    s = connexion(hote, port)
    s.sendall(paquet(0x82, b"\x00\x01" + chaine(sujet) + b"\x00"))
    t0 = time.time()
    try:
        while time.time() - t0 < 5:
            genre, corps = recevoir(s)
            if genre >> 4 == 3:
                n = int.from_bytes(corps[:2], "big")
                return corps[2 + n + (2 if genre & 6 else 0):].decode()
    except (TimeoutError, socket.timeout):
        pass
    finally:
        s.close()
    return None


def mqtt(hote, port, _):
    s = connexion(hote, port)
    s.sendall(paquet(0x33, chaine(SUJET) + b"\x00\x01" + TEXTE.encode()))
    genre, _c = recevoir(s)
    s.close()
    time.sleep(1)
    x = lire_mqtt(hote, port, SUJET)
    return f"accepté {genre == 0x40}, relu ailleurs : {'IDENTIQUE' if x == TEXTE else x}"


# ---------- depuis un navigateur ----------
PAGE = r"""
const pw = require('playwright'), http = require('http');
(async () => {
  const [moteur, ntfy, mqtt, sujet, texte] = JSON.parse(process.argv[1]), s = http.createServer((q, r) => { r.setHeader('content-type', 'text/html'); r.end('<p>essai</p>'); }).listen(0, '127.0.0.1'); await new Promise(r => s.on('listening', r));
  const b = await pw[moteur].launch(), p = await b.newPage(); await p.goto(`http://127.0.0.1:${s.address().port}/`);
  const R = await p.evaluate(async ([ntfy, mqtt, sujet, texte]) => {
    const mqttJs = (adresse, sujet, texte) => new Promise((ok, non) => {
      const enc = new TextEncoder(), chaine = s => { const b = enc.encode(s); return [b.length >> 8, b.length & 255, ...b]; };
      const paquet = (genre, corps) => { const n = []; let l = corps.length; do { const o = l % 128; l = Math.floor(l / 128); n.push(l ? o | 128 : o); } while (l); return new Uint8Array([genre, ...n, ...corps]); };
      const w = new WebSocket(adresse, 'mqtt'), fin = setTimeout(() => { non(new Error('délai')); w.close(); }, 10000); w.binaryType = 'arraybuffer';
      w.onopen = () => w.send(paquet(0x10, [...chaine('MQTT'), 4, 2, 0, 30, ...chaine('s' + Math.random().toString(36).slice(2, 14))]));
      w.onmessage = e => { const d = new Uint8Array(e.data); if (d[0] === 0x20) d[3] === 0 ? w.send(paquet(0x33, [...chaine(sujet), 0, 1, ...enc.encode(texte)])) : non(new Error('refus ' + d[3])); else if (d[0] === 0x40) { clearTimeout(fin); ok('accepté'); w.close(); } };
      w.onerror = () => { clearTimeout(fin); non(new Error('connexion refusée')); }; });
    const essai = async f => { const t = performance.now(); let r; try { r = await f(); } catch (e) { r = 'ÉCHEC ' + e.message; } return r + ' en ' + Math.round(performance.now() - t) + ' ms'; };
    const l = [...ntfy.map(h => [h, () => fetch(`https://${h}/${sujet}`, {method: 'POST', body: texte}).then(r => r.status)]), ...mqtt.map(m => [m, () => mqttJs(m, sujet, texte)])];
    return Promise.all(l.map(async ([n, f]) => [n, await essai(f)]));
  }, [ntfy, mqtt, sujet, texte]);
  console.log(JSON.stringify(R)); await b.close(); s.close(); process.exit(0);
})().catch(e => { console.log(JSON.stringify([['panne', String(e).slice(0, 300)]])); process.exit(0); });
"""


def navigateur(moteur):
    sujet = SUJET[:-1] + moteur[0]
    r = subprocess.run(["node", "-e", PAGE, json.dumps([moteur, NTFY, [m[2] for m in MQTT], sujet, TEXTE])], capture_output=True, text=True, timeout=90)
    lignes = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else [["panne", r.stderr[-300:]]]
    relus = {f"wss {h}": essayer(lire_mqtt, h, p, sujet)[0] == TEXTE for h, p, _ in MQTT}
    return lignes, relus


if __name__ == "__main__":
    print("===== serveur", essayer(lambda: requests.get("https://api.github.com/zen", timeout=8).status_code), os.environ.get("RUNNER_NAME", ""))
    with ThreadPoolExecutor(12) as pool:
        a = [(h, pool.submit(essayer, ntfy, h)) for h in NTFY]
        b = [(m[0], pool.submit(essayer, mqtt, *m)) for m in MQTT]
        c = [(m, pool.submit(essayer, navigateur, m)) for m in ("webkit", "chromium")]
        for h, x in a + b:
            print(f"@@ {h:26s} {x.result()[1]:5.1f} s  {x.result()[0]}")
        for m, x in c:
            r = x.result()[0]
            if isinstance(r, str):
                print(f"@@ {m} : {r}")
                continue
            for n, y in r[0]:
                print(f"@@ {m:9s} {n:42s} {y}")
            print(f"@@ {m:9s} déposé par le navigateur, relu par le robot : {r[1]}")
    for x in (["--http2"], ["--http1.1"], ["-4"], ["-6"]):
        r = subprocess.run(["curl", "-sS", "-m", "12", *x, "-o", "/dev/null", "-w", "%{http_code} v%{http_version} %{remote_ip} %{time_total}s", "https://ntfy.sh/v1/health"], capture_output=True, text=True)
        print("@@ curl", " ".join(x), "ntfy.sh/v1/health :", r.stdout, r.stderr.strip()[:200])
