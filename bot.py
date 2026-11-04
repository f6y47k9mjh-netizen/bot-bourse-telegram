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

# Fichier local pour stocker la mémoire des alertes déjà envoyées
FICHIER_HISTORIQUE = "historique_envoyés.json"

def charger_historique():
    if os.path.exists(FICHIER_HISTORIQUE):
        try:
            with open(FICHIER_HISTORIQUE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def sauvegarder_historique(historique):
    # On garde uniquement les 100 dernières alertes en mémoire pour alléger le fichier
    try:
        with open(FICHIER_HISTORIQUE, "w", encoding="utf-8") as f:
            json.dump(historique[-100:], f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"Erreur sauvegarde historique : {e}")

# ==============================================================================
# 🤖 LES 50 AGENTS DE PISTAGE (TOUTES TAILLES DE CAPITALISATION)
# ==============================================================================

def agent_1_tech(): return pister_flux(["tech hardware server AI stocks earnings contract"], "Tech & Compute")
def agent_2_semiconducteurs(): return pister_flux(["semiconducteurs puces composants pme bourse"], "Semi-conducteurs")
def agent_3_luxe(): return pister_flux(["luxe haute couture horlogerie actions bourse"], "Luxe & Consommation")
def agent_4_defense_drones(): return pister_flux(["Exail Thales drones defense contrat armement"], "Défense & Drones")
def agent_5_energie(): return pister_flux(["energie petrole solaire hydrogene contrat pme"], "Énergie & Pétrole")
def agent_6_automobile(): return pister_flux(["automobile equipementier batterie EV bourse"], "Automobile")
def agent_7_biotech_sante(): return pister_flux(["biotech sante essai clinique FDA contrat pme"], "Santé & Biotech")
def agent_8_finance(): return pister_flux(["banque assurance fintech bourse hausses"], "Banques & Finance")
def agent_9_telecoms(): return pister_flux(["telecom fibre 5G reseau contrat bourse"], "Télécommunications")
def agent_10_immobilier(): return pister_flux(["immobilier fonciere REITs actions bourse"], "Immobilier")
def agent_11_euronext_growth(): return pister_flux(["Euronext Growth small cap pme bourse hausse contrat"], "Euronext Growth (PME Europe)")
def agent_12_us_micro_caps(): return pister_flux(["US micro cap surge contract breakout penny stock"], "US Micro-Caps & Small Caps")
def agent_13_contrats_majeurs(): return pister_flux(["decroche un contrat majeur accord partenariat exclusif"], "Contrats Majeurs & Pépites")
def agent_14_resultats(): return pister_flux(["resultats trimestriels hausse chiffre d'affaires benefice"], "Résultats Financiers")
def agent_15_mines_matieres(): return pister_flux(["lithium cuivre or mines actions pme bourse"], "Matières Premières & Mines")
def agent_16_distribution(): return pister_flux(["distribution e-commerce vente de detail actions"], "Distribution & Retail")
def agent_17_logistique(): return pister_flux(["logistique fret maritime transport aérien actions"], "Logistique & Transport")
def agent_18_fusions_acquisitions(): return pister_flux(["OPA rachat fusion acquisition rachat d'entreprise"], "M&A / Fusions & Acquisitions")
def agent_19_cleantech(): return pister_flux(["cleantech hydrogene eolien solaire contrat pme"], "Énergies Vertes")
def agent_20_ia_datacenter(): return pister_flux(["serveurs IA data center 2CRSI cloud infrastructure"], "IA & Hardware Data Centers")

def agent_21_cybersecurite(): return pister_flux(["cybersecurite logiciel protection contrat pme"], "Cybersécurité")
def agent_22_biotech_us(): return pister_flux(["FDA phase 3 clinical trial biotech breakout"], "Biotechs US")
def agent_23_tourisme(): return pister_flux(["tourisme hôtellerie compagnie aérienne bourse"], "Tourisme & Transport")
def agent_24_agroalimentaire(): return pister_flux(["agroalimentaire agriculture alimentation bourse"], "Agroalimentaire")
def agent_25_fintech(): return pister_flux(["fintech paiement en ligne logiciels financiers"], "Fintech & Paiements")
def agent_26_btp(): return pister_flux(["BTP infrastructure construction contrat public"], "BTP & Infrastructures")
def agent_27_valeurs_refuge(): return pister_flux(["or argent actif refuge obligations marché"], "Valeurs Refuges")
def agent_28_dividendes(): return pister_flux(["action a fort dividende rendement bourse"], "Dividendes")
def agent_29_redressement(): return pister_flux(["redressement judiciaire retour a la rentabilite retournement"], "Redressements & Turnaround")
def agent_30_brevets(): return pister_flux(["brevet technologique innovation deeptech dépôt"], "Brevets & DeepTech")
def agent_31_taux(): return pister_flux(["taux d'interet banque centrale obligations impact"], "Obligations & Taux")
def agent_32_geopolitique(): return pister_flux(["geopolitique approvisionnement sanctions impact boursier"], "Géopolitique & Flux")
def agent_33_achats_dirigeants(): return pister_flux(["achats d'initiés dirigeants rachat d'actions pme"], "Achats d'Initiés (Insider)")
def agent_34_analyse_technique(): return pister_flux(["cassure de resistance breakout volume hausse"], "Analyse Technique & Breakouts")
def agent_35_rotations(): return pister_flux(["rotation sectorielle flux institutionnels petite cap"], "Rotations Sectorielles")
def agent_36_volatilite(): return pister_flux(["short squeeze hausse forte forte volatilite"], "Volatilité & Short Squeeze")
def agent_37_asie(): return pister_flux(["marché asiatique impact euronext wall street"], "Marchés Asiatiques")
def agent_38_fonds(): return pister_flux(["fonds d'investissement entree au capital pme"], "Entrée de Fonds au Capital")
def agent_39_regulations(): return pister_flux(["nouvelle loi autorisation administrative impact"], "Régulations & Autorisations")
def agent_40_fossiles(): return pister_flux(["petrole brut gaz exploration forage pme"], "Énergies Fossiles")
def agent_41_equipementiers(): return pister_flux(["equipementier semi conducteurs usine pme"], "Équipementiers High-Tech")
def agent_42_spatial(): return pister_flux(["spatial satellite aerospatial contrat pme"], "Spatial & Satellites")
def agent_43_gaming(): return pister_flux(["jeu video divertissement studio actions"], "Gaming & Divertissement")
def agent_44_emballages(): return pister_flux(["materiaux emballage papier verre chimie"], "Matériaux & Chimie")
def agent_45_services(): return pister_flux(["services aux entreprises informatique SSII B2B"], "Services IT & B2B")
def agent_46_environnement(): return pister_flux(["traitement eau dechets recyclage environnement"], "Environnement & Recyclage")
def agent_47_cryptos_actions(): return pister_flux(["minage crypto bitcoin actions cotées"], "Passerelle Crypto-Bourse")
def agent_48_derives(): return pister_flux(["options volume volatilite echeance boursiere"], "Options & Produits Dérivés")
def agent_49_macro(): return pister_flux(["inflation PIB chiffre emploi impact actions"], "Macroéconomie & Indices")
def agent_50_pennies(): return pister_flux(["penny stocks hausse spectaculaire gros volumes"], "Spéculation & Micro-Caps")

# ==============================================================================
# ⚙️ MOTEUR DE PISTAGE ET FILTRAGE INTELLIGENT
# ==============================================================================

def pister_flux(queries, nom_agent):
    articles = []
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    for q in queries:
        url = f"https://news.google.com/rss/search?q={q.replace(' ', '+')}&hl=fr&gl=FR&ceid=FR:fr"
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:3]:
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
                    if diff_h > 24:
                        continue

                articles.append({
                    'titre': entry.title,
                    'lien': entry.link,
                    'agent': nom_agent
                })
        except Exception:
            pass
    return articles

