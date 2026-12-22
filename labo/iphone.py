"""La vraie page, avec les vraies données que `essai.py` vient de calculer, dans le moteur de l'iPhone (WebKit) : chaque page est ouverte,
les erreurs relevées, et une image imprimée en texte (lignes « @@IMG nom » puis « @@… ») pour être regardée ensuite.
    python iphone.py <dossier du site> <webkit|chromium> <base|outils|sombre>"""
import base64
import json
import os
import sys
import tempfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI.parent / "tests")]
from test_page_navigateur import naviguer                              # noqa: E402

DOSSIER, MOTEUR, PARTIE, IMAGES = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(tempfile.mkdtemp())
VISITE = r"""
const {chromium, devices} = require('playwright');
(async () => {
  const url = process.argv[1], [IMAGES, partie] = %s, theme = partie === 'sombre' ? 'dark' : 'light', b = await chromium.launch(), R = {erreurs: [], pages: []}, g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000;
  {
    const c = await b.newContext({...devices['iPhone 15'], colorScheme: theme}); let ou = 'ouverture';
    await c.addInitScript(g => { const Vrai = Date, dec = g - Vrai.now(); window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(Vrai.now() + dec); } static now(){ return Vrai.now() + dec; } };
      if (!localStorage.getItem('bienvenue')) for (const [k, v] of Object.entries({bienvenue: 1, installMasque: true, capital: 100})) localStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem('intro', '1'); }, g);
    const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(`[${theme} ${ou}] ${e.message}`)); p.on('console', m => m.type() === 'error' && R.erreurs.push(`[${theme} ${ou}] ${m.text()}`));
    p.on('response', x => x.status() >= 400 && R.erreurs.push(`[${theme} ${ou}] ${x.status()} ${x.url()}`));
    await p.goto(url); await p.waitForFunction(() => CHARGE); await p.waitForTimeout(1500); R.agent = await p.evaluate(() => navigator.userAgent);
    const voir = async (nom, entier = true) => { ou = nom;
      if (entier) { const h = await p.evaluate(() => document.documentElement.scrollHeight); for (let y = 0; y < h; y += 450) { await p.evaluate(y => scrollTo(0, y), y); await p.waitForTimeout(60); } await p.evaluate(() => scrollTo(0, 0)); await p.waitForTimeout(700); }
      await p.screenshot({path: `${IMAGES}/${theme}-${nom}.jpg`, type: 'jpeg', quality: 55, scale: 'css', fullPage: entier}); R.pages.push(`${theme}-${nom}`);
      const large = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (large > 0) R.erreurs.push(`[${theme} ${nom}] la page déborde de ${large} px`); };
    const aller = async (nom, code, attente = 1300) => { ou = nom; await p.evaluate(code); await p.waitForTimeout(attente); };
    if (partie !== 'outils') for (const o of ['maintenant', 'positions', 'marches']) { await aller(o, `ouvrirOnglet('${o}', {anim: false})`); await voir(o); }
    for (const s of {base: ['bilan', 'semaines', 'analyse', 'preuve', 'ecole'], sombre: ['semaines'], outils: []}[partie]) { await aller(s, `ouvrirOnglet('resultats', {anim: false}); ouvrirSous('${s}')`); await voir('resultats-' + s); }
    if (partie === 'base') {   // 15 min, 1 h ou 4 h choisi sur « Maintenant » : rien ne change ailleurs, aucun ordre n'y disparaît
      const signaux = () => p.evaluate(() => { ouvrirOnglet('marches', {anim: false}); return [...document.querySelectorAll('#thermique i, #piste i, #marches .tag, #marches .sous')].map(e => e.className + ' ' + e.textContent).join(' | '); }), tout = await signaux(); R.signaux = tout.split(' | ').length;
      for (const tf of ['15m', '1h', '4h']) { await aller('maintenant ' + tf, `ouvrirOnglet('maintenant', {anim: false}); document.querySelector('#echelles [data-tf="${tf}"]').click()`); if (tf === '1h') await voir('maintenant-1h');
        if (await signaux() !== tout) R.erreurs.push(`[${tf}] le choix fait sur « Maintenant » change « Marchés » ou le bandeau`); }
      await aller('maintenant', "ouvrirOnglet('maintenant', {anim: false}); choisirTF('')"); }
    if (partie !== 'base') { await aller('outils', "ouvrirOnglet('outils', {anim: false})", 2000); await voir('outils');
      for (const o of partie === 'outils' ? await p.evaluate(() => OUTILLAGE.map(x => x[0])) : ['radar', 'demande', 'heures']) { await aller(o, `ouvrirOutil('${o}')`, 1800); await voir('outil-' + o); }
      await aller('demande', "ouvrirOutil('demande'); demander('pourquoi j\\'ai pas d\\'ordre ?')", 1800); await voir('reponse'); }
    if (partie !== 'outils') { await aller('fiche', "ouvrirMarche('GC=F')", 2500); await voir('fiche', false); await aller('fiche', 'fermerFeuille()', 900);
    await aller('salle', 'ouvrirSalle()', 3500); await voir('salle', false); await aller('salle', "ouvrirFocus('GC=F')", 2500); await voir('salle-or', false); await aller('salle', 'fermerSalle()', 900);
    await aller('reglages', 'ouvrirReglages()', 1200); await voir('reglages', false); await aller('reglages', 'fermerFeuille()', 900); }
    await c.close();
  }
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""
os.environ["MOTEUR"] = MOTEUR
R = naviguer(VISITE % json.dumps([str(IMAGES), PARTIE]), DOSSIER)
print(f"===== iPhone, moteur {MOTEUR}, {PARTIE} : {R['agent']}")
print("pages :", len(R["pages"]), f"; signaux comparés, à chaque échelle choisie : {R['signaux']}" if "signaux" in R else "", "; erreurs :", json.dumps(R["erreurs"], ensure_ascii=False) if R["erreurs"] else "aucune")
if "--sans-images" not in sys.argv:
    for n in R["pages"]:
        x = base64.b64encode((IMAGES / f"{n}.jpg").read_bytes()).decode()
        print(f"@@IMG {n} {len(x)}")
        for i in range(0, len(x), 4000):
            print("@@" + x[i:i + 4000])
sys.exit(bool(R["erreurs"]))
