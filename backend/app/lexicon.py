"""Value normalisation for tagged slot text: places, numbers, dates, times, vehicles.

The model decides *which words* are the destination or the time; this module turns those words
into clean values ("Whitefieldge" -> "Whitefield", "naale belige 9 ge" -> tomorrow 09:00).
"""
import difflib
import re
import unicodedata
from datetime import datetime, timedelta

# ------------------------------------------------------------------ places

PLACES = [
    "Majestic", "Kempegowda Bus Station", "Whitefield", "Electronic City", "Koramangala", "Indiranagar", "Jayanagar",
    "Silk Board", "Hebbal", "Yeshwanthpur", "Marathahalli", "MG Road", "KR Puram", "Banashankari", "BTM Layout",
    "HSR Layout", "Malleshwaram", "Rajajinagar", "Vijayanagar", "Basavanagudi", "Kengeri", "Yelahanka", "Airport",
    "Cubbon Park", "Shivajinagar", "Bellandur", "Sarjapur", "Peenya", "Nagasandra", "JP Nagar", "Hosur Road",
    "Bannerghatta Road", "Domlur", "Ulsoor", "Frazer Town", "Mysore Road", "Hennur", "RR Nagar", "Vidhana Soudha",
    "Lalbagh", "Ameerpet", "Gachibowli", "Hitech City", "Secunderabad", "Kukatpally", "Miyapur", "LB Nagar",
    "Dilsukhnagar", "Charminar", "Banjara Hills", "Jubilee Hills", "Uppal", "Mehdipatnam", "Begumpet", "Madhapur",
    "Kondapur", "Koti", "Abids", "Nampally", "Tarnaka", "Hyderabad", "Connaught Place", "Rajiv Chowk", "Noida",
    "Noida Sector 18", "Gurgaon", "Cyber City", "Karol Bagh", "Chandni Chowk", "Saket", "Dwarka", "Lajpat Nagar",
    "Hauz Khas", "Kashmere Gate", "New Delhi Station", "Andheri", "Dadar", "Bandra", "Churchgate", "Thane",
    "Borivali", "Powai", "Kurla", "Ghatkopar", "Kachiguda", "Lingampally", "Shamshabad", "Kompally", "Attapur",
    "Hayathnagar", "Chennai Central", "Egmore", "T Nagar", "Adyar", "Guindy", "Velachery", "Tambaram", "Anna Nagar",
    "Hinjewadi", "Kothrud", "Pune Station", "Howrah", "Salt Lake", "Park Street", "Mysore", "Tumkur",
]
NATIVE_PLACES = {
    "ಮೆಜೆಸ್ಟಿಕ್": "Majestic", "ವೈಟ್‌ಫೀಲ್ಡ್": "Whitefield", "ವೈಟ್ಫೀಲ್ಡ್": "Whitefield", "ಜಯನಗರ": "Jayanagar",
    "ಕೋರಮಂಗಲ": "Koramangala", "ಹೆಬ್ಬಾಳ": "Hebbal", "ಮಲ್ಲೇಶ್ವರಂ": "Malleshwaram", "ಬನಶಂಕರಿ": "Banashankari",
    "ಯಲಹಂಕ": "Yelahanka", "ಇಂದಿರಾನಗರ": "Indiranagar", "ರಾಜಾಜಿನಗರ": "Rajajinagar", "ಕೆಂಗೇರಿ": "Kengeri",
    "ಬಸವನಗುಡಿ": "Basavanagudi", "कनॉट प्लेस": "Connaught Place", "नोएडा": "Noida", "द्वारका": "Dwarka",
    "अंधेरी": "Andheri", "दादर": "Dadar", "करोल बाग": "Karol Bagh", "चांदनी चौक": "Chandni Chowk", "साकेत": "Saket",
    "गुड़गांव": "Gurgaon", "అమీర్‌పేట్": "Ameerpet", "అమీర్పేట్": "Ameerpet", "గచ్చిబౌలి": "Gachibowli",
    "సికింద్రాబాద్": "Secunderabad", "కూకట్‌పల్లి": "Kukatpally", "మియాపూర్": "Miyapur", "చార్మినార్": "Charminar",
    "ఉప్పల్": "Uppal", "కోఠి": "Koti",
}
_CANON = {p.lower(): p for p in PLACES}
_CANON.update({k: v for k, v in NATIVE_PLACES.items()})
_CANON.update({"bangalore airport": "Airport", "kia": "Airport", "mg road": "MG Road", "kr puram": "KR Puram",
               "electronic city": "Electronic City", "e city": "Electronic City", "white field": "Whitefield",
               "silkboard": "Silk Board", "majestic bus stand": "Majestic", "gurugram": "Gurgaon",
               "hitec city": "Hitech City", "hi tech city": "Hitech City", "high tech city": "Hitech City",
               "cyberabad": "Hitech City", "secunderabad station": "Secunderabad", "rgia": "Shamshabad"})
# How Kannada/Telugu speech is written by the speech models for very common places ("MG Road ge" -> "Enjiroge").
_CANON.update({"enjiro": "MG Road", "enji ro": "MG Road", "emjiro": "MG Road", "enjirod": "MG Road", "emji rod": "MG Road",
               "mg rod": "MG Road", "em ji road": "MG Road", "enjirodu": "MG Road",
               "vail fil": "Whitefield", "vait fil": "Whitefield", "vaitfil": "Whitefield", "white fil": "Whitefield",
               "wait field": "Whitefield", "vait fild": "Whitefield", "vaitfild": "Whitefield",
               "er pot": "Airport", "erpot": "Airport", "er port": "Airport", "eyar port": "Airport", "eyarport": "Airport"})
# How our speech models have actually misheard place names in testing (Telugu model: "Shamshabad" -> "Hinsabad").
_CANON.update({"hinsabad": "Shamshabad", "himsabad": "Shamshabad", "hamsabad": "Shamshabad",
               "simsabad": "Shamshabad", "shamsabad airport": "Shamshabad", "shamshabad airport": "Shamshabad"})

def _phon(text: str) -> str:
    """Rough phonetic key for romanised Indian place names (spelling-insensitive)."""
    t = re.sub(r"[^a-z]", "", text.lower())
    for a, b in (("wh", "v"), ("igh", "i"), ("ai", "i"), ("ie", "i"), ("ph", "f"), ("ck", "k"), ("q", "k"), ("x", "ks"), ("z", "j"), ("w", "v"), ("oo", "u"), ("ee", "i"),
                 ("ou", "u"), ("y", "i"), ("th", "t"), ("dh", "d"), ("kh", "k"), ("gh", "g"), ("bh", "b"), ("sh", "s")):
        t = t.replace(a, b)
    t = re.sub(r"c(?!h)", "k", t)                    # cookat -> kookat, but keep "ch" (Charminar)
    t = re.sub(r"(.)\1+", r"\1", t)                  # collapse doubles: kukatpalli -> kukatpali
    t = re.sub(r"(?<=.)[aeiou]+$", "", t)           # drop final vowels: Koramangala ~ Koramangal
    return t


_PHON = {}
_KNOWN = set(_CANON.values())
for _k, _v in list(_CANON.items()):
    if _k.isascii():
        _PHON.setdefault(_phon(_k), _v)

# Case markers that ASR glues onto place names: "Whitefieldge", "Majesticinda", "Ameerpetki".
SAFE_SUFFIXES = ["nindha", "ninda", "inda", "nunchi", "nundi", "varaku", "kke", "ige"]   # rarely end real names
RISKY_SUFFIXES = ["ge", "ki", "ku", "se", "ko", "tak"]                                     # strip only if it then matches
NATIVE_SUFFIXES = ["ನಿಂದ", "ಇಂದ", "ಿಂದ", "ಕ್ಕೆ", "ಗೆ", "నుంచి", "నుండి", "కి", "కు", "से", "तक", "को"]
MARKER_WORDS = {"inda", "ninda", "nindha", "ge", "ige", "kke", "se", "tak", "ko", "ki", "ku", "nunchi", "nundi",
                "varaku", "from", "to", "ಇಂದ", "ನಿಂದ", "ಗೆ", "ಕ್ಕೆ", "से", "तक", "నుంచి", "కి"}


