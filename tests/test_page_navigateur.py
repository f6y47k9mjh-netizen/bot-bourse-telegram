"""La vraie page dans un vrai navigateur, sur un vrai passage du générateur. Sauté si Node ou Playwright est absent."""
import functools
import http.server
import json
import shutil
import subprocess
import threading
from datetime import datetime, timedelta, timezone

import pytest

from test_passage import installer, valider_un_achat


def playwright() -> bool:
    return bool(shutil.which("node")) and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], R = {erreurs: []}, b = await chromium.launch();
  const c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true});
  const g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000;
  await c.addInitScript(g => {                                         // l'heure est arrêtée : seul un vrai changement peut modifier la page
    const Vrai = Date; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(g); } static now(){ return g; } };
    localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); sessionStorage.setItem('intro', '1');
    window.__traits = 0; const s = CanvasRenderingContext2D.prototype.stroke; CanvasRenderingContext2D.prototype.stroke = function(...a){ __traits++; return s.apply(this, a); };
  }, g);
  const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); p.on('console', m => m.type() === 'error' && R.erreurs.push(m.text() + ' ' + (m.location().url || '')));
  await p.goto(url); await p.waitForFunction(() => document.querySelector('#piedVersion').textContent.startsWith('Analyse')); await p.waitForTimeout(3200);
  const f = async (nom, code) => { try { R[nom] = await p.evaluate(code); } catch(e) { R[nom] = 'ERREUR ' + e.message.split('\n')[0]; } };
  await p.evaluate(() => {
    window.att = ms => new Promise(r => setTimeout(r, ms));
    window.changements = (el, f) => { const o = new MutationObserver(() => {}); o.observe(el, {childList: true, subtree: true, attributes: true, characterData: true}); f(); const l = o.takeRecords(); o.disconnect(); return l.length; };
    window.bouger = k => { for (const a of DATA.actifs) { a.prix *= k; for (const e of Object.values(a.echelles)) if (e.prix) e.prix *= k; } };
  });
  await f('apercu', () => document.querySelectorAll('#apercu .ligne').length);
  await f('au_repos', async () => { const n = __traits; await att(700); return __traits - n; });
  await f('rien_de_neuf', () => changements(document.querySelector('main'), () => rendre()));
  await f('details', async () => { const d = document.querySelector('#enCours details'); d.open = true; bouger(1.0004); rendre(); await att(50); return [d.isConnected, d.open, document.querySelectorAll('#enCours details').length]; });
  await f('caches', () => changements(document.querySelector('[data-panneau="marches"]'), () => { bouger(1.0003); rendre(); }));
  await f('ouvert_a_jour', async () => { ouvrirOnglet('marches', {anim: false}); const a = DATA.actifs[0]; await att(1100);
    return [document.querySelector(`#marches [data-marche="${a.ticker}"] [data-v]`).textContent, prix(a.echelles[TF].prix)]; });
  await f('chiffre', async () => { bouger(1.01); rendre(); await att(120); bouger(.985); rendre(); await att(1100); const a = DATA.actifs[1];
    return [document.querySelector(`#marches [data-marche="${a.ticker}"] [data-v]`).textContent, prix(a.echelles[TF].prix)]; });
  await f('ordre_change', async () => { const el = document.querySelector('#marches [data-marche="BTC-USD"]'); store.set('favoris', ['BTC-USD']); rendre(); await att(50);
    const l = [...document.querySelectorAll('#marches [data-marche]')]; return [l[0] === el, l.length, new Set(l.map(x => x.dataset.marche)).size]; });
  await f('en_cours_resultats', () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); return [document.querySelectorAll('#enCoursRes article').length, document.querySelectorAll('#enCours article').length]; });
  await f('defilement', async () => { ouvrirSous('semaines'); const z = document.querySelector('#semBarres'); z.scrollLeft = 40; await att(300); const avant = z.scrollLeft; bouger(1.001); rendre(); await att(50); return [z.isConnected, z.scrollLeft === avant, avant > 0 && avant < z.scrollWidth - z.clientWidth - 40]; });
  await f('courbe_gardee', async () => { ouvrirSous('bilan'); const cv = document.querySelector('#zgPerf canvas'); rendre(); await att(50); return [!!cv, !!cv && cv.isConnected, document.querySelectorAll('#zgPerf canvas').length]; });
  await f('prets_d_avance', async () => { ouvrirOnglet('maintenant', {anim: false}); bouger(1.002); rendre(); await att(2500);
    return changements(document.querySelector('[data-panneau="marches"] #marches'), () => ouvrirOnglet('marches', {anim: false})); });
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def fabriquer(tmp):
    """Un vrai passage du générateur (trois marchés, un ordre en cours), avec quatorze ordres terminés, un par semaine."""
    with pytest.MonkeyPatch.context() as m:
        passer, _, dossier = installer(m, tmp)
        valider_un_achat(m)
        passer()
    f = dossier / "journal.json"
    ordre, = json.loads(f.read_text(encoding="utf-8"))
    passes = []
    for k in range(14):                                                # une semaine sur deux gagnée, sur trois mois et demi
        d = datetime.now(timezone.utc) - timedelta(days=7 * (14 - k))
        gagne = k % 2 == 0
        passes.append({**ordre, "date": d.isoformat(timespec="minutes"), "fin": (d + timedelta(hours=9)).isoformat(timespec="minutes"),
                       "resultat": "gagne" if gagne else "perdu", "r": 1.5 if gagne else -1.0})
    f.write_text(json.dumps([*passes, ordre]), encoding="utf-8")
    return dossier


