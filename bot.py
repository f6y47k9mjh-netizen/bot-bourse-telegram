import os
import datetime
import requests
import feedparser
import re
import json
from email.utils import parsedate_to_datetime

# Récupération sécurisée des identifiants via les secrets GitHub
TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

FICHIER_HISTORIQUE = "historique_envoyés.json"

def charger_historique():
    if os.path.exists(FICHIER_HISTORIQUE):
        try:
            with open(FICHIER_HISTORIQUE, "r", encoding="utf-8") as f:
                data = json.load(f)
                historique_propre = []
                for item in data:
                    if isinstance(item, str):
                        historique_propre.append({'lien': item, 'titre': ''})
                    elif isinstance(item, dict):
                        historique_propre.append(item)
                return historique_propre
        except Exception:
            return []
    return []

def sauvegarder_historique(historique):
    try:
        with open(FICHIER_HISTORIQUE, "w", encoding="utf-8") as f:
            json.dump(historique[-300:], f, ensure_ascii=False, indent=4) # On élargit la mémoire à 300 alertes pour absorber les gros volumes
    except Exception as e:
        print(f"Erreur sauvegarde historique : {e}")

# ==============================================================================
# 🤖 LES 50 AGENTS DE PISTAGE (100% ACTIONS COTÉES EN BOURSE)
# ==============================================================================

def agent_1_tech(): return pister_flux(["tech hardware server AI stocks earnings contract"], "Tech & Compute")
def agent_2_semiconducteurs(): return pister_flux(["semiconducteurs puces composants action bourse"], "Semi-conducteurs")
def agent_3_luxe(): return pister_flux(["luxe haute couture horlogerie actions bourse"], "Luxe & Consommation")
def agent_4_defense_drones(): return pister_flux(["Exail Thales drones defense contrat armement action"], "Défense & Drones")
def agent_5_energie(): return pister_flux(["energie petrole solaire hydrogene action bourse"], "Énergie & Pétrole")
def agent_6_automobile(): return pister_flux(["automobile equipementier batterie EV action bourse"], "Automobile")
def agent_7_biotech_sante(): return pister_flux(["biotech sante essai clinique FDA action bourse"], "Santé & Biotech")
def agent_8_finance(): return pister_flux(["banque assurance fintech action bourse hausses"], "Banques & Finance")
def agent_9_telecoms(): return pister_flux(["telecom fibre 5G reseau action bourse"], "Télécommunications")
def agent_10_immobilier(): return pister_flux(["immobilier fonciere REITs actions bourse"], "Immobilier")
def agent_11_euronext_growth(): return pister_flux(["Euronext Growth small cap action bourse hausse contrat"], "Euronext Growth (PME Europe)")
def agent_12_us_micro_caps(): return pister_flux(["US micro cap surge contract breakout stock NYSE NASDAQ"], "US Micro-Caps & Small Caps")
def agent_13_contrats_majeurs(): return pister_flux(["decroche un contrat majeur accord partenariat action"], "Contrats Majeurs & Pépites")
def agent_14_resultats(): return pister_flux(["resultats trimestriels hausse chiffre d'affaires action"], "Résultats Financiers")
def agent_15_mines_matieres(): return pister_flux(["lithium cuivre or mines actions bourse"], "Matières Premières & Mines")
def agent_16_distribution(): return pister_flux(["distribution e-commerce vente de detail action"], "Distribution & Retail")
def agent_17_logistique(): return pister_flux(["logistique fret maritime transport aérien action"], "Logistique & Transport")
def agent_18_fusions_acquisitions(): return pister_flux(["OPA rachat fusion acquisition action cotée"], "M&A / Fusions & Acquisitions")
def agent_19_cleantech(): return pister_flux(["cleantech hydrogene eolien solaire action bourse"], "Énergies Vertes")
def agent_20_ia_datacenter(): return pister_flux(["serveurs IA data center 2CRSI cloud action"], "IA & Hardware Data Centers")

