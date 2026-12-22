"""Configuration : actifs suivis, paramètres de risque et seuils de décision."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Actif:
    ticker: str          # ticker Yahoo Finance
    nom: str
    categorie: str
    requete_news: str    # requête Google News (anglais = plus de volume)
    comment_trader: str  # comment s'exposer concrètement depuis la France
    stooq: str = ""      # ticker de secours Stooq (si Yahoo indisponible)
    mots_cles_haussiers: tuple = field(default_factory=tuple)
    mots_cles_baissiers: tuple = field(default_factory=tuple)


# Mots spécifiques aux valeurs refuges : ce qui est "mauvais" pour le monde est souvent bon pour l'or.
OR_HAUSSIER = ("rate cut", "dovish", "baisse des taux", "geopolitical", "tensions", "war", "guerre",
               "central bank buying", "achats des banques centrales", "safe haven", "valeur refuge",
               "recession", "récession", "weaker dollar", "dollar falls", "dollar weakens", "inflation rises",
               "sanctions", "crisis", "crise", "etf inflows")
OR_BAISSIER = ("rate hike", "hawkish", "hausse des taux", "strong dollar", "dollar rallies", "dollar strengthens",
               "ceasefire", "cessez-le-feu", "yields rise", "yields jump", "risk-on", "etf outflows",
               "profit-taking", "prises de bénéfices")

ACTIFS = [
    Actif("GC=F", "Or (Gold)", "Métaux précieux", "gold price",
          "ETC Amundi Physical Gold (GOLD, Euronext Paris), Xetra-Gold (4GLD) ou CFD/future XAUUSD",
          "xauusd", OR_HAUSSIER, OR_BAISSIER),
    Actif("SI=F", "Argent (Silver)", "Métaux précieux", "silver price",
          "ETC WisdomTree Physical Silver (PHAG) ou CFD XAGUSD", "xagusd", OR_HAUSSIER, OR_BAISSIER),
    Actif("PL=F", "Platine", "Métaux précieux", "platinum price",
          "ETC WisdomTree Physical Platinum (PHPT)", "xptusd"),
    Actif("GDX", "Mines d'or (GDX)", "Métaux précieux", "gold miners stocks",
          "ETF VanEck Gold Miners (GDX / GDXJ, éligible CTO)", "gdx.us", OR_HAUSSIER, OR_BAISSIER),
    Actif("HG=F", "Cuivre", "Métaux industriels", "copper price",
          "ETC WisdomTree Copper (COPA) ou CFD", "hg.f"),
    Actif("CL=F", "Pétrole WTI", "Énergie", "crude oil price",
          "ETC WisdomTree WTI Crude Oil (CRUD) ou CFD", "cl.f",
          ("opec cut", "supply disruption", "inventories fall", "draw"),
          ("opec increase", "inventories rise", "build", "demand concerns")),
    Actif("BZ=F", "Pétrole Brent", "Énergie", "brent oil price",
          "ETC WisdomTree Brent Crude Oil (BRNT) ou CFD", "cb.f",
          ("opec cut", "supply disruption", "draw"), ("opec increase", "build", "demand concerns")),
    Actif("NG=F", "Gaz naturel", "Énergie", "natural gas price",
          "ETC WisdomTree Natural Gas (NGAS) — très volatil", "ng.f",
          ("cold weather", "storage draw"), ("mild weather", "storage build")),
    Actif("ZW=F", "Blé", "Agricole", "wheat prices", "ETC WisdomTree Wheat (WEAT)", "zw.f",
          ("drought", "sécheresse", "export ban"), ("bumper crop", "record harvest")),
    Actif("ZC=F", "Maïs", "Agricole", "corn prices", "ETC WisdomTree Corn (CORN)", "zc.f",
          ("drought", "sécheresse"), ("bumper crop", "record harvest")),
    Actif("^GSPC", "S&P 500", "Indices actions", "S&P 500 stocks",
          "ETF Amundi S&P 500 (PEA : PE500 / ESE)", "^spx",
          ("rate cut", "dovish", "soft landing", "beats estimates"), ("rate hike", "hawkish", "recession")),
    Actif("^NDX", "Nasdaq 100", "Indices actions", "Nasdaq tech stocks",
          "ETF Amundi Nasdaq-100 (PEA : PUST)", "^ndx",
          ("rate cut", "dovish", "ai demand", "beats estimates"), ("rate hike", "hawkish", "recession")),
    Actif("^FCHI", "CAC 40", "Indices actions", "CAC 40 bourse",
          "ETF Amundi CAC 40 (C40, PEA)", "^cac",
          ("baisse des taux", "rebond", "rate cut"), ("hausse des taux", "récession", "crise politique")),
    Actif("^GDAXI", "DAX", "Indices actions", "DAX Börse stocks",
          "ETF Amundi DAX (PEA)", "^dax"),
    Actif("EURUSD=X", "EUR/USD", "Forex", "EUR USD euro dollar",
          "CFD/Forex EURUSD (effet de levier : prudence)", "eurusd",
          ("ecb hawkish", "fed cut", "dollar weakens"), ("ecb cut", "fed hike", "dollar strengthens")),
    Actif("JPY=X", "USD/JPY", "Forex", "USD JPY yen",
          "CFD/Forex USDJPY", "usdjpy", ("boj dovish", "fed hike"), ("boj hike", "intervention")),
    Actif("BTC-USD", "Bitcoin", "Crypto", "bitcoin price",
          "ETP Bitcoin (ex. CoinShares BITC) ou plateforme agréée AMF/MiCA", "btcusd",
          ("etf inflows", "adoption", "halving"), ("etf outflows", "hack", "ban", "crackdown")),
    Actif("ETH-USD", "Ethereum", "Crypto", "ethereum price",
          "ETP Ethereum ou plateforme agréée AMF/MiCA", "ethusd",
          ("etf inflows", "upgrade"), ("etf outflows", "hack")),
    Actif("SOL-USD", "Solana", "Crypto", "solana price",
          "CFD Solana sur Capital.com (levier max 2:1)", "solusd",
          ("etf inflows", "adoption", "partnership", "upgrade"), ("hack", "exploit", "outflows", "lawsuit", "delisting")),
    Actif("DOGE-USD", "Dogecoin", "Crypto", "dogecoin price",
          "CFD Dogecoin sur Capital.com (levier max 2:1)", "dogeusd",
          ("etf inflows", "adoption", "partnership", "upgrade"), ("hack", "exploit", "outflows", "lawsuit", "delisting")),
]

# Grandes actions suivies par la stratégie de fond : ticker -> (nom à chercher dans Capital.com, secteur).
# La liste est volontairement large, perdantes d'hier comprises : chaque jour, seules les plus échangées EN DOLLARS à cette
# date sont retenues (voir tendance.py). Sans ça, tester une stratégie sur « les stars d'aujourd'hui » serait de la triche.
_SECTEURS = {
    "Tech": """AAPL Apple|MSFT Microsoft|NVDA Nvidia|INTC Intel|AMD AMD|QCOM Qualcomm|AVGO Broadcom|MU Micron|TXN Texas Instruments|
        AMAT Applied Materials|LRCX Lam Research|CSCO Cisco|ORCL Oracle|IBM IBM|CRM Salesforce|ADBE Adobe|NOW ServiceNow|SMCI Super Micro|
        ARM Arm|DELL Dell|MRVL Marvell|PANW Palo Alto Networks|CRWD CrowdStrike|SNOW Snowflake|DDOG Datadog|TSM TSMC|ASML ASML|INTU Intuit|
        ANET Arista Networks|PLTR Palantir|TWLO Twilio|DOCU DocuSign|SHOP Shopify|ZM Zoom|APP AppLovin|NET Cloudflare|WDC Western Digital|
        STX Seagate|HPQ HP|CRWV CoreWeave|NBIS Nebius|IONQ IonQ|SNDK SanDisk""",
    "Internet et médias": """GOOGL Alphabet (Google)|META Meta (Facebook)|NFLX Netflix|DIS Disney|CMCSA Comcast|T AT&T|VZ Verizon|
        TMUS T-Mobile US|SNAP Snap|BABA Alibaba|BIDU Baidu|JD JD.com|PDD PDD (Temu)|UBER Uber|LYFT Lyft|ABNB Airbnb|BKNG Booking|ROKU Roku|
        CHTR Charter|RDDT Reddit|SPOT Spotify|DASH DoorDash|EBAY eBay|RBLX Roblox|GPRO GoPro""",
    "Finance": """BRK-B Berkshire Hathaway|JPM JPMorgan|BAC Bank of America|WFC Wells Fargo|C Citigroup|GS Goldman Sachs|MS Morgan Stanley|
        V Visa|MA Mastercard|PYPL PayPal|AXP American Express|AIG AIG|MET MetLife|USB U.S. Bancorp|SCHW Charles Schwab|BLK BlackRock|SOFI SoFi|
        HOOD Robinhood|COIN Coinbase|XYZ Block|MSTR Strategy (MicroStrategy)|AFRM Affirm|UPST Upstart|MARA MARA|RIOT Riot Platforms|DB Deutsche Bank""",
    "Santé": """JNJ Johnson & Johnson|PFE Pfizer|MRK Merck|ABBV AbbVie|BMY Bristol-Myers Squibb|GILD Gilead|AMGN Amgen|BIIB Biogen|LLY Eli Lilly|
        UNH UnitedHealth|CVS CVS Health|MRNA Moderna|ISRG Intuitive Surgical|TMO Thermo Fisher|DHR Danaher|ABT Abbott|MDT Medtronic|NVO Novo Nordisk|
        VRTX Vertex|REGN Regeneron|ILMN Illumina|TEVA Teva|BHC Bausch Health|NVAX Novavax|CGC Canopy Growth|TLRY Tilray""",
    "Consommation": """AMZN Amazon|TSLA Tesla|WMT Walmart|TGT Target|COST Costco|HD Home Depot|LOW Lowe's|NKE Nike|SBUX Starbucks|MCD McDonald's|
        PG Procter & Gamble|KO Coca-Cola|PEP PepsiCo|PM Philip Morris|MO Altria|KHC Kraft Heinz|M Macy's|KSS Kohl's|PTON Peloton|GME GameStop|AMC AMC|
        F Ford|GM General Motors|NIO NIO|RIVN Rivian|LCID Lucid|CMG Chipotle|WYNN Wynn Resorts|LVS Las Vegas Sands|CVNA Carvana|DKNG DraftKings""",
    "Énergie et matières": """XOM ExxonMobil|CVX Chevron|COP ConocoPhillips|SLB SLB (Schlumberger)|OXY Occidental Petroleum|HAL Halliburton|
        KMI Kinder Morgan|DVN Devon Energy|EOG EOG Resources|VLO Valero|MPC Marathon Petroleum|FCX Freeport-McMoRan|CLF Cleveland-Cliffs|VALE Vale|
        PBR Petrobras|NEM Newmont|B Barrick|ENPH Enphase|FSLR First Solar|NEE NextEra Energy|RIG Transocean|APA APA|AA Alcoa|NUE Nucor|PLUG Plug Power|
        VST Vistra|CEG Constellation Energy|OKLO Oklo""",
    "Industrie": """GE General Electric|BA Boeing|CAT Caterpillar|LMT Lockheed Martin|RTX RTX|HON Honeywell|MMM 3M|UPS UPS|FDX FedEx|DE Deere|
        DAL Delta Air Lines|UAL United Airlines|AAL American Airlines|CCL Carnival|GEV GE Vernova|SPCE Virgin Galactic|ASTS AST SpaceMobile""",
}
ACTIONS = {ligne.split(None, 1)[0]: (ligne.split(None, 1)[1].strip(), secteur) for secteur, liste in _SECTEURS.items() for ligne in liste.split("|")}
COUT_ACTION = 0.0010        # écart achat/vente d'une grande action sur Capital.com, par passage (compté large)

# Séries macro utilisées pour le contexte intermarché (pas tradées directement).
MACRO = {
    "dollar": ("DX-Y.NYB", "usd_i"),   # indice dollar
    "taux10a": ("^TNX", "10usy.b"),    # rendement US 10 ans
    "vix": ("^VIX", "^vix"),           # volatilité implicite S&P 500
}

# ---- Gestion du risque ----
CAPITAL_DEFAUT = 10_000.0   # € — modifiable via la variable d'env CAPITAL
RISQUE_PAR_TRADE = 0.01     # 1 % du capital risqué par position (ordres très sûrs)
RISQUE_REDUIT = 0.005       # 0,5 % pour les ordres « sûrs » (probabilité entre 95 et 97 %)
PROBA_TRES_SUR = 0.97
# L'échelle 15 min ne dispose que de ~60 jours d'historique gratuit : on y exige plus de preuves,
# et la mise y est toujours réduite.
MIN_TRADES_15M = 30
PROBA_MIN_15M = 0.97
MULT_ATR_STOP = 2.0         # stop = 2 × ATR
MULT_ATR_TP1 = 2.0          # objectif 1 (R:R 1:1, on sécurise la moitié)
MULT_ATR_TP2 = 4.0          # objectif 2 (R:R 1:2)
COUT_TRANSACTION = 0.0005   # coût par défaut (5 pb) si le produit n'est pas listé dans COUTS
GLISSEMENT = 0.0002         # 2 pb : écart de prix dû au retard des données gratuites et à l'exécution

# Spread typique sur Capital.com, en fraction du prix (ordre de grandeur, heures de marché).
# Payé à chaque changement de position dans les backtests : un produit cher à trader doit le mériter.
COUTS = {
    "GC=F": 0.0001, "SI=F": 0.0005, "PL=F": 0.0010, "GDX": 0.0010, "HG=F": 0.0005,
    "CL=F": 0.0004, "BZ=F": 0.0004, "NG=F": 0.0015, "ZW=F": 0.0010, "ZC=F": 0.0010,
    "^GSPC": 0.0001, "^NDX": 0.0001, "^FCHI": 0.0002, "^GDAXI": 0.0001,
    "EURUSD=X": 0.0001, "JPY=X": 0.0001, "BTC-USD": 0.0010, "ETH-USD": 0.0012,
    "SOL-USD": 0.0015, "DOGE-USD": 0.0020,
}


def cout(ticker: str) -> float:
    return COUTS.get(ticker, COUT_ACTION if ticker in ACTIONS else COUT_TRANSACTION) + GLISSEMENT


# Financement de nuit d'un CFD à effet de levier, par jour, en fraction de la position (Capital.com, achats : environ
# 0,016 % sur l'or, 0,062 % sur les cryptos ; arrondi au plus cher). Oublié dans les tests jusqu'au 21/12/2026.
# Sans levier (1:1), Capital.com n'en facture pas, sauf sur quelques marchés : d'où le levier 1:1 des ordres longs.
def financement(categorie: str) -> float:
    return 0.0006 if categorie == "Crypto" else 0.0002

# ---- Décision ----
SEUIL_ACHAT = 0.30
SEUIL_VENTE = -0.30
POIDS_TECHNIQUE = 0.70
POIDS_INTERMARCHE = 0.15
POIDS_NEWS = 0.15
HISTORIQUE_ANNEES = 12

# ---- Trading rapide : échelles de temps et Capital.com ----
# Échelle -> (intervalle Yahoo, jours d'historique). "4h" est reconstruit à partir des bougies 1 h.
# Le 5 min a été retiré : avec des prix gratuits différés d'environ 10 min, il ne peut pas être précis.
ECHELLES = {"15m": ("15m", 60), "1h": ("60m", 730), "4h": ("60m", 730)}
ECHELLES_ALERTES = ("15m", "1h", "4h")   # derniers ordres courts encore ouverts : leurs messages partent toujours
ECHELLES_ORDRES = ()                     # plus AUCUN ordre court (22/12/2026) : rejouée sur 150 actions jamais vues, cette règle perd (labo 11)

# Nom de l'instrument sur Capital.com et levier maximum pour un client particulier (règles ESMA).
CAPITAL_COM = {
    "GC=F": ("Gold", 20), "SI=F": ("Silver", 10), "PL=F": ("Platinum", 10), "GDX": ("VanEck Vectors Gold Miners ETF", 5),
    "HG=F": ("Copper", 10), "CL=F": ("Oil - Crude", 10), "BZ=F": ("Oil - Brent", 10),
    "NG=F": ("Natural Gas", 10), "ZW=F": ("Wheat", 10), "ZC=F": ("Corn", 10),
    "^GSPC": ("US 500", 20), "^NDX": ("US Tech 100", 20), "^FCHI": ("France 40", 20), "^GDAXI": ("Germany 40", 20),
    "EURUSD=X": ("EUR/USD", 30), "JPY=X": ("USD/JPY", 30), "BTC-USD": ("Bitcoin", 2), "ETH-USD": ("Ethereum", 2),
    "SOL-USD": ("Solana", 2), "DOGE-USD": ("Dogecoin", 2),
}
