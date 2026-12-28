"""Les pages de base, dans la version du 21/12/2026 (demandé le 22/12 : « reviens à la base des bases ») : page blanche et simple, aucun graphique
empilé à l'arrivée, rien d'écrit en énorme, et le choix 15 min / 1 h / 4 h seulement sur « Maintenant », où il trie les ordres. Sauté si Node ou Playwright est absent."""
import json

import pytest

from test_page_navigateur import fabriquer, naviguer, playwright
from trading import calendrier

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")
FERIES = sorted({nom for nom, _ in calendrier.jours_feries(2026).values()})

VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], R = {erreurs: []}, b = await chromium.launch(), g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000;
  const ouvrir = async (largeur, hauteur, intro) => {
    const c = await b.newContext({viewport: {width: largeur, height: hauteur}, isMobile: largeur < 900, hasTouch: largeur < 900, colorScheme: 'light'});
    await c.addInitScript(([g, intro]) => { const Vrai = Date; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(g); } static now(){ return g; } };
      localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); localStorage.setItem('tf2', '"1h"'); if (!intro) sessionStorage.setItem('intro', '1'); }, [g, intro]);
    const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); await p.goto(url); return p; };
  const outils = p => p.evaluate(() => {
    window.att = ms => new Promise(r => setTimeout(r, ms));
    window.vu = s => { const e = typeof s === 'string' ? document.querySelector(s) : s; return !!e && e.checkVisibility() && e.getBoundingClientRect().height > 0; };
    window.propres = z => [...z.querySelectorAll('*')].filter(e => vu(e) && !e.ownerSVGElement && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()));
    window.lignesDe = e => { const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), y = []; let n; while ((n = w.nextNode())) { if (!n.data.trim()) continue; const g = document.createRange(); g.selectNodeContents(n); for (const q of g.getClientRects()) if (q.width > 1 && !y.some(v => Math.abs(v - (q.top + q.height / 2)) < 6)) y.push(q.top + q.height / 2); } return y.length; };
    window.sansOrdre = () => { for (const a of DATA.actifs) { for (const e of Object.values(a.echelles)) Object.assign(e, {valide: false, presque: false, en_attente: false, trop_tard: false, joue: null}); VUES.delete(a); } JOURNAL = JOURNAL.filter(j => j.resultat !== 'en_cours'); };
    window.titres = z => [...document.querySelectorAll(z + ' .titre h2')].filter(vu).map(e => e.textContent.trim()); });
  const p = await ouvrir(390, 844), f = async (nom, code) => { try { R[nom] = await p.evaluate(code); } catch (e) { R[nom] = 'ERREUR ' + e.message.split('\n')[0]; } };
  await p.waitForFunction(() => CHARGE); await outils(p); await p.waitForTimeout(500);
  await f('choix_depart', () => [document.querySelector('#echelles .on').textContent, [...document.querySelectorAll('#echelles button')].map(b => b.textContent)]);
  await f('avec_ordre', async () => { await att(600); return [document.querySelectorAll('[data-panneau="maintenant"] canvas').length, document.querySelector('#hero h1').textContent, vu('#hero canvas')]; });
  await f('petites_lignes', async () => { const r = {}, compter = z => { const l = [...document.querySelectorAll(z + ' .ligne .sous')].filter(e => vu(e.closest('.ligne')) && e.textContent.trim()); return [l.length, l.filter(vu).length]; };
    for (const a of DATA.actifs.slice(0, 2)) { Object.assign(a.echelles['4h'], {decision: 'VENTE', valide: false, presque: true, en_attente: false, trop_tard: false, joue: null}); VUES.delete(a); } rendre(); await att(200);
    r.maintenant = compter('[data-panneau="maintenant"]'); r.duree = [...document.querySelectorAll('#presque .ligne .sous')].map(e => e.innerText.trim().slice(0, 5));
    ouvrirOnglet('marches', {anim: false}); await att(200); r.marches = compter('[data-panneau="marches"]'); ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); await att(200); r.bilan = compter('#perfListe'); ouvrirOnglet('maintenant', {anim: false}); return r; });
  await f('boutons_carte', async () => { await att(200); const z = document.querySelector('#ordres .ordre .actions-ordre'), rangs = {};
    for (const e of z.querySelectorAll('.btn')) { const q = e.getBoundingClientRect(); (rangs[Math.round(q.top)] ||= []).push([Math.round(q.width), lignesDe(e)]); }
    return {rangs: Object.values(rangs), large: z.getBoundingClientRect().width}; });
  await f('ma_mise', () => { store.set('mise', 100); const a = marche('GC=F'), e = a.echelles['1h'], g = e.risque, r = [.005, .01].map(x => { e.risque = x; VUES.delete(a); BLOCS.maintenant(); return [...document.querySelectorAll('#ordres .ordre .grille > *')].map(d => d.querySelector('b').textContent.replace(/\s+/g, ' ')); }); e.risque = g; store.set('mise', 0); VUES.delete(a); BLOCS.maintenant(); return r; });
  await f('note_fetes', () => { const avant = DATA.feries, r = {}, mesurer = (nom, x) => { DATA.feries = {...avant, aujourdhui: null, fetes: false, prochains: [], ...x}; BLOCS.maintenant(); r[nom] = lignesDe(document.querySelector('#notesHero summary')); };
    document.querySelector('#notesHero').style.width = '343px';            // la place sur un iPhone de 375 points de large
    for (const nom of /*FERIES*/[]) mesurer(nom, {aujourdhui: {nom, ferme: true}});
    mesurer('période des fêtes', {fetes: true, fin_fetes: '2027-01-02'}); mesurer('à venir', {prochains: [{date: new Date(Date.parse(avant.date) + 86400000).toISOString().slice(0, 10), nom: 'Noël', ferme: true}]}); document.querySelector('#notesHero').style.width = ''; DATA.feries = avant; BLOCS.maintenant(); return r; });
  await f('noms_alignes', async () => { rendre(); await att(100); const x = z => [...new Set([...document.querySelectorAll(z + ' .ligne .nom')].filter(vu).map(e => Math.round(e.getBoundingClientRect().left)))].length; const r = {apercu: x('#apercu'), presque: x('#presque')};
    ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); await att(100); r.ordres = x('#perfListe'); ouvrirOnglet('maintenant', {anim: false}); return r; });
  await f('durees_entieres', async () => { ouvrirOnglet('marches', {anim: false}); await att(150); const z = document.querySelector('[data-panneau="marches"]'), l = [...z.querySelectorAll('.ligne .sous')].filter(vu).map(e => e.innerText).filter(x => /\d+ (h|min)\b/.test(x)); ouvrirOnglet('maintenant', {anim: false}); return l; });
  await f('bougies_lisibles', () => { const g = GP.hero; return g ? [g.d.c.length, Math.round(document.querySelector('#zgHero').clientWidth)] : null; });
  await f('fonds', () => { const l = c => { const m = c.match(/[\d.]+/g).map(Number); return m[3] === 0 ? 255 : (m[0] + m[1] + m[2]) / 3; }, r = [];      // le bloc le plus sombre de chaque page de base
    for (const o of ['maintenant', 'positions', 'marches', 'resultats']) { ouvrirOnglet(o, {anim: false}); if (o === 'resultats') ouvrirSous('bilan');
      r.push(Math.min(...[...document.querySelectorAll('.panneau.on, .panneau.on *')].filter(e => { const q = e.getBoundingClientRect(); return vu(e) && !e.ownerSVGElement && q.height > 90 && q.width > 200; }).map(e => l(getComputedStyle(e).backgroundColor)))); } return r; });
  await f('tailles', async () => { const r = {}; store.set('capital', 100); rendre();
    for (const [o, s] of [['maintenant'], ['positions'], ['marches'], ['resultats', 'bilan'], ['resultats', 'semaines'], ['resultats', 'analyse'], ['resultats', 'preuve']]) { ouvrirOnglet(o, {anim: false}); if (s) ouvrirSous(s); await att(120); const z = document.querySelector(s ? '[data-sous].on' : '.panneau.on');
      const l = propres(z).map(e => { const c = getComputedStyle(e); return [parseFloat(c.fontSize), +c.fontWeight, e.textContent.trim().slice(0, 20), !!e.closest('h1,h2,h3')]; });
      r[s || o] = {grand: l.filter(x => !x[3]).sort((x, y) => y[0] - x[0])[0], titre: l.filter(x => x[3]).sort((x, y) => y[0] - x[0])[0], fins: l.filter(x => x[0] >= 17 && x[1] < 500).map(x => x[2])}; }
    store.set('capital', 10000); rendre(); return r; });
  await f('halo', () => { const i = document.querySelector('.live i'), q = i.getBoundingClientRect(), g = document.createRange(), s = getComputedStyle(i, '::after'), k = Math.max(...i.getAnimations({subtree: true}).flatMap(x => x.effect.getKeyframes()).map(x => +(/scale\(([\d.]+)\)/.exec(x.transform) || [0, 0])[1]));
    g.selectNodeContents(i.nextElementSibling || i.nextSibling); return [Math.round((g.getBoundingClientRect().left - (q.left + q.right) / 2) * 10) / 10, Math.round((parseFloat(s.width) / 2 + parseFloat(s.borderLeftWidth)) * k * 10) / 10]; });
  await f('titres_coupes', async () => { const l = new Set(), voir = async nom => { await att(120); for (const e of document.querySelectorAll('.panneau.on .titre h2, .panneau.on .titre .aside, .panneau.on .baro-h > *')) if (vu(e) && lignesDe(e) > 1) l.add(nom + ' : ' + e.textContent.trim()); };
    for (const o of ['maintenant', 'positions', 'marches']) { ouvrirOnglet(o, {anim: false}); await voir(o); } ouvrirOnglet('resultats', {anim: false}); for (const [s] of SOUS) { ouvrirSous(s); await voir(s); }
    ouvrirOnglet('outils', {anim: false}); placerOutil('galerie'); await voir('outils'); for (const [o] of OUTILLAGE) { ouvrirOutil(o); await voir(o); } placerOutil('galerie'); return [...l]; });
  await f('traits_doubles', async () => { const l = [], voir = async nom => { await att(120); const tous = [...document.querySelectorAll('.panneau.on *')].filter(e => vu(e) && !e.ownerSVGElement), trait = (e, c) => { const s = getComputedStyle(e), k = s['border' + c + 'Color'].match(/[\d.]+/g) || []; return parseFloat(s['border' + c + 'Width']) > 0 && +(k[3] ?? 1) > 0; };
      const hauts = tous.filter(e => trait(e, 'Top') && !trait(e, 'Left')).map(e => [e, e.getBoundingClientRect()]);
      for (const x of tous.filter(e => e.matches('.titre') && trait(e, 'Bottom'))) { const q = x.getBoundingClientRect(); if (hauts.some(([e, r]) => !x.contains(e) && !e.contains(x) && r.top > q.bottom - 1 && r.top < q.bottom + 24 && r.width > q.width * .8 && r.left < q.left + 6)) l.push(nom + ' : ' + x.querySelector('h2').textContent.trim()); } };
    for (const o of ['maintenant', 'positions', 'marches']) { ouvrirOnglet(o, {anim: false}); await voir(o); } ouvrirOnglet('resultats', {anim: false}); for (const [s] of SOUS) { ouvrirSous(s); await voir(s); }
    ouvrirOnglet('outils', {anim: false}); placerOutil('galerie'); await voir('outils'); for (const [o] of OUTILLAGE) { ouvrirOutil(o); await voir(o); } placerOutil('galerie'); return l; });
  await f('choix_ou', () => { const r = {}; for (const o of ['maintenant', 'positions', 'marches']) { ouvrirOnglet(o, {anim: false}); r[o] = vu('#echelles') || vu('#barre'); }
    ouvrirOnglet('resultats', {anim: false}); for (const [s] of SOUS) { ouvrirSous(s); r['res ' + s] = vu('#echelles') || vu('#barre'); }
    ouvrirOnglet('outils', {anim: false}); r['out galerie'] = vu('#echelles') || vu('#barre'); for (const [o] of OUTILLAGE) { placerOutil(o); r['out ' + o] = vu('#echelles') || vu('#barre'); } placerOutil('galerie'); return r; });
  await f('ranges', () => Object.fromEntries(['point', 'horloge', 'fil', 'barometre', 'liens', 'simulateur', 'actus', 'objectif'].map(i => { const e = document.getElementById(i), z = e && e.closest('[data-outil]'); return [i, z ? z.dataset.outil : e ? 'page de base' : 'absent']; })));
  await f('dans_la_galerie', () => { ouvrirOnglet('outils', {anim: false}); placerOutil('galerie'); return [...document.querySelectorAll('#oGalerie [data-ouvre]')].map(b => b.dataset.ouvre); });
  await f('bilan', async () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); await att(200); return [titres('[data-sous].on'), [...document.querySelectorAll('#perf .kpis span')].map(e => e.textContent), [...document.querySelectorAll('#perf .kpis b')].map(e => parseFloat(getComputedStyle(e).fontSize)), !!document.querySelector('#perfListe .sous') && document.querySelector('#perfListe .sous').textContent]; });
  await f('colle', async () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('analyse'); await att(300); scrollTo(0, 600); await att(120); const y = Math.round(document.querySelector('#sousOnglets').getBoundingClientRect().top); scrollTo(0, 0); return y; });
  await f('trait', () => { ouvrirOnglet('resultats', {anim: false}); const c = getComputedStyle(document.querySelector('#defilant')); return [parseFloat(c.borderBottomWidth), vu('#defilant')]; });
  await f('sans_ordre', async () => { sansOrdre(); rendre(); ouvrirOnglet('maintenant', {anim: false}); await att(300);
    return {canvas: document.querySelectorAll('[data-panneau="maintenant"] canvas').length, h1: document.querySelector('#hero h1').textContent, titres: titres('[data-panneau="maintenant"]'), chiffres: [...document.querySelectorAll('#hero .chiffres span')].map(e => e.textContent), vide: document.querySelector('#ordres').textContent.trim(),
      bandeau: vu('#defilant'), detail: document.querySelector('#hero p').textContent, rep: [...document.querySelectorAll('#bientot > .rep')].length}; });
  await f('a_surveiller', () => { const r = {}, garde = [DATA.feries, ...DATA.actifs.map(a => [a, a.intraday, a.echelles['1h'].tendance])], normal = {...DATA.feries, aujourdhui: null}, noel = {...normal, aujourdhui: {nom: 'Noël', ferme: true}};
    const dit = (nom, feries, l) => { DATA.feries = feries; for (const [t, sens, min, longue] of l) { const a = marche(t); a.echelles['1h'].tendance = longue; a.intraday = {...a.intraday, reperages: [{type: 'cassure', sens, prix: a.prix, niveau: 'Pivot', distance_pct: .001, eta_min: min, eta: `d'ici ${min} min environ`}]}; }
      rendre(); const p = [...document.querySelectorAll('#hero p')].find(p => /surveiller en premier/.test(p.textContent)), n = [...document.querySelectorAll('#hero .chiffres > div')].find(d => /À surveiller/.test(d.textContent));
      r[nom] = [p ? p.querySelector('b').textContent : null, n.querySelector('b').textContent, [...document.querySelectorAll('#bientot .rep .t b')].map(b => b.firstChild.data.trim())]; };
    dit('jour normal', normal, [['GC=F', 1, 15, 1], ['EURUSD=X', -1, 30, 1], ['BTC-USD', -1, 60, -1]]); dit('jour férié', noel, []); dit('jour férié, Bitcoin contre la tendance', noel, [['BTC-USD', -1, 60, 1]]);
    dit('données d’avant la règle', normal, [['GC=F', 1, 15], ['EURUSD=X', -1, 30], ['BTC-USD', -1, 60]]);
    DATA.feries = garde[0]; for (const [a, i, t] of garde.slice(1)) { a.intraday = i; a.echelles['1h'].tendance = t; } rendre(); return r; });
  await f('ordre_4h', async () => { const e = marche('GC=F').echelles['4h'], v = {proba_esperance_pos: .98, nb_trades: 60, taux_reussite: .55, profit_factor: 2, annees_testees: 2, valide: true, motifs: []};
    Object.assign(e, {decision: 'VENTE', valide: true, stop: e.prix * 1.01, tp1: e.prix * .99, tp2: e.prix * .98, risque: .01, alertes: [], validation: v}); marche('GC=F').intraday.ouvert = true; VUES.delete(marche('GC=F')); rendre(); await att(400);
    const vu1 = {h1: document.querySelector('#hero h1').textContent, sur: document.querySelector('#hero .eyebrow').textContent, cartes: [...document.querySelectorAll('#ordres .ordre')].map(x => x.dataset.cle), badge: document.querySelector('#nOrdres').textContent};
    ouvrirOnglet('marches', {anim: false}); await att(200); const l = document.querySelector('#marches .ligne'); vu1.premier = [l.dataset.marche, l.querySelector('.tag').textContent]; vu1.cote = document.querySelector('#asideMarches').textContent;
    ouvrirOnglet('maintenant', {anim: false}); document.querySelector('#echelles [data-tf="1h"]').click(); await att(400);
    vu1.sur1h = [document.querySelector('#hero h1').textContent, document.querySelectorAll('#ordres .ordre').length, [...document.querySelectorAll('[data-tf-aller]')].filter(vu).map(x => x.textContent)];
    vu1.badge1h = document.querySelector('#nOrdres').textContent; ouvrirOnglet('marches', {anim: false}); await att(200);                                 // 1 h reste choisi sur Maintenant
    const k = document.querySelector('#marches .ligne'), carre = z => document.querySelector(z + ' [data-marche="GC=F"] i').className.trim();
    vu1.ailleurs1h = [k.dataset.marche, k.querySelector('.tag').textContent, document.querySelector('#asideMarches').textContent, carre('#thermique'), carre('#piste')];
    k.click(); await att(700); vu1.fiche1h = FICHE.tf; fermerFeuille(); await att(500);
    ouvrirVeille(); await att(200); vu1.veille1h = [document.querySelector('#vEtat').textContent, document.querySelector('#vSous').textContent]; fermerVeille(); await att(300); ouvrirOnglet('maintenant', {anim: false}); vu1.choix1h = document.querySelector('#echelles .on').textContent;
    document.querySelector('#echelles button').click(); await att(400); vu1.retour = document.querySelectorAll('#ordres .ordre').length; return vu1; });
  await f('recherche', async () => { ouvrirOnglet('marches', {anim: false}); const x = ACTIONS().find(a => a.t === 'Échelle 4 h'); x.fn(); await att(200); const v = [ONGLET, TF, x.s]; choisirTF(''); await att(100); return v; });
  await f('radar_sans_choix', async () => { ouvrirOutil('radar'); await att(500); return [RADAR.tf, document.querySelectorAll('#raZone .ra-pt').length]; });
  await f('fiche', async () => { ouvrirMarche('GC=F'); await att(900); const v = [FICHE.tf]; fermerFeuille(); await att(500); ouvrirMarche('EURUSD=X'); await att(700); v.push(FICHE.tf); return v; });
  const q = await ouvrir(1280, 800); await q.waitForFunction(() => CHARGE); await outils(q);
  R.ordi = await q.evaluate(async () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('analyse'); await att(300); scrollTo(0, 500); await att(120); const s = document.querySelector('#sousOnglets').getBoundingClientRect().top, n = document.querySelector('#onglets').getBoundingClientRect().bottom; scrollTo(0, 0); return [Math.round(s - n), vu('#barre'), parseFloat(getComputedStyle(document.querySelector('#onglets')).borderBottomWidth)]; });
  const m = await ouvrir(320, 640); await m.waitForFunction(() => CHARGE); await outils(m);
  R.petit = await m.evaluate(async () => { const r = {}; for (const o of ['maintenant', 'marches']) { ouvrirOnglet(o, {anim: false}); await att(150); const c = document.querySelector('[data-panneau="' + o + '"]');
      r[o] = [...document.querySelectorAll('#echelles button, .barre button, [data-panneau="' + o + '"] .btn')].filter(e => vu(e) && e.textContent.trim() && lignesDe(e) > 1).map(e => e.textContent.trim()); }
    return r; });
  R.barre = []; for (const w of [320, 360, 375, 390, 402, 430]) { await m.setViewportSize({width: w, height: 700}); for (const cap of [100, 10000, 250000]) { const x = await m.evaluate(async cap => { store.set('capital', cap); rendre(); ouvrirOnglet('maintenant', {anim: false}); await att(80); const g = [...document.querySelectorAll('#barre *')].filter(vu).map(e => e.getBoundingClientRect()); return [Math.round(Math.min(...g.map(q => q.left))), Math.round(innerWidth - Math.max(...g.map(q => q.right))), document.documentElement.scrollWidth > innerWidth]; }, cap); if (x[0] < 15 || x[1] < 15 || x[2]) R.barre.push([w, cap, ...x]); } }
  const i = await ouvrir(390, 844, true); R.ouverture = await i.evaluate(() => { const z = document.querySelector('#intro'); return [!!z, z ? z.querySelectorAll('svg,canvas,rect').length : 0, z ? z.textContent.trim() : '']; });
  await i.waitForFunction(() => CHARGE); await i.waitForTimeout(1500); R.ouverture_finie = await i.evaluate(() => { const z = document.querySelector('#intro'); return !z || getComputedStyle(z).display === 'none' || getComputedStyle(z).visibility === 'hidden' || getComputedStyle(z).opacity === '0'; });
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    visite = VISITE.replace("/*FERIES*/[]", json.dumps(FERIES))
    return json.loads(json.dumps(naviguer(visite, fabriquer(tmp_path_factory.mktemp("base")))).replace("\\u00a0", " "))   # espaces insécables lues comme des espaces


