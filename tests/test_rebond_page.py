"""Les ordres « rebond » dans l'appli, du soir de l'achat au message de vente : le vrai robot, la vraie page, un vrai navigateur à l'heure de Paris.

Tout se passe en novembre 2026, avec les bougies de test_rebond.py : les textes attendus sont donc écrits en entier. Sauté si Node ou Playwright est absent."""
import copy
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_page_navigateur import fabriquer, naviguer, playwright
from test_rebond import CALME, TROIS_BAISSES, Monde
from trading import calendrier

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

EXAMEN = {"nb_trades": 183, "taux_reussite": .792, "gain_moyen": .379, "perte_moyenne": -.675, "esperance": .16, "profit_factor": 2.14, "proba_esperance_pos": 1.0,
          "proba_recente": 1.0, "annees_testees": 11.1}                 # les vrais chiffres du 24/12/2026, à la place de ceux des faux marchés
INDICES = {"^GSPC": ("S&P 500", "US 500"), "^NDX": ("Nasdaq 100", "US Tech 100"), "^DJI": ("Dow Jones", "US Wall Street 30"), "^RUT": ("Russell 2000", "US Russell 2000")}
A_PART = ("^DJI", "^RUT")                                               # suivis seulement pour les rebonds
VIDE = {"decision": "NEUTRE", "valide": False, "en_attente": False, "presque": False, "stop": None, "tp1": None, "tp2": None, "validation": None}
DATE = re.compile(r'"(\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:\+00:00)?)?)"')


def raconter(suite, passages, nq=(), vix=None, **autres):
    """Le robot, passage après passage : ce qu'il publie sur les indices, et son journal."""
    out = {}
    with pytest.MonkeyPatch.context() as m:
        monde = Monde(m, suite, nq, vix=vix, **autres)
        for quand, nom in passages:
            monde.passage(quand)
            if nom:
                out[nom] = {"quand": quand, "journal": copy.deepcopy(monde.journal), "rebonds": {a["ticker"]: copy.deepcopy(a["echelles"]["rebond"]) for a in monde.avant["actifs"]}}
    return out


def decaler(texte, ecart):
    """Les dates d'un fichier du site, toutes avancées d'autant."""
    def une(m):
        d = dt.datetime.fromisoformat(m[1]) + ecart
        return f'"{d.date().isoformat() if len(m[1]) == 10 else d.isoformat(timespec="seconds" if len(m[1]) in (19, 25) else "minutes")}"'
    return DATE.sub(une, texte)


def indice(modele, ticker, e, ouvert):
    """La fiche d'un indice : celle de l'or, à son prix, sans signal des autres méthodes."""
    a, (nom, capital) = copy.deepcopy(modele), INDICES[ticker]
    k = e["prix"] / a["prix"]
    a.update(ticker=ticker, nom=nom, capital_com=capital, categorie="Indices actions", levier_max=20, prix=e["prix"], atr=a["atr"] * k, mini=[x * k for x in a["mini"]], actus=[], news=0.0,
             raisons=[], alertes=[], decision="NEUTRE", stop=None, tp1=None, tp2=None, validation=None, euro=1.0)
    a["intraday"].update(prix=e["prix"], ouvert=ouvert, heure=e["heure"], prix_ideal=None, reperages=[], timing=None)
    a["echelles"] = {tf: {**x, **VIDE, "prix": e["prix"], "atr": x["atr"] * k} for tf, x in a["echelles"].items()}
    if ticker in A_PART:                                               # ce que rend site.indice_a_rebond : ni échelles, ni score, ni votes
        a = {k: a[k] for k in ("ticker", "nom", "categorie", "capital_com", "levier_max", "prix", "atr", "decision", "intraday", "euro", "raisons", "alertes", "actus", "validation", "v1h")} | {"echelles": {}, "votes": [], "comment": ""}
    a["echelles"]["rebond"] = {**e, "validation": {**e["validation"], **EXAMEN} if e["validation"] else None}
    return a


def ecrire(site, nom, s, garder=()):
    """Les fichiers du site à cet instant de l'histoire, dans scenes/<nom>/."""
    lire = lambda f: (site / f).read_text(encoding="utf-8")
    quand = dt.datetime.fromisoformat(s["quand"])
    ecart = quand - dt.datetime.fromisoformat(json.loads(lire("signaux.json"))["genere_le"]).replace(tzinfo=None)
    D, J, V, R = (json.loads(decaler(lire(f), ecart)) for f in ("signaux.json", "journal.json", "version.json", "rapport.json"))
    modele = next(a for a in D["actifs"] if a["ticker"] == "GC=F")
    seance = dt.time(14, 30) <= quand.time() < dt.time(21) and quand.weekday() < 5
    nouveaux = [indice(modele, t, e, seance) for t, e in s["rebonds"].items()]
    if "GC=F" not in garder:                                           # l'ordre en cours sur l'or : gardé seulement dans la scène qui en a besoin
        J = [j for j in J if j["resultat"] != "en_cours"]
        for e in modele["echelles"].values():                          # calme sur toutes ses échelles : ses faux signaux changent avec l'heure à laquelle l'essai tourne
            e.update(VIDE)
    D["actifs"] += [a for a in nouveaux if a["ticker"] not in A_PART]
    D["rebonds"] = [a for a in nouveaux if a["ticker"] in A_PART]
    D.update(feries=calendrier.feries(quand.replace(tzinfo=dt.timezone.utc)), calendrier={"ok": True, "prochaines": [], "blocage": None})
    R["lignes"] = [*R["lignes"], {"nom": "Rebonds : S&P 500, Nasdaq 100, Dow Jones, Russell 2000", "tf": "rebond", "sens": 1, "valide": True, "regle": "achat après 3 séances de baisse", "sortie": "", "gain_sortie": 0.0, "n": EXAMEN["nb_trades"],
                                  "reussite": EXAMEN["taux_reussite"], "esperance_r": EXAMEN["esperance"], "profit_factor": EXAMEN["profit_factor"]}]
    d = site / "scenes" / nom
    (d / "graphes").mkdir(parents=True)
    for f, x in {"signaux": D, "journal": J + s["journal"], "version": V, "rapport": R}.items():
        (d / f"{f}.json").write_text(json.dumps(x), encoding="utf-8")
    for f in (site / "graphes").glob("*.json"):
        G = json.loads(f.read_text(encoding="utf-8"))
        for g in G.values():
            g["t"][0] += round(ecart.total_seconds() / 60)
        (d / "graphes" / f.name).write_text(json.dumps(G), encoding="utf-8")
        if f.stem == "GC_F":
            for a in nouveaux:                                         # le dessin de l'or, à son prix et dix fois plus calme : le stop reste loin
                H = {tf: {c: [x and round(a["prix"] * (1 + .1 * (x / g["cours"][-1] - 1)), 2) for x in v] if c in ("o", "h", "l", "cours", "mm50", "mm200") else v for c, v in g.items()} for tf, g in G.items()}
                (d / "graphes" / (re.sub(r"[^A-Za-z0-9-]", "_", a["ticker"]) + ".json")).write_text(json.dumps(H), encoding="utf-8")
    return {"quand": s["quand"], "D": D, "J": J + s["journal"]}


@pytest.fixture(scope="module")
def histoire(tmp_path_factory):
    """Le site et ses scènes : le S&P 500 baisse trois séances de suite, l'ordre part le jeudi soir, la vente vient le vendredi soir."""
    site = fabriquer(tmp_path_factory.mktemp("rebond"))
    H = raconter(TROIS_BAISSES + [.8], [("2026-11-19 20:50", "avant"), ("2026-11-19 21:06", None), ("2026-11-19 21:08", "soir"), ("2026-11-20 08:00", "matin"), ("2026-11-20 14:46", "seance"),
                                        ("2026-11-20 21:06", None), ("2026-11-20 21:08", "vente"), ("2026-11-23 16:00", "apres")])
    H["avec_l_or"] = H["soir"]
    H["sans_peur"] = raconter(TROIS_BAISSES + [.8], [("2026-11-19 21:10", None), ("2026-11-19 21:12", "sans_peur")], vix={"2026-11-19": 16})["sans_peur"]      # trois baisses, mais le VIX reste calme
    H["deux"] = raconter(TROIS_BAISSES + [.8], [("2026-11-19 21:06", None), ("2026-11-19 21:08", "deux")], TROIS_BAISSES + [.8])["deux"]
    H["dow"] = raconter([], [("2026-11-19 21:08", None), ("2026-11-19 21:10", "dow")], dow=TROIS_BAISSES + [.8])["dow"]                              # seul le Dow Jones baisse
    return site, {nom: ecrire(site, nom, s, ("GC=F",) if nom == "avec_l_or" else ()) for nom, s in H.items()}


VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], HEURES = /*HEURES*/, R = {erreurs: []}, b = await chromium.launch(); let S = 'avant';
  const c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, serviceWorkers: 'block', timezoneId: 'Europe/Paris', locale: 'fr-FR'});
  await c.route(/\/(signaux|journal|version|rapport)\.json|\/graphes\//, r => r.continue({url: url + 'scenes/' + S + '/' + new URL(r.request().url()).pathname.replace('/appli/', '')}));
  await c.addInitScript(g => { const Vrai = Date; window.__heure = g; window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(__heure); } static now(){ return __heure; } };
    for (const [k, v] of Object.entries({bienvenue: 1, installMasque: true})) if (!localStorage.getItem(k)) localStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem('intro', '1');
    window.att = ms => new Promise(r => setTimeout(r, ms)); const plat = t => t.replace(/\s+/g, ' ').trim();   // un chiffre qui roule se lit dans son étiquette
    window.texte = s => { const e = typeof s === 'string' ? document.querySelector(s) : s; if (!e) return null; const o = [...e.querySelectorAll('x-odo')].map(x => [x, x.innerText]); return plat(o.reduce((t, [x, l]) => t.replace(l, x.getAttribute('aria-label')), e.innerText)); }; window.textes = s => [...document.querySelectorAll(s)].map(texte);
    window.vu = s => { const e = document.querySelector(s); return !!e && e.getClientRects().length > 0; }; }, HEURES.avant);
  const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(S + ' : ' + e.message)); p.on('console', m => m.type() === 'error' && R.erreurs.push(S + ' : ' + m.text() + ' ' + (m.location().url || '')));
  const att = ms => p.waitForTimeout(ms), f = async (nom, code, x) => { let v; try { v = await p.evaluate(code, x); } catch(e) { v = 'ERREUR ' + e.message.split('\n')[0]; } (R[S] = R[S] || {})[nom] = v; };
  const scene = async nom => { S = nom; await p.evaluate(async h => { __heure = h; await verifier(); }, HEURES[nom]); await att(500); };
  await p.goto(url); await p.waitForFunction(() => typeof CHARGE !== 'undefined' && CHARGE); await att(600);
  /*VISITE*/
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""

ETAPES = r"""
  const accueil = () => f('accueil', () => ({hero: texte('#hero'), titre: texte('#hero h1'), sur: texte('#hero .eyebrow'), detail: texte('#hero .detail'), chiffres: textes('#hero .chiffres > div'),
    boutons: [...document.querySelectorAll('#hero .actions [data-tf]')].map(b => [b.textContent, b.dataset.tf]), ordres: [...document.querySelectorAll('#ordres .carte.ordre')].map(c => c.dataset.cle), nombre: document.querySelector('#nOrdres').textContent}));
  await accueil();
  await scene('soir'); await accueil();
  await f('carte', () => { const c = document.querySelector('#ordres .carte.ordre'); c.querySelectorAll('details').forEach(d => d.open = true); return {haut: texte(c.querySelector('.haut')), anneau: c.querySelector('.anneau').title, grille: [...c.querySelectorAll('.grille > *')].map(texte),
    bas: texte(c.querySelector('.bas')), etapes: [...c.querySelectorAll('.etapes li')].map(texte), prix: texte(c.querySelector('.etapes + .sous-note')), pourquoi: [...c.querySelectorAll('.pourquoi li')].map(texte)}; });
  await f('echelle', () => { choisirTF('4h'); const r = [texte('#asideOrdres'), [...document.querySelectorAll('#ordres .carte.ordre')].map(c => c.dataset.cle)]; choisirTF(''); return [...r, texte('#asideOrdres')]; });
  const enCours = () => f('en_cours', () => { const c = document.querySelector('#enCours .cockpit'); if (!c) return null; c.querySelector('details').open = true; return {tout: texte(c), chances: !!c.querySelector('.ck-c')}; });
  await enCours();
  await f('marches', () => { ouvrirOnglet('marches', {anim: false}); const l = texte('#marches [data-marche="^GSPC"]'); choisirTF('4h'); const a = marche('^GSPC'), r = [etatMarche(a, '4h').txt, etatMarche(marche('GC=F'), '4h').txt]; choisirTF(''); ouvrirOnglet('maintenant', {anim: false}); return [l, ...r]; });
  const fiche = (nom, t, tf) => f(nom, async ([t, tf]) => { ouvrirMarche(t, tf); await att(700); const r = {echelle: texte('#tfsFiche .on'), cartes: [...document.querySelectorAll('#feuilleCorps .carte.ordre')].map(c => c.dataset.cle), entrer: document.querySelector('#feuilleCorps [data-feu]').dataset.tf,
      niveaux: ((GRAPHES_OUTILS.fiche.d || {}).niveaux || []).map(n => [n.label, prix(n.y).replace(/\s/g, " ")]), bougies: ((GRAPHES_OUTILS.fiche.d || {}).c || []).length > 20, lecture: textes('#feuilleCorps .defile table.t tr').slice(1)}; fermerFeuille(); await att(400); return r; }, [t, tf]);
  await fiche('fiche', '^GSPC'); await fiche('fiche_4h', '^GSPC', '4h'); await fiche('fiche_nasdaq', '^NDX'); await fiche('fiche_or', 'GC=F');
  await f('salle', async () => { ouvrirSalle('^GSPC'); await att(900); const p = document.querySelector('#tPiste [data-t="^GSPC"]'), r = {premier: LISTE_SALLE[0].ticker, page: texte(p), bouton: (p.querySelector('[data-guide]') || {dataset: {}}).dataset.tf};
    ouvrirFocus('^GSPC'); await att(700); Object.assign(r, {focus: texte('#tFocus .t-prix'), lignes: textes('#tFocus .f-ligne'), ordre: (document.querySelector('#tFocus [data-guide]') || {dataset: {}}).dataset.tf, niveaux: ((GF.d || {}).niveaux || []).map(n => n.label)});
    ouvrirFocus('^NDX'); await att(300); r.calme = [texte('#tFocus .t-prix'), !!document.querySelector('#tFocus [data-guide]')]; fermerFocus(); fermerSalle(); await att(400); return r; });
  await scene('sans_peur'); await accueil(); await fiche('fiche', '^GSPC');
  await scene('matin'); await accueil();
  await scene('avec_l_or'); await accueil();
  await f('annonces', () => { document.querySelector('#toasts').innerHTML = ''; choisirTF('4h'); store.set('vus3', []); surveillerNouveaux(); choisirTF(''); return textes('#toasts .toast span'); });
  await scene('seance'); await accueil(); await enCours(); await f('deja', () => textes('#joues .ligne .sous')); await fiche('fiche', '^GSPC');
  await f('bientot_vendu', () => { const j = EN_COURS.find(j => j.tf === 'rebond'); j.sortie_vue = 1; const t = noteSortie(j); delete j.sortie_vue; const d = document.createElement('div'); d.innerHTML = t; return d.textContent; });
  const pousser = async s => { await p.locator(s).first().click({timeout: 1500}).catch(() => R.erreurs.push(S + ' : rien à toucher, ' + s)); await att(500); };
  await scene('vente'); await accueil();
  await pousser('#hero [data-pourquoi-sortie]'); await f('pourquoi', () => [texte('#feuilleTete'), texte('#feuilleCorps')]); await p.evaluate(() => fermerFeuille()); await att(400);
  await pousser('#hero [data-fermer-pas]'); await f('fermer', () => [texte('#feuilleTete'), textes('#feuilleCorps .etapes li')]); await p.evaluate(() => fermerFeuille()); await att(400);
  await f('sans_rebond', () => { const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop), m = j.motif; j.motif = '3 séances sans rebond'; hero(); const t = texte('#hero .detail'); j.motif = m; hero(); return t; });
  await f('a_cote_d_un_ordre', () => { const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop), fin = j.fin, a = marche('GC=F'), e = a.echelles['1h'], g = {...e}, v = {proba_esperance_pos: .98, nb_trades: 60, taux_reussite: .55, profit_factor: 2, annees_testees: 2, valide: true, motifs: []};
    Object.assign(e, {decision: 'ACHAT', valide: true, stop: e.prix * .99, tp1: e.prix * 1.01, tp2: e.prix * 1.02, risque: .01, alertes: [], validation: v}); VUES.delete(a); const r = [], voir = () => { hero(); r.push(texte('#hero h1')); };
    voir(); j.fin = new Date(Date.now() - 7 * 3600000).toISOString(); voir(); r.push(texte('#hero .aussi')); const d = REPONSES.que_faire({}), x = document.createElement('div'); for (const h of [d.h, d.p]) { x.innerHTML = h; r.push(x.textContent); } a.echelles['1h'] = g; VUES.delete(a); voir(); j.fin = fin; hero(); return r; });
  await scene('apres'); await accueil();
  await f('plus_tard', () => { const h = __heure, r = [2, 4, 4.5].map(j => { __heure = h + j * 86400000; hero(); return texte('#hero h1'); }); __heure = h; hero(); return r; });
  await f('autre_ordre', () => { const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop), o = {...j}; Object.assign(j, {tf: '1h', ferme_avant: null, fin: new Date(Date.now() - 20 * 3600000).toISOString()}); hero(); const r = texte('#hero h1'); Object.assign(j, o); hero(); return r; });
  await pousser('#hero [data-sortie-vue]'); await f('fini', () => texte('#hero h1'));
"""