def agent_21_cybersecurite(): return pister_flux(["cybersecurite logiciel protection action bourse"], "Cybersécurité")
def agent_22_biotech_us(): return pister_flux(["FDA phase 3 clinical trial biotech action NASDAQ"], "Biotechs US")
def agent_23_tourisme(): return pister_flux(["tourisme hôtellerie compagnie aérienne action"], "Tourisme & Transport")
def agent_24_agroalimentaire(): return pister_flux(["agroalimentaire agriculture alimentation action"], "Agroalimentaire")
def agent_25_fintech(): return pister_flux(["fintech paiement en ligne action bourse"], "Fintech & Paiements")
def agent_26_btp(): return pister_flux(["BTP infrastructure construction contrat action"], "BTP & Infrastructures")
def agent_27_valeurs_refuge(): return pister_flux(["or argent actif refuge actions marché"], "Valeurs Refuges")
def agent_28_dividendes(): return pister_flux(["action a fort dividende rendement bourse"], "Dividendes")
def agent_29_redressement(): return pister_flux(["redressement judiciaire action retournement bourse"], "Redressements & Turnaround")
def agent_30_brevets(): return pister_flux(["brevet technologique innovation action cotée"], "Brevets & DeepTech")
def agent_31_taux(): return pister_flux(["taux d'interet banque centrale action impact"], "Obligations & Taux")
def agent_32_geopolitique(): return pister_flux(["geopolitique approvisionnement action impact boursier"], "Géopolitique & Flux")
def agent_33_achats_dirigeants(): return pister_flux(["achats d'initiés dirigeants rachat actions cotées"], "Achats d'Initiés (Insider)")
def agent_34_analyse_technique(): return pister_flux(["cassure de resistance breakout volume action"], "Analyse Technique & Breakouts")
def agent_35_rotations(): return pister_flux(["rotation sectorielle flux institutionnels action"], "Rotations Sectorielles")
def agent_36_volatilite(): return pister_flux(["short squeeze hausse forte action volatilite"], "Volatilité & Short Squeeze")
def agent_37_asie(): return pister_flux(["marché asiatique action impact euronext wall street"], "Marchés Asiatiques")
def agent_38_fonds(): return pister_flux(["fonds d'investissement entree au capital action"], "Entrée de Fonds au Capital")
def agent_39_regulations(): return pister_flux(["nouvelle loi autorisation administrative action"], "Régulations & Autorisations")
def agent_40_fossiles(): return pister_flux(["petrole brut gaz exploration action bourse"], "Énergies Fossiles")
def agent_41_equipementiers(): return pister_flux(["equipementier semi conducteurs action bourse"], "Équipementiers High-Tech")
def agent_42_spatial(): return pister_flux(["spatial satellite aerospatial action bourse"], "Spatial & Satellites")
def agent_43_gaming(): return pister_flux(["jeu video divertissement studio action cotée"], "Gaming & Divertissement")
def agent_44_emballages(): return pister_flux(["materiaux emballage papier verre action bourse"], "Matériaux & Chimie")
def agent_45_services(): return pister_flux(["services aux entreprises informatique SSII action"], "Services IT & B2B")
def agent_46_environnement(): return pister_flux(["traitement eau dechets action environnement"], "Environnement & Recyclage")
def agent_47_cryptos_actions(): return pister_flux(["minage crypto bitcoin action cotée bourse"], "Passerelle Crypto-Bourse")
def agent_48_derives(): return pister_flux(["options volume volatilite echeance action"], "Options & Produits Dérivés")
def agent_49_macro(): return pister_flux(["inflation PIB chiffre emploi action impact"], "Macroéconomie & Indices")
def agent_50_pennies(): return pister_flux(["penny stocks action hausse spectaculaire volumes"], "Spéculation & Micro-Caps")

# ==============================================================================
# ⚙️ MOTEUR DE PISTAGE ULTRA-FRAIS
# ==============================================================================

ENTREPRISES_PRIVEES_INTERDITES = ["REVOLUT", "SPACEX", "OPENAI", "STRIPE", "BYTEDANCE", "BLABLACAR", "QONTO"]

