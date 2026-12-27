"""Les rebonds : acheter un indice américain (S&P 500, Nasdaq 100, Dow Jones, Russell 2000) après quelques jours de baisse, si la peur monte fort, et revendre à la première séance de hausse.

Une méthode à part, ajoutée à la demande de l'utilisateur (23/12/2026 : « un tout petit peu plus de trades »). Elle ne passe pas par les douze autres et
ne change rien à leurs ordres. Tout se décide une fois par jour, à la clôture de Wall Street :
- achat après 3 séances de baisse de suite, ou quand le RSI sur 2 jours passe sous 10 ;
- confirmation obligatoire : ce soir-là, le VIX (l'indice de la peur) dépasse de plus de 15 % la moyenne de ses 10 dernières séances ; sinon, pas d'ordre ;
- stop à 2 ATR sous le prix, objectif à 2 ATR au-dessus ;
- vente à la première clôture plus haute que la veille, au plus tard à la 3e séance.

L'achat et la vente ont été choisis sur 1990-2014, puis regardés une seule fois sur 2015-2026. La confirmation a été demandée par l'utilisateur
(24/12/2026 : « on gagne peut-être un peu moins, mais c'est un peu moins risqué ») et choisie parmi 24 sur ces mêmes 36 ans. Avec elle, sur 2015-2026 :
79 gagnants sur 100 au lieu de 70, +0,16 R par ordre au lieu de +0,07, pire baisse du capital 2 % au lieu de 5 %, mais deux fois moins d'ordres (16 par
an) et 1,5 % gagné par an au lieu de 1,9 %. Mieux aussi sur SPY, QQQ, le Dow Jones et le Russell 2000, qui n'ont pas servi à la choisir.
Un gain moyen (+0,38 R) reste plus petit qu'une perte moyenne (−0,66 R). L'ordre reste valable jusqu'à l'ouverture suivante, mais le plus tôt est le
mieux : le soir même ou vers 9 h, presque tout le gain est encore là ; à l'ouverture de Wall Street, il en reste la moitié. Racheter le soir d'une
vente, ou s'arrêter 14 jours après deux pertes, fait moins bien.

Le Dow Jones et le Russell 2000 ont été ajoutés le 27/12/2026 pour avoir plus d'ordres (« entre 8 et 10 par mois »). Même règle, et le même 1 % de
risque à partager, y compris avec les rebonds des soirs d'avant qui courent encore. Sur 2015-2026 : deux fois plus d'ordres (33 par an), 76 gagnants
sur 100, mais pas plus de gain (1,3 % par an au lieu de 1,5 %) et une pire baisse de 2,8 % au lieu de 1,8 %. Les indices européens et asiatiques, essayés aussi, perdent ou n'apportent rien.
"""
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import calendrier, config, donnees, robustesse
from . import indicateurs as ind

TF = "rebond"
MARCHES = ("^GSPC", "^NDX", "^DJI", "^RUT")
RISQUE_SOIR = config.RISQUE_PAR_TRADE     # à partager entre tous les indices : ils montent et baissent ensemble
BAISSES, RSI_BAS = 3, 10                 # ce qui déclenche l'achat
PEUR, PEUR_MIN, PEUR_SEANCES = "^VIX", 0.15, 10      # ce qui le confirme : le VIX, au moins 15 % au-dessus de sa moyenne de 10 séances
K_ATR = 2.0                              # distance du stop, et de l'objectif
SEANCES_MAX = 3
NUIT = 0.0002                            # frais de nuit d'un CFD, par nuit et en fraction de la position
DEBUT = 210                              # premières séances de l'historique ignorées : l'ATR et le RSI ne sont pas encore posés
MIN_TRADES = 100
CONFIRMATIONS = 2                        # comme les autres ordres : vu à deux analyses de suite, pour l'achat comme pour la vente
RAPPEL, ECART = 9, dt.timedelta(hours=2)   # une vente décidée le soir est rappelée à 9 h à Paris, jamais moins de deux heures après le premier message
QUART = pd.Timedelta(minutes=15)
MARGE = pd.Timedelta(minutes=5)          # après la clôture, le temps que le dernier prix se pose (vu en ligne le 23/12/2026 : il ne bouge plus 2 minutes après, et aucune bougie de plus n'arrive)
VIDE = {"decision": "NEUTRE", "valide": False, "en_attente": False, "serie": 0, "prix": None, "stop": None, "tp1": None, "tp2": None, "be": False,
        "sortie": TF, "validation": None}


