"""Le vrai résultat : le solde de Capital.com, demandé à chaque fin de trade ; la mise tapée ; plus aucun euro inventé (28/12/2026). Sauté si Node ou Playwright est absent."""
import json
import re

import pytest

from test_page_navigateur import fabriquer, naviguer, playwright

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], R = {erreurs: []}, b = await chromium.launch();
  const c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, serviceWorkers: 'block', timezoneId: 'Europe/Paris', locale: 'fr-FR'});
  const g = Date.parse((await (await fetch(url + 'signaux.json')).json()).genere_le) + 60000;
  await c.addInitScript(g => { const Vrai = Date; window.__heure = +(sessionStorage.getItem('heure') || g); window.Date = class extends Vrai { constructor(...a){ if (a.length) super(...a); else super(__heure); } static now(){ return __heure; } };
    window.avancer = h => { __heure += h * 3600000; sessionStorage.setItem('heure', __heure); };
    if (!sessionStorage.getItem('nouveau')) localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); sessionStorage.setItem('intro', '1');
    window.att = ms => new Promise(r => setTimeout(r, ms)); const plat = window.plat = t => t.replace(/\s+/g, ' ').trim();
    window.texte = s => { const e = typeof s === 'string' ? document.querySelector(s) : s; if (!e || !e.getClientRects().length) return null; const o = [...e.querySelectorAll('x-odo')].map(x => [x, x.innerText]); return plat(o.reduce((t, [x, l]) => t.replace(l, x.getAttribute('aria-label')), e.innerText)); }; window.textes = s => [...document.querySelectorAll(s)].map(texte);
    window.brut = s => plat(document.querySelector(s).textContent); window.finir = (r, x = {}) => { __heure += 60000; const o = JOURNAL.find(j => j.resultat === 'en_cours'); JOURNAL.push({...o, date: new Date(__heure - 5 * 3600000).toISOString(), fin: new Date(__heure).toISOString(), resultat: r > 0 ? 'gagne' : 'perdu', r, ...x}); __heure += 60000; rendre(); };
    window.ordre = () => { const a = marche('GC=F'), e = a.echelles['1h']; Object.assign(e, {decision: 'ACHAT', valide: true, stop: e.prix * .98, tp1: e.prix * 1.02, tp2: e.prix * 1.04, risque: .005, alertes: [], confirme_par: [], validation: {proba_esperance_pos: .98, nb_trades: 60, taux_reussite: .55, profit_factor: 2, annees_testees: 2, valide: true, motifs: []}}); a.intraday.ouvert = true; a.levier_max = 20; VUES.delete(a); rendre(); };
  }, g);
  let p; const ouvrir = async () => { p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); p.on('console', m => m.type() === 'error' && R.erreurs.push(m.text() + ' ' + (m.location().url || ''))); await p.goto(url); await p.waitForFunction(() => typeof CHARGE !== 'undefined' && CHARGE); await p.waitForTimeout(600); };
  await ouvrir();
  const att = ms => p.waitForTimeout(ms), f = async (nom, code, x) => { try { R[nom] = await p.evaluate(code, x); } catch(e) { R[nom] = 'ERREUR ' + e.message.split('\n')[0]; } };
  const pousser = async s => { await p.locator(s).first().click({timeout: 1500}).catch(() => R.erreurs.push('rien à toucher : ' + s)); await att(500); };
  const taper = async (s, v) => { await p.locator(s).fill(v, {timeout: 1500}).catch(() => R.erreurs.push('rien où écrire : ' + s)); await att(60); };
  const demande = nom => f(nom, () => texte('[data-demande-solde]')), argent = nom => f(nom, async () => { ouvrirOnglet('resultats', {anim: false}); ouvrirSous('bilan'); await att(400); return texte('#argent'); });
  const onglet = o => p.evaluate(o => ouvrirOnglet(o, {anim: false}), o);
  const HISTOIRE = {};
  // ---- premier lancement après la mise à jour : 100 € de capital réglés avant, aucun solde
  await p.evaluate(() => { store.set('capital', 100); rendre(); });
  await demande('au_depart'); await f('pastille_avant', () => brut('#btnCapital')); await argent('vide');
  await pousser('#argent [data-solde]'); await f('premiere_feuille', () => [texte('#feuilleTete'), textes('#feuilleCorps label > span'), document.querySelector('#sDepart').value, document.querySelector('#sSolde').value, getComputedStyle(document.querySelector('#sSolde')).fontSize]);
  await pousser('#sOk'); await f('rien_tape', () => [document.querySelector('#feuille').open, store.get('soldes', []).length, textes('#toasts .toast').pop()]);
  await taper('#sSolde', '112,40'); await f('apercu', () => texte('#sApercu')); await pousser('#sOk'); await argent('premier'); await f('pastille', () => brut('#btnCapital')); await f('enregistre', () => store.get('soldes', []).map(x => [x.v, x.m]));
  // ---- un trade se termine : on demande, partout où il faut
  await onglet('maintenant'); await p.evaluate(() => finir(2)); await demande('fin'); await f('fin_boutons', () => textes('[data-demande-solde] button'));
  await f('fin_ailleurs', async () => { const r = []; for (const o of ['positions', 'resultats']) { ouvrirOnglet(o, {anim: false}); await att(200); r.push([...document.querySelectorAll('[data-demande-solde]')].filter(e => e.getClientRects().length).length); } ouvrirOnglet('maintenant', {anim: false}); return r; });
  await pousser('[data-demande-solde] [data-solde-tard]'); await demande('plus_tard'); await p.evaluate(() => { avancer(13); rendre(); }); await demande('redemande');
  await pousser('[data-demande-solde] [data-solde-tard]'); await p.evaluate(() => finir(-1)); await demande('un_autre');
  await pousser('[data-demande-solde] [data-solde]'); await f('feuille_fin', () => [texte('#feuilleTete'), document.querySelector('#sDepart')]);
  await taper('#sSolde', '150'); await pousser('#sBouger'); await taper('#sMouv', '50'); await f('apercu_depot', () => texte('#sApercu')); await pousser('#sOk'); await demande('repondu'); await argent('apres_depot');
  await onglet('maintenant'); await p.evaluate(() => { avancer(1); finir(-1); }); await pousser('[data-demande-solde] [data-solde-pas-pris]'); await demande('pas_pris'); await f('pas_pris_solde', () => store.get('soldes').length);
  await f('recharger', () => { avancer(30); finir(1); return true; }); await demande('le_lendemain');
  // ---- une erreur de frappe se corrige
  await argent('avant_erreur'); await pousser('#argent [data-solde]'); await taper('#sSolde', '1500'); await pousser('#sOk'); await argent('erreur'); await f('ouvre_histoire', () => { document.querySelector('#argent details').open = true; });
  await pousser('#argent [data-solde-retirer]'); await f('question', () => texte('dialog[open]')); await f('oui', async () => { const b = [...document.querySelectorAll('dialog[open] button')].find(b => /^(Retirer|Effacer)$/i.test(b.textContent.trim())); b.click(); await att(500); }); await argent('corrige');
  // ---- la mise
  await onglet('maintenant'); await p.evaluate(() => ordre()); await att(300);
  const carte = nom => f(nom, () => ({hero: texte('#hero .detail'), chiffres: textes('#hero .chiffres > div'), grille: textes('#ordres .carte.ordre .grille > *'), etapes: textes('#ordres .carte.ordre .etapes li')}));
  await carte('exemple'); await pousser('#hero [data-mise]'); await f('feuille_mise', () => [texte('#feuilleTete'), document.querySelector('#mMise').value, textes('#feuilleCorps [data-part]')]);
  await taper('#mMise', '100'); await f('mise_apercu', () => texte('#mOut')); await pousser('#mOk'); await carte('mise'); await f('attendu', () => { const x = plan(valides()[0]); return {q: environ(x.unites), perte: euros(x.perte), gain: euros(x.gain)}; });
  await pousser('#hero [data-guide]'); await pousser('#gSuiv'); await pousser('#gSuiv'); await f('guide', () => [texte('#gCorps'), document.querySelector('#gMise').value, document.querySelector('#gCorps [data-copie]').dataset.copie]);
  await taper('#gMise', '50'); await f('guide_50', () => [texte('#gOut'), document.querySelector('#gCorps [data-copie]').dataset.copie]); await pousser('#gSuiv'); await f('guide_stop', () => texte('#gCorps')); await pousser('#gSuiv'); await f('guide_tp', () => texte('#gCorps')); await pousser('#gSuiv'); await f('guide_fin', () => texte('#gCorps')); await pousser('#gSuiv'); await pousser('#gSuiv'); await att(400);
  // ---- la position : suivie avec la mise tapée, fermée avec le solde
  await f('position', () => [texte('#positions .pos .pnl'), texte('#positions .pos .meta'), store.get('positions').map(x => [x.mise, +x.qte.toPrecision(4)]), textes('#resumePos .resume > div')]);
  await f('position_monte', async () => { const p = store.get('positions')[0]; for (const e of Object.values(marche('GC=F').echelles)) e.prix = p.entree * 1.01; VUES.delete(marche('GC=F')); rendre(); await att(1200); return texte('#positions .pos .pnl'); });
  await f('vieille_position', async () => { const l = store.get('positions'); store.set('positions', [{...l[0], id: 'v', mise: undefined, qte: .0758}]); rendre(); await att(200); const r = texte('#positions .pos .pnl'); store.set('positions', l); rendre(); return r; });
  await pousser('#positions [data-mise-pos]'); await taper('#mMise', '80'); await pousser('#mOk'); await f('mise_corrigee', () => store.get('positions').map(x => x.mise));
  await pousser('#positions [data-cloturer]'); await f('cloture', () => [texte('#feuilleTete'), textes('#feuilleCorps button'), !!document.querySelector('#cPrix')]); await taper('#sSolde', '130,20'); await pousser('#sOk'); await f('cloturee', () => [store.get('positions').length, store.get('soldes').slice(-1)[0].n, texte('#bilanPerso')]); await argent('apres_cloture');
  await onglet('maintenant'); await demande('cloture_reglee');
  // ---- « Sors maintenant » : « C'est fait », puis le solde
  await f('sors', () => { finir(.5, {resultat: 'sorti', sortie_prix: 100, motif: 'le signal est retombé'}); return [texte('#hero h1'), texte('[data-demande-solde]')]; });
  await pousser('#hero [data-sortie-vue]'); await f('sors_feuille', () => [document.querySelector('#feuille').open, texte('#feuilleTete'), !!document.querySelector('#sSolde')]); await pousser('#sTard'); await demande('sors_plus_tard');
  await p.evaluate(() => { avancer(13); rendre(); }); await demande('sors_redemande');
  await p.evaluate(() => finir(.5, {resultat: 'sorti', sortie_prix: 100, motif: 'le signal est retombé'})); await att(300); await pousser('#hero [data-fermer-pas]'); await f('pas_a_pas', () => texte('#feuilleCorps .kpis')); await pousser('#feuilleCorps [data-sortie-vue]'); await att(400); await f('pas_a_pas_solde', () => [document.querySelector('#feuille').open, !!document.querySelector('#sSolde')]); await pousser('#sPas'); await demande('sors_pas_pris');
  // ---- plus un seul euro inventé dans les résultats, et tout le monde d'accord sur le total
  await f('euros_ailleurs', async () => { const r = {}, relever = (nom, e) => { const t = e.innerText.replace(/\s+/g, ' '); r[nom] = (t.match(/.{0,40}\d €/g) || []); };
    ouvrirOnglet('resultats', {anim: false}); for (const s of ['bilan', 'semaines', 'analyse']) { ouvrirSous(s); await att(300); relever(s, document.querySelector(`[data-sous="${s}"]`)); } 
    ouvrirSous('bilan'); r.bilan = []; for (const z of ['#perf', '#perfListe']) { relever('z', document.querySelector(z)); r.bilan.push(...r.z); } delete r.z; relever('en_cours', document.querySelector('#enCoursRes')); const d = document.createElement('div'); d.innerHTML = scenesRecap(perfParSemaine().slice().reverse().find(s => s.ordres.length > 1) || perfParSemaine()[0]).map(s => s.h).join(' '); r.recap = d.textContent.match(/.{0,40}\d\s€/g) || []; return r; });
  await f('total', () => [texte('#perf [data-total]'), rr(ordresFinis().reduce((t, j) => t + j.r, 0)).replace(/\s/g, ' ')]);
  await f('semaine', async () => { ouvrirSous('semaines'); await att(300); return texte('#semPerf'); });
  await f('mois', async () => { ouvrirOutil('objectif'); await att(400); return texte('#objectif'); });
  // ---- le transfert vers un autre appareil
  await f('code', async () => { let code = ''; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { code = t; }}}); ouvrirReglages(); document.querySelector('#rExport').click(); await att(100); const avant = [store.get('soldes'), store.get('mise')]; store.set('soldes', []); store.set('mise', 0);
    document.querySelector('#rImport').click(); document.querySelector('#rCode').value = code; document.querySelector('#rValider').click(); await att(500); return [JSON.stringify([store.get('soldes'), store.get('mise')]) === JSON.stringify(avant), avant[0].length > 2]; });
  // ---- tout nouveau : on ne demande que le solde, et rien n'est obligatoire
  await f('nouveau', async () => { ouvrirReglages(); await att(100); const champs = textes('#feuilleCorps label > span'); fermerFeuille(); await att(500); localStorage.removeItem('soldes'); localStorage.removeItem('capital'); localStorage.removeItem('mise'); rendre(); const vide = brut('#btnCapital'); bienvenue(); await att(300); const l = textes('#feuilleCorps label > span'); document.querySelector('#bSolde').value = '87,5'; document.querySelector('#bOk').click(); await att(500); return [champs, vide, l, store.get('soldes').map(x => x.v), brut('#btnCapital')]; });
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def visite(tmp_path_factory):
    r = naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("solde")))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return r


