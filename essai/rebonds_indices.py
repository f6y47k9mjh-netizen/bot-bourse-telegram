"""Essai provisoire : la règle exacte des rebonds confirmés (trading/rebond.py) sur d'autres grands indices, puis tous ensemble avec un risque total plafonné à 1 % par soir.
N'affiche que des résultats, jamais les prix."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trading import config, rebond  # noqa: E402

USA = ("^GSPC", "^NDX", "^DJI", "^RUT")
AUTRES = ("^GDAXI", "^FCHI", "^STOXX50E", "^FTSE", "^IBEX", "^SSMI", "^AEX", "^N225", "^AXJO", "^HSI")
config.COUTS.update({"^DJI": .0001, "^RUT": .0002, "^STOXX50E": .0003, "^FTSE": .00015, "^IBEX": .0005, "^SSMI": .0003, "^AEX": .0003, "^N225": .0003, "^AXJO": .0002, "^HSI": .0005})
PERIODES = (("1990-2014", 1990, 2014, 25), ("2015-2026", 2015, 2026, 12), ("2024-2026", 2024, 2026, 3))


def creux(s):
    c = s.cumsum(); return float((c - c.cummax().clip(lower=0)).min()) if len(s) else 0.


def chiffres(L, ans):
    r = pd.Series([x[1] for x in L], dtype=float)
    return f"{len(r) / ans / 12:4.2f}/mois {100 * (r > 0).mean() if len(r) else 0:4.1f}% {r.mean() if len(r) else 0:+.3f} R"


if __name__ == "__main__":
    if "--faux" in sys.argv:
        g = np.random.default_rng(4); jours = pd.bdate_range("1990-01-01", "2026-12-24")
        def lire(s):
            n = len(jours); c = 1000 * np.exp(np.cumsum(g.normal(.0003, .01, n))); o = np.r_[c[0], c[:-1]]
            return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.004, "Low": np.minimum(o, c) * .996, "Close": c, "Volume": 1.}, jours)
        vix = pd.Series(18 * np.exp(g.normal(0, .15, len(jours))), jours)
    else:
        import yfinance as yf
        lire = lambda s: yf.download(s, start="1989-01-01", auto_adjust=True, progress=False, multi_level_index=False).dropna(subset=["Open", "High", "Low", "Close"]).iloc[:-1]
        vix = lire("^VIX")["Close"]
    veille = vix / vix.rolling(rebond.PEUR_SEANCES).mean() - 1
    T, seuil, vraies = {}, rebond.PEUR_MIN, rebond.mesures
    for t in USA + AUTRES:
        d = lire(t)
        if t in AUTRES:                    # Europe et Asie ferment avant Wall Street : seule la peur de la veille est connue
            p = veille.copy(); p.index = p.index + pd.Timedelta(days=1); p = p.reindex(d.index.union(p.index)).ffill(limit=4).reindex(d.index)
            rebond.mesures = lambda d, v, p=p: (lambda m: m.assign(peur=p, confirme=p > rebond.PEUR_MIN, achat=m["signal"] & (p > rebond.PEUR_MIN)))(vraies(d, v))
        for s in (.15, .08, -9.):
            rebond.PEUR_MIN = s
            T[(t, s)] = rebond.rejouer(t, d, vix)
        rebond.PEUR_MIN, rebond.mesures = seuil, vraies
        print(f"IND|{t:10s} | " + " | ".join(f"{p} {chiffres([x for x in T[(t, .15)] if a <= x[0].year <= b], n)}" for p, a, b, n in PERIODES) + f" | sans confirmation 2015-26 {chiffres([x for x in T[(t, -9.)] if x[0].year >= 2015], 12)}")
    for nom, tickers, s in (("en ligne : S&P + Nasdaq", USA[:2], .15), ("+ Dow", USA[:3], .15), ("+ Dow + Russell", USA, .15), ("+ Dow + Russell + DAX + CAC", USA + AUTRES[:2], .15), ("les quatorze", USA + AUTRES, .15),
                            ("S&P + Nasdaq, peur +8 %", USA[:2], .08), ("4 americains, peur +8 %", USA, .08), ("S&P + Nasdaq sans confirmation", USA[:2], -9.), ("4 americains sans confirmation", USA, -9.)):
        L = pd.DataFrame([(j, r, t) for t in tickers for j, r in T[(t, s)]], columns=["j", "r", "t"]).sort_values("j")
        L["p"] = L.r / L.groupby("j").r.transform("size")                                      # 1 % au total par soir, partagé
        print("ENS|" + nom)
        for p, a, b, n in PERIODES:
            x = L[L.j.dt.year.between(a, b)]; an = x.p.groupby(x.j.dt.year).sum()
            print(f"ENS|    {p} {len(x) / n / 12:4.2f} ordres/mois ({x.j.nunique() / n / 12:4.2f} soirs) {100 * (x.r > 0).mean():4.1f}% {x.r.mean():+.3f} R  capital {x.p.sum() / n:+.2f} %/an  creux {creux(x.p):.1f} %  pire annee {an.min():+.1f} %")
