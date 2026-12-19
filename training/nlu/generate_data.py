"""Synthetic code-mixed training data for the VOXNOVA intent + slot model.

Produces word-level BIO-tagged utterances in Kanglish (kn-en), Hinglish (hi-en), Tenglish (te-en)
and Indian English, in Roman and native scripts, with ASR-style noise. Some templates and place
names are held out completely so the test split measures generalisation, not memorisation.

    python generate_data.py --out data --n-per-intent 4000

Each JSONL row: {"words": [...], "tags": ["O", "B-FROM", ...], "intent": "BOOK_RIDE", "lang": "kn", "split": "train"}
"""
import argparse
import json
import random
import re
from pathlib import Path

INTENTS = ["BOOK_TRANSIT_TICKET", "BOOK_RIDE", "ORDER_DELIVERY", "SET_REMINDER", "NAVIGATE",
           "CHECK_STATUS", "CANCEL_BOOKING", "AFFIRM", "DENY", "INFORM", "SMALLTALK", "UNKNOWN",
           # v2 (desktop assistant): online shopping, movie tickets, messages, music/video, Windows controls
           "SHOP_ONLINE", "BOOK_MOVIE", "SEND_MESSAGE", "PLAY_MEDIA", "DEVICE_CONTROL"]
SLOTS = ["FROM", "TO", "DATE", "TIME", "PAX", "MODE", "VEHICLE", "QTY", "ITEM", "ADDRESS", "REMIND", "REF",
         "APP", "MOVIE", "CONTACT", "MESSAGE", "QUERY", "SETTING"]
TAGS = ["O"] + [f"{p}-{s}" for s in SLOTS for p in ("B", "I")]

# ------------------------------------------------------------------ lexicons

PLACES = {
    "blr": ["Majestic", "Kempegowda Bus Station", "Whitefield", "Electronic City", "Koramangala", "Indiranagar",
            "Jayanagar", "Silk Board", "Hebbal", "Yeshwanthpur", "Marathahalli", "MG Road", "KR Puram",
            "Banashankari", "BTM Layout", "HSR Layout", "Malleshwaram", "Rajajinagar", "Vijayanagar",
            "Basavanagudi", "Kengeri", "Yelahanka", "Airport", "Cubbon Park", "Shivajinagar", "Bellandur",
            "Sarjapur", "Peenya", "Nagasandra", "JP Nagar", "Hosur Road", "Bannerghatta Road", "Domlur",
            "Ulsoor", "Frazer Town", "Mysore Road", "Hennur", "RR Nagar", "Vidhana Soudha", "Lalbagh"],
    "hyd": ["Ameerpet", "Gachibowli", "Hitech City", "Secunderabad", "Kukatpally", "Miyapur", "LB Nagar",
            "Dilsukhnagar", "Charminar", "Banjara Hills", "Jubilee Hills", "Uppal", "Mehdipatnam", "Begumpet",
            "Madhapur", "Kondapur", "Koti", "Abids", "Nampally", "Tarnaka"],
    "del": ["Connaught Place", "Rajiv Chowk", "Noida Sector 18", "Noida", "Gurgaon", "Cyber City", "Karol Bagh",
            "Chandni Chowk", "Saket", "Dwarka", "Lajpat Nagar", "Hauz Khas", "Kashmere Gate", "New Delhi Station",
            "Andheri", "Dadar", "Bandra", "Churchgate", "Thane", "Borivali", "Powai", "Kurla", "Ghatkopar"],
}
NATIVE_PLACES = {
    "kn": ["ಮೆಜೆಸ್ಟಿಕ್", "ವೈಟ್‌ಫೀಲ್ಡ್", "ಜಯನಗರ", "ಕೋರಮಂಗಲ", "ಹೆಬ್ಬಾಳ", "ಮಲ್ಲೇಶ್ವರಂ", "ಬನಶಂಕರಿ", "ಯಲಹಂಕ",
           "ಇಂದಿರಾನಗರ", "ರಾಜಾಜಿನಗರ", "ಕೆಂಗೇರಿ", "ಬಸವನಗುಡಿ"],
    "hi": ["कनॉट प्लेस", "नोएडा", "द्वारका", "अंधेरी", "दादर", "करोल बाग", "चांदनी चौक", "साकेत", "गुड़गांव"],
    "te": ["అమీర్‌పేట్", "గచ్చిబౌలి", "సికింద్రాబాద్", "కూకట్‌పల్లి", "మియాపూర్", "చార్మినార్", "ఉప్పల్", "కోఠి"],
}
# Held out entirely from training: the test split shows how the model handles places it never saw.
HELDOUT_PLACES = {"Lalbagh", "Hennur", "Domlur", "Tarnaka", "Powai", "Saket", "ಬಸವನಗುಡಿ", "साकेत", "కోఠి"}

NAME_PARTS = ["Shanti", "Gandhi", "Nehru", "Rama", "Krishna", "Vidya", "Lakshmi", "Ganesh", "Sri", "Anand",
              "Vasanth", "Kamala", "Ashok", "Sanjay", "Hari", "Sai", "Durga", "Netaji", "Ambedkar", "Tagore"]
NAME_SUFFIX = ["Nagar", "Layout", "Circle", "Cross", "Colony", "Puram", "Pura", "Halli", "Palya", "Market",
               "Bus Stand", "Metro Station", "Road", "Chowk", "Gate", "Park"]


def synth_place(rng):
    r = rng.random()
    if r < 0.15:
        return f"Sector {rng.randint(1, 140)}"
    if r < 0.25:
        return f"{rng.randint(1, 9)}th Block {rng.choice(NAME_PARTS)} {rng.choice(['Nagar', 'Layout'])}"
    return f"{rng.choice(NAME_PARTS)} {rng.choice(NAME_SUFFIX)}"


ITEMS = {
    "all": ["dosa", "masala dosa", "idli", "vada", "biryani", "chicken biryani", "veg biryani", "filter coffee",
            "coffee", "tea", "chai", "pizza", "burger", "milk", "bread", "eggs", "curd", "paneer butter masala",
            "samosa", "paratha", "aloo paratha", "rice", "water bottle", "fried rice", "noodles", "rava idli",
            "set dosa", "pongal", "upma", "kesari bath", "bisi bele bath", "parotta", "gobi manchurian", "lassi",
            "butter naan", "dal", "chapati", "mutton biryani", "ice cream", "banana", "onion", "tomato"],
    "kn": ["ಮಸಾಲ ದೋಸೆ", "ಇಡ್ಲಿ", "ವಡೆ", "ಕಾಫಿ", "ಟೀ", "ಬಿರಿಯಾನಿ", "ಹಾಲು", "ಮೊಸರು", "ದೋಸೆ"],
    "hi": ["समोसा", "चाय", "पराठा", "बिरयानी", "दूध", "रोटी", "लस्सी"],
    "te": ["దోశ", "ఇడ్లీ", "బిర్యానీ", "టీ", "కాఫీ", "పాలు", "వడ"],
}
HELDOUT_ITEMS = {"kesari bath", "lassi", "pongal", "రొట్టె"}
UNITS = ["plate", "packet", "litre", "bottle", "box", "piece"]