def test_aucune_erreur(base):
    assert base["erreurs"] == [] and [k for k, v in base.items() if isinstance(v, str) and v.startswith("ERREUR")] == [], base


def test_aucun_graphique_empile_a_l_arrivee(base):
    """« C'est quand t'arrives, tous les petits graphiques empilés, j'aime pas. » Sans ordre : aucun dessin. Avec un ordre : sa courbe, et elle seule."""
    assert base["sans_ordre"]["canvas"] == 0
    assert base["avec_ordre"][0] == 1 and base["avec_ordre"][2] is True


def test_l_ecran_d_ouverture_n_a_plus_de_petites_barres(base):
    assert base["ouverture"][0] is True and base["ouverture"][1] == 0 and "signaux" in base["ouverture"][2].lower()
    assert base["ouverture_finie"] is True


def test_chaque_ligne_garde_son_explication(base):
    """Catch : le 22/12, la petite phrase sous chaque marché était invisible partout (deux éléments portaient le même nom de style)."""
    p = base["petites_lignes"]
    for page in ("maintenant", "marches", "bilan"):
        assert p[page][0] > 0 and p[page][0] == p[page][1], (page, p)
    assert p["duree"] and all(x.startswith(("15 min", "15 mi", "1 h", "4 h")) for x in p["duree"]), p["duree"]   # toutes les échelles ensemble : chaque ligne dit la sienne


