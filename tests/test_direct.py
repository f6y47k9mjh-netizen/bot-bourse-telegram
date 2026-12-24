"""Les prix en direct des cryptos (réglage, éteint au départ), dans un vrai navigateur face à un faux Coinbase. Sauté si Node ou Playwright est absent."""
import pytest

from test_page_navigateur import fabriquer, naviguer, playwright

pytestmark = pytest.mark.skipif(not playwright(), reason="Node ou Playwright absent")

VISITE = r"""
const {chromium} = require('playwright');
(async () => {
  const url = process.argv[1], R = {erreurs: []}, b = await chromium.launch(), c = await b.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true}), ws = [];
  await c.addInitScript(() => { localStorage.setItem('bienvenue', '1'); localStorage.setItem('installMasque', 'true'); sessionStorage.setItem('intro', '1'); });
  await c.routeWebSocket(/.*/, w => { const x = {url: w.url(), envois: [], ferme: false, w}; ws.push(x); w.onMessage(m => x.envois.push(JSON.parse(m))); w.onClose(() => { x.ferme = true; w.close(); }); });
  const envoyer = m => ws[ws.length - 1].w.send(JSON.stringify(m)), prixDe = (t, p) => envoyer({type: 'ticker', product_id: t, price: String(p), time: new Date().toISOString()});
  const p = await c.newPage(); p.on('pageerror', e => R.erreurs.push(e.message)); const dit = (code, x) => p.evaluate(code, x).catch(e => 'ERREUR ' + e.message.split('\n')[0]);
  // une machine chargée peut figer la page deux secondes : on attend le résultat (15 s au plus), pas une durée. S'il n'arrive jamais, l'essai échoue
  const jusqua = (code, x) => p.waitForFunction(code, x, {timeout: 15000}).catch(() => {}), liaisons = async f => { for (let i = 0; i < 150 && !f(); i++) await p.waitForTimeout(100); };
  await p.goto(url); await p.waitForFunction(() => CHARGE); await p.waitForTimeout(1200);
  const lu = () => ({btc: document.querySelector('#marches [data-marche="BTC-USD"] [data-v]').textContent, or: document.querySelector('#marches [data-marche="GC=F"] [data-v]').textContent, messages: document.querySelectorAll('#toasts > *').length,
    ordres: JSON.stringify(DATA.actifs.flatMap(a => Object.entries(a.echelles).map(([tf, e]) => [a.ticker, tf, e.decision, e.valide, e.stop, e.tp2]))), journal: JSON.stringify(JOURNAL), jour: marche('BTC-USD').intraday.variation_jour});
  await dit(() => { ouvrirOnglet('marches', {anim: false}); }); await p.waitForTimeout(300); R.avant = await dit(lu); R.eteint = ws.length;
  await dit(() => ouvrirReglages()); await p.waitForTimeout(400); await p.click('#rDirect').catch(e => R.erreurs.push('pas de bouton')); await dit(() => fermerFeuille()); await p.waitForTimeout(500);
  if (!ws.length) { console.log(JSON.stringify(R)); await b.close(); return; }
  R.demande = [ws[0].url, ws[0].envois];
  const p0 = await dit(() => marche('BTC-USD').prix), p1 = Math.round(p0 * 101) / 100, attendu = x => dit(v => prix(v), x);
  prixDe('BTC-USD', p1); prixDe('BTC-USD', 'abc'); prixDe('INCONNU-USD', 5); envoyer({type: 'subscriptions'}); ws[0].w.send('pas du json'); await p.waitForTimeout(1600);
  R.attendu = await attendu(p1); await jusqua(v => document.querySelector('#marches [data-marche="BTC-USD"] [data-v]').textContent === v, R.attendu); R.apres = await dit(lu); R.p = [p0, p1];
  await dit(() => charger()); await p.waitForTimeout(400); R.analyse = await dit(lu);                                                    // l'analyse suivante ne ramène pas l'ancien prix
  await dit(() => ouvrirSalle('BTC-USD')); await p.waitForTimeout(1500); const p2 = Math.round(p0 * 102) / 100; prixDe('BTC-USD', p2); R.salle_attendu = await attendu(p2);
  await dit(() => { window.salleLue = () => { const g = GT.get('BTC-USD'); return [document.querySelector('[data-t="BTC-USD"] .t-prix b').textContent, prix(g.d.c[g.d.c.length - 1])]; }; });
  await jusqua(v => salleLue().every(x => x === v), R.salle_attendu); R.salle = await dit(() => salleLue()); await dit(() => fermerSalle(true));
  await dit(() => { window.__dessins = 0; const d = rendre; window.rendre = (...a) => { __dessins++; return d(...a); }; }); await p.waitForTimeout(1500); await dit(() => { __dessins = 0; });
  for (let i = 0; i < 20; i++) { prixDe('BTC-USD', p2 + i / 100); await p.waitForTimeout(50); } await p.waitForTimeout(1200); await jusqua(() => __dessins > 0); R.rafale = await dit(() => __dessins);
  await dit(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(400); await liaisons(() => ws[0].ferme); R.cache = [ws.length, ws[0].ferme];
  await dit(() => { delete document.hidden; document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(500); await liaisons(() => ws.length > 1); R.retour = ws.length;
  await ws[ws.length - 1].w.close(); await p.waitForTimeout(3200); await liaisons(() => ws.length > 2); R.coupure = ws.length;
  await dit(() => ouvrirReglages()); await p.waitForTimeout(400); await p.click('#rDirect'); await p.waitForTimeout(400); await liaisons(() => ws[ws.length - 1].ferme); R.arret = [ws.length, ws[ws.length - 1].ferme, await dit(() => store.get('direct', null))];
  console.log(JSON.stringify(R)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def direct(tmp_path_factory):
    return naviguer(VISITE, fabriquer(tmp_path_factory.mktemp("direct")))


def test_eteint_au_depart(direct):
    assert direct["erreurs"] == [] and direct["eteint"] == 0


def test_demande_les_cryptos_de_l_appli_a_coinbase(direct):
    url, envois = direct["demande"]
    assert url.startswith("wss://ws-feed.exchange.coinbase.com") and envois == [{"type": "subscribe", "product_ids": ["BTC-USD"], "channels": ["ticker_batch"]}]


def test_le_prix_bouge_sans_attendre_l_analyse(direct):
    assert direct["apres"]["btc"] == direct["attendu"] != direct["avant"]["btc"] and direct["apres"]["or"] == direct["avant"]["or"]
    v0, v1 = direct["avant"]["jour"], direct["apres"]["jour"]
    assert (1 + v1) / (1 + v0) == pytest.approx(direct["p"][1] / direct["p"][0], rel=1e-6)                                     # la variation du jour suit


def test_les_ordres_et_les_messages_ne_changent_pas(direct):
    """Catch : un prix en direct qui valide, retire ou annonce un ordre à la place de l'analyse."""
    assert direct["apres"]["ordres"] == direct["avant"]["ordres"] and direct["apres"]["journal"] == direct["avant"]["journal"] and direct["apres"]["messages"] == 0


def test_l_analyse_suivante_ne_ramene_pas_l_ancien_prix(direct):
    assert direct["analyse"]["btc"] == direct["attendu"]


def test_le_graphique_de_la_salle_suit(direct):
    assert direct["salle"] == [direct["salle_attendu"]] * 2


def test_une_mise_a_jour_par_seconde_au_plus(direct):
    """Catch : un dessin par message reçu : le téléphone chauffe."""
    assert 1 <= direct["rafale"] <= 4


def test_connexion_seulement_a_l_ecran_et_reprise(direct):
    assert direct["cache"] == [1, True] and direct["retour"] == 2 and direct["coupure"] == 3


def test_s_eteint(direct):
    assert direct["arret"] == [3, True, False]