QTY = {
    "kn": ["ondu", "eradu", "mooru", "naalku", "aidu", "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು"],
    "hi": ["ek", "do", "teen", "char", "paanch", "एक", "दो", "तीन", "चार"],
    "te": ["okati", "rendu", "moodu", "naalugu", "aidu", "ఒకటి", "రెండు", "మూడు"],
    "en": ["one", "two", "three", "four", "five"],
}
PAX = {
    "kn": ["obbaru", "ibbaru", "ibbaru jana", "mooru jana", "naalku jana", "2 jana", "3 jana", "ಇಬ್ಬರು", "ಮೂರು ಜನ"],
    "hi": ["ek aadmi", "do log", "teen log", "char log", "2 log", "do logon", "दो लोग", "तीन लोग"],
    "te": ["okaru", "iddaru", "mugguru", "naluguru", "2 mandi", "ఇద్దరు", "ముగ్గురు"],
    "en": ["one person", "two people", "2 people", "three people", "4 persons", "2 tickets", "3 tickets"],
}
DATE = {
    "kn": ["naale", "nale", "ivattu", "ivathu", "naadiddu", "ನಾಳೆ", "ಇವತ್ತು", "ನಾಡಿದ್ದು", "somavara", "shukravara"],
    "hi": ["kal", "aaj", "parso", "कल", "आज", "परसों", "somvar ko", "shukravar ko"],
    "te": ["repu", "eeroju", "ellundi", "రేపు", "ఈరోజు", "ఎల్లుండి", "somavaram"],
    "en": ["tomorrow", "today", "day after tomorrow", "on monday", "on friday", "this saturday"],
}
TIME = {
    "kn": ["belige 9 ge", "belige 8 gantege", "sanje 6 ge", "sanje 7 gantege", "raatri 10 ge", "madhyahna 2 ge",
           "9 ge", "10 gantege", "9:30 ge", "eega", "ega", "ಬೆಳಿಗ್ಗೆ 9 ಗಂಟೆಗೆ", "ಸಂಜೆ 6 ಗಂಟೆಗೆ", "11 ge"],
    "hi": ["subah 9 baje", "subah 7 baje", "shaam 6 baje", "raat 10 baje", "dopahar 2 baje", "9 baje", "abhi",
           "turant", "saade 9 baje", "10:30 baje", "सुबह 9 बजे", "शाम 6 बजे", "abhi ke abhi"],
    "te": ["udayam 9 gantalaki", "sayantram 6 ki", "raatri 10 ki", "madhyaahnam 2 ki", "9 ki", "ippudu",
           "ippude", "ఉదయం 9 గంటలకు", "సాయంత్రం 6 కి", "10:30 ki"],
    "en": ["at 9 am", "at 6 pm", "at 9:30", "in the morning at 8", "at 7 in the evening", "now", "right now",
           "at 10", "by 5 pm"],
}
MODE = {"kn": ["metro", "bus", "BMTC bus", "train", "ಮೆಟ್ರೋ", "ಬಸ್"], "hi": ["metro", "bus", "train", "मेट्रो", "बस"],
        "te": ["metro", "bus", "train", "మెట్రో", "బస్సు"], "en": ["metro", "bus", "train"]}
VEHICLE = {"kn": ["auto", "cab", "bike", "taxi", "ಆಟೋ"], "hi": ["auto", "cab", "bike", "taxi", "rickshaw", "ऑटो"],
           "te": ["auto", "cab", "bike", "taxi", "ఆటో"], "en": ["auto", "cab", "bike taxi", "taxi", "car"]}
ADDRESS = {"kn": ["mane ge", "office ge", "ನಮ್ಮ ಮನೆಗೆ"], "hi": ["ghar pe", "office pe", "mere ghar"],
           "te": ["intiki", "office ki", "maa intiki"], "en": ["home", "my office", "the hostel"]}
ADDRESS_FULL = ["3rd cross Jayanagar", "flat 402 Prestige Apartments", "12th main Indiranagar", "PG near Silk Board",
                "Sector 62 Noida", "block B hostel", "house number 45 Ameerpet"]
REMIND = {
    "kn": ["medicine tagoloke", "amma ge call maadoke", "current bill kattoke", "gas book maadoke",
           "meeting ge hogoke", "milk tharoke", "train ticket book maadoke", "bus ticket book maadoke",
           "vegetables khareedi maadoke", "tarkari tharoke", "auto book maadoke", "biryani order maadoke",
           "movie ticket book maadoke", "rent kattoke"],
    "hi": ["dawai lene ka", "mummy ko call karne ka", "bijli bill bharne ka", "gas booking karne ka",
           "meeting join karne ka", "gym jaane ka", "train ticket book karne ka", "sabzi lene ka",
           "cab book karne ka", "khana order karne ka", "movie ticket book karne ka", "rent bharne ka"],
    "te": ["mandulu vesukovadaniki", "ammaki call cheyyadaniki", "current bill kattadaniki", "meeting ki vellali ani",
           "train ticket book cheyyadaniki", "kooragayalu konadaniki", "auto book cheyyadaniki",
           "biryani order cheyyadaniki", "rent kattadaniki"],
    "en": ["take my medicine", "call mom", "pay the electricity bill", "join the standup meeting", "water the plants",
           "book the train tickets", "buy vegetables", "order groceries", "book a cab to the airport", "pay rent"],
}


# ------------------------------------------------------------------ v2 lexicons (desktop assistant)
APPS = {  # app names as people say them; tagged APP. Native spellings as speech models write them.
    "food": ["swiggy", "zomato", "blinkit", "zepto", "instamart", "స్విగ్గీ", "జొమాటో", "स्विगी", "ज़ोमैटो", "ಸ್ವಿಗ್ಗಿ", "ಜೊಮ್ಯಾಟೊ"],
    "ride": ["uber", "ola", "rapido", "namma yatri", "ఉబర్", "ओला", "ಉಬರ್", "ಓಲಾ"],
    "shop": ["amazon", "flipkart", "myntra", "meesho", "ajio", "అమెజాన్", "ఫ్లిప్‌కార్ట్", "अमेज़न", "फ्लिपकार्ट",
             "ಅಮೆಜಾನ್", "ಫ್ಲಿಪ್‌ಕಾರ್ಟ್"],
    "media": ["youtube", "spotify", "యూట్యూబ్", "यूट्यूब", "ಯೂಟ್ಯೂಬ್"],
    "desk": ["notepad", "calculator", "chrome", "settings", "file explorer", "word", "excel", "paint", "camera",
             "vs code", "powerpoint", "whatsapp", "spotify", "task manager", "control panel"],
}
HELDOUT_APPS = {"meesho", "namma yatri", "instamart", "task manager"}
PRODUCTS = {
    "all": ["headphones", "earphones", "bluetooth earphones", "phone cover", "mobile cover", "charger", "fast charger",
            "power bank", "usb cable", "type c cable", "laptop bag", "backpack", "shoes", "running shoes", "slippers",
            "t shirt", "jeans", "kurta", "saree", "watch", "smart watch", "notebook", "pen", "mouse", "keyboard",
            "bluetooth speaker", "trimmer", "mixer grinder", "iron box", "bedsheet", "pillow", "umbrella",
            "sunglasses", "wallet", "perfume", "tiffin box", "pressure cooker", "phone stand", "hair dryer",
            "school bag", "lunch box", "books", "monitor", "pen drive", "memory card", "selfie stick"],
    "kn": ["ಹೆಡ್‌ಫೋನ್", "ಚಾರ್ಜರ್", "ಶೂ"], "hi": ["हेडफोन", "चार्जर", "जूते", "घड़ी"], "te": ["హెడ్‌ఫోన్", "ఛార్జర్", "చెప్పులు"],
}
HELDOUT_PRODUCTS = {"selfie stick", "pen drive", "hair dryer", "చెప్పులు"}
MOVIES = ["Pushpa 2", "Devara", "Salaar", "KGF 2", "Kantara", "Jawan", "Pathaan", "Animal", "Stree 2", "RRR", "Leo",
          "Jailer", "Bagheera", "Game Changer", "Toxic", "Avatar", "Inside Out 2", "Dune", "Hanu Man", "Dunki",
          "Singham Again", "Kalki", "Max", "Fighter", "Bhairathi Ranagal", "Lucky Baskhar", "Amaran", "Vettaiyan",
          "Bhool Bhulaiyaa 3", "Moana 2", "Gladiator 2", "Sankranthiki Vasthunam", "UI", "Daaku Maharaaj",
          "పుష్ప 2", "దేవర", "पुष्पा 2", "ಕಾಂತಾರ", "ಭೈರತಿ ರಣಗಲ್"]