def _strip_suffix(word: str) -> str:
    lw = word.lower()
    if lw in _CANON:
        return word
    for suf in NATIVE_SUFFIXES:
        if word.endswith(suf) and len(word) > len(suf) + 1:
            return word[: -len(suf)]
    for suf in SAFE_SUFFIXES:
        if lw.endswith(suf) and len(lw) > len(suf) + 2:
            return word[: -len(suf)]
    for suf in RISKY_SUFFIXES:
        if lw.endswith(suf) and lw[: -len(suf)] in {k.split()[-1] for k in _CANON}:
            return word[: -len(suf)]
    return word


# Speech recognition glues the case marker and the next word onto a name: "Majestic ge ondu" -> "Mejestigeyulu",
# "Marathahalli ge ondu" -> "Marataliyondu". Tried longest first, at most twice, only to find a place we know.
GLUED_TAILS = sorted(["geyondu", "geyulu", "geondu", "yondu", "ondu", "yulu", "yinda", "inda", "ninda", "nindha",
                      "kendu", "kke", "ige", "ge", "ki", "ku", "se", "tak", "nunchi", "nundi", "ko"], key=len, reverse=True)
_VOWELS = str.maketrans("aeiou", "aaaaa")


def _sound_match(key: str) -> str | None:
    """A known place that sounds like `key`, tolerant to vowel changes ("mejesti" ~ Majestic), with a clear margin
    over the next place so near-ties (Hinsabad: Hyderabad vs Shamshabad) are not guessed."""
    pk = _phon(key).translate(_VOWELS)
    if len(pk) < 5:
        return None
    scored = []
    for k, v in _PHON.items():
        kk = k.translate(_VOWELS)
        if kk[:1] != pk[:1] and not (pk[:1] == "a" and kk[:1] in "h"):   # first sound must agree (h is often dropped)
            continue
        r = difflib.SequenceMatcher(None, pk, kk).ratio()
        if len(pk) >= 6 and kk.startswith(pk[:-1]) and len(pk) >= 0.7 * len(kk):
            r = max(r, 0.9)                                   # a clipped ending: "Mejesti(c)"
        scored.append((r, v))
    if not scored:
        return None
    scored.sort(reverse=True)
    best = scored[0]
    runner = next((x for x in scored[1:] if x[1] != best[1]), (0, None))
    return best[1] if best[0] >= 0.86 and best[0] - runner[0] >= 0.08 else None


def _phon_best(key: str) -> str | None:
    """Close by sound, and clearly closer to one place than to any other (so "Hinsabad" doesn't become Hyderabad)."""
    pk = _phon(key)
    if pk in _PHON:
        return _PHON[pk]
    scored = sorted(((difflib.SequenceMatcher(None, pk, k).ratio(), k) for k in _PHON), reverse=True)[:2]
    if len(pk) >= 5 and scored and scored[0][0] >= 0.80 and (
            len(scored) < 2 or scored[0][0] - scored[1][0] >= 0.1 or _PHON[scored[0][1]] == _PHON[scored[1][1]]):
        return _PHON[scored[0][1]]
    return None


def _known_from_glued(raw: str) -> str | None:
    word = raw.lower().replace(" ", "")
    for _ in range(2):
        for tail in GLUED_TAILS:
            if word.endswith(tail) and len(word) - len(tail) >= 4:
                stem = word[: -len(tail)]
                hit = _CANON.get(stem) or _phon_best(stem) or _sound_match(stem)
                if hit:
                    return hit
                word = stem
                break
        else:
            break
    return _sound_match(raw.lower().replace(" ", ""))


def is_sound_guess(raw: str) -> bool:
    """True when `raw` became a known place only by sounding like it, not by spelling or a listed mishearing."""
    r = romanize(raw) if _has_native(raw) else raw
    got = place(r)
    if got not in _KNOWN:
        return False
    key = r.lower().strip().replace(" ", "")
    stems = [key] + [key[: -len(t)] for t in GLUED_TAILS if key.endswith(t) and len(key) - len(t) >= 4]
    target = _phon(got)
    return not any(st in _CANON or _phon(st) == target or st == got.lower().replace(" ", "") for st in stems)


def known_place(text: str) -> str | None:
    """The canonical name if `text` matches a place we know (exactly, by spelling or by sound), else None."""
    p = place(text)
    return p if p in _KNOWN else None


def place(text: str) -> str | None:
    words = [w for w in text.split() if w.lower() not in MARKER_WORDS]
    if not words:
        return None
    words[-1] = _strip_suffix(words[-1])
    raw = " ".join(words).strip(" -")
    key = raw.lower()
    if key in _CANON:
        return _CANON[key]
    match = difflib.get_close_matches(key, list(_CANON), n=1, cutoff=0.84)
    if match:
        return _CANON[match[0]]
    # sound-alike spellings from speech recognition: "Cookat Pali" -> Kukatpally, "Charminaar" -> Charminar
    pk = _phon(key)
    if pk in _PHON:
        return _PHON[pk]
    hit = _phon_best(key)
    if hit:
        return hit
    if raw.isascii():
        glued = _known_from_glued(raw)
        if glued:
            return glued
    return " ".join(w[:1].upper() + w[1:] if w.isascii() else w for w in raw.split())


# ------------------------------------------------------------------ numbers

NUM = {}
for words, start in [
    ("ondu eradu mooru naalku aidu aaru elu entu ombattu hattu hannondu hanneradu", 1),
    ("ek do teen char paanch chhe saat aath nau das gyarah barah", 1),
    ("okati rendu moodu naalugu aidu aaru edu enimidi tommidi padi padakondu pannendu", 1),
    ("one two three four five six seven eight nine ten eleven twelve", 1),
    ("ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಹತ್ತು ಹನ್ನೊಂದು ಹನ್ನೆರಡು", 1),
    ("एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह", 1),
    ("ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు", 1),
]:
    for i, w in enumerate(words.split()):
        NUM[w] = start + i
NUM.update({"char": 4, "chaar": 4, "naaku": 4, "ombathu": 9, "paach": 5, "panch": 5, "do": 2, "pachh": 5,
            "पाँच": 5, "चार": 4})
NUM.update({"oka": 1, "okka": 1, "iradu": 2, "erdu": 2, "yeradu": 2, "yerdu": 2, "mudu": 3, "muru": 3, "mooddu": 3,
            "nalku": 4, "nalugu": 4, "aidhu": 5, "ayidu": 5})


def _loose(w: str) -> str:
    """Spelling-tolerant key for number words: "mooru"/"muru", "moodu"/"mudu", "naalku"/"nalku"."""
    w = w.replace("oo", "u").replace("ee", "i").replace("aa", "a")
    return re.sub(r"(.)\1", r"\1", w)


NUM_LOOSE = {_loose(k): v for k, v in NUM.items() if k.isascii()}
PEOPLE = {"obba": 1, "obbaru": 1, "okaru": 1, "ibbaru": 2, "iddaru": 2, "mugguru": 3, "naluguru": 4, "ಇಬ್ಬರು": 2,
          "ಒಬ್ಬರು": 1, "ఇద్దరు": 2, "ముగ్గురు": 3, "నలుగురు": 4}


# Food and grocery names, written however the speech model spells them ("filtar coffee", "kesaribat", "haliyu").
DISHES = ["dosa", "masala dosa", "plain dosa", "onion dosa", "ghee roast", "mysore masala dosa", "pesarattu",
          "uttapam", "puri", "poori", "chole bhature", "pav bhaji", "vada pav", "dhokla", "thali", "meals", "curd rice",
          "lemon rice", "tamarind rice", "pulihora", "sambar rice", "mirchi bajji", "punugulu", "bonda", "haleem",
          "shawarma", "momos", "sandwich", "pasta", "chicken 65", "tandoori chicken", "butter chicken", "kebab",
          "chicken curry", "fish curry", "egg curry", "egg fried rice", "jalebi", "gulab jamun", "rasmalai", "kulfi",
          "milkshake", "juice", "cold coffee", "badam milk", "mysore pak", "dal makhani", "rajma chawal", "kadai paneer", "set dosa", "rava idli", "idli", "vada", "biryani", "chicken biryani", "veg biryani",
          "mutton biryani", "filter coffee", "coffee", "tea", "chai", "pizza", "burger", "bread", "curd", "paneer butter masala",
          "samosa", "paratha", "aloo paratha", "rice", "water bottle", "fried rice", "noodles", "pongal", "upma",
          "kesari bath", "bisi bele bath", "parotta", "gobi manchurian", "lassi", "butter naan", "dal", "chapati",
          "ice cream", "banana", "onion", "tomato", "ragi mudde", "khara bath", "atta", "sugar", "eggs", "milk"]
