"""Suivi des actualités : Google News RSS, analyse de sentiment par lexique, détection d'événements macro."""
import datetime as dt
import re
import urllib.parse

import feedparser

from . import donnees

RELIRE_MIN = 10
POSITIFS = ("surge", "soar", "rally", "jump", "gain", "rise", "record high", "all-time high", "bullish", "beats",
            "rebound", "climbs", "strong demand", "upgrade", "breakout", "inflows",
            "bondit", "s'envole", "hausse", "grimpe", "record", "rebond", "progresse", "flambe")
NEGATIFS = ("plunge", "slump", "tumble", "drop", "fall", "slide", "sell-off", "selloff", "bearish", "misses",
            "crash", "weak demand", "downgrade", "outflows", "lower", "declines", "sinks", "retreat",
            "chute", "plonge", "recule", "baisse", "dégringole", "s'effondre", "repli")

EVENEMENTS = {
    "FOMC / Fed": r"\bfomc\b|fed (decision|meeting|minutes)|powell|réunion de la fed",
    "Inflation (CPI)": r"\bcpi\b|consumer price|inflation data|chiffres de l'inflation",
    "Emploi US (NFP)": r"nonfarm|non-farm|payrolls|jobs report",
    "BCE": r"\becb\b|\bbce\b|lagarde",
    "OPEP": r"\bopec\b|\bopep\b",
    "Géopolitique": r"\bwar\b|guerre|missile|invasion|sanction|strike on|frappe",
}


def _score_titre(titre: str, haussiers=(), baissiers=()) -> float:
    t = titre.lower()
    s = sum(1 for m in POSITIFS if m in t) - sum(1 for m in NEGATIFS if m in t)
    s += 1.5 * sum(1 for m in haussiers if m in t) - 1.5 * sum(1 for m in baissiers if m in t)
    return max(-3.0, min(3.0, s))


def _lire(requete: str, max_articles: int) -> list[dict]:
    flux = feedparser.parse("https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{requete} when:2d")
                            + "&hl=en-US&gl=US&ceid=US:en")
    if not flux.entries and (flux.get("status") != 200 or flux.get("bozo")):   # refus : une page au lieu de la liste
        raise ValueError(f"réponse {flux.get('status', 'absente')}")
    return [{"titre": e.title, "lien": e.link,
             "date": dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc).isoformat() if getattr(e, "published_parsed", None) else None}
            for e in flux.entries[:max_articles]]


def recuperer(requete: str, heures: int = 48, max_articles: int = 30, maintenant: dt.datetime | None = None) -> list[dict]:
    """Articles des dernières `heures`, relus toutes les 10 minutes. Google refuse une partie des lectures à qui relit 20 marchés
    toutes les 2 minutes : les derniers articles lus servent alors encore, au lieu de compter comme « aucune actualité »."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    fichier = "actus/" + re.sub(r"[^a-z0-9]+", "-", requete.lower()) + ".json"
    lus, _ = donnees.garder(f"actualités « {requete} »", fichier, RELIRE_MIN, lambda: _lire(requete, max_articles), maintenant)
    articles = [{**a, "date": dt.datetime.fromisoformat(a["date"]) if a["date"] else None} for a in lus or ()]
    return [a for a in articles if not a["date"] or (maintenant - a["date"]).total_seconds() <= heures * 3600]


def analyser(articles: list[dict], haussiers=(), baissiers=()) -> dict:
    """Sentiment dans [-1, 1], titres les plus marquants et événements détectés."""
    if not articles:
        return {"score": 0.0, "nb": 0, "top": [], "evenements": []}
    notes = [(_score_titre(a["titre"], haussiers, baissiers), a) for a in articles]
    moyenne = sum(n for n, _ in notes) / len(notes)
    evenements = sorted({nom for nom, motif in EVENEMENTS.items()
                         for a in articles if re.search(motif, a["titre"], re.I)})
    top = sorted(notes, key=lambda x: abs(x[0]), reverse=True)[:3]
    return {
        "score": max(-1.0, min(1.0, moyenne / 1.5)),
        "nb": len(articles),
        "top": [{"note": n, **a} for n, a in top if n != 0],
        "evenements": evenements,
    }
