"""Laboratoire : moteur de rejeu réaliste (écarts de prix au-delà du stop, frais, financement de nuit).

Tout est causal : une décision prise à la bougie i n'utilise que des données connues à la clôture de i."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trading import config, donnees, intermarche  # noqa: E402
from trading import indicateurs as ind  # noqa: E402
from trading.robustesse import REGLES_STOP, SORTIES  # noqa: E402
from trading.strategies import STRATEGIES  # noqa: E402

MIN_TF = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}
NOMS_STRAT = list(STRATEGIES)
MODES = {None: 0, "neutre": 1, "inverse": 2}
# Financement de nuit d'un CFD, par jour et en fraction de la position (ordre de grandeur Capital.com, prudent)
FINANCEMENT = {"Crypto": 0.0006}
FIN_DEFAUT = 0.0002


@njit(cache=True)
def rejouer(O, H, L, C, A, P, i, sens, genre, p1, p2, be, mode):
    """Un trade ouvert à la clôture de la bougie i. Renvoie (R brut, bougie de sortie, distance du stop, ouvert ?)."""
    n = len(C)
    e, a = C[i], A[i]
    if genre == 1:
        d0 = max(0, i - int(p1) + 1)
        ext = L[d0:i + 1].min() if sens > 0 else H[d0:i + 1].max()
        d = sens * (e - ext) + 0.25 * a
        d = min(max(d, 0.5 * a), 4.0 * a)
        tp_d = p2 * d
    else:
        d, tp_d = p1 * a, p2 * a
    sl, tp = e - sens * d, e + sens * tp_d
    protege = False
    for k in range(i + 1, n):
        if sens > 0:
            if L[k] <= sl:
                return (min(O[k], sl) - e) / d, k, d, False       # ouverture au-delà du stop : perte plus grande
            if H[k] >= tp:
                return (max(O[k], tp) - e) / d, k, d, False
            if be and not protege and H[k] >= e + d:
                protege, sl = True, e
        else:
            if H[k] >= sl:
                return (e - max(O[k], sl)) / d, k, d, False
            if L[k] <= tp:
                return (e - min(O[k], tp)) / d, k, d, False
            if be and not protege and L[k] <= e - d:
                protege, sl = True, e
        if (mode == 1 and P[k] != sens) or (mode == 2 and P[k] == -sens):
            return sens * (C[k] - e) / d, k, d, False
    return sens * (C[n - 1] - e) / d, n - 1, d, True


@njit(cache=True)
def rejouer_tous(O, H, L, C, A, P, entrees, sens, genre, p1, p2, be, mode):
    m = len(entrees)
    R, K, D, V = np.empty(m), np.empty(m, np.int64), np.empty(m), np.empty(m, np.bool_)
    for j in range(m):
        R[j], K[j], D[j], V[j] = rejouer(O, H, L, C, A, P, entrees[j], sens, genre, p1, p2, be, mode)
    return R, K, D, V


def regle_num(r):
    return (1 if r[0] == "creux" else 0, float(r[1]), float(r[2]), bool(r[3]) if len(r) > 3 else False,
            MODES[r[4]] if len(r) > 4 else 0)


REGLES = [b + (s,) for b in REGLES_STOP for s in (None,) + SORTIES]


class Serie:
    """Une série (marché, échelle) avec les positions des 12 méthodes et de l'ensemble walk-forward."""

    def __init__(self, actif, tf, df):
        self.actif, self.tf = actif, tf
        self.df = df
        self.O, self.H, self.L, self.C = (df[c].to_numpy(float) for c in ("Open", "High", "Low", "Close"))
        self.O = np.where(np.isfinite(self.O), self.O, self.C)
        self.A = np.nan_to_num(ind.atr(df).to_numpy(float), nan=0.0)
        self.n = len(df)
        self.t = df.index.values.astype("datetime64[m]").astype(np.int64) + MIN_TF[tf]     # minute de CLÔTURE
        self.cout = config.cout(actif.ticker)
        self.fin = FINANCEMENT.get(actif.categorie, FIN_DEFAUT)
        self.pos = np.column_stack([f(df).reindex(df.index).fillna(0.0).to_numpy(float) for f in STRATEGIES.values()])
        r = np.r_[0.0, np.diff(self.C) / self.C[:-1]]
        tenue = np.vstack([np.zeros(12), self.pos[:-1]])
        dp = np.abs(np.vstack([tenue[:1], np.diff(tenue, axis=0)]))
        net = tenue * r[:, None] - dp * self.cout
        self.cs, self.cs2 = np.cumsum(net, 0), np.cumsum(net ** 2, 0)
        self.poids_cache = {}
        self.P, self.score = self.ensemble()

    def poids(self, T):
        """Sharpe positif de chaque méthode sur [0, T[ (comme poids_depuis_backtest)."""
        if T < 20:
            return np.zeros(12)
        m = self.cs[T - 1] / T
        v = (self.cs2[T - 1] / T - m ** 2) * T / (T - 1)
        w = np.where(v > 0, m / np.sqrt(np.where(v > 0, v, 1.0)) * np.sqrt(252), 0.0)
        return np.maximum(w, 0.0)

    def ensemble(self, debut=756, pas_min=252, seuil=config.SEUIL_ACHAT):
        s = np.zeros(self.n)
        pas = max(pas_min, (self.n - debut) // 30)
        for d in range(debut, self.n, pas):
            w = self.poids(d)
            if w.sum() > 0:
                s[d:d + pas] = self.pos[d:d + pas] @ w / w.sum()
        return np.where(s > seuil, 1.0, np.where(s < -seuil, -1.0, 0.0)), s

    def entrees(self, P, sens, debut=0):
        e = np.flatnonzero((P == sens) & (np.r_[0.0, P[:-1]] != sens))
        return e[(e >= max(debut, 20)) & (e + 1 < self.n) & (self.A[e] > 0)]

    def trades(self, P, entrees, sens, regle, frais=1.0):
        """R nets (frais aller-retour + financement de nuit), bougie de sortie, trade encore ouvert ?"""
        R, K, D, V = rejouer_tous(self.O, self.H, self.L, self.C, self.A, P, np.asarray(entrees, np.int64), sens,
                                  *regle_num(regle))
        if len(R) == 0:
            return R, K, V
        e = self.C[entrees]
        jours = (self.t[K] - self.t[entrees]) / 1440.0
        return R - frais * (2 * self.cout + self.fin * jours) * e / D, K, V


def charger_tout(sans_reseau=None):
    """{(ticker, tf): df} : prix réels. Cryptos : 15 min sur 3 ans, 1 h et 4 h reconstruites sur la même durée."""
    out = {}
    for a in config.ACTIFS:
        if sans_reseau is not None:
            d15, d1h, d1 = sans_reseau(a)
        else:
            d1 = donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES)
            if a.ticker in donnees.PRODUITS_COINBASE:
                d15 = donnees.charger_crypto(a.ticker, 15, 3 * 365)
                d1h = d15.resample("1h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last",
                                              "Volume": "sum"}).dropna(subset=["Close"])
            else:
                d15 = donnees.charger_intraday(a.ticker, "15m", 59)
                d1h = donnees.charger_intraday(a.ticker, "60m", 729)
        for tf, df in (("15m", d15), ("1h", d1h), ("4h", donnees.en_4h(d1h)), ("1d", d1)):
            df = df.iloc[:-1]            # dernière bougie peut-être pas fermée
            if len(df) > 1000:
                out[(a.ticker, tf)] = df
    return out


