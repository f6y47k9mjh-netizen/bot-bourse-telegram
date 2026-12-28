# Signaux de trading : or, matières premières, indices, forex, crypto

Logiciel d'aide à la décision. Il indique **quand** se positionner (achat, vente ou neutre),
**à quel niveau sortir** (stop et objectifs), **combien** engager et **avec quel produit** depuis la France.

> ⚠️ Aucun logiciel ne garantit des gains. Les marchés sont en grande partie imprévisibles, et la plupart des
> traders particuliers perdent de l'argent, en particulier avec effet de levier (CFD). Cet outil sert à
> appliquer une méthode disciplinée. Il ne prédit pas l'avenir, et ceci n'est pas un conseil en investissement.

## Ce que fait le logiciel

| Brique | Contenu |
|---|---|
| **20 actifs** | Solana, Dogecoin, Or, argent, platine, mines d'or (GDX), cuivre, WTI, Brent, gaz, blé, maïs, S&P 500, Nasdaq 100, CAC 40, DAX, EUR/USD, USD/JPY, Bitcoin, Ethereum |
| **12 stratégies reconnues** | Croisement MM 50/200, Turtle Donchian 55/20, momentum 12-1, MACD + filtre EMA100, RSI(2) de Connors, Bollinger en retour à la moyenne (si ADX < 20), ADX directionnel, Supertrend, **retracement de Fibonacci (zone 50-61,8 %)**, **Ichimoku**, **EMA 9/21**, **cassure après compression de Bollinger**. Leur poids dans le vote est leur ratio de Sharpe sur chaque marché et chaque échelle : les stratégies perdantes sont exclues automatiquement. |
| **Sélection par backtest** | Chaque stratégie est testée sur environ 12 ans pour **chaque actif**, frais inclus. Son poids dans le vote est son ratio de Sharpe : une stratégie non rentable sur un actif est exclue pour cet actif |
| **Validation honnête** | Les poids sont appris sans la dernière année, puis testés sur celle-ci (hors échantillon) et comparés à l'achat-conservation |
| **Intermarché** | Tendance du dollar (DXY), des taux US 10 ans et niveau du VIX. Exemple pour l'or : dollar et taux en baisse = favorable |
| **Actualités** | Google News sur 48 h (relu toutes les 10 minutes ; si une lecture est refusée, les derniers articles servent encore), sentiment (anglais et français) avec des mots-clés propres à chaque actif (Fed, OPEP, guerre, flux ETF…) et détection des événements à risque (FOMC, CPI, NFP, BCE, OPEP, géopolitique) |
| **Gestion du risque** | Stop à 2 × ATR, TP1 à 2 × ATR (on sécurise 50 %), TP2 à 4 × ATR. Taille calculée pour risquer **1 % du capital** par trade, sans levier |
| **Alertes** | Volatilité extrême, surachat ou survente, signal porté par trop peu de stratégies, ensemble perdant sur la dernière année |

Score final = 70 % technique + 15 % intermarché + 15 % actualités. ACHAT si le score est ≥ +0,30, VENTE si ≤ −0,30.
Tous ces réglages se trouvent dans `trading/config.py`.

## Le site web et les alertes (rien à installer)

Toutes les 2 minutes environ, GitHub refait l’analyse sur 3 échelles d'ordres (15 min, 1 h, 4 h ; le 1 jour ne sert plus qu'à confirmer la tendance de fond), avec des ordres prêts pour Capital.com (stop loss, take profit, et ce que ta mise peut à peu près perdre ou gagner), et met à jour le site :
**https://f6y47k9mjh-netizen.github.io/bot-bourse-telegram/**

Une seule tâche fait ce travail en continu (`.github/workflows/signaux-trading.yml`) ; elle se relance elle-même toutes les
6 heures environ, et à chaque nouvelle version. GitHub n'en laisse jamais tourner deux à la fois (« concurrency ») : une
deuxième attend son tour, sinon chaque ordre sonnerait deux fois.

