"""La vraie page dans un vrai navigateur, sur un vrai passage du générateur. Sauté si Node ou Playwright est absent."""
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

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
    window.auRepos = async () => { let n = __traits, bon = 0;            // 0 : plus rien ne se dessine depuis 700 ms (le premier dessin arrive tard sur une machine chargée) ; 1 : ça ne s'arrête jamais
      for (let i = 0; i < 150; i++) { await att(100); if (__traits !== n) { n = __traits; bon = 0; } else if (++bon === 7) return 0; } return 1; };
    window.changements = (el, f) => { const o = new MutationObserver(() => {}); o.observe(el, {childList: true, subtree: true, attributes: true, characterData: true}); f(); const l = o.takeRecords(); o.disconnect(); return l.length; };
    window.bouger = k => { for (const a of DATA.actifs) { a.prix *= k; for (const e of Object.values(a.echelles)) if (e.prix) e.prix *= k; } };
  });
  await f('apercu', () => document.querySelectorAll('#apercu .ligne').length);
  await f('au_repos', () => auRepos());
  await f('rien_de_neuf', () => changements(document.querySelector('main'), () => rendre()));
  await f('details', async () => { const d = document.querySelector('#enCours details'); d.open = true; bouger(1.0004); rendre(); await att(50); return [d.isConnected, d.open, document.querySelectorAll('#enCours details').length]; });
  await f('caches', () => changements(document.querySelector('[data-panneau="marches"]'), () => { bouger(1.0003); rendre(); }));
  await f('ouvert_a_jour', async () => { ouvrirOnglet('marches', {anim: false}); const a = DATA.actifs[0]; await att(1100);
    return [document.querySelector(`#marches [data-marche="${a.ticker}"] [data-v]`).textContent, prix(prixActuel(a.ticker))]; });
  await f('chiffre', async () => { bouger(1.01); rendre(); await att(120); bouger(.985); rendre(); await att(1100); const a = DATA.actifs[1];
    return [document.querySelector(`#marches [data-marche="${a.ticker}"] [data-v]`).textContent, prix(prixActuel(a.ticker))]; });
  await f('ordre_change', async () => { const el = document.querySelector('#marches [data-marche="BTC-USD"]'); store.set('favoris', ['BTC-USD']); rendre(); await att(50);
    const l = [...document.querySelectorAll('#marches [data-marche]')]; return [l[0] === el, l.length, new Set(l.map(x => x.dataset.marche)).size]; });
  await f('en_cours_resultats', () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); return [document.querySelectorAll('#enCoursRes article').length, document.querySelectorAll('#enCours article').length]; });
  await f('bilan', () => { store.set('capital', 100); rendre(); const z = document.querySelector('[data-sous="bilan"]'), tailles = [...z.querySelectorAll('*')].filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())).map(e => parseFloat(getComputedStyle(e).fontSize));
    const total = document.querySelector('#perf [data-total]'), v = [Math.max(...tailles), total && total.textContent.trim(), rr(ordresFinis().reduce((t, j) => t + j.r, 0))]; store.set('capital', 10000); rendre(); return v; });
  await f('defilement', async () => { ouvrirSous('semaines'); const z = document.querySelector('#semBarres'); z.scrollLeft = 40; await att(300); const avant = z.scrollLeft; bouger(1.001); rendre(); await att(50); return [z.isConnected, z.scrollLeft === avant, avant > 0 && avant < z.scrollWidth - z.clientWidth - 40]; });
  await f('courbe_gardee', async () => { ouvrirSous('bilan'); const cv = document.querySelector('#zgPerf canvas'); rendre(); await att(50); return [!!cv, !!cv && cv.isConnected, document.querySelectorAll('#zgPerf canvas').length]; });
  await f('prets_d_avance', async () => { ouvrirOnglet('maintenant', {anim: false}); bouger(1.002); rendre(); await att(2500);
    return changements(document.querySelector('[data-panneau="marches"] #marches'), () => ouvrirOnglet('marches', {anim: false})); });
  await f('meme_total', () => { const finis = JOURNAL.filter(j => FINIS.includes(j.resultat)), somme = l => Math.round(l.reduce((t, x) => t + x, 0)), S = perfParSemaine(); return [somme(S.map(s => s.r * 100)) === somme(finis.map(j => j.r * 100)), S.flatMap(s => s.ordres).length, finis.length]; });
  await f('prix_du_moment', () => { const dit = (t, source) => { const a = marche(t), avant = [DATA.source_prix, a.intraday.ouvert]; DATA.source_prix = source; a.intraday.ouvert = true;
    const x = verifications(t, '1h').find(x => x.t === 'Le marché est ouvert').d; [DATA.source_prix, a.intraday.ouvert] = avant; return /retard/.test(x); }; return [dit('GC=F', 'yahoo'), dit('GC=F', 'capital'), dit('BTC-USD', 'yahoo')]; });
  await f('retour', async () => { ouvrirOnglet('resultats', {anim: false}); scrollTo(0, 300); await att(60); const y = scrollY; ouvrirOnglet('positions', {anim: false}); await att(60); const ailleurs = scrollY; ouvrirOnglet('resultats', {anim: false, reprendre: true}); const retrouve = Math.round(scrollY);
    scrollTo(0, 300); ouvrirOnglet('maintenant', {anim: false, reprendre: true}); return [y, ailleurs, retrouve, Math.round(scrollY)]; });   // l'accueil, lui, s'ouvre toujours en haut : l'ordre du moment y est
  // la salle des marchés, un marché en grand, une fiche et un ordre en train d'être passé restent en place quand une analyse arrive
  const redessine = async () => { await auRepos(); const n = __traits; Graphe.tous.forEach(g => g.dessiner()); const une = __traits - n; bouger(1.0007); rendre(); await att(1000); return [une, __traits - n - une]; };
  await p.evaluate(f => { window.redessine = eval(f); }, '(' + redessine + ')');
  await f('salle', async () => { ouvrirSalle('EURUSD=X'); await att(1700); const t = marcheCourantSalle(), page = document.querySelector(`#tPiste [data-t="${t}"]`), cv = page.querySelector('canvas'), [une, apres] = await redessine();
    return {t, garde: page.isConnected && cv.isConnected && [...document.querySelectorAll('#tPiste .t-graphe')].every(z => z.querySelectorAll('canvas').length <= 1), ou: marcheCourantSalle(), prix: page.querySelector('.t-prix b').textContent === prix(marche(t).echelles[SALLE.tf].prix), dessins: apres / une}; });
  await f('salle_filtre', async () => { SALLE.filtre = 'Crypto'; rendreSalle(); await att(1100); const seul = [...document.querySelectorAll('#tPiste .t-page')].map(x => x.dataset.t); SALLE.filtre = 'Tous'; rendreSalle(); await att(1100); return [seul, document.querySelectorAll('#tPiste .t-page').length, !!document.querySelector('#tPiste .t-page canvas'), document.querySelector('#tPiste').scrollLeft]; });
  await f('grand', async () => { ouvrirFocus('BTC-USD'); await att(1200); GF.fen = [20, 80]; const cv = document.querySelector('#zgF canvas'); await redessine();
    const vu = [cv.isConnected, GF.fen, document.querySelector('#tFocus .t-prix b').textContent === prix(marche('BTC-USD').echelles[SALLE.tf].prix)]; fermerFocus(); return vu; });
  await f('grand_echelle', async () => { const avant = SALLE.tf; ouvrirFocus('BTC-USD'); await att(500); document.querySelector('#tFocus [data-s-tf="4h"]').click(); await att(700);
    const vu = [SALLE.tf, SALLE.focus, [...document.querySelectorAll('#tFocus [data-s-tf]')].map(b => b.getAttribute('aria-pressed')).join(), GF.pour, document.querySelector('#tFocus .t-prix b').textContent === prix(marche('BTC-USD').echelles['4h'].prix)]; SALLE.tf = avant; fermerFocus(); return vu; });
  await f('mur', async () => { fermerSalle(true); await att(200); return tour.open; });
  await f('fiche', async () => { ouvrirMarche('GC=F', '1h'); await att(1300); const cv = document.querySelector('#zgM canvas'), i = document.querySelector('#alPrix'), corps = document.querySelector('#feuilleCorps'); i.focus(); i.value = '123'; corps.scrollTop = 90;
    const avant = document.querySelectorAll('#feuilleCorps .ordre').length; await redessine(); const vu = [cv.isConnected, i.isConnected && i.value, corps.scrollTop, document.querySelector('#feuilleTete .num').textContent === prix(marche('GC=F').echelles['1h'].prix)];
    ouvrirGuide(vueActif(marche('GC=F'), '1h')); await att(100); const alerte = () => !!document.querySelector('#guide .g-perime'), sain = alerte();
    marche('GC=F').echelles['1h'].valide = false; VUES.delete(marche('GC=F')); rendre(); await att(50);
    return {vu, ordre: [avant, document.querySelectorAll('#feuilleCorps .ordre').length], guide: [sain, alerte()]}; });
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def en_semaine(dossier):
    """Le week-end, la page ferme l'or et l'euro : un site fabriqué un samedi ou un dimanche est daté du vendredi, pour que son ordre s'y voie toujours."""
    recul = timedelta(days=max(0, datetime.now(ZoneInfo("Europe/Paris")).weekday() - 4))
    for f in dossier.rglob("*.json") if recul else ():
        t = re.sub(r"\d{4}-\d\d-\d\d", lambda jour: str(date.fromisoformat(jour[0]) - recul), f.read_text(encoding="utf-8"))
        f.write_text(re.sub(r'("t": ?\[)(\d+)', lambda debut: f"{debut[1]}{int(debut[2]) - recul // timedelta(minutes=1)}", t), encoding="utf-8")   # les courbes comptent en minutes


