"""Turn an understood request (intent + slots from the BHASHA backend) into a task for the desktop assistant.

A task says which site or Windows feature to use, the page to open, what the Chrome extension should do there, and
which button is the *final* step. The assistant never presses that button: it highlights it and the user decides.
Pure function, no I/O, so it is unit-tested (desktop/tests/test_planner.py).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from urllib.parse import quote, urlencode
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import handoff  # noqa: E402  (reuses the verified Uber / Maps / Swiggy / Calendar URL builders)

# Products on Uber's web booking page, by our vehicle_type slot. Matched against button/row text.
UBER_PRODUCTS = {
    "auto": r"\bauto\b",
    "bike": r"\b(moto|bike)\b",
    "cab": r"\b(uber\s*go|go\s*sedan|uberx|premier|sedan)\b",
}
# Text of buttons that complete a booking or payment: the extension stops *before* these.
FINAL_BUTTONS = {
    "swiggy": r"proceed to pay|place order|pay\s*₹|make payment",
    "zomato": r"place order|proceed to pay|pay\s*₹|make payment|pay now",
    "blinkit": r"proceed to pay|place order|pay\s*(now|₹)|make payment",
    "zepto": r"proceed to pay|place order|pay\s*(now|₹)|make payment|click to pay",
    "uber": r"^\s*(request|confirm)\b",
    "redbus": r"proceed to (book|pay)|book (seat|now)|make payment|pay\s*₹",
    "irctc": r"book now|make payment|pay\s*(&|and)\s*book|pay\s*₹",
    "flipkart": r"^\s*(place order|buy now|buy at|buy this now|continue|accept & continue|pay)",
    "bookmyshow": r"proceed|pay\s*₹|book\s*\d+\s*ticket|^\s*pay\b",
}

# Apps the user can name, in any script. The first one named wins; otherwise food -> Swiggy, groceries -> Blinkit.
APP_NAMES = {
    "zomato": r"zomato|జొమాటో|जोमैटो|ज़ोमैटो|ಜೊಮ್ಯಾಟೊ|ಝೊಮ್ಯಾಟೊ",
    "swiggy": r"swiggy|స్విగ్గీ|स्विगी|ಸ್ವಿಗ್ಗಿ",
    "blinkit": r"blinkit|blink\s*it|బ్లింకిట్|ब्लिंकिट|ಬ್ಲಿಂಕಿಟ್",
    "zepto": r"zepto|జెప్టో|ज़ेप्टो|जेप्टो|ಜೆಪ್ಟೊ",
}
FOOD_SITES, GROCERY_SITES = {"swiggy", "zomato"}, {"blinkit", "zepto"}

# Everyday grocery words (English and romanised hi/te/kn) -> what to type in the shop's search box.
GROCERIES = {
    "milk": "milk", "doodh": "milk", "dudh": "milk", "paalu": "milk", "palu": "milk", "haalu": "milk", "halu": "milk",
    "bread": "bread", "eggs": "eggs", "egg": "eggs", "anda": "eggs", "ande": "eggs", "guddu": "eggs",
    "gudlu": "eggs", "motte": "eggs", "butter": "butter", "makhan": "butter", "curd": "curd", "dahi": "curd",
    "perugu": "curd", "mosaru": "curd", "paneer": "paneer", "cheese": "cheese", "atta": "atta", "aata": "atta",
    "rice": "rice", "chawal": "rice", "biyyam": "rice", "akki": "rice", "sugar": "sugar", "cheeni": "sugar",
    "chini": "sugar", "sakkare": "sugar", "salt": "salt", "namak": "salt", "uppu": "salt", "oil": "cooking oil",
    "tel": "cooking oil", "nune": "cooking oil", "enne": "cooking oil", "dal": "dal", "pappu": "dal",
    "bele": "dal", "tea": "tea", "chai": "tea powder", "coffee powder": "coffee powder", "onion": "onion",
    "onions": "onion", "pyaz": "onion", "pyaaz": "onion", "ullipaya": "onion", "eerulli": "onion",
    "tomato": "tomato", "tomatoes": "tomato", "tamatar": "tomato", "potato": "potato", "potatoes": "potato",
    "aloo": "potato", "alu": "potato", "bangaladumpa": "potato", "banana": "banana", "bananas": "banana",
    "kela": "banana", "arati": "banana", "bale": "banana", "apple": "apple", "apples": "apple", "seb": "apple",
    "water": "water bottle", "pani": "water bottle", "neellu": "water bottle", "biscuits": "biscuits",
    "biscuit": "biscuits", "chips": "chips", "maggi": "maggi", "noodles": "noodles", "soap": "soap",
    "shampoo": "shampoo", "toothpaste": "toothpaste", "detergent": "detergent", "vegetables": "vegetables",
    "sabzi": "vegetables", "fruits": "fruits", "ghee": "ghee", "coriander": "coriander", "dhaniya": "coriander",
    "kottimeera": "coriander", "chilli": "green chilli", "mirchi": "green chilli", "lemon": "lemon",
    "nimbu": "lemon", "ginger": "ginger", "adrak": "ginger", "garlic": "garlic", "lahsun": "garlic",
}
UNIT_WORDS = r"\b(\d+(\.\d+)?\s*)?(litres?|liters?|ltr|l|kg|kgs|kilo|grams?|gm|g|packets?|packet|pack|dozen|bottles?)\b"

# redBus city slugs (checked on redbus.in) and IRCTC main station codes, by our canonical place names.
REDBUS_CITIES = {
    "Hyderabad": "hyderabad", "Secunderabad": "hyderabad", "Bengaluru": "bangalore", "Bangalore": "bangalore",
    "Chennai": "chennai", "Mumbai": "mumbai", "Pune": "pune", "Delhi": "delhi", "New Delhi": "delhi",
    "Vijayawada": "vijayawada", "Visakhapatnam": "visakhapatnam", "Vizag": "visakhapatnam", "Tirupati": "tirupati",
    "Mysore": "mysore", "Mysuru": "mysore", "Goa": "goa", "Warangal": "warangal", "Guntur": "guntur",
    "Kurnool": "kurnool", "Nellore": "nellore", "Rajahmundry": "rajahmundry", "Karimnagar": "karimnagar",
    "Nizamabad": "nizamabad", "Mangalore": "mangalore", "Mangaluru": "mangalore", "Hubli": "hubli",
    "Coimbatore": "coimbatore", "Madurai": "madurai", "Kochi": "ernakulam", "Ernakulam": "ernakulam",
    "Pondicherry": "pondicherry", "Ooty": "ooty", "Jaipur": "jaipur", "Kolkata": "kolkata", "Ahmedabad": "ahmedabad",
}
IRCTC_STATIONS = {
    "Hyderabad": "SC", "Secunderabad": "SC", "Bengaluru": "SBC", "Bangalore": "SBC", "Chennai": "MAS",
    "Mumbai": "CSMT", "Delhi": "NDLS", "New Delhi": "NDLS", "Vijayawada": "BZA", "Tirupati": "TPTY",
    "Visakhapatnam": "VSKP", "Vizag": "VSKP", "Pune": "PUNE", "Mysore": "MYS", "Mysuru": "MYS", "Kolkata": "HWH",
    "Warangal": "WL", "Guntur": "GNT", "Nellore": "NLR", "Kurnool": "KRNT", "Kochi": "ERS", "Ernakulam": "ERS",
    "Coimbatore": "CBE", "Madurai": "MDU", "Mangalore": "MAQ", "Mangaluru": "MAQ", "Hubli": "UBL",
    "Ahmedabad": "ADI", "Jaipur": "JP", "Rajahmundry": "RJY", "Kakinada": "COA", "Goa": "MAO",
}
CITY = "hyderabad"     # for Zomato's dish pages; the desktop app sets it from the user's settings
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def detect_app(text: str) -> str | None:
    found = [(m.start(), app) for app, pat in APP_NAMES.items() for m in [re.search(pat, text or "", re.I)] if m]
    return min(found)[1] if found else None


def _strip_apps(name: str) -> str:
    for pat in APP_NAMES.values():
        name = re.sub(pat, " ", name, flags=re.I)
    name = re.sub(r"\b(se|lo|alli|inda|nunchi|nundi|from|on|in|app|mein|me)\b", " ", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip()


def grocery_term(name: str) -> str | None:
    """The search term if `name` is a grocery ("2 litre doodh" -> "milk"), else None."""
    low = re.sub(UNIT_WORDS, " ", name.lower()).strip()
    if low in GROCERIES:
        return GROCERIES[low]
    words = low.split()
    hits = [GROCERIES[w] for w in words if w in GROCERIES]
    return hits[0] if hits and len(words) <= 3 else None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _date(dt: datetime | None, fmt: str) -> str:
    d = dt or datetime.now()
    return f"{d.day:02d}-{MONTHS[d.month - 1]}-{d.year}" if fmt == "redbus" else f"{d.day:02d}/{d.month:02d}/{d.year}"


def _transit_mode(slots: dict) -> str:
    return {"metro": "transit", "bus": "transit", "train": "transit"}.get((slots.get("transit_mode") or "").lower(),
                                                                         "transit")


def _when(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _order(items: list[dict], app: str | None) -> dict:
    groceries = [grocery_term(i["name"]) for i in items]
    site = app or ("blinkit" if all(groceries) else "swiggy")
    summary = ", ".join(f"{i['quantity']} × {i['name']}" for i in items)
    if site in GROCERY_SITES:
        # Search for each item in the shop's own words ("doodh" -> "milk"); unknown words are searched as said.
        items = [{"name": i["name"], "quantity": i["quantity"], "query": g or re.sub(UNIT_WORDS, " ", i["name"]).strip()}
                 for i, g in zip(items, groceries)]
        q = items[0]["query"]
        url = {"blinkit": "https://blinkit.com/s/?q=", "zepto": "https://www.zepto.com/search?query="}[site] + quote(q)
        return {"kind": "browser", "site": site, "action": "order_groceries", "url": url, "items": items,
                "final": FINAL_BUTTONS[site], "summary": summary}
    if site == "zomato":
        dish = items[0]["name"]
        slugs = [_slug(dish)] + ([_slug(dish.split()[-1])] if len(dish.split()) > 1 else [])
        return {"kind": "browser", "site": "zomato", "action": "order_food", "stage": "list:0", "items": items,
                "final": FINAL_BUTTONS["zomato"],
                "url": f"https://www.zomato.com/{CITY}/delivery/dish-{slugs[0]}",
                "fallbacks": [f"https://www.zomato.com/{CITY}/delivery/dish-{x}" for x in slugs[1:]], "summary": summary}
    return {"kind": "browser", "site": "swiggy", "action": "order_food", "url": handoff.swiggy(items[0]["name"]),
            "items": items, "final": FINAL_BUTTONS["swiggy"], "summary": summary}


def _intercity(mode: str, frm: str | None, to: str | None, when: datetime | None) -> dict | None:
    """redBus / IRCTC search between two cities we know, else None (city trips go to Google Maps)."""
    if not (frm and to) or frm == to:
        return None
    if mode == "train" and frm in IRCTC_STATIONS and to in IRCTC_STATIONS and IRCTC_STATIONS[frm] != IRCTC_STATIONS[to]:
        d = when or datetime.now()
        return {"kind": "browser", "site": "irctc", "action": "train_search", "url": "https://www.irctc.co.in/nget/train-search",
                "from_code": IRCTC_STATIONS[frm], "to_code": IRCTC_STATIONS[to], "date": [d.day, d.month, d.year],
                "final": FINAL_BUTTONS["irctc"], "summary": f"train {frm} → {to}, {d:%d %b}"}
    if mode == "bus" and frm in REDBUS_CITIES and to in REDBUS_CITIES and REDBUS_CITIES[frm] != REDBUS_CITIES[to]:
        a, b = REDBUS_CITIES[frm], REDBUS_CITIES[to]
        url = (f"https://www.redbus.in/bus-tickets/{a}-to-{b}?" +
               urlencode({"fromCityName": frm, "toCityName": to, "doj": _date(when, "redbus")}))
        return {"kind": "browser", "site": "redbus", "action": "bus_search", "url": url, "final": FINAL_BUTTONS["redbus"],
                "hour": when.hour if when and (when.hour, when.minute) != (9, 0) else None,
                "summary": f"bus {frm} → {to}, {(when or datetime.now()):%d %b}"}
    return None


CONTACTS: dict[str, str] = {}   # name -> phone with country code; set by the desktop app from the user's settings


def _shop(s: dict, text: str) -> dict:
    items = [i["name"] for i in s.get("items") or [] if i.get("name")]
    if not items:
        return {"kind": "none", "say": "which_food"}
    app = (s.get("app") or "") + " " + (text or "")
    q = _strip_apps(items[0])
    if re.search(r"amazon|అమెజాన్|अमेज़न|ಅಮೆಜಾನ್", app, re.I):
        # Amazon's pages could not be checked for automation, so it opens the search for the user to continue.
        return {"kind": "browser", "site": "amazon", "action": "open", "final": None, "url": handoff.amazon(q),
                "summary": f"search {q}", "note": "amazon_search"}
    return {"kind": "browser", "site": "flipkart", "action": "shop", "stage": "search", "url": handoff.flipkart(q),
            "items": [{"name": q, "quantity": 1}], "final": FINAL_BUTTONS["flipkart"], "summary": q}


def _message(s: dict) -> dict:
    who, text = s.get("contact") or "", s.get("message_text") or ""
    if not text:
        return {"kind": "none", "say": "not_understood"}
    phone = next((v for k, v in CONTACTS.items() if k.lower() == who.lower()), None)
    q = urlencode({"phone": phone, "text": text} if phone else {"text": text}, quote_via=quote)
    # WhatsApp's own link opens the chat with the message typed in. The user reads it and presses Send.
    return {"kind": "browser", "site": "whatsapp", "action": "open", "final": None,
            "url": ("https://web.whatsapp.com/send?" if phone else "https://wa.me/?") + q,
            "summary": f"{who}: {text}", "note": "message_typed" if phone else "message_pick_chat", "contact": who}


def plan(intent: str, slots: dict, last_site: str | None = None, text: str = "", agent: bool = False) -> dict:
    """With `agent`, requests our scripts don't cover go to the any-website helper. See _plan for the rest."""
    s = {k: v for k, v in (slots or {}).items() if v not in (None, [], "")}
    app = re.sub(r"[^a-z]", "", (s.get("app") or "").lower())
    named = (app, SITES[app]) if app in SITES else named_site(text)     # the app BHASHA understood comes first
    q = _query(s)
    if named and named[0] in SEARCH_URLS and q and named[0] not in SCRIPTED:
        named = (named[0], SEARCH_URLS[named[0]](q))
    task = _plan(intent, slots, last_site, text)
    goal = f"{text}  (understood as {intent}{': ' + q if q else ''}{' on ' + named[0] if named else ''})"
    if named and named[0] not in SCRIPTED and named[0] != task.get("site"):
        if agent:
            return agent_task(goal, *named)            # "nykaa lo lipstick", "spotify lo arijit songs"
        if named[0] in SEARCH_URLS and q:              # without the helper: at least open that site's results
            return {"kind": "browser", "site": named[0], "action": "open", "final": None, "simple": True,
                    "url": named[1], "summary": f"{named[0]}: {q}"}
    if not agent:
        return task
    if task.get("site") == "amazon" or (task.get("simple") and named and _more_than_open(text)):
        return agent_task(goal, task["site"], task["url"])
    if task["kind"] == "none" and named:
        return agent_task(goal, *named)
    return task


