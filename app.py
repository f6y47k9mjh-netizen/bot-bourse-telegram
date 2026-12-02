"""Tableau de bord web : streamlit run app.py"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from trading import config, donnees, intermarche
from trading import indicateurs as ind
from trading.backtest import rendements_strategie
from trading.moteur import analyser_actif, calculer_positions, positions_ensemble, poids_depuis_backtest, score_ensemble

st.set_page_config(page_title="Signaux Trading", page_icon="📈", layout="wide")
st.title("📈 Signaux de trading : or et marchés")
st.caption("Aide à la décision, pas un conseil en investissement. Aucune stratégie ne gagne à tous les coups.")

with st.sidebar:
    capital = st.number_input("Capital (€)", 100.0, 10_000_000.0, config.CAPITAL_DEFAUT, step=500.0)
    avec_news = st.checkbox("Analyser les actualités", True)
    categories = sorted({a.categorie for a in config.ACTIFS})
    choix_cat = st.multiselect("Catégories", categories, categories)
    if st.button("🔄 Rafraîchir les données"):
        st.cache_data.clear()


@st.cache_data(ttl=3600, show_spinner=False)
def cours(ticker, stooq):
    return donnees.charger(ticker, stooq, config.HISTORIQUE_ANNEES, max_age_h=1)


@st.cache_data(ttl=3600, show_spinner=False)
def ctx_macro():
    return intermarche.contexte({k: cours(t, s) for k, (t, s) in config.MACRO.items()})


@st.cache_data(ttl=3600, show_spinner=False)
def signal(ticker, capital, avec_news):
    actif = next(a for a in config.ACTIFS if a.ticker == ticker)
    return analyser_actif(actif, cours(actif.ticker, actif.stooq), ctx_macro(), avec_news, capital)


ctx = ctx_macro()
c1, c2, c3 = st.columns(3)
fleche = {1: "↗️ haussier", -1: "↘️ baissier", 0: "→ neutre"}
c1.metric("Dollar (DXY)", fleche[ctx["dollar"]])
c2.metric("Taux US 10 ans", fleche[ctx["taux"]])
c3.metric("VIX", f"{ctx['vix']:.1f}" if ctx["vix"] else "-")

actifs = [a for a in config.ACTIFS if a.categorie in choix_cat]
signaux = []
barre = st.progress(0.0, "Analyse…")
for i, a in enumerate(actifs):
    s = signal(a.ticker, capital, avec_news)
    if s:
        signaux.append(s)
    barre.progress((i + 1) / len(actifs), f"Analyse : {a.nom}")
barre.empty()

if not signaux:
    st.error("Aucune donnée de marché disponible (connexion à Yahoo/Stooq ?).")
    st.stop()

tableau = pd.DataFrame([{
    "Actif": s.actif.nom, "Catégorie": s.actif.categorie, "Décision": s.decision, "Score": round(s.score, 2),
    "Confiance": s.confiance, "Prix": round(s.prix, 4), "Stop": round(s.stop, 4), "TP1": round(s.tp1, 4),
    "TP2": round(s.tp2, 4),
    "Montant €": round(s.montant), "Technique": round(s.score_technique, 2),
    "Intermarché": round(s.score_intermarche, 2), "Actus": round(s.score_news, 2),
    "Ensemble 12m": f"{s.perf_ensemble_oos.rendement_annuel:+.1%}",
    "Buy&Hold 12m": f"{s.perf_buy_hold_oos.rendement_annuel:+.1%}",
} for s in sorted(signaux, key=lambda s: -abs(s.score))])
st.subheader("Vue d'ensemble")
st.dataframe(tableau.style.map(
    lambda v: {"ACHAT": "color: #16a34a; font-weight:700", "VENTE": "color: #dc2626; font-weight:700"}.get(v, ""),
    subset=["Décision"]), use_container_width=True, hide_index=True)

st.subheader("Détail d'un actif")
nom = st.selectbox("Actif", [s.actif.nom for s in signaux])
s = next(x for x in signaux if x.actif.nom == nom)
df = cours(s.actif.ticker, s.actif.stooq)

g1, g2, g3, g4 = st.columns(4)
g1.metric("Décision", s.decision, f"score {s.score:+.2f}", delta_color="off")
g2.metric("Stop", f"{s.stop:,.2f}" if s.decision != "NEUTRE" else "-")
g3.metric("Objectif 2", f"{s.tp2:,.2f}" if s.decision != "NEUTRE" else "-")
g4.metric("Taille", f"{s.montant:,.0f} €" if s.decision != "NEUTRE" else "-")
for al in s.alertes:
    st.warning(al)
if s.decision != "NEUTRE":
    st.info(f"Comment s'exposer : {s.actif.comment_trader}")

vue = df.iloc[-400:]
fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.03)
fig.add_trace(go.Candlestick(x=vue.index, open=vue.Open, high=vue.High, low=vue.Low, close=vue.Close, name="Cours"), 1, 1)
for n, coul in ((50, "#f59e0b"), (200, "#6366f1")):
    fig.add_trace(go.Scatter(x=vue.index, y=ind.sma(df.Close, n).loc[vue.index], name=f"MM{n}",
                             line=dict(width=1.5, color=coul)), 1, 1)
if s.decision != "NEUTRE":
    for niveau, lib, coul in ((s.stop, "Stop", "#dc2626"), (s.tp1, "TP1", "#16a34a"), (s.tp2, "TP2", "#15803d")):
        fig.add_hline(y=niveau, line_dash="dash", line_color=coul, annotation_text=lib, row=1, col=1)
fig.add_trace(go.Scatter(x=vue.index, y=ind.rsi(df.Close).loc[vue.index], name="RSI14",
                         line=dict(color="#0ea5e9")), 2, 1)
fig.update_layout(height=620, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=10, b=10))
st.plotly_chart(fig, use_container_width=True)

col_g, col_d = st.columns(2)
with col_g:
    st.markdown("**Vote des stratégies** (poids = Sharpe historique, 0 = exclue car non rentable)")
    st.dataframe(pd.DataFrame([{
        "Stratégie": k, "Position": {1.0: "Achat", -1.0: "Vente", 0.0: "Neutre"}[p], "Poids": round(w, 2),
        "CAGR": f"{s.perf_strategies[k].rendement_annuel:+.1%}", "Sharpe": round(s.perf_strategies[k].sharpe, 2),
        "MaxDD": f"{s.perf_strategies[k].max_drawdown:.0%}", "Trades": s.perf_strategies[k].nb_trades,
    } for k, (p, w) in s.votes.items()]), hide_index=True, use_container_width=True)
    for r in s.raisons:
        st.write(r)
with col_d:
    st.markdown(f"**Actualités** ({s.news.get('nb', 0)} articles, sentiment {s.score_news:+.2f})")
    for a in s.news.get("top", []):
        st.markdown(f"{'🟢' if a['note'] > 0 else '🔴'} [{a['titre']}]({a['lien']})")
    if s.news.get("evenements"):
        st.write("Événements : " + ", ".join(s.news["evenements"]))

st.markdown("**Courbe de capital : ensemble de stratégies vs achat-conservation**")
positions = calculer_positions(df)
poids, _ = poids_depuis_backtest(df, positions)
pos = positions_ensemble(score_ensemble(positions, poids))
courbes = pd.DataFrame({"Ensemble": (1 + rendements_strategie(df, pos)).cumprod(),
                        "Achat-conservation": (1 + df.Close.pct_change().fillna(0)).cumprod()})
st.line_chart(courbes)
st.caption("Attention : cette courbe utilise des poids calculés sur tout l'historique (optimiste). "
           "La ligne « Ensemble 12m » du tableau est la mesure honnête, hors échantillon.")
