"""Moteur de décision : combine stratégies pondérées par backtest, intermarché et actualités."""
import copy
import hashlib
import pickle
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import actualites, config, intermarche, robustesse
from . import indicateurs as ind
from .backtest import Resultat, evaluer, rendements_strategie
from .donnees import CACHE
from .strategies import STRATEGIES

JOURS_VALIDATION = 252  # dernière année = hors échantillon pour mesurer honnêtement l'ensemble


@dataclass
class Signal:
    actif: config.Actif
    date: pd.Timestamp
    prix: float
    decision: str                 # ACHAT / VENTE / NEUTRE
    score: float                  # [-1, 1]
    confiance: str
    score_technique: float
    score_intermarche: float
    score_news: float
    votes: dict                   # stratégie -> (position, poids)
    perf_strategies: dict         # stratégie -> Resultat (historique complet)
    perf_ensemble_oos: Resultat   # ensemble sur la dernière année, poids appris AVANT
    perf_buy_hold_oos: Resultat
    stop: float = np.nan
    tp1: float = np.nan
    tp2: float = np.nan
    atr: float = np.nan
    taille: float = 0.0           # unités de l'actif
    montant: float = 0.0          # € exposés
    raisons: list = field(default_factory=list)
    news: dict = field(default_factory=dict)
    alertes: list = field(default_factory=list)
    sorties: dict = field(default_factory=dict)   # sens -> sortie anticipée testée ("neutre", "inverse" ou None)
    validation: "robustesse.Validation | None" = None   # examen statistique de l'ordre (si ACHAT/VENTE)


def calculer_positions(df: pd.DataFrame) -> dict[str, pd.Series]:
    return {nom: f(df).reindex(df.index).fillna(0.0) for nom, f in STRATEGIES.items()}


def poids_depuis_backtest(df, positions, fin=None) -> tuple[dict, dict]:
    """Poids = Sharpe positif de chaque stratégie (les perdantes sont exclues)."""
    perfs, poids = {}, {}
    for nom, pos in positions.items():
        sous_df, sous_pos = (df, pos) if fin is None else (df.iloc[:fin], pos.iloc[:fin])
        res = evaluer(rendements_strategie(sous_df, sous_pos), sous_pos)
        perfs[nom] = res
        poids[nom] = max(res.sharpe, 0.0)
    if sum(poids.values()) == 0:  # aucune stratégie rentable : on ne prend pas position
        poids = {k: 0.0 for k in poids}
    return poids, perfs


def score_ensemble(positions: dict, poids: dict) -> pd.Series:
    total = sum(poids.values())
    if total == 0:
        return pd.Series(0.0, index=next(iter(positions.values())).index)
    return sum(positions[k] * w for k, w in poids.items()) / total


def positions_ensemble(score: pd.Series, seuil: float = config.SEUIL_ACHAT) -> pd.Series:
    return pd.Series(np.where(score > seuil, 1.0, np.where(score < -seuil, -1.0, 0.0)), index=score.index)


CACHE_LOURD_MIN = 60
VERSION_CALCUL = "4"   # à changer quand la méthode de test change : le cache lourd est alors recalculé   # le calcul lourd (tests sur l'historique) est refait environ une fois par heure


def _calcul_lourd(df, positions) -> dict:
    """Tout ce qui dépend de l'historique et change lentement : poids des stratégies, validation hors
    échantillon, et examen de l'ordre exact dans les deux sens."""
    fin = len(df) - JOURS_VALIDATION
    poids_train, _ = poids_depuis_backtest(df, positions, fin)
    pos_ens = positions_ensemble(score_ensemble(positions, poids_train))
    oos = df.index[fin:]
    perf_oos = evaluer(rendements_strategie(df, pos_ens).loc[oos], pos_ens.loc[oos])
    perf_bh = evaluer(df["Close"].pct_change().loc[oos], pd.Series(1.0, index=df.index).loc[oos])
    poids, perfs = poids_depuis_backtest(df, positions)
    pos_wf = robustesse.ensemble_walk_forward(df, positions, poids_depuis_backtest, score_ensemble, positions_ensemble)
    validations = {sens: robustesse.valider(df, pos_wf, sens, []) for sens in (1, -1)}
    return {"poids": poids, "perfs": perfs, "perf_oos": perf_oos, "perf_bh": perf_bh, "validations": validations,
            "calcule_le": time.time()}


def _lourd_en_cache(cle: str | None, df, positions) -> dict:
    """Lit le calcul lourd en cache s'il a moins d'une heure (avec un décalage propre à chaque marché, pour
    étaler les recalculs dans le temps), sinon le refait et l'enregistre."""
    if not cle:
        return _calcul_lourd(df, positions)
    fichier = CACHE / "lourd" / (hashlib.md5(f"{VERSION_CALCUL}|{cle}".encode()).hexdigest() + ".pkl")
    duree = (CACHE_LOURD_MIN + int(hashlib.md5(cle.encode()).hexdigest(), 16) % 20) * 60
    try:
        lourd = pickle.loads(fichier.read_bytes())
        if time.time() - lourd["calcule_le"] < duree:
            return lourd
    except Exception:
        pass
    lourd = _calcul_lourd(df, positions)
    try:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(pickle.dumps(lourd))
    except Exception:
        pass
    return lourd