def _more_than_open(text: str) -> bool:
    """"open youtube" is just a page; "open myntra and search black shoes" is a job for the helper."""
    words = [w for w in re.sub(r"[^\w ]", " ", (text or "").lower()).split()
             if w not in {"open", "kholo", "khol", "do", "cheyi", "chey", "maadi", "the", "please", "app", "website", "site"}]
    return len(words) > 3


def _plan(intent: str, slots: dict, last_site: str | None = None, text: str = "") -> dict:
    """Return a task dict. kind is 'browser' (run by the Chrome extension), 'windows' (run by the desktop app)
    or 'none' (nothing to do; 'say' explains why). `text` is what the user said, used to spot a named app."""
    s = {k: v for k, v in (slots or {}).items() if v not in (None, [], "")}
    frm, to = s.get("from_location"), s.get("to_location")
    if frm == "Current location":             # Uber and Maps start from the user's location when none is given
        frm = None

    if intent == "ORDER_DELIVERY":
        app = detect_app(text) or next((a for i in s.get("items", []) for a in [detect_app(i.get("name", ""))] if a), None)
        items = [{"name": _strip_apps(i["name"]), "quantity": max(1, int(i.get("quantity") or 1))}
                 for i in s.get("items", []) if _strip_apps(i.get("name", ""))]
        if not items:
            return {"kind": "none", "say": "which_food"}
        return _order(items, app)

    if intent == "BOOK_RIDE":
        vehicle = (s.get("vehicle_type") or "cab").lower()
        url = handoff.uber(to, frm) if to else None
        if not url:   # a place we have no coordinates for: Uber's page needs coordinates, so route in Maps instead
            return {"kind": "browser", "site": "maps", "action": "route", "url":
                    handoff.maps_directions(to or "", frm, "two-wheeler" if vehicle in ("bike", "auto") else "driving"),
                    "final": None, "summary": f"{frm or 'here'} → {to}", "note": "no_coords"}
        return {"kind": "browser", "site": "uber", "action": "book_ride", "url": url, "vehicle": vehicle,
                "product": UBER_PRODUCTS.get(vehicle, UBER_PRODUCTS["cab"]), "final": FINAL_BUTTONS["uber"],
                "summary": f"{vehicle} {frm or 'current location'} → {to}"}

    if intent == "NAVIGATE":
        return {"kind": "browser", "site": "maps", "action": "navigate", "final": None,
                "url": handoff.maps_directions(to, frm, navigate=True), "summary": f"→ {to}"}

    if intent == "BOOK_TRANSIT_TICKET":
        mode = (s.get("transit_mode") or "").lower()
        if not mode and re.search(r"train|rail|ट्रेन|రైలు|ట్రైన్|ರೈಲು|ಟ್ರೈನ್", text or "", re.I):
            mode = "train"
        trip = _intercity(mode or "bus", frm, to, _when(s.get("travel_datetime")))
        if trip:
            return trip
        # City metro/bus tickets have no public booking website to drive (they are sold in operator apps and
        # WhatsApp bots), so show the real transit route and fare information and say so.
        return {"kind": "browser", "site": "maps", "action": "transit_route", "final": None,
                "url": handoff.maps_directions(to, frm, _transit_mode(s)),
                "summary": f"{(s.get('transit_mode') or 'transit')} {frm} → {to}", "note": "no_ticket_site"}

    if intent == "SET_REMINDER":
        at = _when(s.get("reminder_datetime"))
        if not at:
            return {"kind": "none", "say": "which_time"}
        return {"kind": "windows", "action": "reminder", "text": s.get("reminder_text") or "Reminder",
                "at": at.isoformat(timespec="minutes"), "calendar_url": handoff.google_calendar(
                    s.get("reminder_text") or "Reminder", at), "summary": f"{s.get('reminder_text')} @ {at:%d %b %H:%M}"}

    if intent == "SHOP_ONLINE":
        return _shop(s, text)

    if intent == "BOOK_MOVIE":
        if not s.get("movie"):                   # "em cinema undi": show what is playing in the user's city
            return {"kind": "browser", "site": "bookmyshow", "action": "open", "final": None, "simple": True,
                    "url": f"https://in.bookmyshow.com/explore/movies-{CITY}", "summary": "movies showing now"}
        return {"kind": "browser", "site": "bookmyshow", "action": "movie", "stage": "list",
                "url": f"https://in.bookmyshow.com/explore/movies-{CITY}", "movie": s["movie"],
                "final": FINAL_BUTTONS["bookmyshow"], "summary": s["movie"]}

    if intent == "SEND_MESSAGE":
        return _message(s)

    if intent == "PLAY_MEDIA":
        q = s.get("media_query") or "songs"
        return {"kind": "browser", "site": "youtube", "action": "play", "stage": "results", "url": handoff.youtube(q),
                "query": q, "final": None, "summary": q}

    if intent == "DEVICE_CONTROL":
        if not (s.get("setting") or s.get("app")):
            return {"kind": "none", "say": "not_understood"}
        if s.get("device_action") in ("pause", "resume", "next"):
            # "gaane band karo": pause what is playing in YouTube / Spotify / JioSaavn tabs (Chrome extension), or the
            # Windows media keys when the extension is not there
            return {"kind": "media", "action": s["device_action"], "app": s.get("app") or "youtube",
                    "summary": f"{s['device_action']} {s.get('app') or 'music'}"}
        site = open_site(s.get("app"), s.get("device_action"))
        if site:
            return site
        return {"kind": "windows", "action": "device", "setting": s.get("setting"), "device_action": s.get("device_action"),
                "app": s.get("app"), "summary": " ".join(x for x in (s.get("device_action"), s.get("setting") or s.get("app")) if x)}

    if intent in ("CHECK_STATUS", "CANCEL_BOOKING"):
        site = last_site if last_site in ("swiggy", "uber") else "swiggy"
        url = {"swiggy": "https://www.swiggy.com/my-account/orders", "uber": "https://riders.uber.com/trips"}[site]
        return {"kind": "browser", "site": site, "action": "open_orders", "url": url, "final": None,
                "cancel": intent == "CANCEL_BOOKING", "summary": "orders" if site == "swiggy" else "trips"}

    return {"kind": "none", "say": "not_understood"}