# ---------- Wall Street ----------
def _heure(jour, heures: float) -> pd.Timestamp:
    """Une heure de New York, en UTC sans fuseau (comme les bougies)."""
    return (pd.Timestamp(jour).normalize() + pd.Timedelta(hours=heures)).tz_localize("America/New_York").tz_convert("UTC").tz_localize(None)


def fermeture(jour) -> pd.Timestamp:
    return _heure(jour, 13 if calendrier.demi_seance(pd.Timestamp(jour).date()) else 16)


def _seance_suivante(jour) -> pd.Timestamp:
    j = pd.Timestamp(jour) + pd.Timedelta(days=1)
    while calendrier.wall_street_fermee(j.date()):
        j += pd.Timedelta(days=1)
    return j


def ouverture_suivante(jour) -> pd.Timestamp:
    """La prochaine ouverture : un ordre du soir se passe avant."""
    return _heure(_seance_suivante(jour), 9.5)


def derniere_sortie(jour) -> pd.Timestamp:
    """Un achat de ce soir-là est revendu au plus tard à cette clôture : les week-ends et les jours fériés ne comptent pas."""
    for _ in range(SEANCES_MAX):
        jour = _seance_suivante(jour)
    return fermeture(jour)


def seances(jour: pd.DataFrame, quinze: pd.DataFrame, lu: pd.Timestamp | None) -> pd.DataFrame | None:
    """Les séances finies au moment où les prix ont été lus, une ligne par jour. La dernière est refaite avec ses bougies de 15 minutes : celle du jour,
    gardée en mémoire par le robot, peut dater d'avant la clôture."""
    q = quinze[quinze.index > lu - pd.Timedelta(days=10)] if lu is not None else quinze.iloc[:0]
    if q.empty or jour.empty:
        return None
    dernieres = q.index.to_series().groupby(q.index.normalize()).max()
    finies = [j for j, b in dernieres.items() if b >= fermeture(j) - QUART and lu >= fermeture(j) + MARGE]
    d = pd.concat([jour[jour.index < finies[-1]], donnees.journees(q).loc[[finies[-1]]]]) if finies else jour.iloc[:0]
    return d if len(d) > DEBUT else None


# ---------- la règle ----------
def mesures(d: pd.DataFrame, vix: pd.Series) -> pd.DataFrame:
    """Soir par soir. `vix` : les clôtures de l'indice de la peur ; un soir où il manque n'est pas confirmé."""
    c = d["Close"]
    baisse, rsi2 = c < c.shift(1), ind.rsi(c, 2)
    suite = baisse.groupby((~baisse).cumsum()).cumsum()
    signal, peur = (suite >= BAISSES) | (rsi2 < RSI_BAS), (vix / vix.rolling(PEUR_SEANCES).mean() - 1).reindex(d.index)
    return pd.DataFrame({"suite": suite, "rsi2": rsi2, "atr": ind.atr(d), "signal": signal, "peur": peur, "confirme": peur > PEUR_MIN, "achat": signal & (peur > PEUR_MIN),
                         "hausse": c > c.shift(1)})


def rejouer(ticker: str, d: pd.DataFrame, vix: pd.Series) -> list[tuple]:
    """Tous les rebonds passés, avec la règle exacte des ordres : (soir de l'achat, résultat en R, frais déduits)."""
    m = mesures(d, vix)
    ouverture, haut, bas, cloture, atr = (x.to_numpy(float) for x in (d["Open"], d["High"], d["Low"], d["Close"], m["atr"]))
    feries = {pd.Timestamp(j) for an in d.index.year.unique() for j in calendrier.jours_feries(an)}
    achat = m["achat"].to_numpy(bool) & ~d.index.isin(list(feries)) & (atr > 0)
    out, i, n = [], DEBUT, len(d)
    while i < n:
        if not achat[i]:
            i += 1
            continue
        e, risque, r = cloture[i], K_ATR * atr[i], None
        for k in range(i + 1, min(i + SEANCES_MAX, n - 1) + 1):
            if bas[k] <= e - risque:                                   # ouverture sous le stop : la perte est plus grande que prévu
                r = min(ouverture[k], e - risque) - e
            elif haut[k] >= e + risque:
                r = max(ouverture[k], e + risque) - e
            elif cloture[k] > cloture[k - 1] or k == i + SEANCES_MAX:
                r = cloture[k] - e
            if r is not None:
                break
        if r is None:                                                  # encore ouvert
            break
        frais = (2 * config.cout(ticker) + NUIT * (d.index[k] - d.index[i]).days) * e
        out.append((d.index[i], (r - frais) / risque))
        i = k + 1                                                      # pas de rachat le soir d'une vente
    return out