def test_aucune_erreur(visite):
    assert [e for e in visite["erreurs"] if "fonts.g" not in e] == [] and [k for k, v in visite.items() if str(v).startswith("ERREUR")] == []


def test_rien_n_est_demande_pour_les_vieux_trades(visite):
    """Catch : à la première ouverture, l'appli réclame le solde pour un trade fini il y a six jours."""
    assert visite["au_depart"] is None and "Note ton solde" in visite["vide"] and "€" not in visite["vide"].replace("(€)", "")


def test_le_premier_solde(visite):
    tete, champs, depart, solde, taille = visite["premiere_feuille"]
    assert "Ton solde" in tete and [c.lower() for c in champs] == ["solde du compte (€)", "au départ, tu avais mis (€)"] and depart == "100" and solde == "" and float(taille[:-2]) >= 16
    assert visite["rien_tape"][:2] == [True, 0]
    assert visite["apercu"] == "Depuis le départ : +12,40 €" and visite["enregistre"] == [[100, 0], [112.4, 0]]
    assert "112,40 €" in visite["premier"] and "+12,40 €" in visite["premier"] and visite["pastille"].endswith("112,40 €")


def test_le_solde_est_demande_a_chaque_fin_de_trade(visite):
    """« Ok à chaque fin de trade c'est bon » (28/12/2026)."""
    assert "gagné" in visite["fin"] and "solde" in visite["fin"] and [b.lower() for b in visite["fin_boutons"]] == ["mettre à jour", "plus tard", "je ne l'ai pas pris"] and visite["fin_ailleurs"] == [1, 1]
    assert visite["plus_tard"] is None and "gagné" in visite["redemande"]
    assert "2 trades" in visite["un_autre"] and visite["repondu"] is None                       # un autre trade se termine : on redemande tout de suite, une seule fois pour les deux
    assert visite["pas_pris"] is None and visite["pas_pris_solde"] == 3 and visite["le_lendemain"]
    assert visite["cloture_reglee"] is None


