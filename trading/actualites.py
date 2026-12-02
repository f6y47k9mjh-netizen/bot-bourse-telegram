"""Suivi des actualités : Google News RSS, analyse de sentiment par lexique, détection d'événements macro."""
import datetime as dt
import re
import urllib.parse

import feedparser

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


def recuperer(requete: str, heures: int = 48, max_articles: int = 30) -> list[dict]:
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{requete} when:2d")
           + "&hl=en-US&gl=US&ceid=US:en")
    try:
        flux = feedparser.parse(url)
    except Exception:
        return []
    maintenant = dt.datetime.now(dt.timezone.utc)
    articles = []
    for e in flux.entries[:max_articles]:
        date = None
        if getattr(e, "published_parsed", None):
            date = dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc)
        if date and (maintenant - date).total_seconds() > heures * 3600:
            continue
        articles.append({"titre": e.title, "lien": e.link, "date": date})
    return articles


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