def examen(cours: dict[str, pd.DataFrame], vix: pd.Series) -> robustesse.Validation:
    """La règle gagne-t-elle toujours ? Refait à chaque passage sur tout l'historique des indices. Pas le seuil de 1,4 fois plus de gains que de
    pertes des autres méthodes : rejoué depuis 2002, il aurait refusé des rebonds aussi bons que les autres."""
    trades = sorted((x for t, d in cours.items() for x in rejouer(t, d, vix)), key=lambda x: x[0])
    r = np.array([x[1] for x in trades])
    gains, pertes = r[r > 0], r[r <= 0]
    recents = r[-max(5, int(len(r) * robustesse.PART_RECENTE)):]
    proba, motifs = robustesse.bootstrap_proba(r), []
    if len(r) < MIN_TRADES:
        motifs.append(f"seulement {len(r)} rebonds dans l'historique (minimum {MIN_TRADES})")
    if proba < robustesse.PROBA_MIN:
        motifs.append(f"probabilité d'espérance positive {proba:.0%} (< {robustesse.PROBA_MIN:.0%})")
    if len(r) and recents.mean() <= 0:
        motifs.append(f"perd de l'argent sur ses {len(recents)} trades les plus récents (le marché a changé)")
    moyenne = lambda x: float(x.mean()) if len(x) else 0.0
    return robustesse.Validation(
        sens=1, nb_trades=len(r), taux_reussite=moyenne(r > 0), gain_moyen=moyenne(gains), perte_moyenne=moyenne(pertes), esperance=moyenne(r),
        profit_factor=float(min(gains.sum() / -pertes.sum(), 99)) if pertes.sum() else 99.0 if len(gains) else 0.0, esperance_recente=moyenne(recents),
        proba_esperance_pos=proba, annees_testees=max(0.0, (max(map(len, cours.values())) - DEBUT) / 252), valide=not motifs, motifs=motifs,
        regle_texte=f"achat après {BAISSES} séances de baisse ou une forte chute, si la peur (VIX) monte fort ; vente à la première clôture en hausse, au plus tard après {SEANCES_MAX} séances",
        k_sl=K_ATR, k_tp=K_ATR, trades=r, proba_recente=robustesse.bootstrap_proba(recents, graine=1))


# ---------- les ordres ----------
def _utc(iso: str) -> pd.Timestamp:
    t = pd.Timestamp(iso)
    return t.tz_convert("UTC").tz_localize(None) if t.tzinfo else t


def _ouvert(j: dict | None) -> bool:
    return bool(j) and j.get("resultat") in (None, "en_cours")


def _suivi(j: dict | None, prix: float | None, maintenant: pd.Timestamp) -> dict:
    """Ce que le journal dit du dernier rebond de ce marché. Un ordre en cours reste affiché même si les prix manquent : sinon il sonnerait deux fois."""
    if not _ouvert(j):
        return {"joue": {"sens": "ACHAT", "resultat": j["resultat"], "fin": j.get("fin") or j["date"], "date": j["date"], "prix": j["prix"],
                         "sortie": j.get("sortie_prix"), "r": j.get("r")}} if j else {}
    prix = prix or j["prix"]
    return {**{k: j.get(k) for k in ("stop", "tp1", "tp2", "risque", "jusqua", "au_plus_tard")}, "decision": "ACHAT", "valide": True, "en_attente": False, "prix": prix, "entree": j["prix"],
            "ouvert": j["date"], "avance_r": round((prix - j["prix"]) / (j["prix"] - j["stop"]), 3), "trop_tard": maintenant >= _utc(j["jusqua"])}


