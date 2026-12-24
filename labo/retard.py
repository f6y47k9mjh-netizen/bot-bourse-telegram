"""Et si la vente d'un rebond est vue trop tard ? Les mêmes achats que la règle, revendus le soir du message, le lendemain à l'ouverture, un jour trop
tard, ou jamais (le stop et l'objectif posés chez le courtier ferment seuls). Puis une variante sans aucun message : un objectif plus proche, posé dès
l'achat. N'affiche que des résultats, jamais les prix.
    python retard.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trading import config, rebond   # noqa: E402

PROCHES = (.5, .75, 1.0, 1.5)            # objectifs de la variante sans message, en ATR (celui de la règle est à 2)


def etudier(ticker: str, d: pd.DataFrame, vix: pd.Series) -> list[dict]:
    """Un dictionnaire par achat : {"soir": date, variante: (résultat en R frais déduits, séances gardées)}."""
    o, h, b, c, atr = (x.to_numpy(float) for x in (d["Open"], d["High"], d["Low"], d["Close"], rebond.mesures(d, vix)["atr"]))
    place, n, out = {j: k for k, j in enumerate(d.index)}, len(d), []
    for soir, r_regle in rebond.rejouer(ticker, d, vix):
        i = place[soir]
        e, risque = c[i], rebond.K_ATR * atr[i]
        net = lambda k, prix: ((prix - e - (2 * config.cout(ticker) + rebond.NUIT * (d.index[k] - d.index[i]).days) * e) / risque, k - i)

        def seul(de, objectif, fin=None):
            """Le stop ou l'objectif, le premier touché à partir de la séance `de` (le stop si les deux le même jour) ; sinon la clôture de la séance `fin`."""
            for k in range(de, n):
                if b[k] <= e - risque:
                    return net(k, min(o[k], e - risque))
                if h[k] >= e + objectif:
                    return net(k, max(o[k], e + objectif))
                if k == fin:
                    return net(k, c[k])
            return net(n - 1, c[-1])                                    # encore ouvert aujourd'hui : au dernier prix

        k = next(k for k in range(i + 1, i + rebond.SEANCES_MAX + 1) if b[k] <= e - risque or h[k] >= e + risque or c[k] > c[k - 1] or k == i + rebond.SEANCES_MAX)
        a_temps = seul(k, risque, k)
        assert abs(a_temps[0] - r_regle) < 1e-9, (ticker, soir)          # c'est bien la règle du robot
        if k + 1 >= n:
            continue
        message = b[k] > e - risque and h[k] < e + risque                # sinon le stop ou l'objectif a déjà fermé, sans message
        out.append({"soir": soir, "message": message, "le soir du message": a_temps,
                    "le lendemain, à l'ouverture": net(k + 1, o[k + 1]) if message else a_temps,
                    "un jour trop tard": seul(k + 1, risque, k + 1) if message else a_temps,
                    "jamais": seul(k + 1, risque) if message else a_temps,
                    **{f"sans message, objectif à {x} ATR": seul(i + 1, x * atr[i]) for x in PROCHES}})
    return out


def montrer(titre: str, L: list[dict]) -> None:
    print(f"===== {titre} : {len(L)} rebonds, dont {np.mean([x['message'] for x in L]):.0%} vendus sur un message")
    for v in [k for k in L[0] if k not in ("soir", "message")]:
        r, s = (np.array([x[v][q] for x in L], float) for q in (0, 1))
        print(f"  {v:34s} {(r > 0).mean():4.0%} gagnants, {r.mean():+.3f} R par ordre, gain {r[r > 0].mean():+.2f}, perte {r[r <= 0].mean():+.2f}, "
              f"stop {(r < -.99).mean():4.0%}, pire {r.min():+.2f}, gardé {s.mean():.1f} séances (9 fois sur 10 : {np.quantile(s, .9):.0f} au plus)")
    ecart = np.array([x["le lendemain, à l'ouverture"][0] - x["le soir du message"][0] for x in L if x["message"]])
    print(f"  attendre le lendemain change le résultat de {ecart.mean():+.3f} R en moyenne ; 8 fois sur 10 entre {np.quantile(ecart, .1):+.2f} et {np.quantile(ecart, .9):+.2f} ; au pire {ecart.min():+.2f}")


if __name__ == "__main__":
    import yfinance as yf
    lire = lambda s: yf.download(s, start="1989-01-01", auto_adjust=True, progress=False, multi_level_index=False).dropna().loc[:pd.Timestamp.now().normalize() - pd.Timedelta(days=1)]
    vix = lire(rebond.PEUR)["Close"]
    for nom, paires in (("indices", {"^GSPC": "^GSPC", "^NDX": "^NDX"}), ("fonds cotés, vrais prix d'ouverture", {"^GSPC": "SPY", "^NDX": "QQQ"})):
        L = []
        for t, source in paires.items():
            L += etudier(t, lire(source), vix)
        for periode, x in (("1990-2014", [x for x in L if x["soir"].year < 2015]), ("2015-2026", [x for x in L if x["soir"].year >= 2015])):
            montrer(f"{nom}, {periode}", x)
