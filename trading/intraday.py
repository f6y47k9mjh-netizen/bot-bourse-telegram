"""Analyse court terme (bougies 15 min et 1 h) : quand agir, et quoi surveiller dans les prochaines heures.

Deux usages :
1. TIMING d'un ordre validé (analyse quotidienne) : « maintenant » ou « attends que le prix revienne vers X ».
2. REPÉRAGES « bientôt » : niveaux clés proches (Fibonacci, plus haut / plus bas récents, pivots du jour)
   dans le sens de la tendance, avec une estimation du temps pour les atteindre.

Les repérages ne sont PAS des ordres validés : ils disent où regarder, pas quoi faire.
"""
import math

import pandas as pd

from . import indicateurs as ind

FIBO = (0.382, 0.5, 0.618)
BOUGIES_SWING = 120          # ~5 jours de bougies 1 h pour repérer le dernier mouvement
DISTANCE_MAX_ATR_1H = 3.0    # au-delà, le niveau est trop loin pour « bientôt »
DISTANCE_MIN_ATR_1H = 0.3    # en deçà, le prix est déjà dessus : ce n'est pas un repérage utile
MARCHE_FERME_APRES_MIN = 75  # pas de nouvelle bougie depuis 75 min = marché fermé


def _eta_minutes(distance: float, sigma_15m: float) -> float:
    """Temps typique pour parcourir `distance` quand le prix bouge de sigma par 15 min (marche aléatoire)."""
    if sigma_15m <= 0:
        return math.inf
    return max(15.0, (distance / sigma_15m) ** 2 * 15.0)


def eta_texte(minutes: float) -> str:
    if minutes == math.inf or minutes > 8 * 60:
        return "plus tard (pas aujourd'hui)"
    if minutes < 25:
        return "d'ici 15 min environ"
    if minutes < 50:
        return "d'ici 30 min environ"
    if minutes < 100:
        return "d'ici 1 h environ"
    return f"d'ici {round(minutes / 60)} h environ"


def niveaux_cles(df1h: pd.DataFrame, finies: pd.DataFrame) -> list[dict]:
    """Niveaux de prix où le marché a tendance à réagir. `finies` : les journées terminées, la veille en dernier."""
    out = []
    vue = df1h.iloc[-BOUGIES_SWING:]
    if len(vue) >= 20:
        i_haut, i_bas = vue["High"].values.argmax(), vue["Low"].values.argmin()
        haut, bas = float(vue["High"].iloc[i_haut]), float(vue["Low"].iloc[i_bas])
        out += [{"prix": haut, "nom": "plus haut des derniers jours"},
                {"prix": bas, "nom": "plus bas des derniers jours"}]
        if haut > bas:
            montee = i_haut > i_bas  # le dernier mouvement est une hausse : on mesure le repli depuis le haut
            for r in FIBO:
                p = haut - r * (haut - bas) if montee else bas + r * (haut - bas)
                out.append({"prix": p, "nom": f"Fibonacci {r * 100:.1f} %".replace(".", ",")})
    if len(finies):
        h, b, c = (float(finies[k].iloc[-1]) for k in ("High", "Low", "Close"))
        pivot = (h + b + c) / 3
        out += [{"prix": pivot, "nom": "pivot du jour"},
                {"prix": 2 * pivot - b, "nom": "résistance du jour (R1)"},
                {"prix": 2 * pivot - h, "nom": "support du jour (S1)"}]
    return out


def analyser(df15: pd.DataFrame, df1h: pd.DataFrame, jour: pd.DataFrame, decision_jour: str,
             maintenant: pd.Timestamp | None = None) -> dict | None:
    if df15 is None or len(df15) < 60 or df1h is None or len(df1h) < 60:
        return None
    maintenant = maintenant or pd.Timestamp.utcnow().tz_localize(None)
    prix = float(df15["Close"].iloc[-1])
    derniere = df15.index[-1]
    ouvert = (maintenant - derniere).total_seconds() / 60 < MARCHE_FERME_APRES_MIN
    finies = jour[jour.index < derniere.normalize()]     # l'historique est relu toutes les 6 h : la journée en cours n'y est pas toujours

    c1h = df1h["Close"]
    ema20, ema50 = ind.ema(c1h, 20).iloc[-1], ind.ema(c1h, 50).iloc[-1]
    court = 1 if prix > ema20 > ema50 else -1 if prix < ema20 < ema50 else 0
    rsi15 = float(ind.rsi(df15["Close"], 14).iloc[-1])
    atr1h = float(ind.atr(df1h, 14).iloc[-1])
    sigma = float(df15["Close"].diff().iloc[-200:].std())

    sens_jour = {"ACHAT": 1, "VENTE": -1}.get(decision_jour, 0)
    sens = sens_jour or court

    niveaux = [n for n in niveaux_cles(df1h, finies)
               if DISTANCE_MIN_ATR_1H * atr1h <= abs(n["prix"] - prix) <= DISTANCE_MAX_ATR_1H * atr1h]
    reperages = []
    if sens and ouvert:
        for n in niveaux:
            dist = n["prix"] - prix
            eta = _eta_minutes(abs(dist), sigma)
            if sens > 0 and dist < 0:       # tendance haussière, niveau en dessous : acheter le repli
                quoi = "rebond"
            elif sens > 0 and dist > 0:     # niveau au-dessus : cassure possible
                quoi = "cassure"
            elif sens < 0 and dist > 0:     # tendance baissière, niveau au-dessus : vendre le rebond
                quoi = "rebond"
            else:
                quoi = "cassure"
            reperages.append({"type": quoi, "sens": sens, "prix": n["prix"], "niveau": n["nom"],
                              "distance_pct": dist / prix, "eta_min": eta, "eta": eta_texte(eta)})
        # Les repérages les plus proches dans le temps d'abord, un seul par type
        reperages.sort(key=lambda r: r["eta_min"])
        vus, uniques = set(), []
        for r in reperages:
            if r["type"] not in vus:
                vus.add(r["type"])
                uniques.append(r)
        reperages = [r for r in uniques if r["eta_min"] <= 8 * 60]

    # Timing d'un ordre validé
    timing, prix_ideal = None, None
    if sens_jour:
        trop_tendu = (sens_jour > 0 and rsi15 > 70) or (sens_jour < 0 and rsi15 < 30)
        contre = court == -sens_jour
        if not ouvert:
            timing = "ferme"
        elif trop_tendu or contre:
            timing = "attendre"
            candidats = [r for r in reperages if r["type"] == "rebond"]
            prix_ideal = candidats[0]["prix"] if candidats else float(ema20)
        else:
            timing = "maintenant"

    return {"prix": prix, "heure": derniere.isoformat(), "ouvert": ouvert, "tendance_courte": court,
            "rsi15": rsi15, "timing": timing, "prix_ideal": prix_ideal, "reperages": reperages,
            "variation_jour": float(prix / finies["Close"].iloc[-1] - 1) if len(finies) else None}