ETAPES_SUITE = r"""
  const position = nom => f(nom || 'position', () => { ouvrirOnglet('positions', {anim: false}); const c = document.querySelector('#positions .pos'); return c && {meta: texte(c.querySelector('.meta')), note: texte(c.querySelector('.note')), bornes: texte(c.querySelector('.bornes')),
    pas: !!c.querySelector('[data-fermer-pas]')}; });
  await p.evaluate(() => { window.__notifs = []; window.__cachee = false; window.Notification = class { constructor(t, o){ __notifs.push([t, o.body]); } static get permission(){ return 'granted'; } };
    Object.defineProperty(document, 'hidden', {configurable: true, get: () => __cachee}); window.prevenir = (cle, fn) => { store.set(cle, []); __cachee = true; fn(); __cachee = false; return __notifs.splice(0); }; });
  await scene('soir');
  await f('annonce', () => { const r = [textes('#toasts .toast span'), prevenir('vus3', surveillerNouveaux)]; choisirTF('4h'); prevenir('vus3', surveillerNouveaux); [...document.querySelectorAll('#toasts .toast button')].pop().click(); r.push(TF); choisirTF(''); return r; });
  await f('point', () => { rendrePoint(); return texte('#point'); });
  await f('energie', () => { const e0 = energie; energie = () => ({part: 1.3, jour: "aujourd'hui"}); const r = ['^GSPC', 'GC=F'].map(t => { const d = document.createElement('div'); d.innerHTML = htmlEnergie(marche(t)); return texte(d); }); energie = e0; return r; });
  await f('controles', () => { const lire = (t, tf) => verifications(t, tf).map(x => [x.e, x.t, x.d.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ')]), chercher = m => lire('^GSPC', 'rebond').find(x => m.test(x[1])), r = {seul: lire('^GSPC', 'rebond'), en_1h: lire('^GSPC', '1h')[0]};
    const {calendrier, feries, liens} = DATA, v = vueActif(marche('^GSPC'), 'rebond'), pos = {id: 'x', ticker: '^GSPC', nom: 'S&P 500', tf: 'rebond', sens: 1, entree: 7300, stop: 7200, tp: 7400, qte: .5, date: new Date().toISOString()}, nq = {...pos, ticker: '^NDX', nom: 'Nasdaq 100'};
    DATA.calendrier = {ok: true, prochaines: [{nom: 'Inflation américaine', date: new Date(Date.now() + 30 * 60000).toISOString()}]}; r.annonce = chercher(/annonce/); DATA.calendrier = calendrier;
    DATA.feries = {...feries, aujourdhui: {nom: 'Thanksgiving', ferme: true}}; r.ferie = chercher(/férié/); DATA.feries = feries;
    DATA.liens = {t: ['^GSPC', '^NDX'], c: [[100, 95], [95, 100]]}; const double = l => { store.set('positions', l); return chercher(/pari|doublon|Mise/); };
    r.meme_marche = double([pos]); r.autre_indice = double([{...nq, tf: '1h'}]); const risque = v.risque; r.rebond_entier = double([nq]); v.risque = .005; r.rebond_partage = double([nq]); v.risque = risque; DATA.liens = liens; store.set('positions', []); return r; });
  await f('feu', async () => { ouvrirFeu('^GSPC', 'rebond'); await att(500); const r = [texte('#feuilleTete'), texte('.feu h4'), [...document.querySelectorAll('.ctl small')].map(x => [...x.childNodes].length)]; fermerFeuille(); await att(400); return r; });
  await f('guide', async () => { document.querySelector('#hero [data-guide]').click(); await att(300); const r = []; for (let i = 0; i < 6; i++) { r.push(texte('#gCorps')); document.querySelector('#gSuiv').click(); await att(60); }
    r.push(texte('#gCorps')); document.querySelector('#gSuiv').click(); for (let i = 0; i < 80 && ONGLET !== 'positions'; i++) await att(100); const l = mesPositions().map(p => [p.ticker, p.tf]); store.set('positions', []); return {textes: r, positions: l, onglet: ONGLET}; });
  await f('pris', () => { ouvrirOnglet('maintenant', {anim: false}); document.querySelector('#ordres [data-prendre]').click(); return mesPositions().map(p => [p.ticker, p.tf, p.entree, p.stop, p.tp]); });
  await position(); await f('conseils', () => { const d = document.querySelector('#listePasses').closest('details'); if (d) d.open = true; return textes('#listePasses .passe'); });
  await f('film', async () => { ouvrirCine(courbeJournal(EN_COURS.find(j => j.tf === 'rebond'))); await att(100); const r = [CI.a, CI.o.t.length - 1]; CI.p = 1; finCine(); r.push(texte('#ciVerdict')); fermerCine(); await att(300); return r; });
  await scene('matin'); await p.evaluate(() => { ouvrirOnglet('maintenant', {anim: false}); document.querySelector('#hero [data-guide]').click(); });
  await scene('seance'); await f('guide_perime', async () => { const t = texte('.g-perime'); fermerGuide(); await att(300); return t; }); await f('trop_tard', () => { const x = verifications('^GSPC', 'rebond')[0]; return [x.e, x.t, x.d.replace(/\s+/g, ' ')]; });
  await f('faiblit', () => { const j = EN_COURS.find(j => j.tf === 'rebond'); j.sortie_vue = 1; const t = etatPosition(mesPositions()[0]).msg; delete j.sortie_vue; return t.replace(/<[^>]+>/g, ''); });
  await scene('vente'); await f('annonce', () => [prevenir('sortiesNotif', surveillerSorties), textes('#toasts .toast span').filter(t => /Sors/.test(t))]); await position();
  const voir = async sous => p.evaluate(s => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous(s); }, sous).then(() => att(300));
  await voir('bilan'); await f('bilan', () => ({ligne: texte('#perfListe .ligne'), etat: document.querySelector('#perfListe .res').className, chiffres: textes('#perf .kpis > div')}));
  await f('courbe', async () => { document.querySelector('#perfListe .ligne').click(); await att(600); const r = [texte('#feuilleTete'), grapheFeuille[grapheFeuille.length - 1].d.niveaux.map(n => n.label), textes('#feuilleCorps .kpis > div')]; fermerFeuille(); await att(400); return r; });
  await voir('semaines'); await f('semaine', () => textes('#perfSem .ligne .sous')); await f('coupees', () => [...document.querySelectorAll('.sem-d')].filter(d => d.scrollWidth > d.clientWidth).map(d => d.textContent));
  await f('semaine_choisie', () => { const b = [...document.querySelectorAll('.sem-b')], avant = SEM.cle; b[0].click(); const choisie = SEM.cle; majSemaines(); return [b.length > 1, choisie !== avant, SEM.cle === choisie]; });
  await voir('analyse'); await f('analyse', () => [textes('#perfAnalyse .pro-barre > span'), textes('#perfAnalyse .pro-grille > div').pop()]);
  await voir('preuve'); await f('rapport', () => { document.querySelector('#rapport details').open = true; return textes('#rapport table.t tr').filter(t => /Nasdaq/.test(t)); });
  await f('recap', () => { const s = perfParSemaine().find(s => s.ordres.some(o => o.tf === 'rebond')), o = s.ordres.find(o => o.tf === 'rebond'), or = {...s.ordres.find(o => o.tf !== 'rebond') || ordresFinis()[0]}, lire = l => scenesRecap({...s, ordres: l}).map(x => { const d = document.createElement('div'); d.innerHTML = typo(x.h); return texte(d); });
    return {gagne: lire([o]), rate: lire([{...o, r: -.4}]), or_sorti: lire([{...or, resultat: 'sorti', r: -.4}]), or_stop: lire([{...or, resultat: 'perdu', r: -1}])}; });
  await f('film_fini', async () => { const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop), r = []; for (const x of [j, {...j, r: -.4}]) { ouvrirCine(courbeJournal(x)); await att(100); CI.p = 1; finCine(); r.push(texte('#ciVerdict')); fermerCine(); await att(300); } return r; });
  await f('fermee', async () => { ouvrirOnglet('maintenant', {anim: false}); const r = [texte('#hero h1'), texte('#hero .reste')]; ouvrirCloture(0); await att(200); document.querySelector('#sTard').click(); await att(400); return [...r, texte('#hero h1'), mesPositions().length]; });
"""


