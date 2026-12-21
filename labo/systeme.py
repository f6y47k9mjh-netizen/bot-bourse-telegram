"""Laboratoire 3 : essayer de CASSER la piste « cassure journalière + stop suiveur, achats seulement », puis juger le système
complet en portefeuille (entrée au prix d'ouverture SUIVANT, écarts au-delà du stop, frais, financement de nuit)."""
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd
from numba import njit

from commun import FIN_DEFAUT, FINANCEMENT, MIN_TF, REGLES, Serie, bilan, charger_tout, config, ind, ligne
from simuler import porte

INF = 1e9


@njit(cache=True)
def suivre(O, H, L, C, A, ent, sor, sens, k_sl, k_tp, trail, fixe, tmax, passe):
    """Entrée à l'ouverture SUIVANTE. trail : distance du stop suiveur en ATR ; fixe : distance figée à l'entrée (stop
    suiveur natif du courtier) ou ajustée chaque jour à l'agitation. passe : une position à la fois."""
    n = len(C)
    I, K, R, D = np.empty(n, np.int64), np.empty(n, np.int64), np.empty(n), np.empty(n)
    m = i = 0
    while i < n - 2:
        if not ent[i] or not A[i] > 0:
            i += 1
            continue
        e, d = O[i + 1], k_sl * A[i]
        sl, tp, ext = e - sens * d, e + sens * k_tp * A[i], e
        k = i + 1
        while True:
            if sens > 0:
                if L[k] <= sl:
                    r = (min(O[k], sl) - e) / d
                    break
                if H[k] >= tp:
                    r = (max(O[k], tp) - e) / d
                    break
                ext = max(ext, H[k])
            else:
                if H[k] >= sl:
                    r = (e - max(O[k], sl)) / d
                    break
                if L[k] <= tp:
                    r = (e - min(O[k], tp)) / d
                    break
                ext = min(ext, L[k])
            if sor[k] or k - i >= tmax or k == n - 1:
                r = sens * (C[k] - e) / d
                break
            if trail > 0:
                s2 = ext - sens * trail * (A[i] if fixe else A[k])
                sl = max(sl, s2) if sens > 0 else min(sl, s2)
            k += 1
        I[m], K[m], R[m], D[m] = i, k, r, d
        m += 1
        i = k if passe else i + 1
    return I[:m], K[:m], R[:m], D[:m]


def prep(tk, tf, df):
    a = next(x for x in config.ACTIFS if x.ticker == tk)
    O, H, L, C = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    O = np.where(np.isfinite(O) & (O > 0), O, C)
    return a, O, H, L, C, np.nan_to_num(ind.atr(df).to_numpy(float)), df.index.values.astype("datetime64[m]").astype(np.int64) + MIN_TF[tf]


def executer(tk, tf, df, ent, sor, sens, ks, kt, tr, fixe, tm, nom, frais=1.0):
    a, O, H, L, C, A, t = prep(tk, tf, df)
    ent = ent.fillna(False).to_numpy(bool).copy()
    ent[:260] = False
    I, K, R, D = suivre(O, H, L, C, A, ent, sor.fillna(False).to_numpy(bool), sens, float(ks), float(kt), float(tr), fixe, int(tm), True)
    if not len(I):
        return None
    e = O[I + 1]
    R = R - frais * (2 * config.cout(tk) + FINANCEMENT.get(a.categorie, FIN_DEFAUT) * (t[K] - t[I]) / 1440) * e / D
    return pd.DataFrame({"nom": nom, "tf": tf, "cat": a.categorie, "ticker": tk, "sens": sens, "t": t[I], "sortie": t[K], "R": R,
                         "x": (t[I] - t[260]) / (t[-1] - t[260]), "risque": D / e})


croise = lambda x: x & ~x.shift(1, fill_value=False)


