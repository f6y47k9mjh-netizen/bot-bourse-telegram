"""Calendrier économique : grandes annonces (inflation, emploi, taux) pendant lesquelles on n'ouvre pas de position.

Source : flux public de la semaine en cours (Forex Factory, JSON). En cas d'échec, on continue sans blocage.
"""
import datetime as dt

import requests

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DEVISES = ("USD", "EUR")          # nos 18 marchés sont cotés en dollar ou en euro
AVANT_MIN, APRES_MIN = 30, 45     # fenêtre de prudence autour d'une annonce à fort impact
TRADUCTIONS = {"CPI": "inflation", "Non-Farm": "emploi US", "Unemployment": "chômage", "FOMC": "Fed",
               "Federal Funds": "taux Fed", "Fed Chair": "discours Fed", "GDP": "croissance (PIB)",
               "PCE": "inflation PCE", "Retail Sales": "ventes au détail", "PPI": "prix à la production",
               "Main Refinancing": "taux BCE", "ECB": "BCE", "ISM": "activité ISM", "JOLTS": "offres d'emploi"}


def _traduire(titre: str) -> str:
    return next((fr for cle, fr in TRADUCTIONS.items() if cle.lower() in titre.lower()), titre)


def charger(maintenant: dt.datetime | None = None, evenements: list | None = None) -> dict:
    """Annonces à fort impact des prochaines 24 h, et blocage si l'une est dans la fenêtre de prudence."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    if evenements is None:
        try:
            evenements = requests.get(URL, timeout=15, headers={"User-Agent": "signaux-trading"}).json()
        except Exception as e:
            print(f"  ⚠️ calendrier indisponible : {e}")
            return {"ok": False, "prochaines": [], "blocage": None}
    prochaines, blocage = [], None
    for ev in evenements:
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
    return {"ok": True, "prochaines": prochaines[:8], "blocage": blocage}