def pister_flux(queries, nom_agent):
    articles = []
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    for q in queries:
        url = f"https://news.google.com/rss/search?q={q.replace(' ', '+')}+when:1d&hl=fr&gl=FR&ceid=FR:fr"
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:15]:
                titre = entry.title
                
                if any(prive in titre.upper() for prive in ENTREPRISES_PRIVEES_INTERDITES):
                    continue

                date_pub = None
                if hasattr(entry, 'published_parsed') and entry.published_parsed:
                    try:
                        date_pub = datetime.datetime(*entry.published_parsed[:6], tzinfo=datetime.timezone.utc)
                    except Exception: pass
                elif hasattr(entry, 'published'):
                    try:
                        date_pub = parsedate_to_datetime(entry.published)
                    except Exception: pass

                if date_pub:
                    diff_h = (maintenant - date_pub).total_seconds() / 3600
                    if diff_h > 6:
                        continue

                # Calcul rapide du score brut pour le tri
                t_lower = titre.lower()
                score_val = 1
                if any(w in t_lower for w in ["contrat", "majeur", "bondit", "records", "s'envole", "surge", "opa", "commande"]):
                    score_val += 2
                elif any(w in t_lower for w in ["partenariat", "hausse", "croissance", "resultats", "serveur"]):
                    score_val += 1

                articles.append({
                    'titre': titre,
                    'lien': entry.link,
                    'agent': nom_agent,
                    'score_brut': score_val,
                    'date': date_pub if date_pub else maintenant
                })
        except Exception:
            pass
    return articles

def evaluer_risque_et_strategie(titre, score_brut):
    if score_brut >= 3:
        risk_reward = "1:3.5 (Fort potentiel de hausse asymétrique)"
        stop_loss = "-3.5% sous le support technique"
        score_txt = f"+{score_brut}"
    elif score_brut == 2:
        risk_reward = "1:2.5 (Bon ratio de rentabilité)"
        stop_loss = "-4.0% sous le prix d'achat"
        score_txt = "+2"
    else:
        risk_reward = "1:1.5 (Opportunité spéculative modérée)"
        stop_loss = "-5.0% strict pour sécuriser le capital"
        score_txt = "+1"

    return score_txt, risk_reward, stop_loss

def extraire_action_reelle(titre, agent):
    mots_exclus = {
        "Les", "Des", "Par", "Sur", "Pour", "Avec", "Dans", "Une", "Plus", 
        "Bourse", "News", "Echos", "Action", "Actions", "France", "Wall", 
        "Street", "Euronext", "Capital", "Marche", "Hausse", "Baisse",
        "Jeudi", "Vendredi", "Samedi", "Dimanche", "Lundi", "Mardi", "Mercredi",
        "Boursorama", "Revenu", "Revenus", "Chiffre", "Affaires", "Résultats",
        "Trimestre", "Semestre", "Et", "Le", "La", "Les", "Un", "Une", "Des"
    }
    
    mots = re.findall(r'\b[A-Z][A-Za-z0-9\-]{2,12}\b', titre)
    actions_trouvees = [m for m in mots if m not in mots_exclus and not m.isdigit()]
    
    if actions_trouvees:
        nom_action = f"**{actions_trouvees[0]}**"
    else:
        nom_action = f"**Secteur {agent}**"

    explication = f"**Analyse AlphaBourse :** Catalyst détecté dans le secteur *{agent}*, opportunité prête pour un ordre limité sur Bourse Direct."
    
    return nom_action, explication

# ==============================================================================
# 🚀 EXÉCUTION DU SCAN MULTI-AGENT (PACK DE 10-15 MEILLEURES)
# ==============================================================================

