"""L'onglet Outils dans un vrai navigateur : la galerie, une page par outil, et les pages de base qui restent simples. Sauté si Node ou Playwright est absent."""
import base64
import json
import re
import shutil

import pytest

from trading import alertes, push

from test_page_navigateur import fabriquer, naviguer, playwright
from test_relais import decoder

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

OUVRIR = r"""
const {chromium} = require('playwright');
const visiter = async (code, stock = {}) => {
  const url = process.argv[1], R = {erreurs: []}, b = await chromium.launch(), c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, serviceWorkers: 'block'});   // sans lui, Safari enverrait pour de vrai ce que la visite simule
  const g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000;
  await c.addInitScript(([g, stock]) => { const Vrai = Date; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(g); } static now(){ return g; } };
    if (!localStorage.getItem('bienvenue')) for (const [k, v] of Object.entries({bienvenue: 1, installMasque: true, ...stock})) localStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem('intro', '1');
    window.__dessins = 0; const s = CanvasRenderingContext2D.prototype.clearRect; CanvasRenderingContext2D.prototype.clearRect = function(...a){ __dessins++; return s.apply(this, a); }; }, [g, stock]);
  const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); p.on('console', m => m.type() === 'error' && R.erreurs.push(m.text() + ' ' + (m.location().url || '')));
  const pret = async () => { await p.waitForFunction(() => typeof CHARGE !== 'undefined' && CHARGE); await p.waitForTimeout(400); };
  // les relais publics, imités : « marche(nom) » dit lesquels acceptent. Ceux de type MQTT répondent en deux morceaux, avec des propriétés longues, comme les vrais
  R.depots = []; const relais = async marche => {
    await c.route(/^https:\/\/ntfy\./, async r => { const q = r.request(), h = new URL(q.url()).hostname; if (!marche(h)) return r.abort(); R.depots.push([h, q.method(), q.url(), q.postData(), q.headers()['content-type'] || '']);
      await r.fulfill({status: 200, contentType: 'application/json', headers: {'access-control-allow-origin': '*'}, body: '{}'}); });
    await c.routeWebSocket(/^wss:/, w => { const h = new URL(w.url()).hostname, vus = []; if (!marche(h)) return w.close();
      w.onMessage(m => { m = Buffer.from(m); vus.push(m.toString('base64')); if (m[0] === 0x10) { const x = Buffer.concat([Buffer.from([0x20, 0xCF, 1, 0, 0, 0xCB, 1, 0x1F, 0, 200]), Buffer.alloc(200, 120)]); w.send(x.subarray(0, 5)); w.send(x.subarray(5)); }
        if (m[0] === 0x33) { R.depots.push([h, 'MQTT', w.url(), vus.join(' '), '']); w.send(Buffer.from([0x40, 2, 0, 1])); } }); }); };
  await relais(() => false);
  const f = async (nom, code, x) => { try { R[nom] = await p.evaluate(code, x); } catch(e) { R[nom] = 'ERREUR ' + e.message.split('\n')[0]; } }, att = ms => p.waitForTimeout(ms);
  await p.addInitScript(() => { window.att = ms => new Promise(r => setTimeout(r, ms)); window.vu = s => { const e = document.querySelector(s); return !!e && e.getClientRects().length > 0; };
    window.texte = s => (document.querySelector(s) || {innerText: ''}).innerText.replace(/\s+/g, ' ').trim();
    window.changements = (el, f) => { const o = new MutationObserver(() => {}); o.observe(el, {childList: true, subtree: true, attributes: true, characterData: true}); f(); const l = o.takeRecords(); o.disconnect(); return l.length; }; });
  await code({p, c, R, f, att, url, pret, relais}); console.log(JSON.stringify(R)); await b.close();
};
"""

VISITE = OUVRIR + r"""
visiter(async ({p, R, f, att, url, pret}) => {
  await p.goto(url); await pret();
  await f('barre', () => [...document.querySelectorAll('#onglets button')].map(b => b.querySelector('span').textContent));
  await f('pages_simples', () => { const dans = (n, s) => !!document.querySelector(`[data-panneau="${n}"] ${s}`);
    return {reste: ['#point', '#barometre', '#fil', '#horloge'].filter(s => dans('maintenant', s)).concat(['#liens', '#actus'].filter(s => dans('marches', s)), ['#simulateur', '#objectif'].filter(s => dans('resultats', s))),
      ranges: ['#point', '#barometre', '#fil', '#horloge', '#liens', '#simulateur', '#actus', '#objectif'].filter(s => dans('outils', s)).length, gardes: ['#agenda', '#bientot', '#apercu', '#enCours', '#ordres'].filter(s => dans('maintenant', s)).length, carte: dans('marches', '#thermique')}; });
  await p.click('#onglets [data-onglet="outils"]'); await p.waitForFunction(() => document.body.dataset.vue === 'outils', null, {timeout: 5000}).catch(() => {}); await att(700);
  await f('galerie', () => [document.body.dataset.vue, OUTIL, [...document.querySelectorAll('[data-outil="galerie"] [data-ouvre]')].filter(e => e.getClientRects().length).map(e => e.dataset.ouvre), vu('#ouBarre')]);
  await f('rien_de_neuf', () => { rendre(); return changements(document.querySelector('[data-outil="galerie"]'), () => rendre()); });
  // un texte qui change sous le doigt : la question qui s'écrit toute seule sur la tuile
  await f('meme_texte', async () => { const d = document.createElement('i'); d.textContent = 'a'; const n = d.firstChild; ecrire(d, 'b'); const e = document.querySelector('#oTape'), m = e.firstChild, avant = e.textContent; await att(400); return [d.firstChild === n && d.textContent === 'b', e.firstChild === m, e.textContent !== avant]; });
  { const z = await p.locator('#oTape').boundingBox(); await p.waitForFunction(() => document.querySelector('#oTape').textContent.length > 8); await p.mouse.move(z.x + 40, z.y + 14); await p.mouse.down(); await att(130); await p.mouse.up(); await att(500); R.appui = await p.evaluate(() => OUTIL); if (R.appui !== 'galerie') { await p.goBack(); await att(450); } }
  // chaque outil s'ouvre, montre quelque chose, et le geste « retour » ramène à la galerie
  R.outils = {};
  for (const o of ['radar', 'demande', 'alertes', 'heures', 'saisons', 'point', 'actus', 'barometre', 'horloge', 'liens', 'fil', 'objectif', 'simulateur']) {
    await p.click(`[data-outil="galerie"] [data-ouvre="${o}"]`); await att(650);
    const dedans = await p.evaluate(o => [ONGLET, OUTIL, vu('#ouBarre'), document.querySelector(`[data-outil="${o}"]`).innerText.trim().length > 60, scrollY], o);
    await p.goBack(); await att(450); R.outils[o] = [...dedans, await p.evaluate(() => [ONGLET, OUTIL])];
  }
  await f('passer', async () => { ouvrirOutil('horloge'); await att(500); document.querySelector('#ouBarre [data-ouvre="barometre"]').click(); await att(500); const a = OUTIL; history.back(); await att(400); return [a, OUTIL, ONGLET]; });
  await f('feuille', async () => { ouvrirOutil('barometre'); await att(500); ouvrirReglages(); await att(400); history.back(); await att(500); const a = [feuille.open, OUTIL]; history.back(); await att(400); return [...a, OUTIL]; });
  await f('retape', async () => { ouvrirOutil('fil'); await att(500); document.querySelector('#onglets [data-onglet="outils"]').click(); await att(500); return OUTIL; });
  await f('ailleurs', async () => { ouvrirOutil('fil'); await att(500); document.querySelector('#onglets [data-onglet="marches"]').click(); await att(500); document.querySelector('#onglets [data-onglet="outils"]').click(); await att(500); const a = OUTIL; history.back(); await att(400); return [a, OUTIL, ONGLET]; });
  await f('au_repos', async () => { ouvrirOnglet('maintenant', {anim: false}); await att(600); const n = __dessins; await att(700); return __dessins - n; });
  await f('sans_attendre', async () => { rendre(); await att(1500); return [...A_DESSINER].filter(n => n.startsWith('out-')).length; });
});
"""


@pytest.fixture(scope="module")
def dossier(tmp_path_factory):
    return fabriquer(tmp_path_factory.mktemp("outils"))


@pytest.fixture(scope="module")
def visite(dossier):
    return naviguer(VISITE, dossier)


OUTILS = ["radar", "demande", "alertes", "heures", "saisons", "point", "actus", "barometre", "horloge", "liens", "fil", "objectif", "simulateur"]


