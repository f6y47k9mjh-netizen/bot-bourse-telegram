"""L'ouverture de l'appli dans un vrai navigateur : réseau lent, réseau coupé, nouvelle version. Sauté si Node ou Playwright est absent."""
import json
import re
import time
import urllib.parse
from pathlib import Path

import pytest

from test_page_navigateur import Muet, fabriquer, naviguer, playwright

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], R = {erreurs: [], ailleurs: []}, b = await chromium.launch(), regler = q => fetch(url + '__?' + q);
  const recul = 864e5 * Math.round((Date.now() - Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le)) / 864e5);   // site fabriqué un week-end, daté du vendredi : le téléphone aussi
  const contexte = async (intro = false) => { const c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true});
    await c.addInitScript(([intro, recul]) => { localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); if (!intro) sessionStorage.setItem('intro', '1');
      const Vrai = Date; if (recul) window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(Vrai.now() - recul); } static now(){ return Vrai.now() - recul; } }; }, [intro, recul]);
    c.on('request', r => { if (!r.url().startsWith(url) && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) R.ailleurs.push(r.url()); }); return c; };
  const ouvrir = async c => { const p = await c.newPage(); p.chargements = 0; p.on('load', () => p.chargements++); p.on('pageerror', e => R.erreurs.push(e.message)); await p.goto(url, {waitUntil: 'commit'}); return p; };
  const dit = (p, code) => p.evaluate(code).catch(e => 'ERREUR ' + e.message.split('\n')[0]);
  const attend = (p, code, ms = 6000) => p.waitForFunction(code, null, {timeout: ms}).then(() => true, () => false), pret = () => typeof CHARGE !== 'undefined' && CHARGE;   // sur une machine lente, la question peut arriver avant la page
  const etat = () => ({attente: document.body.classList.contains('en-maj'), statut: document.querySelector('#statut').textContent, charge: CHARGE, messages: document.querySelectorAll('#toasts > *').length,
    bouton: getComputedStyle(document.querySelector('#hero .actions button')).pointerEvents, trades: document.querySelectorAll('#enCours article').length});

  const c = await contexte(); let p = await ouvrir(c);                                 // première visite
  await attend(p, pret); await dit(p, async () => { await navigator.serviceWorker.ready; while (!navigator.serviceWorker.controller) await new Promise(r => setTimeout(r, 30)); await charger(); });
  await p.waitForTimeout(400); R.police = await dit(p, () => document.fonts.check('600 20px "Inter Tight"') && [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/"/g, '')).sort());
  const cdp = process.env.MOTEUR ? null : await c.newCDPSession(p), pages = async () => cdp ? (await cdp.send('Performance.getMetrics')).metrics.find(m => m.name === 'LayoutCount').value : 0;   // cette mesure n'existe que dans Chrome
  if (cdp) await cdp.send('Performance.enable'); await p.waitForTimeout(3000); const avant = await pages(); await p.waitForTimeout(2000); R.repos = await pages() - avant;   // page ouverte, personne n'y touche
  R.retard = await dit(p, () => { const vu = () => !!document.querySelector('#notesHero .retard'), l = [vu()], g = DATA.genere_le; DATA.genere_le = new Date(Date.now() - 1500000).toISOString(); tic(); l.push(vu()); DATA.genere_le = g; tic(); return [...l, vu()]; });
  await dit(p, () => localStorage.setItem('vus3', '[]')); await p.close();             // comme si l'ordre en cours n'avait encore jamais été vu

  await regler('attente=2500'); p = await ouvrir(c);                                   // réseau lent
  R.vite = await attend(p, () => typeof DATA !== 'undefined' && DATA && document.querySelector('#enCours article'), 2000); R.pendant = await dit(p, etat);
  await attend(p, pret); await p.waitForTimeout(500); R.apres = await dit(p, etat); await p.close();

  await regler('attente=0&coupe=1'); p = await ouvrir(c); await attend(p, pret); R.coupe = await dit(p, etat); await p.close();   // réseau coupé

  await regler('coupe=0&annonce=pas-encore'); p = await ouvrir(c); await attend(p, pret);   // une version annoncée, mais pas encore en ligne
  await dit(p, () => verifier()); await p.waitForTimeout(900); R.annonce = [p.chargements, await dit(p, () => document.documentElement.dataset.page !== 'pas-encore')]; await p.close();

  await regler('version=nouvelle'); p = await ouvrir(c); await attend(p, () => document.documentElement.dataset.page === 'nouvelle');   // une nouvelle version en ligne
  await p.waitForTimeout(900); R.version = [await dit(p, () => document.documentElement.dataset.page), p.chargements];
  await dit(p, () => { ouvrirMarche(DATA.actifs[0].ticker); }); await regler('version=suivante'); await dit(p, () => verifier()); await p.waitForTimeout(700);
  R.occupe = [await dit(p, () => document.documentElement.dataset.page), await dit(p, () => document.querySelector('#feuille').open)];
  await dit(p, () => fermerFeuille()); await p.waitForTimeout(400); await dit(p, () => { GESTE = -1e9; verifier(); }); await attend(p, () => document.documentElement.dataset.page === 'suivante'); R.libre = await dit(p, () => document.documentElement.dataset.page);
  await p.close();

  const n = await contexte(true); p = await ouvrir(n); await attend(p, () => document.querySelector('#intro.fini')); R.intro_rapide = await dit(p, () => CHARGE); await p.close();   // écran d'ouverture
  await n.close(); const n2 = await contexte(true); await regler('attente=4000'); p = await ouvrir(n2); await attend(p, () => document.querySelector('#intro.fini')); R.intro_lente = await dit(p, () => CHARGE); await p.close();
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


class Reseau(Muet):
    """Le même site, avec un réseau réglable (lent, coupé) et des versions publiées pendant la visite."""
    attente, coupe = 0, False

    def do_GET(self):
        chemin, _, demande = self.path.partition("?")
        if chemin == "/appli/__":
            self.regler(dict(urllib.parse.parse_qsl(demande)))
            self.send_response(204)
            self.end_headers()
        elif Reseau.coupe:
            self.close_connection = True
        else:
            if chemin.endswith(".json"):
                time.sleep(Reseau.attente / 1000)
            super().do_GET()

    def regler(self, q):
        dossier = Path(self.directory)
        Reseau.attente, Reseau.coupe = int(q.get("attente", Reseau.attente)), q.get("coupe", str(int(Reseau.coupe))) == "1"
        if v := q.get("version"):
            f = dossier / "index.html"
            f.write_text(re.sub(r'data-page="[^"]*"', f'data-page="{v}"', f.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        if v := q.get("version") or q.get("annonce"):
            for nom in ("version.json", "signaux.json"):
                f = dossier / nom
                f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "page": v}), encoding="utf-8")


@pytest.fixture(scope="module")
def ouverture(tmp_path_factory):
    Reseau.attente, Reseau.coupe = 0, False
    return naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("ouverture")), Reseau)


