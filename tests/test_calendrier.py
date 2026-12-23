"""Calendrier des grandes annonces : lu une fois par heure, et jamais oublié parce que la source refuse une lecture."""
import datetime as dt
import json

import pytest
import requests

from trading import calendrier, donnees

MIDI = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
PCE = {"title": "Core PCE Price Index m/m", "country": "USD", "impact": "High", "date": "2026-12-23T08:30:00-05:00"}   # 13 h 30 UTC


def apres(minutes: float) -> dt.datetime:
    return MIDI + dt.timedelta(minutes=minutes)


class Source:
    """Le site des annonces : compte les lectures ; quand on le relit trop souvent, il répond par une page de refus."""
    def __init__(self):
        self.lectures, self.code, self.corps = 0, 200, json.dumps([PCE])

    def refuser(self):
        self.code, self.corps = 429, "<!DOCTYPE html><title>Request Denied</title>"

    def get(self, url, **_):
        assert url == calendrier.URL
        self.lectures += 1
        r = requests.Response()
        r.status_code, r._content, r.encoding = self.code, self.corps.encode(), "utf-8"
        return r


@pytest.fixture
def source(monkeypatch, tmp_path):
    s = Source()
    monkeypatch.setattr(calendrier.requests, "get", s.get)
    monkeypatch.setattr(donnees, "CACHE", tmp_path / "pas encore créé")
    return s


def test_le_calendrier_est_lu_une_fois_par_heure(source):
    for k in range(0, 60, 2):                               # une analyse toutes les 2 minutes
        assert calendrier.charger(apres(k))["ok"]
    assert source.lectures == 1
    calendrier.charger(apres(60))
    assert source.lectures == 2


def test_une_lecture_refusee_n_oublie_pas_l_annonce(source):
    calendrier.charger(MIDI)
    source.refuser()
    for k in range(60, 136, 2):                             # de 30 min avant l'annonce à 45 min après
        c = calendrier.charger(apres(k))
        assert c["ok"] and c["blocage"] and c["blocage"]["nom"] == "inflation PCE", f"{k} min après midi : {c}"
    assert calendrier.charger(apres(136))["blocage"] is None


def test_une_liste_trop_vieille_le_dit_mais_sert_encore(source):
    source.corps = json.dumps([{**PCE, "date": "2026-12-24T08:30:00-05:00"}])
    calendrier.charger(MIDI)
    source.refuser()
    assert calendrier.charger(apres(23 * 60))["ok"]
    c = calendrier.charger(apres(25.5 * 60))                # le lendemain à 13 h 30 : plus d'un jour sans nouvelle lecture
    assert not c["ok"] and c["blocage"]["nom"] == "inflation PCE"


def test_premiere_lecture_refusee_puis_acceptee(source):
    bonne = source.code, source.corps
    source.refuser()
    assert calendrier.charger(MIDI) == {"ok": False, "prochaines": [], "blocage": None}
    source.code, source.corps = bonne
    assert not calendrier.charger(apres(2))["ok"] and source.lectures == 1      # refusée : redemandée 5 minutes plus tard
    assert calendrier.charger(apres(5))["ok"] and source.lectures == 2


@pytest.mark.parametrize("corps", ['{"error": "too many requests"}', "[]"])
def test_une_reponse_qui_n_est_pas_la_liste_ne_remplace_pas_la_bonne(source, corps):
    calendrier.charger(MIDI)
    source.corps = corps
    c = calendrier.charger(apres(70))
    assert source.lectures == 2 and c["blocage"]["nom"] == "inflation PCE"


def test_une_copie_abimee_est_relue(source):
    calendrier.charger(MIDI)
    [copie] = donnees.CACHE.iterdir()
    copie.write_text('{"lu": "2026-12')
    assert calendrier.charger(apres(2))["ok"] and source.lectures == 2
