"""Ordres de la stratégie de fond, en direct : du portefeuille type (tendance.systeme) aux ordres du journal, puis leur suivi.

- Un ordre par position du portefeuille type, jamais deux fois le même (identifiant : marché + jour du signal).
- Donné au premier passage où le marché est ouvert, entre 7 h et 22 h heure de Paris, au vrai prix du moment.
- Si l'ordre n'a pas pu être donné à temps (panne, jour férié), il l'est ensuite tant que la tendance est jeune : « rejoindre ».
- Suivi sur les vraies bougies de 15 minutes. Le stop se décide à la clôture du jeudi et vaut à partir du vendredi 7 h : personne
  ne remonte un stop en dormant, les résultats affichés ne font pas semblant.
"""
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import config, tendance

TF = "fond"
PARIS = ZoneInfo("Europe/Paris")
HEURES = range(7, 22)                   # heures de Paris où un ordre peut être donné
EFFET_H = 30                            # un stop décidé à la clôture du jour J vaut à partir de J+1, 6 h UTC
RELEVE_MIN_R = 0.1                      # on ne dérange pas pour moins
MEME_SIGNAL_J = 5
POINTS = 90                             # points de la courbe d'un ordre fini
ECHELLE = 0.4                           # prix du moment à plus de 40 % de la dernière clôture : échelles différentes (action divisée), on attend


def nom(ticker: str) -> str:
    return config.ACTIONS[ticker][0] if ticker in config.ACTIONS else next((a.nom for a in config.ACTIFS if a.ticker == ticker), ticker)


def nouveaux(etats: dict, journal: list[dict], cours: dict, maintenant: dt.datetime) -> list[dict]:
    """Ordres à donner maintenant. `cours` : ticker -> {"prix", "ouvert"}."""
    local = maintenant.astimezone(PARIS)
    if local.hour not in HEURES:
        return []
    miens, out = [j for j in journal if j.get("tf") == TF], []
    jour = dt.date.fromisoformat
    for ticker, e in etats.items():
        c = cours.get(ticker) or {}
        if not c.get("ouvert") or not c.get("prix") or abs(c["prix"] / e["cloture"] - 1) > ECHELLE:
            continue
        for p in e["positions"]:
            # le même signal peut glisser de quelques jours quand Yahoo corrige son historique : c'est toujours le même ordre
            if any(j["ticker"] == ticker and j["renfort"] == p["renfort"] and abs((jour(j["signal"]) - jour(p["signal"])).days) <= MEME_SIGNAL_J for j in miens):
                continue
            prix, rejoint = float(c["prix"]), not p["attente"]
            stop, haut = (p["stop"], max(p["haut"], prix)) if rejoint else (prix - p["distance"], prix)
            if rejoint and ((local.date() - jour(p["signal"])).days > tendance.REJOINDRE_JOURS or prix - stop < tendance.REJOINDRE_ATR * e["atr"]
                            or any(j["ticker"] == ticker and j["resultat"] == "en_cours" for j in miens + out)):
                continue
            out.append({"id": f"{ticker}|{p['signal']}", "date": maintenant.astimezone(dt.timezone.utc).isoformat(timespec="minutes"), "ticker": ticker, "nom": nom(ticker), "tf": TF,
                        "de": "NEUTRE", "vers": "ACHAT", "prix": prix, "stop": stop, "tp1": None, "tp2": None, "be": False,
                        "risque": config.RISQUE_PAR_TRADE * p["mise"], "signal": p["signal"], "renfort": p["renfort"], "rejoint": rejoint,
                        "suivi": p["suivi"], "haut": haut, "stop_actuel": stop, "releves": [], "resultat": "en_cours", "r_actuel": 0.0,
                        "repere": [e["jour"], e["cloture"]]})
    return out


def division(j: dict, jours: pd.DataFrame | None) -> None:
    """Action divisée (« split ») : la Bourse recalcule tout l'historique. Les prix de l'ordre suivent, la position ne change pas."""
    jour, cloture = j.get("repere") or (None, None)
    if not cloture or jours is None or pd.Timestamp(jour) not in jours.index:
        return
    actuelle = float(jours.loc[pd.Timestamp(jour), "Close"])
    k = actuelle / cloture
    if abs(k - 1) < 0.15:               # dividendes : quelques dixièmes de pour cent, sans effet sur l'ordre
        return
    for cle in ("prix", "stop", "stop_actuel", "haut", "suivi"):
        j[cle] *= k
    j["releves"] = [{**x, "stop": x["stop"] * k} for x in j["releves"]]
    j["repere"] = [jour, actuelle]