# "open youtube": websites people name like apps. Opening a home page needs no extension and nothing to confirm.
SITES = {"youtube": "https://www.youtube.com/", "amazon": "https://www.amazon.in/", "flipkart": "https://www.flipkart.com/",
         "swiggy": "https://www.swiggy.com/", "zomato": "https://www.zomato.com/", "blinkit": "https://blinkit.com/",
         "zepto": "https://www.zeptonow.com/", "uber": "https://m.uber.com/", "redbus": "https://www.redbus.in/",
         "irctc": "https://www.irctc.co.in/nget/train-search", "bookmyshow": "https://in.bookmyshow.com/",
         "gmail": "https://mail.google.com/", "googlemaps": "https://www.google.com/maps", "maps": "https://www.google.com/maps",
         "google": "https://www.google.com/", "instagram": "https://www.instagram.com/",
         "facebook": "https://www.facebook.com/", "netflix": "https://www.netflix.com/", "hotstar": "https://www.hotstar.com/",
         "linkedin": "https://www.linkedin.com/", "chatgpt": "https://chatgpt.com/", "github": "https://github.com/",
         "myntra": "https://www.myntra.com/", "ajio": "https://www.ajio.com/", "nykaa": "https://www.nykaa.com/",
         "meesho": "https://www.meesho.com/", "bigbasket": "https://www.bigbasket.com/", "makemytrip": "https://www.makemytrip.com/",
         "rapido": "https://www.rapido.bike/", "spotify": "https://open.spotify.com/", "wikipedia": "https://www.wikipedia.org/",
         "jiosaavn": "https://www.jiosaavn.com/", "olacabs": "https://book.olacabs.com/"}