def fabriquer(tmp):
    """Un vrai passage du générateur (trois marchés, un ordre en cours), avec quatorze ordres terminés, un par semaine, et un vieil ordre arrêté sans date de fin."""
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
    sans_fin = {**ordre, "date": (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="minutes"), "resultat": "expire", "r": 0.39}   # l'ancienne règle des 48 h
    f.write_text(json.dumps([*passes, {k: v for k, v in sans_fin.items() if k != "fin"}, ordre]), encoding="utf-8")
    en_semaine(dossier)
    return dossier


class Muet(http.server.SimpleHTTPRequestHandler):
    """Le site dans un sous-dossier, comme sur GitHub Pages : rien ne répond en dehors."""
    def translate_path(self, path):
        return super().translate_path(path.removeprefix("/appli") if path.startswith("/appli/") else "/hors-du-site")

    def log_message(self, *a):
        pass


def naviguer(script, dossier, sorte=Muet):
    """Sert le dossier, lance la visite dans le navigateur, rend ce qu'elle a relevé."""
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(sorte, directory=str(dossier)))
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    if os.environ.get("MOTEUR"):                                       # labo : les mêmes visites dans le moteur de l'iPhone (MOTEUR=webkit)
        script = script.replace("const {chromium", f"const {{{os.environ['MOTEUR']}: chromium")
    try:
        r = subprocess.run(["node", "-e", script, f"http://127.0.0.1:{serveur.server_port}/appli/"], capture_output=True, text=True, timeout=90 if not os.environ.get("MOTEUR") else 240)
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