def grille(arg):
    tk, df = arg
    c, h, l = df["Close"], df["High"], df["Low"]
    non, m200 = pd.Series(False, df.index), c.rolling(200).mean()
    out = []
    for n in (10, 20, 30, 55, 100):
        e = croise(c > h.rolling(n).max().shift(1))
        for k in (2, 3, 4, 5):
            out.append(executer(tk, "1d", df, e, non, 1, k, INF, k, True, INF, f"C{n:03d} S{k}"))
        out.append(executer(tk, "1d", df, e, non, 1, 3, INF, 3, False, INF, f"C{n:03d} S3 ajusté"))
        out.append(executer(tk, "1d", df, e & (c > m200), non, 1, 3, INF, 3, True, INF, f"C{n:03d} S3 >MM200"))
        for tp in (3, 6, 9):
            out.append(executer(tk, "1d", df, e, non, 1, 3, tp, 0, True, INF, f"C{n:03d} stop 3 objectif {tp}"))
        out.append(executer(tk, "1d", df, e, non, 1, 3, INF, 3, True, INF, f"C{n:03d} S3 frais x2", 2.0))
    # témoin : entrées au hasard, même gestion (sépare l'avantage du signal de la simple hausse des marchés)
    rng = np.random.default_rng(abs(hash(tk)) % 2 ** 32)
    for g in range(20):
        out.append(executer(tk, "1d", df, pd.Series(rng.random(len(df)) < .04, df.index), non, 1, 3, INF, 3, True, INF, "HASARD S3"))
    r2, m5 = ind.rsi(c, 2), c.rolling(5).mean()
    for s in (5, 10, 15):
        out.append(executer(tk, "1d", df, (r2 < s) & (c > m200), c > m5, 1, 3, INF, 0, True, 10, f"creux RSI2<{s}"))
    b3 = (c < c.shift(1)) & (c.shift(1) < c.shift(2)) & (c.shift(2) < c.shift(3))
    out.append(executer(tk, "1d", df, b3 & (c > m200), c > c.shift(1), 1, 3, INF, 0, True, 5, "creux 3 baisses"))
    return pd.concat([x for x in out if x is not None])


def court(arg):
    """Court terme aligné sur les tests (V1), entrée à l'ouverture suivante, achats et ventes."""
    tk, tf, df = arg
    a = next(x for x in config.ACTIFS if x.ticker == tk)
    s = Serie(a, tf, df)
    T0, pas, out = s.n // 2, {"15m": 96, "1h": 24, "4h": 6}[tf], []
    c1 = pd.Series(s.C)
    for sens in (1, -1):
        en = s.entrees(s.P, sens, 756)
        if not len(en):
            continue
        tr = [s.trades(s.P, en, sens, r) for r in REGLES]
        cache = {}
        for x, i in enumerate(en):
            if i < T0:
                continue
            T = i // pas * pas
            if T not in cache:
                cache[T] = porte(tr, T, tf)
            e = cache[T]
            if e is None:
                continue
            R, K, V = tr[e[1]]
            out.append((tf, a.categorie, tk, sens, int(s.t[i]), int(s.t[K[x]]), float(R[x]), bool(e[0]), e[3], e[4], e[2], e[5], e[6]))
    return pd.DataFrame(out, columns=["tf", "cat", "ticker", "sens", "t", "sortie", "R", "ok", "pro", "pf", "n", "prec", "moy"])


def portefeuille(d, risque=0.01, maxi=6):
    """Rejoue les ordres dans l'ordre du temps : un par marché, `maxi` positions au plus, gains réinvestis."""
    ouverts, cap, haut, creux, pris = [], 1.0, 1.0, 0.0, []
    for x in d.sort_values("t").itertuples():
        for y in sorted([o for o in ouverts if o[0] <= x.t]):
            cap *= 1 + y[1]
            haut = max(haut, cap)
            creux = min(creux, cap / haut - 1)
        ouverts = [o for o in ouverts if o[0] > x.t]
        if len(ouverts) >= maxi or any(o[2] == x.ticker for o in ouverts):
            continue
        ouverts.append((x.sortie, x.R * getattr(x, "mise", 1.0) * risque, x.ticker))
        pris.append(x.Index)
    for y in sorted(ouverts):
        cap *= 1 + y[1]
        haut = max(haut, cap)
        creux = min(creux, cap / haut - 1)
    return cap - 1, creux, d.loc[pris]