def test_les_noms_sont_alignes(base):
    """Catch : « Achat », « Vente », « Rien » n'ont pas la même largeur, et chaque nom commençait à un endroit différent."""
    assert base["noms_alignes"] == {"apercu": 1, "presque": 1, "ordres": 1}


def test_une_duree_n_est_jamais_coupee_en_deux(base):
    """Catch : « presque validé, 4 » en fin de ligne et « h » tout seul à la ligne suivante."""
    assert base["durees_entieres"] == []


def test_la_courbe_de_l_ordre_reste_lisible_sur_telephone(base):
    """Au moins 4 px par bougie : en dessous, on ne voit plus que des traits."""
    n, largeur = base["bougies_lisibles"]
    assert 30 <= n and (largeur - 60) / n >= 4, base["bougies_lisibles"]


def test_sur_un_petit_telephone_aucun_bouton_coupe_en_deux(base):
    assert base["petit"] == {"maintenant": [], "marches": []}


def test_les_boutons_de_la_carte_se_rangent_bien(base):
    """Catch : un petit bouton tout seul, et très large, sur une deuxième rangée ; un texte coupé en deux dans un bouton."""
    b = base["boutons_carte"]
    for rang in b["rangs"]:
        assert abs(sum(x[0] for x in rang) + 8 * (len(rang) - 1) - b["large"]) <= 3, b   # chaque rangée est pleine, d'un bord à l'autre
        assert max(x[1] for x in rang) == 1, b                                             # avec au moins un bouton écrit, et sur une seule ligne


