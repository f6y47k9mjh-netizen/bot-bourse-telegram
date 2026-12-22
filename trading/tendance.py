"""Stratégie de fond : acheter les marchés les plus forts quand ils cassent leur plus haut, et laisser courir.

Pourquoi celle-ci : le 21/12/2026, toute la méthode a été rejouée sur de vrais prix (20 marchés, 12 ans en journalier, frais
et financement de nuit compris, sans jamais utiliser l'avenir ; voir labo/). Résultat : les 12 méthodes classiques n'ont
aucun avantage une fois les frais payés, toutes les ventes perdent, et le 15 minutes est mangé par les frais. Ce qui a
gagné, sur les deux moitiés du temps et quel que soit le réglage : être ACHETEUR des marchés les plus forts, couper vite les
pertes, laisser courir les gains. C'est l'effet le mieux documenté en finance (« trend following », élan relatif).

Vérifiée le 22/12/2026 sur 195 grandes actions que la règle n'avait jamais vues : elle y gagne aussi. La règle des ordres courts
(1 h, 4 h), elle, y perd : son bon score sur nos 20 marchés était de la chance, elle a été retirée.

Règles, identiques en test et en direct (c'est CE module qui sert aux deux) :
- marchés : ceux qui montent sur le long terme (indices, métaux, cryptos). Une monnaie, un baril ou une céréale n'ont pas de
  raison de monter pendant dix ans : dans les tests, y acheter les cassures ne rapporte rien une fois les frais payés ;
- actions : chaque jour, les 20 plus échangées en dollars, à demi-mise (elles rapportent deux fois moins par ordre) ;
- signal : première clôture journalière au-dessus du plus haut des 20 jours précédents, prix au-dessus de sa moyenne 200 jours,
  marché parmi les plus forts du moment (élan 6 et 12 mois rapporté à l'agitation, classement refait chaque jour) ;
- entrée à l'ouverture suivante, stop de départ à 3 × ATR (c'est le « 1 R » : la perte acceptée) ;
- pas d'objectif : une fois par semaine, après la clôture du jeudi, le stop remonte à 4 × ATR sous la plus haute clôture
  depuis l'entrée (jamais plus bas). C'est lui qui encaisse le gain. Remonté chaque jour, il coupe les gains trop tôt ;
- renforcer : si un marché déjà acheté refait une première clôture au-dessus de son plus haut, on rachète à demi-mise (2 positions
  par marché au maximum). Dans les tests, ces renforts sont les meilleurs ordres : on ajoute à ce qui gagne, jamais à ce qui perd ;
- 20 positions au maximum, 3 par famille ou par secteur (quatre cryptos, c'est presque un seul pari) ;
- rejoindre : une position ouverte depuis moins de 3 semaines peut encore être prise, au prix du moment et avec le stop du moment.
  Dans les tests, ces entrées en retard valent presque les entrées à l'heure ; après 6 semaines, elles ne valent plus rien.
"""
import datetime as dt
import itertools

import numpy as np
import pandas as pd

from . import config
from . import indicateurs as ind

FAMILLES = ("Métaux précieux", "Métaux industriels", "Indices actions", "Crypto")
CASSURE, FILTRE = 20, 200
STOP_ATR, SUIVI_ATR, JOUR_SUIVI = 3.0, 4.0, 3      # stop de départ ; stop suiveur ; remonté après la clôture du jeudi
NB_FORTS = 8                                       # marchés : les 8 plus forts des 13
NB_ACTIONS, NB_ACTIONS_FORTES = 20, 10             # actions : la moitié la plus forte des 20 plus échangées en dollars
MAX_POSITIONS, MAX_FAMILLE, MAX_MARCHE = 20, 3, 2
MISE_ACTION, MISE_RENFORT = 0.5, 0.5
REJOINDRE_JOURS, REJOINDRE_ATR = 21, 1.5           # jusqu'à quand, et à quelle distance minimale du stop, on peut encore entrer
CHAUFFE = 260                      # bougies nécessaires avant le premier signal (élan 12 mois)
CLOTURE_UTC = 22                   # une bougie journalière hors crypto est finie à 22 h UTC (New York fermé)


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