ETAPES_OUTILS = r"""
  const outil = n => p.evaluate(n => ouvrirOutil(n), n).then(() => p.waitForFunction(n => OUTIL === n && document.querySelector(`[data-outil="${n}"]`).textContent.trim().length > 60, n, {timeout: 8000})).then(() => att(600));
  const demande = (nom, q) => f(nom, q => { demander(q); return {h: document.querySelector('#dmR h3').textContent.replace(/\s+/g, ' ').trim(), txt: texte('#dmR .dm-txt'), v: texte('#dmR .dm-v'), note: texte('#dmR .dm-n'), boutons: [...document.querySelectorAll('#dmR .actions button')].map(b => [b.textContent.replace(/\s+/g, ' '), b.dataset.tf || null]), suites: textes('#dmR .dm-s button')}; }, q);
  const rebonds = () => f('radar', () => [textes('#raRebonds .ra-lg'), [...document.querySelectorAll('#raRebonds .ra-lg')].map(b => b.querySelectorAll('i.ok').length), texte('#raRebonds .sous-note')]);
  await outil('radar'); await rebonds(); await outil('demande');
  await demande('rebond', 'y a un rebond ?'); await demande('pas_ordre', "pourquoi pas d'ordre sur le s&p ?"); await demande('or', "pourquoi pas d'ordre sur l'or ?"); await demande('mot', "c'est quoi un rebond ?");
  await demande('vix', "c'est quoi le vix ?"); await demande('confirmation', "c'est quoi une confirmation ?");
  await scene('sans_peur');
  await demande('rebond', 'y a un rebond ?'); await demande('pas_ordre', "pourquoi pas d'ordre sur le s&p ?"); await demande('vix', "c'est quoi le vix ?"); await outil('radar'); await rebonds();
  await p.evaluate(() => { for (const t of ['^GSPC', '^NDX', '^DJI', '^RUT']) { const a = marche(t); Object.assign(a.echelles.rebond, {peur: null, confirme: false}); VUES.delete(a); } }); await outil('demande'); await demande('inconnue', 'y a un rebond ?'); await demande('vix_inconnu', "c'est quoi le vix ?");
  await f('radar_inconnu', () => { const d = document.createElement('div'); d.innerHTML = htmlRebonds(); return d.querySelector('.sous-note').textContent; });
  await scene('soir');
  await demande('que_faire', 'je fais quoi ?'); await demande('pas_ordre', "pourquoi j'ai pas d'ordre ?"); await demande('rebond', 'y a un rebond ?'); await demande('acheter', 'je peux acheter le s&p ?'); await demande('vendre', 'je peux vendre le s&p ?');
  await demande('quantite', 'quelle quantité pour le s&p ?'); await demande('ouvert', 'le s&p est ouvert ?'); await demande('ouvert_nasdaq', 'le nasdaq est ouvert ?'); await demande('mot', "c'est quoi un rebond ?");
  await outil('radar'); await rebonds(); await outil('demande');
  await scene('seance');
  await demande('que_faire', 'je fais quoi ?'); await demande('mon_trade', 'où en est mon trade ?'); await demande('sortir', 'je sors ou pas ?'); await demande('rebond', 'y a un rebond ?'); await demande('duree', 'combien de temps dure un rebond ?');
  await p.evaluate(() => { EN_COURS.find(j => j.tf === 'rebond').sortie_vue = 1; }); await demande('faiblit', 'je sors ou pas ?'); await p.evaluate(() => { delete EN_COURS.find(j => j.tf === 'rebond').sortie_vue; });
  await p.evaluate(() => { const j = EN_COURS.find(j => j.tf === 'rebond'); store.set('positions', [{id: 'x', ticker: j.ticker, nom: 'S&P 500', tf: 'rebond', sens: 1, entree: j.prix, stop: j.stop, tp: j.tp2, qte: .5, date: j.date}]); }); await demande('note', 'où en est mon trade ?'); await p.evaluate(() => store.set('positions', []));
  await scene('vente'); await demande('que_faire', 'je fais quoi ?'); await demande('sortir', 'je sors ou pas ?');
  await scene('apres'); await demande('mon_trade', 'où en est mon trade ?');
  const oubliee = async (nom, plus) => { await p.evaluate(plus => { const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop); store.set('sortiesVues', [cleOrdre(j)]); store.set('positions', [{id: 'x', ticker: j.ticker, nom: 'S&P 500', tf: 'rebond', sens: 1, entree: j.prix, stop: j.stop, tp: j.tp2, qte: .5, date: j.date, ...plus}]); }, plus);
    await demande(nom, 'je sors ou pas ?'); await p.evaluate(() => { store.set('sortiesVues', []); store.set('positions', []); }); };
  await oubliee('vente_oubliee', {}); await oubliee('stop_touche', {stop: 9e5});
  await p.evaluate(() => { window.__j = JOURNAL; const j = JOURNAL.find(j => j.tf === 'rebond' && j.stop); JOURNAL = [...JOURNAL, {...j, ticker: '^NDX'}, {...j, ticker: '^NDX', date: j.date.replace('-19T', '-18T')}]; }); await demande('duree', 'combien de temps dure un trade ?'); await p.evaluate(() => { JOURNAL = __j; });
  await scene('deux'); await p.evaluate(() => ouvrirOnglet('maintenant', {anim: false}));
  await f('accueil', () => ({titre: texte('#hero h1'), hero: texte('#hero'), ordres: [...document.querySelectorAll('#ordres .carte.ordre')].map(c => { c.querySelectorAll('details').forEach(d => d.open = true); return [c.dataset.cle, texte(c.querySelector('.grille')), texte(c.querySelector('.etapes'))]; })}));
  await outil('demande'); await demande('que_faire', 'je fais quoi ?');
  await scene('dow'); await p.evaluate(() => ouvrirOnglet('maintenant', {anim: false}));
  await f('accueil', () => ({titre: texte('#hero h1'), hero: texte('#hero'), ordres: [...document.querySelectorAll('#ordres .carte.ordre')].map(c => { c.querySelectorAll('details').forEach(d => d.open = true); return [c.dataset.cle, texte(c)]; }), en_cours: textes('#enCours .cockpit')}));
  for (const [nom, t] of [['fiche_dow', '^DJI'], ['fiche_russell', '^RUT']]) await f(nom, async t => { ouvrirMarche(t); await att(700); const r = {tout: texte('#feuilleTete') + ' ' + texte('#feuilleCorps'), cartes: [...document.querySelectorAll('#feuilleCorps .carte.ordre')].map(c => c.dataset.cle), echelles: textes('#tfsFiche button'),
    entrer: document.querySelector('#feuilleCorps [data-feu]').dataset.tf, bougies: ((GRAPHES_OUTILS.fiche.d || {}).c || []).length, lignes: textes('#feuilleCorps .defile table.t tr').slice(1)}; ouvrirMarche(t, '1d'); await att(400); r.jour = ((GRAPHES_OUTILS.fiche.d || {}).c || []).length; fermerFeuille(); await att(400);
    ouvrirFeu(t, 'rebond'); await att(400); r.feu = texte('.feu h4'); fermerFeuille(); await att(400); return r; }, t);
  await f('a_part', () => { ouvrirOnglet('marches', {anim: false}); const d = document.querySelector('#marches'), r = {marches: [...d.querySelectorAll('[data-marche]')].map(b => b.dataset.marche), radar: pourRadar('').map(x => x.a.ticker), pris: verifications('^DJI', 'rebond').map(x => x.t)};
    ouvrirRecherche(); document.querySelector('#paletteTexte').value = 'dow'; filtrerPalette(); r.recherche = [...document.querySelectorAll('#paletteRes [data-pal]')].map(b => b.dataset.pal); document.querySelector('#palette').close(); return r; });
  await outil('demande'); await demande('que_faire', 'je fais quoi ?'); await demande('acheter_dow', 'je peux acheter le dow jones ?');
  for (const [i, q] of ['pourquoi pas d\'ordre sur le russell ?', 'le russell 2000 monte ?', 'quand est-ce que le russell 2000 bouge le plus ?', 'quel mois le russell 2000 monte le plus ?', 'quelles actus sur le russell 2000 ?', 'le russell 2000 ça vaut combien ?', 'le russell 2000 c\'est ouvert ?', 'qui bouge avec le russell 2000 ?', 'quelle quantité pour le russell 2000 ?'].entries()) await demande('russell_' + i, q);
  await f('suites', () => textes('#dmR [data-demande]'));
"""


def si_stop(o, mise=100, levier=20):
    """Ce que perd une mise de 100 € si le stop est touché, sans les frais ; et ce que rapporte d'habitude un rebond gagné."""
    perte = mise * levier * (o["prix"] - o["stop"]) / o["prix"]
    return f"{round(perte)} €", f"{round(perte * .38)} €"


def fr(x, decimales=2):
    """Un prix comme la page l'écrit : « 5 812,34 »."""
    t = f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return t.rstrip("0").rstrip(",") if "," in t else t


def plat(notifs):
    """Les messages du téléphone, avec des espaces ordinaires."""
    return [[re.sub(r"\s", " ", x) for x in n] for n in notifs]


@pytest.fixture(scope="module")
def visites(histoire):
    """Trois visites en même temps, chacune avec son navigateur : la page Maintenant et les marchés ; tout ce qui suit l'ordre ; les outils."""
    site, scenes = histoire
    heures = {n: int(dt.datetime.fromisoformat(s["quand"] + "+00:00").timestamp() * 1000) + 60000 for n, s in scenes.items()}
    with ThreadPoolExecutor() as en_meme_temps:
        return list(en_meme_temps.map(lambda etapes: naviguer(VISITE.replace("/*HEURES*/", json.dumps(heures)).replace("/*VISITE*/", etapes), site), (ETAPES, ETAPES_SUITE, ETAPES_OUTILS)))


@pytest.fixture(scope="module")
def visite(visites):
    return visites[0]


@pytest.fixture(scope="module")
def suite(visites):
    return visites[1]


@pytest.fixture(scope="module")
def outils(visites):
    return visites[2]


@pytest.fixture(scope="module")
def ordre(histoire):
    """L'ordre du jeudi soir, tel que le robot l'a publié."""
    return next(j for j in histoire[1]["soir"]["J"] if j["tf"] == "rebond" and j["vers"] == "ACHAT")


def test_aucune_erreur(visite, suite, outils):
    assert visite["erreurs"] == [] and suite["erreurs"] == [] and outils["erreurs"] == []


@pytest.fixture(scope="module")
def vendu(histoire):
    """Le même ordre, une fois vendu le vendredi soir."""
    return next(j for j in histoire[1]["vente"]["J"] if j["tf"] == "rebond" and j["vers"] == "ACHAT")


# ---------- la page Maintenant ----------
def test_sans_rebond_la_page_reste_la_meme(visite):
    a = visite["avant"]["accueil"]
    assert (a["titre"], a["ordres"], a["nombre"]) == ("Rien à faire", [], "0")


def test_le_soir_l_ordre_est_en_haut_de_l_ecran(visite, ordre):
    """Catch : Wall Street est fermée à 22 h, l'appli aurait dit « Marché fermé, prépare un ordre en attente » : il se passe tout de suite."""
    a = visite["soir"]["accueil"]
    assert (a["sur"], a["titre"], a["nombre"]) == ("MAINTENANT · REBOND", "Achète le S&P 500", "1")
    assert a["detail"].startswith("Sur Capital.com : « US 500 », puis Acheter. Exemple avec une mise de 100 €. Écrire ma mise")
    assert "À passer le plus tôt possible, avant demain 15 h 30. Si Capital.com affiche « marché fermé » (petite pause le soir), attends la réouverture : l'ordre reste valable." in a["hero"]
    assert a["chiffres"][:3] == [f"PRIX {fr(ordre['prix'])}", f"STOP LOSS {fr(ordre['stop'])}", f"TAKE PROFIT {fr(ordre['tp2'])}"] and a["chiffres"][3] == f"SI STOP TOUCHÉ ≈ −{si_stop(ordre)[0]}"
    assert a["boutons"] == [["Passer l'ordre pas à pas", "rebond"], ["Voir le plan complet", "rebond"]] and a["ordres"] == ["^GSPC|rebond"]


def test_le_lendemain_matin_il_se_passe_encore(visite):
    a = visite["matin"]["accueil"]
    assert (a["titre"], a["ordres"]) == ("Achète le S&P 500", ["^GSPC|rebond"]) and "À passer le plus tôt possible, avant 15 h 30." in a["hero"]