def test_la_mise_est_celle_que_l_on_tape(base):
    """Demandé le 28/12/2026 : plus de conseil de taille. Le dosage du robot (0,5 % pendant les fêtes) ne change rien à ce que la page affiche."""
    fetes, normal = base["ma_mise"]
    assert fetes == normal and normal[0] == "100 €"


def test_la_note_des_fetes_tient_sur_une_ligne(base):
    """Catch (24/12/2026) : « Veille de Noël (séances écourtées) : pas de nouvel ordre, sauf cryptos » prenait deux lignes. Cet essai ne regardait que le jour
    même : il passait toute l'année, sauf les jours fériés."""
    assert len(base["note_fetes"]) == len(FERIES) + 2 and set(base["note_fetes"].values()) == {1}, base["note_fetes"]


def test_les_pages_de_base_sont_claires(base):
    """Catch : le grand bloc noir de l'accueil. Un bouton noir reste permis, pas un pan entier de la page."""
    assert min(base["fonds"]) > 200, base["fonds"]


def test_rien_en_enorme(base):
    """« Plus 1 euro en énorme, j'aime pas trop. » Les montants gardent une taille normale, et le titre de l'accueil tient sur la page."""
    for page, t in base["tailles"].items():
        assert t["grand"] is None or t["grand"][0] <= 28, (page, t)
        assert t["titre"] is None or t["titre"][0] <= (44 if page == "maintenant" else 30), (page, t)


