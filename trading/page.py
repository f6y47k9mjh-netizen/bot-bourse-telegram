"""Ce que la page reçoit : le plus léger possible (elle est rechargée toutes les deux minutes sur un téléphone), et déjà calculé.

Les graphiques pèsent 80 % des données : chaque marché a son fichier (graphes/GC_F.json), que la page ouvre seulement quand elle en a besoin.
"""
import datetime as dt
import re

import numpy as np
import pandas as pd

RELIEF_H = 120                                  # heures du paysage de l'accueil : 5 jours


def nom_fichier(ticker: str) -> str:
    """^GSPC -> _GSPC, GC=F -> GC_F : la page applique la même règle."""
    return re.sub(r"[^A-Za-z0-9-]", "_", ticker)


def separer_graphes(actifs: list[dict]) -> dict[str, dict]:
    """Retire les graphiques des données et les rend à part : {marché: {échelle: bougies}}."""
    out = {}
    for a in actifs:
        out[a["ticker"]] = {"1d": a.pop("graphique")}
        for tf, e in a["echelles"].items():
            g = e.pop("graphique", None)
            if g and tf != "1d":
                out[a["ticker"]][tf] = g
    return out


def relief(df: pd.DataFrame | None, maintenant: dt.datetime) -> list[int]:
    """Agitation du marché, heure par heure (la dernière case est l'heure en cours) : 100 = une heure ordinaire de ce marché,
    500 au plus, 0 = fermé."""
    out = [0] * RELIEF_H
    if df is None or df.empty:
        return out
    vue = df.iloc[-RELIEF_H:]
    amplitude = ((vue["High"] - vue["Low"]).abs() / vue["Close"]).fillna(0).to_numpy(float)
    ouvertes = np.sort(amplitude[amplitude > 0])
    if not len(ouvertes):
        return out
    fin = pd.Timestamp(maintenant).tz_convert("UTC").tz_localize(None).floor("h")
    for quand, x in zip(vue.index.floor("h"), amplitude / ouvertes[len(ouvertes) // 2]):
        k = RELIEF_H - 1 - int((fin - quand) / pd.Timedelta(hours=1))
        if 0 <= k < RELIEF_H:
            out[k] = round(100 * min(5.0, float(x)))
    return out


def agitation(df: pd.DataFrame | None) -> float | None:
    """Variance d'une heure de cotation : la page en tire la durée probable d'un trade."""
    c = df["Close"].iloc[-RELIEF_H:] if df is not None and len(df) else []
    return float(f"{np.mean(np.diff(c) ** 2 / np.asarray(c, float)[:-1] ** 2):.4g}") if len(c) > 30 else None


def liens(quotidien: dict[str, pd.DataFrame]) -> dict:
    """Quels marchés bougent ensemble : corrélation (en %) des variations quotidiennes sur 180 jours, chacun avec ses jours de Bourse."""
    v = pd.DataFrame({t: np.log(d["Close"].iloc[-180:]).diff() for t, d in quotidien.items() if d is not None and len(d)})
    c = v.corr(min_periods=40).to_numpy() if len(v) else np.empty((0, 0))
    return {"t": list(v.columns), "c": [[None if i == k or np.isnan(x) else round(100 * float(x)) for k, x in enumerate(ligne)] for i, ligne in enumerate(c)]}


def pendant(journal: list[dict], quotidien: dict[str, pd.DataFrame]) -> dict | None:
    """Ce qu'ont fait l'or, la Bourse et le Bitcoin, simplement achetés et gardés, depuis le premier ordre de l'appli."""
    dates = [j["date"] for j in journal if j.get("tf") and j.get("vers") in ("ACHAT", "VENTE") and j.get("stop") is not None]
    if not dates:
        return None
    depuis, l = min(dates), []
    for t in ("GC=F", "^GSPC", "BTC-USD", "^FCHI"):
        d = quotidien.get(t)
        avant = d["Close"][d.index < pd.Timestamp(depuis[:10])] if d is not None and len(d) else []
        if len(avant):
            c = d["Close"]
            l.append([t, round(float(c.iloc[-1] / avant.iloc[-1] - 1), 4)])
    return {"depuis": depuis, "l": l}


MONNAIES = {"^FCHI": "EUR", "^GDAXI": "EUR", "JPY=X": "JPY"}        # tous les autres marchés sont cotés en dollars


def euro(ticker: str, quotidien: dict[str, pd.DataFrame]) -> float | None:
    """Ce que vaut 1 € dans la monnaie du marché. Le compte est en euros, mais un marché gagne ou perd dans sa propre monnaie : la page
    s'en sert pour que la quantité conseillée fasse perdre exactement la somme affichée."""
    def cours(t):
        d = quotidien.get(t)
        return float(d["Close"].iloc[-1]) if d is not None and len(d) else None
    monnaie, dollar = MONNAIES.get(ticker, "USD"), cours("EURUSD=X")
    if monnaie == "EUR":
        return 1.0
    yen = cours("JPY=X") if monnaie == "JPY" else 1.0
    return dollar * yen if dollar and yen else None
