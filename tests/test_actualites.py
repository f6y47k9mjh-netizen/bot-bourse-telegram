"""Actualités de chaque marché : relues toutes les 10 minutes, et jamais oubliées parce que Google refuse une lecture."""
import datetime as dt
import urllib.error

import feedparser
import pytest

from trading import actualites, donnees

MIDI = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)


class Google:
    """Google Actualités : compte les lectures ; quand on le relit trop souvent, il répond 429 et une page à la place de la liste."""
    def __init__(self):
        self.lectures, self.reponse = [], self.articles(("Gold surges to record high", 1), ("Gold slips", 47))

    @staticmethod
    def articles(*titres):
        return feedparser.FeedParserDict(bozo=False, status=200, entries=[feedparser.FeedParserDict(
            title=t, link=f"https://exemple.org/{i}", published_parsed=(MIDI - dt.timedelta(hours=h)).timetuple()) for i, (t, h) in enumerate(titres)])

    def refuser(self):
        self.reponse = feedparser.FeedParserDict(bozo=True, bozo_exception=ValueError("not well-formed"), status=429, entries=[])

    def parse(self, url):
        self.lectures.append(url)
        if isinstance(self.reponse, Exception):
            raise self.reponse
        return self.reponse


@pytest.fixture
def google(monkeypatch, tmp_path):
    g = Google()
    monkeypatch.setattr(actualites.feedparser, "parse", g.parse)
    monkeypatch.setattr(donnees, "CACHE", tmp_path / "pas encore créé")
    return g


def titres(minutes, requete="gold price"):
    """Les titres connus à midi + `minutes`."""
    return [a["titre"] for a in actualites.recuperer(requete, maintenant=MIDI + dt.timedelta(minutes=minutes))]


def test_relues_toutes_les_dix_minutes(google):
    for m in range(0, 10, 2):                               # une analyse toutes les 2 minutes
        assert titres(m) == ["Gold surges to record high", "Gold slips"]
    assert len(google.lectures) == 1
    google.reponse = google.articles(("Gold falls", 0))
    assert titres(10) == ["Gold falls"] and len(google.lectures) == 2


def test_une_lecture_refusee_n_efface_pas_les_actualites(google):
    titres(0)
    google.refuser()
    assert titres(10) == ["Gold surges to record high", "Gold slips"]
    google.reponse = urllib.error.URLError("pas de réseau")
    assert titres(20) == ["Gold surges to record high", "Gold slips"] and len(google.lectures) == 3


def test_apres_un_refus_on_attend_cinq_minutes(google):
    """Catch (23/12/2026) : sur une machine que Google refuse en bloc, vingt lectures perdues d'avance à chaque analyse, et 22 secondes d'attente."""
    google.refuser()
    for m in (0, 2, 4):
        assert titres(m) == []
    assert len(google.lectures) == 1
    google.reponse = google.articles(("Gold falls", 0))
    assert titres(5) == ["Gold falls"] and len(google.lectures) == 2


def test_un_article_sort_apres_deux_jours_meme_sans_nouvelle_lecture(google):
    titres(0)
    google.refuser()
    assert titres(90) == ["Gold surges to record high"]     # l'autre a maintenant plus de 48 h


def test_chaque_marche_garde_ses_propres_actualites(google):
    titres(0)
    google.reponse = google.articles(("Bitcoin crashes", 2))
    assert titres(0, "bitcoin price") == ["Bitcoin crashes"]
    google.refuser()
    assert titres(11) == ["Gold surges to record high", "Gold slips"] and titres(11, "bitcoin price") == ["Bitcoin crashes"]


def test_vraiment_aucun_article(google):
    titres(0)
    google.reponse = google.articles()                      # réponse normale, mais vide : ce n'est pas un refus
    assert titres(10) == [] and titres(12) == [] and len(google.lectures) == 2


def test_rien_en_reserve_et_lecture_refusee(google):
    google.refuser()
    assert titres(0) == []
    assert actualites.analyser([])["score"] == 0.0