def stops(clotures: np.ndarray, jours: np.ndarray, entree: float, depart: float, suivi: float) -> np.ndarray:
    """Stop en vigueur APRÈS chaque clôture depuis l'entrée. Remonté une fois par semaine (jours : 0 = lundi), jamais baissé."""
    haut = np.maximum(np.maximum.accumulate(clotures), entree)
    return np.maximum(np.maximum.accumulate(np.where(jours == JOUR_SUIVI, haut - suivi, -np.inf)), depart)


def trades(df: pd.DataFrame, cout: float = 0.0, financement: float = 0.0, permis: np.ndarray | None = None) -> list[dict]:
    """Ce que donne chaque signal de l'historique, pris isolément (le tri des places se fait dans `portefeuille`).
    `permis` : jours où le marché fait partie des plus forts (les autres signaux sont ignorés).
    Le signal de la dernière bougie est « en attente » : il sera pris à la prochaine ouverture.

    Réalisme : entrée à l'ouverture suivante ; si le marché ouvre sous le stop, la perte est celle de l'ouverture (plus grande
    que 1 R) ; frais aller-retour et financement de nuit déduits."""
    n = len(df)
    if n < CHAUFFE + 2:
        return []
    C, L = df["Close"].to_numpy(float), df["Low"].to_numpy(float)
    O = df["Open"].to_numpy(float) if "Open" in df else C
    O = np.where(np.isfinite(O) & (O > 0), O, C)
    A = np.nan_to_num(ind.atr(df).to_numpy(float))
    S = signaux(df).to_numpy(bool) & (A > 0)
    if permis is not None:
        S &= permis
    date, semaine = df.index.values.astype("datetime64[D]").astype(np.int64), df.index.day_of_week.to_numpy()
    out = []
    for i in np.flatnonzero(S[:-1]):
        e, d = O[i + 1], STOP_ATR * A[i]
        apres = stops(C[i + 1:], semaine[i + 1:], e, e - d, SUIVI_ATR * A[i])
        vigueur = np.r_[e - d, apres[:-1]]
        touche = np.flatnonzero(L[i + 1:] <= vigueur)
        ouvert = len(touche) == 0
        j = len(vigueur) - 1 if ouvert else int(touche[0])
        k = i + 1 + j
        sortie = C[k] if ouvert else min(O[k], vigueur[j])
        nuits = int(date[k] - date[i + 1])
        out.append({"signal": df.index[i], "fin": df.index[k], "entree": float(e), "distance": float(d), "suivi": float(SUIVI_ATR * A[i]),
                    "ouvert": ouvert, "attente": False, "jours": nuits, "haut": float(max(e, C[i + 1:k + 1].max())),
                    "r": float((sortie - e) / d - (2 * cout + financement * nuits) * e / d), "stop": float(apres[-1] if ouvert else vigueur[j])})
    if S[n - 1]:
        out.append({"signal": df.index[-1], "fin": pd.Timestamp.max, "entree": None, "distance": float(STOP_ATR * A[-1]), "suivi": float(SUIVI_ATR * A[-1]),
                    "ouvert": True, "attente": True, "jours": 0, "haut": None, "r": 0.0, "stop": None})
    return out


def familles() -> dict[str, str]:
    """Famille (ou secteur) de chaque marché suivi par la stratégie."""
    return {**{a.ticker: a.categorie for a in config.ACTIFS if a.categorie in FAMILLES}, **{t: secteur for t, (_, secteur) in config.ACTIONS.items()}}


