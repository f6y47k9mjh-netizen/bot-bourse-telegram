"""Les alertes de bout en bout, comme sur l'iPhone, sur les vrais relais publics : dans l'appli on choisit un prix ; elle chiffre sa liste et la dépose
sur les relais ; le robot la relève, voit le prix touché et envoie la notification ; un faux service de notifications, ici même, la reçoit et la
déchiffre avec les clés du téléphone. Puis chaque relais est essayé seul. Aucun vrai appareil, aucun secret : les clés sont créées pour l'essai.
    python relais.py [webkit|chromium]"""
import base64
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI.parent / "tests")]
import http_ece                                                        # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec               # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat   # noqa: E402
from test_page_navigateur import fabriquer, naviguer                   # noqa: E402

from trading import alertes, push, relais                              # noqa: E402

MOTEUR = sys.argv[1] if len(sys.argv) > 1 else "webkit"
LOCAL = json.loads(os.environ.get("RELAIS_LOCAUX", "null"))             # mise au point sans réseau : {"page": ["ws://…/mqtt"], "robot": [["localhost", 8883]]}
if LOCAL:
    relais.NTFY, relais.MQTT = (), tuple(map(tuple, LOCAL["robot"]))
b64 = lambda x: base64.urlsafe_b64encode(x).decode().rstrip("=")
RECUES, ECHECS = [], []


def dire(ok, quoi, detail=""):
    print(("  ✅ " if ok else "  ❌ ") + quoi + (f" : {detail}" if detail != "" else ""), flush=True)
    if not ok:
        ECHECS.append(quoi)


