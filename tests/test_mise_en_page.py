"""La mise en page de toutes les vues, sur téléphone et sur ordinateur : rien hors de l'écran, aucun texte sur un autre. Sauté si Node ou Playwright est absent."""
import pytest

from test_page_navigateur import fabriquer, naviguer, playwright

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
const noter = () => {                                                  // retient ce que chaque graphique écrit, dans l'ordre : sinon un texte caché par une étiquette ne se verrait pas
  const P = CanvasRenderingContext2D.prototype, M = window.__ecrits = new WeakMap();
  const ajouter = EventTarget.prototype.addEventListener; window.__ecoutes = new WeakSet(); EventTarget.prototype.addEventListener = function(n, ...a){ if (this instanceof Element && /^(click|mousedown|mouseup)$/.test(n)) __ecoutes.add(this); return ajouter.call(this, n, ...a); };
  for (const f of ['clearRect', 'fillRect', 'fillText']) { const vrai = P[f]; P[f] = function(...a){ vrai.apply(this, a); const cv = this.canvas; if (f === 'clearRect' || !M.has(cv)) M.set(cv, []); if (f === 'clearRect') return;
    const m = this.getTransform(), k = cv.clientWidth / cv.width, texte = f === 'fillText'; let [x, y, w, h] = a;
    if (texte) { w = this.measureText(a[0]).width; h = parseFloat(this.font.match(/([\d.]+)px/)[1]) * .72; x = a[1] - (/center/.test(this.textAlign) ? w / 2 : /right|end/.test(this.textAlign) ? w : 0); y = a[2] - (this.textBaseline === 'middle' ? h / 2 : h); }
    M.get(cv).push({x: texte ? String(a[0]) : null, l: (m.a * x + m.e) * k, r: (m.a * (x + w) + m.e) * k, t: (m.d * y + m.f) * k, b: (m.d * (y + h) + m.f) * k}); }; }
};
const controle = () => {                                               // ce qui dépasse, ce qui défile de travers, les textes superposés ou coupés
  const VOULUS = '.filtres,.agenda,.defile,.t-piste,.g-outils,.t-ctrl,.sem-barres,.sous-onglets,.piste', W = innerWidth, r = new Set(), styles = new Map();   // VOULUS : ce qui défile de côté exprès
  // tout ce que la page cherche sous le doigt : les [data-…] de ses « closest(…) », et le fond du radar ; glisse et outils ne sont que des cadres
  const TOUCHER = [...new Set([...document.scripts].flatMap(s => [...s.textContent.matchAll(/closest\((["'`])(.*?)\1\)/g)].flatMap(m => m[2].match(/\[data-[\w-]+/g) || [])))].filter(a => !/-(glisse|outils)$/.test(a)).map(a => a + ']').concat('#raZone').join();
  const racine = document.querySelector('.t-focus') || [...document.querySelectorAll('dialog[open]')].pop() || document.body, st = el => styles.get(el) || (styles.set(el, getComputedStyle(el)), styles.get(el));
  const nom = el => (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : el.tagName.toLowerCase()) + (el.id ? '#' + el.id : '');
  const vu = el => el.checkVisibility({opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true}), monter = (el, f) => { for (let e = el; e; e = e === racine ? null : e.parentElement) if (f(e)) return e; return null; };
  const tous = [...racine.querySelectorAll('*')].filter(el => !el.ownerSVGElement && el.getClientRects().length && vu(el));
  for (const el of tous) { const b = el.getBoundingClientRect(); if (b.width < 1 || b.height < 1 || (b.right <= W + 1 && b.left >= -1) || monter(el, e => e.matches(VOULUS))) continue;
    if (!monter(el.parentElement, e => { const k = e.getBoundingClientRect(); return st(e).overflowX === 'hidden' && k.right <= W + 1 && k.left >= -1; })) r.add(`hors de l'écran : ${nom(el)}`); }
  for (const el of [racine, ...tous]) if (/auto|scroll/.test(st(el).overflowX) && el.scrollWidth > el.clientWidth + 1 && !el.matches(VOULUS + ',input,textarea')) r.add(`défile de côté : ${nom(el)}`);
  // Safari sur iPhone ne fait un clic d'un toucher que sur un bouton, un lien, un champ, ou là où un cadre écoute lui-même : une écoute posée sur toute la page ne suffit pas
  const ecoute = e => e !== document.body && (e.matches('button,a[href],input,select,textarea,label,summary,[tabindex]') || e.onclick || window.__ecoutes.has(e));
  for (const el of racine.querySelectorAll(TOUCHER)) if (vu(el) && !monter(el, ecoute)) r.add(`ne réagit pas au doigt sur iPhone : ${nom(el)}`);
  for (const el of tous) if (/fixed|sticky/.test(st(el).position) && el.textContent.trim() && /^rgba\(.*, 0?\.\d+\)$/.test(st(el).backgroundColor)) r.add(`barre à travers laquelle on lit : ${nom(el)}`);
  const textes = [], w = document.createTreeWalker(racine, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) { const el = n.parentElement; if (!n.data.trim() || /^(script|style|title|option)$/i.test(el.tagName) || !vu(el)) continue; if (/undefined|NaN|Infinity|\[object|\bnull\b/.test(n.data)) r.add(`texte cassé : ${n.data.trim()}`);
    const M = el.ownerSVGElement && el.getScreenCTM(), taille = parseFloat(st(el).fontSize) * (M ? Math.hypot(M.a, M.b) : 1); if (taille < 9.5) r.add(`texte trop petit : ${n.data.trim().slice(0, 30)} (${taille.toFixed(1)} px)`);
    const g = document.createRange(), fixe = monter(el, e => /fixed|sticky/.test(st(e).position)), ligne = i => { g.setStart(n, i); g.setEnd(n, i + 1); return g.getBoundingClientRect(); };
    for (const m of n.data.matchAll(/\S\s(?=[:;?!»€%])|«\s(?=\S)/g)) { const u = ligne(m.index), v = ligne(m.index + 2); if (u.width && v.top - u.top > 4) r.add(`coupé en fin de ligne : ${n.data.slice(Math.max(0, m.index - 14), m.index + 1)} | ${n.data.slice(m.index + 2, m.index + 14)}`); }
    g.selectNodeContents(n);
    for (const q of g.getClientRects()) { const b = {l: q.left, r: q.right, t: q.top, b: q.bottom};
      monter(el, e => { const s = st(e), k = e.getBoundingClientRect(); if (e === document.body) return true; if (s.overflowX !== 'visible') { b.l = Math.max(b.l, k.left); b.r = Math.min(b.r, k.right); } if (s.overflowY !== 'visible') { b.t = Math.max(b.t, k.top); b.b = Math.min(b.b, k.bottom); } });
      if (b.r - b.l < 1 || b.b - b.t < 1) continue; if (M && (b.l < -1 || b.r > W + 1)) r.add(`dessin, texte hors de l'écran : ${n.data.trim()}`); if (q.width - (b.r - b.l) > 2 && !monter(el, e => e.matches(VOULUS))) r.add(`texte coupé : ${n.data.trim()}`);
      const m = (b.t + b.b) / 2, h = Math.min((b.b - b.t) / 2, parseFloat(st(el).fontSize) * .36); textes.push({el, fixe, x: n.data.trim().slice(0, 30), l: b.l, r: b.r, t: m - h, b: m + h}); } }
  const croise = (a, b) => Math.min(a.r, b.r) - Math.max(a.l, b.l) > 2 && Math.min(a.b, b.b) - Math.max(a.t, b.t) > 2;
  textes.forEach((a, i) => { for (const b of textes.slice(i + 1)) if (a.el !== b.el && a.fixe === b.fixe && croise(a, b)) r.add(`textes superposés : ${a.x} / ${b.x}`); });
  for (const z of racine.querySelectorAll('.kpis,.chiffres,.resume')) { const rangs = new Map(); if (vu(z)) for (const c of z.children) { const v = c.querySelector('b'); if (!v || !v.textContent.trim()) continue;
      const g = document.createRange(); g.selectNodeContents(v); const q = (v.querySelector('x-odo') || g).getBoundingClientRect(), k = Math.round(c.getBoundingClientRect().top); rangs.set(k, [...(rangs.get(k) || []), q.top + q.height / 2]); }
    for (const l of rangs.values()) if (Math.max(...l) - Math.min(...l) > 1.5) r.add(`chiffres d'une même rangée décalés : ${nom(z)}`); }
  for (const z of racine.querySelectorAll('.zone-graphe,.t-graphe')) { if (!vu(z)) continue; const k = z.getBoundingClientRect(), cadre = {l: k.left, r: k.right, t: k.top, b: k.bottom};
    for (const t of textes) if (!z.contains(t.el) && !t.fixe && croise(t, cadre)) r.add(`texte sur un graphique : ${t.x}`); }
  for (const cv of racine.querySelectorAll('canvas')) { const l = vu(cv) && cv.clientWidth ? window.__ecrits.get(cv) || [] : [];
    l.forEach((a, i) => { if (a.x != null) for (const b of l.slice(i + 1)) if (croise(a, b)) r.add(b.x == null ? `graphique, texte caché : ${a.x}` : `graphique, textes superposés : ${a.x} / ${b.x}`); }); }
  return [...r].slice(0, 8);
};
(async () => {
  const url = process.argv[1], b = await chromium.launch(), g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000, R = {vues: 0, defauts: [], erreurs: [], sous: [], marges: [], collants: [], suivi: [], tailles: [], barre: []};
  const visiter = async (largeur, hauteur) => {
    const c = await b.newContext({viewport: {width: largeur, height: hauteur}, isMobile: largeur < 900, hasTouch: largeur < 900}), p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message));
    await c.addInitScript(g => { const Vrai = Date; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(g); } static now(){ return g; } };
      localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); sessionStorage.setItem('intro', '1'); }, g);
    await c.addInitScript(noter); await p.goto(url); await p.waitForFunction(() => CHARGE); await p.addStyleTag({content: '*,*::before,*::after{animation-duration:1ms!important;animation-delay:0s!important;animation-iteration-count:1!important;transition-duration:1ms!important}'});
    const voir = async (nom, code, ms = 250) => { try { if (code) await p.evaluate(code); } catch (e) { R.erreurs.push(`${nom} : ${e.message.split('\n')[0]}`); } await p.waitForTimeout(ms); R.vues++;
      for (const x of await p.evaluate(controle)) R.defauts.push(`${largeur} px, ${nom} · ${x}`); }, fermer = async code => { await p.evaluate(code); await p.waitForTimeout(350); };
    for (const o of ['maintenant', 'positions', 'marches']) await voir(o, `ouvrirOnglet("${o}", {anim: false})`, 1000);     // les chiffres ont fini de rouler
    // l'accueil dans tous ses états : rien à faire, annonce, marché fermé, sortie, et l'avertissement quand l'analyse est vieille
    const accueil = async (nom, code) => voir('accueil, ' + nom, `(() => { ouvrirOnglet("maintenant", {anim: false}); const garde = [JSON.stringify(DATA), JSON.stringify(JOURNAL)]; window.__remettre = () => { DATA = JSON.parse(garde[0]); JOURNAL = JSON.parse(garde[1]); DATA.actifs.forEach(a => VUES.delete(a)); rendre(); }; ${code}; DATA.actifs.forEach(a => VUES.delete(a)); rendre(); })()`, 1000).then(() => p.evaluate('__remettre()'));
    const eteindre = 'for (const a of DATA.actifs) for (const e of Object.values(a.echelles)) Object.assign(e, {valide: false, presque: false, en_attente: false, trop_tard: false, joue: null});';
    await accueil('rien à faire', eteindre); await accueil('échelle choisie', 'TF = "15m"; majEchelles()'); await p.evaluate('choisirTF("")');
    await accueil('presque', eteindre + 'Object.assign(DATA.actifs[0].echelles["4h"], {decision: "VENTE", presque: true, validation: {proba_esperance_pos: .96, nb_trades: 41, motifs: ["seulement 1 méthode d’analyse dans ce sens : trop fragile (il en faut 2)"]}}); Object.assign(DATA.actifs[1].echelles["15m"], {decision: "ACHAT", trop_tard: true, valide: true, ouvert: DATA.genere_le, entree: 1})');
    await accueil('annonce', eteindre + 'DATA.calendrier = {prochaines: [{date: DATA.genere_le, nom: "Taux directeur de la Banque centrale européenne", devise: "EUR"}], annonce_proche: {date: DATA.genere_le, nom: "Taux directeur de la Banque centrale européenne", devise: "EUR"}}');
    await accueil('marché fermé', 'DATA.actifs.forEach(a => { if (a.intraday) Object.assign(a.intraday, {ouvert: false, timing: "ferme"}); })');
    await accueil('sortie', '{ const j = JOURNAL[JOURNAL.length - 1]; Object.assign(j, {resultat: "sorti", r: .4, fin: DATA.genere_le, sortie_prix: j.prix, motif: "le signal s’est arrêté"}); }');
    await accueil('analyse en retard', 'DATA.genere_le = new Date(Date.now() - 3600000).toISOString()');
    const bords = async (o, code) => { await p.evaluate(code || `ouvrirOnglet("${o}", {anim: false})`); await p.waitForTimeout(120); return p.evaluate(o => [...document.querySelectorAll(`.marque b, [data-panneau="${o}"] h1, [data-panneau="${o}"] .titre h2, [data-panneau="${o}"] .chapo, [data-panneau="${o}"] .chiffres > :first-child span, [data-panneau="${o}"] .kpis > :first-child span`)].filter(e => e.checkVisibility() && !e.closest('.collant,.carte,aside,article')).map(e => Math.round(e.getBoundingClientRect().left)), o); };
    const marges = new Set(); for (const o of ['maintenant', 'positions', 'marches', 'resultats', 'outils']) (await bords(o)).forEach(x => marges.add(x)); R.marges.push([...marges]);
    for (const s of ['semaines', 'analyse', 'preuve', 'ecole', 'bilan']) await voir('résultats ' + s, `ouvrirOnglet("resultats", {anim: false}); ouvrirSous("${s}")`);
    for (const o of await p.evaluate('["galerie", ...OUTILLAGE.map(o => o[0])]')) await voir('outil ' + o, `ouvrirOnglet("outils", {anim: false}); placerOutil("${o}")`, 450);
    await p.evaluate('placerOutil("galerie"); ouvrirOnglet("resultats", {anim: false})');
    await p.evaluate('ouvrirSous("analyse")'); await p.waitForTimeout(300); R.collants.push(await p.evaluate(async () => { scrollTo(0, 700); await new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f))); const n = document.querySelector('#onglets').getBoundingClientRect(), a = innerWidth < 980 ? {bottom: 0, left: 0, right: innerWidth} : n, z = document.querySelector('.sous-onglets'), s = z.getBoundingClientRect();
      z.querySelector('[data-sous-aller="preuve"]').click(); await new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f))); await Promise.all(document.querySelector('[data-sous].on').getAnimations().map(a => a.finished)); const debut = document.querySelector('[data-sous].on').getBoundingClientRect().top - z.getBoundingClientRect().bottom; scrollTo(0, 0); return [Math.round(s.top - a.bottom), Math.round(s.left - a.left), Math.round(s.right - a.right), Math.round(debut)]; }));
    R.tailles.push(await p.evaluate(() => { ouvrirSous('analyse'); const g = document.querySelector('.chaleur').offsetHeight; ouvrirSous('semaines'); const b = document.querySelector('.sem-entete button').getBoundingClientRect(), h = document.querySelector('.sem-entete h3').getBoundingClientRect(); ouvrirSous('bilan'); return [g > 100 && g <= 420, Math.round(b.bottom - h.bottom)]; }));
    if (largeur >= 980) for (const l of [['maintenant', ''], ['maintenant', '#enCours,#blocOrdres,#presque,#joues'], ['positions', '']]) R.suivi.push(await p.evaluate(async ([o, sans]) => { ouvrirOnglet(o, {anim: false}); const caches = sans ? [...document.querySelectorAll(sans)] : []; caches.forEach(e => e.style.display = 'none'); await new Promise(f => setTimeout(f, 300)); const z = document.querySelector('.panneau.on .deux'), haut = HAUT + 26; let pire = 0;   // ce qu'une colonne pourrait montrer et ne montre pas
      for (let y = 0; y <= document.documentElement.scrollHeight - innerHeight; y += 120) { scrollTo(0, y); await new Promise(f => requestAnimationFrame(f)); const k = z.getBoundingClientRect(); if (k.top > haut) continue; const bas = Math.min(innerHeight, k.bottom);
        for (const c of z.children) { const q = c.getBoundingClientRect(); pire = Math.max(pire, Math.min(q.height, bas - haut) - Math.max(0, Math.min(q.bottom, bas) - Math.max(q.top, haut))); } } scrollTo(0, 0); caches.forEach(e => e.style.display = ''); return Math.round(pire); }, l));
    await p.evaluate('ouvrirOnglet("resultats", {anim: false})'); R.sous.push(await p.evaluate(() => { const z = document.querySelector('#sousOnglets'); return z.scrollWidth - z.clientWidth; }));
    await voir('fiche', 'ouvrirMarche("GC=F", "4h")', 500);
    for (const [n, code] of [['feu vert', 'ouvrirFeu("GC=F", "1h")'], ['calculatrice', 'ouvrirCalculatrice()'], ['réglages', 'ouvrirReglages()'], ['pourquoi sortir', 'pourquoiSortie()'], ['bienvenue', 'bienvenue()'], ['notifications', 'ouvrirPush()'], ['leçon', 'ouvrirEcole(0)']]) await voir(n, code);
    await voir('courbe d’un trade', 'avecCourbe(JOURNAL.filter(j => j.fin && j.stop != null).pop(), ouvrirCourbe)', 500); await voir('film d’un trade', 'ouvrirCine(COURBE_VUE); CI.p = .99', 700); await fermer('fermerCine()');
    await voir('film, stop tout près', '{ const o = COURBE_VUE; ouvrirCine({...o, stop: o.entree - o.sens * (Math.max(...o.c) - Math.min(...o.c)) * .02}); CI.p = .99; }', 700); await fermer('fermerCine()');
    await fermer('fermerFeuille()'); await voir('recherche', 'ouvrirRecherche()'); await fermer('$("#palette").close()');
    await voir('salle', 'ouvrirSalle()', 500); await voir('marché en grand', 'ouvrirFocus("GC=F")', 500); await fermer('fermerSalle()');
    await voir('récap', 'ouvrirRecap()'); await fermer('fermerRecap()'); await voir('veille', 'ouvrirVeille()'); await fermer('fermerVeille()');
    await p.evaluate('ouvrirGuide(vueActif(marche("GC=F"), "1h"))'); for (let i = 1; i < 7; i++) { await voir('pas à pas ' + i, '', 150); await p.evaluate('$("#gSuiv") && $("#gSuiv").click()'); }
    await fermer('guide.open && fermerGuide()'); await voir('position suivie', 'ajouterPosition(depuisJournal(JOURNAL.filter(j => j.stop != null).pop())); ouvrirOnglet("positions", {anim: false})'); await voir('clôture', 'ouvrirCloture(0)');
    if (largeur < 900) for (const l of [320, 375, 393, 430, 820]) { await fermer('fermerFeuille()'); await p.setViewportSize({width: l, height: hauteur}); await p.waitForTimeout(200); R.barre.push([l, ...await p.evaluate(async () => {   // la barre du bas : la place des mots, et le trait sous l'onglet ouvert
      const milieu = q => q.left + q.width / 2, mots = [], ecarts = []; let trait = 0;
      for (const b of document.querySelectorAll('#onglets button')) { ouvrirOnglet(b.dataset.onglet, {anim: false}); await new Promise(f => requestAnimationFrame(() => requestAnimationFrame(f))); await Promise.all(document.querySelector('#indic').getAnimations().map(x => x.finished)); const g = document.createRange(); g.selectNodeContents(b.querySelector('span')); const q = g.getBoundingClientRect(); mots.push([q.left, q.right, b.offsetWidth]); trait = Math.max(trait, Math.abs(milieu(document.querySelector('#indic').getBoundingClientRect()) - milieu(q))); }
      mots.slice(1).forEach((m, i) => ecarts.push(m[0] - mots[i][1])); return [mots[0][0], innerWidth - mots[4][1], Math.max(...ecarts) - Math.min(...ecarts), trait, Math.min(...mots.map(m => m[2]))].map(x => +x.toFixed(1)); })]); }
  };
  await Promise.all([visiter(360, 740), visiter(1280, 800)]); console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def vues(tmp_path_factory):
    return naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("mise_en_page")))