GROCERY_WORDS = {"haalu": "milk", "halu": "milk", "paalu": "milk", "palu": "milk", "doodh": "milk", "dudh": "milk",
                 "mosaru": "curd", "perugu": "curd", "dahi": "curd", "motte": "eggs", "guddu": "eggs", "anda": "eggs",
                 "ande": "eggs", "aata": "atta", "sakkare": "sugar", "chini": "sugar", "cheeni": "sugar",
                 "chay": "chai", "chaay": "chai", "chaai": "chai", "kaapi": "coffee", "kapi": "coffee",
                 # milk & dairy
                 "paala": "milk", "pala": "milk", "paal": "milk", "haala": "milk", "doodh packet": "milk",
                 "milk packet": "milk", "venna": "butter", "benne": "butter", "makhan": "butter", "neyyi": "ghee",
                 "tuppa": "ghee", "ghee": "ghee", "paneer": "paneer", "majjiga": "buttermilk", "majjige": "buttermilk",
                 "chaas": "buttermilk", "gudlu": "eggs", "guddulu": "eggs", "mottegalu": "eggs",
                 # staples
                 "biyyam": "rice", "akki": "rice", "chawal": "rice", "uppu": "salt", "namak": "salt", "nune": "oil",
                 "enne": "oil", "tel": "oil", "pappu": "dal", "bele": "dal", "daal": "dal", "chakkera": "sugar",
                 "godhuma pindi": "atta", "godhi hittu": "atta", "rava": "rava", "ravva": "rava", "sooji": "rava",
                 "maida": "maida", "besan": "besan", "senaga pindi": "besan", "kadale hittu": "besan",
                 "atukulu": "poha", "avalakki": "poha", "poha": "poha", "ragi": "ragi", "jonna": "jowar",
                 # vegetables & fruit
                 "ullipaya": "onion", "ullipayalu": "onion", "eerulli": "onion", "pyaz": "onion", "pyaaz": "onion",
                 "tamatar": "tomato", "tamata": "tomato", "tomatolu": "tomato", "aloo": "potato", "alu": "potato",
                 "bangaladumpa": "potato", "aalugadde": "potato", "kooragayalu": "vegetables", "kuragayalu": "vegetables",
                 "tarkari": "vegetables", "sabzi": "vegetables", "sabji": "vegetables", "pandlu": "fruits",
                 "hannu": "fruits", "phal": "fruits", "aratipandu": "banana", "arati": "banana", "balehannu": "banana",
                 "kela": "banana", "kele": "banana", "nimmakaya": "lemon", "nimbe": "lemon", "nimbu": "lemon",
                 "allam": "ginger", "shunti": "ginger", "adrak": "ginger", "vellulli": "garlic", "bellulli": "garlic",
                 "lahsun": "garlic", "pachimirchi": "green chilli", "menasinakai": "green chilli", "mirchi": "green chilli",
                 "kothimeera": "coriander", "kottimeera": "coriander", "kothambari": "coriander", "dhaniya": "coriander",
                 "pudina": "mint", "carrot": "carrot", "beans": "beans", "palak": "spinach", "palakura": "spinach",
                 "bendakaya": "okra", "bhindi": "okra", "vankaya": "brinjal", "badanekai": "brinjal", "baingan": "brinjal",
                 "kobbari": "coconut", "tengina": "coconut", "nariyal": "coconut", "mamidi": "mango", "aam": "mango",
                 # everyday packets
                 "biskettu": "biscuits", "biscuit": "biscuits", "biskit": "biscuits", "bread packet": "bread",
                 "maggi": "maggi", "chips": "chips", "soap": "soap", "sabbu": "soap", "sabun": "soap",
                 "shampoo": "shampoo", "toothpaste": "toothpaste", "neellu": "water bottle", "neeru": "water bottle",
                 "pani": "water bottle", "water": "water bottle"}
# Pack words that the speech model glues onto the item ("palapyaket" = paala + packet).
PACK_WORDS = ("pyaketlu", "paketlu", "packets", "pyakets", "pakets", "pyaket", "paket", "packet", "pyakett", "pack",
              "bottle", "botlu", "kg", "kilo", "litre", "liter", "lit")

# Roman-letter spellings of command words as people type / speech models write them. Only unambiguous ones:
# "kab" (Hindi "when") and "bas" (Hindi "enough") are left alone.
ROMAN_FIXES = {"kyab": "cab", "kyaab": "cab", "buk": "book", "bukk": "book", "bukku": "book", "tiket": "ticket",
               "tikat": "ticket", "tikket": "ticket", "tikets": "tickets", "tikkets": "tickets", "ardar": "order",
               "ordar": "order", "ardr": "order", "kyansal": "cancel", "kensal": "cancel", "kainsal": "cancel",
               "aato": "auto", "baik": "bike", "mettro": "metro", "metroo": "metro", "rimaind": "remind",
               "rimaindar": "reminder", "remaindar": "reminder", "stetas": "status", "stetus": "status"}


# English shopping and music words as they come out of Telugu/Hindi/Kannada script ("బ్లాక్ షూస్" -> "blak shus")
ROMAN_FIXES.update({
    "blak": "black", "blaak": "black", "vait": "white", "vaait": "white", "vhait": "white", "wait": "white", "blu": "blue",
    "grin": "green", "pink": "pink", "yelo": "yellow", "yello": "yellow", "braun": "brown", "gre": "grey",
    "shus": "shoes", "shuus": "shoes", "shuz": "shoes", "shoos": "shoes", "su": "shoe", "shu": "shoe", "sus": "shoes",
    "sart": "shirt", "shart": "shirt", "sharttu": "shirt", "tishart": "tshirt", "tisart": "tshirt", "tisharts": "tshirts",
    "jins": "jeans", "jeens": "jeans", "sari": "saree", "chira": "saree", "kurti": "kurti", "vach": "watch",
    "vaach": "watch", "baig": "bag", "beg": "bag", "begu": "bag", "fon": "phone", "phon": "phone", "kavar": "cover",
    "kevar": "cover", "lipstik": "lipstick", "lipastik": "lipstick", "krim": "cream", "kreem": "cream", "shampu": "shampoo", "sampu": "shampoo",
    "perfum": "perfume", "parfyum": "perfume", "hedfon": "headphones", "hedfons": "headphones", "iarbads": "earbuds",
    "irbads": "earbuds", "laptap": "laptop", "leptop": "laptop", "sanglas": "sunglasses", "sanglasses": "sunglasses",
    "sniikars": "sneakers", "snikars": "sneakers", "sliparlu": "slippers", "slipars": "slippers", "sandals": "sandals",
    "rening": "running", "ranning": "running", "spots": "sports", "sports": "sports", "mens": "mens", "lediz": "ladies",
    "ledis": "ladies", "kids": "kids", "plei": "play", "ple": "play", "lest": "latest", "letest": "latest", "fevaret": "favourite", "feverit": "favourite", "favarit": "favourite",
})


def fix_roman(words: list[str]) -> list[str]:
    return [ROMAN_FIXES.get(w.lower(), w) if w.isascii() else w for w in words]


def _food_key(t: str) -> str:
    t = t.lower().replace(" ", "")
    for a, b in (("th", "t"), ("dh", "d"), ("bh", "b"), ("ph", "f"), ("kh", "k"), ("w", "v"), ("v", "b")):
        t = t.replace(a, b)
    t = re.sub(r"[aeiouy]+", "a", t)
    return re.sub(r"(.)\1+", r"\1", t).rstrip("a")


KNOWN_FOOD = set(DISHES) | set(GROCERY_WORDS.values())
_FOOD = {}
for _d in DISHES:
    _FOOD.setdefault(_food_key(_d), _d)
for _w, _d in GROCERY_WORDS.items():
    _FOOD.setdefault(_food_key(_w), _d)