HELDOUT_MOVIES = {"Kalki", "Max", "Fighter", "UI", "Amaran", "ಭೈರತಿ ರಣಗಲ್"}
CONTACTS = {
    "kn": ["amma", "appa", "akka", "tamma", "ajji", "Rahul", "Priya", "Kavya", "Suresh", "Ramesh", "boss", "manager",
           "ಅಮ್ಮ", "ಅಪ್ಪ", "ಅಕ್ಕ"],
    "hi": ["mummy", "papa", "didi", "bhai", "dadi", "Rahul", "Priya", "Neha", "Amit", "Pooja", "boss", "sir",
           "मम्मी", "पापा", "दीदी"],
    "te": ["amma", "nanna", "akka", "chelli", "thammudu", "Ravi", "Sneha", "Divya", "Arjun", "Kiran", "boss",
           "అమ్మ", "నాన్న", "అక్క"],
    "en": ["mom", "dad", "Rahul", "Priya", "Arjun", "Sneha", "my boss", "the team", "Kiran", "Ananya"],
}
HELDOUT_CONTACTS = {"ajji", "dadi", "chelli", "Ananya", "Pooja"}
MESSAGES = {
    "kn": ["naanu late aagthini", "naanu mane ge barta iddini", "oota aaytha", "meeting ge 10 nimisha late",
           "nanage call maadu", "naale sigona", "happy birthday", "naanu reach aade", "bus alli iddini",
           "ನಾನು ಲೇಟ್ ಆಗ್ತೀನಿ", "ಮನೆಗೆ ಬರ್ತಾ ಇದ್ದೀನಿ"],
    "hi": ["main late ho jaunga", "ghar aa raha hoon", "khana kha liya", "mujhe call karo", "meeting 5 baje hai",
           "kal milte hain", "happy birthday", "main pahunch gaya", "traffic mein hoon", "मैं लेट हो जाऊंगा",
           "घर आ रहा हूँ"],
    "te": ["nenu late avthanu", "intiki vasthunna", "bhojanam ayyinda", "naaku call cheyyi", "repu kaluddam",
           "happy birthday", "nenu reach ayyanu", "traffic lo unnanu", "నేను లేట్ అవుతాను", "ఇంటికి వస్తున్నా"],
    "en": ["i will be late", "reached home", "call me back", "running ten minutes late", "happy birthday",
           "see you tomorrow", "i am on my way", "stuck in traffic", "the meeting is at five"],
}
QUERIES = {
    "all": ["arijit singh songs", "telugu songs", "kannada songs", "hindi songs", "devotional songs", "pushpa songs",
            "cricket highlights", "lofi music", "spb songs", "ilayaraja hits", "kids rhymes", "comedy videos",
            "biryani recipe", "news", "old melodies", "workout music", "anirudh songs", "dsp songs", "ar rahman songs",
            "kishore kumar songs", "bhajans", "motivational speech", "rain sounds", "trending songs", "songs",
            "music", "video songs", "movie trailer"],
    "kn": ["ಕನ್ನಡ ಹಾಡುಗಳು", "ಭಕ್ತಿ ಗೀತೆ"], "hi": ["पुराने गाने", "भजन"], "te": ["తెలుగు పాటలు", "భక్తి పాటలు"],
}
HELDOUT_QUERIES = {"rain sounds", "anirudh songs", "movie trailer", "భక్తి పాటలు"}
SETTINGS_ = {"kn": ["volume", "sound", "brightness", "wifi", "bluetooth", "ವಾಲ್ಯೂಮ್"],
             "hi": ["volume", "awaaz", "brightness", "wifi", "bluetooth", "आवाज़"],
             "te": ["volume", "sound", "brightness", "wifi", "bluetooth", "వాల్యూమ్"],
             "en": ["volume", "sound", "brightness", "wifi", "bluetooth", "screen brightness"]}

# Case markers glued to (or written after) place names in speech transcripts.
FROM_MARK = {"kn": ["inda", "ninda", "nindha", "ಇಂದ", "ನಿಂದ"], "hi": ["se", "से"], "te": ["nunchi", "nundi", "నుంచి"],
             "en": ["from"]}
TO_MARK = {"kn": ["ge", "ige", "kke", "ಗೆ", "ಕ್ಕೆ"], "hi": ["tak", "ko", "तक"], "te": ["ki", "ku", "varaku", "కి"],
           "en": ["to"]}

# ------------------------------------------------------------------ templates
# {SLOT} placeholders are filled and tagged; everything else is O. Templates prefixed with "!" are held out.