def test_pas_de_chiffres_ni_de_titres_fins(base):
    """« J'aime pas la police des chiffres et des lettres fines. »"""
    assert {k: t["fins"] for k, t in base["tailles"].items() if t["fins"]} == {}


def test_aucun_trait_double_sous_un_titre(base):
    """Catch : le trait du titre, puis celui de la liste juste en dessous."""
    assert base["traits_doubles"] == []


def test_le_point_vert_ne_mord_pas_sur_le_texte(base):
    """Le halo du point « En direct » s'arrête avant le mot, même au plus large."""
    place, rayon = base["halo"]
    assert 0 < rayon < place


def test_la_barre_du_haut_garde_ses_marges(base):
    """Catch : avec 10 000 € de capital, « Décision 9:59 » venait toucher le bord droit de l'iPhone."""
    assert base["barre"] == []


def test_les_titres_tiennent_sur_une_ligne(base):
    """Sur un iPhone : le titre de chaque partie et la petite note à sa droite ne passent jamais à la ligne."""
    assert base["titres_coupes"] == []


def test_l_echelle_ne_se_choisit_que_la_ou_elle_sert(base):
    """« Pourquoi j'ai le choix 15 minutes, 1 heure, 4 heures dans le résultat et dans le cours et tout ? »"""
    assert {k for k, v in base["choix_ou"].items() if v} == {"maintenant"}