# Spellings the speech model gives that the sound match can't reach (ज for य: "बीरजानिया")
DISH_SPELLINGS = {"birajan": "biryani", "birajani": "biryani", "birjani": "biryani", "birjan": "biryani",
                  "biriyan": "biryani", "beryani": "biryani", "viriyani": "biryani", "miriani": "biryani"}


def item(name: str) -> str:
    """The usual name of a dish or grocery item when the transcript's spelling is clearly one; else unchanged."""
    raw = name.strip()
    if not raw.isascii():
        return raw
    low = raw.lower()
    if low in GROCERY_WORDS:
        return GROCERY_WORDS[low]
    for pack in PACK_WORDS:                     # "palapyaket" -> "pala" (+ packet)
        if low.endswith(pack) and len(low) - len(pack) >= 3:
            low = low[: -len(pack)]
            break
    # case endings (Kannada/Telugu "-annu", "-nu") and Hindi plurals ("biryaniyan", "biryaniya", "samose")
    forms = [low] + [low[: -len(e)] for e in ("annu", "nnu", "iyan", "iyaan", "yan", "iya", "ya", "yu", "vu", "u")
                     if low.endswith(e) and len(low) - len(e) >= 3]
    for f in forms:
        if f in GROCERY_WORDS:
            return GROCERY_WORDS[f]
        if f in DISH_SPELLINGS:
            return DISH_SPELLINGS[f]
        k = _food_key(f)
        if len(k) >= 3 and k in _FOOD:
            return _FOOD[k]
    k = _food_key(low)
    if len(k) >= 6:
        scored = sorted(((difflib.SequenceMatcher(None, k, fk).ratio(), d) for fk, d in _FOOD.items()), reverse=True)
        best = scored[0]
        runner = next((x for x in scored[1:] if x[1] != best[1]), (0, None))
        if best[0] >= 0.88 and best[0] - runner[0] >= 0.08:
            return best[1]
    return raw


NATIVE_FOOD = {"ಹಾಲು": "milk", "ಮೊಸರು": "curd", "ಮೊಟ್ಟೆ": "eggs", "ದೋಸೆ": "dosa", "ಇಡ್ಲಿ": "idli", "ವಡೆ": "vada",
               "పాలు": "milk", "పెరుగు": "curd", "గుడ్లు": "eggs", "దోశ": "dosa", "ఇడ్లీ": "idli", "దూధ్": "milk",
               "दूध": "milk", "दही": "curd", "अंडे": "eggs", "समोसा": "samosa", "चाय": "chai",
               "పాల": "milk", "పాల ప్యాకెట్": "milk", "బియ్యం": "rice", "ఉప్పు": "salt", "నూనె": "oil", "పప్పు": "dal",
               "ఉల్లిపాయలు": "onion", "టమాటాలు": "tomato", "కూరగాయలు": "vegetables", "బ్రెడ్": "bread", "నెయ్యి": "ghee",
               "ಅಕ್ಕಿ": "rice", "ಉಪ್ಪು": "salt", "ಎಣ್ಣೆ": "oil", "ಬೇಳೆ": "dal", "ಈರುಳ್ಳಿ": "onion", "ತುಪ್ಪ": "ghee",
               "चावल": "rice", "नमक": "salt", "तेल": "oil", "दाल": "dal", "प्याज़": "onion", "प्याज": "onion",
               "आटा": "atta", "चीनी": "sugar", "ब्रेड": "bread", "घी": "ghee"}


# "remove what's there and add biryani": words about clearing the cart, never items themselves.
REMOVE_WORDS = {"tisesi", "teesesi", "tiseyi", "teeseyi", "tisesey", "nikal", "nikaal", "nikalkar", "nikaalkar", "nikalke",
                "hatao", "hata", "hatakar", "tegedu", "tegedhaaki", "tegdu", "remove", "delete", "clear", "sirf", "only",
                "matrame", "maatrame", "matra", "maatra", "bas"}


def is_filler_item(name: str) -> bool:
    words = [romanize(w).lower() for w in clean_words(name)]
    return bool(words) and all(w in REMOVE_WORDS or is_pack_word(w) for w in words)


def is_pack_word(name: str) -> bool:
    """"packet", "pyakest", "bottle": a unit the model tagged as the item ("packet haalu")."""
    w = romanize(name).lower().strip()
    return bool(re.fullmatch(r"(p(y)?a(c)?k[ae]?[st]*(s|lu)?t?|packets?|pack|bottles?|botlu|kgs?|kilo|litres?|liters?)", w))


def items_from_words(words: list[str]) -> list[dict]:
    """Known dishes / groceries named in a food order that the model did not tag (exact matches only, longest first),
    each with the count said just before it ("eradu packet haalu" -> 2 x milk)."""
    low = [w.lower().strip(".,!?") for w in words]
    out, i = [], 0
    while i < len(low):
        hit = None
        for n in (3, 2, 1):
            phrase = " ".join(low[i:i + n])
            if len(low[i:i + n]) < n:
                continue
            name = GROCERY_WORDS.get(phrase) or NATIVE_FOOD.get(phrase) or (phrase if phrase in DISHES else None)
            if (not name and n == 1 and phrase.isascii() and phrase.endswith(PACK_WORDS)
                    and item(phrase) != phrase):
                name = item(phrase)             # glued to a pack word: "palapyaket" -> milk
            if name:
                hit = (name, n); break
        if hit:
            qty = next((number(w) for w in reversed(low[max(0, i - 3):i]) if number(w)), None)
            out.append({"name": hit[0], "quantity": qty or 1}); i += hit[1]
        else:
            i += 1
    return out


def number(text: str) -> int | None:
    for w in text.lower().split():
        if w.isdigit():
            return int(w)
        m = re.match(r"(\d+)", w)
        if m:
            return int(m.group(1))
        if w in PEOPLE:
            return PEOPLE[w]
        if w in NUM:
            return NUM[w]
        if w.isascii() and len(w) >= 3 and _loose(w) in NUM_LOOSE:
            return NUM_LOOSE[_loose(w)]
        if not w.isascii() and _has_native(w):
            r = romanize(w)
            if r in NUM or _loose(r) in NUM_LOOSE:
                return NUM.get(r) or NUM_LOOSE[_loose(r)]
    return None


# ------------------------------------------------------------------ dates & times

WEEKDAYS = {0: ["monday", "somavara", "somvar", "somavaram", "ಸೋಮವಾರ", "सोमवार", "సోమవారం"],
            1: ["tuesday", "mangalavara", "mangalvar", "mangalavaram"],
            2: ["wednesday", "budhavara", "budhvar", "budhavaram"],
            3: ["thursday", "guruvara", "guruvar", "guruvaram"],
            4: ["friday", "shukravara", "shukravar", "sukravaram", "ಶುಕ್ರವಾರ", "शुक्रवार"],
            5: ["saturday", "shanivara", "shanivar", "sanivaram"],
            6: ["sunday", "bhanuvara", "ravivar", "aadivaram", "itvaar"]}
TODAY = {"today", "ivattu", "ivathu", "ivatthu", "aaj", "eeroju", "ee", "ಇವತ್ತು", "आज", "ఈరోజు", "now"}
TOMORROW = {"tomorrow", "naale", "nale", "naley", "kal", "repu", "ನಾಳೆ", "कल", "రేపు"}
DAY_AFTER = {"naadiddu", "parso", "parson", "ellundi", "ನಾಡಿದ್ದು", "परसों", "ఎల్లుండి"}
NOW = {"now", "eega", "ega", "egle", "abhi", "turant", "ippudu", "ippude", "immediately", "ಈಗ", "अभी", "ఇప్పుడు"}
MORNING = {"morning", "am", "a.m.", "belige", "beligge", "bellige", "subah", "subha", "udayam", "ಬೆಳಿಗ್ಗೆ", "सुबह", "ఉదయం"}
AFTERNOON = {"afternoon", "madhyahna", "dopahar", "madhyaahnam", "ಮಧ್ಯಾಹ್ನ", "दोपहर", "మధ్యాహ్నం"}
EVENING = {"evening", "pm", "p.m.", "sanje", "shaam", "sham", "saayantram", "sayantram", "ಸಂಜೆ", "शाम", "సాయంత్రం"}
NIGHT = {"night", "raatri", "rathri", "raat", "ರಾತ್ರಿ", "रात", "రాత్రి"}


