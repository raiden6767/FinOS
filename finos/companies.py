"""Practice identities grouped by home market and industry. Prices are invented."""

COMPANIES = {
    "India": {
        "Technology": "TCS Tata Consultancy Services|INFY Infosys|HCLTECH HCL Technologies|WIPRO Wipro|TECHM Tech Mahindra|LTIM LTIMindtree|PERSISTENT Persistent Systems|COFORGE Coforge",
        "Finance": "HDFCBANK HDFC Bank|ICICIBANK ICICI Bank|SBIN State Bank of India|KOTAKBANK Kotak Mahindra Bank|AXISBANK Axis Bank|BAJFINANCE Bajaj Finance|BAJAJFINSV Bajaj Finserv|INDUSINDBK IndusInd Bank|BANKBARODA Bank of Baroda|PNB Punjab National Bank|HDFCLIFE HDFC Life|SBILIFE SBI Life|LICI Life Insurance Corporation of India|BSE BSE Limited|CDSL Central Depository Services",
        "Energy": "RELIANCE Reliance Industries|ONGC Oil and Natural Gas Corporation|NTPC NTPC|POWERGRID Power Grid Corporation of India|BPCL Bharat Petroleum|IOC Indian Oil|TATAPOWER Tata Power|ADANIGREEN Adani Green Energy|COALINDIA Coal India|GAIL GAIL India",
        "Consumer": "ITC ITC Limited|HINDUNILVR Hindustan Unilever|NESTLEIND Nestle India|BRITANNIA Britannia Industries|TITAN Titan Company|TRENT Trent|ASIANPAINT Asian Paints|DABUR Dabur India|MARICO Marico|VBL Varun Beverages|DMART Avenue Supermarts|ETERNAL Eternal (Zomato)|SWIGGY Swiggy",
        "Healthcare": "SUNPHARMA Sun Pharmaceutical|CIPLA Cipla|DRREDDY Dr Reddy’s Laboratories|DIVISLAB Divi’s Laboratories|APOLLOHOSP Apollo Hospitals|LUPIN Lupin|BIOCON Biocon",
        "Industrials": "LT Larsen and Toubro|BEL Bharat Electronics|HAL Hindustan Aeronautics|ADANIPORTS Adani Ports|INDIGO InterGlobe Aviation|ULTRACEMCO UltraTech Cement|TATASTEEL Tata Steel|JSWSTEEL JSW Steel|HINDALCO Hindalco Industries|GRASIM Grasim Industries|BHEL Bharat Heavy Electricals|IRCTC Indian Railway Catering and Tourism|ADANIENT Adani Enterprises",
        "Vehicles": "MARUTI Maruti Suzuki|EICHERMOT Eicher Motors|HEROMOTOCO Hero MotoCorp|BAJAJ-AUTO Bajaj Auto|TVSMOTOR TVS Motor|ASHOKLEY Ashok Leyland",
        "Communications": "BHARTIARTL Bharti Airtel|IDEA Vodafone Idea",
    },
    "United States": {
        "Technology": "AVGO Broadcom|ORCL Oracle|CRM Salesforce|CSCO Cisco Systems|ADBE Adobe|INTC Intel|QCOM Qualcomm|IBM IBM|MU Micron Technology|TXN Texas Instruments|PLTR Palantir Technologies|NOW ServiceNow|PANW Palo Alto Networks|CRWD CrowdStrike|DELL Dell Technologies|HPQ HP Inc|AMAT Applied Materials|APP AppLovin|SNOW Snowflake|UBER Uber Technologies",
        "Finance": "BAC Bank of America|WFC Wells Fargo|C Citigroup|GS Goldman Sachs|MS Morgan Stanley|BLK BlackRock|AXP American Express|MA Mastercard|SCHW Charles Schwab|PYPL PayPal|COIN Coinbase|HOOD Robinhood Markets",
        "Consumer": "WMT Walmart|COST Costco|HD Home Depot|LOW Lowe’s|TGT Target|MCD McDonald’s|SBUX Starbucks|NKE Nike|PEP PepsiCo|PG Procter and Gamble|MDLZ Mondelez|CLX Clorox|ABNB Airbnb|BKNG Booking Holdings",
        "Healthcare": "LLY Eli Lilly|JNJ Johnson and Johnson|UNH UnitedHealth Group|MRK Merck|PFE Pfizer|ABBV AbbVie|ABT Abbott Laboratories|TMO Thermo Fisher Scientific|AMGN Amgen|GILD Gilead Sciences",
        "Industrials": "CAT Caterpillar|DE Deere|GE GE Aerospace|BA Boeing|RTX RTX Corporation|LMT Lockheed Martin|UPS United Parcel Service|FDX FedEx|F Ford Motor|GM General Motors|HON Honeywell|UNP Union Pacific",
        "Energy": "CVX Chevron|COP ConocoPhillips|NEE NextEra Energy|OXY Occidental Petroleum",
        "Communications": "T AT&T|VZ Verizon|TMUS T-Mobile US|CMCSA Comcast",
    },
    "International": {
        "Technology": "TSM Taiwan Semiconductor Manufacturing|ASML ASML Holding|SAP SAP|SHOP Shopify|SONY Sony Group|ARM Arm Holdings|ERIC Ericsson|NOK Nokia|INFN-DE Infineon Technologies",
        "Consumer": "BABA Alibaba Group|JD JD.com|MELI MercadoLibre|SE Sea Limited|UL Unilever|DEO Diageo|TM Toyota Motor|HMC Honda Motor|RACE Ferrari|NIO NIO|LVMH LVMH|SPOT Spotify",
        "Finance": "HSBC HSBC Holdings|UBS UBS Group|RY Royal Bank of Canada|TD Toronto-Dominion Bank|MUFG Mitsubishi UFJ Financial|SAN Banco Santander|NU Nu Holdings",
        "Healthcare": "NVO Novo Nordisk|AZN AstraZeneca|NVS Novartis|GSK GSK|SNY Sanofi",
        "Energy": "SHEL Shell|BP BP|TTE TotalEnergies|PBR Petrobras|ENB Enbridge|EQNR Equinor",
        "Materials": "RIO Rio Tinto|BHP BHP Group|VALE Vale|GOLD-CA Barrick Mining",
    },
}
