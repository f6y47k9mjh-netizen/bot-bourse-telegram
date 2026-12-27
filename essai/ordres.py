"""Essai provisoire : combien d'ordres donnerait l'appli, règle par règle, et combien rapportent-ils ? Rejeu causal sur de vrais prix.
    python ordres.py [--faux] [plus]        (« plus » : d'autres marchés aussi)"""
import itertools
import pickle
import sys
import time
from math import erf, sqrt
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from commun import MIN_TF, REGLES, Serie, config, contexte_macro, donnees, ind, score_macro

GIGUE = int(next((x[2:] for x in sys.argv if x.startswith("g=")), 0))        # l'historique commence un peu plus tard : les bougies de 4 h et les réapprentissages tombent ailleurs
T = Path("/tmp/essai_ordres")
T.mkdir(exist_ok=True)
MIN_TF["2h"], MIN_TF["30m"] = 120, 30
phi = lambda z: 0.5 * (1 + erf(z / sqrt(2)))
JOUR, SEMAINE = 1440, 7 * 1440
PAS = {"15m": 96, "30m": 48, "1h": 24, "2h": 12, "4h": 6, "1d": 1}        # examen et poids refaits une fois par jour
RANG = {"15m": 0, "30m": 1, "1h": 2, "2h": 3, "4h": 4, "1d": 5}
A = config.Actif
PLUS = [A("GBPUSD=X", "GBP/USD", "Forex", "", ""), A("AUDUSD=X", "AUD/USD", "Forex", "", ""), A("CAD=X", "USD/CAD", "Forex", "", ""), A("CHF=X", "USD/CHF", "Forex", "", ""),
        A("NZDUSD=X", "NZD/USD", "Forex", "", ""), A("EURGBP=X", "EUR/GBP", "Forex", "", ""), A("EURJPY=X", "EUR/JPY", "Forex", "", ""), A("GBPJPY=X", "GBP/JPY", "Forex", "", ""),
        A("EURCHF=X", "EUR/CHF", "Forex", "", ""), A("AUDJPY=X", "AUD/JPY", "Forex", "", ""),
        A("ES=F", "S&P 500 (24 h)", "Indices actions", "", ""), A("NQ=F", "Nasdaq (24 h)", "Indices actions", "", ""), A("YM=F", "Dow Jones", "Indices actions", "", ""),
        A("RTY=F", "Russell 2000", "Indices actions", "", ""), A("NKD=F", "Nikkei (24 h)", "Indices actions", "", ""), A("^N225", "Nikkei", "Indices actions", "", ""),
        A("^FTSE", "FTSE 100", "Indices actions", "", ""), A("^STOXX50E", "Euro Stoxx 50", "Indices actions", "", ""), A("^HSI", "Hong Kong", "Indices actions", "", ""),
        A("^AXJO", "Australie 200", "Indices actions", "", ""), A("^SSMI", "Suisse 20", "Indices actions", "", ""), A("^IBEX", "Espagne 35", "Indices actions", "", ""),
        A("^AEX", "Pays-Bas 25", "Indices actions", "", ""), A("FTSEMIB.MI", "Italie 40", "Indices actions", "", ""),
        A("PA=F", "Palladium", "Métaux précieux", "", ""), A("KC=F", "Café", "Agricole", "", ""), A("CC=F", "Cacao", "Agricole", "", ""), A("SB=F", "Sucre", "Agricole", "", ""),
        A("ZS=F", "Soja", "Agricole", "", ""), A("CT=F", "Coton", "Agricole", "", ""), A("RB=F", "Essence", "Énergie", "", ""), A("HO=F", "Fioul", "Énergie", "", "")]
