"""Laboratoire 9 : plus d'ordres sans perdre en qualité ? La stratégie de fond sur les grandes actions et sur plus d'indices.

Pas de triche sur le choix des actions : la liste large contient aussi les perdantes des dix dernières années, et chaque jour on
ne garde que les plus échangées EN DOLLARS à cette date (ce qu'on savait à l'époque). Actions au levier 1:1 : pas de frais de nuit."""
import sys
import time

import numpy as np
import pandas as pd

from commun import config
from trading import indicateurs as ind
from trading import tendance

LARGE = """AAPL MSFT AMZN GOOGL META TSLA NVDA BRK-B JPM BAC WFC C GS MS V MA PYPL AXP JNJ PFE MRK ABBV BMY GILD AMGN BIIB LLY UNH CVS
WMT TGT COST HD LOW NKE SBUX MCD DIS NFLX CMCSA T VZ TMUS INTC AMD QCOM AVGO MU TXN AMAT LRCX CSCO ORCL IBM CRM ADBE NOW XOM CVX COP
SLB OXY HAL KMI FCX CLF GE BA CAT LMT RTX HON MMM UPS FDX DE F GM DAL UAL AAL CCL PG KO PEP PM MO BABA BIDU JD PDD NIO SNAP UBER LYFT
SHOP XYZ ROKU ZM PTON MRNA COIN PLTR RIVN LCID SOFI HOOD GME AMC MSTR SMCI ARM DELL MRVL PANW CRWD SNOW DDOG ABNB BKNG TSM ASML VALE
PBR CHTR AIG MET USB SCHW BLK INTU ISRG TMO DHR ABT MDT NEE ANET KHC WBA M KSS DVN EOG VLO MPC NEM GOLD ENPH FSLR TWLO DOCU SQQQ""".replace("SQQQ", "").split()
INDICES = {"^DJI": "US 30", "^RUT": "US 2000", "^N225": "Japan 225", "^FTSE": "UK 100", "^STOXX50E": "EU 50", "^HSI": "Hong Kong 50", "^AXJO": "Australia 200",
           "^SSMI": "Switzerland 20", "^IBEX": "Spain 35", "^AEX": "Netherlands 25", "FTSEMIB.MI": "Italy 40"}
COUT_ACTION = 0.0010 + config.GLISSEMENT