def test_le_bilan_reste_calme(visite):
    """Demandé le 22/12/2026 : plus de résultat écrit en énorme dans Résultats ; et avec 100 € de capital, les centimes comptent."""
    taille, total, attendu = visite["bilan"]
    assert taille <= 40 and total == attendu and "," in total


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


def test_la_salle_des_marches_reste_en_place(visite):
    """Catch : la salle reconstruite à chaque analyse : tous les graphiques rejoués, et l'écran qui change de marché tout seul."""
    s = visite["salle"]
    assert s["t"] == s["ou"] == "EURUSD=X" and s["garde"] is True and s["prix"] is True and s["dessins"] < 1.6


def test_la_salle_se_filtre(visite):
    assert visite["salle_filtre"] == [["BTC-USD"], 3, True, 0]              # retour au premier marché, déjà dessiné


def test_un_marche_en_grand_garde_son_zoom(visite):
    assert visite["grand"] == [True, [20, 80], True]


def test_changer_d_echelle_sans_quitter_le_marche_en_grand(visite):
    assert visite["grand_echelle"] == ["4h", "BTC-USD", "false,false,true,false", "BTC-USD4h", True]


def test_la_fiche_ouverte_suit_l_analyse(visite):
    """Catch : une fiche figée sur l'analyse d'il y a dix minutes, ou qui efface ce que tu es en train d'écrire."""
    assert visite["fiche"]["vu"] == [True, "123", 90, True]


def test_un_ordre_retire_disparait_partout(visite):
    """Catch : l'ordre n'est plus valable, mais la fiche ou le pas à pas ouverts continuent de le proposer."""
    assert visite["fiche"]["ordre"] == [1, 0] and visite["fiche"]["guide"] == [False, True]


def test_puis_je_entrer_dit_si_le_prix_est_en_retard(visite):
    """Catch : « le prix affiché est le prix du moment » sur l'or, dont le prix gratuit a dix minutes de retard."""
    assert visite["prix_du_moment"] == [True, False, False]


def test_on_retrouve_sa_place_en_revenant(visite):
    """Catch : revenir sur un onglet et se retrouver tout en haut, ou ailleurs dans la page."""
    assert visite["retour"] == [300, 0, 300, 0]


def test_les_semaines_et_le_bilan_disent_la_meme_chose(visite):
    """Catch : +91 € dans le bilan et +53 € dans les semaines, pour les mêmes ordres."""
    assert visite["meme_total"] == [True, 15, 15]