- **Maintenant** : la consigne du moment en clair (« Rien à faire », ou l'ordre à passer avec sa courbe), quatre chiffres
  (marchés ouverts, presque validés, trades en cours, à surveiller) et le premier marché à surveiller. En dessous :
  l'agenda des annonces économiques, chaque ordre validé avec
  sa règle risque / gain, ta mise, ce qu'elle peut à peu près perdre ou gagner, le plan pas à pas pour Capital.com, et les boutons
  « Passer l'ordre », « Puis-je entrer ? », graphique et copier les niveaux. **Trades en cours** : chaque ordre donné par l'appli et pas encore terminé,
  suivi en direct (résultat en R, et en € approchés si tu l'as noté avec ta mise ; jauge stop → objectif, distance restante, courbe).
  Puis les presque validés, les ordres déjà donnés et les prix à surveiller.
- **Positions** : tes trades suivis en direct (résultat approché, jauge stop → objectif, conseil du moment : remonter le
  stop, signal retourné…), le résumé (résultat en cours, solde), **ton bilan** (chaque trade terminé, avec le
  solde Capital.com noté à ce moment-là) et une **calculatrice de position**.
- **Marchés** : les 20 marchés, filtres par famille, favoris, recherche, signal sur chaque échelle (15 min, 1 h, 4 h,
  1 jour) en un coup d'œil. Un appui ouvre la **fiche du marché** : graphique en chandeliers interactif (toucher ou
  survoler pour lire ouverture / haut / bas / clôture), stop et objectif tracés, lecture par échelle, méthodes
  d'analyse, actualités.
- **Résultats**, en 5 onglets : **Bilan** (performances réelles, courbe, trades en cours, tous les ordres),
  **Semaines** (semaine par semaine), **Analyse** (tableau de bord, comparaison, heures des ordres), **Fiabilité** (ce que
  promettent les tests face à ce qui s'est vraiment passé, et ce que l'appli a appris de ses erreurs), **Apprendre**
  (école du trading et lexique).
- **Outils** : tout ce qui est en plus, pour que les pages de base restent simples.
  - **Radar des ordres** : chaque marché est un point ; plus il est près du centre, plus un ordre est proche. Un appui
    montre ce qu'il lui manque, règle par règle.
  - **Demande-moi** : une question avec tes mots (« pourquoi j'ai pas d'ordre ? », « l'or est ouvert ? », « combien je
    risque ? ») et l'appli répond avec les chiffres du moment. Tout se passe dans le téléphone : rien n'est envoyé.
  - **Alertes sur ton iPhone** : tire la ligne jusqu'à un prix, le téléphone sonne quand il est touché, même appli fermée.
    Pareil quand un trade noté dans Positions touche son stop ou son objectif (voir plus bas).
  - **Bonnes heures** (un cadran de 24 h par marché : quand il bouge le plus, sur 2 ans) et **Saisons** (les mois où il
    monte ou baisse le plus souvent, sur 10 ans de prix). Pour information : les ordres ne s'en servent pas.
  - Point du jour, actus, baromètre, horloge des marchés, qui bouge avec qui, fil en direct, objectif du mois et
    simulateur « Et si tu suivais tous les ordres ? », chacun sur sa page.
- Le choix **Tout / 15 min / 1 h / 4 h** n'est affiché que sur Maintenant, où il trie les ordres. Partout ailleurs (Marchés,
  bandeau des prix, mode veille, pastille du nombre d'ordres), les trois échelles comptent toujours ensemble.
- **Réglages** : solde, mise, levier, thème clair / sombre / automatique, notifications, son, et **transfert** des
  positions et du bilan vers un autre appareil (code à copier-coller).
- **Passer l'ordre pas à pas** : depuis chaque ordre, un mode plein écran en 6 étapes (le nom à chercher sur
  Capital.com, le sens, ta mise, le stop loss, le take profit, la vérification), en très gros chiffres avec un
  bouton « Copier » à chaque étape ; à la fin, le trade est ajouté à « Mes positions ».
- **Horloge des marchés** (heure de Paris) : ce qui est ouvert ou fermé (crypto, Asie, Europe, Wall Street, or /
  pétrole / devises) et dans combien de temps ça ouvre ou ferme.
- **Bandeau des prix** qui défile, **carte thermique** des marchés (variation du jour), **graphique de l'ordre** dans la
  consigne du moment, **jauge de fiabilité** circulaire, chiffres à rouleaux, écran d'ouverture animé.
- **Salle des marchés** (bouton en haut, ou touche S) : sur téléphone, les 20 marchés en plein écran, un par page, avec
  grand graphique en chandeliers ; on glisse de l'un à l'autre. Sur ordinateur : un mur de graphiques.
- **Simulateur « Et si tu suivais tous les ordres ? »** (Outils) : 2 000 avenirs tirés au hasard sur 1 à 12 mois,
  en éventail, d'après les vrais ordres (par défaut) ou d'après les tests (optimiste).
- **Mise dosée par l'examen à l'aveugle** : le réglage du stop est choisi parmi 18 sur les 2 premiers tiers des trades
  testés ; le dernier tiers, jamais utilisé pour ce choix, sert d'examen. Mise pleine (1 %) seulement si l'ordre y est
  gagnant à 75 % ou plus ; sinon demi-mise (0,5 %). Le nombre d'ordres ne change pas. (Dosage gardé pour les calculs du
  robot : depuis le 28/12/2026, l'appli ne conseille plus de taille, c'est toi qui choisis ta mise.)
- **Mode veille** : écran noir toujours allumé (le téléphone ne se met pas en veille), grande horloge, état des marchés,
  compte à rebours ; quand un ordre tombe, l'écran s'illumine en vert ou en rouge, sonne et vibre ; un appui lance
  « Passer l'ordre ».
- **Alertes de prix** : dans Outils, ou depuis la fiche d'un marché (« M'alerter à un prix »). Appli ouverte ou en mode
  veille : son, vibration et message. Appli fermée : une vraie notification, si elles sont activées sur cet appareil.