def test_un_ordre_des_autres_methodes_passe_devant(visite):
    """Les ordres actuels gagnent plus : un rebond ne prend jamais leur place."""
    a = visite["avec_l_or"]["accueil"]
    assert a["titre"] == "Achète l'or" and a["ordres"] == ["GC=F|1h", "^GSPC|rebond"] and "Aussi maintenant : Achète le S&P 500." in a["hero"]


# ---------- la carte de l'ordre ----------
def test_la_carte_dit_vrai(visite, ordre):
    """Catch : « Gain visé 100 € » alors qu'un rebond gagné rapporte trois fois moins, « Fiabilité 100 % », « gains 1,5 fois plus gros que les pertes » (faux ici : c'est leur total)."""
    c = visite["soir"]["carte"]
    assert c["haut"].startswith("ACHAT S&P 500 · REBOND Achète le S&P 500 prix actuel ") and c["haut"].endswith("clôture de Wall Street 79% GAGNANTS EN TEST")
    assert c["anneau"] == "Part des rebonds gagnants dans les tests"
    assert c["grille"][0] == "MISE (EXEMPLE) 100 € changer" and c["grille"][2] == f"SI STOP TOUCHÉ ≈ −{si_stop(ordre)[0]} sans les frais"
    assert re.fullmatch(r"GAIN HABITUEL ≈ \+\d+(,\d+)? € 0,4 fois le risque", c["grille"][3]), c["grille"]
    assert ("Testé 183 fois sur 11 ans : gagnant 79 fois sur 100. De petits gains : un rebond gagné rapporte en moyenne 0,4 fois ce que tu perds quand le stop est touché, un rebond raté en coûte 0,7. "
            "Au total, +0,16 R par ordre en moyenne, frais compris.") in c["bas"]


def test_les_etapes_sur_capital(visite, ordre):
    """Mesuré le 24/12 : à 9 h, presque tout le gain est encore là ; à l'ouverture de Wall Street, il en reste la moitié. Catch : « avant demain 15 h 30 » compris comme « n'importe quand d'ici là »."""
    e = visite["soir"]["carte"]["etapes"]
    assert e[0] == ("Sur Capital.com, cherche « US 500 », puis appuie sur Acheter. À passer le plus tôt possible, avant demain 15 h 30. S'il est écrit « marché fermé », attends la réouverture : l'ordre reste valable. "
                    "Le soir même ou vers 9 h, presque tout le gain est encore là ; à 15 h 30, il n'en reste qu'environ la moitié.")
    assert e[2] == f"Active Stop loss à {fr(ordre['stop'])} S'il est touché, tu perds environ {si_stop(ordre)[0]}, sans les frais. Il est placé loin exprès : dans les tests, il est touché environ une fois sur dix."
    assert e[3] == f"Active Take profit à {fr(ordre['tp2'])} C'est une sécurité, presque jamais touchée : la vente se fait avant, sur mon message."
    assert e[4] == ("Ensuite, attends mon message « Sors maintenant » : en moyenne au bout de 2 jours, au plus tard mardi 24 novembre vers 22 h. "
                    "Tu ne le vois pas le soir ? Je te le rappelle vers 9 h, le matin du jour où il faut vendre avant 15 h 30.")
    assert visite["soir"]["carte"]["prix"].startswith(f"Prix de référence {fr(ordre['prix'])} : la clôture de Wall Street.")


def test_pourquoi_ce_conseil(visite):
    assert visite["soir"]["carte"]["pourquoi"] == [
        "Le S&P 500 vient de baisser 3 séances de suite.",
        "La confirmation est là : la peur monte fort à Wall Street. Son indice, le VIX, est 81 % au-dessus de sa moyenne des 10 derniers jours.",
        "Dans les tests, acheter à ce moment-là a été gagnant 79 fois sur 100.",
        "Environ 2 fois sur 10, ça ne marche pas, et une perte est plus grosse qu'un gain : c'est déjà compté dans le résultat des tests.",
        "La vente se fait au premier soir où Wall Street finit en hausse, ou au bout de 3 séances. L'appli te prévient."]


# ---------- la confirmation ----------
def test_assez_de_baisse_mais_pas_assez_de_peur(visite, outils):
    """Demandé le 24/12 : sans confirmation, pas d'ordre. Catch : « 3 baisses sur 3 » toute la journée, sans dire pourquoi l'ordre ne vient pas."""
    a, o = visite["sans_peur"], outils["sans_peur"]
    assert (a["accueil"]["titre"], a["accueil"]["ordres"]) == ("Rien à faire", []) and (a["fiche"]["cartes"], a["fiche"]["niveaux"]) == ([], [])
    assert a["fiche"]["lecture"][-1] == "Rebond NEUTRE Pas confirmé 99 % 183"
    r = o["rebond"]
    assert r["h"] == "Pas de rebond en ce moment" and r["txt"] == ("Le S&P 500 a assez baissé, mais la peur (le VIX) est 5 % au-dessus de sa moyenne des 10 derniers jours : il faut au moins 15 %. "
                                                                   "Sans cette confirmation, pas d'ordre. L'appli regarde chaque soir à la clôture de Wall Street, vers 22 h, et te prévient.")
    assert "S&P 500 pas confirmé" in r["v"] and r["v"].endswith("Peur (VIX) 5 % au-dessus de sa moyenne")
    assert o["pas_ordre"]["note"] == "Il y a aussi l'ordre « rebond », après trois séances de baisse de suite et si la peur monte fort : pas confirmé en ce moment."


def test_tant_que_la_peur_n_est_pas_connue(outils):
    """Catch : « NaN % » ou « 0 % au-dessus de sa moyenne » quand la source n'a pas encore donné le VIX du soir."""
    o = outils["sans_peur"]
    assert o["inconnue"]["txt"].startswith("Le S&P 500 a assez baissé, mais la peur (le VIX) n'est pas encore connue. Sans cette confirmation, pas d'ordre. ")
    assert "Peur" not in o["inconnue"]["v"] and "clôture" not in o["vix_inconnu"]["txt"] and "dernière clôture" not in o["radar_inconnu"]


def test_les_mots_vix_et_confirmation(outils):
    r = outils["avant"]["vix"]
    assert r["h"] == "Le VIX, c'est le thermomètre de la peur" and "À la dernière clôture, il était à sa moyenne des 10 derniers jours." in r["txt"]
    assert "il était 5 % au-dessus de sa moyenne des 10 derniers jours." in outils["sans_peur"]["vix"]["txt"]
    r = outils["avant"]["confirmation"]
    assert r["h"] == "Une confirmation, c'est une deuxième preuve"
    assert r["txt"] == ("Un premier signe ne suffit pas : l'appli en attend un autre, dans le même sens. Pour un rebond, la peur doit monter fort à Wall Street. Pour les autres ordres, le prix doit être du bon côté "
                        "de sa moyenne des 200 dernières bougies. Sans confirmation, pas d'ordre.")


def test_l_echelle_choisie_ne_cache_pas_un_rebond(visite):
    """Un rebond n'est sur aucune des trois échelles : le choix en haut de la page ne doit pas le faire disparaître."""
    assert visite["soir"]["echelle"] == ["1 en ce moment", ["^GSPC|rebond"], "1 en ce moment"]


# ---------- le trade en cours ----------
def test_pendant_le_trade_l_heure_de_la_vente(visite, ordre):
    """Catch : « 50 % de chances de toucher l'objectif », alors qu'un rebond se vend presque toujours avant ; « Marché fermé : le trade reprendra » toute la nuit."""
    for scene, donne in (("soir", "à 22:08"), ("seance", "jeudi à 22:08")):
        e = visite[scene]["en_cours"]
        assert f"Rebond · donné {donne} à {fr(ordre['prix'])}" in e["tout"] and f"Stop {fr(ordre['stop'])} Take profit {fr(ordre['tp2'])}" in e["tout"] and not e["chances"]
        assert "Vente prévue au premier soir où Wall Street finit en hausse, au plus tard mardi 24 novembre vers 22 h." in e["tout"]
        assert "Rien à faire : je regarde à chaque clôture de Wall Street, et je te préviens dès qu'il faut vendre." in e["tout"]
        assert not re.search("objectif|Marché fermé|anticipée", e["tout"])
    assert visite["seance"]["bientot_vendu"].replace("\xa0", " ") == "C'est peut-être le moment de vendre. Confirmation à la prochaine analyse, dans deux minutes environ."


def test_une_fois_wall_street_ouverte_c_est_trop_tard(visite):
    a = visite["seance"]
    assert (a["accueil"]["titre"], a["accueil"]["ordres"]) == ("Rien à faire", [])
    assert a["deja"] == ["Rebond · Il fallait entrer avant 15 h 30. Si tu l'as pris, garde-le : je te dirai quand vendre, au plus tard mardi 24 novembre vers 22 h."]


# ---------- la vente ----------
def test_l_ordre_de_vendre(visite, ordre):
    """Catch : « n'a plus de raison d'être », « avant l'objectif » : la vente d'un rebond est prévue depuis le début."""
    a = visite["vente"]["accueil"]
    assert (a["sur"], a["titre"]) == ("À FAIRE MAINTENANT · REBOND", "Sors du S&P 500")
    assert a["detail"] == (f"Le rebond a eu lieu : l'achat donné jeudi à 22:08 à {fr(ordre['prix'])} se termine maintenant. Sur Capital.com, ouvre ta position « US 500 » et appuie sur Clôturer, "
                           "avant lundi 15 h 30. Si Capital.com affiche « marché fermé », attends la réouverture.")
    assert "Pourquoi maintenant ?" in a["hero"].replace("POURQUOI MAINTENANT ?", "Pourquoi maintenant ?")
    assert visite["vente"]["sans_rebond"].startswith("3 séances sans rebond, on n'insiste pas : l'achat donné jeudi à 22:08 ")