def plus_echangees(series: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Vrai, jour par jour, pour les actions les plus échangées en dollars sur les 60 derniers jours."""
    v = pd.DataFrame({t: (d["Close"] * d["Volume"]).rolling(60, min_periods=40).mean() for t, d in series.items()})
    return v.sort_index().ffill(limit=6).rank(axis=1, ascending=False) <= NB_ACTIONS


def classement(series: dict[str, pd.DataFrame], eligibles: pd.DataFrame | None = None) -> pd.DataFrame:
    """Rang de chaque marché, jour par jour (0 = le plus fort), avec ce qui était connu ce jour-là."""
    f = pd.DataFrame({t: force(df) for t, df in series.items()}).sort_index().ffill(limit=6)
    if eligibles is not None:
        f = f.where(eligibles.reindex(index=f.index, columns=f.columns, fill_value=False))
    return f.rank(axis=1, ascending=False) - 1


def _t(r: np.ndarray, dates: list) -> float:
    """t de Student sur des totaux hebdomadaires : les trades d'une même semaine ne sont pas indépendants."""
    s = pd.Series(r, index=pd.DatetimeIndex(dates)).resample("W").sum()
    return float(s.mean() / s.std() * np.sqrt(len(s))) if len(s) > 3 and s.std() > 0 else 0.0


def portefeuille(tous: list[dict], risque: float = config.RISQUE_PAR_TRADE) -> tuple[list[dict], list[tuple]]:
    """Garde les trades réellement prenables, dans l'ordre du temps, et calcule le capital. Le même jour : les nouveaux marchés
    d'abord (le plus fort en tête), les renforts ensuite. Les trades écartés reçoivent la raison dans `refus`."""
    ouverts, pris, cap, courbe = [], [], 1.0, []

    def fermer(jusqua=None):
        """Encaisse les trades finis à cette date. Sans date : la fin du test, les positions encore ouvertes comptent à leur dernier prix."""
        nonlocal cap, ouverts
        finis = [o for o in ouverts if jusqua is None or (o["fin"] <= jusqua and not o["ouvert"])]
        for x in sorted((o for o in finis if not o.get("attente")), key=lambda o: o["fin"]):
            cap *= 1 + x["r"] * risque * x["mise"]
            courbe.append((x["fin"], cap))
        ouverts = [o for o in ouverts if not any(o is f for f in finis)]
    deja = lambda x: sum(o["ticker"] == x["ticker"] for o in ouverts)
    for jour, groupe in itertools.groupby(sorted(tous, key=lambda x: x["signal"]), key=lambda x: x["signal"]):
        fermer(jour)
        for x in sorted(groupe, key=lambda x: (deja(x), x["rang"])):
            n = deja(x)
            refus = "marche" if n >= MAX_MARCHE else "places" if len(ouverts) >= MAX_POSITIONS else \
                "famille" if sum(o["famille"] == x["famille"] for o in ouverts) >= MAX_FAMILLE else None
            if refus:
                x["refus"] = refus
                continue
            x = {**x, "renfort": n, "mise": x.get("mise", 1.0) * (MISE_RENFORT if n else 1.0)}
            ouverts.append(x)
            pris.append(x)
    fermer()
    return pris, courbe


def systeme(series: dict[str, pd.DataFrame], maintenant: pd.Timestamp | None = None) -> dict:
    """Tout le système sur les bougies journalières réelles : résultats passés, positions du portefeuille type, signaux du jour."""
    fam = familles()
    finies = {t: bougies_finies(df, fam[t] == "Crypto", maintenant) for t, df in series.items() if t in fam}
    finies = {t: df for t, df in finies.items() if df is not None and len(df) > CHAUFFE + 2}
    tous, etat = [], {}
    for action, nb in ((True, NB_ACTIONS_FORTES), (False, NB_FORTS)):
        panier = {t: df for t, df in finies.items() if (t in config.ACTIONS) == action}
        if not panier:
            continue
        rangs = classement(panier, plus_echangees(panier) if action else None)
        for t, df in panier.items():
            r = rangs[t].reindex(df.index).to_numpy(float)
            mise = MISE_ACTION if action else 1.0
            l = [{**x, "ticker": t, "famille": fam[t], "mise": mise, "rang": float(r[df.index.get_loc(x["signal"])])} for x in trades(df, config.cout(t), nuit(t), r < nb)]
            tous += l
            C = df["Close"]
            etat[t] = {"famille": fam[t], "action": action, "mise": mise, "rang": None if np.isnan(r[-1]) else int(r[-1]),
                       "sur": NB_ACTIONS if action else len(panier), "fort": bool(r[-1] < nb), "signal": bool(l and l[-1]["attente"]), "refus": None,
                       "atr": float(ind.atr(df).iloc[-1]), "plus_haut": float(df["High"].iloc[-CASSURE:].max()), "mm200": float(C.iloc[-FILTRE:].mean()),
                       "au_dessus": bool(C.iloc[-1] > df["High"].iloc[-CASSURE - 1:-1].max()), "cloture": float(C.iloc[-1]),
                       "jour": df.index[-1].date().isoformat(), "positions": []}
    pris, courbe = portefeuille(tous)
    for x in tous:
        if x["attente"]:
            etat[x["ticker"]]["refus"] = x.get("refus")
    for x in pris:
        if x["ouvert"]:
            etat[x["ticker"]]["positions"].append({"signal": x["signal"].date().isoformat(), **{k: x[k] for k in (
                "attente", "entree", "distance", "suivi", "haut", "stop", "r", "jours", "renfort", "mise")}})
    return {"etat": etat, "bilan": bilan(pris, courbe), "trades": pris, "jours": finies}


def nuit(ticker: str) -> float:
    """Financement de nuit payé par jour : aucun sur les cryptos et les actions, que l'appli fait trader sans levier (1:1)."""
    famille = familles().get(ticker, "")
    return 0.0 if famille == "Crypto" or ticker in config.ACTIONS else config.financement(famille)


def bilan(pris: list[dict], courbe: list[tuple]) -> dict | None:
    """Ce qu'aurait donné le système, sans rien cacher : par année, pire baisse, plus longue série de pertes, 12 et 36 derniers mois."""
    pris = [x for x in pris if not x.get("attente")]
    if len(pris) < 10:
        return None
    r = np.array([x["r"] for x in pris])
    debut, fin = min(x["signal"] for x in pris), max(x["fin"] for x in pris)
    ans = (fin - debut).days / 365.25
    cap = pd.Series([1.0] + [c for _, c in courbe], index=pd.DatetimeIndex([debut] + [d for d, _ in courbe]))
    a_la_fin = lambda annee: float(cap[cap.index.year <= annee].iloc[-1]) if annee >= debut.year else 1.0
    par_an = [{"an": a, "n": sum(x["signal"].year == a for x in pris), "r": round(sum(x["r"] for x in pris if x["signal"].year == a), 2),
               "perf": a_la_fin(a) / a_la_fin(a - 1) - 1} for a in range(debut.year, fin.year + 1)]

    def recents(mois):
        d = fin - pd.DateOffset(months=mois)
        avant = cap[cap.index <= d]
        return {"n": sum(x["signal"] > d for x in pris), "perf": float(cap.iloc[-1] / (avant.iloc[-1] if len(avant) else 1.0) - 1)}
    pire, serie = 0, 0
    for x in sorted(pris, key=lambda x: x["fin"]):
        serie = serie + 1 if x["r"] <= 0 else 0
        pire = max(pire, serie)
    mois = cap.resample("ME").last().ffill()
    gains, pertes = r[r > 0], r[r <= 0]
    return {"n": len(r), "ans": round(ans, 1), "debut": debut.date().isoformat(), "fin": fin.date().isoformat(), "reussite": float((r > 0).mean()),
            "moyenne_r": float(r.mean()), "t": _t(r, [x["signal"] for x in pris]), "par_mois": len(r) / ans / 12,
            "gain_moyen": float(gains.mean()) if len(gains) else 0.0, "perte_moyenne": float(pertes.mean()) if len(pertes) else 0.0,
            "rendement_an": float(cap.iloc[-1] ** (1 / ans) - 1), "pire_baisse": float((cap / cap.cummax() - 1).min()), "pertes_de_suite": pire,
            "duree_jours": float(np.mean([x["jours"] for x in pris])), "par_an": par_an, "m12": recents(12), "m36": recents(36),
            "courbe": {"t": [int(d.timestamp() // 60) for d in mois.index], "c": [round(float(v), 4) for v in mois]},
            "calcule_le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