def test_toutes_les_echelles_ensemble_au_depart(base):
    """Rien à choisir pour voir ses ordres, même si une échelle était restée choisie avant."""
    assert base["choix_depart"] == ["Tout", ["Tout", "15 min", "1 h", "4 h"]]


def test_a_surveiller_suit_les_memes_regles_que_les_ordres(base):
    """Catch (24/12/2026) : « Veille de Noël : cryptos seulement », puis « À surveiller en premier : Pétrole WTI » ; et des achats proposés sous la moyenne des 200 bougies."""
    s = base["a_surveiller"]
    assert s["jour normal"] == ["Or", "2", ["Or", "Bitcoin"]]                          # l'euro baisserait contre une tendance longue à la hausse
    assert s["jour férié"] == ["Bitcoin", "1", ["Bitcoin"]]
    assert s["jour férié, Bitcoin contre la tendance"] == [None, "0", []]
    assert s["données d’avant la règle"] == ["Or", "3", ["Or", "EUR/USD", "Bitcoin"]]


def test_un_ordre_4h_se_voit_sans_rien_choisir(base):
    """Catch : « Rien à faire » en grand alors qu'un ordre 4 h attend derrière un bouton."""
    o = base["ordre_4h"]
    assert o["h1"].startswith("Vends") and "4 h" in o["sur"] and o["cartes"] == ["GC=F|4h"] and o["badge"] == "1"
    assert o["premier"] == ["GC=F", "Vendre"] and "échelle" not in o["cote"]