def a_fermer(ordre: dict, d: pd.DataFrame, m: pd.DataFrame) -> str | None:
    """Pourquoi revendre maintenant, d'après les séances finies depuis l'achat."""
    for n, j in enumerate([j for j in d.index[-20:] if fermeture(j) > _utc(ordre["date"])], 1):
        if m["hausse"][j]:
            return "le rebond a eu lieu"
        if n >= SEANCES_MAX:
            return f"{SEANCES_MAX} séances sans rebond"
    return None


NOMS_COURTS = {"15m": "15 min", "1h": "1 h", "4h": "4 h"}


def _deja_pris(actif: dict, journal: list[dict], maintenant: pd.Timestamp) -> str | None:
    """L'échelle de l'ordre que les autres méthodes ont en cours sur ce marché : elles passent d'abord."""
    tfs = [tf for tf in NOMS_COURTS if actif["echelles"].get(tf, {}).get("valide")]
    tfs += [j["tf"] for j in journal if j["ticker"] == actif["ticker"] and j.get("tf") in NOMS_COURTS and j.get("vers") in ("ACHAT", "VENTE")
            and j.get("stop") is not None and _ouvert(j) and _utc(j["date"]) > maintenant - pd.Timedelta(days=14)]
    return NOMS_COURTS[tfs[0]] if tfs else None