- **Le point du jour** : résumé rédigé (marchés ouverts, plus forte hausse et baisse, ordres, prochaine annonce,
  résultats des 7 derniers jours).
- **Graphiques pro** : moyennes mobiles 20 et 50, bandes de Bollinger, RSI (panneau dédié), période (tout / 60 / 30
  bougies) ; sur ordinateur, zoom à la molette, déplacement à la souris, double-clic pour tout revoir.
- **Salle des marchés 2.0** : échelle, filtres (signaux, favoris, familles), tri (signal, mouvement, nom), indicateurs ;
  sur ordinateur, un clic sur une tuile ouvre le marché en grand dans la salle (flèches pour passer au suivant) ;
  mise à jour en direct à chaque analyse.
  Rien n'est reconstruit : ta place, ton zoom et ton filtre restent. Toucher « 15 min », « 1 h », « 4 h » ou « 1 jour »
  sous le prix change l'échelle du graphique.
- **Puis-je entrer ?** : les vérifications d'un pro avant d'entrer, en une seconde (ordre valide, marché ouvert,
  prix pas trop loin, annonce proche, jour férié, même pari déjà en cours, risque total, limite de perte du mois), avec un feu vert, orange ou rouge.
- **Revivre un trade** : le film du prix, de l'entrée à la sortie, en plein écran.
- **Chances** : sur chaque trade en cours, la probabilité de toucher l'objectif avant le stop si le prix bouge au hasard.
- **Qui bouge avec qui** (Outils) : les marchés liés entre eux sur 6 mois. Deux marchés très liés, c'est un seul pari joué deux fois.
- **Énergie du jour** (fiche d'un marché) : la part du mouvement habituel d'une journée déjà parcourue.
- **Cryptos en direct** (Réglages, éteint au départ) : le prix de Bitcoin, Ethereum, Solana et Dogecoin toutes les
  5 secondes, envoyé directement par Coinbase quand l'appli est à l'écran. Seul l'affichage bouge : les ordres, les
  résultats et les notifications viennent toujours de l'analyse. Les autres marchés gardent leur rythme de 2 minutes.
- **Ouverture immédiate** : l'appli montre tout de suite les dernières données connues, grisées et sans bouton tant que
  l'analyse du moment n'est pas arrivée (« Mise à jour… »), et marche sans réseau. Une nouvelle version de la page
  s'installe toute seule, sans jamais interrompre une fiche ouverte ou une saisie. Elle ne demande rien à un autre site
  (polices comprises), sauf les cryptos en direct si tu les allumes et le relais des alertes si tu en crées.
- **Fil en direct** (Outils) : la chronologie des ordres donnés, stops, objectifs et annulations.
- **Recherche ⌘K** : marchés et actions (salle, mode veille, calculatrice, réglages, échelle, thème, onglets).
- Ordinateur : recherche rapide avec ⌘K (ou Ctrl+K, ou « / »), touches 1 à 5 pour changer d'onglet, S pour la salle des marchés.
  Téléphone : glisser à gauche / à droite pour changer d'onglet, tirer vers le bas pour actualiser.
- **Alertes par e-mail** : à chaque changement de signal, un commentaire est ajouté au ticket
  « Alertes de trading » (onglet Issues), et GitHub vous l'envoie par e-mail et sur l'appli GitHub.
- Sur téléphone : ouvrir le site, puis « Partager » et « Sur l'écran d'accueil » pour l'avoir comme une appli.
- **Mise à jour automatique** : quand une nouvelle version du code est fusionnée sur main, l'analyse en cours termine proprement son passage, sauvegarde ses calculs et redémarre toute seule sur la nouvelle version (en 2 à 4 minutes, sans tout recalculer).
- Lancer une mise à jour tout de suite : onglet **Actions**, puis « Site & alertes de trading », puis **Run workflow**.

## Notification Claude (toutes les heures)

Une tâche planifiée Claude vérifie toutes les heures s'il y a eu un nouvel ordre et envoie une notification sur le
téléphone (appli Claude) avec le marché, le sens, le prix, le stop et l'objectif, ainsi que les consignes « Sors maintenant » (et l'heure limite pour un rebond). Pour être prévenu **tout de suite**,
utiliser ntfy (ci-dessous).

## Notifications directes sur l'iPhone (sans appli, sans crédit Claude)