def test_aucune_erreur(visite):
    assert visite["erreurs"] == []


def test_un_cinquieme_onglet(visite):
    assert visite["barre"] == ["Maintenant", "Positions", "Marchés", "Résultats", "Outils"]


def test_les_pages_de_base_restent_simples(visite):
    """Demandé le 22/12/2026 : les fonctionnalités dans des onglets à part, jamais sur les pages de base ; et rien de ce qui n'était pas dans la liste ne bouge."""
    assert visite["pages_simples"] == {"reste": [], "ranges": 8, "gardes": 5, "carte": True}


def test_la_galerie_mene_a_chaque_outil(visite):
    vue, outil, tuiles, barre = visite["galerie"]
    assert (vue, outil, barre) == ("outils", "galerie", False) and [o for o in OUTILS if o not in tuiles] == []


def test_un_clic_n_est_jamais_perdu_quand_le_texte_change_dessous(visite):
    """Catch : dans Safari, cliquer sur la question qui s'écrit toute seule ne faisait rien : son texte, remplacé pendant l'appui, emportait le clic."""
    assert visite["meme_texte"] == [True, True, True] and visite["appui"] == "demande"


@pytest.mark.parametrize("outil", OUTILS)
def test_chaque_outil_s_ouvre_et_le_retour_ramene_a_la_galerie(visite, outil):
    assert visite["outils"][outil] == ["outils", outil, True, True, 0, ["outils", "galerie"]]


def test_passer_d_un_outil_a_l_autre_puis_revenir_a_la_galerie(visite):
    """Catch : devoir refermer cinq outils un par un pour sortir."""
    assert visite["passer"] == ["barometre", "galerie", "outils"]


def test_fermer_une_fiche_ne_ferme_pas_l_outil(visite):
    assert visite["feuille"] == [False, "barometre", "galerie"]


def test_retoucher_l_onglet_ramene_a_la_galerie(visite):
    assert visite["retape"] == "galerie"


def test_changer_d_onglet_puis_revenir_garde_l_outil(visite):
    assert visite["ailleurs"] == ["fil", "galerie", "outils"]


def test_les_outils_ne_travaillent_pas_quand_on_est_ailleurs(visite):
    """Catch : un radar qui tourne dans le vide et vide la batterie, ou dix outils préparés pour rien à chaque analyse."""
    assert visite["au_repos"] == 0 and visite["sans_attendre"] == len(OUTILS)


def test_une_analyse_identique_ne_touche_pas_a_la_galerie(visite):
    assert visite["rien_de_neuf"] == 0


# ---------------------------------------------------------------- le radar

VISITE_RADAR = OUVRIR + r"""
visiter(async ({p, R, f, att, url, pret}) => {
  await p.goto(url); await pret(); await f('ouvrir', async () => { ouvrirOutil('radar'); await att(800); return OUTIL; });
  const pos = t => p.evaluate(t => { const e = document.querySelector(`#oRadar .ra-pt[data-radar="${t}"]`).getBoundingClientRect(), z = document.querySelector('#raZone').getBoundingClientRect();
    return [e.x + e.width / 2, e.y + e.height / 2, Math.hypot(e.x + e.width / 2 - z.x - z.width / 2, e.y + e.height / 2 - z.y - z.height / 2) / (z.width / 2)]; }, t);
  await f('points', () => { const l = [...document.querySelectorAll('#oRadar .ra-pt')]; return [l.length, new Set(l.map(e => e.dataset.radar)).size, DATA.actifs.length]; });
  await f('sens', () => pourRadar().every(x => document.querySelector(`#oRadar .ra-pt[data-radar="${x.a.ticker}"]`).classList.contains(x.sens === 'ACHAT' ? 'up' : 'down')));
  await f('choisi', () => { const x = pourRadar().sort((a, b) => a.d - b.d)[0]; return [texte('#raDetail h3') === nomCourt(x.a), document.querySelectorAll('#raDetail .ctl li').length, document.querySelectorAll('#raDetail .ctl li.non').length === x.manque]; });
  await f('valide', () => { const x = pourRadar().find(x => x.valide); return x && x.a.ticker; });
  if (R.valide) R.au_centre = (await pos(R.valide))[2];
  R.autres = []; for (const t of await p.evaluate(() => pourRadar().filter(x => !x.valide).map(x => x.a.ticker))) R.autres.push((await pos(t))[2]);
  R.visibles = {}; await p.evaluate(() => document.querySelector('#raZone').scrollIntoView({block: 'center'})); await att(300);
  for (const t of await p.evaluate(() => pourRadar().map(x => x.a.ticker))) { const [x, y] = await pos(t), png = (await p.screenshot({clip: {x: x - 6, y: y - 6, width: 12, height: 12}})).toString('base64');
    R.visibles[t] = await p.evaluate(async b => { const i = new Image(); i.src = 'data:image/png;base64,' + b; await i.decode(); const c = document.createElement('canvas').getContext('2d'); c.drawImage(i, 0, 0, 12, 12); const d = c.getImageData(0, 0, 12, 12).data; let n = 0; for (let k = 0; k < d.length; k += 4) n += Math.abs(d[k] - d[k + 1]) > 60; return n; }, png); }
  const [x, y] = await pos('EURUSD=X'); await p.touchscreen.tap(x, y); await att(300);
  await f('touche', () => [texte('#raDetail h3'), document.querySelector('#oRadar .ra-pt.on').dataset.radar]);
  await f('fiche', async () => { document.querySelector('#raDetail [data-marche]').click(); await att(500); const a = [feuille.open, texte('#feuilleTete h3').startsWith('EUR/USD')]; history.back(); await att(500); return [...a, feuille.open, OUTIL]; });
  await f('echelle', async () => { document.querySelector('#oRadar [data-radar-tf="4h"]').click(); await att(200); return [RADAR.tf, document.querySelector('#oRadar [data-radar-tf].on').dataset.radarTf, pourRadar().every(x => x.tf === '4h')]; });
  await f('echelle_du_haut', async () => { choisirTF('15m'); await att(200); const a = RADAR.tf; document.querySelector('#oRadar [data-radar-tf=""]').click(); await att(100); choisirTF(''); return [a, RADAR.tf]; });
  await f('liste', async () => { const l = [...document.querySelectorAll('#raListe [data-radar]')]; l[l.length - 1].click(); await att(700); return [l.length === Math.min(5, DATA.actifs.length), RADAR.sel === l[l.length - 1].dataset.radar, document.querySelectorAll('#raListe .seg6 i').length === 6 * l.length]; });
  await f('ferie', () => { const g = DATA.feries; DATA.feries = {...g, aujourdhui: {nom: 'veille de Noël (séances écourtées)'}}; RADAR.cle = ''; const d = etatsRadar().find(x => x.a.categorie !== 'Crypto').l[0].l.find(x => x.cle === 'feu').d; DATA.feries = g; RADAR.cle = ''; return d; });
  await f('identique', () => { rendre(); return changements(document.querySelector('#oRadar'), () => rendre()); });
  const marche = () => p.evaluate(() => getComputedStyle(document.querySelector('#oRadar .balai')).animationPlayState);
  await p.evaluate(() => scrollTo(0, 0)); await att(300); const a = await marche(); await p.evaluate(() => scrollTo(0, 99999)); await att(400); R.dort = [a, await marche(), await p.evaluate(() => scrollY > 300)];
  await f('lisible', () => { const t = document.querySelector('#oRadar').innerText; return [/undefined|NaN|null|\[object/.test(t), t.length > 300]; });
});
"""


@pytest.fixture(scope="module")
def radar(dossier):
    return naviguer(VISITE_RADAR, dossier)


def test_radar_un_point_par_marche(radar):
    assert radar["erreurs"] == [] and radar["ouvrir"] == "radar"
    assert radar["points"][0] == radar["points"][1] == radar["points"][2] and radar["sens"] is True


def test_radar_le_plus_proche_est_explique_d_abord(radar):
    assert radar["choisi"] == [True, 6, True]


def test_radar_un_ordre_valide_est_au_centre(radar):
    assert radar["valide"] and radar["au_centre"] < .13 and len(radar["autres"]) >= 1 and min(radar["autres"]) > .15


def test_radar_chaque_point_se_voit(radar):
    """Catch : le point d'un ordre validé, celui qui compte, héritait du style « .ordre » (cadre coupé) et disparaissait."""
    assert len(radar["visibles"]) == radar["points"][0] and min(radar["visibles"].values()) >= 12, radar["visibles"]