def test_choisir_une_echelle_ne_cache_pas_un_ordre_en_silence(base):
    o = base["ordre_4h"]
    assert o["sur1h"][0] == "Rien à faire" and o["sur1h"][1] == 0 and o["sur1h"][2] == ["1 ordre sur 4 h"] and o["retour"] == 1


def test_le_choix_fait_sur_maintenant_ne_change_rien_ailleurs(base):
    """Catch : 1 h choisi sur « Maintenant », l'ordre 4 h de l'or disparaissait aussi de « Marchés » et du bandeau, sans que rien ne le dise."""
    o = base["ordre_4h"]
    assert o["ailleurs1h"][:2] == ["GC=F", "Vendre"] and "échelle" not in o["ailleurs1h"][2] and o["ailleurs1h"][3:] == ["down ok", "down"], o["ailleurs1h"]
    assert (o["fiche1h"], o["badge1h"], o["choix1h"]) == ("4h", "1", "1 h"), o
    assert o["veille1h"][0].startswith("Vends") and o["veille1h"][1].startswith("Prochaine décision"), o["veille1h"]


def test_choisir_une_echelle_dans_la_recherche_mene_a_maintenant(base):
    """Catch : l'échelle choisie dans la recherche depuis « Marchés », et rien ne bouge à l'écran."""
    assert base["recherche"] == ["maintenant", "4h", "Les ordres montrés sur Maintenant"]


