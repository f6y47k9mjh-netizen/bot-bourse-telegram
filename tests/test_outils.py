"""Les données de l'onglet Outils : les heures où un marché bouge, ses mois, et ce qui manque à chaque ordre."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from trading import moteur, outils, page
from trading.robustesse import Validation

from test_passage import MARCHES, monde, valider_un_achat  # noqa: F401 (fixture)

UTC = dt.timezone.utc


def horaires(debut, fin, amplitude):
    """Bougies d'une heure (heure UTC, comme chez Yahoo) ; amplitude(date de Paris) en %, None = fermé."""
    index = pd.date_range(debut, fin, freq="h")
    paris = index.tz_localize("UTC").tz_convert("Europe/Paris")
    a = [amplitude(p) for p in paris]
    garde = [k for k, x in enumerate(a) if x is not None]
    demi = np.array([a[k] for k in garde], float) / 200
    return pd.DataFrame({"Open": 100.0, "High": 100 * (1 + demi), "Low": 100 * (1 - demi), "Close": 100.0, "Volume": 1.0}, index=index[garde])


def test_les_heures_sont_celles_de_paris_ete_comme_hiver():
    """Catch : l'ouverture de New York (15 h 30 à Paris) étalée sur deux heures à cause du changement d'heure, ou donnée en heure UTC."""
    d = horaires("2025-01-06", "2026-01-05", lambda p: None if p.weekday() > 4 or not 9 <= p.hour < 18 else 1.2 if p.hour == 15 else 0.4)
    h = outils.heures(d)["h"]
    assert h[15] == pytest.approx(1.2, abs=0.01) and h[14] == h[16] == pytest.approx(0.4, abs=0.01)
    assert [k for k, x in enumerate(h) if x is None] == [0, 1, 2, 3, 4, 5, 6, 7, 8, 18, 19, 20, 21, 22, 23]


def test_une_heure_cotee_seulement_quelques_jours_par_an_est_dite_fermee():
    """Catch : les deux semaines où New York et Paris ne changent pas d'heure ensemble affichent une heure « ouverte » qui n'existe pas le reste de l'année."""
    d = horaires("2025-01-06", "2026-01-05", lambda p: None if p.weekday() > 4 else 0.4 if 9 <= p.hour < 18 or (p.hour == 18 and p.month == 3) else None)
    assert outils.heures(d)["h"][18] is None


def test_une_bougie_fausse_ne_change_pas_l_heure():
    d = horaires("2025-01-06", "2025-07-05", lambda p: 0.5)
    d.iloc[1000, d.columns.get_loc("High")] = 900.0                      # prix aberrant, comme Yahoo en donne parfois
    assert max(outils.heures(d)["h"]) < 0.6


def test_trop_peu_d_historique():
    assert outils.heures(horaires("2025-01-06", "2025-01-12", lambda p: 0.5)) is None and outils.heures(None) is None


def test_les_jours_de_la_semaine():
    j = pd.date_range("2024-01-01", "2025-12-31", freq="B")
    a = np.where(j.weekday == 2, 0.02, 0.01)
    d = pd.DataFrame({"Open": 100.0, "High": 100 * (1 + a / 2), "Low": 100 * (1 - a / 2), "Close": 100.0, "Volume": 1.0}, index=j)
    assert outils.jours(d) == [1.0, 1.0, 2.0, 1.0, 1.0, None, None]


def quotidien(debut, fin, mois):
    """Un prix par jour ouvré ; mois(date) = variation du mois, atteinte le dernier jour."""
    j = pd.date_range(debut, fin, freq="B")
    c, p, out = 100.0, None, []
    for k, x in enumerate(j):
        dernier = k + 1 == len(j) or j[k + 1].month != x.month
        if dernier:
            c *= 1 + mois(x)
        out.append(c)
    c = np.array(out)
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=j)


def test_dix_ans_de_mois_termines():
    """Chaque mois de l'année a exactement dix valeurs. Catch : le mois en cours, à moitié fait, compté comme un mois fini."""
    d = quotidien("2014-06-02", "2026-12-22", lambda x: 0.03 if x.month == 1 else -0.02 if x.month == 9 else 0.0)
    s = outils.saisons(d, dt.datetime(2026, 12, 22, 14, tzinfo=UTC))
    assert s["debut"] == "2016-12" and len(s["v"]) == 120
    par_mois = [[v for k, v in enumerate(s["v"]) if (11 + k) % 12 == m] for m in range(12)]
    assert [len(x) for x in par_mois] == [10] * 12
    assert set(par_mois[0]) == {3.0} and set(par_mois[8]) == {-2.0} and set(par_mois[5]) == {0.0}
    assert s["encours"] == 0.0


