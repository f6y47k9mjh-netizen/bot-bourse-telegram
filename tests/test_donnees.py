"""Les prix quotidiens : la journée d'hier, que Yahoo oublie parfois."""
import numpy as np
import pandas as pd
import pytest

from trading import config, donnees, intraday


def heures(jour, clotures, ouverture="14:30"):
    """Les bougies d'une heure d'une séance."""
    c = np.asarray(clotures, float)
    o = np.r_[c[0] - 1, c[:-1]]
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) + 2, "Low": np.minimum(o, c) - 3, "Close": c, "Volume": 10.0},
                        index=pd.date_range(f"{jour} {ouverture}", periods=len(c), freq="60min"))


def jours(**clotures):
    """jours(d18=100, d21=102) : les journées du 18 et du 21 décembre 2026."""
    c = pd.Series({pd.Timestamp(f"2026-12-{k[1:]}"): float(v) for k, v in clotures.items()})
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 5.0})


H = pd.concat([heures("2026-12-21", [101, 102, 102.1]), heures("2026-12-22", [103, 99, 98]), heures("2026-12-23", [98.5, 98.9])])
MERCREDI = pd.Timestamp("2026-12-23 17:30")


def test_la_journee_d_hier_oubliee_par_yahoo():
    """Catch (23/12/2026) : pendant toute la séance du 23, Yahoo donnait le 21 puis le 23, sans le 22. L'appli affichait −0,81 % pour le Nasdaq qui
    gagnait 0,55 %, et la tendance de fond se calculait avec un jour en moins."""
    d = donnees.combler(jours(d18=100, d21=102, d23=98.9), H, MERCREDI)
    assert list(d.index.day) == [18, 21, 22, 23] and list(d.columns) == donnees.COLONNES
    assert d.loc["2026-12-22"].to_list() == [102, 105, 95, 98, 30]       # première ouverture, plus haut, plus bas, dernière clôture, volume total
    assert d.loc["2026-12-23", "Close"] == 98.9 and d.loc["2026-12-21", "Close"] == 102                       # les journées reçues ne bougent pas


def test_journees_jamais_inventees():
    """Catch : la journée en cours ajoutée comme si elle était finie, un trou ancien (jour férié) rebouché, ou un historique complet modifié."""
    complet = jours(d18=100, d21=102, d22=98)
    pd.testing.assert_frame_equal(donnees.combler(complet, H, MERCREDI), complet)              # le 23 n'est pas fini
    sans_le_18 = jours(d17=99, d21=102, d22=98, d23=98.9)
    assert 18 not in donnees.combler(sans_le_18, H, MERCREDI).index.day                        # aucune bougie ce jour-là : marché fermé
    vieux = pd.concat([heures("2026-11-26", [90, 91]), H])
    assert pd.Timestamp("2026-11-26") not in donnees.combler(complet, vieux, MERCREDI).index
    for vide in (None, pd.DataFrame(columns=donnees.COLONNES)):
        pd.testing.assert_frame_equal(donnees.combler(complet, vide, MERCREDI), complet)


def test_la_veille_aussi_quand_la_seance_du_jour_n_a_pas_commence():
    """Catch : le matin, avant l'ouverture, la dernière journée finie manque : c'est elle qui sert de dernière clôture."""
    d = donnees.combler(jours(d18=100, d21=102), H, pd.Timestamp("2026-12-23 09:00"))
    assert list(d.index.day) == [18, 21, 22]


def test_seulement_les_marches_qui_ferment_le_soir():
    """Catch : l'or ou l'euro cotent presque 24 h sur 24 ; leur journée ne se refait pas à partir de minuit."""
    assert set(config.BOURSES) == {"^GSPC", "^NDX", "^DJI", "^RUT", "^FCHI", "^GDAXI", "GDX"}


def test_variation_du_jour_juste():
    q = pd.date_range(end="2026-12-23 17:30", periods=80, freq="15min")
    d15 = pd.DataFrame({k: 98.9 for k in ("Open", "High", "Low", "Close")}, index=q)
    d1h = H.reindex(pd.date_range("2026-12-18", periods=80, freq="60min")).ffill().bfill()
    v = lambda jour: intraday.analyser(d15, d1h, jour, "NEUTRE", q[-1])["variation_jour"]
    assert v(donnees.combler(jours(d18=100, d21=102, d23=98.9), H, MERCREDI)) == pytest.approx(98.9 / 98 - 1)
    assert v(jours(d18=100, d21=102, d22=98, d23=98.9)) == v(jours(d18=100, d21=102, d22=98)) == pytest.approx(98.9 / 98 - 1)


def test_la_journee_en_cours_n_est_pas_encore_dans_l_historique():
    """Catch (22/12/2026, 1 h 42) : l'historique est relu toutes les 6 heures. La nuit, il n'a pas encore la nouvelle journée : 15 marchés sur 20 donnaient
    leur variation, et les niveaux du jour, par rapport à l'avant-veille."""
    plat = lambda m: pd.DataFrame({k: 97.0 for k in ("Open", "High", "Low", "Close")}, index=pd.date_range(end="2026-12-22 01:30", periods=90, freq=f"{m}min"))
    finies = jours(d18=100, d21=102)
    assert intraday.analyser(plat(15), plat(60), finies, "NEUTRE")["variation_jour"] == pytest.approx(97 / 102 - 1)
    assert {n["nom"]: n["prix"] for n in intraday.niveaux_cles(plat(60), finies)}["pivot du jour"] == pytest.approx(102)


def test_quand_les_prix_ont_ete_lus(monkeypatch, tmp_path):
    """Catch : la source refuse, les anciennes bougies resservent, et on les croit fraîches."""
    import os
    monkeypatch.setattr(donnees, "CACHE", tmp_path)
    assert donnees.lu_le("^GSPC", "15m") is None
    H.to_csv(tmp_path / "_GSPC_15m.csv")
    os.utime(tmp_path / "_GSPC_15m.csv", (1_798_000_000, 1_798_000_000))
    assert len(donnees.charger_intraday("^GSPC", "15m", 60, max_age_min=1e9)) == len(H)            # c'est bien ce fichier qui sert
    assert donnees.lu_le("^GSPC", "15m") == pd.Timestamp(1_798_000_000, unit="s")