def test_l_accueil_du_21_decembre(base):
    s = base["sans_ordre"]
    assert s["h1"] == "Rien à faire" and s["titres"] == ["Ordres validés", "À surveiller", "Les marchés en un coup d'œil"]
    assert s["chiffres"] == ["Marchés ouverts", "Presque validés", "Trades en cours", "À surveiller"]
    assert "Aucun ordre validé en ce moment" in s["vide"] and s["bandeau"] is True and "Prochaine décision" in s["detail"]


def test_les_resultats_du_21_decembre(base):
    titres, cases, tailles, detail = base["bilan"]
    assert titres[-2:] == ["Les ordres de l'appli", "Tous les ordres"] and len(cases) == 4 and max(tailles) <= 28 and len(set(tailles)) == 1
    assert cases[:3] == ["Ordres conseillés", "Réussite", "Résultat total"] and " à " in detail


def test_le_reste_est_range_dans_les_outils(base):
    """« Tu fais des onglets. Tu peux pas que ce soit sur les pages de base. »"""
    assert base["ranges"] == {"point": "point", "horloge": "horloge", "fil": "fil", "barometre": "barometre", "liens": "liens", "simulateur": "simulateur", "actus": "actus", "objectif": "objectif"}
    assert {"radar", "demande", "alertes", "heures", "saisons", *base["ranges"].values()} <= set(base["dans_la_galerie"])


def test_les_sous_onglets_se_collent_tout_en_haut(base):
    """Sans la barre du haut, les sous-onglets se collent au bord de l'écran sur téléphone, et sous les onglets sur ordinateur. Catch : un trou vide au-dessus."""
    assert base["colle"] == 0 and abs(base["ordi"][0]) <= 1 and base["ordi"][1] is False
    assert base["trait"] == [1, True] and base["ordi"][2] == 1


def test_les_outils_choisissent_une_echelle_eux_memes(base):
    """Sans choix en haut de la page : le radar montre l'échelle la plus proche d'un ordre, et la fiche d'un marché s'ouvre sur l'échelle de son ordre."""
    assert base["radar_sans_choix"][0] == "" and base["radar_sans_choix"][1] == 3
    assert base["fiche"] == ["4h", "1h"]