def test_l_argent_ajoute_n_est_pas_un_gain(visite):
    assert visite["feuille_fin"][1] is None and visite["apercu_depot"] == "Depuis la dernière fois : −12,40 €"
    assert "150 €" in visite["apres_depot"] and re.search(r"DEPUIS LE DÉPART 0 €", visite["apres_depot"])


def test_une_erreur_se_corrige(visite):
    assert "1 500 €" in visite["erreur"] and "?" in visite["question"]
    assert visite["corrige"].split("NOTÉ")[0] == visite["avant_erreur"].split("NOTÉ")[0]


def test_la_mise_est_a_toi(visite):
    """Plus de quantité conseillée : une mise tapée, et ce qu'elle peut perdre ou gagner, « environ »."""
    e, m, a = visite["exemple"], visite["mise"], visite["attendu"]
    assert "xemple" in e["hero"] and "conseill" not in json.dumps(visite["mise"], ensure_ascii=False)
    assert visite["feuille_mise"][1] == "" and [x.lower() for x in visite["feuille_mise"][2]] == ["10 %", "25 %", "50 %", "tout"]
    assert f"environ {a['perte']}".replace("\u00a0", " ") in visite["mise_apercu"] and a["perte"].replace("\u00a0", " ") == "40 €"
    assert "Ta mise : 100 €" in m["hero"] and f"environ {a['q']}" in m["hero"] and "xemple" not in m["hero"]
    assert m["chiffres"][3] == "SI STOP TOUCHÉ ≈ −40 €"
    assert m["grille"] == ["TA MISE 100 € changer", f"QUANTITÉ ≈ {a['q']} levier 20:1", "SI STOP TOUCHÉ ≈ −40 € sans les frais", "SI OBJECTIF TOUCHÉ ≈ +80 € 2,0 fois le risque"]