def test_pourquoi_vendre_maintenant(visite):
    tete, corps = visite["vente"]["pourquoi"]
    assert tete.endswith("Pourquoi vendre maintenant ?") and "on vend dès que Wall Street finit une séance en hausse, ou au bout de 3 séances" in corps and "objectif" not in tete + corps
    tete, etapes = visite["vente"]["fermer"]
    assert tete == "VENTE PRÉVUE · REBOND Fermer ta position : S&P 500" and "Si Capital.com affiche « marché fermé », attends la réouverture." in etapes[3]


def test_la_vente_reste_affichee_jusqu_au_bout(visite):
    """Catch : le message part à 22 h 08 ; six heures plus tard, au réveil, la carte aurait disparu. Une fois l'heure passée, elle ne donne plus de date dépassée."""
    a = visite["apres"]
    assert a["accueil"]["titre"] == "Sors du S&P 500" and "15 h 30" not in a["accueil"]["detail"]
    assert "appuie sur Clôturer, dès que possible. L'heure prévue est passée, mais vends quand même : plus tu attends, plus le risque grandit. Si Capital.com" in a["accueil"]["detail"]
    assert "L'heure prévue" not in visite["vente"]["accueil"]["detail"]
    assert a["fini"] == "Rien à faire"


def test_la_vente_attend_que_tu_dises_c_est_fait(visite):
    """Demandé le 24/12 : le message reste jusqu'à « C'est fait ». Catch : il disparaît le lendemain, ou il traîne encore des semaines plus tard sur un téléphone oublié."""
    mercredi, vendredi, samedi = visite["apres"]["plus_tard"]
    assert mercredi == vendredi == "Sors du S&P 500" and not samedi.startswith("Sors")                 # vendu le vendredi soir : sept jours
    assert visite["apres"]["autre_ordre"] == "Sors du S&P 500"                                         # un ordre des autres méthodes aussi, le lendemain
    assert visite["vente"]["accueil"]["hero"].endswith("Ce message reste là jusqu'à ce que tu touches « C'est fait ».")


def test_fermer_sa_position_termine_la_vente(suite):
    """Catch : la position est fermée dans l'onglet Positions, et l'accueil dit encore « Sors » pendant une semaine."""
    avant, reste, apres, n = suite["vente"]["fermee"]
    assert avant == "Sors du S&P 500" and reste == "Ce message reste là jusqu'à ce que tu touches « J'ai fermé ma position »."
    assert not apres.startswith("Sors") and n == 0


def test_une_vente_de_la_veille_ne_cache_pas_un_nouvel_ordre(visite):
    assert visite["vente"]["a_cote_d_un_ordre"] == ["Sors du S&P 500", "Achète l'or", "À fermer : S&P 500.", "Achète l'or", "À fermer aussi : S&P 500.", "Sors du S&P 500"]


# ---------- les marchés ----------
def test_dans_la_liste_des_marches(visite):
    ligne, choisie, or_ = visite["soir"]["marches"]
    assert "ordre validé, rebond" in ligne and "ACHETER" in ligne.upper()
    assert (choisie, or_) == ("ordre validé, rebond", "rien de clair")   # même avec une échelle choisie


def test_la_fiche_du_marche_montre_l_ordre(visite, ordre):
    """Catch : la fiche s'ouvre sur l'échelle « rebond », qui n'a pas de graphique, ou dit « Rien de clair » alors qu'un ordre attend."""
    for f, echelle in (("fiche", "1 h"), ("fiche_4h", "4 h")):
        x = visite["soir"][f]
        assert (x["echelle"].lower(), x["cartes"], x["entrer"], x["bougies"]) == (echelle, ["^GSPC|rebond"], "rebond", True)
        assert x["niveaux"] == [["stop", fr(ordre["stop"])], ["take profit", fr(ordre["tp2"])]]
        assert x["lecture"][-1] == "Rebond HAUSSE Ordre validé 99 % 183" and len(x["lecture"]) == 5
    x = visite["seance"]["fiche"]
    assert x["cartes"] == [] and x["lecture"][-1] == "Rebond HAUSSE En cours 99 % 183"


def test_les_autres_marches_ne_changent_pas(visite):
    x = visite["soir"]["fiche_nasdaq"]
    assert (x["cartes"], x["entrer"], x["niveaux"]) == ([], "1h", []) and x["lecture"][-1] == "Rebond NEUTRE 1 baisse sur 3 99 % 183"
    assert len(visite["soir"]["fiche_or"]["lecture"]) == 4             # l'or n'a pas de rebonds


def test_dans_la_salle_des_marches(visite, ordre):
    s = visite["soir"]["salle"]
    assert s["premier"] == "^GSPC" and "ACHETER" in s["page"].upper() and s["bouton"] == s["ordre"] == "rebond" and "ACHETER" in s["focus"].upper()
    assert s["lignes"][:3] == ["Tests 183", "Gagnants 79 %", "Gains / pertes 2,14"] and f"Stop loss {fr(ordre['stop'])}" in s["lignes"] and s["niveaux"] == ["stop", "take profit"]
    assert "RIEN" in s["calme"][0].upper() and s["calme"][1] is False


# ---------- tes positions ----------
def test_ta_position_suit_le_rebond(suite, ordre):
    """Catch : « laisse ton take profit travailler », alors qu'un rebond se vend à mon message, presque toujours avant."""
    assert suite["soir"]["pris"] == [["^GSPC", "rebond", ordre["prix"], ordre["stop"], ordre["tp2"]]]
    p = suite["soir"]["position"]
    assert p["note"] == "Rien à faire pour l'instant : je te préviens dès qu'il faut vendre, au plus tard mardi 24 novembre vers 22 h." and not p["pas"]
    assert p["bornes"] == f"Stop {fr(ordre['stop'])} Take profit {fr(ordre['tp2'])}" and " · rebond · " in p["meta"]
    assert suite["seance"]["faiblit"] == "C'est peut-être le moment de vendre. Confirmation à la prochaine analyse, dans deux minutes environ."


def test_ta_position_dit_quand_vendre(suite, vendu):
    p = suite["vente"]["position"]
    assert re.fullmatch(r"À faire maintenant : ferme cette position \(prix [\d ,]+\), avant lundi 15 h 30\. Le rebond a eu lieu : l'appli a vendu à 22:08 à " + re.escape(fr(vendu["sortie_prix"]))
                        + r"\. Puis appuie sur « Position clôturée »\.", p["note"]) and p["pas"]


def test_dans_les_conseils_passes(suite, ordre):
    assert suite["soir"]["conseils"][0] == f"ACHAT S&P 500 rebond · 19 nov., 22:08 à {fr(ordre['prix'])} stop {fr(ordre['stop'])} · take profit {fr(ordre['tp2'])} JE L'AI PRIS"


# ---------- les résultats ----------
def test_un_rebond_vendu_est_gagne_ou_perdu(suite, vendu, histoire):
    """Catch : « Sorti avant » et « sorti avant l'objectif », alors que la vente est la fin prévue ; les sorties anticipées ne le comptent pas."""
    b = suite["vente"]["bilan"]
    assert b["ligne"] == f"ACHAT S&P 500 Rebond · 19 nov., 22:08 à {fr(vendu['prix'])} GAGNÉ +{fr(vendu['r'])} R" and b["etat"] == "res gagne"
    finis = [j for j in histoire[1]["vente"]["J"] if j.get("resultat") in ("gagne", "perdu", "expire", "sorti")]
    assert next(c for c in b["chiffres"] if c.startswith("RÉUSSITE")).endswith(f"{sum(j['r'] > 0 for j in finis)} gagnés, {sum(j['r'] < 0 for j in finis)} perdus")
    tete, niveaux, chiffres = suite["vente"]["courbe"]
    assert tete.startswith("ACHAT · REBOND · ") and tete.endswith("S&P 500 GAGNÉ") and niveaux == ["entrée", "stop", "take profit"] and chiffres[3] == f"RÉSULTAT +{vendu['r']:.2f} R".replace(".", ",")


def test_dans_les_semaines_et_l_analyse(suite, vendu):
    assert [l for l in suite["vente"]["semaine"] if "endu" in l or "ebond" in l] == ["Rebond · vendu à 22:08 · entré 19 nov., 22:08"], suite["vente"]["semaine"]
    barres, sorties = suite["vente"]["analyse"]
    assert "Rebond · 1 ordre, 100 % gagnés" in barres and barres.index("Rebond · 1 ordre, 100 % gagnés") == len(barres) - 2 and sorties.startswith("SORTIES ANTICIPÉES 0 ")
    assert suite["vente"]["rapport"] == ["Rebonds : S&P 500, Nasdaq 100, Dow Jones, Russell 2000 Rebond Achat 183 79 % +0,16 R Oui"]


def test_les_semaines_sont_lisibles_et_a_jour(suite):
    """Catch : « Cette sem. » coupée au bord de l'écran à partir de six semaines ; l'appli restée ouverte qui montre encore la semaine passée quand un trade vient de finir."""
    assert suite["vente"]["coupees"] == [] and suite["vente"]["semaine"] != []


def test_une_semaine_choisie_reste_affichee(suite):
    """Sans choix, la semaine du dernier trade terminé ; après un choix, une nouvelle analyse ne le change pas."""
    assert suite["vente"]["semaine_choisie"] == [True, True, True]