def annees(d, titre, risque=0.01):
    d = d.reset_index(drop=True)
    g, dd, p = portefeuille(d, risque)
    an = (p.sortie.max() - p.t.min()) / 1440 / 365.25
    print(ligne(titre, bilan(p.R, p.t)))
    print(f"      {len(p)/an/12:.1f} ordres/mois sur {an:.1f} ans ; à {risque*100:.1f} % risqué : {((1+g)**(1/an)-1)*100:+.1f} %/an, pire baisse {dd*100:.0f} %")
    y = p.assign(a=pd.to_datetime(p.t, unit="m").dt.year).groupby("a").R.agg(["sum", "count"])
    print("      par an : " + "  ".join(f"{i}:{r['sum']:+.1f}R/{int(r['count'])}" for i, r in y.iterrows()))
    return p


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(a):
            def f(n, pas):
                c = 100 * np.exp(np.cumsum(rng.normal(0, .01, n))); o = np.r_[c[0], c[:-1]]
                return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": 1.}, pd.date_range(end="2026-12-21", periods=n, freq=pas))
            return f(3000, "15min"), f(6000, "1h"), f(3000, "1D")
        dfs = charger_tout(faux)
    else:
        dfs = charger_tout()
    with Pool(4) as p:
        d = pd.concat(p.map(grille, [(k[0], v) for k, v in dfs.items() if k[1] == "1d"], chunksize=1)).reset_index(drop=True)
        v1 = pd.concat(p.map(court, [(k[0], k[1], v) for k, v in dfs.items() if k[1] in ("1h", "4h")], chunksize=1)).reset_index(drop=True)
    cats = ["Crypto", "Métaux précieux", "Indices actions", "Énergie", "Métaux industriels", "Agricole", "Forex"]
    print(f"{len(d)} trades en {time.time()-t0:.0f} s\n\n==== 1. Plateau ou coup de chance ? (achats, journalier, entrée au lendemain) découverte|confirmation (t) n ====")
    print(f"{'':28s}" + "".join(f"{c[:18]:>25s}" for c in cats) + f"{'TOUS':>25s}")
    for nom in sorted(d.nom.unique()):
        z = d[d.nom == nom]
        cell = []
        for c in cats + [None]:
            w = z if c is None else z[z.cat == c]
            cell.append(f"{w[w.x<.6].R.mean():+.2f}|{w[w.x>=.6].R.mean():+.2f}({bilan(w.R, w.t)['t']:+.1f}) {len(w)}" if len(w) > 7 else "-")
        print(f"{nom:28s}" + "".join(f"{c:>25s}" for c in cell))
    print("\n==== 2. Par marché (cassure 20 et 55, stop suiveur 3) ====")
    for tk in dict.fromkeys(d.ticker):
        s = f"{tk:10s}"
        for nom in ("C020 S3", "C055 S3", "C055 S4", "HASARD S3", "creux RSI2<10", "creux 3 baisses"):
            w = d[(d.nom == nom) & (d.ticker == tk)]
            s += f"  {nom}: {w[w.x<.6].R.mean():+.2f}|{w[w.x>=.6].R.mean():+.2f} n{len(w)} {100*(w.R>0).mean():.0f}%"
        print(s)
    print("\n==== 3. Portefeuilles ====")
    US, CR, MP = ["^GSPC", "^NDX"], ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD"], ["GC=F", "SI=F"]
    for nom in ("C020 S3", "C055 S3", "C055 S4", "C020 S3 >MM200"):
        z = d[d.nom == nom]
        annees(z, f"{nom} · 20 marchés")
        annees(z[z.ticker.isin(CR + MP + US)], f"{nom} · cryptos + or/argent + indices US")
        # sélection honnête : un marché n'est tradé que si SES trades passés + ceux de sa famille (rétrécis) étaient gagnants
        z = z.sort_values("t").reset_index(drop=True)
        garde = []
        for x in z.itertuples():
            pas = z[z.sortie < x.t]
            f, m = pas[pas.cat == x.cat].R, pas[pas.ticker == x.ticker].R
            pf = (f.sum() + 0.0 * 15) / (len(f) + 15)
            e = (m.sum() + pf * 10) / (len(m) + 10)
            garde.append(e > 0.10)
        annees(z[garde], f"{nom} · marchés choisis au fil de l'eau")
    z = d[(d.nom == "creux RSI2<10") & d.ticker.isin(US)]
    annees(z, "creux RSI2<10 · S&P 500 et Nasdaq")
    z = d[(d.nom == "creux 3 baisses") & d.ticker.isin(US + CR[:2])]
    annees(z, "creux 3 baisses · indices US, BTC, ETH")
    print("\n==== 4. Court terme aligné (1 h + 4 h) ====")
    for titre, q in (("tous", v1.ok), ("achats", v1.ok & (v1.sens > 0)), ("ventes", v1.ok & (v1.sens < 0)),
                     ("achats fiables à 99 %", v1.ok & (v1.sens > 0) & (v1.pro >= .99)),
                     ("achats 4h", v1.ok & (v1.sens > 0) & (v1.tf == "4h")), ("achats 1h", v1.ok & (v1.sens > 0) & (v1.tf == "1h")),
                     ("achats 4h fiables à 99 %", v1.ok & (v1.sens > 0) & (v1.pro >= .99) & (v1.tf == "4h"))):
        if q.sum() > 5:
            annees(v1[q], "examen réussi, " + titre)
    print("\n   par famille (achats, examen réussi)")
    for c, w in v1[v1.ok & (v1.sens > 0)].groupby("cat"):
        print(ligne(f"      {c}", bilan(w.R, w.t)))
    print("\n==== 5. Système complet ====")
    base = d[(d.nom == "C020 S3") & d.ticker.isin(CR + MP + US)].assign(mise=1.0)
    crx = d[(d.nom == "creux RSI2<10") & d.ticker.isin(US)].assign(mise=1.0)
    c4 = v1[v1.ok & (v1.sens > 0)].assign(mise=0.5)
    for titre, l in (("tendance + creux", [base, crx]), ("tendance + creux + court terme achats (demi-mise)", [base, crx, c4])):
        s = pd.concat(l).reset_index(drop=True)
        annees(s, titre)
        deb = s.t.max() - 365 * 1440
        annees(s[s.t >= deb], "   12 derniers mois : " + titre)
        annees(s[s.t >= s.t.max() - 730 * 1440], "   24 derniers mois : " + titre)
    # vérif. forex : l'effet « clôture basse » vient-il d'un défaut des bougies journalières de Yahoo ?
    print("\n==== 6. Forex : bougies journalières reconstruites depuis le 1 h ====")
    for tk in ("EURUSD=X", "JPY=X"):
        if (tk, "1h") in dfs:
            j = dfs[(tk, "1h")].resample("1D").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
            c, h, l = j["Close"], j["High"], j["Low"]
            ibs = ((c - l) / (h - l).replace(0, np.nan)).fillna(.5)
            for sens, e, s in ((1, ibs < .2, c > h.shift(1)), (-1, ibs > .8, c < l.shift(1))):
                w = executer(tk, "1d", j, e, s, sens, 3, INF, 0, True, 5, "ibs")
                if w is not None:
                    print(ligne(f"   {tk} {'achat' if sens > 0 else 'vente'}", bilan(w.R, w.t)))
    print(f"\nterminé en {time.time()-t0:.0f} s")