def paliers(j: dict, jours: pd.DataFrame | None) -> list[tuple[pd.Timestamp, float]]:
    """Montées du stop depuis l'entrée : (à partir de quand, niveau). `jours` : bougies journalières FINIES."""
    if jours is None or jours.empty:
        return []
    d = jours[jours.index.normalize() >= pd.Timestamp(j["date"][:10])]
    if d.empty:
        return []
    s = tendance.stops(d["Close"].to_numpy(float), d.index.day_of_week.to_numpy(), j["haut"], j["stop"], j["suivi"])
    out, dernier, pas = [], j["stop"], RELEVE_MIN_R * (j["prix"] - j["stop"])
    for jour, niveau in zip(d.index.normalize(), s):
        if niveau >= dernier + pas - 1e-9:
            out.append((jour + pd.Timedelta(hours=EFFET_H), float(niveau)))
            dernier = niveau
    return out


def _utc(date: str) -> pd.Timestamp:
    t = pd.Timestamp(date)
    return t.tz_convert("UTC").tz_localize(None) if t.tz is not None else t


def courbe(jours: pd.DataFrame | None, debut: str) -> dict | None:
    """Prix d'un ordre fini, gardés avec lui pour la page : une clôture par jour, du mois d'avant l'entrée jusqu'à aujourd'hui (temps en minutes)."""
    c = jours["Close"][jours.index >= _utc(debut).normalize() - pd.Timedelta(days=28)] if jours is not None else []
    if len(c) < 2:
        return None
    c = c.iloc[::-(-(-len(c) // POINTS))][::-1]            # allégée en partant de la fin : la sortie reste toujours visible
    return {"t": [int(t.timestamp() // 60) for t in c.index], "c": [float(f"{x:.6g}") for x in c]}


def suivre(journal: list[dict], quinze: dict, jours: dict, maintenant: dt.datetime) -> list[dict]:
    """Met à jour les ordres de fond ouverts et renvoie ce qu'il faut annoncer : stop à remonter, position terminée."""
    now, annonces = _utc(maintenant.isoformat()), []
    for j in journal:
        if j.get("tf") != TF or j.get("resultat") != "en_cours":
            continue
        q, d = quinze.get(j["ticker"]), jours.get(j["ticker"])
        if q is not None and len(q) and d is not None and len(d) and abs(q["Close"].iloc[-1] / d["Close"].iloc[-1] - 1) > ECHELLE:
            continue
        division(j, d)
        marches = paliers(j, d)
        niveau = lambda t: max([j["stop"]] + [n for quand, n in marches if quand <= t])
        vu = _utc(j.get("vu") or j["date"])         # la dernière bougie lue était peut-être en formation : on la relit
        q = q[q.index >= vu] if q is not None and len(q) else None
        # jours sans bougies de 15 min (panne, historique trop court) : la bougie de la journée les remplace
        if d is not None and len(d):
            trou = d[(d.index > vu.normalize()) & (d.index < (q.index[0].normalize() if q is not None and len(q) else now))]
            q = pd.concat([trou, q]) if q is not None and len(q) else trou
        if q is not None and len(q):
            seuils = np.array([niveau(t) for t in q.index])
            touche = np.flatnonzero(q["Low"].to_numpy(float) <= seuils)
            fin = int(touche[0]) if len(touche) else None
            jusqua = q.index[fin] if fin is not None else now
        else:
            fin, jusqua = None, now
        risque = j["prix"] - j["stop"]
        ancien, nouveau = j["stop_actuel"], niveau(jusqua)
        if nouveau > ancien:
            j["releves"].append({"date": max(quand for quand, _ in marches if quand <= jusqua).isoformat(), "stop": nouveau})
            j["stop_actuel"] = nouveau
            annonces.append({"type": "stop", "ordre": j, "de": ancien, "a": nouveau})
        if fin is not None:
            sortie = float(min(q["Open"].iloc[fin], seuils[fin]))
            r = round((sortie - j["prix"]) / risque, 3)
            j.update(resultat="gagne" if r > 0 else "perdu", r=r, sortie_prix=sortie, fin=q.index[fin].isoformat(), motif="stop touché", courbe=courbe(d, j["date"]))
            j.pop("r_actuel", None)
            j.pop("vu", None)
            annonces.append({"type": "fin", "ordre": j})
        elif q is not None and len(q):
            j["r_actuel"] = round((float(q["Close"].iloc[-1]) - j["prix"]) / risque, 3)
            j["vu"] = q.index[-1].isoformat()
    return annonces


def raccourcir(journal: list[dict], maxi: int) -> list[dict]:
    """Garde les `maxi` dernières lignes des courts et, à part, celles des longs, plus tous les longs encore ouverts : une position
    peut durer six mois, et les longs ne prennent jamais la place des courts dans l'historique."""
    longs = [i for i, j in enumerate(journal) if j.get("tf") == TF]
    courts = [i for i, j in enumerate(journal) if j.get("tf") != TF]
    ouverts = {i for i in longs if journal[i].get("resultat") == "en_cours"}
    finis = [i for i in longs if i not in ouverts]
    return [journal[i] for i in sorted({*courts[-maxi:], *finis[-maxi:], *ouverts})]


FERME_MIN = 75                          # dernière bougie plus vieille que ça : marché fermé


def a_suivre(etats: dict, journal: list[dict]) -> list[str]:
    """Actions dont il faut le prix en direct : les plus échangées du moment, les positions et les ordres ouverts."""
    ouverts = {j["ticker"] for j in journal if j.get("tf") == TF and j.get("resultat") == "en_cours"}
    return sorted(t for t, e in etats.items() if e["action"] and (e["rang"] is not None or e["positions"] or t in ouverts))


def cours(quinze: pd.DataFrame | None, jours: pd.DataFrame, maintenant: dt.datetime) -> dict:
    """Prix du moment, variation depuis la clôture de la veille, marché ouvert ou non."""
    if quinze is None or quinze.empty:
        c = jours["Close"]
        return {"prix": float(c.iloc[-1]), "ouvert": False, "var": float(c.iloc[-1] / c.iloc[-2] - 1), "heure": jours.index[-1].isoformat()}
    prix, heure = float(quinze["Close"].iloc[-1]), quinze.index[-1]
    veille = jours["Close"][jours.index < heure.normalize()]
    return {"prix": prix, "ouvert": bool(_utc(maintenant.isoformat()) - heure < pd.Timedelta(minutes=FERME_MIN)),
            "var": float(prix / veille.iloc[-1] - 1) if len(veille) else None, "heure": heure.isoformat()}


def passage(systeme: dict, quinze: dict, journal: list[dict], maintenant: dt.datetime) -> dict:
    """Un passage : suit les ordres ouverts du journal (modifiés sur place), puis donne les nouveaux."""
    etats, jours = systeme["etat"], systeme["jours"]
    annonces = suivre(journal, quinze, jours, maintenant)
    prix = {t: cours(quinze.get(t), jours[t], maintenant) for t in etats}
    return {"annonces": annonces, "cours": prix, "nouveaux": nouveaux(etats, journal, prix, maintenant)}


def messages(annonces: list[dict]) -> list[dict]:
    """Les stops à remonter tiennent dans un seul message ; une position terminée a le sien (et n'a plus de stop à remonter)."""
    finis = [a["ordre"] for a in annonces if a["type"] == "fin"]
    stops = [{"ticker": a["ordre"]["ticker"], "nom": a["ordre"]["nom"], "de": a["de"], "a": a["a"]} for a in annonces
             if a["type"] == "stop" and not any(a["ordre"] is j for j in finis)]
    return ([{"tf": TF, "type": "stops", "liste": stops}] if stops else []) + \
        [{"tf": TF, "type": "fin", **{k: j[k] for k in ("id", "ticker", "nom", "r", "sortie_prix", "fin")}} for j in finis]


def fiche(ticker: str, etat: dict, cours: dict, jours: pd.DataFrame) -> dict:
    """Ce que la page affiche pour un marché : identité, prix, place dans le classement, positions du portefeuille type."""
    action = ticker in config.ACTIONS
    libre = action or etat["famille"] == "Crypto"          # sans levier : aucun frais de nuit chez Capital.com
    nom_cc, levier = (config.ACTIONS[ticker][0], 5) if action else config.CAPITAL_COM.get(ticker, (nom(ticker), 1))
    return {"ticker": ticker, "nom": nom(ticker), "categorie": etat["famille"], "action": action, "capital_com": nom_cc, "levier": 1 if libre else levier,
            "cours": cours, "mini": [float(f"{x:.5g}") for x in jours["Close"].iloc[-60:]], "fond": {k: v for k, v in etat.items() if k not in ("famille", "action")}}


def reference(systeme: dict) -> dict | None:
    """La Bourse américaine (S&P 500) achetée au début du test et gardée : 1 au départ, un point par mois."""
    d, b = systeme["jours"].get("^GSPC"), systeme["bilan"]
    if d is None or d.empty or not b:
        return None
    quand = pd.DatetimeIndex([b["debut"], *pd.date_range(b["debut"], b["fin"], freq="ME"), b["fin"]]).unique()
    c = d["Close"].asof(quand).bfill()
    return {"nom": "S&P 500", "t": [int(t.timestamp() // 86400) for t in quand], "c": [round(float(x / c.iloc[0]), 4) for x in c]}


def preuve(systeme: dict) -> dict:
    """Le test sur 12 ans, trade par trade, pour que la page le rejoue avec le capital de l'utilisateur.
    Trade : [ticker, jour du signal, jour de sortie (depuis 1970), résultat en R, mise, renfort]."""
    jour = lambda d: int(pd.Timestamp(d).timestamp() // 86400)
    l = [[x["ticker"], jour(x["signal"]), jour(x["fin"]), round(x["r"], 3), x["mise"], x["renfort"]] for x in systeme["trades"] if not x["attente"]]
    return {"bilan": systeme["bilan"], "trades": l, "reference": reference(systeme), "noms": {t: nom(t) for t in sorted({x[0] for x in l})}}


def seance_us(maintenant: dt.datetime) -> bool:
    """Bourse de New York ouverte (avec un quart d'heure de marge) : seul moment où le prix des actions bouge."""
    ny = maintenant.astimezone(ZoneInfo("America/New_York"))
    return ny.weekday() < 5 and dt.time(9, 25) <= ny.time() <= dt.time(16, 20)
