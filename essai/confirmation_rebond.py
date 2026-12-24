"""Essai provisoire : une confirmation avant d'acheter un rebond du S&P 500 ou du Nasdaq, est-ce que ça augmente les chances ? 36 ans de séances.
N'affiche que des résultats, jamais les prix."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trading import config, rebond   # noqa: E402

VARIANTES = ("sans confirmation (la règle)", "la bougie du soir finit dans sa moitié haute", "le lendemain ouvre plus haut", "le lendemain dépasse le plus haut de la veille",
             "attendre une séance de hausse", "attendre une hausse d'au moins 0,5 ATR", "attendre une hausse d'au moins 1 ATR",
             "tendance de fond en hausse (MM200)", "les deux indices ensemble", "3 baisses ET RSI très bas", "la peur monte (VIX 5 % au-dessus de sa moyenne)")


def rejouer(ticker, d, variante, autre=None, vix=None):
    """[(soir, R frais déduits)] : un achat à la fois, vente à la première clôture en hausse après l'achat, 3 séances au plus, stop et objectif à 2 ATR."""
    m = rebond.mesures(d)
    o, h, b, c, atr = (x.to_numpy(float) for x in (d["Open"], d["High"], d["Low"], d["Close"], m["atr"]))
    signal, n, out, i = m["achat"].to_numpy(bool) & (atr > 0), len(d), [], rebond.DEBUT
    if variante >= 7:
        filtre = {7: lambda: d["Close"] > d["Close"].rolling(200).mean(), 8: lambda: rebond.mesures(autre)["achat"].reindex(d.index), 9: lambda: (m["suite"] >= rebond.BAISSES) & (m["rsi2"] < rebond.RSI_BAS),
                  10: lambda: (vix > 1.05 * vix.rolling(10).mean()).reindex(d.index)}[variante]()
        signal &= np.array([bool(x) if x == x else False for x in filtre])
    while i < n - 1:
        if not signal[i]:
            i += 1
            continue
        a, e, j, jour_meme = atr[i], None, i, False                      # e : prix d'achat ; j : séance de l'achat ; jour_meme : acheté pendant la séance j
        if variante == 0 or variante >= 7 or (variante == 1 and c[i] - b[i] >= .5 * (h[i] - b[i])):
            e = c[i]
        elif variante == 2 and o[i + 1] > c[i]:
            e, j, jour_meme = o[i + 1], i + 1, True
        elif variante == 3 and h[i + 1] > h[i]:
            e, j, jour_meme = max(o[i + 1], h[i]), i + 1, True
        elif 4 <= variante <= 6:
            taille = {4: 0., 5: .5, 6: 1.}[variante]
            k = next((k for k in range(i + 1, min(i + 4, n - 1)) if c[k] > c[k - 1] and c[k] - c[k - 1] >= taille * a), None)
            if k:
                e, j, a = c[k], k, atr[k]
        if e is None:
            i += 1
            continue
        risque, r = rebond.K_ATR * a, None
        for k in range(j if jour_meme else j + 1, min(j + rebond.SEANCES_MAX, n - 1) + 1):
            if b[k] <= e - risque and not (jour_meme and k == j and o[k] <= e - risque):
                r = min(o[k], e - risque) - e if k > j else -risque       # stop touché le jour de l'achat : compté comme touché après l'achat (prudent)
            elif h[k] >= e + risque:
                r = max(o[k], e + risque) - e if k > j else risque
            elif c[k] > c[k - 1] or k == j + rebond.SEANCES_MAX:
                r = c[k] - e
            if r is not None:
                break
        if r is None:
            break
        out.append((d.index[i], (r - (2 * config.cout(ticker) + rebond.NUIT * (d.index[k] - d.index[j]).days) * e) / risque))
        i = k + 1
    return out


def montrer(titre, P, vix):
    print(f"\n===== {titre}")
    for v, nom in enumerate(VARIANTES):
        L = [x for t, d in P.items() for x in rejouer(t, d, v, next(q for u, q in P.items() if u != t), vix)]
        for periode, x in (("1990-2014", [r for j, r in L if j.year < 2015]), ("2015-2026", [r for j, r in L if j.year >= 2015])):
            r = np.array(x)
            ans = 25 if periode[0:4] == "1990" else 12
            if len(r):
                print(f"  {nom:48s} {periode} : {len(r):4d} ordres ({len(r) / ans:4.1f} par an), {100 * (r > 0).mean():4.1f}% gagnants, {r.mean():+.3f} R par ordre, total {r.sum():+6.1f} R, "
                      f"gain {r[r > 0].mean():+.2f}, perte {r[r <= 0].mean():+.2f}, t={r.mean() / r.std() * np.sqrt(len(r)):+.2f}")


if __name__ == "__main__":
    if "--faux" in sys.argv:
        g = np.random.default_rng(4)
        def faux(n=6000):
            c = 1000 * np.exp(np.cumsum(g.normal(.0003, .011, n)))
            o = np.r_[c[0], c[:-1]] * np.exp(g.normal(0, .003, n))
            return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * np.exp(abs(g.normal(0, .004, n))), "Low": np.minimum(o, c) * np.exp(-abs(g.normal(0, .004, n))), "Close": c, "Volume": 1.}, pd.bdate_range("2003-01-01", periods=n))
        montrer("prix inventés", {"^GSPC": faux(), "^NDX": faux()}, faux()["Close"])
    else:
        import yfinance as yf
        lire = lambda s: yf.download(s, start="1989-01-01", auto_adjust=True, progress=False, multi_level_index=False)
        vix = lire("^VIX")["Close"].dropna()
        for nom, paires in (("indices", {"^GSPC": "^GSPC", "^NDX": "^NDX"}), ("fonds cotés, vrais prix d'ouverture", {"^GSPC": "SPY", "^NDX": "QQQ"})):
            montrer(nom, {t: lire(s).dropna().iloc[:-1] for t, s in paires.items()}, vix)