# Sites with their own script in the extension (or nothing to do beyond opening): the helper is not needed there.
SCRIPTED = {"swiggy", "zomato", "blinkit", "zepto", "flipkart", "uber", "redbus", "irctc", "bookmyshow", "youtube",
            "maps", "googlemaps", "gmail"}


# Search pages, so the helper (or the user) starts from the results instead of the home page
SEARCH_URLS = {
    "myntra": lambda q: "https://www.myntra.com/" + re.sub(r"[^a-z0-9]+", "-", q.lower()).strip("-"),
    "nykaa": lambda q: "https://www.nykaa.com/search/result/?" + urlencode({"q": q}),
    "meesho": lambda q: "https://www.meesho.com/search?" + urlencode({"q": q}),
    "ajio": lambda q: "https://www.ajio.com/search/?" + urlencode({"text": q}),
    "amazon": lambda q: handoff.amazon(q),
    "spotify": lambda q: "https://open.spotify.com/search/" + quote(q),
    "jiosaavn": lambda q: "https://www.jiosaavn.com/search/" + quote(q),
    "wikipedia": lambda q: "https://en.wikipedia.org/w/index.php?" + urlencode({"search": q}),
    "bigbasket": lambda q: "https://www.bigbasket.com/ps/?" + urlencode({"q": q}),
}