def test_radar_toucher_un_point_dit_ce_qu_il_manque(radar):
    """Promis : « Tu touches un point et tu vois ce qu'il manque. »"""
    assert radar["touche"] == ["EUR/USD", "EURUSD=X"] and radar["fiche"] == [True, True, False, "radar"]


def test_radar_un_jour_ferie_se_lit_d_un_trait(radar):
    """Catch : « Jour férié (veille de Noël (séances écourtées)) »."""
    assert radar["ferie"] == "Jour férié (veille de Noël) : pas de nouvel ordre aujourd'hui."


def test_radar_une_echelle_ou_toutes(radar):
    assert radar["echelle"] == ["4h", "4h", True] and radar["echelle_du_haut"] == ["4h", ""]   # le choix fait en haut de Maintenant ne change rien ici : le radar a le sien


def test_radar_la_liste_des_plus_proches(radar):
    assert radar["liste"] == [True, True, True] and radar["lisible"] == [False, True]


def test_radar_ne_tourne_que_sous_tes_yeux(radar):
    assert radar["dort"] == ["running", "paused", True] and radar["identique"] == 0


# ---------------------------------------------------------------- les heures et les saisons

HEURES_OR = [.10, .09, .11, .12, .10, .10, .11, .13, .18, .20, .19, .16, .15, .22, .30, .42, .45, .40, .24, .20, .17, .15, .12, None]   # fermé de 23 h à minuit
SAISON_OR = [[3.1, 1.2, 4.0, 2.2, 0.8, -1.4, 5.1, 2.0, 1.1, -0.6][k // 12] if k % 12 == 1 else round(((k * 37) % 21 - 10) / 3, 1) for k in range(120)]   # de décembre 2016 à novembre 2026 ; en janvier, 8 hausses et 2 baisses


@pytest.fixture(scope="module")
def dossier_or(dossier, tmp_path_factory):
    """Le même site, avec des heures et des saisons connues : l'or a tout, le Bitcoin n'a que ses heures, l'euro n'a rien."""
    ici = tmp_path_factory.mktemp("or") / "site"
    shutil.copytree(dossier, ici)
    (ici / "outils.json").write_text(json.dumps({"heures": {"GC=F": {"h": HEURES_OR, "jours": 503, "j": [.9, 1.0, 1.4, 1.0, .9, None, None]},
                                                            "BTC-USD": {"h": [.2] * 20 + [.5] * 3 + [.2], "jours": 730, "j": [1, 1, 1.02, 1, 1, .98, 1]}},
                                                 "saisons": {"GC=F": {"debut": "2016-12", "v": SAISON_OR, "encours": 1.2}}}), encoding="utf-8")
    return ici


VISITE_TEMPS = OUVRIR + r"""
visiter(async ({p, R, f, att, url, pret}) => {
  await p.goto(url); await pret();
  await p.click('#onglets [data-onglet="outils"]'); await att(900);
  await f('tuiles', () => [texte('.tui.heures strong'), document.querySelectorAll('.tui.heures svg path').length >= 23, document.querySelectorAll('.tui.saisons svg rect').length]);
  await p.evaluate(() => ouvrirOutil('heures')); await att(700);
  await f('cadran', () => { const l = [...document.querySelectorAll('#heCadran [data-heure]')]; return [l.length, l.filter(e => e.classList.contains('ferme')).map(e => +e.dataset.heure), l.filter(e => e.classList.contains('fort')).map(e => +e.dataset.heure)]; });
  await f('titre_heures', () => texte('#oHeures h2'));
  await f('heure', async () => { document.querySelector('#heCadran [data-heure="3"]').dispatchEvent(new MouseEvent('click', {bubbles: true})); await att(100); const a = texte('#heInfo'); document.querySelector('#heCadran [data-heure="23"]').dispatchEvent(new MouseEvent('click', {bubbles: true})); await att(100); return [a, texte('#heInfo')]; });
  await f('jours', () => [texte('#heJours'), document.querySelectorAll('#heJours .jr').length]);
  await f('bande', () => [...document.querySelectorAll('#heTout [data-marche-outil]')].map(e => e.dataset.marcheOutil));
  await f('identique_h', () => { rendre(); return changements(document.querySelector('#oHeures'), () => rendre()); });
  await f('autre', async () => { document.querySelector('#heTout [data-marche-outil="BTC-USD"]').click(); await att(200); return [texte('#oHeures h2'), texte('#heJours'), marcheOutil()]; });
  await f('sans_donnees', async () => { document.querySelector('#oHeures .filtres [data-marche-outil="EURUSD=X"]').click(); await att(200); const a = document.querySelector('#oHeures').innerText; document.querySelector('#oHeures .filtres [data-marche-outil="GC=F"]').click(); await att(200); return [/pas (encore )?assez/i.test(a), /undefined|NaN|null/.test(a), marcheOutil()]; });
  await p.evaluate(() => ouvrirOutil('saisons')); await att(700);
  await f('mois', () => { const l = [...document.querySelectorAll('#saCases [data-mois]')], base = +document.querySelector('#saCases svg').dataset.base; const c = [...document.querySelectorAll('#saCases rect.c')];
    return [l.length, c.length, c.every(r => r.classList.contains('up') ? +r.getAttribute('y') < base : +r.getAttribute('y') > base)]; });
  await f('minuscule', async () => { const vraie = Object.getOwnPropertyDescriptor(window, 'innerWidth'), lire = () => document.querySelector('#saCases svg').getAttribute('viewBox'), avant = lire(); Object.defineProperty(window, 'innerWidth', {value: 4, configurable: true}); dispatchEvent(new Event('resize')); await att(150);
    const pendant = lire(); Object.defineProperty(window, 'innerWidth', vraie); dispatchEvent(new Event('resize')); await att(150); return [pendant === avant, lire() === avant]; });
  await f('titre_du_mois', () => { const n = moisParis(), m = saisonDe(OUTILS.d.saisons['GC=F'])[n]; return [texte('#oSaisons h2').toLowerCase().includes(MOIS_FR[n]), texte('#oSaisons h2').includes(String(Math.max(m.haut, m.bas)))]; });
  await f('janvier', async () => { document.querySelector('#saCases [data-mois="0"]').dispatchEvent(new MouseEvent('click', {bubbles: true})); await att(150); return [texte('#oSaisons h2'), [...document.querySelectorAll('#saAnnees .an')].map(e => e.innerText.replace(/\s+/g, ' ').trim())]; });
  await f('classement', () => [...document.querySelectorAll('#saTout [data-marche-outil]')].map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  await f('honnete', () => /hasard/.test(document.querySelector('#oSaisons').innerText));
  await f('sans_saisons', async () => { document.querySelector('#oSaisons .filtres [data-marche-outil="BTC-USD"]').click(); await att(200); const a = document.querySelector('#oSaisons').innerText; return [/pas (encore )?assez/i.test(a), /undefined|NaN|null/.test(a)]; });
});
"""


@pytest.fixture(scope="module")
def temps(dossier_or):
    return naviguer(VISITE_TEMPS, dossier_or)


def test_les_tuiles_montrent_deja_quelque_chose(temps):
    assert temps["erreurs"] == [] and temps["tuiles"][0].replace("\xa0", " ") == "15 h – 18 h" and temps["tuiles"][1] is True and temps["tuiles"][2] == sum(x != 0 for x in SAISON_OR)


def test_le_cadran_des_heures(temps):
    """Promis : « Un cadran de 24 h par marché : quand il bouge le plus. »"""
    assert temps["cadran"] == [24, [23], [15, 16, 17]]
    assert "15 h" in temps["titre_heures"] and "18 h" in temps["titre_heures"] and temps["titre_heures"].startswith("L'or")


def test_toucher_une_heure_donne_son_chiffre(temps):
    trois, ferme = temps["heure"]
    assert "3 h" in trois and "4 h" in trois and "0,12" in trois and "fermé" in ferme.lower()


def test_les_jours_de_la_semaine(temps):
    """Catch : un « meilleur jour » annoncé quand tous les jours se valent (Bitcoin)."""
    texte, n = temps["jours"]
    assert n == 5 and "mercredi" in texte.lower() and "mercredi" not in temps["autre"][1].lower()


def test_tous_les_marches_d_un_coup_d_oeil(temps):
    assert temps["bande"] == ["GC=F", "BTC-USD"] and temps["autre"][0].startswith("Le Bitcoin") and "20 h" in temps["autre"][0] and temps["autre"][2] == "BTC-USD"


def test_un_marche_sans_assez_d_histoire_le_dit(temps):
    assert temps["sans_donnees"] == [True, False, "GC=F"] and temps["sans_saisons"] == [True, False]


def test_une_fenetre_minuscule_ne_redessine_rien(temps):
    """Catch : pendant qu'elle change de taille, la page peut mesurer 4 px de large : le dessin des saisons avait alors une largeur négative."""
    assert temps["minuscule"] == [True, True]


def test_une_case_par_annee_dans_les_saisons(temps):
    mois, cases, bien_places = temps["mois"]
    assert mois == 12 and cases == sum(x != 0 for x in SAISON_OR) and bien_places is True and temps["titre_du_mois"] == [True, True]


def test_le_mois_touche_est_raconte_annee_par_annee(temps):
    """Promis : « les mois où il baisse le plus souvent, sur 10 ans de vrais prix. »"""
    titre, annees = temps["janvier"]
    assert "janvier" in titre.lower() and "8" in titre and "10" in titre
    assert len(annees) == 10 and annees[0].startswith("2026") and "0,6" in annees[0] and annees[-1].startswith("2017") and "3,1" in annees[-1]
    assert len(temps["classement"]) == 1 and "8" in temps["classement"][0] and temps["honnete"] is True


def test_une_analyse_identique_ne_redessine_pas_le_cadran(temps):
    assert temps["identique_h"] == 0


# ---------------------------------------------------------------- les alertes, même appli fermée

ABO = {"e": "https://exemple.org/appareil", "p": "cle-publique", "a": "secret-partage", "d": "cle-privee"}
CODE = push.PREFIXE + base64.urlsafe_b64encode(json.dumps(ABO).encode()).decode().rstrip("=")
EMPREINTE = push.empreinte(ABO["e"])
TRADE = {"id": "EURUSD=X|1h|1.17", "ticker": "EURUSD=X", "nom": "EUR/USD", "tf": "1h", "sens": 1, "entree": 1.17, "stop": 1.0, "tp": 9.9, "date": "2026-12-01T10:00:00.000Z"}


@pytest.fixture(scope="module")
def dossier_push(dossier, tmp_path_factory):
    """Le même site, et un appareil déjà enregistré chez le robot."""
    ici = tmp_path_factory.mktemp("push") / "site"
    shutil.copytree(dossier, ici)
    f = ici / "signaux.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["push"] = {"appareils": [EMPREINTE], "expires": [], "envois": {}, "alertes": {}}
    f.write_text(json.dumps(d), encoding="utf-8")
    return ici


VISITE_ALERTES = OUVRIR + r"""
const [INFO, TRADE, EMP] = ENTREE;
visiter(async ({p, c, R, f, att, url, pret, relais}) => {
  let etat = {}, panne = false; await relais(() => !panne);
  Object.defineProperty(R, 'envois', {get: () => R.depots.filter(x => x[0] === 'ntfy.hostux.net'), enumerable: true});   // vus d'un seul relais : un envoi, une ligne
  await c.route('**/signaux.json*', async r => { const x = await r.fetch(), d = await x.json(); d.push.alertes = etat; await r.fulfill({response: x, json: d}); });
  await p.addInitScript(() => { if (window.PushManager) PushManager.prototype.getSubscription = async () => ({endpoint: 'x'}); });
  const or = () => p.evaluate(() => prixActuel('GC=F', '15m'));
  await p.goto(url); await pret();
  await p.click('#onglets [data-onglet="outils"]'); await att(700);
  R.tuile_avant = await p.evaluate(() => texte('.alertes-t strong'));
  await p.click('.alertes-t'); await att(1800);
  await f('robot', () => [PUSH.etat, texte('#alRobot')]);
  R.premier = R.envois.length;   // le trade noté est déjà confié au robot
  // la ligne se tire au doigt, au clavier, par les raccourcis et au chiffre près
  const lire = () => p.evaluate(() => [+document.querySelector('.al-l').getAttribute('aria-valuenow'), document.querySelector('#alNombre').value, texte('#alDit')]);
  R.depart = [await or(), ...await lire()];
  const m = await p.locator('.al-l').boundingBox(), z = await p.locator('#alZone').boundingBox();
  await p.mouse.move(m.x + m.width / 2, m.y + m.height / 2); await p.mouse.down(); await p.mouse.move(m.x + m.width / 2, z.y + z.height * .85, {steps: 6}); await p.mouse.up(); R.tire = await lire();
  await p.focus('.al-l'); await p.keyboard.press('ArrowUp'); R.clavier = await lire();
  await p.click('[data-alerte-pct="1"]'); await att(80); R.pct = await lire();
  await f('identique', () => { rendre(); return changements(document.querySelector('#oAlertes'), () => rendre()); });
  await p.fill('#alNombre', String(((await or()) * 1.02).toFixed(1)).replace('.', ',')); await p.press('#alNombre', 'Enter'); await att(200);
  await f('creee', () => [alertesPrix().map(x => [x.ticker, x.sens, x.prix]), texte('#alAttente'), document.activeElement.id === 'alNombre']);
  await att(2000); R.apres_creation = R.envois.length; R.id = await p.evaluate(() => alertesPrix()[0].id);
  await f('en_route', () => texte('#alRobot'));
  // le robot dit qu'il l'a : elle est surveillée ; puis qu'elle a sonné
  const q = await p.evaluate(() => store.get('envoiAlertes', {}).q);
  etat = {[EMP]: {q, faites: []}}; await p.evaluate(() => charger()); await att(2500); await f('surveillee', () => texte('#alRobot')); R.sans_renvoi = R.envois.length;
  etat = {[EMP]: {q, faites: [R.id]}}; await p.evaluate(() => charger()); await att(700);
  await f('sonnee', () => [alertesPrix().length, texte('#alSonnees'), texte('#alAttente')]);
  // réseau du relais coupé : rien n'est perdu, la liste repart à l'analyse suivante
  await att(2000); panne = true; let n = R.envois.length;
  await f('sans_reseau', async () => { creerAlerte('BTC-USD', prixActuel('BTC-USD', '15m') * .9); await att(2200); return [alertesPrix().length, texte('#alRobot')]; });
  panne = false; await p.evaluate(() => charger()); await att(2300); R.repris = R.envois.length - n;
  await f('retiree', async () => { document.querySelector('#alAttente [data-suppr-alerte]').click(); await att(2200); return [alertesPrix().length, store.get('alertesPrix', null)]; });
  await f('essai', async () => { document.querySelector('#alEssai').click(); await att(600); return store.get('essaiAlerte', 0); });
  await f('sans_trades', async () => { document.querySelector('#alTrades').click(); await att(2300); return store.get('suiviTrades', true); });
  // la fiche d'un marché crée la même alerte
  await f('fiche', async () => { ouvrirMarche('EURUSD=X'); await att(600); document.querySelector('#alPrix').value = 2; document.querySelector('#alCreer').click(); await att(200); const a = [alertesPrix().length, /même appli fermée/.test(document.querySelector('#feuilleCorps').innerText)]; fermerFeuille(); await att(400); return a; });
  await f('tuile_apres', () => { history.back(); return att(500).then(() => texte('.alertes-t strong')); });
}, {pushInfo: INFO, positions: [TRADE]});
"""


def recu(visite, k=-1):
    """Ce que le robot lirait dans le k-ième message déposé."""
    return lire(visite["envois"][k])


def lire(depot):
    """Un dépôt, sur un relais ou l'autre, tel que le robot le comprend."""
    hote, methode, url, corps, genre = depot
    if methode == "MQTT":
        bonjour, message = (decoder(base64.b64decode(x))[0] for x in corps.split())
        assert bonjour["quoi"] == "bonjour" and bonjour["neuf"] and message["garde"] and message["expire"] == 86400 and message["sujet"] == alertes.sujet(ABO)
        corps = message["texte"]
    else:
        assert (methode, url, genre.split(";")[0]) == ("POST", f"https://{hote}/{alertes.sujet(ABO)}", "text/plain")
    assert re.fullmatch(r"SIA1\.[\w-]{60,}", corps) and len(corps) < 4000        # rien de lisible : ni accolade, ni signe égal, ni nom
    return alertes.dechiffrer(ABO, corps)


@pytest.fixture(scope="module")
def avertir(dossier_push):
    entree = [{"code": CODE, "empreinte": EMPREINTE, "date": "2026-12-20T10:00:00.000Z"}, TRADE, EMPREINTE]
    return naviguer("const ENTREE = " + json.dumps(entree) + ";\n" + VISITE_ALERTES, dossier_push)


def test_les_trades_notes_sont_confies_au_robot_sans_rien_faire(avertir):
    """Promis : « Pareil quand un de tes trades touche son stop ou son objectif. »"""
    assert [e for e in avertir["erreurs"] if "ntfy." not in e and "wss://" not in e] == [] and avertir["premier"] == 1   # la coupure des relais, voulue plus bas, laisse une ligne dans la console
    m = recu(avertir, 0)
    assert m["a"] == [] and m["p"] == [["EURUSD=X|1h|1.17|1", "EURUSD=X", 1, 1.0, 9.9, 1796119200]]


def test_la_ligne_de_prix_se_regle_de_quatre_facons(avertir):
    """Au doigt, au clavier, par les raccourcis, au chiffre près. L'écran, le champ et la phrase disent la même chose."""
    prix, depart, _, phrase = avertir["depart"]
    assert depart > prix and "au-dessus" in phrase
    assert avertir["tire"][0] < prix and "en dessous" in avertir["tire"][2]
    assert avertir["clavier"][0] > avertir["tire"][0]
    assert avertir["pct"][0] == pytest.approx(prix * 1.01, rel=.002) and "au-dessus" in avertir["pct"][2]
    for valeur, champ, _ in (avertir["tire"], avertir["clavier"], avertir["pct"]):
        assert float(champ.replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")) == pytest.approx(valeur)


def test_une_alerte_creee_part_chiffree_vers_le_robot(avertir):
    """Promis : « Tu choisis un prix, ton iPhone sonne quand il est touché, même appli fermée. »"""
    (ticker, sens, prix), = avertir["creee"][0]
    assert (ticker, sens) == ("GC=F", "dessus") and "Or" in avertir["creee"][1] and avertir["creee"][2] is False
    assert avertir["apres_creation"] == 2 and avertir["id"] not in avertir["envois"][1][3]
    m = recu(avertir, 1)
    assert m["a"][0][:4] == [avertir["id"], "GC=F", 1, prix] and len(m["p"]) == 1 and m["q"] > recu(avertir, 0)["q"]
    assert "en route" in avertir["en_route"].lower()


def test_la_liste_part_sur_tous_les_relais_a_la_fois(avertir):
    """Catch : ntfy.sh, seul relais prévu, refuse les serveurs du robot : aucune alerte « appli fermée » n'aurait sonné."""
    premiers = avertir["depots"][:3]
    assert sorted(x[0] for x in premiers) == ["broker.hivemq.com", "ntfy.adminforge.de", "ntfy.hostux.net"]
    assert all(lire(x) == recu(avertir, 0) for x in premiers)


def test_la_page_dit_quand_le_robot_surveille_et_ce_qui_a_sonne(avertir):
    assert "surveille" in avertir["surveillee"].lower() and avertir["sans_renvoi"] == avertir["apres_creation"]
    assert avertir["sonnee"][0] == 0 and "Or" in avertir["sonnee"][1] and "Or" not in avertir["sonnee"][2]


def test_une_coupure_ne_perd_pas_l_alerte(avertir):
    assert avertir["sans_reseau"][0] == 1 and avertir["repris"] >= 1
    assert avertir["retiree"][0] == 0


def test_l_essai_et_le_suivi_des_trades_arrivent_au_robot(avertir):
    messages = [recu(avertir, k) for k in range(len(avertir["envois"]))]
    assert avertir["essai"] and any(m.get("t") == avertir["essai"] for m in messages)
    assert avertir["sans_trades"] is False and messages[-1]["p"] == []
    assert [m["q"] for m in messages] == sorted({m["q"] for m in messages})


def test_la_fiche_d_un_marche_cree_la_meme_alerte(avertir):
    assert avertir["fiche"] == [1, True] and avertir["tuile_avant"] != avertir["tuile_apres"] and "1 alerte" in avertir["tuile_apres"]


def test_une_analyse_identique_ne_retouche_pas_les_alertes(avertir):
    assert avertir["identique"] == 0


VISITE_RELAIS = OUVRIR + r"""
visiter(async ({p, c, R, f, att, url, pret, relais}) => {
  let marchent = []; await relais(h => marchent.includes(h));
  await p.addInitScript(() => { if (window.PushManager) PushManager.prototype.getSubscription = async () => ({endpoint: 'x'}); });
  await p.goto(url); await pret(); let k = 1;
  const creer = () => p.evaluate(async k => { creerAlerte('GC=F', prixActuel('GC=F', '15m') * (1 + k / 100)); clearTimeout(ROBOT.m); ROBOT.m = 0; const t = performance.now(); await confier(); return [etatRobot(), Math.round(performance.now() - t)]; }, k++);
  R.aucun = await creer(); R.seuls = {};
  for (const h of await p.evaluate(() => RELAIS.map(u => new URL(u).hostname))) { marchent = [h]; const n = R.depots.length; R.seuls[h] = [...await creer(), R.depots.length - n, R.depots[R.depots.length - 1]]; }
  // le robot ne confirme rien : au bout de dix minutes, l'appli le dit et continue d'essayer ; dès qu'il répond, tout rentre dans l'ordre
  const etat = (dep, recu) => p.evaluate(async ([dep, recu]) => { const e = store.get('envoiAlertes', {}); store.set('envoiAlertes', {...e, depuis: Date.now() - dep, quand: Date.now() - dep}); DATA.push.alertes = recu == null ? {} : {[store.get('pushInfo').empreinte]: {q: e.q + recu, faites: []}}; await att(1200); return [etatRobot(), document.querySelector('#alRobot').textContent]; }, [dep, recu]);   // l'écran suit tout seul
  await p.evaluate(() => ouvrirOutil('alertes')); await att(700); R.confirme = {neuf: await etat(120000), muet: await etat(660000), ancien: await etat(660000, -5)};
  R.renvoi = await p.evaluate(async () => { const a = store.get('envoiAlertes'); await confier(); const b = store.get('envoiAlertes'); return [b.q > a.q, b.depuis === a.depuis, etatRobot()]; }); R.confirme.arrive = await etat(660000, 0);
  R.ajout = await p.evaluate(async () => { creerAlerte('GC=F', 2); const avant = etatRobot(); clearTimeout(ROBOT.m); ROBOT.m = 0; await confier(); return [avant, etatRobot()]; });
  // l'alerte est créée, et l'appli fermée dans la seconde
  marchent = ['ntfy.hostux.net']; const n = R.depots.length;
  await p.evaluate(() => { creerAlerte('GC=F', 1); Object.defineProperty(document, 'hidden', {get: () => true, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); }); await att(600); R.fermee = R.depots.slice(n);
  await att(1500); R.fermee_total = R.depots.length - n;
}, {pushInfo: ENTREE});
"""


@pytest.fixture(scope="module")
def relayer(dossier_push):
    entree = {"code": CODE, "empreinte": EMPREINTE, "date": "2026-12-20T10:00:00.000Z"}
    return naviguer("const ENTREE = " + json.dumps(entree) + ";\n" + VISITE_RELAIS, dossier_push)


def test_un_seul_relais_qui_marche_suffit(relayer):
    assert relayer["aucun"][0] == "rate" and len(relayer["seuls"]) == 3
    for n, (hote, (etat, _, depots, dernier)) in enumerate(relayer["seuls"].items()):
        assert (etat, depots, dernier[0]) == ("attente", 1, hote) and len(lire(dernier)["a"]) == n + 2, hote


def test_l_appli_le_dit_si_le_robot_n_a_rien_confirme(relayer):
    """Catch : un relais qui accepte le message sans le garder (vu le 22/12/2026) : « en route, tu peux fermer l'appli » pour toujours, et rien ne sonne."""
    c = relayer["confirme"]
    assert [c[k][0] for k in ("neuf", "muet", "ancien", "arrive")] == ["attente", "lent", "lent", "ok"]
    assert "En route" in c["neuf"][1] and "ouverte" in c["muet"][1] and "renvoie" in c["muet"][1] and "surveille" in c["arrive"][1]
    assert relayer["renvoi"] == [True, True, "lent"]                          # renvoyée, sans remettre le compteur à zéro
    assert relayer["ajout"] == ["attente", "attente"]                         # la précédente était confirmée : la nouvelle a droit à ses dix minutes


def test_une_alerte_part_meme_si_on_ferme_l_appli_aussitot(relayer):
    """Catch : l'envoi attendait 1,5 s. Appli fermée avant : l'alerte ne partait qu'à la prochaine ouverture."""
    assert len(relayer["fermee"]) == 1 and lire(relayer["fermee"][0])["a"][-1][3] == 1 and relayer["fermee_total"] == 1


VISITE_SANS_PUSH = OUVRIR + r"""
visiter(async ({p, c, R, f, att, url, pret, relais}) => {
  R.envois = 0; await relais(() => { R.envois++; return false; });
  await p.goto(url); await pret();
  await p.evaluate(() => ouvrirOutil('alertes')); await att(900);
  await f('dit', () => [texte('#alRobot'), vu('#oAlertes [data-push]')]);
  await f('creee', async () => { creerAlerte('GC=F', prixActuel('GC=F', '15m') * 1.05); await att(2000); return alertesPrix().length; });
  await f('locale', async () => { const x = alertesPrix(); x[0].prix = prixActuel('GC=F', '15m') * .99; store.set('alertesPrix', x); verifierAlertes(); await att(100); return [alertesPrix().length, texte('#toasts'), store.get('alertesSonnees', []).map(y => y.par)]; });
  // le stop remonté au prix d'entrée ne compte que depuis ce moment-là
  await f('stop_remonte', async () => { const t = 'BTC-USD', cur = prixActuel(t, '15m'); await graphes(t); const g = grapheDe({ticker: t}, '15m'), n = g.t.length, d = new Date(g.t[n - 60] * 60000).toISOString(), bas = Math.min(...g.l.slice(-60));
    const p = {id: 'x', ticker: t, nom: 'Bitcoin', tf: '15m', sens: 1, entree: bas * 1.0005, stop: bas * .9, tp: cur * 3, date: d, be: true}; store.set('positions', [p]); if (cur <= p.entree) return 'prix trop bas';
    const avant = etatPosition(p).fini || ''; remonterStop(0); const q = mesPositions()[0]; return [avant, q.stop === p.entree, etatPosition(q).fini || '', !!q.stopDate]; });
});
"""


@pytest.fixture(scope="module")
def sans_push(dossier):
    return naviguer(VISITE_SANS_PUSH, dossier)


def test_sans_notifications_l_appli_le_dit_et_n_envoie_rien(sans_push):
    """Honnête : tant que les notifications ne sont pas activées sur cet appareil, l'alerte ne sonne qu'appli ouverte."""
    assert "ouverte" in sans_push["dit"][0] and sans_push["dit"][1] is True and sans_push["envois"] == 0 and sans_push["creee"] == 1
    assert sans_push["locale"][0] == 0 and "Or" in sans_push["locale"][1] and sans_push["locale"][2] == ["appli"]


def test_un_stop_remonte_n_est_pas_touche_par_les_prix_d_avant(sans_push):
    """Catch : après « remonter le stop au prix d'entrée », les bougies d'avant suffisaient à dire « ton stop a été touché »."""
    if sans_push["stop_remonte"] != "prix trop bas":
        assert sans_push["stop_remonte"] == ["", True, "", True]


# ---------------------------------------------------------------- demande-moi

VISITE_DEMANDE = OUVRIR + r"""
visiter(async ({p, c, R, f, att, url, pret}) => {
  await p.goto(url); await pret(); await p.evaluate(() => ouvrirOutil('demande')); await att(700);
  await p.evaluate(l => { window.ENTREE = l; window.suites = q => {   // ce qui cloche dans les idées proposées sous une réponse
    demander(q); const l = [], tk = DATA.actifs.map(a => a.ticker), c = DM.c, cle = x => [x.i, x.t, x.mot, x.demain, x.jour, x.sens].join('|'), ordre = ordresValides(), trades = mesTrades().length;
    for (const b of document.querySelectorAll('#dmR .dm-s [data-demande]')) { const s = b.dataset.demande, d = suiteDe(s, tk, c);
      if (d.i === 'perdu') l.push([q, s, 'pas comprise']); if (cle(d) === cle(c)) l.push([q, s, 'la même question']);
      if (d.i === 'pas_ordre' && ordre.some(v => !d.t || v.ticker === d.t)) l.push([q, s, 'il y a un ordre']); if (/mes_trades|sortir/.test(d.i) && !trades && !sortiesAFaire().length) l.push([q, s, 'aucun trade']); }
    return l; }; }, /*ENTREE*/);
  const dire = async q => { await p.fill('#dmQ', q); await p.press('#dmQ', 'Enter'); await att(200); }, rep = () => p.evaluate(() => [texte('#dmR h3'), texte('#dmR')]);
  await f('accueil', () => [vu('#dmQ'), [...document.querySelectorAll('#oDemande [data-demande]')].filter(e => e.getClientRects().length).length, !!document.querySelector('#dmR h3')]);
  await p.locator('#oDemande [data-demande]').first().tap(); await att(300);
  await f('toucher', () => [texte('#dmDit').length > 5, texte('#dmR h3').length > 3]);
  await dire("Pourquoi j'ai pas d'ordre ?"); R.pas_ordre = await rep();
  await dire("l'or est ouvert ?"); R.or_ouvert = [...await rep(), await p.evaluate(() => marche('GC=F').intraday.ouvert)];
  await dire('et le bitcoin ?'); R.suite = await rep();
  await dire('il est à combien ?'); R.suite2 = [...await rep(), await p.evaluate(() => net(prix(prixActuel('BTC-USD'))).replace(/\s+/g, ' '))];
  await f('clavier', () => [document.activeElement.id, document.querySelector('#dmQ').value, texte('#dmDit')]);
  await f('en_direct', async () => { const a = texte('#dmR h3'); marche('BTC-USD').echelles['15m'].prix *= 1.01; DATA.genere_le = new Date(Date.parse(DATA.genere_le) + 1000).toISOString(); rendre(); const b = texte('#dmR h3'); marche('BTC-USD').echelles['15m'].prix /= 1.01; rendre(); return [a !== b, texte('#dmR h3') === a]; });
  await f('identique', () => { rendre(); return changements(document.querySelector('#oDemande'), () => rendre()); });
  await dire('je mets combien ?'); R.mise = [...await rep(), await p.evaluate(() => ordresValides().length)];
  await f('mises', () => [true, false].map(fetes => { const g = DATA.feries; DATA.feries = {...g, fetes, fin_fetes: '2027-01-02'}; demander('je mets combien ?'); const t = texte('#dmR'); demander('si je mets 500 euros je gagne combien'); const u = texte('#dmR'), v = ordresValides()[0], x = v && plan(v, 500); DATA.feries = g; return [t, u, x ? [euros(x.perte), euros(x.gain)] : []]; }));
  await dire('où en est mon trade ?'); R.trade = [...await rep(), await p.evaluate(() => [nomCourt(EN_COURS[0]), prix(EN_COURS[0].stop).replace(/\s+/g, ' ')])];
  await dire("j'ai gagné combien ?"); R.resultats = [...await rep(), await p.evaluate(() => { const l = ordresFinis(); return [l.length, l.filter(j => (j.r || 0) > 0).length]; })];
  await dire('je peux acheter du bitcoin ?'); R.puis_je = [...await rep(), await p.evaluate(() => { const v = ECHELLES.map(([k]) => vueActif(marche('BTC-USD'), k)).find(v => v.ok && v.decision === 'ACHAT'); return !!v; })];
  // les alertes en une phrase
  await f('prix_haut', () => { store.set('alertesPrix', []); return String(+(prixActuel('BTC-USD') * 1.02).toPrecision(5)); });
  await dire(`préviens-moi si le bitcoin passe ${R.prix_haut}`); R.alerte = [...await rep(), await p.evaluate(() => { rendre(); rendre(); return alertesPrix().map(x => [x.ticker, String(x.prix), x.sens]); })];
  await f('annuler', async () => { document.querySelector('#dmR [data-suppr-alerte]').click(); await att(100); return [alertesPrix().length, /undefined|NaN/.test(texte('#dmR'))]; });
  await dire(`préviens-moi si le bitcoin baisse de 3 %`); R.pourcent = await p.evaluate(() => { const l = alertesPrix(), x = l[0]; store.set('alertesPrix', []); return [l.length, x && x.sens, x && Math.abs(x.prix / prixActuel('BTC-USD') - .97) < .002]; });
  await dire(`préviens-moi si le bitcoin passe ${+R.prix_haut * 4}`); R.loin = [...await rep(), await p.evaluate(async () => { const a = alertesPrix().length, b = document.querySelector('#dmR [data-demande-alerte]'); b && b.click(); await att(100); const n = alertesPrix().length; store.set('alertesPrix', []); return [a, n]; })];
  await dire(`préviens-moi à ${R.prix_haut}`); R.lequel = [...await rep(), await p.evaluate(async () => { const l = [...document.querySelectorAll('#dmR [data-demande-alerte]')].map(b => b.dataset.demandeAlerte.split('|')[0]), b = document.querySelector('#dmR [data-demande-alerte^="BTC-USD"]'); b && b.click(); await att(100); const n = alertesPrix().length; store.set('alertesPrix', []); return [l, n]; })];
  await dire('préviens-moi pour le bitcoin'); R.sans_prix = [...await rep(), await p.evaluate(async () => { document.querySelector('#dmR [data-ouvre="alertes"]').click(); await att(700); const a = [OUTIL, marcheOutil()]; history.back(); await att(500); ouvrirOutil('demande'); await att(500); return a; })];
  // rien de cassé, rien d'inventé
  await dire('<img src=x onerror=window.mauvais=1> prix du bitcoin'); await f('sur', () => [!!window.mauvais, !!document.querySelector('#oDemande img')]);
  await dire('quelle est la capitale du Pérou'); R.perdu = [...await rep(), await p.evaluate(() => document.querySelectorAll('#dmR [data-demande]').length)];
  // ce que tu précises compte : une somme, un jour, un sens, un mois
  await dire('si je mets 500 euros je gagne combien'); R.cinq_cents = await rep();
  await dire('quel levier mettre'); R.levier = await rep();
  await dire("l'or c'est ouvert le dimanche ?"); R.dimanche_or = await rep(); await dire('et le bitcoin ?'); R.dimanche_btc = await rep();
  await dire("c'est ouvert demain ?"); R.demain = await rep();
  await dire(`préviens-moi si le bitcoin descend sous ${+(+R.prix_haut * 1.1).toPrecision(5)}`); R.deja = [...await rep(), await p.evaluate(() => alertesPrix().length)];
  await dire("quel mois l'or baisse le plus ?"); R.pire_mois = [...await rep(), await p.evaluate(() => { const l = saisonDe(OUTILS.d.saisons['GC=F']).map((m, i) => ({i, q: m.bas / m.n, moy: m.moy})).sort((x, y) => y.q - x.q || x.moy - y.moy); return MOIS_FR[l[0].i]; })];
  await dire('mode sombre'); await f('sombre', async () => { document.querySelector('#dmR [data-dm="theme:dark"]').click(); await att(100); const t = document.documentElement.dataset.theme; store.set('theme', 'auto'); appliquerTheme(); return t; });
  // les réponses disent la même chose que la page Maintenant
  await f('moments', async () => { const r = {}, a = marche('GC=F'), g = [JSON.stringify(DATA), JSON.stringify(JOURNAL)], v = {proba_esperance_pos: .98, nb_trades: 60, taux_reussite: .55, profit_factor: 2, annees_testees: 2, valide: true, motifs: []};
    const poserQ = q => { demander(q); return [texte('#dmR h3'), texte('#dmR'), !!document.querySelector('#dmR [data-guide="GC=F"]'), !!document.querySelector('#dmR [data-fermer-pas]')]; };
    for (const x of DATA.actifs) { for (const e of Object.values(x.echelles)) Object.assign(e, {valide: false, presque: false, en_attente: false, trop_tard: false}); VUES.delete(x); } JOURNAL = JOURNAL.filter(j => j.resultat !== 'en_cours'); RADAR.cle = ''; rendre();
    r.pas_ordre = poserQ("pourquoi j'ai pas d'ordre ?"); { const x = plusProches(pourRadar(''))[0]; r.proche = [nomCourt(x.a), DATA.actifs.length, nbChoses(x.manque)]; } r.calme = poserQ('je fais quoi ?'); r.suites_calme = ENTREE.flatMap(suites); r.rien = poserQ('où en est mon trade ?'); r.sortir_rien = poserQ('je sors ou pas ?');
    Object.assign(a.echelles['4h'], {decision: 'VENTE', valide: true, tendance: -1, mm200: a.echelles['4h'].prix * 1.02, stop: a.echelles['4h'].prix * 1.01, tp1: a.echelles['4h'].prix * .99, tp2: a.echelles['4h'].prix * .98, risque: .01, alertes: [], validation: v}); a.intraday.ouvert = true; VUES.delete(a); RADAR.cle = ''; rendre();
    BLOCS.maintenant(); r.accueil = [texte('#hero h1')]; r.raisons = pourquoi(vueActif(a, '4h')).join(' '); { const e = a.echelles['4h'], ligne = () => verifications('GC=F', '4h').map(x => [x.e, x.t, x.d])[1]; r.confirme = ligne(); Object.assign(e, {tendance: 1, mm200: e.prix * .98}); VUES.delete(a); r.retourne = ligne(); Object.assign(e, {tendance: -1, mm200: e.prix * 1.02}); VUES.delete(a); } for (const q of ['je fais quoi ?', "pourquoi j'ai pas d'ordre ?", "je peux vendre de l'or ?", "je peux acheter de l'or ?", "quelle quantité pour l'or ?"]) r[q] = poserQ(q);
    store.set('positions', [{id: 'x', ticker: 'BTC-USD', nom: 'Bitcoin', tf: '1h', sens: 1, entree: prixActuel('BTC-USD') * .99, stop: prixActuel('BTC-USD') * .98, tp: prixActuel('BTC-USD') * 1.03, qte: .001, date: DATA.genere_le}]); rendre(); r.note = poserQ('où en est mon trade ?'); store.set('positions', []);
    JOURNAL.push({...JOURNAL[JOURNAL.length - 1], ticker: 'GC=F', nom: 'Or (Gold)', tf: '1h', vers: 'ACHAT', resultat: 'sorti', r: .4, fin: DATA.genere_le, sortie_prix: a.prix, motif: 'le signal s’est arrêté'}); rendre(); r.sortie = [poserQ('je fais quoi ?'), poserQ('je sors ou pas ?')];
    DATA = JSON.parse(g[0]); JOURNAL = JSON.parse(g[1]); RADAR.cle = ''; rendre(); return r; });
  await p.fill('#dmQ', ''); await p.type('#dmQ', '15'); await f('chiffres', () => [ONGLET, OUTIL]);
  await f('souvenir', () => { const l = store.get('demandes', []); return [l.length <= 8, new Set(l).size === l.length, document.querySelectorAll('#dmHier [data-demande]').length > 2]; });
  await f('suites', () => { const l = ENTREE.flatMap(suites); store.set('alertesPrix', []); return l; });
  await f('toutes', () => { const l = []; for (const q of ENTREE) { store.set('alertesPrix', []); demander(q); const h = texte('#dmR h3'), t = texte('#dmR'); if (!h || h.length > 95 || t.length < h.length + 25 || /undefined|NaN|null|\[object|Infinity/.test(t)) l.push([q, h, t.slice(0, 200)]);
    for (const b of document.querySelectorAll('#dmR .dm-b > *')) { const dit = b.querySelector('em').textContent, m = /(\d+)(?: fois)? sur (\d+)/.exec(dit), pc = DM.c.i === 'liens' && /^(\d+)/.exec(dit), vrai = m ? m[1] / m[2] : pc ? pc[1] / 100 : null, w = parseFloat(b.querySelector('i').style.getPropertyValue('--w')); if (vrai != null && Math.abs(w - vrai) > .02) l.push([q, 'barre', dit, w]); }
    const z = [...document.querySelectorAll('#dmR .actions .btn')].map(b => b.getBoundingClientRect()), lignes = {}; z.forEach(b => (lignes[Math.round(b.top)] = lignes[Math.round(b.top)] || []).push(b)); const bords = Object.values(lignes).map(x => Math.round(Math.max(...x.map(b => b.right)))); if (new Set(bords).size > 1) l.push([q, 'boutons mal rangés', bords]); } return l; });
  await f('dates', () => ['2027-01-01', '2026-12-31', '2026-12-21'].map(jourFr));
  await f('noms_feries', () => ["Noël", "Jour de l'an", "veille de Noël (séances écourtées)", "Saint-Sylvestre (séances écourtées)", "lendemain de Noël (Londres et Francfort fermés)", "1er mai (Bourses européennes fermées)", "Martin Luther King Day (Bourse de New York fermée)"].map(leFerie));
  await f('demain_ferie', () => { const g = DATA.feries, date = jourParis(Date.now() + 86400000), r = [["Jour de l'an", true], ["Martin Luther King Day (Bourse de New York fermée)", false]].map(([nom, ferme]) => { DATA.feries = {...g, prochains: [{date, nom, ferme}]}; demander("c'est ouvert demain ?"); const x = [texte('#dmR h3'), texte('#dmR .dm-txt')]; demander('les jours fériés ?'); return [...x, texte('#dmR .dm-l')]; });
    DATA.feries = g; return {weekend: new Date(date + 'T12:00:00Z').getUTCDay() % 6 === 0, r}; });
  await f('sans_reseau', () => { const d = OUTILS.d; OUTILS.d = null; OUTILS.rate = true; OUTILS.essai = Date.now(); demander("quel mois l'or baisse le plus ?"); const t = texte('#dmR'); OUTILS.d = d; OUTILS.rate = false; return t; });
});
"""


@pytest.fixture(scope="module")
def demande(dossier_or):
    from test_outils_page import QUESTIONS
    return naviguer(VISITE_DEMANDE.replace("/*ENTREE*/", json.dumps([q for q, *_ in QUESTIONS])), dossier_or)


def test_on_peut_demander_en_touchant_ou_en_ecrivant(demande):
    assert demande["erreurs"] == [] and demande["accueil"][0] is True and demande["accueil"][1] >= 5 and demande["toucher"] == [True, True]


def test_pourquoi_j_ai_pas_d_ordre(demande):
    """Promis : « Tu poses ta question avec tes mots (« pourquoi j'ai pas d'ordre ? ») et l'appli répond avec les vrais chiffres du moment. »"""
    m = demande["moments"]
    (titre, tout, *_), (proche, n, manque) = m["pas_ordre"], m["proche"]
    assert proche in tout and f"sur {n} marchés" in tout and manque in tout and titre and "Ordre validé" not in tout
    assert "Ordre validé" in demande["pas_ordre"][1]   # et s'il y en a un, il est donné


def test_un_ordre_dit_ou_va_la_tendance_longue(demande):
    """« Pourquoi ce conseil » : la règle ajoutée le 24/12/2026 se lit sur chaque ordre."""
    assert "en dessous de sa moyenne des 200 dernières bougies</b> : la tendance longue est à la baisse." in demande["moments"]["raisons"]


def test_puis_je_entrer_dit_la_confirmation(demande):
    """Demandé le 24/12 : « des confirmations dans le sens du trade ». Catch : la tendance s'est retournée depuis l'ordre, et la liste dit encore « Feu vert » sans un mot."""
    m = demande["moments"]
    assert m["confirme"] == ["ok", "La confirmation est là", "Le prix est en dessous de sa moyenne des 200 dernières bougies : la tendance longue va dans le sens de l'ordre."]
    assert m["retourne"] == ["bof", "La confirmation n'est plus là", "Depuis l'ordre, le prix est passé au-dessus de sa moyenne des 200 dernières bougies : la tendance longue ne va plus dans le sens de l'ordre."]


def test_l_or_est_ouvert(demande):
    titre, _, ouvert = demande["or_ouvert"]
    assert titre.startswith("Oui" if ouvert else "Non") and demande["suite"][0].startswith("Oui") and "Bitcoin" in demande["suite"][1]


def test_une_reponse_suit_le_prix_sans_redemander(demande):
    titre, tout, prix = demande["suite2"]
    assert prix in tout and demande["en_direct"] == [True, True] and demande["identique"] == 0


def test_la_question_part_et_le_clavier_se_ferme(demande):
    assert demande["clavier"][0] != "dmQ" and demande["clavier"][1] == "" and "combien" in demande["clavier"][2]


def test_l_argent_et_les_trades_viennent_des_vrais_chiffres(demande):
    assert demande["mise"][0] == "C'est toi qui choisis ta mise" and "€" not in demande["mise"][1]   # pas de somme inventée
    nom, stop = demande["trade"][2]
    assert nom in demande["trade"][1] and stop in demande["trade"][1]
    finis, gagnes = demande["resultats"][2]
    assert str(finis) in demande["resultats"][1] and str(gagnes) in demande["resultats"][1]


def test_puis_je_dit_non_sans_ordre(demande):
    titre, _, valide = demande["puis_je"]
    assert titre.startswith("Oui" if valide else "Non")


def test_une_phrase_cree_l_alerte(demande):
    """« Préviens-moi si le bitcoin passe … » : créée une seule fois, même quand la page se redessine, et effaçable d'un geste."""
    assert demande["alerte"][2] == [["BTC-USD", demande["prix_haut"], "dessus"]] and "Bitcoin" in demande["alerte"][1] and demande["annuler"] == [0, False]
    assert demande["pourcent"] == [1, "dessous", True]


def test_une_alerte_etrange_se_confirme(demande):
    """Catch : un zéro de trop, et l'alerte ne sonne jamais."""
    assert demande["loin"][2] == [0, 1]


def test_une_alerte_incomplete_se_complete(demande):
    marches, creee = demande["lequel"][2]
    assert "BTC-USD" in marches and "EURUSD=X" not in marches and creee == 1 and demande["sans_prix"][2] == ["alertes", "BTC-USD"]


def test_une_question_ne_peut_rien_casser(demande):
    assert demande["sur"] == [False, False] and demande["chiffres"] == ["outils", "demande"]


def test_quand_elle_ne_sait_pas_elle_le_dit(demande):
    titre, tout, idees = demande["perdu"]
    assert "pas compris" in tout and idees >= 3 and demande["souvenir"] == [True, True, True]


def test_chaque_question_recoit_une_vraie_reponse(demande):
    """Les 110 phrases d'exemple, avec trois marchés seulement : jamais de trou, de « undefined » ni de réponse vide."""
    assert demande["toutes"] == [] and "réseau" in demande["sans_reseau"]
    assert demande["suites"] == [] and demande["moments"]["suites_calme"] == []
    assert demande["dates"] == ["vendredi 1er janvier", "jeudi 31 décembre", "lundi 21 décembre"]


def colle(x):
    """Sans les espaces : à la lecture, Safari oublie celui qui tombe en fin de ligne (à l'écran, le mot est bien à la ligne)."""
    return re.sub(r"\s", "", x)


def test_un_jour_ferie_est_dit_en_bon_francais(demande):
    assert demande["noms_feries"] == ["Noël", "le jour de l'an", "la veille de Noël", "la Saint-Sylvestre", "le lendemain de Noël", "le 1er mai", "le Martin Luther King Day"]
    (an, _, liste), (king, detail, _) = demande["demain_ferie"]["r"]
    assert "Jour de l'an" in liste
    if not demande["demain_ferie"]["weekend"]:   # « demain » dépend du jour où ce test tourne
        assert colle(an) == colle("Non, demain c'est le jour de l'an") and colle(king).startswith(colle("Oui, demain")) and "Bourse de New York fermée" in detail


def test_une_somme_un_jour_un_sens_un_mois_sont_compris(demande):
    assert "500" in demande["cinq_cents"][1] and "levier" in demande["levier"][1].lower()
    for sans, avec, (perte, gain) in demande["mises"]:                                                      # pendant les fêtes comme le reste de l'année : c'est la mise dite qui compte
        assert "C'est toi qui choisis ta mise" in sans and "avec 500 €" in avec.lower().replace("\xa0", " ").replace("\u202f", " ") and colle(perte) in colle(avec) and colle(gain) in colle(avec)
    assert demande["dimanche_or"][0].startswith("Non") and demande["dimanche_btc"][0].startswith("Oui") and "emain" in demande["demain"][0]
    assert demande["deja"][2] == 0 and "déjà" in demande["deja"][1]
    assert demande["pire_mois"][2] in demande["pire_mois"][0]
    assert demande["sombre"] == "dark"


def test_les_reponses_disent_la_meme_chose_que_la_page_maintenant(demande):
    """Catch : « rien à faire » d'un côté et « vends l'or » de l'autre."""
    m = demande["moments"]
    assert not m["calme"][2] and "Rien à faire" in m["calme"][0] and "Aucun trade" in m["rien"][0] and m["sortir_rien"][0]
    assert m["accueil"][0].rstrip(".") == "Vends l'or"
    for q in ("je fais quoi ?", "pourquoi j'ai pas d'ordre ?"):
        assert m[q][0] == "Vends l'or" and m[q][2], (q, m[q])
    assert m["je peux vendre de l'or ?"][0].startswith("Oui") and m["je peux vendre de l'or ?"][2]
    assert m["je peux acheter de l'or ?"][0].startswith("Non") and "vendre" in m["je peux acheter de l'or ?"][1]


def test_tes_trades_notes_passent_avant_ceux_de_l_appli(demande):
    m = demande["moments"]
    assert "Bitcoin" in m["note"][1] and "+" in m["note"][1]
    for h, tout, _, fermer in m["sortie"]:
        assert "or" in h and fermer, h