config.COUTS.update({"GBPUSD=X": .0001, "AUDUSD=X": .0001, "CAD=X": .00015, "CHF=X": .00015, "NZDUSD=X": .0002, "EURGBP=X": .00015, "EURJPY=X": .0001, "GBPJPY=X": .00015,
                     "EURCHF=X": .00015, "AUDJPY=X": .00015, "ES=F": .0001, "NQ=F": .0001, "YM=F": .0001, "RTY=F": .0002, "NKD=F": .0003, "^N225": .0003, "^FTSE": .00015,
                     "^STOXX50E": .0003, "^HSI": .0005, "^AXJO": .0002, "^SSMI": .0003, "^IBEX": .0005, "^AEX": .0003, "FTSEMIB.MI": .0004, "PA=F": .004, "KC=F": .002,
                     "CC=F": .003, "SB=F": .002, "ZS=F": .0015, "CT=F": .0025, "RB=F": .0015, "HO=F": .0015})
TOUS = PLUS if "autres" in sys.argv else list(config.ACTIFS) + (PLUS if "plus" in sys.argv else [])       # « autres » : les marchés qui n'ont servi à aucun choix


def faux(a):
    rng = np.random.default_rng(abs(hash(a.ticker)) % 2 ** 32)

    def f(n, pas):
        c = 100 * np.exp(np.cumsum(rng.normal(0, .003, n)))
        o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * (1 + abs(rng.normal(0, .001, n))), "Low": np.minimum(o, c) * (1 - abs(rng.normal(0, .001, n))), "Close": c, "Volume": 1.},
                            pd.date_range(end="2026-12-21", periods=n, freq=pas))
    return f(6000, "15min"), f(9000, "1h"), f(2500, "1D")


def regrouper(df, regle):
    return df.resample(regle).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])


def charger(a):
    if "--faux" in sys.argv:
        d15, d1h, d1 = faux(a)
    else:
        d1 = donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES)
        if a.ticker in donnees.PRODUITS_COINBASE:
            d15 = donnees.charger_crypto(a.ticker, 15, 3 * 365)
            d1h = regrouper(d15, "1h")
        else:
            d15, d1h = donnees.charger_intraday(a.ticker, "15m", 59), donnees.charger_intraday(a.ticker, "60m", 729)
    d15, d1h, d1 = d15.iloc[GIGUE:], d1h.iloc[GIGUE:], d1.iloc[GIGUE:]
    out = {}
    for tf, d in (("15m", d15), ("1h", d1h), ("4h", donnees.en_4h(d1h)), ("1d", d1)):
        d = d.iloc[:-1]
        if len(d) > 1000:
            out[tf] = d
    return out