def evaluer_risque_et_strategie(titre):
    t_lower = titre.lower()
    score = 1
    if any(w in t_lower for w in ["contrat", "majeur", "bondit", "records", "s'envole", "surge", "opa", "commande"]):
        score += 2
    if any(w in t_lower for w in ["partenariat", "hausse", "croissance", "resultats", "serveur"]):
        score += 1

    if score >= 3:
        risk_reward = "1:3.5 (Fort potentiel de hausse asymétrique)"
        stop_loss = "-3.5% sous le support technique"
    elif score == 2:
        risk_reward = "1:2.5 (Bon ratio de rentabilité)"
        stop_loss = "-4.0% sous le prix d'achat"
    else:
        risk_reward = "1:1.5 (Opportunité spéculative modérée)"
        stop_loss = "-5.0% strict pour sécuriser le capital"

    return f"+{score}", risk_reward, stop_loss

def extraire_action_reelle(titre, agent):
    mots = re.findall(r'\b[A-Z][A-Za-z0-9\-]{2,12}\b', titre)
    mots_exclus = {
        "Les", "Des", "Par", "Sur", "Pour", "Avec", "Dans", "Une", "Plus", 
        "Bourse", "News", "Echos", "Action", "Actions", "France", "Wall", 
        "Street", "Euronext", "Capital", "Marche", "Hausse", "Baisse"
    }
    
    actions_trouvees = [m for m in mots if m not in mots_exclus and not m.isdigit()]
    
    if actions_trouvees:
        nom_action = f"**{actions_trouvees[0]}**"
    else:
        nom_action = f"**Secteur {agent}** (Opportunité ciblée)"

    explication = f"**Ce que ça veut dire :** L'agent *{agent}* a détecté un catalyseur récent. Ce type d'annonce peut provoquer un mouvement directionnel rapide sur la valeur."
    
    return nom_action, explication