T = {
 "BOOK_TRANSIT_TICKET": {
  "kn": ["{FROM} {fm} {TO} {tm} {MODE} ticket book maadi", "{DATE} {TIME} {FROM} {fm} {TO} {tm} {PAX} {MODE} ticket beku",
         "{PAX} ge {FROM} {fm} {TO} {tm} {MODE} ticket book maadi", "{TO} {tm} {MODE} ticket beku {FROM} {fm}",
         "ondu {MODE} ticket {FROM} {fm} {TO} {tm} {DATE}", "{MODE} ticket book maadu {TO} {tm} {PAX}",
         "{FROM} {fm} {TO} {tm} hogbeku {MODE} ticket maadi {TIME}", "ನನಗೆ {FROM} {fm} {TO} {tm} {MODE} ಟಿಕೆಟ್ ಬೇಕು",
         "!{DATE} {TO} {tm} hogoke {MODE} ticket book maadkodi {FROM} {fm}", "!{PAX} {MODE} pass {FROM} {fm} {TO} {tm}"],
  "hi": ["{FROM} {fm} {TO} {tm} {MODE} ka ticket book karo", "{DATE} {TIME} {FROM} {fm} {TO} {tm} {PAX} ka {MODE} ticket chahiye",
         "{TO} ke liye {MODE} ticket book kar do {FROM} {fm}", "{PAX} ke liye {MODE} ticket {FROM} {fm} {TO} {tm}",
         "bhaiya {FROM} {fm} {TO} {tm} {MODE} ki ticket nikalo", "mujhe {TO} jaana hai {MODE} ticket book karo {DATE}",
         "{FROM} {fm} {TO} {tm} {MODE} टिकट बुक करो", "!{DATE} {TIME} {TO} ke liye {PAX} {MODE} ticket chahiye {FROM} {fm}",
         "!ek {MODE} ticket {TO} tak kaat do"],
  "te": ["{FROM} {fm} {TO} {tm} {MODE} ticket book cheyyi", "{DATE} {TIME} {FROM} {fm} {TO} {tm} {PAX} ki {MODE} ticket kavali",
         "{TO} {tm} {MODE} ticket kavali {FROM} {fm}", "{PAX} ki {MODE} ticket book cheyyandi {FROM} {fm} {TO} {tm}",
         "naaku {FROM} {fm} {TO} {tm} {MODE} టికెట్ కావాలి", "!{DATE} {TO} {tm} vellali {MODE} ticket book cheyyi"],
  "en": ["book a {MODE} ticket from {FROM} to {TO}", "{PAX} {MODE} tickets from {FROM} to {TO} {DATE} {TIME}",
         "i need a {MODE} ticket to {TO} from {FROM}", "get me a {MODE} ticket {FROM} to {TO} for {PAX}",
         "!buy {MODE} tickets to {TO} {DATE} {TIME} starting {FROM}"],
 },
 "BOOK_RIDE": {
  "kn": ["{FROM} {fm} {TO} {tm} {VEHICLE} book maadi", "{TO} {tm} ondu {VEHICLE} beku {TIME}",
         "{VEHICLE} book maadu {FROM} {fm} {TO} {tm}", "{DATE} {TIME} {TO} {tm} {VEHICLE} book maadi",
         "anna {TO} {tm} hogbeku {VEHICLE} kalsi", "{FROM} {fm} {TO} {tm} ondu {VEHICLE} maadi {TIME}",
         "ನನಗೆ {TO} {tm} {VEHICLE} ಬೇಕು", "{APPR} alli {FROM} {fm} {TO} {tm} {VEHICLE} book maadi",
         "!{TIME} {FROM} {fm} {VEHICLE} beku {TO} {tm} hogoke"],
  "hi": ["{FROM} {fm} {TO} {tm} {VEHICLE} book karo", "{TO} ke liye {VEHICLE} book karo {TIME}",
         "bhaiya {TO} jaana hai {VEHICLE} bulao", "{DATE} {TIME} {FROM} {fm} {TO} {tm} {VEHICLE} chahiye",
         "ek {VEHICLE} book kar do {TO} tak {FROM} {fm}", "{TO} जाने के लिए {VEHICLE} बुक करो",
         "{APPR} pe {FROM} {fm} {TO} {tm} {VEHICLE} book karo",
         "!{TIME} {VEHICLE} bhejo {FROM} pe {TO} jaana hai"],
  "te": ["{FROM} {fm} {TO} {tm} {VEHICLE} book cheyyi", "{TO} {tm} {VEHICLE} kavali {TIME}",
         "{DATE} {TIME} {TO} {tm} vellali {VEHICLE} book cheyyandi", "anna {TO} {tm} {VEHICLE} pampinchu",
         "{APPR} lo {FROM} {fm} {TO} {tm} {VEHICLE} book cheyyi",
         "!{FROM} {fm} {VEHICLE} kavali {TO} {tm}"],
  "en": ["book an {VEHICLE} from {FROM} to {TO}", "i need a {VEHICLE} to {TO} {TIME}",
         "get me a {VEHICLE} to {TO} from {FROM} {DATE} {TIME}", "call a {VEHICLE} to {TO}",
         "book an {APPR} {VEHICLE} from {FROM} to {TO}",
         "!schedule a {VEHICLE} pickup at {FROM} going to {TO} {TIME}"],
 },
 "ORDER_DELIVERY": {
  "kn": ["{ITEMS} order maadi", "{ITEMS} beku {ADDRESS} kalsi", "{ITEMS} tharisi", "{ITEMS} order maadu bega",
         "{ITEMS} order maadi {ADDRESS}", "ನನಗೆ {ITEMS} ಬೇಕು", "{ITEMS} ಆರ್ಡರ್ ಮಾಡಿ", "{APPF} alli {ITEMS} order maadi",
         "{APPF} inda {ITEMS} tharisi", "{ITEMS} {APPF} nalli order maadu", "!hasivagide {ITEMS} order maadi"],
  "hi": ["{ITEMS} order karo", "{ITEMS} mangwa do {ADDRESS}", "mujhe {ITEMS} chahiye", "{ITEMS} bhej do {ADDRESS}",
         "{ITEMS} ऑर्डर करो", "{APPF} se {ITEMS} order karo", "{APPF} pe {ITEMS} mangao", "{ITEMS} {APPF} se mangwa do",
         "!bhook lagi hai {ITEMS} manga do"],
  "te": ["{ITEMS} order cheyyi", "{ITEMS} kavali {ADDRESS} pampinchu", "naaku {ITEMS} kavali",
         "{ITEMS} ఆర్డర్ చేయి", "{APPF} lo {ITEMS} order cheyyi", "{APPF} nunchi {ITEMS} teppinchu",
         "!aakaliga undi {ITEMS} order cheyyandi"],
  "en": ["order {ITEMS}", "i want {ITEMS} delivered to {ADDRESS}", "get me {ITEMS}", "please order {ITEMS} for {ADDRESS}",
         "order {ITEMS} on {APPF}", "get {ITEMS} from {APPF}",
         "!can you deliver {ITEMS}"],
 },
 "SET_REMINDER": {
  "kn": ["{DATE} {TIME} {REMIND} nenapisu", "{TIME} {REMIND} remind maadi", "{REMIND} remind maadi {DATE} {TIME}",
         "{DATE} {TIME} {REMIND} remainder haaki", "{DATE} {TIME} {REMIND} reminder haaku please",
         "{TIME} {REMIND} ondu remainder set maadi",
         "{DATE} {TIME} ondu reminder set maadi {REMIND}", "ನನಗೆ {TIME} {REMIND} ನೆನಪಿಸು",
         "!{TIME} {REMIND} alarm idu"],
  "hi": ["{DATE} {TIME} {REMIND} reminder lagao", "{TIME} mujhe {REMIND} yaad dilana", "{REMIND} reminder set karo {DATE} {TIME}",
         "{DATE} {TIME} {REMIND} remainder laga do", "{TIME} {REMIND} ka reminder daal do",
         "{DATE} {TIME} याद दिलाना {REMIND}", "!{TIME} ka alarm lagao {REMIND}"],
  "te": ["{DATE} {TIME} {REMIND} gurthu cheyyi", "{TIME} {REMIND} reminder pettu", "{REMIND} remind cheyyi {DATE} {TIME}",
         "{DATE} {TIME} {REMIND} remainder pettu", "{TIME} {REMIND} gurthu cheyyandi please",
         "!{TIME} {REMIND} alarm pettu"],
  "en": ["remind me to {REMIND} {DATE} {TIME}", "set a reminder {TIME} to {REMIND}", "{DATE} {TIME} remind me to {REMIND}",
         "set a remainder {DATE} {TIME} to {REMIND}",
         "!don't let me forget to {REMIND} {TIME}"],
 },
 "NAVIGATE": {
  "kn": ["{TO} {tm} daari torisu", "{TO} {tm} hege hogodu", "{FROM} {fm} {TO} {tm} route helu", "{TO} {tm} navigation haaku",
         "{TO} yelli ide", "ನನಗೆ {TO} {tm} ದಾರಿ ತೋರಿಸು", "!{TO} {tm} map open maadi"],
  "hi": ["{TO} ka rasta batao", "{TO} kaise jaaye", "{FROM} {fm} {TO} {tm} ka route dikhao", "{TO} ke liye navigation chalu karo",
         "{TO} किधर है", "!{TO} ka map kholo"],
  "te": ["{TO} {tm} daari chupinchu", "{TO} {tm} ela vellali", "{FROM} {fm} {TO} {tm} route chupinchu", "!{TO} map open cheyyi"],
  "en": ["directions to {TO}", "how do i get to {TO}", "navigate to {TO} from {FROM}", "show me the route to {TO}",
         "!take me to {TO} on maps"],
 },
 "CHECK_STATUS": {
  "kn": ["nanna order elli ide", "nanna {KIND} yelli bandide", "{REF} status yenu", "order innu yaake banilla",
         "nanna {KIND} status helu", "ನನ್ನ ಆರ್ಡರ್ ಎಲ್ಲಿ ಇದೆ", "!{KIND} yaavaga barutte", "!{REF} elli ide"],
  "hi": ["mera order kahan hai", "mera {KIND} kahan pahuncha", "{REF} ka status batao", "order abhi tak kyun nahi aaya",
         "{KIND} ka status kya hai", "मेरा ऑर्डर कहाँ है", "!{KIND} kab tak aayega"],
  "te": ["naa order ekkada undi", "naa {KIND} ekkada vachindi", "{REF} status enti", "order inka raaledu enduku",
         "!{KIND} eppudu vastundi"],
  "en": ["where is my order", "track my {KIND}", "what is the status of {REF}", "has my {KIND} arrived",
         "!is my {KIND} on the way", "!where is {REF}"],
 },
 "CANCEL_BOOKING": {
  "kn": ["nanna {KIND} cancel maadi", "{REF} cancel maadi", "aa {KIND} beda cancel maadi", "order cancel maadbidi",
         "ನನ್ನ {KIND} ಕ್ಯಾನ್ಸಲ್ ಮಾಡಿ", "!hindina {KIND} cancel maadu"],
  "hi": ["mera {KIND} cancel karo", "{REF} cancel kar do", "woh {KIND} cancel karna hai", "order cancel kar do bhai",
         "!pichla {KIND} radd karo"],
  "te": ["naa {KIND} cancel cheyyi", "{REF} cancel cheyyandi", "aa {KIND} vaddu cancel cheyyi", "!mundu {KIND} cancel cheyyi"],
  "en": ["cancel my {KIND}", "cancel {REF}", "i want to cancel the {KIND}", "!please call off my {KIND}"],
 },
 "AFFIRM": {
  "kn": ["houdu", "hudu", "howdu", "haudu", "sari", "sari sari", "ok maadi", "houdu maadi", "haa book maadi", "sari anna",
         "ಹೌದು", "ಸರಿ", "haudu confirm", "houdu confirm maadi", "sari maadi", "ok anna", "houdu ade", "sari hogona",
         "maadi maadi", "book maadi sari", "houdu sir", "ok ok", "sari confirm", "ಹೌದು ಮಾಡಿ", "ಸರಿ ಬುಕ್ ಮಾಡಿ",
         "aagli maadi", "!aaythu maadi", "!sari kanri"],
  "hi": ["haan", "haa", "haan ji", "theek hai", "haan kar do", "haan book karo", "bilkul", "ha bhai", "हाँ", "ठीक है",
         "haan haan", "ji haan", "kar do", "haan confirm karo", "theek hai bhai", "zaroor", "haan sahi hai", "ok kar do",
         "haan bilkul", "हाँ कर दो", "ठीक है बुक करो", "!chalo kar do", "!haan chalega"],
  "te": ["avunu", "sare", "ok cheyyi", "avunu book cheyyi", "sare anna", "అవును", "సరే", "avunu andi", "sare cheyyandi",
         "confirm cheyyi", "avunu correct", "ok andi", "sare sare", "అవును చేయండి", "సరే బుక్ చేయి",
         "!alage cheyyi", "!aunu cheyyandi"],
  "en": ["yes", "yes please", "ok", "okay", "confirm", "go ahead", "sure", "yeah book it", "do it", "correct",
         "yeah", "yup", "yes confirm", "that's right", "sounds good", "please go ahead", "ok book it", "absolutely",
         "yes do it", "fine", "alright", "!yep that's right", "!sure thing"],
 },
 "DENY": {
  "kn": ["beda", "illa", "beda bidi", "illa beda", "cancel", "beda cancel maadi", "ಬೇಡ", "ಇಲ್ಲ", "illa sir", "beda anna",
         "beda beda", "illa illa", "eega beda", "beda bidi anna", "maadbedi", "book maadbedi", "illa thappu",
         "ಬೇಡ ಬಿಡಿ", "ಇಲ್ಲ ಬೇಡ", "beda nilsi", "!beda bidu", "!illa kanri"],
  "hi": ["nahi", "nahin", "mat karo", "rehne do", "nahi chahiye", "cancel karo", "नहीं", "मत करो", "nahi bhai",
         "nahi nahi", "abhi nahi", "mat book karo", "galat hai", "ruko", "ruk jao", "nahi ji", "rehne do bhai",
         "नहीं चाहिए", "रहने दो", "na", "!chhodo", "!nahi yaar"],
  "te": ["vaddu", "ledu", "vaddu anna", "cancel cheyyi", "వద్దు", "లేదు", "vaddu vaddu", "ledu andi", "ippudu vaddu",
         "book cheyyakandi", "aagandi", "tappu", "vaddu andi", "వద్దు అండి", "లేదు వద్దు", "!akkarledu", "!vaddu le"],
  "en": ["no", "no thanks", "don't", "cancel", "stop", "not now", "wrong", "no no", "don't book", "cancel it",
         "no don't", "that's wrong", "wait no", "never mind", "no thank you", "don't do it", "!nope", "!nah leave it"],
 },
 "INFORM": {
  "kn": ["{FROM} {fm}", "{TO} {tm}", "{FROM} {fm} {TO} {tm}", "{DATE} {TIME}", "{TIME}", "{PAX}", "{MODE}", "{VEHICLE}",
         "{ITEMS}", "{ADDRESS}", "{DATE}", "{TO} {tm} {PAX}", "naavu {PAX} iddivi", "{PAX} iddivi", "!{TIME} {PAX}"],
  "hi": ["{FROM} {fm}", "{TO} {tm}", "{FROM} {fm} {TO} {tm}", "{DATE} {TIME}", "{TIME}", "{PAX}", "{MODE}", "{VEHICLE}",
         "{ITEMS}", "{ADDRESS}", "hum {PAX} hain", "{PAX} hain", "!{TO} {tm} {DATE}"],
  "te": ["{FROM} {fm}", "{TO} {tm}", "{FROM} {fm} {TO} {tm}", "{DATE} {TIME}", "{TIME}", "{PAX}", "{ITEMS}", "{ADDRESS}",
         "memu {PAX} unnamu", "{PAX} unnamu",
         "!{TO} {tm} {TIME}"],
  "en": ["from {FROM}", "to {TO}", "from {FROM} to {TO}", "{DATE} {TIME}", "{TIME}", "{PAX}", "{MODE}", "{VEHICLE}",
         "{ITEMS}", "{ADDRESS}", "we are {PAX}", "!going to {TO}"],
 },
 "SMALLTALK": {
  "kn": ["namaskara", "hello anna", "thank you", "dhanyavaadagalu", "chennagiddira", "yenu samachara", "ನಮಸ್ಕಾರ",
         "thanks anna", "super", "thumba upakaara aaythu", "hegiddira", "good morning", "olle kelsa", "bye",
         "ನಮಸ್ಕಾರ ಹೇಗಿದ್ದೀರಾ", "ಧನ್ಯವಾದಗಳು", "!thumba thanks", "!sakkat"],
  "hi": ["namaste", "hello", "shukriya", "dhanyavaad", "kaise ho", "thank you bhai", "नमस्ते", "bahut accha", "thanks yaar",
         "aap kaise ho", "good morning", "badhiya kaam", "bye bye", "शुक्रिया", "धन्यवाद", "!bahut badhiya", "!mast"],
  "te": ["namaskaram", "hello", "thanks andi", "dhanyavaadalu", "ela unnaru", "నమస్కారం", "chala bagundi", "bye andi",
         "good morning", "baagunnara", "ధన్యవాదాలు", "!chala thanks", "!super andi"],
  "en": ["hi", "hello", "thanks", "thank you so much", "good morning", "how are you", "great job", "bye", "good night",
         "hey there", "thanks a lot", "!nice", "!cheers"],
 },
 "UNKNOWN": {
  "kn": ["ivattu weather hegide", "cricket score yenu", "joke helu", "aa", "mmm",
         "nange gottilla", "ondu nimisha", "yenu", "aa aa", "cinema yaavudu chennagide", "news helu", "uh",
         "alarm off maadi", "ನನಗೆ ಗೊತ್ತಿಲ್ಲ", "!yaaru neenu", "!light off maadi"],
  "hi": ["aaj mausam kaisa hai", "cricket score kya hai", "ek joke sunao", "hmm", "accha",
         "pata nahi", "ek minute", "kya", "umm", "movie batao", "news sunao", "ye kya hai", "पता नहीं",
         "!tum kaun ho", "!light band karo"],
  "te": ["ee roju weather ela undi", "cricket score entha", "joke cheppu", "hmm",
         "naaku teliyadu", "oka nimisham", "emi", "movie cheppu", "news cheppu", "నాకు తెలియదు",
         "!nuvvu evaru", "!light off cheyyi"],
  "en": ["what's the weather", "tell me a joke", "who won the match", "uh", "hmm",
         "what time is it", "one second", "what", "umm", "i don't know",
         "!what is the capital of india", "!who are you"],
 },
}

