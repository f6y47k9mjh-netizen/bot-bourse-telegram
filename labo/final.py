"""Laboratoire 4 : le système candidat, choisi SANS connaître l'avenir. Quel filtre de marché ? Que vaut l'ensemble ?"""
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

from commun import bilan, charger_tout, config, ind, ligne
from systeme import INF, court, croise, executer, portefeuille

FAM = {a.ticker: a.categorie for a in config.ACTIFS}


def tendance(arg):
    tk, df = arg
    c, h = df["Close"], df["High"]
    non, m200 = pd.Series(False, df.index), c.rolling(200).mean()
    out = []
    for n in (20, 55):
        e = croise(c > h.rolling(n).max().shift(1))
        out.append(executer(tk, "1d", df, e, non, 1, 3, INF, 3, True, INF, f"C{n}"))
        out.append(executer(tk, "1d", df, e & (c > m200), non, 1, 3, INF, 3, True, INF, f"C{n} >MM200"))
    rng = np.random.default_rng(sum(map(ord, tk)))
    for g in range(12):
        out.append(executer(tk, "1d", df, pd.Series(rng.random(len(df)) < .05, df.index) & (c > m200), non, 1, 3, INF, 3, True, INF, f"HASARD{g} >MM200"))
    vol = c.pct_change().rolling(126).std() * np.sqrt(126)
    f = pd.DataFrame({"m6": (c / c.shift(126) - 1) / vol, "m12": (c / c.shift(252) - 1) / (vol * 2 ** .5)})
    f["ticker"], f["t"] = tk, df.index.values.astype("datetime64[m]").astype(np.int64) + 1440
    return pd.concat([x for x in out if x is not None]), f.dropna()


def rangs(F):
    """Rang (0 = le plus fort) de chaque marché par élan rapporté à son agitation, connu à la clôture de chaque jour."""
    g = {k: F.pivot_table(index="t", columns="ticker", values=k).ffill(limit=6) for k in ("m6", "m12")}
    g["mix"] = g["m6"].add(g["m12"], fill_value=0)
    return {k: (v.rank(axis=1, ascending=False) - 1, v) for k, v in g.items()}


def rang_a(R, t, tk):
    r, v = R
    i = r.index.searchsorted(t, side="right") - 1
    if i < 0 or tk not in r.columns:
        return 99, -9
    x = r.iloc[i][tk]
    return (99, -9) if np.isnan(x) else (x, v.iloc[i][tk])


def porte_marche(z, seuil=0.10):
    """Un marché n'est tradé que si SES trades passés, tirés vers ceux de sa famille puis vers zéro, étaient gagnants."""
    z = z.sort_values("t").reset_index(drop=True)
    ok = []
    for x in z.itertuples():
        p = z[z.sortie < x.t]
        f, m = p[p.cat == x.cat].R, p[p.ticker == x.ticker].R
        ok.append((m.sum() + f.sum() / (len(f) + 15) * 10) / (len(m) + 10) > seuil)
    return z, np.array(ok)


