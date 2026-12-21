"""Stratégie de fond : acheter les marchés les plus forts quand ils cassent leur plus haut, avec un stop qui suit le prix.

Pourquoi celle-ci : le 21/12/2026, toute la méthode a été rejouée sur de vrais prix (20 marchés, 12 ans en journalier, frais
et financement de nuit compris, sans jamais utiliser l'avenir ; voir labo/). Résultat : les 12 méthodes classiques n'ont
aucun avantage une fois les frais payés, toutes les ventes perdent, et le 15 minutes est mangé par les frais. Ce qui a
gagné, sur les deux moitiés du temps et quel que soit le réglage (cassure 20 ou 55 jours, 5 à 10 marchés) : être ACHETEUR
des marchés les plus forts, couper vite les pertes, laisser courir les gains. C'est l'effet le mieux documenté en finance
(« trend following », élan relatif).

Règles, identiques en test et en direct (c'est CE module qui sert aux deux) :
- signal : première clôture journalière au-dessus du plus haut des 20 jours précédents, et prix au-dessus de sa moyenne 200 jours ;
- marché : parmi les 8 plus forts des 20 (élan 6 et 12 mois rapporté à l'agitation), classement refait chaque jour ;
- entrée au prix qui suit la clôture ; stop suiveur à 3 × ATR, distance fixée à l'entrée ; pas d'objectif : le stop encaisse ;
- une position par marché, 6 au maximum, 3 par famille (quatre cryptos, c'est presque un seul pari).
"""
import datetime as dt

import numpy as np
import pandas as pd

from . import config
from . import indicateurs as ind

CASSURE, FILTRE, STOP_ATR = 20, 200, 3.0
NB_FORTS, MAX_POSITIONS, MAX_FAMILLE = 8, 6, 3
CHAUFFE = 260                      # bougies nécessaires avant le premier signal (élan 12 mois)
CLOTURE_UTC = 22                   # une bougie journalière hors crypto est finie à 22 h UTC (New York fermé)
VERSION = "1"


def bougies_finies(df: pd.DataFrame, crypto: bool, maintenant: pd.Timestamp | None = None) -> pd.DataFrame:
    """Retire la journée en cours : une cassure ne compte que si la journée se TERMINE au-dessus."""
    if df is None or df.empty:
        return df
    now = maintenant if maintenant is not None else pd.Timestamp.now("UTC").tz_localize(None)
    fin = df.index[-1].normalize() + pd.Timedelta(hours=24 if crypto else CLOTURE_UTC)
    return df.iloc[:-1] if fin > now else df


def signaux(df: pd.DataFrame) -> pd.Series:
    c = df["Close"]
    au_dessus = c > df["High"].rolling(CASSURE).max().shift(1)
    s = au_dessus & ~au_dessus.shift(1, fill_value=False) & (c > c.rolling(FILTRE).mean())
    s.iloc[:CHAUFFE] = False
    return s


def force(df: pd.DataFrame) -> pd.Series:
    """Élan 6 mois + 12 mois, chacun rapporté à l'agitation du marché : compare équitablement l'or et une crypto."""
    c = df["Close"]
    vol = c.pct_change().rolling(126).std() * np.sqrt(126)
    m6, m12 = (c / c.shift(126) - 1) / vol, (c / c.shift(252) - 1) / (vol * np.sqrt(2))
    return m6.add(m12, fill_value=0).where(m6.notna() | m12.notna())


def trades(df: pd.DataFrame, cout: float = 0.0, financement: float = 0.0) -> tuple[list[dict], bool]:
    """Rejoue les règles sur tout l'historique. Renvoie (trades, signal tout frais sur la dernière bougie ?).

    Réalisme : entrée à l'ouverture suivante ; si le marché ouvre sous le stop, la perte est celle de l'ouverture (plus grande
    que 1 R) ; frais aller-retour et financement de nuit déduits."""
    n = len(df)
    if n < CHAUFFE + 2:
        return [], False
    C, H, L = (df[k].to_numpy(float) for k in ("Close", "High", "Low"))
    O = df["Open"].to_numpy(float) if "Open" in df else C
    O = np.where(np.isfinite(O) & (O > 0), O, C)
    A, S = np.nan_to_num(ind.atr(df).to_numpy(float)), signaux(df).to_numpy(bool)
    jours = df.index.values.astype("datetime64[D]").astype(np.int64)
    out, i = [], 0
    while i < n - 1:
        if not S[i] or not A[i] > 0:
            i += 1
            continue
        e, d = O[i + 1], STOP_ATR * A[i]
        stop, haut, k, r, ouvert = e - d, e, i + 1, None, False
        while True:
            if L[k] <= stop:
                sortie = min(O[k], stop) if k > i + 1 else stop
                r = (sortie - e) / d
                break
            haut = max(haut, H[k])
            if k == n - 1:
                r, ouvert, sortie = (C[k] - e) / d, True, C[k]
                break
            stop = max(stop, haut - d)
            k += 1
        r -= (2 * cout + financement * (jours[k] - jours[i])) * e / d
        out.append({"signal": df.index[i], "fin": df.index[k], "entree": float(e), "distance": float(d), "r": float(r),
                    "ouvert": ouvert, "haut": float(haut), "stop": float(max(stop, haut - d) if ouvert else stop), "jours": int(jours[k] - jours[i])})
        if ouvert:
            return out, False
        i = k
    return out, bool(S[n - 1] and A[n - 1] > 0)