def _query(s: dict) -> str:
    items = [i["name"] for i in s.get("items") or [] if i.get("name")]
    return s.get("media_query") or (items[0] if items else "")


def named_site(text: str) -> tuple[str, str] | None:
    """(site key, start URL) for a website named in what was said: a known site, or a spoken domain ("abc.com")."""
    t = (text or "").lower()
    dom = re.search(r"\b([a-z0-9-]{2,}\.(?:com|in|org|co\.in|net|io|app|ai|bike))\b", t)
    if dom:
        return dom.group(1).split(".")[0], "https://" + (dom.group(1) if dom.group(1).count(".") > 1 else "www." + dom.group(1)) + "/"
    words = re.sub(r"[^a-z ]", " ", t).split()
    joined = {w for w in words} | {a + b for a, b in zip(words, words[1:])}     # "book my show", "make my trip"
    for key in SITES:
        if key in joined or (key + "s") in joined:
            return key, SITES[key]
    return None


def agent_task(goal: str, site: str, url: str, continue_id: str | None = None) -> dict:
    """A task for the any-website helper (Gemini on the server picks each step; the extension does it)."""
    t = {"kind": "browser", "site": site, "action": "agent", "stage": "agent", "url": url, "goal": goal, "final": None,
         "summary": f"any-website helper: {goal[:60]}"}
    if continue_id:
        t["continue_id"] = continue_id
    return t


def open_site(app: str | None, action: str | None = None) -> dict | None:
    """A browser task that opens a named website's home page, or None if the app isn't a known website."""
    key = re.sub(r"[^a-z]", "", (app or "").lower())
    if key not in SITES or (action or "open").lower() not in ("open", "start", "on", ""):
        return None
    name = (app or key).strip()
    return {"kind": "browser", "site": key, "action": "open", "final": None, "simple": True, "url": SITES[key],
            "summary": f"open {name}"}


def is_final_button(site: str, text: str) -> bool:
    """True if a button's text is the booking/payment step for that site (used by tests and the vision check)."""
    pat = FINAL_BUTTONS.get(site)
    return bool(pat and re.search(pat, text or "", re.I))