def test_dans_le_recap_de_la_semaine(suite):
    """Catch : « Le stop loss a limité la perte à la mise prévue » pour un trade fermé avant le stop, avec une perte plus petite."""
    r = suite["vente"]["recap"]
    assert any("Achat · rebond · vendu. Le rebond a eu lieu, et l'appli a dit de vendre." in s for s in r["gagne"])
    for s in (r["rate"], r["or_sorti"]):
        assert any(x.startswith("Le trade le plus dur") and "Fermé avant le stop loss : la perte est plus petite que prévu." in x for x in s)
    assert any("Le stop loss a limité la perte à ce qui était prévu" in x for x in r["or_stop"])
    assert not any(x.startswith("Sorties avant l'objectif") for x in r["gagne"] + r["rate"]) and any(x.startswith("Sorties avant l'objectif") for x in r["or_sorti"])


def test_le_film_d_un_rebond(suite, vendu):
    """Catch : un ordre donné marché fermé n'a pas encore de bougie après lui : le film le faisait commencer à la toute première bougie, des jours trop tôt."""
    a, derniere, verdict = suite["soir"]["film"]
    assert a == derniere and verdict.startswith("Toujours en cours : ")
    gagne, rate = suite["vente"]["film_fini"]
    assert gagne.startswith(f"Vendu : +{fr(vendu['r'])} R.") and rate.startswith("Vendu : −0,40 R.") and rate.endswith("Le rebond n'est pas venu.")


# ---------- les messages dans l'appli ----------
def test_l_annonce_d_un_rebond(suite, ordre):
    """Catch : un rebond validé dont l'appli ouverte ne dit rien ; « Voir » qui efface l'échelle choisie alors qu'un rebond se voit de partout."""
    toasts, notifs, echelle = suite["soir"]["annonce"]
    assert "Nouvel ordre : Achète le S&P 500 (rebond)" in toasts
    assert plat(notifs) == [["Achète le S&P 500 (rebond)", f"À passer le plus tôt possible, avant demain 15 h 30. Prix {fr(ordre['prix'])} · stop {fr(ordre['stop'])} · take profit {fr(ordre['tp2'])}"]]
    assert echelle == "4h" and "L'appli a 1 ordre validé en ce moment (rebond)." in suite["soir"]["point"]


def test_l_echelle_choisie_ne_cache_aucune_annonce(visite):
    """Choisir « 4 h » en haut de la page trie ce qui est affiché : un nouvel ordre sur 1 h s'annonce quand même."""
    assert sorted(visite["avec_l_or"]["annonces"]) == ["Nouvel ordre : Achète l'or (1 h)", "Nouvel ordre : Achète le S&P 500 (rebond)"]


def test_l_annonce_de_la_vente(suite, vendu):
    notifs, toasts = suite["vente"]["annonce"]
    assert plat(notifs) == [["Sors maintenant : S&P 500 (rebond)", f"Le rebond a eu lieu : ferme ta position avant lundi 15 h 30 (vente conseillée à {fr(vendu['sortie_prix'])})."]]
    assert toasts and toasts[0].startswith("Sors maintenant : S&P 500 (rebond)")


def test_l_energie_du_jour_ne_contredit_pas_l_ordre(suite):
    """Catch : « entrer maintenant, c'est arriver tard » juste sous un ordre d'achat donné après la clôture."""
    sp, or_ = suite["soir"]["energie"]
    assert sp.endswith("aujourd'hui. Journée très agitée.") and or_.endswith("Journée très agitée : entrer maintenant, c'est arriver tard.")


# ---------- passer l'ordre pas à pas ----------
def test_l_ordre_pas_a_pas(suite, ordre):
    g = suite["soir"]["guide"]
    ouvrir, sens, quantite, stop, tp, fin, fait = g["textes"]
    assert "À passer le plus tôt possible, avant demain 15 h 30. S'il est écrit « marché fermé » (petite pause le soir), attends la réouverture : l'ordre reste valable." in ouvrir
    assert "ACHETER" in sens.upper() and fr(ordre["stop"]) in stop
    assert "C'est une sécurité, presque jamais touchée : la vente se fait avant, sur mon message." in tp and "encaissé" not in tp
    assert "Ensuite, attends mon message « Sors maintenant », au plus tard mardi 24 novembre vers 22 h." in fin and "ne touche plus à rien" not in fin
    assert "Trade enregistré" in fait and g["positions"] == [["^GSPC", "rebond"]] and g["onglet"] == "positions"


def test_le_pas_a_pas_s_arrete_a_l_heure_limite(suite):
    assert suite["seance"]["guide_perime"] == ("Cet ordre n'est plus valable. Il fallait entrer avant 15 h 30 : si tu ne l'as pas encore passé, ne le passe pas. Si c'est déjà fait, garde-le : je te dirai quand vendre.")


# ---------- « Puis-je entrer ? » ----------
def test_puis_je_entrer_dans_un_rebond(suite):
    """Catch : « Le marché est fermé : attends » (l'ordre arrive toujours après la clôture), « fiable à 100 % »."""
    c = suite["soir"]["controles"]
    assert [x[0] for x in c["seul"]] == ["ok"] * len(c["seul"])
    assert c["seul"][0][1:] == ["L'appli a donné un ordre", "Achète le S&P 500, un rebond : gagnant 79 fois sur 100 dans les tests."]
    assert c["seul"][1][1:] == ["La confirmation est là", "La peur monte fort à Wall Street : le VIX est 81 % au-dessus de sa moyenne des 10 derniers jours."]
    assert c["seul"][2][1:] == ["Tu as encore le temps", "À passer le plus tôt possible, avant demain 15 h 30. Si Capital.com affiche « marché fermé », attends la réouverture."]
    assert c["en_1h"] == ["non", "Aucun ordre validé", "Rien sur 1 h, mais il y a un ordre « rebond »."]
    assert suite["seance"]["trop_tard"] == ["non", "Trop tard pour cet ordre", "Il fallait entrer avant 15 h 30. On ne court pas après."]


def test_le_feu_vert_d_un_rebond_se_lit_d_une_traite(suite):
    """Catch : un mot en gras dans une explication, affiché seul sur sa ligne."""
    tete, mot, morceaux = suite["soir"]["feu"]
    assert tete == "PUIS-JE ENTRER MAINTENANT ? S&P 500 · rebond" and mot == "Feu vert" and morceaux == [1] * len(morceaux)


def test_annonce_et_jour_ferie_n_annulent_pas_un_rebond(suite):
    """Un rebond attend jusqu'au lendemain : on peut laisser passer l'annonce, ou la fermeture."""
    c = suite["soir"]["controles"]
    assert c["annonce"][0] == "bof" and c["annonce"][2].endswith(" : le prix peut partir dans tous les sens. Tu peux attendre qu'elle soit passée : l'ordre reste valable.")
    assert c["ferie"] == ["bof", "Jour férié", "Thanksgiving : si Capital.com affiche « marché fermé », attends la réouverture, l'ordre reste valable."]


def test_les_deux_indices_ne_doublent_pas_la_mise(suite):
    """Le S&P 500 et le Nasdaq bougent ensemble : deux rebonds ne sont acceptés que si la mise a été partagée."""
    c = suite["soir"]["controles"]
    assert [c[k][:2] for k in ("meme_marche", "autre_indice", "rebond_entier")] == [["non", "Tu as déjà ce pari"]] * 3
    assert c["rebond_partage"] == ["bof", "Même pari que ton autre rebond", "Ta position sur Nasdaq 100 suit presque ce marché : ils gagnent ou perdent ensemble. Partage ta mise entre les deux."]


# ---------- les outils : Demande-moi, le radar ----------
def test_demande_moi_donne_l_ordre(outils, ordre):
    """Catch : « Ordre validé, échelle rebond », « si l'objectif est touché, tu gagnes 100 € » (un rebond gagné rapporte trois fois moins)."""
    s, p = outils["soir"], fr(ordre["prix"])
    for q in ("que_faire", "pas_ordre", "rebond"):
        assert s[q]["h"] == "Achète le S&P 500" and s[q]["boutons"] == [["Passer l'ordre pas à pas", "rebond"], ["Puis-je entrer ?", "rebond"]]
        assert s[q]["txt"] == f"Ordre « rebond », à passer le plus tôt possible, avant demain 15 h 30. Entrée vers {p}. Un rebond gagné rapporte en moyenne 0,4 fois ce que coûte un stop touché, un rebond raté en coûte 0,7."
    assert s["acheter"]["h"] == "Oui : achète le S&P 500" and s["acheter"]["txt"] == s["que_faire"]["txt"]
    assert s["vendre"]["h"] == "Non, l'ordre du moment dit d'acheter" and s["vendre"]["txt"] == f"Faire l'inverse, ce serait jouer contre les tests qui l'ont validé. Acheter, ordre « rebond », vers {p}."
    assert s["quantite"]["h"] == "C'est toi qui choisis ta mise" and s["quantite"]["txt"].startswith("Il y a un ordre sur le S&P 500 en ce moment. Écris combien tu mets")


def test_wall_street_fermee_n_empeche_pas_le_rebond(outils):
    """Catch : à 22 h 08, « Non, le S&P 500 est fermé » tout court, alors que l'ordre se passe justement à ce moment-là."""
    s = outils["soir"]
    phrase = "Ton ordre « rebond » se passe quand même : sur Capital.com, ce marché s'échange presque jour et nuit en semaine."
    assert s["ouvert"]["h"] == "Non, le S&P 500 est fermé" and s["ouvert"]["txt"].endswith(phrase) and "ne donne pas d'ordre" not in s["ouvert"]["txt"]
    assert s["ouvert_nasdaq"]["h"] == "Non, le Nasdaq est fermé" and "rebond" not in s["ouvert_nasdaq"]["txt"]