L'appli ajoutée à l'écran d'accueil de l'iPhone (Safari → Partager → « Sur l'écran d'accueil », iOS 16.4 ou plus)
peut recevoir de vraies notifications, même fermée. Dans l'appli : Réglages → Notifications sur l'iPhone → Activer.
Le téléphone crée lui-même sa clé et son abonnement et affiche un code `SIG1.…` à coller une fois dans le secret
GitHub `PUSH_IPHONE` (`PUSH_IPHONE_2`, `PUSH_IPHONE_3` pour d'autres appareils). L'analyse l'envoie alors directement
(Web Push, signature VAPID) à chaque nouvel ordre et à chaque « Sors maintenant », en quelques secondes. Dans l'appli, « Sors »
reste affiché jusqu'à ce que tu touches « C'est fait » (sept jours au plus). Le code ne permet que d'envoyer des notifications à cet appareil. Le secret est lu au démarrage de l'analyse : après l'avoir
ajouté, relancer l'analyse (ou attendre la relance automatique, toutes les 6 h). Un « ✅ Notifications activées »
confirme que tout marche.

## Alertes de prix, même appli fermée

Le téléphone n'a aucun serveur à qui parler. Quand tu crées une alerte (ou que tu notes un trade), il **chiffre** sa liste avec
une clé tirée du code `SIG1.…` déjà enregistré, et dépose ce message illisible, à une adresse secrète, sur trois relais publics et
gratuits à la fois (rien à installer, aucun compte) : deux serveurs ntfy en https et un serveur MQTT, tenus par trois opérateurs
différents. Un seul qui marche suffit. Le robot les relève tous à chaque passage et garde la liste la plus récente, la compare aux
prix, bougies de 15 min comprises, et envoie la notification à tous les appareils enregistrés, une seule fois. Si tous les relais
sont en panne, il garde la dernière liste connue ; l'appli la redépose tant que le robot n'a pas dit qu'il l'avait, et le signale au
bout de dix minutes. Le message s'efface tout seul des relais. Voir `trading/alertes.py` et `trading/relais.py`.

Mesuré le 22/12/2026 depuis plusieurs serveurs de GitHub, où tourne le robot : ntfy.sh les refuse (« blocked »), et broker.emqx.io
accepte les messages sans toujours les garder. Ni l'un ni l'autre n'est utilisé. `labo/relais.py` essaie la chaîne complète sur
les vrais relais, puis chaque relais seul ; pour en changer, modifier la liste dans `trading/relais.py` et dans `modele_site.html`
(un test vérifie qu'elles sont identiques).

Délais honnêtes : le robot passe toutes les 2 minutes environ, avec des prix gratuits jusqu'à 10 minutes en retard (cryptos en
direct). Une alerte prévient, elle ne ferme rien : ce qui protège l'argent, c'est le stop posé sur Capital.com.

## Notifications sur le téléphone (ntfy)

1. Installe l'appli gratuite **ntfy** (App Store / Google Play), sans créer de compte.
2. Dans l'appli : **+ / S'abonner à un sujet**, et saisis le sujet : `signaux-586447a8a6`.
3. Tu reçois une notification à chaque nouvel ordre validé (échelles 15 min, 1 h, 4 h). Un appui ouvre le site.

Pour changer de sujet : GitHub → Settings → Secrets and variables → Actions → onglet Variables → `NTFY_TOPIC`.

## Prix en temps réel Capital.com (recommandé)

Sans configuration, l'appli utilise des prix gratuits avec environ 10 minutes de retard (actions, or, pétrole…).
Avec l'API de Capital.com, elle utilise **les prix exacts de Capital.com** au moment de chaque analyse
(toutes les ~5 min). Le stop loss et le take profit affichés sont alors directement au bon niveau.
Le programme ne fait que **lire des prix** : il ne passe jamais d'ordre.

1. Capital.com → Paramètres → **Intégrations API** → Générer une clé (la double authentification doit être activée).
   Choisis un mot de passe personnalisé pour la clé. Conseil : crée-la sur ton **compte démo** si c'est possible.
2. GitHub → dépôt → **Settings → Secrets and variables → Actions → New repository secret**, trois fois :
   `CAPITAL_API_KEY` (la clé), `CAPITAL_IDENTIFIANT` (ton e-mail Capital.com), `CAPITAL_MOT_DE_PASSE` (le mot de passe de la clé).
3. Si la clé est celle du compte démo : onglet **Variables** → `CAPITAL_DEMO` = `1`.

L'appli affiche « prix Capital.com » dans la pastille en haut quand c'est actif.

## Utilisation sur ordinateur (facultatif)

```bash
pip install -r requirements-trading.txt

streamlit run app.py                  # tableau de bord web (graphiques, votes, actus, courbe de capital)
python -m trading                     # tous les signaux en ligne de commande
python -m trading --actif or --backtest   # détail et performance historique de chaque stratégie
python -m trading --capital 25000     # tailles de position adaptées à votre capital
python -m trading --telegram          # option : envoi sur Telegram (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID)
python -m pytest tests                # tests
```

Les tests ouvrent aussi la vraie page dans un navigateur si Node et Playwright sont installés (sinon ils sont sautés) :
toutes les vues sur téléphone et ordinateur (rien hors de l'écran, aucun texte superposé), ouverture avec un réseau lent
ou coupé, nouvelle version publiée pendant la visite, prix en direct, rien de reconstruit quand rien ne change.

Le dossier `labo/` sert de banc d'essai sur GitHub Actions (`.github/workflows/labo.yml`, lancé quand ses fichiers
changent) : les tests que le robot exige avant de démarrer ; un passage complet à blanc sur de vrais prix (`essai.py`),
ouvert page par page dans WebKit, le moteur de Safari sur iPhone (`iphone.py`) ; toutes les visites des tests dans ce même
moteur ; les alertes de bout en bout sur les vrais relais (`relais.py`) ; `comparer.py`, qui rejoue les mêmes instants
passés avec la version en ligne et avec la nouvelle : sans les deux confirmations (la tendance longue, la peur pour les
rebonds), chaque ordre doit être identique, chiffre par chiffre ; avec elles, seuls des ordres non confirmés peuvent
disparaître ; et `rebonds.py`, qui refait l'examen des rebonds, avec et sans leur confirmation, puis rejoue les derniers mois
soir par soir avec le vrai générateur, rappels du matin compris. Ces journaux sont publics : ils ne contiennent que des
résultats, jamais de copie des prix.

Données : Yahoo Finance, avec Stooq en secours, mises en cache dans `~/.cache/trading_or`. Ce sont des cours **quotidiens** :
l'outil vise le swing trading (quelques jours à quelques semaines), pas le scalping.

## Les ordres validés (examen statistique)

**Assoupli le 27/12/2026**, à la demande de l'utilisateur (« entre 8 et 10 ordres par mois »). Rejoué sur 18 mois de vrais prix :

| | avant | après |
|---|---|---|
| ordres ordinaires par mois | environ 5 | environ 6 |
| rebonds par mois (2015-2026) | 1,4 | 2,7 |
| gain moyen d'un ordre ordinaire | +0,10 à +0,12 R | +0,11 R |
| rebonds : gagnants | 79 % | 76 % |
| rebonds : gain par an, 1 % de risque à partager | 1,5 % | 1,3 % |
| rebonds : pire baisse du capital | 1,8 % | 2,8 % |

Ce qui change : 10 trades rejoués suffisent au lieu de 20 (15 au lieu de 30 en 15 min) ; une échelle plus longue qui dit le contraire n'arrête plus
un ordre ; les rebonds regardent aussi le Dow Jones et le Russell 2000, qui ne reçoivent aucun autre ordre. Le reste n'a pas bougé. Ce sont des
moyennes : il restera des semaines calmes. Sur ces 18 mois, le gain des ordres ordinaires vient surtout des neuf premiers mois.

Un signal ACHAT ou VENTE ne devient un **✅ ordre validé** que s'il passe un examen sévère :

1. **Test sans regarder le futur (walk-forward)** : depuis 9 ans, chaque année la méthode apprend uniquement
   sur les années précédentes, puis trade l'année suivante. On récupère ainsi des dizaines de vrais trades « à l'aveugle ».
2. **10 000 simulations (bootstrap)** sur ces trades pour mesurer la probabilité que le gain moyen soit
   réellement positif et non dû à la chance.
3. Conditions : au moins 10 trades (20 avant le 27/12/2026) dans le même sens, probabilité ≥ 95 %, gains au moins 1,4 fois supérieurs aux pertes,
   pas de volatilité extrême.

L'ordre est alors donné prêt à saisir : sens, ordre à cours limité, montant, stop, prise de 50 % du gain
puis stop remonté au prix d'entrée, objectif final.

Filtres supplémentaires :
- **Frais réels** : chaque produit est testé avec son spread Capital.com typique plus 2 pb de glissement. Un produit cher à trader (crypto, gaz, GDX) doit mériter ses frais.
- **Pas de limite de durée** : chaque ordre est testé jusqu'au stop loss ou au take profit, sans clôture forcée (l'ancienne limite de 48 h a été retirée). Pas d'ordres sur 1 jour (cette échelle sert seulement à confirmer). Attention : Capital.com facture des frais de financement pour chaque nuit où une position reste ouverte.
- **Un ordre = un seul trade** : quand un ordre est terminé (stop ou objectif), il n'est plus reproposé même si le marché garde la même direction ; il faut un nouveau signal (la direction change, et au moins 4 bougies passent). Il apparaît dans « Déjà donnés : ne les reprends pas ».
- **Leçons des pertes réelles** : (1) au moins 2 méthodes d'analyse dans le sens de l'ordre (le Brent du 16/12 n'en avait qu'une) ; (2) coupe-circuit : 2 pertes réelles d'affilée sur le même marché, la même échelle et le même sens mettent cette combinaison en pause (14 jours) ; (3) pas de nouvel ordre marché fermé (l'or, dimanche 20/12) ; un ordre donné quand même marché fermé (dernière bougie plus de 90 min avant l'ordre) est **annulé** : retiré de l'affichage, non compté dans les résultats, et un nouvel ordre est donné au vrai prix après la réouverture si le signal tient toujours ; (4) grosse actualité sur le marché : mise réduite de moitié.
- **Un seul ordre ouvert par marché** (analyse de tous les trades réels, 4-17/12) : 14 ordres sur 28 avaient été donnés alors qu'un ordre sur le même marché courait encore ; ordres « empilés » −1,8 R, ordres seuls +0,8 R. Tant qu'un ordre n'est pas terminé, pas de nouvel ordre sur ce marché (toutes échelles) ; si plusieurs échelles valident en même temps, on garde la plus sûre. Chaque ordre mémorise aussi son contexte (fiabilité, méthodes, RSI, actualités) pour les prochaines analyses.
- **Bougies fermées uniquement** : un signal ne se décide qu'à la clôture d'une bougie (15 min, 1 h, 4 h), exactement comme dans les tests. L'ordre se passe au prix actuel avec les mêmes écarts ; si le prix est déjà parti de plus de 0,4 R depuis la clôture, le signal est ignoré (trop tard). Fini les ordres qui apparaissent puis disparaissent 2 minutes après.
- **Niveaux fixes** : tant qu'un ordre est en cours, le site affiche ses niveaux d'origine (stop, objectif) au lieu de les recalculer sur le prix du moment. Si le prix s'est éloigné de plus de 0,4 R du prix de l'ordre : « trop tard pour entrer ».
- **Bilan réel** : chaque ordre conseillé est suivi jusqu'à son stop loss, son take profit ou sa sortie anticipée.
- **Sortie avant l'objectif (« Sors maintenant »)** : comme un trader qui coupe quand la raison du trade disparaît. Chaque règle de stop/objectif est aussi testée avec une sortie à la clôture de la bougie où les méthodes d'analyse ne vont plus dans le sens du trade (« retombe ») ou se retournent (« se retourne »). La sortie n'est retenue, marché par marché et sens par sens, que si elle a fait mieux d'au moins 0,02 R par trade sur les 2 premiers tiers des trades (le dernier tiers reste l'examen à l'aveugle). En direct : décision sur bougie fermée, confirmée 2 analyses de suite ; l'ordre est alors terminé au prix du moment (résultat « sorti », en R réel), l'appli affiche « Sors maintenant », prévient (notification du navigateur, mode veille, tâche Claude horaire, ntfy) et les résultats comptent cette vraie sortie. Le rapport des tests indique pour combien de méthodes la sortie a été retenue et ce qu'elle apporte.
- **Jours fériés des marchés** : pas de nouvel ordre les jours fermés ou écourtés (Jour de l'an, Vendredi saint, Thanksgiving, 24, 25, 26 et 31 décembre, jours fériés américains et européens), sauf cryptos ; mise réduite de moitié du 20 décembre au 2 janvier et les jours fériés. L'appli affiche un bandeau, l'horloge des marchés indique « Férié », et un trade en cours avertit avant une fermeture.
- **Résultats semaine par semaine** : une barre par semaine (vers le haut : gain, vers le bas : perte, en R), le détail de la semaine choisie (jour par jour, chronologie de chaque trade de l'entrée à la sortie, liste des trades), et le total du mois.
- **Récap de la semaine en plein écran** (façon « stories ») : résultat, ordres gagnés et perdus, meilleur trade et trade le plus dur avec leur courbe, résultat par marché, sorties anticipées, et la suite (jours fermés, trades en cours). Partageable.
- **Tableau de bord** : gain moyen, perte moyenne, gains ÷ pertes, résultat moyen par ordre, pire série de pertes, plus grosse baisse, durée moyenne d'un trade, résultat par échelle et par sens.
- **Ton vrai résultat (28/12/2026)** : l'appli ne peut pas connaître ta mise exacte, ni les frais. Elle demande donc ton solde Capital.com à la fin de chaque trade (« Je ne l'ai pas pris » enlève la demande) : gain ou perte depuis le départ, ce mois-ci et trade par trade, frais compris. L'argent ajouté ou retiré est compté à part. Tout reste sur ton appareil.
- **Les ordres de l'appli sont comptés en R** (1 R = ce que coûte un stop touché), jamais en euros.
- **C'est toi qui choisis ta mise** : tu l'écris une fois, l'appli dit à peu près ce qu'elle peut perdre ou gagner, sans les frais, au levier choisi. L'or, le pétrole ou le Bitcoin sont en dollars, l'USD/JPY en yens : tout est converti en euros au cours du jour.
- **Un ordre retiré pendant que tu le passes** est signalé dans le pas à pas : ne le passe pas si ce n'est pas encore fait.
- **Fermer pas à pas** : après un « Sors maintenant », le guide pour clôturer la position sur Capital.com, avec le résultat au prix du moment.
- **Baromètre des marchés** : une jauge (de « très vendeur » à « très acheteur ») et l'ambiance par famille de marchés, sur l'échelle choisie. Ce n'est pas un ordre.
- **Les actus** (Outils) : tous les articles lus par l'appli, avec leur lecture (positive ou négative), filtrables.
- **Objectif et limite de perte du mois** : anneau de progression, et pause conseillée quand la limite est atteinte (réglables).
- **Pendant ce temps** : l'appli comparée à « acheter et garder » l'or, le S&P 500, le Bitcoin et le CAC 40 sur la même période.
- **Quand tombent les ordres** : carte jour × heure (heure de Paris) des ordres donnés.
- **L'école du trading** : 7 leçons courtes avec une question chacune (CFD, stop loss, R, gains et pertes, levier, séries de pertes, sortie anticipée).
- **Typographie** : chiffres et titres en gras (Inter Tight 600 à 700) au lieu des graisses fines.
- **Analyse rapide** : les calculs lourds (tests sur l'historique, choix du stop) sont gardés en cache environ une heure et recalculés de façon étalée ; le signal du moment est recalculé à chaque passage (≈ 15 s une fois le cache rempli). Prix et actualités téléchargés en parallèle. Cryptos en 15 min : 3 ans d'historique Coinbase.
- **Cryptos alignées sur le Bitcoin** : pas d'achat d'une autre crypto quand le Bitcoin est vendeur sur la même échelle (et inversement).
- **Actualités et contexte macro sur toutes les échelles** (et plus seulement en 1 jour).
- **Courbe détaillée** : un appui sur un ordre, une position ou un ancien conseil ouvre la courbe du prix avec l'entrée, le stop, le take profit et la sortie.
- **Pause sur résultats réels** : si les ordres conseillés d'un même marché, échelle et sens ont perdu au moins 2 R sur 14 jours (≥ 4 ordres terminés), cette combinaison est mise en pause ; la pause se lève toute seule quand ces ordres sortent de la fenêtre.
- **Mise selon la sûreté** : 1 % du capital risqué si la probabilité est ≥ 97 %, 0,5 % entre 95 et 97 %.
- **Performances réelles de l'appli** : chaque ordre validé conseillé est rejoué sur les bougies 15 min réelles qui ont suivi (take profit ou stop loss touché en premier, égalité = perte, stop remonté si l'ordre le prévoyait). Résultat en R et en % du capital, section « 📊 Performances réelles de l'appli ». Ce ne sont pas les trades de l'utilisateur.
- **Crypto en 15 min : 1 an d'historique en temps réel** (API publique Coinbase, sans compte) au lieu de 60 jours : environ 6 fois plus de trades pour tester chaque ordre. Historique gardé en cache, seules les nouvelles bougies sont redemandées.
- **Échelle 15 min plus exigeante** : historique gratuit limité à ~60 jours (hors crypto), donc au moins 15 trades (30 avant le 27/12/2026) et 97 % de probabilité, et toujours une mise réduite (0,5 %).
- **Rentable récemment** : le dernier tiers des trades testés doit lui aussi être gagnant en moyenne. Une méthode qui marchait il y a des années mais plus aujourd'hui est rejetée.
- **Jamais contre la tendance longue** : l'appli dit d'acheter seulement si le prix (dernière bougie fermée) est au-dessus de sa moyenne des 200 dernières bougies, sur l'échelle de l'ordre, et de vendre seulement s'il est en dessous. C'est la seule des 28 confirmations essayées sur les vrais prix (grosse bougie, volume, RSI, MACD, marchés voisins…) qui ait aidé à la fois sur les 20 marchés de l'appli et sur 32 autres. Sur 18 mois rejoués : 73 ordres au lieu de 78, 36 % gagnants au lieu de 34 %, +6,6 R au lieu de +1,6 R ; sur les 32 autres marchés, −5,5 R au lieu de −8,5 R. Un petit plus, pas une garantie. Un ordre déjà donné n'est pas retiré quand la tendance change. Les rebonds ont leur propre confirmation (la peur, voir plus bas) : ce filtre-là ne leur apportait rien. Les prix « À surveiller » suivent la même règle (tendance de l'échelle 1 h, d'où viennent leurs stops) et, un jour férié, ne montrent que les cryptos.
- **Échelles plus longues** : depuis le 27/12/2026, une échelle plus longue qui dit le contraire est signalée, mais n'arrête plus un ordre. Seule la tendance longue reste obligatoire.
- **Annonces économiques** : pas de nouvel ordre en 15 min et 1 h dans la fenêtre de 30 min avant à 45 min après une annonce à fort impact USD ou EUR (inflation, emploi, Fed, BCE…). Le calendrier est lu une fois par heure et gardé entre deux analyses : la source bloque 5 minutes ceux qui la relisent trop souvent, et la pause sautait pendant ce temps.
- **L'ordre exact est testé** : le test sur le passé rejoue l'ordre tel que l'appli te le donne (entrée, stop loss, take profit). Neuf façons de placer le stop sont essayées pour chaque marché et chaque échelle : à distance fixe (1 à 3 ATR) ou **juste derrière le dernier creux (achat) ou sommet (vente)** avec une marge de 0,25 ATR, là où les mèches viennent chercher les stops trop serrés. Le choix se fait sur les deux premiers tiers des trades ; le dernier tiers, jamais vu, doit rester gagnant. Les résultats sont mesurés en « R » (1 R = la perte au stop), comme la mise réelle.

**Pendant le trade** : chaque règle de stop est aussi testée avec « stop remonté au prix d'entrée dès +1 fois le risque ».
Si cette version a mieux marché, la fiche d'ordre et « Mes positions » te disent quand remonter ton stop ; sinon, la consigne est
de ne rien toucher et de laisser tourner.

**Rapport des tests** (`rapport.json`, section « 📑 Rapport des tests ») : tous les trades rejoués sur tous les marchés et échelles,
puis 10 000 simulations de 20 et 100 ordres validés (1 % risqué par ordre) : probabilité de finir gagnant, résultat médian,
5 % pires et meilleurs cas, baisse passagère typique, nombre de pertes d'affilée à prévoir.

⚠️ « Validé » veut dire : statistiquement solide **par le passé**. Ce n'est pas une garantie. Même une bonne méthode
perd souvent un trade sur deux : elle gagne parce que ses gains sont plus gros que ses pertes. D'où le stop obligatoire.
Le score d'actualités et le contexte macro ne sont pas inclus dans ce test historique, faute d'archives.

## Les rebonds (S&P 500, Nasdaq 100, Dow Jones et Russell 2000)

Une méthode à part, en plus des autres, qui ne change rien à leurs ordres (`trading/rebond.py`). Tout se décide une fois par
jour, cinq minutes après la clôture de Wall Street (vers 22 h 05, heure de Paris) :

- **Achat** après 3 séances de baisse de suite, ou après une très forte chute (RSI sur 2 jours sous 10).
- **Confirmation obligatoire : la peur monte fort à Wall Street.** Ce soir-là, le VIX (l'indice de la peur) doit dépasser de plus
  de 15 % la moyenne de ses 10 dernières séances. Sinon, pas d'ordre ; le lendemain soir, tout est regardé à nouveau. Tant que
  le VIX du soir n'est pas arrivé, l'achat attend (la vente et les rappels, eux, n'en ont pas besoin).
- **Quand le passer** : le plus tôt possible. L'ordre reste valable jusqu'à l'ouverture suivante (15 h 30), mais en moyenne il
  reste presque tout le gain le soir même ou vers 9 h, et environ la moitié seulement à 15 h 30.
- **Vente** au premier soir où l'indice finit en hausse, au plus tard au bout de 3 séances (week-ends et jours fériés ne
  comptent pas). L'appli dit « Sors maintenant ». Stop à 2 ATR sous le prix, objectif à 2 ATR au-dessus, rarement touchés.
- **Rappel** : ce message part vers 22 h, et il faut vendre avant l'ouverture suivante (15 h 30). Un deuxième, un seul, part donc
  vers 9 h le matin du jour où il faut vendre. Le robot ne sait pas si la position est déjà fermée : dans ce cas, l'ignorer.
- **Mise** : 1 % du capital, à partager entre tous les rebonds donnés ou encore ouverts ce soir-là (ces indices montent et baissent ensemble), et moitié
  du 20 décembre au 2 janvier.
- **Un seul ordre par marché** : pas de rebond si un autre ordre est en cours sur cet indice, et inversement. Pas de nouveau
  rebond un jour férié, ni le soir d'une vente.
- **Examen** refait à chaque analyse sur tout l'historique des quatre indices, frais compris : au moins 100 rebonds, probabilité
  ≥ 95 % que le gain moyen soit réel, dernier tiers gagnant. S'il échoue, les rebonds s'arrêtent d'eux-mêmes.

L'achat et la vente ont été choisis sur 1990-2014, puis vérifiés une seule fois sur 2015-2026. La confirmation a été choisie parmi
24 sur ces mêmes 36 ans, puis essayée sur deux autres indices et deux fonds cotés, où elle aide aussi. Sur 2015-2026, S&P 500 et Nasdaq 100 seulement :

| | sans confirmation | avec |
|---|---|---|
| ordres par an | 35 | 16 |
| gagnants | 70 % | 79 % |
| résultat moyen par ordre, frais compris | +0,07 R | +0,16 R |
| gain par an, en risquant 1 % par ordre | 1,9 % | 1,5 % |
| pire baisse du capital | 4,9 % | 1,9 % |

Moins de risque, donc, mais un peu moins de gain au total. Les gains restent petits (+0,38 R en moyenne) et les pertes plus grandes
(−0,66 R). La peur n'évite pas toutes les pertes : en novembre 2026, deux rebonds confirmés auraient perdu.

## Lire un signal

- **Confiance forte** : score élevé et technique, intermarché et actualités vont dans le même sens.
- Regarder la ligne **🧪 Validation 12 derniers mois**. Si l'ensemble a fait moins bien que l'achat-conservation,
  ou a perdu de l'argent, il faut se méfier sur cet actif.
- **Une VENTE** signifie : sortir si vous êtes acheteur. Vendre à découvert (CFD, turbos) est réservé aux
  traders expérimentés.
- Respecter le stop **toujours**. C'est lui qui protège le capital, pas la justesse du signal.
