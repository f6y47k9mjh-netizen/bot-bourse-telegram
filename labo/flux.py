"""Vérifie que la page peut recevoir les prix en direct : ouverture depuis une autre adresse (en-tête Origin), format des messages, cadence."""
import base64
import collections
import json
import struct
import time
import urllib.request

from websockets.sync.client import connect

ORIGINE = "https://example.com"
TICKERS = ["GC=F", "SI=F", "PL=F", "HG=F", "GDX", "CL=F", "^GSPC", "^NDX", "^GDAXI", "^FCHI", "EURUSD=X", "JPY=X", "BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD", "NVDA", "AMZN", "MU"]


def decoder(b):
    """Petit lecteur protobuf : {numéro de champ: valeur}."""
    i, out = 0, {}
    def varint():
        nonlocal i
        x = s = 0
        while True:
            o = b[i]; i += 1
            x |= (o & 127) << s; s += 7
            if o < 128:
                return x
    while i < len(b):
        cle = varint()
        n, genre = cle >> 3, cle & 7
        if genre == 0:
            out[n] = varint()
        elif genre == 5:
            out[n] = struct.unpack("<f", b[i:i + 4])[0]; i += 4
        elif genre == 1:
            out[n] = struct.unpack("<d", b[i:i + 8])[0]; i += 8
        elif genre == 2:
            l = varint(); out[n] = b[i:i + l].decode("utf-8", "replace"); i += l
        else:
            break
    return out


def essai(url, abonnement, lire, duree=25):
    print("=====", url)
    try:
        with connect(url, origin=ORIGINE, open_timeout=15) as ws:
            print("ouvert ; en-têtes :", dict(ws.response.headers))
            ws.send(json.dumps(abonnement))
            t0, vus, n = time.time(), {}, collections.Counter()
            while time.time() - t0 < duree:
                try:
                    m = ws.recv(timeout=5)
                except TimeoutError:
                    continue
                if sum(n.values()) < 3:
                    print("brut :", str(m)[:400])
                x = lire(m)
                if x:
                    n[x[0]] += 1
                    vus[x[0]] = x[1:]
            print("messages par marché :", dict(n))
            for k, v in vus.items():
                print("  ", k, v)
    except Exception as e:
        print("ÉCHEC", type(e).__name__, e)


def yahoo(m):
    j = json.loads(m) if m.startswith("{") else {"message": m}
    if "message" not in j:
        return None
    x = decoder(base64.b64decode(j["message"]))
    t = x.get(3, 0)
    t = (t >> 1) ^ -(t & 1)
    return x.get(1), round(x.get(2, 0), 5), f"retard {time.time() - t / 1000:.0f} s", {k: v for k, v in x.items() if k not in (1, 2, 3)}


def coinbase(m):
    j = json.loads(m)
    return (j["product_id"], j["price"], j.get("open_24h"), j.get("time")) if j.get("type") == "ticker" else None


essai("wss://streamer.finance.yahoo.com/?version=2", {"subscribe": TICKERS}, yahoo)
essai("wss://ws-feed.exchange.coinbase.com", {"type": "subscribe", "product_ids": ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD"], "channels": ["ticker_batch"]}, coinbase, 12)
r = urllib.request.Request("https://api.exchange.coinbase.com/products/BTC-USD/ticker", headers={"Origin": ORIGINE, "User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(r, timeout=15) as f:
    print("REST Coinbase :", f.status, f.headers.get("Access-Control-Allow-Origin"), f.read()[:200])