def classement(series: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Rang de chaque marché, jour par jour (0 = le plus fort), avec ce qui était connu ce jour-là."""
    f = pd.DataFrame({t: force(df) for t, df in series.items()}).sort_index().ffill(limit=6)
    return f.rank(axis=1, ascending=False) - 1


def _t(r: np.ndarray, dates: list) -> float:
    """t de Student sur des totaux hebdomadaires : les trades d'une même semaine ne sont pas indépendants."""
    s = pd.Series(r, index=pd.DatetimeIndex(dates)).resample("W").sum()
    return float(s.mean() / s.std() * np.sqrt(len(s))) if len(s) > 3 and s.std() > 0 else 0.0


def portefeuille(tous: list[dict], risque: float = config.RISQUE_PAR_TRADE) -> tuple[list[dict], list[tuple]]:
    """Garde les trades réellement prenables (places limitées), dans l'ordre du temps, et calcule le capital."""
    ouverts, pris, cap, courbe = [], [], 1.0, []

    def fermer(jusqua):
        nonlocal cap, ouverts
        for x in sorted((o for o in ouverts if o["fin"] <= jusqua), key=lambda o: o["fin"]):
            cap *= 1 + x["r"] * risque
            courbe.append((x["fin"], cap))
        ouverts = [o for o in ouverts if o["fin"] > jusqua]
    for x in sorted(tous, key=lambda x: (x["signal"], x["rang"])):
        fermer(x["signal"])
        if len(ouverts) >= MAX_POSITIONS or sum(o["famille"] == x["famille"] for o in ouverts) >= MAX_FAMILLE:
            continue
        ouverts.append(x)
        pris.append(x)
    fermer(pd.Timestamp.max)
    return pris, courbe


def systeme(series: dict[str, pd.DataFrame], maintenant: pd.Timestamp | None = None) -> dict:
    """Tout le système sur les bougies journalières réelles : résultats passés, positions virtuelles, signaux du jour."""
    fam = {a.ticker: a.categorie for a in config.ACTIFS}
    finies = {t: bougies_finies(df, fam.get(t) == "Crypto", maintenant) for t, df in series.items()}
    finies = {t: df for t, df in finies.items() if df is not None and len(df) > CHAUFFE + 2}
    rangs = classement(finies)
    tous, etat = [], {}
    for t, df in finies.items():
        l, frais = trades(df, config.cout(t), config.financement(fam.get(t, "")))
        a = float(ind.atr(df).iloc[-1])
        rang = rangs[t].iloc[-1] if t in rangs else np.nan
        etat[t] = {"rang": None if np.isnan(rang) else int(rang), "fort": bool(rang < NB_FORTS), "signal": frais,
                   "distance": STOP_ATR * a, "plus_haut": float(df["High"].iloc[-CASSURE:].max()), "mm200": float(df["Close"].iloc[-FILTRE:].mean()),
                   "cloture": float(df["Close"].iloc[-1]), "jour": df.index[-1].date().isoformat(), "position": None}
        for x in l:
            i = rangs.index.searchsorted(x["signal"], side="right") - 1
            rg = rangs[t].iloc[i]
            if not (rg < NB_FORTS):
                continue
            tous.append({**x, "ticker": t, "famille": fam.get(t, ""), "rang": float(rg)})
    pris, courbe = portefeuille(tous)
    for x in pris:
        if x["ouvert"]:
            etat[x["ticker"]]["position"] = {"depuis": x["signal"].date().isoformat(), "entree": x["entree"], "stop": x["stop"], "r": x["r"]}
    return {"etat": etat, "bilan": bilan(pris, courbe), "trades": pris}


def bilan(pris: list[dict], courbe: list[tuple]) -> dict | None:
    """Ce qu'aurait donné le système, sans rien cacher : par année, pire baisse, 12 et 36 derniers mois."""
    if len(pris) < 10:
        return None
    r = np.array([x["r"] for x in pris])
    debut, fin = min(x["signal"] for x in pris), max(x["fin"] for x in pris)
    ans = (fin - debut).days / 365.25
    cap = np.array([1.0] + [c for _, c in courbe])
    creux = float((cap / np.maximum.accumulate(cap) - 1).min())
    par_an = {}
    for x in pris:
        a = par_an.setdefault(x["signal"].year, [0, 0.0])
        a[0] += 1
        a[1] += x["r"]
    depuis = lambda m: [x["r"] for x in pris if x["signal"] >= fin - pd.Timedelta(days=30.44 * m)]
    s = pd.Series([c for _, c in courbe], index=pd.DatetimeIndex([d for d, _ in courbe])).resample("ME").last().ffill()
    gains, pertes = r[r > 0].sum(), -r[r <= 0].sum()
    return {"n": len(r), "ans": round(ans, 1), "debut": debut.date().isoformat(), "fin": fin.date().isoformat(), "reussite": float((r > 0).mean()),
            "moyenne_r": float(r.mean()), "pf": float(gains / pertes) if pertes else 99.0, "t": _t(r, [x["signal"] for x in pris]),
            "par_mois": len(r) / ans / 12, "rendement_an": float(cap[-1] ** (1 / ans) - 1), "pire_baisse": creux,
            "duree_jours": float(np.mean([x["jours"] for x in pris])), "gain_moyen": float(r[r > 0].mean()), "perte_moyenne": float(r[r <= 0].mean()),
            "par_an": [{"an": a, "n": n, "r": round(x, 2)} for a, (n, x) in sorted(par_an.items())],
            "r12": round(sum(depuis(12)), 2), "n12": len(depuis(12)), "r36": round(sum(depuis(36)), 2), "n36": len(depuis(36)),
            "courbe": {"t": [int(d.timestamp() // 60) for d in s.index], "c": [round(float(v), 4) for v in s]},
            "calcule_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