def test_demande_moi_explique_le_rebond(outils):
    for scene in ("avant", "soir"):
        r = outils[scene]["mot"]
        assert r["h"] == "Un rebond, c'est acheter après trois jours de baisse"
        assert r["txt"].startswith("Quand un grand indice américain (S&P 500, Nasdaq, Dow Jones ou Russell 2000) finit trois séances de suite en baisse, il remonte souvent un peu juste après. Si la peur monte fort à Wall Street, c'est confirmé : l'appli te dit d'acheter, "
                                   "puis de vendre 1 à 3 jours plus tard.")
        assert "gagnant 79 fois sur 100" in r["txt"] and "une perte est plus grosse qu'un gain" in r["txt"]


def test_demande_moi_dit_ou_en_sont_les_rebonds(outils, ordre):
    r = outils["avant"]["rebond"]
    assert r["h"] == "Pas de rebond en ce moment" and r["txt"] == ("Il faut deux choses : trois séances de baisse de suite sur le S&P 500, le Nasdaq, le Dow Jones ou le Russell 2000, puis la confirmation, la peur qui monte fort à Wall Street. "
                                                                   "L'appli regarde chaque soir à la clôture, vers 22 h, et te prévient.")
    assert r["v"] == "S&P 500 2 baisses sur 3 Nasdaq 100 rien de clair Dow Jones rien de clair Russell 2000 rien de clair Peur (VIX) à sa moyenne"
    r = outils["seance"]["rebond"]
    assert r["h"] == "Un rebond est en cours sur le S&P 500" and f"achat à {fr(ordre['prix'])}" in r["v"]
    assert "2 baisses sur 3" in outils["avant"]["pas_ordre"]["note"] and "rebond" not in (outils["avant"]["or"]["note"] or "")


def test_demande_moi_suit_le_trade(outils, ordre):
    """Catch : « le stop et l'objectif travaillent tout seuls » : un rebond se vend sur le message de l'appli."""
    s, fin = outils["seance"], "au plus tard mardi 24 novembre vers 22 h."
    assert s["que_faire"]["h"] == "Rien à faire pour l'instant" and s["que_faire"]["txt"].endswith("Le trade en cours continue : je te préviens dès qu'il faut vendre.")
    assert s["mon_trade"]["h"].startswith("Le trade sur le S&P 500 ") and s["mon_trade"]["txt"] == "Rien à faire : je regarde à chaque clôture de Wall Street, et je te préviens dès qu'il faut vendre."
    assert f"Take profit {fr(ordre['tp2'])}" in s["mon_trade"]["v"] and "Objectif" not in s["mon_trade"]["v"]
    assert s["note"]["h"].startswith("Ton trade sur le S&P 500 ") and s["note"]["txt"] == f"Rien à faire pour l'instant : je te préviens dès qu'il faut vendre, {fin}"
    assert s["sortir"]["h"] == "Non, garde-le" and s["sortir"]["txt"] == f"Rien ne dit de vendre en ce moment. Je regarde à chaque clôture de Wall Street, et je te préviens dès qu'il faut vendre, {fin}"
    assert s["faiblit"]["h"] == "Pas encore, mais c'est peut-être pour bientôt" and s["faiblit"]["txt"] == "Confirmation à la prochaine analyse, dans deux minutes environ : si c'est bon, je te dis de vendre."
    assert s["duree"]["h"] == "Un rebond dure 1 à 3 jours de bourse" and "au bout de 3 séances" in s["duree"]["txt"]


def test_demande_moi_dit_de_vendre(outils, ordre, vendu):
    for q in ("que_faire", "sortir"):
        r = outils["vente"][q]
        assert r["h"] == "Sors du S&P 500" and r["boutons"] == [["Fermer pas à pas", None]]
        assert r["txt"] == (f"Le rebond a eu lieu : l'achat donné jeudi à 22:08 à {fr(ordre['prix'])} se termine maintenant. Ferme ta position sur Capital.com avant lundi 15 h 30 : +{fr(vendu['r'])} R.")
    a = outils["apres"]
    assert a["mon_trade"]["h"] == "Aucun trade en cours" and a["mon_trade"]["txt"] == f"Le dernier terminé : S&P 500, vendu, +{fr(vendu['r'])} R."
    assert a["duree"]["v"].endswith("Rebond environ 1 jour") and a["duree"]["v"].startswith("Échelle ")


def test_je_sors_ou_pas_regarde_aussi_ma_position(outils, vendu):
    """Catch : « Non, garde-le » alors que l'appli a déjà dit de vendre, ou que le stop a été touché : la position notée le sait."""
    r = outils["apres"]["vente_oubliee"]
    assert r["h"] == "Oui, sors du S&P 500" and r["txt"].startswith("À faire maintenant : ferme cette position") and f"l'appli a vendu vendredi à 22:08 à {fr(vendu['sortie_prix'])}" in r["txt"]
    r = outils["apres"]["stop_touche"]
    assert r["h"] == "Vérifie ta position sur le S&P 500" and r["txt"].startswith("Le stop loss a sans doute été touché")


def test_le_radar_montre_les_rebonds(outils):
    """Une autre règle que les conditions du radar : à part, en bas de l'outil."""
    lignes, faits, note = outils["avant"]["radar"]
    assert lignes == ["S&P 500achat · rebond 2 baisses sur 3", "Nasdaq 100achat · rebond rien de clair", "Dow Jonesachat · rebond rien de clair", "Russell 2000achat · rebond rien de clair"] and faits == [2, 0, 0, 0]
    regle = ("Trois séances de baisse de suite, puis la confirmation : la peur (le VIX) au moins 15 % au-dessus de sa moyenne des 10 derniers jours. Là, l'appli dit d'acheter, puis de vendre 1 à 3 jours plus tard. "
             "Décidé chaque soir à la clôture de Wall Street, vers 22 h. ")
    assert note == regle + "À la dernière clôture, la peur était à sa moyenne."
    lignes, faits, note = outils["sans_peur"]["radar"]
    assert lignes == ["S&P 500achat · rebond pas confirmé", "Nasdaq 100achat · rebond 1 baisse sur 3", "Dow Jonesachat · rebond 1 baisse sur 3", "Russell 2000achat · rebond 1 baisse sur 3"] and faits == [3, 1, 1, 1] and note == regle + "À la dernière clôture, la peur était 5 % au-dessus de sa moyenne."
    lignes, faits, _ = outils["soir"]["radar"]
    assert lignes[0] == "S&P 500achat · rebond ordre validé" and faits == [4, 1, 1, 1]                       # le quatrième trait, la confirmation, ne s'allume qu'après les trois baisses


def test_les_deux_rebonds_le_meme_soir(outils):
    """Catch : deux ordres à 1 % sur deux marchés qui bougent ensemble : deux fois le même pari."""
    a = outils["deux"]["accueil"]
    assert [c for c, *_ in a["ordres"]] == ["^GSPC|rebond", "^NDX|rebond"] and a["titre"] == "Achète le S&P 500" and "Achète le Nasdaq" in a["hero"]
    for _, grille, etapes in a["ordres"]:
        assert "MISE (EXEMPLE) 100 €" in grille and "Les deux rebonds de ce soir montent et baissent ensemble : si tu prends les deux, partage ta mise." in etapes
    r = outils["deux"]["que_faire"]
    assert "€" not in r["txt"] and r["txt"].endswith("Il y a aussi : Achète le Nasdaq.")


# ---------- le Dow Jones et le Russell 2000 : seulement les rebonds ----------
def test_un_rebond_sur_le_dow_jones(outils):
    """Catch : un marché sans échelle 15 min, 1 h ni 4 h, et une page qui les cherche partout."""
    d = outils["dow"]
    a, f = d["accueil"], d["fiche_dow"]
    assert a["titre"] == "Achète le Dow Jones" and [c for c, _ in a["ordres"]] == ["^DJI|rebond"] and "« US Wall Street 30 »" in a["ordres"][0][1] and len(a["en_cours"]) == 1
    assert "partage ta mise" not in a["ordres"][0][1]                                                    # seul ce soir-là
    assert f["cartes"] == ["^DJI|rebond"] and f["echelles"] == ["1 H", "1 JOUR"] and f["entrer"] == "rebond" and f["bougies"] > 20 and f["jour"] > 20
    assert [x.split(" ")[0] for x in f["lignes"]] == ["Rebond"] and "Achète le Dow Jones" in d["que_faire"]["h"] and "Achète le Dow Jones" in d["acheter_dow"]["h"]


def test_sans_rebond_un_indice_a_part_le_dit(outils):
    f = outils["dow"]["fiche_russell"]
    assert "L'appli suit cet indice seulement pour les rebonds : 1 baisse sur 3 en ce moment." in f["tout"] and f["cartes"] == [] and "favoris" not in f["tout"]
    for i in range(5):
        r = outils["dow"][f"russell_{i}"]
        assert r["h"] == "Le Russell 2000 ne sert qu'aux rebonds" and "1 baisse sur 3 en ce moment" in r["txt"], (i, r)
    for i in (5, 6, 8):                                                # 7, « qui bouge avec » : pas de liens entre marchés sur ce faux site
        r = outils["dow"][f"russell_{i}"]
        assert "Je n'arrive pas" not in r["h"] and "Russell 2000" in r["h"] + r["txt"] + str(r["v"]), (i, r)
    assert not [q for q in outils["dow"]["suites"] if re.search("mois|bouge le plus|actus", q)]


def test_les_deux_indices_restent_a_part(outils):
    """Catch : deux marchés de plus dans la liste et le radar, où l'appli ne sait rien en dire."""
    a = outils["dow"]["a_part"]
    assert not {"^DJI", "^RUT"} & {*a["marches"], *a["radar"]} and "^GSPC" in a["marches"] and a["recherche"] == ["^DJI"]


def test_aucun_texte_abime(outils):
    assert not re.search(r"undefined|NaN|null|ERREUR|Je n'arrive pas", str(outils["dow"]))