def test_un_marche_recent_a_moins_d_annees():
    d = quotidien("2021-04-01", "2026-12-22", lambda x: 0.01)
    s = outils.saisons(d, dt.datetime(2026, 12, 22, tzinfo=UTC))
    assert s["debut"] == "2021-05" and len(s["v"]) == 67 and outils.saisons(d.iloc[-200:], dt.datetime(2026, 12, 22, tzinfo=UTC)) is None


def test_les_deux_examens_d_un_marche(monkeypatch, tmp_path):
    """Le moteur fait passer l'examen dans les deux sens, même sans signal : le radar dit si un marché est prêt."""
    monkeypatch.setattr(moteur, "CACHE", tmp_path)
    assert outils.examens("GC=F|1h") is None                              # jamais calculé
    bon = Validation(sens=1, nb_trades=60, taux_reussite=.5, gain_moyen=2, perte_moyenne=-1, esperance=.4, profit_factor=1.934, esperance_recente=.2, proba_esperance_pos=.981, annees_testees=3, valide=True, motifs=[])
    mauvais = Validation(sens=-1, nb_trades=12, taux_reussite=.3, gain_moyen=1, perte_moyenne=-1, esperance=-.2, profit_factor=.8, esperance_recente=-.1, proba_esperance_pos=.41, annees_testees=3, valide=False, motifs=["x"])
    outils.fichier_moteur("GC=F|1h").parent.mkdir(parents=True)
    import pickle
    outils.fichier_moteur("GC=F|1h").write_bytes(pickle.dumps({"validations": {1: bon, -1: mauvais}}))
    assert outils.examens("GC=F|1h") == {"ACHAT": [1, 98, 1.93, 60, 1], "VENTE": [0, 41, 0.8, 12, 0]}
    plus_dur = lambda v: setattr(v, "valide", False)
    assert outils.examens("GC=F|1h", plus_dur)["ACHAT"][0] == 0


def test_un_passage_donne_tout_ce_qu_il_faut_aux_outils(monde):  # noqa: F811
    """Catch : le radar sans la force du signal, ou les heures et les saisons absentes du site."""
    passer, _, dossier = monde
    p = passer()
    o = p["outils"]
    assert set(o["heures"]) == set(MARCHES) and all(len(h["h"]) == 24 and len(h["j"]) == 7 for h in o["heures"].values())
    assert o["saisons"] == {}                                              # un an et demi d'historique : trop peu pour parler de saisons
    for a in p["signaux"]["actifs"]:
        for tf in ("15m", "1h", "4h"):
            e = a["echelles"].get(tf)
            if e:
                assert -1 <= e["score"] <= 1 and set(e["examens"]) == {"ACHAT", "VENTE"}
                if e["validation"]:
                    assert e["examens"][e["decision"]][3] == e["validation"]["nb_trades"]
    assert "outils" not in json.dumps(p["signaux"])                        # chargé seulement à l'ouverture de l'outil


def test_le_fichier_du_moteur_est_bien_le_sien(monde):  # noqa: F811
    """Catch : le moteur range ses calculs ailleurs, et le radar ne voit plus aucun examen."""
    passer, *_ = monde
    passer()
    assert outils.fichier_moteur("GC=F|1h").exists() and outils.fichier_moteur("BTC-USD|15m").exists()
    assert page.nom_fichier("GC=F") == "GC_F"


@pytest.mark.parametrize("morceau", ["fichier", "heures", "saisons", "examens", "fichier_moteur"])
def test_une_panne_des_outils_n_arrete_jamais_les_ordres(monde, monkeypatch, morceau):  # noqa: F811
    """Catch : des prix abîmés font échouer un calcul de l'onglet Outils, et plus rien n'est publié : ni ordres, ni résultats."""
    passer, recus, dossier = monde
    valider_un_achat(monkeypatch)

    def panne(*a, **k):
        raise RuntimeError("imprévu")
    monkeypatch.setattr(outils, morceau, panne)
    p = passer()
    assert p["signaux"]["actifs"] and p["journal"] and "version" in p and recus["telephone"]


def test_un_marche_abime_ne_prive_pas_les_autres():
    index = pd.date_range("2025-01-01", periods=3000, freq="1h")
    sain = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1.0}, index=index)
    abime = sain.drop(columns="High")
    o = outils.fichier({"GC=F": {"1h": abime, "1d": abime}, "BTC-USD": {"1h": sain, "1d": sain}}, dt.datetime(2026, 12, 22, tzinfo=UTC))
    assert list(o["heures"]) == ["BTC-USD"] and len(o["heures"]["BTC-USD"]["h"]) == 24