def test_le_guide_suit_la_mise(visite):
    g, mise, copie = visite["guide"]
    assert mise == "100" and copie == visite["attendu"]["q"] and "environ 20 €" in visite["guide_50"][0] and float(visite["guide_50"][1].replace(",", ".")) == pytest.approx(float(copie.replace(",", ".")) / 2, rel=.1)
    assert "environ 20 €" in visite["guide_stop"] and "environ 40 €" in visite["guide_tp"] and "50 €" in visite["guide_fin"]


def test_une_position_suit_ta_mise(visite):
    pnl, meta, stock, resume = visite["position"]
    assert "mise 50 €" in meta and stock[0][0] == 50 and visite["position_monte"].startswith("≈ +10 €")
    assert "€" not in visite["vieille_position"] and "R" in visite["vieille_position"]             # notée avant : la quantité était celle de l'appli, pas la tienne
    assert visite["mise_corrigee"] == [80]


def test_fermer_une_position_demande_le_solde(visite):
    tete, boutons, prix = visite["cloture"]
    assert "solde" in tete and prix is False and [b.lower() for b in boutons if b][-3:] == ["enregistrer", "plus tard", "je ne l'ai pas pris"]
    n, nom, bilan = visite["cloturee"]
    assert n == 0 and nom and nom in bilan and "−19,80 €" in bilan and "130,20 €" in visite["apres_cloture"]