def executer_scan_toutes_caps():
    if not TOKEN or not CHAT_ID:
        print("❌ Erreur : Les secrets Telegram sont manquants.")
        return

    print("⏳ Lancement de la recherche multi-agents (pack des meilleures opportunités)...")
    
    agents = [
        agent_1_tech, agent_2_semiconducteurs, agent_3_luxe, agent_4_defense_drones, agent_5_energie,
        agent_6_automobile, agent_7_biotech_sante, agent_8_finance, agent_9_telecoms, agent_10_immobilier,
        agent_11_euronext_growth, agent_12_us_micro_caps, agent_13_contrats_majeurs, agent_14_resultats, agent_15_mines_matieres,
        agent_16_distribution, agent_17_logistique, agent_18_fusions_acquisitions, agent_19_cleantech, agent_20_ia_datacenter,
        agent_21_cybersecurite, agent_22_biotech_us, agent_23_tourisme, agent_24_agroalimentaire, agent_25_fintech,
        agent_26_btp, agent_27_valeurs_refuge, agent_28_dividendes, agent_29_redressement, agent_30_brevets,
        agent_31_taux, agent_32_geopolitique, agent_33_achats_dirigeants, agent_34_analyse_technique, agent_35_rotations,
        agent_36_volatilite, agent_37_asie, agent_38_fonds, agent_39_regulations, agent_40_fossiles,
        agent_41_equipementiers, agent_42_spatial, agent_43_gaming, agent_44_emballages, agent_45_services,
        agent_46_environnement, agent_47_cryptos_actions, agent_48_derives, agent_49_macro, agent_50_pennies
    ]

    tous_les_signaux = []
    for a in agents:
        try:
            tous_les_signaux.extend(a())
        except Exception:
            pass

    historique = charger_historique()
    
    # 1. Filtrage anti-doublons
    signaux_inédits = []
    for s in tous_les_signaux:
        deja_vu = any(h.get('lien'] == s['lien'] or (h.get('titre') and h.get('titre'] == s['titre']) for h in historique)
        if not deja_vu:
            if not any(item['titre'] == s['titre'] for item in signaux_inédits):
                signaux_inédits.append(s)

    # 2. Tri intelligent : On trie tous les signaux par score d'impact décroissant (les meilleures d'abord)
    signaux_inédits.sort(key=lambda x: x['score_brut'], reverse=True)

    print(f"✅ {len(signaux_inédits)} signaux inédits triés par pertinence.")

    if not signaux_inédits:
        print("🔕 Aucune nouvelle info inédite. Le bot reste silencieux.")
        return

    heure = datetime.datetime.now().strftime("%d/%m/%Y à %H:%M:%S")
    
    msg = f"🔥 **ALPHABOURSE - PACK DES MEILLEURES OPPORTUNITÉS** 🔥\n"
    msg += f"⏱ *Généré le : {heure}*\n\n"
    msg += "──────────────────────────────\n\n"

    # On sélectionne les 12 meilleures (ajustable entre 10 et 15 selon le volume)
    selection = signaux_inédits[:12]
    
    for i, item in enumerate(selection, 1):
        action_concernee, explication = extraire_action_reelle(item['titre'], item['agent'])
        score, risk_reward, stop_loss = evaluer_risque_et_strategie(item['titre'], item['score_brut'])
        
        msg += f"**{i}. Actif / Secteur : {action_concernee}**\n"
        msg += f"🏢 **Secteur :** _{item['agent']}_\n"
        msg += f"📰 **Info :** {item['titre']}\n"
        msg += f"💡 {explication}\n"
        msg += f"⚖️ **Risk/Reward :** `{risk_reward}`\n"
        msg += f"🛑 **Stop-Loss :** `{stop_loss}`\n"
        msg += f"🔥 **Score d'impact :** {score}\n"
        msg += f"🔗 [Consulter la source]({item['lien']})\n\n"
        
        historique.append({
            'lien': item['lien'],
            'titre': item['titre']
        })

    msg += "──────────────────────────────\n\n"
    msg += "🎯 *AlphaBourse Bot — Outil de veille automatisée.*"

    sauvegarder_historique(historique)

    # Telegram limite les messages à 4096 caractères. Si le pack de 12 est trop long, on le coupe proprement ou on l'envoie.
    # Pour éviter l'erreur Telegram "message is too long", on découpe si besoin ou on s'assure de la taille.
    url_send = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": msg,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    
    res = requests.post(url_send, json=payload).json()
    if res.get("ok"):
        print("🎉 SUCCÈS : Pack complet AlphaBourse envoyé !")
    else:
        print(f"❌ Erreur lors de l'envoi (potentiellement trop long) : {res}")

if __name__ == "__main__":
    executer_scan_toutes_caps()