def test_toutes_les_vues_s_ouvrent(vues):
    assert vues["erreurs"] == [] and vues["vues"] >= 2 * 50


def test_rien_ne_depasse_ni_ne_se_chevauche(vues):
    """Catch : le « marché en grand » de la salle, large de 471 points sur un écran de 390, avec le tableau par-dessus le graphique."""
    assert vues["defauts"] == []


def test_les_onglets_des_resultats_tiennent_sur_l_ecran(vues):
    """Catch : « Bilan » à moitié caché dès qu'on ouvre « Fiabilité » ou « Apprendre » sur un téléphone."""
    assert vues["sous"] == [0, 0]


def test_tout_est_aligne_sur_la_meme_marge(vues):
    """Catch : le grand titre de l'accueil 24 points plus à gauche que le reste de la page sur ordinateur."""
    assert [len(m) for m in vues["marges"]] == [1, 1], vues["marges"]


def test_sous_onglets_colles_sous_la_barre(vues):
    """Catch : sur ordinateur, les sous-onglets des résultats qui passaient sous la barre en défilant, avec une ligne plus courte que la sienne."""
    for ecart, gauche, droite, _ in vues["collants"]:
        assert -2 <= ecart <= 1 and gauche == 0 and droite == 0, vues["collants"]


def test_changer_de_sous_onglet_ramene_au_debut(vues):
    """Catch : passer d'Analyse à Fiabilité au milieu de la page, et atterrir au milieu de Fiabilité."""
    assert [abs(x[3]) <= 2 for x in vues["collants"]] == [True, True], vues["collants"]


def test_la_colonne_courte_suit_la_lecture(vues):
    """Catch : sur ordinateur, deux écrans de vide à gauche de « Les marchés en un coup d'œil » parce que la colonne de gauche était finie."""
    assert len(vues["suivi"]) == 3 and max(vues["suivi"]) <= 40, vues["suivi"]


def test_la_barre_du_bas_est_reguliere(vues):
    """Catch : avec le cinquième onglet, « MAINTENANT » à 3 points du bord de l'écran et « OUTILS » à 20 de l'autre."""
    assert [b[0] for b in vues["barre"]] == [320, 375, 393, 430, 820]
    for _, gauche, droite, irregularite, trait, doigt in vues["barre"]:
        assert gauche >= 8 and abs(gauche - droite) <= 1.5 and irregularite <= 2 and trait <= 1.5 and doigt >= 44, vues["barre"]


def test_proportions(vues):
    """Catch : la grille « Quand tombent les ordres » haute de 650 points sur ordinateur, et le bouton Récap 26 points sous son titre."""
    assert vues["tailles"] == [[True, 0], [True, 0]], vues["tailles"]