class Apple(http.server.BaseHTTPRequestHandler):
    """Le service qui livre les notifications sur les téléphones."""
    def do_POST(self):
        RECUES.append(({k.lower(): v for k, v in self.headers.items()}, self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(201)
        self.end_headers()

    def log_message(self, *a):
        pass


def appareil(port):
    """Les clés que crée un téléphone quand on active les notifications."""
    cle, serveur, secret = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    publique = cle.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return cle, secret, {"e": f"http://127.0.0.1:{port}/appareil-{os.urandom(6).hex()}", "p": b64(publique), "a": b64(secret), "d": b64(serveur.private_numbers().private_value.to_bytes(32, "big"))}


VISITE = r"""
const {chromium, devices} = require('playwright');
(async () => {
  const url = process.argv[1], [INFO, LOCAL, SEULS] = %s, R = {erreurs: []}, b = await chromium.launch(), c = await b.newContext({...devices['iPhone 13']});
  await c.addInitScript(info => { localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); localStorage.setItem('pushInfo', JSON.stringify(info)); sessionStorage.setItem('intro', '1');
    const abonne = {getSubscription: async () => ({endpoint: 'x'})}; if (window.ServiceWorkerRegistration) Object.defineProperty(ServiceWorkerRegistration.prototype, 'pushManager', {get: () => abonne, configurable: true}); }, INFO);
  const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); p.on('console', m => m.type() === 'error' && R.erreurs.push(m.text() + ' ' + (m.location().url || '')));
  await p.goto(url); await p.waitForFunction(() => CHARGE); if (LOCAL) await p.evaluate(l => { RELAIS.splice(0, 9, ...l); }, LOCAL.page); await p.waitForTimeout(800); R.etat = await p.evaluate(() => PUSH.etat); R.agent = await p.evaluate(() => navigator.userAgent);
  await p.evaluate(() => ouvrirOutil('alertes')); await p.waitForTimeout(1500);
  const or = await p.evaluate(() => prixActuel('GC=F', '15m')), v = Math.round(or * 1.01 * 10) / 10; await p.fill('#alNombre', String(v).replace('.', ',')); await p.press('#alNombre', 'Enter'); const t0 = Date.now();
  try { await p.waitForFunction(() => { const e = store.get('envoiAlertes', {}); return e.q && !e.rate; }, null, {timeout: 20000}); } catch(e) {}
  R.depose = Date.now() - t0; R.envoi = await p.evaluate(() => store.get('envoiAlertes', {})); R.liste = await p.evaluate(() => alertesPrix()); R.or = or; R.v = v; R.dit = await p.evaluate(() => document.querySelector('#alRobot').innerText);
  // chaque relais, seul : ce que dit le téléphone ; le robot vérifiera ensuite ce qui est vraiment arrivé
  R.seuls = await p.evaluate(abos => Promise.all(RELAIS.map(async (r, i) => { const t = performance.now(); let dit = 'accepté';
    try { await (r.startsWith('ws') ? deposerMqtt : deposerHttp)(r, await sujetRelais(abos[i]), await chiffrer(abos[i], {v: 1, q: 7000 + i, a: [], p: []})); } catch(e) { dit = 'refusé (' + e.message + ')'; } return [r, dit, Math.round(performance.now() - t)]; })), SEULS);
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""

apple = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Apple)
threading.Thread(target=apple.serve_forever, daemon=True).start()
cle, secret, abo = appareil(apple.server_port)
emp = push.empreinte(abo["e"])
seuls = [{**abo, "e": f"{abo['e']}-{k}", "a": b64(os.urandom(16))} for k in range(9)]                       # un appareil imaginaire par relais
print(f"===== alertes de bout en bout, moteur {MOTEUR}, {len(relais.NTFY) + len(relais.MQTT)} relais")
dossier = fabriquer(Path(tempfile.mkdtemp()))
f = dossier / "signaux.json"
d = json.loads(f.read_text(encoding="utf-8"))
d["push"] = {"appareils": [emp], "expires": [], "envois": {}, "alertes": {}}
f.write_text(json.dumps(d), encoding="utf-8")
os.environ["MOTEUR"] = MOTEUR
info = {"code": push.PREFIXE + b64(json.dumps(abo).encode()), "empreinte": emp}
R = naviguer(VISITE % json.dumps([info, LOCAL, seuls]), dossier)
print("  navigateur :", R["agent"])
ailleurs = ("font", "ntfy.", "wss://", "ws://")                         # polices, relais en panne : pas des erreurs de l'appli
dire(R["etat"] == "actif" and [e for e in R["erreurs"] if not any(x in e.lower() for x in ailleurs)] == [], "l'appli s'ouvre sans erreur, notifications actives", R["erreurs"] or R["etat"])
dire(bool(R["envoi"].get("q")) and not R["envoi"].get("rate"), "la liste chiffrée est acceptée", f"en {R['depose']} ms ; l'appli dit « {R['dit']} »")

prix, bougies, url = {"GC=F": R["or"]}, {}, "https://exemple.org/appli/"
t0, etat = time.time(), {}
while time.time() - t0 < 30 and emp not in etat:                       # le robot repasse toutes les 2 minutes ; ici, tout de suite
    etat = alertes.surveiller([abo], etat, prix, bougies, url, int(time.time()))
    time.sleep(1)
dire(emp in etat, "le robot retrouve la liste et la lit", f"{time.time() - t0:.1f} s")
if emp in etat:
    contenu = alertes.dechiffrer(abo, etat[emp]["c"])
    x = R["liste"][0]
    dire([y[:4] for y in contenu["a"]] == [[x["id"], "GC=F", 1, R["v"]]], "c'est exactement l'alerte choisie", contenu["a"])
    dire(RECUES == [], "prix pas encore touché : rien ne sonne")
    prix["GC=F"] = R["v"] + .1
    etat = alertes.surveiller([abo], etat, prix, bougies, url, int(time.time()))
    dire(len(RECUES) == 1, "prix touché : une notification part", len(RECUES))
    if RECUES:
        entetes, corps = RECUES[0]
        m = json.loads(http_ece.decrypt(corps, private_key=cle, auth_secret=secret, version="aes128gcm"))
        dire("prix atteint" in m["title"] and "Or" in m["title"], "le téléphone peut la lire", f"{m['title']} / {m['body']}")
        dire(entetes.get("authorization", "").startswith("vapid ") and entetes.get("urgency") == "high", "elle est signée et urgente")
    etat = alertes.surveiller([abo], etat, prix, bougies, url, int(time.time()))
    dire(len(RECUES) == 1, "au passage suivant, elle ne sonne pas une deuxième fois")
    dire(alertes.pour_la_page(etat)[emp]["faites"] == [x["id"]], "l'appli saura qu'elle a sonné")

# ---------- chaque relais, seul : du téléphone au robot ----------
tous, marchent = [((u,), ()) for u in relais.NTFY] + [((), (m,)) for m in relais.MQTT], 0
for k, ((adresse, dit, ms), (relais.NTFY, relais.MQTT)) in enumerate(zip(R["seuls"], tous)):
    s, t0, lu, pannes = alertes.sujet(seuls[k]), time.time(), None, []
    while time.time() - t0 < 25 and lu is None and dit == "accepté":
        messages, pannes = relais.relever([s], int(time.time()) - 600)
        lu = next((c for x, m in messages if x == s and (c := alertes.dechiffrer(seuls[k], m))), None)
    ok = bool(lu) and lu["q"] == 7000 + k
    marchent += ok
    print(f"  {'✅' if ok else '⚠️ '} {adresse} : téléphone → {dit} en {ms} ms ; robot → {f'relu en {time.time() - t0:.1f} s' if ok else pannes or 'rien reçu'}")
dire(marchent >= min(2, len(tous)), "au moins deux relais marchent de bout en bout", f"{marchent} sur {len(tous)}")
print("=====", "TOUT MARCHE" if not ECHECS else f"ÉCHECS : {ECHECS}")
sys.exit(bool(ECHECS))