T.update({
 "SHOP_ONLINE": {
  "kn": ["{APPS} alli {ITEMSP} order maadi", "{ITEMSP} {APPS} alli buy maadi", "{APPS} nalli ondu {ITEM1P} hudukku",
         "nanage ondu {ITEM1P} beku {APPS} inda", "{ITEMSP} cart ge haaku {APPS} alli", "ondu {ITEM1P} online order maadi",
         "{APPS} open maadi {ITEM1P} hudukku", "ನನಗೆ {APPS} ಅಲ್ಲಿ {ITEM1P} ಬೇಕು", "!{APPS} alli {ITEM1P} kharidi maadi",
         "!online alli {ITEMSP} tagoli"],
  "hi": ["{APPS} se {ITEMSP} order karo", "{APPS} pe {ITEM1P} dhundo", "mujhe {APPS} se ek {ITEM1P} chahiye",
         "{ITEMSP} cart me daalo {APPS} pe", "ek {ITEM1P} online order kar do", "{APPS} पर {ITEM1P} ऑर्डर करो",
         "{APPS} kholo aur {ITEM1P} search karo", "!{APPS} se {ITEM1P} khareed do", "!online {ITEMSP} mangwa do"],
  "te": ["{APPS} lo {ITEMSP} order cheyyi", "{APPS} lo {ITEM1P} vethuku", "naaku {APPS} lo oka {ITEM1P} kavali",
         "{ITEMSP} cart lo pettu {APPS} lo", "oka {ITEM1P} online lo order cheyyi", "{APPS} లో {ITEM1P} ఆర్డర్ చేయి",
         "!{APPS} lo {ITEM1P} konu", "!online lo {ITEMSP} teppinchu"],
  "en": ["order {ITEMSP} on {APPS}", "search {APPS} for {ITEM1P}", "buy a {ITEM1P} from {APPS}",
         "add {ITEMSP} to my {APPS} cart", "order a {ITEM1P} online", "!find me a {ITEM1P} on {APPS}",
         "!i want to buy {ITEMSP} online"],
 },
 "BOOK_MOVIE": {
  "kn": ["{DATE} {TIME} {MOVIE} movie ge {PAX} ticket book maadi", "{MOVIE} cinema ge ticket beku {DATE}",
         "{PAX} {MOVIE} ticket book maadi {TIME} show", "{MOVIE} movie ticket bookmyshow alli maadi",
         "{DATE} {MOVIE} show ge {PAX} seat book maadi", "ನನಗೆ {MOVIE} ಸಿನಿಮಾ ಟಿಕೆಟ್ ಬೇಕು",
         "!{DATE} {MOVIE} nodoke {PAX} ticket book maadi", "!{MOVIE} film ge {PAX} ticket"],
  "hi": ["{DATE} {TIME} {MOVIE} ke {PAX} ticket book karo", "{MOVIE} movie ki ticket chahiye {DATE}",
         "{PAX} ke liye {MOVIE} ka show book karo {TIME}", "bookmyshow pe {MOVIE} ki ticket nikalo",
         "{MOVIE} फिल्म की टिकट बुक करो", "!{DATE} {MOVIE} dekhni hai {PAX} ticket nikalo", "!{MOVIE} ke {PAX} seat"],
  "te": ["{DATE} {TIME} {MOVIE} cinema ki {PAX} tickets book cheyyi", "{MOVIE} movie ticket kavali {DATE}",
         "{PAX} ki {MOVIE} show book cheyyandi {TIME}", "bookmyshow lo {MOVIE} tickets book cheyyi",
         "{MOVIE} సినిమా టికెట్ బుక్ చేయి", "!{DATE} {MOVIE} chudali {PAX} tickets", "!{MOVIE} ki {PAX} seats"],
  "en": ["book {PAX} tickets for {MOVIE} {DATE} {TIME}", "get me tickets for {MOVIE} {DATE}",
         "{MOVIE} movie tickets for {PAX} {TIME}", "book {MOVIE} on bookmyshow", "!i want to watch {MOVIE} {DATE} book seats"],
 },
 "SEND_MESSAGE": {
  "kn": ["{CONTACT} ge {MESSAGE} anta message kalsu", "{CONTACT} ge whatsapp maadi {MESSAGE} anta",
         "{CONTACT} ge message haaku {MESSAGE}", "{CONTACT} ge {MESSAGE} anta text maadi",
         "whatsapp alli {CONTACT} ge {MESSAGE} anta kalsu", "!{CONTACT} ge {MESSAGE} anta helu whatsapp alli"],
  "hi": ["{CONTACT} ko message bhejo ki {MESSAGE}", "{CONTACT} ko whatsapp karo {MESSAGE}", "{CONTACT} ko bolo {MESSAGE}",
         "{CONTACT} ko text karo ki {MESSAGE}", "whatsapp pe {CONTACT} ko bhejo {MESSAGE}",
         "!whatsapp pe {CONTACT} ko likho {MESSAGE}"],
  "te": ["{CONTACT} ki {MESSAGE} ani message pampu", "{CONTACT} ki whatsapp lo {MESSAGE} ani pampinchu",
         "{CONTACT} ki {MESSAGE} ani text cheyyi", "whatsapp lo {CONTACT} ki {MESSAGE} ani pampu",
         "!{CONTACT} ki {MESSAGE} ani cheppu whatsapp lo"],
  "en": ["send a message to {CONTACT} saying {MESSAGE}", "whatsapp {CONTACT} {MESSAGE}", "text {CONTACT} that {MESSAGE}",
         "message {CONTACT} {MESSAGE}", "!tell {CONTACT} on whatsapp {MESSAGE}"],
 },
 "PLAY_MEDIA": {
  "kn": ["youtube alli {QUERY} play maadi", "{QUERY} haaku", "{QUERY} play maadu", "{APPM} nalli {QUERY} haaku",
         "ondu song play maadi", "{QUERY} haaki please", "ಯೂಟ್ಯೂಬ್ ಅಲ್ಲಿ {QUERY} ಹಾಕು", "!{QUERY} kelbeku haaku"],
  "hi": ["youtube pe {QUERY} chalao", "{QUERY} bajao", "{QUERY} play karo", "{APPM} pe {QUERY} lagao", "gaana bajao",
         "koi {QUERY} chala do", "यूट्यूब पर {QUERY} चलाओ", "!{QUERY} sunao"],
  "te": ["youtube lo {QUERY} play cheyyi", "{QUERY} pettu", "{QUERY} play cheyyi", "{APPM} lo {QUERY} pettu",
         "oka song play cheyyi", "యూట్యూబ్ లో {QUERY} పెట్టు", "!{QUERY} vinipinchu"],
  "en": ["play {QUERY} on youtube", "play {QUERY}", "put on some {QUERY}", "play {QUERY} on {APPM}", "play some music",
         "!i want to listen to {QUERY}"],
 },
 "DEVICE_CONTROL": {
  "kn": ["{SETTING} jasti maadi", "{SETTING} kammi maadi", "{SETTING} on maadi", "{SETTING} off maadi",
         "{APPD} open maadi", "{APPD} tegi", "{SETTING} full maadi", "{SETTING} mute maadi",
         "!{SETTING} swalpa kammi maadu", "!{APPD} start maadi"],
  "hi": ["{SETTING} badhao", "{SETTING} kam karo", "{SETTING} chalu karo", "{SETTING} band karo", "{APPD} kholo",
         "{APPD} open karo", "{SETTING} full kar do", "{SETTING} mute karo", "!{SETTING} thoda kam kar do", "!{APPD} chalao"],
  "te": ["{SETTING} penchu", "{SETTING} tagginchu", "{SETTING} on cheyyi", "{SETTING} off cheyyi", "{APPD} open cheyyi",
         "{SETTING} full cheyyi", "{SETTING} mute cheyyi", "!{APPD} teruvu", "!{SETTING} konchem tagginchu"],
  "en": ["turn up the {SETTING}", "turn down the {SETTING}", "turn on {SETTING}", "turn off {SETTING}", "open {APPD}",
         "launch {APPD}", "mute the {SETTING}", "!can you lower the {SETTING}", "!start {APPD}"],
 },
})