def parse_date(text: str | None, now: datetime):
    if not text:
        return None
    ws = set(text.lower().split())
    if ws & DAY_AFTER or "day after" in text.lower():
        return (now + timedelta(days=2)).date()
    if ws & TOMORROW:
        return (now + timedelta(days=1)).date()
    if ws & TODAY:
        return now.date()
    for wd, names in WEEKDAYS.items():
        if ws & set(names):
            delta = (wd - now.weekday()) % 7 or 7
            return (now + timedelta(days=delta)).date()
    return None


def parse_time(text: str | None):
    """Return (hour, minute) or 'now' or None."""
    if not text:
        return None
    low = text.lower()
    ws = set(low.replace(":", " : ").split())
    if ws & NOW:
        return "now"
    m = re.search(r"(\d{1,2})\s*[:.]\s*(\d{2})", low)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
    else:
        h, mi = None, 0
        for w in low.split():
            w2 = re.sub(r"(ge|ki|ku|kke|ಗೆ|కి|baje|am|pm)$", "", w)
            if w2.isdigit():
                h = int(w2); break
            if w2 in NUM:
                h = NUM[w2]; break
        if h is None:
            return None
        if re.search(r"\b(saade|sade|saare|half)\b", low) or "vare" in low or "ವರೆ" in low:
            mi = 30
        if re.search(r"\b(dedh)\b", low):
            h, mi = 1, 30
    if ws & (AFTERNOON | EVENING) and h < 12:
        h += 12
    elif ws & NIGHT:
        h = h + 12 if 6 <= h < 12 else (0 if h == 12 else h)
    elif not ws & MORNING and 1 <= h <= 6:
        h += 12          # "6 ge" with no period word: people mean the evening
    if not 0 <= h <= 23 or not 0 <= mi <= 59:
        return None
    return h, mi


def datetime_from(date_text, time_text, now: datetime, default_hour=None) -> str | None:
    d, t = parse_date(date_text, now), parse_time(time_text)
    if t == "now":
        return now.replace(second=0, microsecond=0).isoformat(timespec="minutes")
    if d is None and t is None:
        return None
    if t is None:
        if default_hour is None:
            return datetime(d.year, d.month, d.day, 9, 0, tzinfo=now.tzinfo).isoformat(timespec="minutes")
        t = (default_hour, 0)
    if d is None:
        d = now.date()
        if (t[0], t[1]) <= (now.hour, now.minute):
            d = (now + timedelta(days=1)).date()   # "9 ge" said at 10:00 means tomorrow 9
    return datetime(d.year, d.month, d.day, t[0], t[1], tzinfo=now.tzinfo).isoformat(timespec="minutes")


# ------------------------------------------------------------------ categorical

def vehicle(text: str) -> str:
    low = text.lower()
    if "bike" in low:
        return "bike"
    if any(w in low for w in ("cab", "taxi", "car", "ola", "uber")):
        return "cab"
    return "auto"


def mode(text: str) -> str:
    low = text.lower()
    if "metro" in low or "ಮೆಟ್ರೋ" in text or "मेट्रो" in text or "మెట్రో" in text:
        return "metro"
    if "train" in low or "rail" in low:
        return "train"
    return "bus"


def address(text: str) -> str:
    low = text.lower()
    if any(w in low for w in ("mane", "ghar", "intiki", "home", "ಮನೆ", "घर", "ఇంటి")):
        return "Home"
    if "office" in low:
        return "Office"
    return text


# ------------------------------------------------------------------ language

SCRIPTS = {"kn": (0x0C80, 0x0CFF), "te": (0x0C00, 0x0C7F), "hi": (0x0900, 0x097F)}
ROMAN_MARKERS = {
    "kn": {"maadi", "madi", "maadu", "beku", "ge", "inda", "naale", "jana", "ide", "illa", "beda", "houdu", "sari",
           "helu", "torisu", "hogbeku", "nenapisu", "anna", "yelli", "elli", "ivattu", "belige", "sanje", "kalsi"},
    "hi": {"karo", "kar", "hai", "se", "ke", "liye", "chahiye", "kal", "baje", "mera", "mujhe", "nahi", "haan",
           "bhaiya", "batao", "kahan", "jaana", "aaj", "subah", "shaam", "do", "log"},
    "te": {"cheyyi", "kavali", "ki", "nunchi", "repu", "undi", "naa", "naaku", "vaddu", "avunu", "sare", "ekkada",
           "vellali", "andi", "gantalaki", "udayam", "chupinchu", "cheyandi", "cheyyandi", "oka", "kavali",
           "vachindi", "ledu", "enti", "chey", "nundi", "cheyi", "cheyyandi", "rendu", "moodu", "mudu", "naalugu",
           "em", "emi", "emaina", "edaina", "unda", "undha", "chudu", "choodu", "pampu", "pettu", "ivvu", "cheppu",
           "kaavali", "kavalenu", "teppinchu", "vellu", "eppudu", "ela", "inka", "ippudu", "padi"},
}


# Words that point to the newer request types (shopping, movies, messages, media, Windows controls). The second
# understanding model is consulted only when one of these is heard; everything else stays with the main model.
NEW_TASK_CUES = {
    "youtube", "yutub", "yutyub", "youtub", "whatsapp", "watsap", "vatsap", "whatsap", "watsapp", "message", "mesej",
    "messej", "msg", "sms", "text", "amazon", "amezan", "amejan", "flipkart", "flipcart", "myntra", "meesho",
    "bookmyshow", "movie", "muvi", "movies", "cinema", "sinima", "sinimalu", "cinemalu", "film", "picture", "song", "songs", "music", "gaana",
    "gana", "gaane", "haadu", "haadugalu", "paata", "paatalu", "play", "video", "volume", "voliyum", "awaaz", "aawaz",
    "sound", "saund", "brightness", "braitnes", "wifi", "vaifai", "bluetooth", "blutooth", "notepad", "calculator",
    "calc", "settings", "mute", "myut", "chrome", "paint", "explorer", "camera", "kyamera", "spotify",
}


# Apps people name, with the spellings the speech models write for them. A word that is not listed is matched by
# its consonants ("billinkid" -> b-l-n-k-t -> blinkit) when that skeleton is long enough to be safe.
APPS = {"swiggy": {"swiggy", "swigy", "swigi", "sviggy", "swiggi"}, "zomato": {"zomato", "jomato", "zomoto", "jamato"},
        "blinkit": {"blinkit", "blinkitlo", "blinket", "blinkat", "blinkid", "blinkitt", "billinkid", "bilinkit"},
        "zepto": {"zepto", "jepto", "zeptolo", "zeppto"}, "instamart": {"instamart"}, "bigbasket": {"bigbasket"},
        "uber": {"uber", "ubar", "ubarlo", "uberlo", "oober"}, "ola": {"ola"}, "rapido": {"rapido", "rapidolo"},
        "amazon": {"amazon", "amezan", "amejan", "amazan"}, "flipkart": {"flipkart", "flipcart", "fipkart"},
        "redbus": {"redbus", "redbuslo"}, "irctc": {"irctc"}, "bookmyshow": {"bookmyshow", "bookmaisho", "bukmaisho"},
        "youtube": {"youtube", "yutub", "yutyub", "youtub", "yutyublo", "youtubelo", "tyup", "tyub", "yutyup", "utube",
                    "yuttub", "yuutyub", "yutyubu"},
        "whatsapp": {"whatsapp", "watsap", "vatsap", "whatsap", "watsapp"}, "gmail": {"gmail", "jimail"},
        "instagram": {"instagram", "insta"}, "netflix": {"netflix"}, "hotstar": {"hotstar"}, "chrome": {"chrome"},
        # websites the any-website helper handles (as the speech model writes them in Telugu/Hindi/Kannada script)
        "myntra": {"myntra", "mintra", "mintraa", "mynthra", "minthra", "myntraa"},
        "nykaa": {"nykaa", "nyka", "naika", "naikaa", "nayka", "naykaa", "naayika", "nayaka", "nyaka", "naayaka"},
        "spotify": {"spotify", "spotifai", "spatifai", "spotifi", "spotifay", "sportifai", "sportify", "sportifa", "spotifaa",
                    "spotifaiya", "sportifaiya", "spotifaya"},
        "meesho": {"meesho", "misho", "meeshow"}, "ajio": {"ajio", "ajiyo", "ajeo"},
        "makemytrip": {"makemytrip", "mekmaitrip", "makemaitrip"}, "jiosaavn": {"jiosaavn", "saavn", "saavan", "jiosavan"},
        "wikipedia": {"wikipedia", "vikipidia", "wikipidia", "vikipediya"}}