class Muet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def naviguer(script, dossier, sorte=Muet):
    """Sert le dossier, lance la visite dans le navigateur, rend ce qu'elle a relevé."""
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(sorte, directory=str(dossier)))
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        r = subprocess.run(["node", "-e", script, f"http://127.0.0.1:{serveur.server_port}/"], capture_output=True, text=True, timeout=90)
    finally:
        serveur.shutdown()
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def visite(tmp_path_factory):
    """Une visite complète sur un téléphone ; chaque test regarde une seule chose."""
    return naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("page")))


def test_aucune_erreur(visite):
    assert [e for e in visite["erreurs"] if "fonts.g" not in e] == []


def test_les_marches_en_un_coup_d_oeil(visite):
    assert visite["apercu"] == 3


def test_trades_en_cours_aussi_dans_les_resultats(visite):
    assert visite["en_cours_resultats"] == [1, 1]


def test_rien_ne_travaille_quand_rien_ne_bouge(visite):
    """Catch : un dessin refait sans arrêt pendant que tu lis ou que tu fais défiler (l'appli saccade et la batterie fond)."""
    assert visite["au_repos"] == 0


def test_une_analyse_identique_ne_touche_a_rien(visite):
    """Catch : une page réécrite toutes les deux minutes (détails refermés, animations rejouées, défilement perdu)."""
    assert visite["rien_de_neuf"] == 0


def test_un_detail_ouvert_reste_ouvert(visite):
    assert visite["details"] == [True, True, 1]


def test_seul_l_onglet_affiche_est_dessine(visite):
    assert visite["caches"] == 0


def test_un_onglet_s_ouvre_a_jour(visite):
    assert visite["ouvert_a_jour"][0] == visite["ouvert_a_jour"][1]


def test_un_chiffre_anime_finit_sur_la_derniere_valeur(visite):
    """Catch : l'animation d'une ancienne valeur qui écrase la nouvelle."""
    assert visite["chiffre"][0] == visite["chiffre"][1]


def test_un_marche_change_de_place_sans_etre_recree(visite):
    assert visite["ordre_change"] == [True, 3, 3]


def test_le_defilement_des_semaines_est_garde(visite):
    assert visite["defilement"] == [True, True, True]


def test_la_courbe_des_resultats_est_gardee(visite):
    assert visite["courbe_gardee"] == [True, True, 1]


def test_les_autres_onglets_sont_prets_d_avance(visite):
    """Catch : un onglet dessiné seulement quand on le touche."""
    assert visite["prets_d_avance"] == 0