KIND = {"kn": ["order", "ticket", "auto", "ride", "booking"], "hi": ["order", "ticket", "auto", "ride", "booking"],
        "te": ["order", "ticket", "auto", "ride", "booking"], "en": ["order", "ticket", "ride", "cab", "booking"]}

# ------------------------------------------------------------------ ASR-style noise

SPELLING = {"maadi": ["madi", "maadu", "maadri", "madu"], "beku": ["bek", "bekku"], "naale": ["nale", "naley"],
            "karo": ["kro", "kar"], "chahiye": ["chaiye", "chahie"], "cheyyi": ["cheyi", "chey", "cheyandi"],
            "ticket": ["tiket", "tickit", "ticket"], "book": ["buk", "book"], "order": ["ordar", "oder"],
            "kavali": ["kaavali", "kavaali"], "biryani": ["biriyani", "briyani"], "houdu": ["haudu", "hodu"],
            "theek": ["thik", "teek"], "metro": ["metroo", "mettro"], "auto": ["aato", "autto"]}
FILLERS = {"kn": ["anna", "sir", "please", "aa", "matte", "swalpa", "boss"], "hi": ["bhaiya", "bhai", "please", "yaar",
           "ji", "arre"], "te": ["anna", "andi", "please", "ra", "babu"], "en": ["please", "uh", "um", "hey", "so"]}