def contexte_macro():
    """Tendance dollar / taux et VIX connus la veille, jour par jour (même calcul que intermarche.contexte)."""
    def tendance(s, n):
        m = s.rolling(n, min_periods=n).mean()
        return pd.Series(np.where((s > m) & (m > m.shift(9)), 1, np.where((s < m) & (m < m.shift(9)), -1, 0)), s.index)
    c = {k: donnees.charger(t, s, config.HISTORIQUE_ANNEES)["Close"] for k, (t, s) in config.MACRO.items()}
    d = pd.DataFrame({"d": tendance(c["dollar"], 50), "t": tendance(c["taux10a"], 20), "vix": c["vix"]}).ffill().dropna()
    d.index = d.index + pd.Timedelta(days=1)       # connu seulement le lendemain
    return d


def score_macro(actif, macro, minutes):
    cache = {}
    idx = np.searchsorted(macro.index.values.astype("datetime64[m]").astype(np.int64), minutes, side="right") - 1
    D, T, V = macro["d"].to_numpy(), macro["t"].to_numpy(), macro["vix"].to_numpy()
    out = np.zeros(len(minutes))
    for j, i in enumerate(idx):
        if i < 0:
            continue
        cle = (D[i], T[i], V[i] > 22, V[i] < 16)
        if cle not in cache:
            cache[cle] = intermarche.score(actif.categorie, actif.nom, {"dollar": D[i], "taux": T[i], "vix": V[i]})[0]
        out[j] = cache[cle]
    return out


def bilan(R, t=None):
    """n, réussite, moyenne, total et t de Student sur des totaux hebdomadaires (les trades d'une même semaine ne sont
    pas indépendants : c'est la mesure honnête de la solidité)."""
    R = np.asarray(R, float)
    n = len(R)
    if n == 0:
        return dict(n=0, win=0, moy=0, tot=0, t=0)
    ts = 0.0
    if t is not None and n > 5:
        s = pd.Series(R).groupby(np.asarray(t) // (7 * 1440)).sum()
        sem = s.reindex(range(int(s.index.min()), int(s.index.max()) + 1), fill_value=0.0)
        if len(sem) > 3 and sem.std() > 0:
            ts = sem.mean() / sem.std() * np.sqrt(len(sem))
    return dict(n=n, win=float((R > 0).mean()), moy=float(R.mean()), tot=float(R.sum()), t=float(ts))


def ligne(nom, b):
    return f"{nom:46s} n={b['n']:6d}  gagnants={b['win']*100:5.1f}%  moy={b['moy']:+.3f} R  total={b['tot']:+8.1f} R  t={b['t']:+.2f}"
