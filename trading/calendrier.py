"""Calendrier économique : grandes annonces (inflation, emploi, taux) pendant lesquelles on n'ouvre pas de position.

Source : flux public de la semaine en cours (Forex Factory, JSON). Elle refuse tout pendant 5 minutes à qui la lit trois
fois en 5 minutes, et le robot fait une analyse toutes les 2 minutes : on la lit donc une fois par heure et on garde la liste
entre deux analyses. Si une lecture échoue, la dernière liste sert encore.
"""
import datetime as dt

import requests

from . import donnees

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DEVISES = ("USD", "EUR")          # nos 18 marchés sont cotés en dollar ou en euro
AVANT_MIN, APRES_MIN = 30, 45     # fenêtre de prudence autour d'une annonce à fort impact
RELIRE_MIN = 60                   # une lecture par heure suffit : la semaine est connue d'avance
FIABLE_MIN = 24 * 60              # liste vieille de plus d'un jour : elle sert encore, mais « ok » passe à faux et l'appli prévient
TRADUCTIONS = {"CPI": "inflation", "Non-Farm": "emploi US", "Unemployment": "chômage", "FOMC": "Fed",
               "Federal Funds": "taux Fed", "Fed Chair": "discours Fed", "GDP": "croissance (PIB)",
               "PCE": "inflation PCE", "Retail Sales": "ventes au détail", "PPI": "prix à la production",
               "Main Refinancing": "taux BCE", "ECB": "BCE", "ISM": "activité ISM", "JOLTS": "offres d'emploi"}


def _traduire(titre: str) -> str:
    return next((fr for cle, fr in TRADUCTIONS.items() if cle.lower() in titre.lower()), titre)


def _lire() -> list:
    r = requests.get(URL, timeout=15, headers={"User-Agent": "signaux-trading"})
    r.raise_for_status()
    evenements = r.json()
    if not isinstance(evenements, list) or not evenements:   # une semaine sans aucune annonce n'existe pas
        raise ValueError("ce n'est pas la liste des annonces")
    return evenements


def charger(maintenant: dt.datetime | None = None, evenements: list | None = None) -> dict:
    """Annonces à fort impact des prochaines 24 h, et blocage si l'une est dans la fenêtre de prudence."""
    maintenant, age = maintenant or dt.datetime.now(dt.timezone.utc), 0.0
    if evenements is None:
        evenements, age = donnees.garder("calendrier des annonces", "calendrier.json", RELIRE_MIN, _lire, maintenant)
    prochaines, blocage = [], None
    for ev in evenements or ():
        if ev.get("impact") != "High" or ev.get("country") not in DEVISES:
            continue
        try:
            quand = dt.datetime.fromisoformat(ev["date"]).astimezone(dt.timezone.utc)
        except (KeyError, ValueError):
            continue
        ecart = (quand - maintenant).total_seconds() / 60
        if -APRES_MIN <= ecart <= 24 * 60:
            e = {"date": quand.isoformat(timespec="minutes"), "devise": ev["country"],
                 "titre": ev.get("title", ""), "nom": _traduire(ev.get("title", "")), "dans_min": round(ecart)}
            prochaines.append(e)
            if -APRES_MIN <= ecart <= AVANT_MIN and blocage is None:
                blocage = e
    prochaines.sort(key=lambda e: e["date"])
    return {"ok": age < FIABLE_MIN, "prochaines": prochaines[:8], "blocage": blocage}


# ---------------------------------------------------------------------------------------------------------------
# Jours fériés des marchés : séances fermées ou écourtées, peu d'acheteurs et de vendeurs, écarts de prix plus
# larges. Pas de nouvel ordre ces jours-là (sauf cryptos, ouvertes 24 h/24), et mise réduite de moitié pendant les
# fêtes de fin d'année.
# ---------------------------------------------------------------------------------------------------------------
FETES = ((12, 20), (1, 2))   # du 20 décembre au 2 janvier inclus : marchés au ralenti, demi-mise