def analyser_actif(actif: config.Actif, df: pd.DataFrame, ctx_macro: dict, avec_news: bool = True,
                   capital: float = config.CAPITAL_DEFAUT, news: dict | None = None,
                   cle_cache: str | None = None) -> Signal | None:
    """`news` : actualités déjà analysées (réutilisées pour toutes les échelles d'un même marché).
    `cle_cache` : active le cache du calcul lourd (signal du moment recalculé à chaque fois)."""
    if df is None or len(df) < 300:
        return None
    df = df.copy()
    df.attrs["cout"] = config.cout(actif.ticker)
    positions = calculer_positions(df)
    lourd = _lourd_en_cache(cle_cache, df, positions)
    perf_oos, perf_bh, poids, perfs = lourd["perf_oos"], lourd["perf_bh"], lourd["poids"], lourd["perfs"]
    tech = float(score_ensemble(positions, poids).iloc[-1])
    nb_retenues = sum(w > 0 for w in poids.values())
    if nb_retenues < 3:  # signal fragile : il repose sur trop peu de stratégies rentables
        tech *= nb_retenues / 3
    votes = {k: (float(positions[k].iloc[-1]), poids[k]) for k in positions}

    s_inter, raisons = intermarche.score(actif.categorie, actif.nom, ctx_macro)
    news_fournies = news
    news = news_fournies or {"score": 0.0, "nb": 0, "top": [], "evenements": []}
    if avec_news and news_fournies is None:
        news = actualites.analyser(actualites.recuperer(actif.requete_news),
                                   actif.mots_cles_haussiers, actif.mots_cles_baissiers)

    score = config.POIDS_TECHNIQUE * tech + config.POIDS_INTERMARCHE * s_inter + config.POIDS_NEWS * news["score"]
    decision = "ACHAT" if score >= config.SEUIL_ACHAT else "VENTE" if score <= config.SEUIL_VENTE else "NEUTRE"
    composantes = [c for c in (tech, s_inter, news["score"]) if abs(c) > 0.05]
    accord = all(np.sign(c) == np.sign(score) for c in composantes)
    confiance = "Forte" if abs(score) > 0.6 and accord else "Moyenne" if abs(score) > 0.4 else "Faible"

    prix = float(df["Close"].iloc[-1])
    a = float(ind.atr(df).iloc[-1])
    sig = Signal(actif, df.index[-1], prix, decision, score, confiance, tech, s_inter, news["score"],
                 votes, perfs, perf_oos, perf_bh, atr=a, raisons=raisons, news=news)

    sig.sorties = {sens: (v.regle[4] if v.regle and len(v.regle) > 4 else None)
                   for sens, v in lourd["validations"].items()}
    if decision != "NEUTRE" and a > 0:
        sens = 1 if decision == "ACHAT" else -1
        sig.stop = prix - sens * config.MULT_ATR_STOP * a
        sig.tp1 = prix + sens * config.MULT_ATR_TP1 * a
        sig.tp2 = prix + sens * config.MULT_ATR_TP2 * a
        unites = capital * config.RISQUE_PAR_TRADE / (config.MULT_ATR_STOP * a)
        sig.taille = min(unites, capital / prix)  # jamais de levier implicite
        sig.montant = sig.taille * prix

    # Alertes de contexte
    atr_pct = (ind.atr(df) / df["Close"]).dropna()
    if len(atr_pct) > 252 and atr_pct.iloc[-1] > atr_pct.iloc[-252:].quantile(0.9):
        sig.alertes.append("Volatilité dans le top 10 % de l'année : réduire la taille")
    if news["evenements"]:
        sig.alertes.append("Événements dans l'actualité : " + ", ".join(news["evenements"]))
    r14 = float(ind.rsi(df["Close"], 14).iloc[-1])
    if decision == "ACHAT" and r14 > 75:
        sig.alertes.append(f"RSI14 = {r14:.0f} (suracheté) : préférer une entrée sur repli")
    if decision == "VENTE" and r14 < 25:
        sig.alertes.append(f"RSI14 = {r14:.0f} (survendu) : risque de rebond technique")
    if nb_retenues < 3:
        sig.alertes.append(f"Seulement {nb_retenues} stratégie(s) rentable(s) sur cet actif : score technique réduit")
    if perf_oos.sharpe < 0:
        sig.alertes.append("L'ensemble a perdu de l'argent sur la période récente sur cet actif : signal peu fiable")
    if decision != "NEUTRE":
        sens = 1 if decision == "ACHAT" else -1
        sig.validation = v = copy.deepcopy(lourd["validations"][sens])
        if any("Volatilité" in x for x in sig.alertes):   # condition du moment, vérifiée à chaque passage
            v.motifs.append("volatilité extrême en ce moment")
            v.valide = False
        dist = robustesse.niveaux_actuels(df, sens, tuple(v.regle))
        if dist:  # même règle que celle testée : l'ordre conseillé est exactement l'ordre validé
            d_sl, d_tp = dist
            v.k_sl, v.k_tp = d_sl / a, d_tp / a
            sig.stop, sig.tp1, sig.tp2 = prix - sens * d_sl, prix + sens * d_sl, prix + sens * d_tp
            sig.taille = min(capital * config.RISQUE_PAR_TRADE / d_sl, capital / prix)
            sig.montant = sig.taille * prix
    return sig