def test_sors_maintenant_puis_le_solde(visite):
    assert visite["sors"][0].startswith("Sors") and visite["sors"][1] is None                     # la position est encore ouverte : trop tôt pour le solde
    assert visite["sors_feuille"][0] and visite["sors_feuille"][2] and visite["sors_plus_tard"] is None and visite["sors_redemande"]
    assert "€" not in visite["pas_a_pas"] and visite["pas_a_pas_solde"] == [True, True] and visite["sors_pas_pris"] is None


def test_plus_d_euros_inventes(visite):
    """« Tu peux pas trop estimer combien j'ai mis, combien j'ai gagné exactement » : les ordres de l'appli se comptent en gagnés, perdus et R."""
    e = visite["euros_ailleurs"]
    assert e["bilan"] == e["analyse"] == e["en_cours"] == e["recap"] == [] and all("Ton solde cette semaine-là" in x for x in e["semaines"]), e
    assert visite["total"][0] == visite["total"][1] and " R" in visite["semaine"]


def test_le_mois_vient_du_solde(visite):
    assert "−19,80 €" in visite["mois"] and "imite de perte" not in visite["mois"]                 # pas de limite tant qu'on n'en a pas choisi une : une seule perte la dépassait


def test_le_code_emporte_le_solde(visite):
    assert visite["code"] == [True, True]


def test_au_premier_lancement(visite):
    reglages, vide, champs, soldes, pastille = visite["nouveau"]
    assert "CAPITAL CONSACRÉ AU TRADING (€)" not in reglages and "€" not in vide and [c.lower() for c in champs if c] == ["ton solde sur capital.com (€), facultatif"] and soldes == [87.5] and pastille.endswith("87,50 €")