def appliquer(actifs: list[dict], journal: list[dict], precedent: dict | None, cours: dict[str, tuple], tests: list) -> list[dict]:
    """Ajoute aux indices l'échelle « rebond » : l'ordre du soir, ou celui qui est en cours. Rend les ordres à fermer maintenant.

    `cours` : marché, ou VIX -> (journées, bougies de 15 minutes, heure de lecture). Les prix de Yahoo, ceux des tests. Sans le VIX, aucun nouvel ordre ;
    les ordres en cours, eux, sont suivis et vendus normalement.
    `tests` : le rapport de l'appli ; une ligne s'y ajoute quand il y a un signal, comme pour les autres méthodes."""
    instant = dt.datetime.now(dt.timezone.utc)
    maintenant = pd.Timestamp(instant).tz_localize(None)
    indices = {a["ticker"]: a for a in actifs if a["ticker"] in MARCHES}
    avant = {a["ticker"]: (a.get("echelles") or {}).get(TF) or {} for a in (precedent or {}).get("actifs", [])}
    ordres = {j["ticker"]: j for j in journal if j.get("tf") == TF and j.get("vers") == "ACHAT"}       # le dernier de chaque marché
    for t, a in indices.items():
        p = avant.get(t, {})
        a["echelles"][TF] = {**VIDE, **p, "valide": False, **_suivi(ordres.get(t), p.get("prix"), maintenant)}

    D = {t: seances(*cours[t]) for t in indices if t in cours}
    D = {t: d for t, d in D.items() if d is not None}
    vix = seances(*cours[PEUR]) if PEUR in cours else None
    vix = pd.Series(dtype=float, index=pd.DatetimeIndex([])) if vix is None else vix["Close"]
    complet = len(D) == len(MARCHES) and len(vix) > 0                  # l'examen et la mise se décident avec tous les indices et le VIX
    ensemble = complet and len({d.index[-1] for d in D.values()}) == 1                                  # et à la même séance
    v = examen(D, vix) if complet else None
    E, vues, sorties, candidats = {}, [], [], []
    for t, d in D.items():
        m, soir, j = mesures(d, vix), d.index[-1], ordres.get(t)
        x, prix, limite = m.iloc[-1], float(cours[t][1]["Close"].iloc[-1]), ouverture_suivante(soir)
        jusqua = f"{limite.isoformat()}+00:00" if maintenant < limite else None
        if _ouvert(j):                                                 # la vente, comme l'achat, doit être vue à deux analyses de suite
            raison = a_fermer(j, d, m)
            n = j.get("sortie_vue", 0) + 1 if raison else 0
            vues.append((j, n))
            if n >= CONFIRMATIONS:
                j = {**j, "resultat": "sorti", "r": round((prix - j["prix"]) / (j["prix"] - j["stop"]), 3), "sortie_prix": prix,
                     "fin": instant.isoformat(timespec="minutes"), "motif": raison, "ferme_avant": jusqua}
                sorties.append((ordres[t], j))
        validation = {**v.to_dict(), "motifs": list(v.motifs)} if v else avant.get(t, {}).get("validation")
        e = E[t] = {**VIDE, "prix": prix, "atr": float(x.atr), "seance": f"{soir:%Y-%m-%d}", "heure": fermeture(soir).isoformat(), "suite": int(x.suite),
                    "rsi2": round(float(x.rsi2), 1), "signal": bool(x.signal), "peur": None if pd.isna(x.peur) else round(float(x.peur), 4), "confirme": bool(x.confirme),
                    "validation": validation, **_suivi(j, prix, maintenant)}
        vient_de_finir = j and not _ouvert(j) and soir <= _utc(e["joue"]["fin"]).normalize()            # pas de rachat le soir d'une vente ou d'un stop
        if e["valide"] or vient_de_finir or not x.achat or not jusqua:
            continue
        risque = K_ATR * float(x.atr)
        e.update(decision="ACHAT", stop=prix - risque, tp1=prix + risque, tp2=prix + risque, jusqua=jusqua, au_plus_tard=f"{derniere_sortie(soir).isoformat()}+00:00")
        ferie, autre = calendrier.jours_feries(soir.year).get(soir.date()), _deja_pris(indices[t], journal, maintenant)
        if not ensemble:
            continue
        if ferie:
            validation["motifs"].insert(0, f"jour férié ({ferie[0]}) : séance fermée ou écourtée, pas de nouvel ordre aujourd'hui")
        elif autre:
            validation["motifs"].insert(0, f"un ordre est déjà en cours sur ce marché ({autre}) : on ne double pas le risque")
        elif v.valide:
            candidats.append(t)
    en_cours = sum(x["valide"] for x in E.values())
    for t in candidats:
        e, p = E[t], avant.get(t, {})
        e["serie"] = p.get("serie", 0) + 1 if p.get("seance") == e["seance"] else 1
        e["valide"], e["en_attente"] = e["serie"] >= CONFIRMATIONS, e["serie"] < CONFIRMATIONS
        # partagé entre les ordres de ce soir et ceux qui courent encore, arrondi vers le bas ; fêtes de fin d'année : la moitié, comme les autres ordres
        fetes = calendrier.en_fetes(dt.date.fromisoformat(e["seance"]))
        e["risque"] = int(RISQUE_SOIR / (2 if fetes else 1) / (len(candidats) + en_cours) * 1e4 + 1e-6) / 1e4

    for t, e in E.items():                                             # tout est calculé : une erreur plus haut n'aura rien laissé à moitié fait
        indices[t]["echelles"][TF] = e
    if v and any(e["decision"] == "ACHAT" for e in E.values()):
        tests.append(("Rebonds : " + ", ".join(a["nom"] for a in indices.values()), TF, v, any(e["valide"] for e in E.values())))
    for j, n in vues:
        j["sortie_vue"] = n
    for j, fini in sorties:
        j.update(fini)
        j.pop("r_actuel", None)
    return [j for j, _ in sorties]


def rappels(journal: list[dict]) -> list[dict]:
    """Les ventes à rappeler maintenant. Le premier message part vers 22 h, quand le téléphone est souvent en silencieux : un deuxième, un seul, part le
    matin du jour où il faut vendre avant l'ouverture de Wall Street. L'ordre garde l'heure du rappel : il ne sonne pas deux fois."""
    instant, out = dt.datetime.now(dt.timezone.utc), []
    for j in journal:
        if not j.get("ferme_avant") or j.get("rappel"):           # seule la vente d'un rebond a une heure limite
            continue
        limite = dt.datetime.fromisoformat(j["ferme_avant"])
        matin = limite.astimezone(ZoneInfo("Europe/Paris")).replace(hour=RAPPEL, minute=0)
        if max(matin, dt.datetime.fromisoformat(j["fin"]) + ECART) <= instant < limite:
            j["rappel"] = instant.isoformat(timespec="minutes")
            out.append({"date": j["rappel"], "ticker": j["ticker"], "nom": j.get("nom", j["ticker"]), "tf": TF, "de": j["vers"], "vers": "RAPPEL", "jusqua": j["ferme_avant"]})
    return out