def paques(annee: int) -> dt.date:
    """Dimanche de Pâques (calendrier grégorien, algorithme de Meeus)."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    return dt.date(annee, mois, (h + l - 7 * m + 114) % 31 + 1)


def _nieme(annee: int, mois: int, jour_semaine: int, n: int) -> dt.date:
    """n-ième jour de la semaine du mois (n = -1 : le dernier). Lundi = 0."""
    if n > 0:
        d = dt.date(annee, mois, 1)
        return d + dt.timedelta(days=(jour_semaine - d.weekday()) % 7 + 7 * (n - 1))
    d = dt.date(annee + mois // 12, mois % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - jour_semaine) % 7)


def jours_feries(annee: int) -> dict:
    """date -> (nom, fermé ?) : fermé = la plupart des marchés ne cotent pas ; sinon séance écourtée ou au ralenti."""
    p = paques(annee)
    thanksgiving = _nieme(annee, 11, 3, 4)
    return {
        dt.date(annee, 1, 1): ("Jour de l'an", True),
        _nieme(annee, 1, 0, 3): ("Martin Luther King Day (Bourse de New York fermée)", False),
        _nieme(annee, 2, 0, 3): ("Presidents' Day (Bourse de New York fermée)", False),
        p - dt.timedelta(days=2): ("Vendredi saint", True),
        p + dt.timedelta(days=1): ("Lundi de Pâques (Bourses européennes fermées)", False),
        dt.date(annee, 5, 1): ("1er mai (Bourses européennes fermées)", False),
        _nieme(annee, 5, 0, -1): ("Memorial Day (Bourse de New York fermée)", False),
        dt.date(annee, 6, 19): ("Juneteenth (Bourse de New York fermée)", False),
        dt.date(annee, 7, 4): ("Fête nationale américaine", False),
        _nieme(annee, 9, 0, 1): ("Labor Day (Bourse de New York fermée)", False),
        thanksgiving: ("Thanksgiving", True),
        thanksgiving + dt.timedelta(days=1): ("lendemain de Thanksgiving (séance écourtée)", False),
        dt.date(annee, 12, 24): ("veille de Noël (séances écourtées)", False),
        dt.date(annee, 12, 25): ("Noël", True),
        dt.date(annee, 12, 26): ("lendemain de Noël (Londres et Francfort fermés)", False),
        dt.date(annee, 12, 31): ("Saint-Sylvestre (séances écourtées)", False),
    }


def demi_seance(jour: dt.date) -> bool:
    """Bourse de New York ouverte jusqu'à 13 h seulement (19 h à Paris) : veille de Noël, veille de la fête nationale, lendemain de Thanksgiving."""
    return (jour.month, jour.day) in ((7, 3), (12, 24)) or jour == _nieme(jour.year, 11, 3, 4) + dt.timedelta(days=1)


def wall_street_fermee(jour: dt.date) -> bool:
    """La Bourse de New York ne cote pas : week-end, ou jour férié américain (tombé un samedi, il est pris le vendredi ; un dimanche, le lundi)."""
    an = jour.year
    mobiles = (_nieme(an, 1, 0, 3), _nieme(an, 2, 0, 3), paques(an) - dt.timedelta(days=2), _nieme(an, 5, 0, -1), _nieme(an, 9, 0, 1), _nieme(an, 11, 3, 4))
    fixes = (dt.date(an, *d) for d in ((1, 1), (6, 19), (7, 4), (12, 25)))
    return jour.weekday() > 4 or jour in mobiles or any(jour == d + dt.timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0)) for d in fixes)


def _paris(maintenant: dt.datetime) -> dt.date:
    try:
        from zoneinfo import ZoneInfo
        return maintenant.astimezone(ZoneInfo("Europe/Paris")).date()
    except Exception:   # sans base de fuseaux : heure d'hiver
        return (maintenant.astimezone(dt.timezone.utc) + dt.timedelta(hours=1)).date()


def en_fetes(jour: dt.date) -> bool:
    (m1, j1), (m2, j2) = FETES
    return (jour.month, jour.day) >= (m1, j1) or (jour.month, jour.day) <= (m2, j2)


def feries(maintenant: dt.datetime | None = None, jours: int = 10) -> dict:
    """Jour férié du jour (heure de Paris), période des fêtes, et prochains jours fériés (pour l'appli)."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    auj = _paris(maintenant)
    tous = {**jours_feries(auj.year), **jours_feries(auj.year + 1)}
    prochains = [{"date": d.isoformat(), "nom": n, "ferme": f} for d, (n, f) in sorted(tous.items())
                 if auj <= d <= auj + dt.timedelta(days=jours) and d.weekday() < 5]
    aujourdhui = tous.get(auj) if auj.weekday() < 5 else None
    fin_fetes = dt.date(auj.year + (auj.month == 12), FETES[1][0], FETES[1][1])
    return {"date": auj.isoformat(),
            "aujourdhui": {"nom": aujourdhui[0], "ferme": aujourdhui[1]} if aujourdhui else None,
            "fetes": en_fetes(auj), "fin_fetes": fin_fetes.isoformat() if en_fetes(auj) else None,
            "prochains": prochains}
