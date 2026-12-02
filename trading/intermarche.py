"""Contexte intermarché : dollar, taux réels (proxy 10 ans US) et aversion au risque (VIX)."""
import pandas as pd

from . import indicateurs as ind


def _tendance(s: pd.Series, n: int = 50) -> int:
    """+1 si au-dessus de sa moyenne n jours et moyenne montante, -1 si l'inverse, 0 sinon."""
    if s is None or len(s) < n + 10:
        return 0
    m = ind.sma(s, n)
    if s.iloc[-1] > m.iloc[-1] and m.iloc[-1] > m.iloc[-10]:
        return 1
    if s.iloc[-1] < m.iloc[-1] and m.iloc[-1] < m.iloc[-10]:
        return -1
    return 0


def contexte(macro: dict[str, pd.DataFrame]) -> dict:
    """Résume l'environnement macro à partir des séries chargées (dict nom -> OHLCV)."""
    get = lambda k: macro.get(k, pd.DataFrame()).get("Close") if k in macro and not macro[k].empty else None
    dollar, taux, vix = get("dollar"), get("taux10a"), get("vix")
    return {
        "dollar": _tendance(dollar),
        "taux": _tendance(taux, 20),
        "vix": float(vix.iloc[-1]) if vix is not None and len(vix) else None,
    }


def score(categorie: str, nom: str, ctx: dict) -> tuple[float, list[str]]:
    """Score intermarché dans [-1, 1] et explications lisibles."""
    d, t, vix = ctx.get("dollar", 0), ctx.get("taux", 0), ctx.get("vix")
    stress = vix is not None and vix > 22
    calme = vix is not None and vix < 16
    raisons, s = [], 0.0

    def ajoute(valeur, texte):
        nonlocal s
        if valeur:
            s += valeur
            raisons.append(f"{'🟢' if valeur > 0 else '🔴'} {texte}")

    if categorie == "Métaux précieux":
        ajoute(-0.4 * d, "Dollar " + ("en hausse (pèse sur l'or)" if d > 0 else "en baisse (soutient l'or)"))
        ajoute(-0.4 * t, "Taux US " + ("en hausse (coût d'opportunité ↑)" if t > 0 else "en baisse (favorable)"))
        ajoute(0.2 if stress else 0, f"VIX élevé ({vix:.0f}) : demande de valeur refuge" if stress else "")
    elif categorie == "Indices actions":
        ajoute(-0.3 * t, "Taux US " + ("en hausse (pression sur les valorisations)" if t > 0 else "en baisse (favorable)"))
        ajoute(-0.5 if stress else (0.3 if calme else 0),
               f"VIX à {vix:.0f} : " + ("stress de marché" if stress else "marché serein") if vix else "")
        if "CAC" in nom or "DAX" in nom:
            ajoute(0.2 * d, "Dollar fort : favorable aux exportateurs européens" if d > 0 else "Euro fort : vent contraire pour les exportateurs")
    elif categorie in ("Énergie", "Métaux industriels", "Agricole"):
        ajoute(-0.3 * d, "Dollar " + ("fort (matières premières plus chères hors US)" if d > 0 else "faible (soutient la demande)"))
        ajoute(-0.3 if stress else 0, "Stress de marché : risque sur la demande mondiale" if stress else "")
    elif categorie == "Crypto":
        ajoute(-0.3 * d, "Dollar " + ("fort (liquidité plus chère)" if d > 0 else "faible (liquidité abondante)"))
        ajoute(-0.4 if stress else (0.2 if calme else 0),
               "Aversion au risque élevée" if stress else ("Appétit pour le risque" if calme else ""))
    elif nom == "EUR/USD":
        ajoute(-0.6 * d, "Indice dollar " + ("haussier" if d > 0 else "baissier"))
    elif nom == "USD/JPY":
        ajoute(0.5 * t, "Écart de taux US " + ("qui s'élargit" if t > 0 else "qui se resserre"))
        ajoute(-0.3 if stress else 0, "Stress : le yen sert de refuge" if stress else "")
    return max(-1.0, min(1.0, s)), raisons