def juger(d, titre, risque=.01, maxi=6, famille=9, detail=True):
    d = d.sort_values("t").reset_index(drop=True)
    if famille < 9:      # au plus `famille` positions ouvertes par famille de marchés (4 cryptos = un seul pari)
        garde, ouv = [], []
        for x in d.itertuples():
            ouv = [o for o in ouv if o[0] > x.t]
            if sum(o[1] == x.cat for o in ouv) >= famille or any(o[2] == x.ticker for o in ouv) or len(ouv) >= maxi:
                garde.append(False)
                continue
            ouv.append((x.sortie, x.cat, x.ticker))
            garde.append(True)
        d = d[garde].reset_index(drop=True)
    g, dd, p = portefeuille(d, risque, maxi)
    an = (p.sortie.max() - p.t.min()) / 1440 / 365.25
    b = bilan(p.R, p.t)
    mid = p.t.min() + (p.sortie.max() - p.t.min()) / 2
    h = [p[p.t < mid].R.mean(), p[p.t >= mid].R.mean()]
    print(f"{titre:62s} n={b['n']:4d} {b['n']/an/12:4.1f}/mois gagnants={b['win']*100:3.0f}% moy={b['moy']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f}  {((1+g)**(1/an)-1)*100:+5.1f}%/an  pire baisse {dd*100:4.0f}%")
    if detail:
        y = p.assign(a=pd.to_datetime(p.t, unit="m").dt.year).groupby("a").R.agg(["sum", "count"])
        print("        " + " ".join(f"{str(i)[2:]}:{r['sum']:+.0f}/{int(r['count'])}" for i, r in y.iterrows()))
    return p


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(a):
            def f(n, pas):
                c = 100 * np.exp(np.cumsum(rng.normal(0, .01, n))); o = np.r_[c[0], c[:-1]]
                return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": 1.}, pd.date_range(end="2026-12-21", periods=n, freq=pas))
            return f(2000, "15min"), f(4000, "1h"), f(3000, "1D")
        dfs = charger_tout(faux)
    else:
        dfs = charger_tout()
    with Pool(4) as p:
        r = p.map(tendance, [(k[0], v) for k, v in dfs.items() if k[1] == "1d"], chunksize=1)
        v1 = pd.concat(p.map(court, [(k[0], k[1], v) for k, v in dfs.items() if k[1] in ("1h", "4h")], chunksize=1)).reset_index(drop=True)
    d, F = pd.concat([x[0] for x in r]).reset_index(drop=True), pd.concat([x[1] for x in r])
    R = rangs(F)
    print(f"{len(d)} trades en {time.time()-t0:.0f} s")
    for k in ("m6", "m12", "mix"):
        q = [rang_a(R[k], t, tk) for t, tk in zip(d.t, d.ticker)]
        d["r_" + k], d["v_" + k] = [x[0] for x in q], [x[1] for x in q]
    print("\n==== 1. Choix des marchés au fil de l'eau (achats, journalier, stop suiveur 3 ATR, 20 marchés au départ) ====")
    for nom in ("C20 >MM200", "C55 >MM200"):
        z = d[d.nom == nom]
        print(f"\n--- {nom}")
        juger(z, "sans choix")
        zz, ok = porte_marche(z)
        juger(zz[ok], "ses trades passés étaient gagnants")
        for k in ("m6", "m12", "mix"):
            for top in (5, 8, 10):
                juger(z[(z["r_" + k] < top)], f"élan {k} : {top} plus forts", detail=False)
        juger(zz[ok & (zz.r_mix < 10).to_numpy()], "trades passés gagnants ET élan parmi les 10 plus forts")
        juger(zz[ok | (zz.r_mix < 5).to_numpy()], "trades passés gagnants OU élan parmi les 5 plus forts")
        for f in (1, 2, 3):
            juger(z[z.r_mix < 8], f"élan mix 8 plus forts, {f} par famille", famille=f, detail=False)
    print("\n==== 2. Témoin : entrées au hasard, mêmes marchés, même gestion ====")
    for sel, nom in ((lambda z: z, "sans choix"), (lambda z: z[z.r_mix < 8], "élan mix 8 plus forts"), (lambda z: (lambda q: q[0][q[1]])(porte_marche(z)), "trades passés gagnants")):
        m = []
        for g in range(12):
            z = sel(d[d.nom == f"HASARD{g} >MM200"])
            c_, dd, p = portefeuille(z.sort_values("t").reset_index(drop=True))
            an = (p.sortie.max() - p.t.min()) / 1440 / 365.25
            m.append((p.R.mean(), len(p), ((1 + c_) ** (1 / an) - 1) * 100, dd * 100))
        m = np.array(m)
        print(f"   hasard, {nom:28s} moy={m[:,0].mean():+.3f} (de {m[:,0].min():+.3f} à {m[:,0].max():+.3f})  {m[:,2].mean():+.1f}%/an  pire baisse {m[:,3].mean():.0f}%  n={m[:,1].mean():.0f}")
    print("\n==== 3. Court terme aligné, achats : quel seuil de fiabilité ? ====")
    v1["mise"] = 1.0
    for lo in (.90, .95, .97, .98, .99, .995):
        q = v1[(v1.sens > 0) & (v1.n >= 20) & (v1.pf >= 1.4) & (v1.prec >= .5) & (v1.pro >= lo)]
        juger(q, f"achats 1h+4h, fiabilité >= {lo}", detail=False)
        juger(q[q.tf == "4h"], f"   dont 4h", detail=False)
    q = v1[(v1.sens < 0) & v1.ok]
    if len(q) > 5:
        juger(q, "ventes 1h+4h, examen réussi", detail=False)
    print("\n==== 4. Système complet ====")
    c4 = v1[(v1.sens > 0) & v1.ok & (v1.pro >= .99)]
    for nom in ("C20 >MM200", "C55 >MM200"):
        z = d[d.nom == nom].assign(mise=1.0)
        zz, ok = porte_marche(z)
        for tt, base in (("élan 8 plus forts", z[z.r_mix < 8]), ("trades passés gagnants", zz[ok]), ("passés gagnants OU élan top 5", zz[ok | (zz.r_mix < 5).to_numpy()])):
            for fa in (9, 2):
                for mi in (0.5, 1.0):
                    s = pd.concat([base, c4.assign(mise=mi)]).reset_index(drop=True)
                    p_ = juger(s, f"{nom} · {tt} + court terme (mise {mi}) · {'2 par famille' if fa == 2 else 'libre'}", famille=fa, detail=mi == .5)
                for mois in (12, 24, 36):
                    u = base.t.max() - mois * 30.4 * 1440
                    s = pd.concat([base, c4.assign(mise=.5)]).reset_index(drop=True)
                    s = s[s.t >= u]
                    if len(s) > 5:
                        juger(s, f"      {mois} derniers mois", famille=fa, detail=False)
    print(f"\nterminé en {time.time()-t0:.0f} s")