def test_aucune_erreur(ouverture):
    assert ouverture["erreurs"] == []


def test_rien_ne_part_vers_un_autre_site(ouverture):
    """Les polices viennent de l'appli elle-même : rien à attendre d'un autre site avant d'afficher."""
    assert ouverture["ailleurs"] == [] and ouverture["police"] == ["Inter", "Inter Tight"]


def test_dernieres_donnees_affichees_sans_attendre_le_reseau(ouverture):
    assert ouverture["vite"] is True and ouverture["pendant"]["trades"] == 1 and ouverture["pendant"]["charge"] is False


def test_rien_a_faire_sur_des_donnees_pas_encore_confirmees(ouverture):
    """Catch : un ordre d'hier proposé comme s'il était de maintenant, ou annoncé par un message, pendant que la page attend le réseau."""
    p = ouverture["pendant"]
    assert p["attente"] is True and p["bouton"] == "none" and p["messages"] == 0 and p["statut"].startswith("Mise à jour")


def test_donnees_du_moment_des_qu_elles_arrivent(ouverture):
    a = ouverture["apres"]
    assert a["attente"] is False and a["bouton"] == "auto" and a["messages"] == 1 and a["statut"].startswith("En direct")


def test_la_page_se_repose(ouverture):
    """Catch : une animation qui refait la mise en page à chaque image, sans fin (batterie du téléphone)."""
    assert ouverture["repos"] <= 12


def test_analyse_en_retard_signalee_meme_sans_nouvelles_donnees(ouverture):
    """Catch : l'analyse s'arrête pendant que la page est ouverte, et l'ordre reste affiché comme s'il était de maintenant."""
    assert ouverture["retard"] == [False, True, False]


def test_sans_reseau_l_appli_s_ouvre(ouverture):
    c = ouverture["coupe"]
    assert c["trades"] == 1 and c["attente"] is False


def test_une_nouvelle_version_s_installe_toute_seule(ouverture):
    assert ouverture["version"] == ["nouvelle", 2]


def test_pas_de_rechargement_en_boucle(ouverture):
    """Catch : version.json publié un peu avant la page : l'appli se recharge sans fin."""
    assert ouverture["annonce"] == [1, True]


def test_jamais_de_rechargement_pendant_que_tu_regardes_un_marche(ouverture):
    assert ouverture["occupe"] == ["nouvelle", True] and ouverture["libre"] == "suivante"


def test_l_ecran_d_ouverture_n_attend_pas_pour_rien(ouverture):
    """Il part dès que les prix du moment sont là, et n'attend jamais un réseau trop lent."""
    assert ouverture["intro_rapide"] is True and ouverture["intro_lente"] is False