def noisy_word(w, rng):
    lw = w.lower()
    if lw in SPELLING and rng.random() < 0.3:
        return rng.choice(SPELLING[lw])
    if rng.random() < 0.03 and len(w) > 4 and w.isascii():        # random character slip
        i = rng.randrange(1, len(w) - 1)
        return w[:i] + w[i + 1:] if rng.random() < 0.5 else w[:i] + w[i] + w[i:]
    return w


# ------------------------------------------------------------------ generator

def _pick(rng, lst, held, test):
    pool = [x for x in lst if (x in held) == test] or lst
    return rng.choice(pool)


def place(rng, lang, test):
    r = rng.random()
    if r < 0.25:
        return synth_place(rng)
    if r < 0.4 and lang in NATIVE_PLACES:
        return _pick(rng, NATIVE_PLACES[lang], HELDOUT_PLACES, test)
    city = {"kn": "blr", "hi": "del", "te": "hyd"}.get(lang, rng.choice(list(PLACES)))
    if rng.random() < 0.25:
        city = rng.choice(list(PLACES))
    p = _pick(rng, PLACES[city], HELDOUT_PLACES, test)
    return p.lower() if rng.random() < 0.3 else p


def items_segments(rng, lang, test, n_max=3):
    segs = []
    for k in range(rng.randint(1, n_max)):
        if k:
            segs.append(({"kn": rng.choice(["mattu", "and", "jothe"]), "hi": rng.choice(["aur", "and"]),
                          "te": rng.choice(["inka", "mariyu", "and"]), "en": "and"}[lang], None))
        if rng.random() < 0.8:
            q = str(rng.randint(1, 6)) if rng.random() < 0.5 else rng.choice(QTY[lang])
            segs.append((q, "QTY"))
            if rng.random() < 0.15:
                segs.append((rng.choice(UNITS), None))
        pool = ITEMS["all"] + ITEMS.get(lang, [])
        segs.append((_pick(rng, pool, HELDOUT_ITEMS, test), "ITEM"))
    return segs


