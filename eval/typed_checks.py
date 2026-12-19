"""Hand-written, everyday requests (not from the training templates) to check the understanding step end to end.

    backend\\venv\\Scripts\\python eval\\typed_checks.py

Each case: text, expected intent, and the slot values that must come out. Prints the misses and a score.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import nlu_local  # noqa: E402

CASES = [
    # Kannada / Kanglish
    ("Jayanagar inda Koramangala ge ondu auto beku", "BOOK_RIDE", {"from_location": "Jayanagar", "to_location": "Koramangala", "vehicle_type": "auto"}),
    ("Hebbal ge hogbeku cab book maadi", "BOOK_RIDE", {"to_location": "Hebbal", "vehicle_type": "cab"}),
    ("Majestic inda Whitefield ge eradu bus ticket kodi", "BOOK_TRANSIT_TICKET", {"from_location": "Majestic", "to_location": "Whitefield", "passengers": 2}),
    ("Indiranagar inda MG Road ge metro ticket beku", "BOOK_TRANSIT_TICKET", {"from_location": "Indiranagar", "to_location": "MG Road", "transit_mode": "metro"}),
    ("eradu masala dosa mattu ondu filter coffee order maadi", "ORDER_DELIVERY", {"items": ["masala dosa", "filter coffee"]}),
    ("swiggy alli ondu chicken biryani order maadi", "ORDER_DELIVERY", {"items": ["chicken biryani"], "app": "swiggy"}),
    ("blinkit alli eradu packet haalu tharisi", "ORDER_DELIVERY", {"items": ["milk"]}),
    ("naale beligge 6 gantege gym ge hogoke nenapisu", "SET_REMINDER", {}),
    ("Lalbagh ge hege hogodu", "NAVIGATE", {"to_location": "Lalbagh"}),
    ("nanna order elli bandide", "CHECK_STATUS", {}),
    ("auto cancel maadi beda", "CANCEL_BOOKING", {}),
    ("youtube alli kannada songs haaki", "PLAY_MEDIA", {}),
    ("volume swalpa jaasti maadi", "DEVICE_CONTROL", {"setting": "volume", "device_action": "up"}),
    ("kantara movie ge eradu ticket book maadi", "BOOK_MOVIE", {"movie": "Kantara"}),
    # Hindi / Hinglish
    ("Connaught Place se Saket tak ek cab book karo", "BOOK_RIDE", {"from_location": "Connaught Place", "to_location": "Saket", "vehicle_type": "cab"}),
    ("mujhe airport jaana hai taxi bulao", "BOOK_RIDE", {"to_location": "Airport"}),
    ("Rajiv Chowk se Noida ke liye do metro ticket chahiye", "BOOK_TRANSIT_TICKET", {"from_location": "Rajiv Chowk", "to_location": "Noida", "passengers": 2}),
    ("do samose aur ek chai mangwa do", "ORDER_DELIVERY", {"items": ["samosa", "chai"]}),
    ("zomato se ek paneer butter masala order karo", "ORDER_DELIVERY", {"app": "zomato"}),
    ("kal subah 8 baje mujhe dawai lene ki yaad dilana", "SET_REMINDER", {}),
    ("India Gate ka rasta batao", "NAVIGATE", {"to_location": "India Gate"}),
    ("meri booking ka status kya hai", "CHECK_STATUS", {}),
    ("cab cancel kar do", "CANCEL_BOOKING", {}),
    ("amazon pe phone charger dhundho", "SHOP_ONLINE", {"app": "amazon"}),
    ("whatsapp pe rahul ko bolo main 10 minute mein aa raha hoon", "SEND_MESSAGE", {"contact": "rahul"}),
    ("brightness kam karo", "DEVICE_CONTROL", {"setting": "brightness", "device_action": "down"}),
    ("arijit singh ke gaane chalao", "PLAY_MEDIA", {}),
    # Telugu / Tenglish
    ("Ameerpet nunchi Gachibowli ki bike book cheyyi", "BOOK_RIDE", {"from_location": "Ameerpet", "to_location": "Gachibowli", "vehicle_type": "bike"}),
    ("Secunderabad nunchi Hitech City ki rendu metro tickets kavali", "BOOK_TRANSIT_TICKET", {"from_location": "Secunderabad", "to_location": "Hitech City", "passengers": 2}),
    ("oka chicken biryani order cheyyi", "ORDER_DELIVERY", {"items": ["chicken biryani"]}),
    ("repu udayam 7 ki meeting gurinchi gurtu cheyyi", "SET_REMINDER", {}),
    ("Charminar ki route chupinchu", "NAVIGATE", {"to_location": "Charminar"}),
    ("na ride ekkada undi", "CHECK_STATUS", {}),
    ("booking cancel cheyyi", "CANCEL_BOOKING", {}),
    ("flipkart lo headphones chudu", "SHOP_ONLINE", {"app": "flipkart"}),
    ("amma ki whatsapp lo nenu vastunna ani message pampu", "SEND_MESSAGE", {"contact": "amma"}),
    ("wifi on cheyyi", "DEVICE_CONTROL", {"setting": "wifi", "device_action": "on"}),
    ("pushpa movie tickets book cheyyi", "BOOK_MOVIE", {"movie": "Pushpa"}),
    # English
    ("book an auto from Koramangala to HSR Layout", "BOOK_RIDE", {"from_location": "Koramangala", "to_location": "HSR Layout", "vehicle_type": "auto"}),
    ("I need three bus tickets from Majestic to Mysore Road", "BOOK_TRANSIT_TICKET", {"passengers": 3}),
    ("order two idlis and one vada", "ORDER_DELIVERY", {"items": ["idli", "vada"]}),
    ("remind me to call mom at 9 pm", "SET_REMINDER", {}),
    ("how do I get to Cubbon Park", "NAVIGATE", {"to_location": "Cubbon Park"}),
    ("where is my cab", "CHECK_STATUS", {}),
    ("cancel my last booking", "CANCEL_BOOKING", {}),
    ("play lofi music on youtube", "PLAY_MEDIA", {}),
    ("mute the volume", "DEVICE_CONTROL", {"setting": "volume"}),
    ("open notepad", "DEVICE_CONTROL", {"app": "notepad"}),
    # Harder: native script, fillers, word order, politeness, speech-model spellings
    ("ಜಯನಗರದಿಂದ ಕೋರಮಂಗಲಕ್ಕೆ ಒಂದು ಆಟೋ ಬುಕ್ ಮಾಡಿ", "BOOK_RIDE", {"vehicle_type": "auto"}),
    ("ಮೆಜೆಸ್ಟಿಕ್ ಇಂದ ವೈಟ್‌ಫೀಲ್ಡ್ ಗೆ ಮೂರು ಬಸ್ ಟಿಕೆಟ್ ಬೇಕು", "BOOK_TRANSIT_TICKET", {"passengers": 3}),
    ("ఒక మసాలా దోశ ఆర్డర్ చేయండి", "ORDER_DELIVERY", {"items": ["dosa"]}),
    ("అమీర్‌పేట్ నుంచి కూకట్‌పల్లి కి క్యాబ్ బుక్ చేయి", "BOOK_RIDE", {"vehicle_type": "cab"}),
    ("मुझे कल सुबह सात बजे उठने के लिए याद दिलाना", "SET_REMINDER", {}),
    ("दो चाय और एक समोसा मंगवा दो", "ORDER_DELIVERY", {"items": ["chai", "samosa"]}),
    ("umm actually Koramangala ge ondu cab beku Indiranagar inda", "BOOK_RIDE", {"to_location": "Koramangala", "from_location": "Indiranagar", "vehicle_type": "cab"}),
    ("please can you book a cab to the airport from Whitefield", "BOOK_RIDE", {"to_location": "Airport", "from_location": "Whitefield", "vehicle_type": "cab"}),
    ("bhaiya ek auto chahiye Saket se Hauz Khas", "BOOK_RIDE", {"vehicle_type": "auto"}),
    ("kyab buk madi Banashankari inda Jayanagar ge", "BOOK_RIDE", {"vehicle_type": "cab", "from_location": "Banashankari", "to_location": "Jayanagar"}),
    ("ondu tikket beku metro alli Majestic ge", "BOOK_TRANSIT_TICKET", {"to_location": "Majestic", "transit_mode": "metro"}),
    ("nange hasivagide ondu pizza order maadi", "ORDER_DELIVERY", {"items": ["pizza"]}),
    ("bhook lagi hai biryani mangao", "ORDER_DELIVERY", {"items": ["biryani"]}),
    ("aakali ga undi oka biryani pampinchu", "ORDER_DELIVERY", {"items": ["biryani"]}),
    ("naale office ge hogbeku 9 gantege cab book maadi", "BOOK_RIDE", {"vehicle_type": "cab"}),
    ("ivattu sanje 5 gantege amma ge call maadoke nenapisu", "SET_REMINDER", {}),
    ("where is my food order", "CHECK_STATUS", {}),
    ("order cancel karo please jaldi", "CANCEL_BOOKING", {}),
    ("Metro station ki ela vellali", "NAVIGATE", {}),
    ("haadu haaki youtube alli", "PLAY_MEDIA", {}),
    ("screen brightness full maadi", "DEVICE_CONTROL", {"setting": "brightness", "device_action": "up"}),
    ("bluetooth off karo", "DEVICE_CONTROL", {"setting": "bluetooth", "device_action": "off"}),
    ("flipkart nalli ondu shoes nodi", "SHOP_ONLINE", {"app": "flipkart"}),
    ("ravi ge whatsapp maadi naanu late aagtini anta", "SEND_MESSAGE", {"contact": "ravi"}),
    ("salaar movie ki rendu tickets", "BOOK_MOVIE", {"movie": "Salaar"}),
    ("Koti to Shamshabad bus ticket ek", "BOOK_TRANSIT_TICKET", {"from_location": "Koti", "to_location": "Shamshabad"}),
    ("I want to go to Charminar book an auto", "BOOK_RIDE", {"to_location": "Charminar", "vehicle_type": "auto"}),
    ("set a reminder for tomorrow 7 am to buy vegetables", "SET_REMINDER", {}),
    ("get me three coffees", "ORDER_DELIVERY", {"items": ["coffee"]}),
    ("show me the way to Silk Board", "NAVIGATE", {"to_location": "Silk Board"}),
    # Not tasks: must not become one
    ("namaskara hegiddira", None, {}),
    ("aaj ka match kaun jeeta", None, {}),
    ("ee roju weather ela undi", None, {}),
    ("hello how are you", None, {}),
    ("what is the weather today", None, {}),
    ("tell me a joke", None, {}),
]


def check(intent, slots, want_intent, want):
    misses = []
    if want_intent is None:
        if intent not in ("UNKNOWN",):
            misses.append(f"intent {intent} (should not be a task)")
        return misses
    if intent != want_intent:
        misses.append(f"intent {intent}")
    for k, v in want.items():
        got = slots.get(k)
        if k == "items":
            names = [i["name"].lower() for i in got or []]
            for name in v:
                if not any(name in n or n in name for n in names):
                    misses.append(f"item {name!r} (got {names})")
        elif str(got or "").lower() != str(v).lower():
            misses.append(f"{k}={got!r} (want {v!r})")
    return misses


def main():
    now = datetime(2026, 12, 20, 10, 0)
    ok_intent = ok_all = 0
    for text, want_intent, want in CASES:
        f = nlu_local.understand(text, None, now, None)
        misses = check(f["intent"], f["slots"], want_intent, want)
        ok_intent += not any(m.startswith("intent") for m in misses)
        ok_all += not misses
        if misses:
            print(f"MISS  {text}\n      -> {'; '.join(misses)}")
    n = len(CASES)
    print(f"\nright request: {ok_intent}/{n} = {ok_intent / n:.0%}   fully right (request + details): {ok_all}/{n} = {ok_all / n:.0%}")


if __name__ == "__main__":
    main()
