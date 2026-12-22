"""La mise en page de toutes les vues, sur téléphone et sur ordinateur : rien hors de l'écran, aucun texte sur un autre. Sauté si Node ou Playwright est absent."""
import pytest

from test_page_navigateur import fabriquer, naviguer, playwright

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
const noter = () => {                                                  // retient ce que chaque graphique écrit, dans l'ordre : sinon un texte caché par une étiquette ne se verrait pas
  const P = CanvasRenderingContext2D.prototype, M = window.__ecrits = new WeakMap();
  for (const f of ['clearRect', 'fillRect', 'fillText']) { const vrai = P[f]; P[f] = function(...a){ vrai.apply(this, a); const cv = this.canvas; if (f === 'clearRect' || !M.has(cv)) M.set(cv, []); if (f === 'clearRect') return;
    const m = this.getTransform(), k = cv.clientWidth / cv.width, texte = f === 'fillText'; let [x, y, w, h] = a;
    if (texte) { w = this.measureText(a[0]).width; h = parseFloat(this.font.match(/([\d.]+)px/)[1]) * .72; x = a[1] - (/center/.test(this.textAlign) ? w / 2 : /right|end/.test(this.textAlign) ? w : 0); y = a[2] - (this.textBaseline === 'middle' ? h / 2 : h); }
    M.get(cv).push({x: texte ? String(a[0]) : null, l: (m.a * x + m.e) * k, r: (m.a * (x + w) + m.e) * k, t: (m.d * y + m.f) * k, b: (m.d * (y + h) + m.f) * k}); }; }
};
const controle = () => {                                               // ce qui dépasse, ce qui défile de travers, les textes superposés ou coupés
  const VOULUS = '.filtres,.agenda,.defile,.t-piste,.g-outils,.t-ctrl,.sem-barres,.sous-onglets,.piste', W = innerWidth, r = new Set(), styles = new Map();   // VOULUS : ce qui défile de côté exprès
  const racine = document.querySelector('.t-focus') || [...document.querySelectorAll('dialog[open]')].pop() || document.body, st = el => styles.get(el) || (styles.set(el, getComputedStyle(el)), styles.get(el));
  const nom = el => (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : el.tagName.toLowerCase()) + (el.id ? '#' + el.id : '');
  const vu = el => el.checkVisibility({opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true}), monter = (el, f) => { for (let e = el; e; e = e === racine ? null : e.parentElement) if (f(e)) return e; return null; };
  const tous = [...racine.querySelectorAll('*')].filter(el => !el.ownerSVGElement && el.getClientRects().length && vu(el));
  for (const el of tous) { const b = el.getBoundingClientRect(); if (b.width < 1 || b.height < 1 || (b.right <= W + 1 && b.left >= -1) || monter(el, e => e.matches(VOULUS))) continue;
    if (!monter(el.parentElement, e => { const k = e.getBoundingClientRect(); return st(e).overflowX === 'hidden' && k.right <= W + 1 && k.left >= -1; })) r.add(`hors de l'écran : ${nom(el)}`); }
  for (const el of [racine, ...tous]) if (/auto|scroll/.test(st(el).overflowX) && el.scrollWidth > el.clientWidth + 1 && !el.matches(VOULUS + ',input,textarea')) r.add(`défile de côté : ${nom(el)}`);
  for (const el of tous) if (/fixed|sticky/.test(st(el).position) && el.textContent.trim() && /^rgba\(.*, 0?\.\d+\)$/.test(st(el).backgroundColor)) r.add(`barre à travers laquelle on lit : ${nom(el)}`);
  const textes = [], w = document.createTreeWalker(racine, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) { const el = n.parentElement; if (!n.data.trim() || /^(script|style|title|option)$/i.test(el.tagName) || !vu(el)) continue; if (/undefined|NaN|Infinity|\[object|\bnull\b/.test(n.data)) r.add(`texte cassé : ${n.data.trim()}`);
    const g = document.createRange(), fixe = monter(el, e => /fixed|sticky/.test(st(e).position)), ligne = i => { g.setStart(n, i); g.setEnd(n, i + 1); return g.getBoundingClientRect(); };
    for (const m of n.data.matchAll(/\S\s(?=[:;?!»€%])|«\s(?=\S)/g)) { const u = ligne(m.index), v = ligne(m.index + 2); if (u.width && v.top - u.top > 4) r.add(`coupé en fin de ligne : ${n.data.slice(Math.max(0, m.index - 14), m.index + 1)} | ${n.data.slice(m.index + 2, m.index + 14)}`); }
    g.selectNodeContents(n);
    for (const q of g.getClientRects()) { const b = {l: q.left, r: q.right, t: q.top, b: q.bottom};
      monter(el, e => { const s = st(e), k = e.getBoundingClientRect(); if (e === document.body) return true; if (s.overflowX !== 'visible') { b.l = Math.max(b.l, k.left); b.r = Math.min(b.r, k.right); } if (s.overflowY !== 'visible') { b.t = Math.max(b.t, k.top); b.b = Math.min(b.b, k.bottom); } });
      if (b.r - b.l < 1 || b.b - b.t < 1) continue; if (q.width - (b.r - b.l) > 2 && !monter(el, e => e.matches(VOULUS))) r.add(`texte coupé : ${n.data.trim()}`);
      const m = (b.t + b.b) / 2, h = Math.min((b.b - b.t) / 2, parseFloat(st(el).fontSize) * .36); textes.push({el, fixe, x: n.data.trim().slice(0, 30), l: b.l, r: b.r, t: m - h, b: m + h}); } }
  const croise = (a, b) => Math.min(a.r, b.r) - Math.max(a.l, b.l) > 2 && Math.min(a.b, b.b) - Math.max(a.t, b.t) > 2;
  textes.forEach((a, i) => { for (const b of textes.slice(i + 1)) if (a.el !== b.el && a.fixe === b.fixe && croise(a, b)) r.add(`textes superposés : ${a.x} / ${b.x}`); });
  for (const z of racine.querySelectorAll('.zone-graphe,.t-graphe')) { if (!vu(z)) continue; const k = z.getBoundingClientRect(), cadre = {l: k.left, r: k.right, t: k.top, b: k.bottom};
    for (const t of textes) if (!z.contains(t.el) && !t.fixe && croise(t, cadre)) r.add(`texte sur un graphique : ${t.x}`); }
  for (const cv of racine.querySelectorAll('canvas')) { const l = vu(cv) && cv.clientWidth ? window.__ecrits.get(cv) || [] : [];
    l.forEach((a, i) => { if (a.x != null) for (const b of l.slice(i + 1)) if (croise(a, b)) r.add(b.x == null ? `graphique, texte caché : ${a.x}` : `graphique, textes superposés : ${a.x} / ${b.x}`); }); }
  return [...r].slice(0, 8);
};
(async () => {
  const url = process.argv[1], b = await chromium.launch(), g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000, R = {vues: 0, defauts: [], erreurs: [], sous: []};
  const visiter = async (largeur, hauteur) => {
    const c = await b.newContext({viewport: {width: largeur, height: hauteur}, isMobile: largeur < 900, hasTouch: largeur < 900}), p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message));
    await c.addInitScript(g => { const Vrai = Date; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(g); } static now(){ return g; } };
      localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); sessionStorage.setItem('intro', '1'); }, g);
    await c.addInitScript(noter); await p.goto(url); await p.waitForFunction(() => CHARGE); await p.addStyleTag({content: '*,*::before,*::after{animation-duration:1ms!important;animation-delay:0s!important;transition-duration:1ms!important}'});
    const voir = async (nom, code, ms = 250) => { try { if (code) await p.evaluate(code); } catch (e) { R.erreurs.push(`${nom} : ${e.message.split('\n')[0]}`); } await p.waitForTimeout(ms); R.vues++;
      for (const x of await p.evaluate(controle)) R.defauts.push(`${largeur} px, ${nom} · ${x}`); }, fermer = async code => { await p.evaluate(code); await p.waitForTimeout(350); };
    for (const o of ['maintenant', 'positions', 'marches']) await voir(o, `ouvrirOnglet("${o}", {anim: false})`, 900);     // le bas de l'onglet Marchés se met en place juste après l'ouverture
    for (const s of ['semaines', 'analyse', 'preuve', 'ecole', 'bilan']) await voir('résultats ' + s, `ouvrirOnglet("resultats", {anim: false}); ouvrirSous("${s}")`);
    R.sous.push(await p.evaluate(() => { const z = document.querySelector('#sousOnglets'); return z.scrollWidth - z.clientWidth; }));
    await voir('fiche', 'ouvrirMarche("GC=F", "4h")', 500);
    for (const [n, code] of [['feu vert', 'ouvrirFeu("GC=F", "1h")'], ['calculatrice', 'ouvrirCalculatrice()'], ['réglages', 'ouvrirReglages()'], ['pourquoi sortir', 'pourquoiSortie()'], ['bienvenue', 'bienvenue()'], ['notifications', 'ouvrirPush()'], ['leçon', 'ouvrirEcole(0)']]) await voir(n, code);
    await voir('courbe d’un trade', 'avecCourbe(JOURNAL.filter(j => j.fin && j.stop != null).pop(), ouvrirCourbe)', 500); await voir('film d’un trade', 'ouvrirCine(COURBE_VUE); CI.p = .99', 700); await fermer('fermerCine()');
    await voir('film, stop tout près', '{ const o = COURBE_VUE; ouvrirCine({...o, stop: o.entree - o.sens * (Math.max(...o.c) - Math.min(...o.c)) * .02}); CI.p = .99; }', 700); await fermer('fermerCine()');
    await fermer('fermerFeuille()'); await voir('recherche', 'ouvrirRecherche()'); await fermer('$("#palette").close()');
    await voir('salle', 'ouvrirSalle()', 500); await voir('marché en grand', 'ouvrirFocus("GC=F")', 500); await fermer('fermerSalle()');
    await voir('récap', 'ouvrirRecap()'); await fermer('fermerRecap()'); await voir('veille', 'ouvrirVeille()'); await fermer('fermerVeille()');
    await p.evaluate('ouvrirGuide(vueActif(marche("GC=F"), "1h"))'); for (let i = 1; i < 7; i++) { await voir('pas à pas ' + i, '', 150); await p.evaluate('$("#gSuiv") && $("#gSuiv").click()'); }
    await fermer('guide.open && fermerGuide()'); await voir('position suivie', 'ajouterPosition(depuisJournal(JOURNAL.filter(j => j.stop != null).pop())); ouvrirOnglet("positions", {anim: false})'); await voir('clôture', 'ouvrirCloture(0)');
  };
  await Promise.all([visiter(360, 740), visiter(1280, 800)]); console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def vues(tmp_path_factory):
    return naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("mise_en_page")))


def test_toutes_les_vues_s_ouvrent(vues):
    assert vues["erreurs"] == [] and vues["vues"] == 64


def test_rien_ne_depasse_ni_ne_se_chevauche(vues):
    """Catch : le « marché en grand » de la salle, large de 471 points sur un écran de 390, avec le tableau par-dessus le graphique."""
    assert vues["defauts"] == []


def test_les_onglets_des_resultats_tiennent_sur_l_ecran(vues):
    """Catch : « Bilan » à moitié caché dès qu'on ouvre « Fiabilité » ou « Apprendre » sur un téléphone."""
    assert vues["sous"] == [0, 0]