_APP_WORD = {v: k for k, vs in APPS.items() for v in vs}


def _skeleton(w: str) -> str:
    w = w.lower()
    for a, b in (("sh", "s"), ("th", "t"), ("dh", "t"), ("d", "t"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k")):
        w = w.replace(a, b)
    w = re.sub(r"[aeiouyhw]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


_APP_SKEL = {_skeleton(k): k for k in APPS if len(_skeleton(k)) >= 4}
_POSTPOSITIONS = ("lo", "loo", "ki", "ku", "se", "mein", "alli", "nalli", "ge", "dalli")


def app_named(words: list[str], by_sound: bool | None = None) -> str | None:
    """The app a request names, also when the speech model split or misspelled it ("book mai sholo" -> bookmyshow).
    Matching by consonants alone ("billinkid" -> blinkit) is used only in "open ..." requests, where an app name is
    expected: elsewhere it would catch ordinary words ("blanket")."""
    if by_sound is None:
        by_sound = wants_open(words)
    low = [romanize(w).lower().strip(".,!?") for w in words]
    for n in (3, 2, 1):
        for i in range(len(low) - n + 1):
            w = "".join(low[i:i + n])
            forms = [w] + [w[: -len(p)] for p in _POSTPOSITIONS if w.endswith(p) and len(w) - len(p) >= 4]
            for f in forms:
                if f in _APP_WORD:
                    return _APP_WORD[f]
                if by_sound and len(f) >= 5 and _skeleton(f) in _APP_SKEL:
                    return _APP_SKEL[_skeleton(f)]
    return None


OPEN_WORDS = {"open", "opan", "oppen", "kholo", "khol", "teruvu", "terichu", "tegi", "tegeyiri", "launch", "start"}
MOVIE_STEMS = ("sinima", "cinema", "movie", "muvi", "film", "chitra")
MOVIE_WORDS = {"movie", "movies", "muvi", "muvilu", "cinema", "sinima", "sinimalu", "cinemalu", "sinema", "film",
               "films", "filmlu", "picture", "pikchar", "chitra", "chitragalu"}
MEDIA_WORDS = {"youtube", "song", "songs", "paata", "paatalu", "pata", "patalu", "gaana", "gaane", "gana", "haadu",
               "haadugalu", "play", "video", "videos", "trailer", "music"}


HERE = "Current location"
_HERE_RE = re.compile(r"\b(my|naa|na|mera|meri|nanna|current|present)\s*(current\s*)?(location|lokeshan|lokation|place)\b|"
                      r"\b(ikkad[ai]|ikkadi|ikkadin|illi|illinda|illiind|yahan|yaha|idhar|here)\b|"
                      r"\b(iruva|illiruva|irodu|iro)\s+(j|s)a+ga\w*|\bunna\s+cho+t[ua]\w*|\bjahan\s+(main\s+)?h[uo]o?n", re.I)


HERE_LEFTOVERS = {"location", "lokeshan", "ill", "illi", "ikkada", "ikkadi", "yahan", "yaha", "here", "current location",
                  "jagad", "jaagad", "sagad", "jaga", "jaaga", "chotu", "unna chotu", "vahan", "jahan"}


def is_here(text: str | None) -> bool:
    """"naa location", "ikkadi nunchi", "illinda", "yahan se", "from here": the user's current location."""
    return bool(text and _HERE_RE.search(text))


SONG_WORDS = {"patalu", "paatalu", "pata", "paata", "pata", "sangs", "sang", "songlu", "hadugalu", "haadugalu", "hadu",
              "haadu", "gane", "gaane", "gana", "gaana"}


def media_query(text: str) -> str:
    """A YouTube search in Roman letters ("అరిజిత్ సింగ్ పాటలు" -> "arijit sing songs"): native script searches badly."""
    words = [romanize(w).lower() for w in clean_words(text)]
    return " ".join("songs" if w in SONG_WORDS else w for w in words).strip()


# "search", "vetuku", "khojo", "hudku" ... and the verbs and little words around a search or a song request
SEARCH_WORDS = {"search", "serch", "sarch", "searchu", "vetuku", "vethuku", "vetakandi", "khojo", "khoj",
                "dhundo", "dhoondo", "dhundho", "hudku", "huduku", "hudki", "find"}     # not "show" (chupinchu, dikhao)
PLAY_WORDS = {"play", "plei", "ple", "bajao", "bajavo", "bajaao", "bajaa", "chalao", "chalaavo", "haaku", "haku",
              "vinipinchu", "pettu", "start"}
MEDIA_APPS = {"youtube", "spotify", "jiosaavn"}
SHOP_APPS = {"myntra", "nykaa", "meesho", "ajio", "amazon", "flipkart"}
_FILLER = {"lo", "loo", "mein", "me", "mai", "alli", "nalli", "ke", "ki", "ka", "ku", "kosam", "chey", "cheyi", "cheyyi",
           "cheyandi", "karo", "kar", "kardo", "karna", "maadi", "madi", "maado", "do", "please", "plz", "and", "the",
           "on", "in", "for", "a", "an", "naku", "mujhe", "nanage", "ok", "okay", "aur", "men", "mem", "dalli", "nalli", "par", "pe", "mein"}


def _bare(w: str) -> str:
    return romanize(w).lower().strip(".,!?")


# Things bought in shops, not delivered from restaurants or grocery apps
PRODUCT_WORDS = {"shoe", "shoes", "shirt", "shirts", "tshirt", "tshirts", "jeans", "saree", "sarees", "kurti", "kurta",
                 "dress", "watch", "bag", "bags", "phone", "mobile", "cover", "case", "charger", "lipstick", "perfume",
                 "headphones", "earbuds", "laptop", "sunglasses", "sneakers", "slippers", "sandals", "jacket", "toys",
                 "toy", "trousers", "pant", "pants", "shorts", "wallet", "belt", "cap", "kajal", "foundation", "makeup"}


def is_product(name: str | None) -> bool:
    return bool(name) and any(w in PRODUCT_WORDS for w in name.lower().split())


STOP_WORDS = {"stop", "stap", "istop", "band", "bandh", "banda", "pand", "bando", "aapu", "apu", "aapandi", "apandi",
              "apeyi", "aapeyi", "apey", "nilisu", "nillisu", "nilsi", "nilsu", "ruko", "roko", "rok", "pause", "poj", "pauz",
              "paas"}
NEXT_WORDS = {"next", "nekst", "agla", "agala", "agle", "agli", "mundina", "mundhina", "taruvata", "taruvati", "skip"}
RESUME_WORDS = {"resume", "rejyum", "continue", "kantinyu", "malli", "phir", "firse", "phirse"}
_MEDIA_CONTEXT = {"video", "vidiyo", "music", "myujik", "song", "songs", "youtube", "spotify", "jiosaavn", "gaana", "gana",
                  "gaane", "gane", "pata", "paata", "patalu", "paatalu", "haadu", "hadu", "sangeet", "playing"}


def media_control(words: list[str]) -> str | None:
    """"gaane band karo", "paata aapu", "haadu nillisu", "video pause", "next song", "resume music": 'pause', 'next'
    or 'resume'. Only with a song / video / music word, so "order band karo" is not read as music."""
    low = [_bare(w) for w in words]
    if not any(w in _MEDIA_CONTEXT or app_named([w]) in MEDIA_APPS for w in low):
        return None
    if any(w in STOP_WORDS for w in low):
        return "pause"
    if any(w in NEXT_WORDS for w in low):
        return "next"
    if any(w in RESUME_WORDS for w in low):
        return "resume"
    return None


RIDE_VEHICLES = {"cab", "car", "auto", "taxi", "bike", "uber", "ola", "rapido", "autorickshaw"}


def ride_request(words: list[str]) -> bool:
    """"... airport ge cab book maadi": a vehicle and "book" together is a ride, not directions."""
    low = {_bare(w) for w in words}
    return bool(low & RIDE_VEHICLES) and bool(low & {"book", "bukk", "buk", "bukku", "booking"})


def search_request(words: list[str]) -> bool:
    return any(_bare(w) in SEARCH_WORDS for w in words)


def play_request(words: list[str]) -> bool:
    """"arijit songs play cheyi", "gaane bajao" (also heard as "bachao" next to a song word), "spotify lo ... play"."""
    low = [_bare(w) for w in words]
    songs = any(w in SONG_WORDS or w in ("song", "songs") for w in low)
    glued = any(w.startswith(("ple", "play")) and w[3:].startswith(("ma", "m", "chey", "kar")) or
                w.startswith("play") and len(w) > 5 for w in low)          # "plemade" = play maadi
    verb = any(w in PLAY_WORDS for w in low) or (songs and ("bachao" in low or glued))
    return verb and (songs or app_named(words) in MEDIA_APPS)


# Colours said in Telugu / Kannada / Hindi, for shop searches ("kappu shoes" -> "black shoes")
COLOURS = {"nalla": "black", "nallani": "black", "nalupu": "black", "kappu": "black", "kaala": "black", "kaali": "black",
           "kale": "black", "tella": "white", "tellani": "white", "bili": "white", "bilupu": "white", "safed": "white",
           "erra": "red", "errani": "red", "kempu": "red", "laal": "red", "lal": "red", "neeli": "blue", "neelam": "blue",
           "nili": "blue", "pacha": "green", "pachha": "green", "hasiru": "green", "hara": "green", "pasupu": "yellow",
           "haladi": "yellow", "peela": "yellow"}


def rest_words(words: list[str], app: str | None) -> str:
    """What is left once the app, the verbs and the little words are taken out: the thing to search or play.
    "మింత్రాలో బ్లాక్ షూస్ సెర్చ్ చేయి" -> "black shoes"."""
    out = []
    for w in words:
        b = _bare(w)
        if (app_named([w]) or b in _FILLER or b in SEARCH_WORDS or b in PLAY_WORDS or b == "bachao"
                or (b.startswith(("ple", "play")) and len(b) > 4)):
            continue
        out.append(COLOURS.get(b, b))
    if out and app is None and len(out) > 1 and out[0].endswith(("lo", "mein")):
        out = out[1:]                       # "<a site we didn't recognise> lo black shoes": the site, not the thing
    return " ".join(out).strip()


def wants_open(words: list[str]) -> bool:
    return any(romanize(w).lower().strip(".,!?") in OPEN_WORDS for w in words)


def movie_request(words: list[str]) -> bool:
    """A question about films showing or booking them ("em cinema undi", "bookmyshow lo sinimalu"), not songs."""
    low = {romanize(w).lower().strip(".,!?") for w in words}
    glued = any(w.startswith(MOVIE_STEMS) and len(w) > 7 for w in low)   # "sinimalunnayi" = sinimalu + unnayi
    return bool(low & MOVIE_WORDS or glued or app_named(words) == "bookmyshow") and not low & MEDIA_WORDS


def new_task_cue(words: list[str]) -> bool:
    return any(w.lower().strip(".,!?") in NEW_TASK_CUES for w in words)


DEVICE_WORDS = [  # (action, words) checked in this order; romanised hi/te/kn and English
    ("mute", {"mute", "myut"}),
    ("off", {"off", "band", "bandh", "aaphu", "aapu", "aaf", "disable"}),
    ("on", {"on", "chalu", "chaalu", "enable"}),
    ("up", {"jasti", "jaasti", "hechchu", "hechu", "badhao", "badha", "badhaao", "zyada", "penchu", "penchandi",
            "increase", "up", "louder", "full", "max", "high"}),
    ("down", {"kammi", "kam", "tagginchu", "tagginchandi", "taggu", "decrease", "down", "lower", "low", "less",
              "slow"}),
    ("open", {"open", "kholo", "khol", "tegi", "tegeyiri", "teruvu", "terichu", "launch", "start", "chalao"}),
]


def device_action(words: list[str]) -> str | None:
    """'up' / 'down' / 'on' / 'off' / 'mute' / 'open' from a Windows control request, else None."""
    ws = {romanize(w).lower() for w in words} | {w.lower() for w in words}
    for action, vocab in DEVICE_WORDS:
        if ws & vocab:
            return action
    return None


# Kannada words and endings that a Kannada transcript of Kannada speech is full of, and Hindi/Telugu/English are not.
KN_WORDS = ROMAN_MARKERS["kn"] | {"ondu", "eradu", "mooru", "muru", "naalku", "mattu", "heli", "helli", "hogakke",
                                  "hongakke", "hogoke", "mari", "modi", "mardi", "madri", "madbeku", "biku", "bigu",
                                  "beko", "nanage", "nanna", "navu", "naavu", "swalpa", "svalpa", "idivi", "iddivi",
                                  "hege", "hinge", "yaake", "enu", "gantege", "kodi", "tharisi", "haaki", "beligge", "hondu"}
_HI_TE_WORDS = ROMAN_MARKERS["hi"] | ROMAN_MARKERS["te"]


def language_scores(words: list[str]) -> dict:
    """Marker-word counts per language in a (romanised) transcript; Kannada also counts its case endings."""
    low = [w.lower().strip(".,!?") for w in words]
    sc = {lang: sum(w in m for w in low) for lang, m in ROMAN_MARKERS.items()}
    sc["kn"] = sum(w in KN_WORDS or (len(w) >= 6 and (w.endswith("inda") or (w.endswith("ge") and not w.endswith("nge"))))
                   for w in low if w not in _HI_TE_WORDS)
    return sc


TE_ENDINGS = ("cheyi", "cheyyi", "seyyi", "seyi", "cheyandi", "cheyyandi", "chesi", "pettu", "kavali", "kaavali")


def sounds_telugu(words: list[str]) -> bool:
    """Is this (romanised) transcript Telugu? Second opinion for Auto mode: the detector also takes Telugu for
    Hindi ("masala dosa order cheyi" came back as Hindi)."""
    low = [w.lower().strip(".,!?") for w in words]
    te = sum(w in ROMAN_MARKERS["te"] or (len(w) > 6 and w.endswith(TE_ENDINGS)) or w.endswith("lo") and len(w) >= 6
             for w in low)
    hi = sum(w in ROMAN_MARKERS["hi"] for w in low if w not in ("ki", "do"))
    kn = language_scores(words)["kn"]
    return (te >= 2 and te > max(hi, kn)) or (te >= 1 and hi == 0 and kn == 0)


def sounds_kannada(words: list[str]) -> bool:
    """Is this (romanised) transcript Kannada? Used to overrule the speech model's language detector, which takes
    most Kannada for Hindi or English (6 of 28 right on our recorded clips)."""
    sc = language_scores(words)
    others = max(sc["hi"], sc["te"])
    return (sc["kn"] >= 2 and sc["kn"] > others) or (sc["kn"] >= 1 and others == 0)


def detect_lang(words: list[str], hint: str | None = None) -> str:
    """Script first (native letters are unambiguous), then the speech recogniser's language, then marker words."""
    counts = {k: 0 for k in SCRIPTS}
    for w in words:
        for ch in w:
            for lang, (lo, hi) in SCRIPTS.items():
                if lo <= ord(ch) <= hi:
                    counts[lang] += 1
    if max(counts.values()) > 0:
        return max(counts, key=counts.get)
    if hint and hint[:2] in SCRIPTS:
        return hint[:2]
    if hint and hint[:2] == "en":
        return "en"
    low = [w.lower() for w in words]
    scores = {lang: sum(w in markers for w in low) for lang, markers in ROMAN_MARKERS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "en"


_LOAN_ROOTS = {"cab", "book", "booking", "ticket", "auto", "bike", "taxi", "order", "metro", "bus"}
# "order maadi" heard as one word: "ardramadi", "ordermaadi", "orderkaro".
_JOINED_VERB = re.compile(r"^(order|ordar|ardar|ardra|ardr|book|buk|cancel|kyansal|chek|check)"
                          r"(maadi|madi|mari|modi|maadu|madu|mudi|karo|kardo|chey|cheyi|cheyyi|cheyandi)$", re.I)
_JOINED_LATIN = re.compile(r"^(cab|kyab|auto|bike|taxi|ticket|metro|bus|bas)(book|booking|bukk?|tiket|ticket|tikets|tickets)$", re.I)


def _split_joined(word: str) -> list[str]:
    """Speech models glue English loanwords together: Telugu "క్యాబ్‌బుక్‌" (cab+ZWNJ+book), Roman "cabbook".
    Split only when the parts are known loanwords, so names written with the same joiner ("కూకట్‌పల్లి") stay whole."""
    m = _JOINED_LATIN.match(word) or _JOINED_VERB.match(word)
    if m:
        return [LOANWORDS.get(m.group(1).lower(), m.group(1)), m.group(2)]
    if _has_native(word) and "\u200c" not in word:           # "ಬಸ್ಟಿಕೆಟ್" -> bastiket -> bus ticket
        m = _JOINED_LATIN.match(romanize(word)) or _JOINED_VERB.match(romanize(word))
        if m:
            return [LOANWORDS.get(m.group(1).lower(), m.group(1)), m.group(2)]
    parts = [p for p in word.split("\u200c") if p]
    if len(parts) > 1 and _has_native(word):
        roman = [romanize(p) for p in parts]
        if sum(r in _LOAN_ROOTS for r in roman) >= len(parts) - 1 and any(r in _LOAN_ROOTS for r in roman):
            return parts
    return [word]


def clean_words(text: str) -> list[str]:
    """Whitespace-split after removing punctuation (keeps 9:30 and TKT-AB12CD intact)."""
    text = unicodedata.normalize("NFC", text)
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        out.append(" " if cat[0] in "PS" and ch not in "-:" else ch)
    words = [w.strip("-:") for w in "".join(out).split() if w.strip("-:")]
    return [p for w in words for p in _split_joined(w)]


# ------------------------------------------------------------------ yes / no
# Used as a safety net at the confirm-payment step: a clear word decides, and "no" beats "yes".
YES_WORDS = {
    # en
    "yes", "yeah", "yep", "yup", "ya", "ok", "okay", "okk", "sure", "confirm", "confirmed", "correct", "right",
    "kanfarm", "kanfarmari", "kanfarmu", "konfarm", "kanfirm",
    "proceed", "done", "fine", "go",
    # kn
    "houdu", "haudu", "howdu", "hudu", "hau", "sari", "sariyagide", "aaythu", "aytu", "aagli", "ಹೌದು", "ಸರಿ", "ಆಯ್ತು",
    # hi
    "haan", "haa", "ha", "han", "hanji", "theek", "thik", "bilkul", "zaroor", "jarur", "chalega", "हाँ", "हां", "ठीक",
    "बिल्कुल",
    # te
    "avunu", "aunu", "sare", "sarey", "alage", "cheyyandi", "అవును", "సరే", "అలాగే",
}
NO_WORDS = {
    # en
    "no", "nope", "nah", "not", "don't", "dont", "stop", "cancel", "wrong", "never", "wait",
    # kn
    "beda", "illa", "illla", "bedri", "ಬೇಡ", "ಇಲ್ಲ",
    # hi
    "nahi", "nahin", "nai", "na", "mat", "ruko", "chhodo", "chodo", "radd", "नहीं", "मत", "रुको",
    # te
    "vaddu", "ledu", "akkarledu", "aagu", "వద్దు", "లేదు", "ఆగు",
}


def yes_no(words: list[str]) -> str | None:
    """'yes' / 'no' for a short confirmation reply, None if it isn't clearly one."""
    ws = [w.lower().strip(".,!?'\"") for w in words]
    if not ws or len(ws) > 5:
        return None
    if any(w in NO_WORDS for w in ws):
        return "no"
    if any(w in YES_WORDS for w in ws) or " ".join(ws) in {"go ahead", "do it", "book it", "theek hai", "kar do"}:
        return "yes"
    return None


# ------------------------------------------------------------------ native script -> everyday Roman spelling
# The speech models write Kannada/Telugu/Hindi script; people (and our training data) mostly write code-mixed
# Indian languages in Roman letters. "చార్మినార్ నుంచి కూకట్పల్లికి ఒక క్యాబ్ బుక్ చేయండి" ->
# "charminar nunchi kukatpalliki oka cab book cheyandi".
_SCRIPT_OF = {"kn": "kannada", "te": "telugu", "hi": "devanagari"}
LOANWORDS = {
    "kyab": "cab", "kyaab": "cab", "kab": "cab", "kyap": "cab", "kyaap": "cab", "kyabu": "cab", "kaib": "cab", "kaip": "cab",
    "kaipp": "cab", "kyar": "car", "kyaru": "car", "kaar": "car", "buk": "book", "bukk": "book", "tiket": "ticket", "tikat": "ticket",
    "ardr": "order", "ardra": "order", "odar": "order", "kanfarm": "confirm", "kanfarmu": "confirm", "konfarm": "confirm",
    "kanfirm": "confirm", "pyaket": "packet", "rimaindar": "reminder", "remaindar": "reminder", "maindar": "reminder",
    "tikkettu": "ticket", "tiketu": "ticket", "metro": "metro", "metro": "metro", "mettro": "metro", "oto": "auto",
    "ato": "auto", "atto": "auto", "aato": "auto", "ordar": "order", "ardar": "order", "ordaru": "order", "kyansal": "cancel",
    "kensal": "cancel", "kainsal": "cancel", "kyansil": "cancel", "stetas": "status", "stetus": "status", "steshan": "station",
    "stesan": "station", "bas": "bus", "bassu": "bus", "baik": "bike", "taiksi": "taxi", "rimaind": "remind",
    "rimaindar": "reminder", "rimaindaru": "reminder", "kofi": "coffee", "kaafi": "coffee", "kafi": "coffee",
    "pijja": "pizza", "pija": "pizza", "biryani": "biryani", "birayani": "biryani", "dosa": "dosa", "dose": "dosa", "dosha": "dosa", "dosai": "dosa",
    "riksha": "rickshaw", "rod": "road", "rodu": "road", "ple": "play", "plis": "please", "pliz": "please", "ok": "ok",
    "oke": "ok", "okay": "ok", "konfarm": "confirm", "kanfarm": "confirm", "bukking": "booking", "bukkingu": "booking",
    "airport": "airport", "erport": "airport", "eyarport": "airport", "lokeshan": "location", "dropp": "drop",
    "pikap": "pickup", "pik": "pick", "mol": "mall", "maal": "mall", "sitti": "city", "siti": "city",
}


def _has_native(word: str) -> str | None:
    for ch in word:
        for lang, (lo, hi) in SCRIPTS.items():
            if lo <= ord(ch) <= hi:
                return lang
    return None


def romanize(word: str) -> str:
    """One word in Kannada/Telugu/Devanagari script -> lower-case everyday Roman spelling. Others unchanged."""
    lang = _has_native(word)
    if not lang:
        return word
    from indic_transliteration import sanscript
    w = word.replace("\u200c", "").replace("\u200d", "").replace("ऑ", "ओ").replace("ॉ", "ो").replace("ॅ", "े")
    r = sanscript.transliterate(w, getattr(sanscript, _SCRIPT_OF[lang].upper()), sanscript.ITRANS)
    r = unicodedata.normalize("NFKD", r)
    r = "".join(c for c in r if not unicodedata.combining(c))
    r = re.sub(r"M(?=[pbm])", "m", r).replace("M", "n").replace(".n", "n").replace("~N", "n").replace("~n", "n")
    r = r.replace("R^i", "ri").replace("RRi", "ri").replace(".h", "").replace(".a", "")
    # Hindi drops the final inherent vowel ("buka" -> "buk"); ITRANS writes that vowel as lower-case "a",
    # while a real long final vowel is "A" (मेरा -> "merA" -> "mera").
    if lang == "hi" and len(r) > 2 and r.endswith("a") and r[-2].lower() not in "aeiou":
        r = r[:-1]
    r = r.lower()
    r = re.sub(r"[^a-z]", "", r).replace("ph", "f")
    for a, b in (("aa", "a"), ("ii", "i"), ("uu", "u"), ("ee", "e"), ("oo", "o")):
        r = r.replace(a, b)
    return LOANWORDS.get(r, r)