class Vue(Serie):
    """Une série avec, en plus, la décision de l'appli à chaque bougie (score avec le contexte, comme trading/moteur.py)."""

    def __init__(self, actif, tf, df, macro):
        super().__init__(actif, tf, df)
        n, pas = self.n, PAS[tf]
        inter = score_macro(actif, macro, self.t) if macro is not None else np.zeros(n)
        self.tech, self.nb = np.zeros(n), np.zeros((n, 2), int)
        for d in range(pas * (300 // pas + 1), n, pas):
            w = self.poids(d)
            if w.sum() > 0:
                b = slice(d, min(n, d + pas))
                self.tech[b] = self.pos[b] @ w / w.sum() * min(1, (w > 0).sum() / 3)
                self.nb[b, 0], self.nb[b, 1] = ((w > 0) & (self.pos[b] > 0)).sum(1), ((w > 0) & (self.pos[b] < 0)).sum(1)
        sc = config.POIDS_TECHNIQUE * self.tech + config.POIDS_INTERMARCHE * inter
        self.dec = np.where(sc >= .30, 1, np.where(sc <= -.30, -1, 0))
        self.sc, self.inter = sc, inter
        ap = pd.Series(self.A / self.C)
        self.vol = (ap > ap.rolling(252).quantile(.9)).to_numpy()
        self.P = self.P.astype(int)
        debut = np.r_[True, self.P[1:] != self.P[:-1]]
        self.age = np.arange(n) - np.maximum.accumulate(np.where(debut, np.arange(n), 0))      # bougies depuis le départ du signal testé
        self.en = {s: self.entrees(self.P, s, 756) for s in (1, -1)}
        self.tr = {s: [self.trades(self.P, self.en[s], s, r)[:2] for r in REGLES] if len(self.en[s]) else None for s in (1, -1)}
        self.ex = {}

    def examen(self, i, sens):
        """robustesse.valider avec ce qui était connu : (réglage, nombre, fiabilité, gains/pertes, moyenne récente, fiabilité récente, moyenne)."""
        t = i // PAS[self.tf] * PAS[self.tf]
        if (t, sens) in self.ex:
            return self.ex[(t, sens)]
        res = None
        if self.tr[sens] is not None:
            best = {False: (None, -np.inf), True: (None, -np.inf)}
            for j, (R, K) in enumerate(self.tr[sens]):
                r = R[K < t]
                d = r[:int(len(r) * 2 / 3)]
                s = REGLES[j][4] is not None
                if len(d) >= 10 and d.mean() > best[s][1]:
                    best[s] = (j, d.mean())
            (jt, st), (js, ss) = best[False], best[True]
            j = js if js is not None and ss > st + .02 else jt
            if j is not None:
                R, K = self.tr[sens][j]
                r = R[K < t]
                n, m, sd = len(r), r.mean(), r.std(ddof=0)
                g, p = r[r > 0].sum(), -r[r <= 0].sum()
                rec = r[-max(5, n // 3):]
                res = (j, n, phi(m / (sd / sqrt(n))) if sd > 0 else 0., g / p if p > 0 else 99., rec.mean(), phi(rec.mean() / (rec.std() / sqrt(len(rec)))) if rec.std() > 0 else 0., m)
        self.ex[(t, sens)] = res
        return res


DESSUS = {"15m": ("1h", "4h", "1d"), "1h": ("4h", "1d"), "4h": ("1d",), "1d": ()}
SIGNES = ("une bougie dans le bon sens", "finit au-delà de la bougie d'avant", "RSI du bon côté, qui accélère", "MACD qui accélère", "bon côté de la MM50", "bon côté de la MM200",
          "4 méthodes d'accord", "l'échelle du dessus d'accord", "dollar et taux d'accord", "les marchés voisins d'accord")          # comptés ensemble : en avoir plusieurs aide-t-il ?
SUIVIS = ("une bougie dans le bon sens", "bougie d'au moins 1 ATR", "finit au-delà de la bougie d'avant", "volume fort dans le bon sens", "RSI du bon côté, qui accélère", "MACD qui accélère",
          "bon côté de la MM200", "l'échelle du dessus d'accord", "les marchés voisins d'accord", "dollar et taux d'accord")
GROUPE = {"Métaux industriels": "Métaux précieux"}
_avis = {}


def voisins(a, tf, t):
    """À chaque instant : marchés de la même famille à l'achat, moins ceux à la vente (même échelle, dernière bougie fermée depuis moins de quatre jours)."""
    if not _avis and (T / "avis.pkl").exists():
        _avis.update(pickle.loads((T / "avis.pkl").read_bytes()))
    famille, signe = lambda x: GROUPE.get(x.categorie, x.categorie), lambda x: -1 if x.ticker == "JPY=X" else 1        # dollar/yen monte quand l'euro/dollar baisse
    out = np.zeros(len(t))
    for x in config.ACTIFS:
        if x.ticker != a.ticker and famille(x) == famille(a) and (x.ticker, tf) in _avis:
            tx, dx = _avis[(x.ticker, tf)]
            k = np.searchsorted(tx, t, side="right") - 1
            out += np.where((k >= 0) & (t - tx[np.maximum(k, 0)] < 4 * JOUR), dx[np.maximum(k, 0)] * signe(x) * signe(a), 0)
    return out


def confirmer(S):
    """Ajoute à chaque série `conf` : nom -> (oui ou non à chaque bougie pour un achat, pour une vente). Tout est connu à la clôture de la bougie."""
    for tf, longues in DESSUS.items():
        if tf not in S:
            continue
        s = S[tf]
        d = pd.DataFrame({"O": s.O, "H": s.H, "L": s.L, "C": s.C, "V": np.nan_to_num(s.df["Volume"].to_numpy(float))})
        A, etendue = np.where(s.A > 0, s.A, np.inf), (d.H - d.L).replace(0, np.nan)
        ema20, mm50, mm200, volume = d.C.ewm(span=20, adjust=False).mean(), d.C.rolling(50).mean(), d.C.rolling(200).mean(), d.V.rolling(20).mean().shift(1)
        macd = d.C.ewm(span=12, adjust=False).mean() - d.C.ewm(span=26, adjust=False).mean()
        autour, force = voisins(s.actif, tf, s.t), ind.adx(d.rename(columns={"O": "Open", "H": "High", "L": "Low", "C": "Close"}), 14)[0]
        elan, rsi = macd - macd.ewm(span=9, adjust=False).mean(), ind.rsi(d.C, 14)
        avis = [S[x].dec[np.maximum(np.searchsorted(S[x].t, s.t, side="right") - 1, 0)] for x in longues if x in S]
        s.conf = {}
        for q, sens in enumerate((1, -1)):
            corps, haut = sens * (d.C - d.O) / A, (d.H if sens > 0 else -d.L)                        # à la vente, tout est lu à l'envers
            bas, ferme, ouvre = (d.L if sens > 0 else -d.H), sens * d.C, sens * d.O
            x = {"une bougie dans le bon sens": corps > 0, "bougie d'au moins 0,5 ATR": corps >= .5, "bougie d'au moins 1 ATR": corps >= 1, "bougie d'au moins 1,5 ATR": corps >= 1.5,
                 "le prix a avancé de 1 ATR en 3 bougies": sens * (d.C - d.C.shift(3)) >= A, "tendance forte (ADX 25)": force >= 25,
                 "finit au-delà de la bougie d'avant": ferme > haut.shift(1), "deux bougies de suite": (corps > 0) & (corps.shift(1) > 0),
                 "longue mèche de rejet": (np.minimum(ouvre, ferme) - bas >= .5 * etendue) & (ferme - bas >= .6 * etendue),
                 "avale la bougie d'avant": (corps > 0) & (corps.shift(1) < 0) & (ferme >= ouvre.shift(1)) & (ouvre <= ferme.shift(1)),
                 "casse les 20 dernières bougies": ferme > haut.rolling(20).max().shift(1),
                 "repli puis reprise": (bas.rolling(3).min() <= sens * ema20) & (ferme > sens * ema20) & (corps > 0),
                 "volume fort dans le bon sens": (volume > 0) & (d.V >= 1.5 * volume) & (corps > 0),
                 "RSI du bon côté, qui accélère": (sens * (rsi - 50) > 0) & (sens * rsi.diff() > 0), "MACD qui accélère": (sens * elan > 0) & (sens * elan.diff() > 0),
                 "bon côté de la MM50": ferme > sens * mm50, "bon côté de la MM200": ferme > sens * mm200,
                 **{f"{m} méthodes d'accord": pd.Series(s.nb[:, q] >= m) for m in (3, 4, 5)}, "score d'au moins 0,45": pd.Series(sens * s.sc >= .45), "score d'au moins 0,6": pd.Series(sens * s.sc >= .6),
                 "l'échelle du dessus d'accord": pd.Series(avis[0] == sens if avis else np.zeros(s.n, bool)),
                 "toutes les échelles du dessus d'accord": pd.Series(np.all([v == sens for v in avis], axis=0) if avis else np.zeros(s.n, bool)),
                 "dollar et taux d'accord": pd.Series(sens * s.inter > 0), "les marchés voisins d'accord": pd.Series(sens * autour > 0)}
            nombre = sum(x[k].fillna(False).astype(int) for k in SIGNES)
            x.update({"au moins 5 signes sur 10": nombre >= 5, "au moins 7 signes sur 10": nombre >= 7})
            for nom, v in x.items():
                s.conf.setdefault(nom, []).append(v.fillna(False).to_numpy(bool))
    return S


def preparer(arg):
    a, macro = arg
    try:
        dfs = pickle.loads((T / f"prix_{a.ticker}.pkl").read_bytes())
        S = {tf: Vue(a, tf, d, macro) for tf, d in dfs.items()}
        (T / f"vue_{a.ticker}.pkl").write_bytes(pickle.dumps(S))
        return a.ticker, {tf: (s.n, str(s.df.index[0])[:10], str(s.df.index[-1])[:16]) for tf, s in S.items()}, {(a.ticker, tf): (s.t, s.dec) for tf, s in S.items()}
    except Exception as e:
        return a.ticker, repr(e), {}


BASE = dict(mode="appli", tfs=("15m", "1h", "4h"), pro=.95, pf=1.4, n=20, pro15=.97, n15=30, vol=True, contre=True, pause=True, methodes=2, un=True, verrou=True, btc=True, recent=True, retard=0, conf=None)
_btc = {}


def simuler(a, S, cfg, jours):
    """Un marché, bougie après bougie, toutes échelles ensemble, avec les règles de l'appli."""
    c = {**BASE, **cfg}
    fin = max(s.t[-1] for s in S.values())
    debut = fin - jours * JOUR
    tests = c["mode"] != "appli"
    dec = {tf: (s.P if tests else s.dec) for tf, s in S.items()}
    ev = []
    for tf in c["tfs"]:
        if tf not in S:
            continue
        s = S[tf]
        i0 = max(np.searchsorted(s.t, debut), 760)
        ev += [(int(s.t[i]), RANG[tf], tf, int(i)) for i in range(i0, s.n - 1)]
    ev.sort()
    occupe, verrous, passe, ordres = -1, {}, {}, []
    for t, groupe in itertools.groupby(ev, key=lambda x: x[0]):
        cand = []
        for _, _, tf, i in groupe:
            s, d = S[tf], int(dec[tf][i])
            v = verrous.get(tf)
            if v and d != v[0] and t >= v[1] + 4 * MIN_TF[tf]:
                del verrous[tf]
                v = None
            if d == 0 or not s.A[i] > 0 or (c["verrou"] and v and v[0] == d):
                continue
            if tests and s.age[i] > c["retard"]:
                continue
            if c["mode"] == "appli_frais" and s.age[i] > c["retard"]:
                continue
            if c["un"] and occupe > t:
                continue
            if c["conf"] is not None and not s.conf[c["conf"]][0 if d > 0 else 1][i]:
                continue
            if s.nb[i, 0 if d > 0 else 1] < c["methodes"] or (c["vol"] and s.vol[i]):
                continue
            if c["contre"] and any(int(dec[x][k]) == -d for x, q in S.items() if RANG[x] > RANG[tf] and x in ("1h", "4h", "1d") for k in [np.searchsorted(q.t, t, side="right") - 1] if k >= 0):
                continue
            if c["btc"] and a.categorie == "Crypto" and a.ticker != "BTC-USD" and _btc:
                q = _btc.get(tf)
                k = np.searchsorted(q.t, t, side="right") - 1 if q is not None else -1
                if k >= 0 and int((q.P if tests else q.dec)[k]) == -d:
                    continue
            e = s.examen(i, d)
            if e is None:
                continue
            j, n, pro, pf, rec, prec, moy = e
            court = tf in ("15m", "30m")
            if n < (c["n15"] if court else c["n"]) or pro < (c["pro15"] if court else c["pro"]) or pf < c["pf"] or (c["recent"] and rec <= 0):
                continue
            if c["pause"]:
                h = [x for x in passe.get((tf, d), []) if x[0] <= t and x[2] >= t - 14 * JOUR]
                if (len(h) >= 4 and sum(x[1] for x in h) <= -2) or (len(h) >= 2 and h[-1][1] < 0 and h[-2][1] < 0):
                    continue
            cand.append((pro, tf, i, d, e))
        if not cand:
            continue
        cand.sort(key=lambda x: -x[0])
        for pro, tf, i, d, e in (cand[:1] if c["un"] else cand):
            s = S[tf]
            R, K, V = s.trades(s.P, [i], d, REGLES[e[0]])
            sortie = int(s.t[K[0]])
            pleine = pro >= .97 and e[5] >= .75 and tf not in ("15m", "30m")
            ordres.append((a.ticker, a.categorie, tf, d, t, sortie, float(R[0]), bool(V[0]), pro, e[3], e[1], e[5], int(s.age[i]), int(s.P[i] == d), 1. if pleine else .5, bool(s.vol[i]), int(s.nb[i, 0 if d > 0 else 1]),
                           sum(int(s.conf[k][0 if d > 0 else 1][i]) for k in SIGNES), *(bool(s.conf[k][0 if d > 0 else 1][i]) for k in SUIVIS)))
            occupe = max(occupe, sortie)
            verrous[tf] = (d, sortie)
            passe.setdefault((tf, d), []).append((sortie, float(R[0]), t))
    return ordres


COL = ["ticker", "cat", "tf", "sens", "t", "sortie", "R", "ouvert", "pro", "pf", "n", "prec", "age", "accord", "mise", "vol", "methodes", "signes", *SUIVIS]


def un_marche(arg):
    a, variantes, jours = arg
    f = T / f"vue_{a.ticker}.pkl"
    if not f.exists():
        return {}
    S = confirmer(pickle.loads(f.read_bytes()))
    if a.categorie == "Crypto" and not _btc and (T / "vue_BTC-USD.pkl").exists():
        _btc.update(pickle.loads((T / "vue_BTC-USD.pkl").read_bytes()))
    return {nom: simuler(a, S, cfg, jours) for nom, cfg in variantes.items()}


def bilan(d, jours, nom):
    if not len(d):
        return f"{nom:58s} aucun ordre"
    d = d.sort_values("t")
    s = d.groupby(d.t // SEMAINE).R.sum()
    s = s.reindex(range(int(s.index.min()), int(s.index.max()) + 1), fill_value=0.)
    ts = s.mean() / s.std() * sqrt(len(s)) if len(s) > 3 and s.std() > 0 else 0
    cum = d.sort_values("sortie").R.cumsum()
    baisse = float((cum - cum.cummax().clip(lower=0)).min())
    m = d.t.max() - (d.t.max() - d.t.min()) / 2
    a, b = d[d.t < m].R, d[d.t >= m].R
    return (f"{nom:58s} n={len(d):4d} {len(d) / jours * 7:5.2f}/sem  gagnants={100 * (d.R > 0).mean():3.0f}%  moy={d.R.mean():+.3f} [{a.mean() if len(a) else 0:+.2f}|{b.mean() if len(b) else 0:+.2f}]"
            f"  total={d.R.sum():+7.1f} R  t={ts:+.2f}  pire creux={baisse:+.0f} R  à la mise={(d.R * d.mise).sum():+.1f}")


if __name__ == "__main__":
    t0 = time.time()
    macro = None if "--faux" in sys.argv else contexte_macro()
    for a in TOUS:
        if not (T / f"prix_{a.ticker}.pkl").exists():
            (T / f"prix_{a.ticker}.pkl").write_bytes(pickle.dumps(charger(a)))
    print(f"prix en {time.time() - t0:.0f} s", flush=True)
    with Pool(4) as p:
        avis = {}
        for tk, n, v in p.imap_unordered(preparer, [(a, macro) for a in sorted(TOUS, key=lambda a: a.categorie != "Crypto")], chunksize=1):
            print("  ", tk, n, flush=True)
            avis.update(v)
        (T / "avis.pkl").write_bytes(pickle.dumps(avis))
    print(f"séries prêtes en {time.time() - t0:.0f} s", flush=True)
    import assouplir
    assouplir.lancer(TOUS, t0)