def fill(template, lang, rng, test):
    """Expand a template into [(text, slot_or_None), ...]."""
    segs = []
    for part in re.split(r"(\{[A-Z0-9a-z]+\})", template):
        if not part:
            continue
        m = re.fullmatch(r"\{(\w+)\}", part)
        if not m:
            segs += [(w, None) for w in part.split()]
            continue
        key = m.group(1)
        if key == "FROM":
            segs.append((place(rng, lang, test), "FROM"))
        elif key == "TO":
            segs.append((place(rng, lang, test), "TO"))
        elif key in ("fm", "tm"):
            mark = rng.choice((FROM_MARK if key == "fm" else TO_MARK)[lang])
            if lang == "en":
                continue  # english templates carry their own prepositions
            if rng.random() < 0.3 and segs and segs[-1][1] in ("FROM", "TO") and mark.isascii() == segs[-1][0].isascii():
                segs[-1] = (segs[-1][0] + mark, segs[-1][1])      # glued suffix: "Whitefieldge"
            else:
                segs.append((mark, None))
        elif key == "ITEMS":
            segs += items_segments(rng, lang, test)
        elif key == "ITEM1":
            segs.append((_pick(rng, ITEMS["all"], HELDOUT_ITEMS, test), "ITEM"))
        elif key in ("ITEM1P", "ITEMSP"):          # products for online shopping (tagged ITEM like food)
            pool = PRODUCTS["all"] + PRODUCTS.get(lang, [])
            if key == "ITEMSP" and rng.random() < 0.5:
                segs.append((str(rng.randint(1, 3)) if rng.random() < 0.5 else rng.choice(QTY[lang]), "QTY"))
            segs.append((_pick(rng, pool, HELDOUT_PRODUCTS, test), "ITEM"))
        elif key in ("APPF", "APPR", "APPS", "APPM", "APPD"):
            kind = {"APPF": "food", "APPR": "ride", "APPS": "shop", "APPM": "media", "APPD": "desk"}[key]
            segs.append((_pick(rng, APPS[kind], HELDOUT_APPS, test), "APP"))
        elif key == "MOVIE":
            segs.append((_pick(rng, MOVIES, HELDOUT_MOVIES, test), "MOVIE"))
        elif key == "CONTACT":
            segs.append((_pick(rng, CONTACTS[lang], HELDOUT_CONTACTS, test), "CONTACT"))
        elif key == "MESSAGE":
            segs.append((rng.choice(MESSAGES[lang]), "MESSAGE"))
        elif key == "QUERY":
            segs.append((_pick(rng, QUERIES["all"] + QUERIES.get(lang, []), HELDOUT_QUERIES, test), "QUERY"))
        elif key == "SETTING":
            segs.append((rng.choice(SETTINGS_[lang]), "SETTING"))
        elif key == "KIND":
            segs.append((rng.choice(KIND[lang]), None))
        elif key == "REF":
            segs.append((f"{rng.choice(['TKT', 'ORD', 'RIDE'])}-{''.join(rng.choices('ABCDEFGHJKLMNPQRSTUVWXYZ23456789', k=6))}", "REF"))
        elif key == "ADDRESS":
            segs.append((rng.choice(ADDRESS_FULL) if rng.random() < 0.3 else rng.choice(ADDRESS[lang]), "ADDRESS"))
        elif key in ("DATE", "TIME", "PAX", "MODE", "VEHICLE", "REMIND"):
            table = {"DATE": DATE, "TIME": TIME, "PAX": PAX, "MODE": MODE, "VEHICLE": VEHICLE, "REMIND": REMIND}[key]
            if key in ("DATE", "TIME", "PAX") and rng.random() < 0.3 and "{" + key + "}" in template and \
                    not template.strip().startswith("{" + key):
                continue  # optional slots are sometimes left out, as people do
            segs.append((rng.choice(table[lang]), key))
    return segs


# Speech models write native script, which the app converts back to Roman letters (lexicon.romanize).
# Training on that round trip teaches the model its spellings ("kyab"->"cab" is fixed, but "nale", "beligge" remain).
try:
    import sys as _sys
    from pathlib import Path as _P
    _sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "backend" / "app"))   # local repo layout
    from lexicon import romanize as _romanize
    from indic_transliteration import sanscript as _sc
    _SCRIPTS = {"kn": _sc.KANNADA, "te": _sc.TELUGU, "hi": _sc.DEVANAGARI}
except Exception as _e:          # optional: data is still valid without it
    print("round-trip augmentation off:", _e)
    _romanize = None


def asr_roundtrip(word, lang):
    if _romanize is None or lang not in _SCRIPTS or not word.isascii() or not re.search("[a-z]", word.lower()) \
            or any(c.isdigit() for c in word) or "-" in word:
        return word
    x = word.lower().replace("ee", "I").replace("oo", "U").replace("aa", "A")
    return _romanize(_sc.transliterate(x, _sc.ITRANS, _SCRIPTS[lang])) or word


def to_example(segs, intent, lang, rng, noise=True):
    words, tags = [], []
    if noise and rng.random() < 0.25:
        f = rng.choice(FILLERS[lang])
        words.append(f); tags.append("O")
    for text, slot in segs:
        for j, w in enumerate(text.split()):
            words.append(noisy_word(w, rng) if noise else w)
            tags.append("O" if slot is None else f"{'B' if j == 0 else 'I'}-{slot}")
    if noise and rng.random() < 0.15:
        words.append(rng.choice(FILLERS[lang])); tags.append("O")
    if noise and rng.random() < 0.08 and len(words) > 3:     # ASR dropped a non-slot word
        droppable = set(FILLERS[lang]) | {"ka", "ki", "ke", "hai", "ondu", "ek", "a", "the", "ji", "andi", "jothe"}
        idx = [i for i, t in enumerate(tags) if t == "O" and words[i].lower() in droppable]
        if idx:
            k = rng.choice(idx); del words[k]; del tags[k]
    if noise and rng.random() < 0.4:
        words = [w.lower() if w.isascii() else w for w in words]
    if noise and lang in ("kn", "te", "hi") and rng.random() < 0.3:
        words = [asr_roundtrip(w, lang) for w in words]
    if _romanize is not None:          # the app romanizes every native-script word before the model sees it
        words = [w if w.isascii() else (_romanize(w) or w) for w in words]
    return {"words": words, "tags": tags, "intent": intent, "lang": lang}


def generate(n_per_intent=4000, seed=13, test_frac=0.12):
    rng = random.Random(seed)
    rows = []
    langs = ["kn", "hi", "te", "en"]
    weights = [0.4, 0.25, 0.2, 0.15]
    for intent, by_lang in T.items():
        for split, n in (("train", n_per_intent), ("test", int(n_per_intent * test_frac))):
            test = split == "test"
            for _ in range(n):
                lang = rng.choices(langs, weights)[0]
                templates = by_lang[lang]
                pool = [t for t in templates if t.startswith("!") == test] or templates
                tpl = rng.choice(pool).lstrip("!")
                ex = to_example(fill(tpl, lang, rng, test), intent, lang, rng)
                if ex["words"]:
                    ex["split"] = split
                    rows.append(ex)
    rng.shuffle(rows)
    # carve a validation set (same distribution as train) for early stopping and temperature scaling
    train = [r for r in rows if r["split"] == "train"]
    for r in train[: int(len(train) * 0.08)]:
        r["split"] = "val"
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--n-per-intent", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=13)
    a = ap.parse_args()
    rows = generate(a.n_per_intent, a.seed)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        part = [r for r in rows if r["split"] == split]
        with open(out / f"{split}.jsonl", "w", encoding="utf-8") as fh:
            for r in part:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{split}: {len(part)} utterances")
    (out / "labels.json").write_text(json.dumps({"intents": INTENTS, "tags": TAGS}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