def telecharger(tickers):
    import yfinance as yf
    from trading.donnees import _normaliser
    d = yf.download(tickers, period="13y", interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    out = {}
    for t in tickers:
        try:
            x = _normaliser(d[t].dropna(how="all"))
            if len(x) > 300:
                out[t] = x
        except Exception:
            pass
    return out


def preparer(S, fam, nb, eligibles=None):
    """Trades de chaque marché (signaux permis seulement quand il est parmi les `nb` plus forts des éligibles du jour)."""
    f = pd.DataFrame({t: tendance.force(d) for t, d in S.items()}).sort_index().ffill(limit=6)
    if eligibles is not None:
        f = f.where(eligibles.reindex(f.index).ffill(limit=6).reindex(columns=f.columns).fillna(False).astype(bool))
    rg = f.rank(axis=1, ascending=False) - 1
    tous = []
    for t, d in S.items():
        r = rg[t].reindex(d.index).to_numpy(float)
        c = COUT_ACTION if fam[t] == "Actions" else config.cout(t) if t in config.COUTS else 0.0004
        l, _ = tendance.trades(d, c, 0.0 if fam[t] in ("Crypto", "Actions") else 0.0002, r < nb)
        tous += [{**x, "ticker": t, "famille": fam[t], "rang": float(r[d.index.get_loc(x["signal"])])} for x in l]
    return tous


def montrer(titre, tous, positions=6, famille=3, detail=False, fam_max=None):
    tendance.MAX_POSITIONS, tendance.MAX_FAMILLE = positions, famille
    pris, courbe = tendance.portefeuille(tous)
    b = tendance.bilan(pris, courbe)
    if b is None:
        print(f"{titre:66s} trop peu"); return pris
    q = sorted(pris, key=lambda x: x["signal"]); m = len(q) // 2
    h = [np.mean([x["r"] for x in q[:m]]), np.mean([x["r"] for x in q[m:]])]
    print(f"{titre:66s} n={b['n']:4d} {b['par_mois']:.1f}/mois gagnants={b['reussite']*100:.0f}% moy={b['moyenne_r']:+.3f} [{h[0]:+.2f}|{h[1]:+.2f}] t={b['t']:+.2f} "
          f"{b['rendement_an']*100:+5.1f}%/an baisse {b['pire_baisse']*100:.0f}% {b['duree_jours']:.0f}j | 12 mois {b['r12']:+.1f}/{b['n12']} 36 mois {b['r36']:+.1f}/{b['n36']}")
    if detail:
        print("      " + " ".join(f"{str(x['an'])[2:]}:{x['r']:+.0f}/{x['n']}" for x in b["par_an"]))
        par = {}
        for x in pris:
            par.setdefault(x["famille"], []).append(x["r"])
        print("      " + "  ".join(f"{k}: {np.mean(v):+.2f}/{len(v)}" for k, v in sorted(par.items(), key=lambda z: -np.mean(z[1]))))
    return pris


if __name__ == "__main__":
    t0 = time.time()
    if "--faux" in sys.argv:
        rng = np.random.default_rng(0)

        def faux(ts, vol=.012):
            out = {}
            for t in ts:
                c = 100 * np.exp(np.cumsum(rng.normal(.0002, vol, 3200))); o = np.r_[c[0], c[:-1]]
                out[t] = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * .997, "Close": c, "Volume": rng.uniform(1, 100)}, pd.bdate_range(end="2026-12-20", periods=3200))
            return out
        base, act, ix = faux([a.ticker for a in config.ACTIFS]), faux(LARGE[:60]), faux(INDICES)
    else:
        from trading import donnees
        base = {a.ticker: donnees.charger(a.ticker, a.stooq, config.HISTORIQUE_ANNEES) for a in config.ACTIFS}
        act, ix = telecharger(LARGE), telecharger(list(INDICES))
        base, act, ix = ({t: d.iloc[:-1] for t, d in x.items()} for x in (base, act, ix))
    print(f"{len(base)} marchés, {len(act)} actions, {len(ix)} indices en {time.time()-t0:.0f} s ; actions absentes : {[t for t in LARGE if t not in act]}")
    fb = {a.ticker: a.categorie for a in config.ACTIFS}
    F = {**fb, **{t: "Actions" for t in act}, **{t: "Indices actions" for t in ix}}
    garde = lambda *f: {t: d for t, d in base.items() if fb[t] in f}
    F13 = tendance.FAMILLES
    if "--final" in sys.argv:
        rd = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in act.items()}).sort_index().ffill(limit=6).rank(axis=1, ascending=False)
        m8 = preparer(garde(*F13), F, 8)
        print("\n--- Marchés (8 plus forts sur 13) + actions (moitié la plus forte des K plus échangées) ---")
        A = {K: preparer(act, F, K // 2, rd <= K) for K in (16, 20, 24, 30, 40, 50)}
        for places, parfam in ((8, 3), (9, 3), (10, 3), (10, 4), (12, 4)):
            for K in A:
                montrer(f"actions {K//2} sur {K}, {places} places, {parfam} par famille", m8 + A[K], places, parfam, detail=(places, parfam, K) in ((9, 3, 30), (10, 3, 30), (10, 4, 30)))
        print("\n--- Même chose sans les 13 vedettes ---")
        ved = {"NVDA", "TSLA", "AMD", "PLTR", "MSTR", "SMCI", "META", "AAPL", "AVGO", "LLY", "NFLX", "SHOP", "COIN"}
        a2 = {t: d for t, d in act.items() if t not in ved}
        for K in (20, 30):
            montrer(f"actions {K//2} sur {K}, 10 places, 3 par famille", m8 + preparer(a2, F, K // 2, rd[[t for t in rd if t not in ved]].rank(axis=1) <= K), 10, 3, detail=True)
        print("\n--- Actions plus chères à trader ---")
        for c in (0.0006, 0.0012, 0.002, 0.003):
            COUT_ACTION = c
            montrer(f"frais {c*200:.2f} % aller-retour, 15 sur 30, 10 places, 3 par famille", m8 + preparer(act, F, 15, rd <= 30), 10, 3)
        COUT_ACTION = 0.0012
        print("\n--- Risque total ouvert ---")
        pris = montrer("15 sur 30, 10 places, 3 par famille", m8 + A[30], 10, 3)
        j = pd.date_range(min(x["signal"] for x in pris), max(x["fin"] for x in pris))
        ex = pd.Series(0.0, j); nb = pd.Series(0, j)
        for x in pris:
            ex[x["signal"]:x["fin"]] += x["entree"] / x["distance"] * .01 * (1 if x["famille"] in ("Crypto", "Actions") else .1)
            nb[x["signal"]:x["fin"]] += 1
        print(f"      positions ouvertes : médiane {nb.median():.0f}, max {nb.max()} ; capital bloqué (cryptos et actions sans levier, le reste à 10:1) : médiane {ex.median()*100:.0f} %, 90e centile {ex.quantile(.9)*100:.0f} %, max {ex.max()*100:.0f} %")
        sys.exit(print(f"terminé en {time.time()-t0:.0f} s"))
    print("\n--- Code officiel : 13 marchés qui montent sur le long terme ---")
    b13 = garde(*F13)
    for nb in (4, 5, 6, 8, 10, 13):
        montrer(f"13 marchés, {nb} plus forts", preparer(b13, F, nb), detail=nb == 8)
    montrer("20 marchés, 8 plus forts", preparer(base, F, 8))
    montrer("18 marchés (sans forex), 8 plus forts", preparer({t: d for t, d in base.items() if fb[t] != "Forex"}, F, 8))
    print("\n--- Plus d'indices ---")
    b24 = {**b13, **ix}
    for nb in (6, 8, 10, 14):
        montrer(f"13 marchés + {len(ix)} indices, {nb} plus forts", preparer(b24, F, nb), detail=nb == 10)
    print("\n--- Actions seules : les K plus échangées du jour (en dollars), les N plus fortes ---")
    dv = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in act.items()}).sort_index().ffill(limit=6)
    rd = dv.rank(axis=1, ascending=False)
    T = {}
    for K in (20, 30, 50, 80):
        for nb in (5, 10, 15):
            T[(K, nb)] = preparer(act, F, nb, rd <= K)
            montrer(f"{K} plus échangées, {nb} plus fortes, 6 places", T[(K, nb)], 6, 6, detail=nb == 10)
    for p in (2, 3, 4, 8, 12):
        montrer(f"50 plus échangées, 10 plus fortes, {p} places", T[(50, 10)], p, p)
    pris = montrer("50 plus échangées, 10 plus fortes, 4 places", T[(50, 10)], 4, 4)
    ex = [x["entree"] / x["distance"] * .01 for x in pris]
    print(f"      part du capital par ordre à 1 % de risque, levier 1:1 : médiane {np.median(ex)*100:.0f} %, 90e centile {np.percentile(ex, 90)*100:.0f} %")
    par = {}
    for x in pris:
        par.setdefault(x["ticker"], []).append(x["r"])
    print("      " + "  ".join(f"{k}:{sum(v):+.0f}/{len(v)}" for k, v in sorted(par.items(), key=lambda z: -sum(z[1]))))
    print("\n--- Actions : est-ce que ça tient sans les gagnantes connues ? ---")
    vedettes = {"NVDA", "TSLA", "AMD", "PLTR", "MSTR", "SMCI", "META", "AAPL", "AVGO", "LLY", "NFLX", "SHOP", "COIN"}
    s2 = {t: d for t, d in act.items() if t not in vedettes}
    montrer("50 plus échangées sans 13 vedettes, 10 plus fortes, 4 places", preparer(s2, F, 10, rd[[t for t in rd if t not in vedettes]] <= 50), 4, 4, detail=True)
    print("\n--- Tout ensemble : marchés + actions (chacun son classement) ---")
    m8 = preparer(b13, F, 8)
    for nom, K, nb, places, parfam in (("30/8", 30, 8, 8, 3), ("50/10", 50, 10, 8, 3), ("50/10", 50, 10, 9, 4), ("50/10", 50, 10, 10, 4), ("50/15", 50, 15, 10, 4), ("80/10", 80, 10, 10, 4)):
        a = T.get((K, nb)) or preparer(act, F, nb, rd <= K)
        montrer(f"13 marchés (8 forts) + actions {nom}, {places} places, {parfam} par famille", m8 + a, places, parfam, detail=True)
    m = preparer(b24, F, 10)
    montrer("13 marchés + indices (10 forts) + actions 50/10, 10 places, 4 par famille", m + T[(50, 10)], 10, 4, detail=True)
    print("\n--- Référence : simplement garder l'indice S&P 500 ---")
    c = base["^GSPC"]["Close"]; an = (c.index[-1] - c.index[0]).days / 365.25
    print(f"S&P 500 : {((c.iloc[-1]/c.iloc[0])**(1/an)-1)*100:+.1f} %/an, pire baisse {(c/c.cummax()-1).min()*100:.0f} %")
    print(f"\nterminé en {time.time()-t0:.0f} s")