# ==============================================================================
# 🚀 EXÉCUTION DU MULTI-AGENT AVEC FILTRE ANTI-DOUBLONS
# ==============================================================================

def executer_scan_toutes_caps():
    if not TOKEN or not CHAT_ID:
        print("❌ Erreur : Les secrets TELEGRAM_TOKEN ou TELEGRAM_CHAT_ID sont manquants.")
        return

    print("⏳ Lancement de la recherche multi-agents...")
    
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

    # Chargement de l'historique des alertes déjà envoyées
    historique = charger_historique()
    
    # Filtrage strict : on exclut tout ce qui est déjà présent dans l'historique (par lien ou par titre)
    signaux_inédits = []
    for s in tous_les_signaux:
        if s['lien'] not in historique and not any(h['titre'] == s['titre'] for h in historique):
            if not any(item['titre'] == s['titre'] for item in signaux_inédits):
                signaux_inédits.append(s)

    print(f"✅ {len(signaux_inédits)} nouveaux signaux inédits détectés (hors doublons).")

    # Si aucun nouveau signal n'est détecté, on s'arrête là pour ne rien envoyer en double
    if not signaux_inédits:
        print("🔕 Aucune nouvelle info inédite. Le bot reste silencieux pour éviter les redites.")
        return

    heure = datetime.datetime.now().strftime("%d/%m/%Y à %H:%M:%S")
    
    msg = f"🔥 **FLASH BOURSIER - NOUVELLES OPPORTUNITÉS** 🔥\n"
    msg += f"⏱ *Généré le : {heure}*\n\n"
    msg += "──────────────────────────────\n\n"

    # On prend le Top 3 des nouveautés inédites
    selection = signaux_inédits[:3]
    for i, item in enumerate(selection, 1):
        action_concernee, explication = extraire_action_reelle(item['titre'], item['agent'])
        score, risk_reward, stop_loss = evaluer_risque_et_strategie(item['titre'])
        
        msg += f"**{i}. Action identifiée : {action_concernee}**\n"
        msg += f"📰 **Info :** {item['titre']}\n"
        msg += f"💡 {explication}\n"
        msg += f"⚖️ **Risk/Reward :** `{risk_reward}`\n"
        msg += f"🛑 **Stop-Loss :** `{stop_loss}`\n"
        msg += f"🔥 **Score d'impact :** {score}\n"
        msg += f"🔗 [Consulter l'article source]({item['lien']})\n\n"
        
        # On enregistre le lien dans l'historique pour ne plus jamais le renvoyer
        historique.append(item['lien'])

    msg += "──────────────────────────────\n\n"
    msg += "🎯 *Bourse Direct : Vérifiez toujours la liquidité avant de placer vos ordres.*"

    # Sauvegarde de la mise à jour de l'historique
    sauvegarder_historique(historique)

    # Envoi direct sur Telegram
    print("🚀 Transmission du rapport sur votre Telegram...")
    url_send = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": msg,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    
    res = requests.post(url_send, json=payload).json()
    if res.get("ok"):
        print("🎉 SUCCÈS : Le rapport inédit est bien arrivé !")
    else:
        print(f"❌ Erreur lors de l'envoi : {res}")

if __name__ == "__main__":
    executer_scan_toutes_caps()
