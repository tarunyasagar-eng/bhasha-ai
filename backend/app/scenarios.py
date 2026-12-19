"""Scenario cards for recording the evaluation test set.

A card describes a situation ("you need 2 metro tickets from Majestic to Whitefield tomorrow at 9") and the
speaker says it their own way, in their language mixed with English. The card's `spec` is the gold label; it is
resolved into the exact slot values (dates become ISO times) at the moment the clip is recorded.

Cards are deterministic: the same ids always mean the same scenario. Print them with `python eval/make_cards.py`.
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

LANG_LABEL = {"kn": "Kannada", "te": "Telugu", "hi": "Hindi"}

CITY = {  # places the app knows, by where each language is mostly spoken
    "kn": ["Majestic", "Whitefield", "Koramangala", "Indiranagar", "Jayanagar", "MG Road", "Electronic City",
           "Hebbal", "Marathahalli", "Yeshwanthpur", "Silk Board", "Banashankari", "Malleshwaram", "HSR Layout",
           "Airport", "Rajajinagar", "KR Puram", "Kengeri"],
    "te": ["Charminar", "Kukatpally", "Hitech City", "Ameerpet", "Gachibowli", "Secunderabad", "Banjara Hills",
           "Madhapur", "Dilsukhnagar", "Begumpet", "Uppal", "Miyapur", "LB Nagar", "Jubilee Hills", "Koti",
           "Mehdipatnam", "Kondapur", "Shamshabad"],
    "hi": ["Connaught Place", "Noida", "Rajiv Chowk", "Karol Bagh", "Saket", "Dwarka", "Lajpat Nagar",
           "Hauz Khas", "Chandni Chowk", "Gurgaon", "Kashmere Gate", "New Delhi Station", "Cyber City",
           "Noida Sector 18", "Hitech City", "Gachibowli", "Ameerpet", "Secunderabad"],
}
FOOD = {
    "kn": ["masala dosa", "idli", "vada", "filter coffee", "bisi bele bath", "set dosa", "kesari bath", "ragi mudde"],
    "te": ["biryani", "pesarattu", "idli", "chai", "upma", "dosa", "haleem", "gongura chicken"],
    "hi": ["samosa", "chai", "paneer butter masala", "butter naan", "chole bhature", "aloo paratha", "lassi", "biryani"],
}
GROCERY = ["milk", "bread", "eggs", "rice", "onions", "tomatoes", "curd", "atta"]
REMIND = ["call amma", "take medicine", "pay the electricity bill", "attend the team meeting", "water the plants",
          "submit the assignment", "buy vegetables", "book the train ticket"]
NUM = {1: "1", 2: "2", 3: "3", 4: "4"}


def _t(h, m=0):
    return f"{h:02d}:{m:02d}"


def _say_time(hm: str) -> str:
    h, m = map(int, hm.split(":"))
    ap = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {ap}" if m else f"{h12} {ap}"


def _day_word(day):
    return {"today": "today", "tomorrow": "tomorrow", "day_after": "the day after tomorrow"}[day]


def _cards_for(lang: str) -> list[dict]:
    rng = random.Random(f"voxnova-{lang}")
    places = CITY[lang]
    pick2 = lambda: rng.sample(places, 2)
    cards = []

    def add(intent, text, spec=None):
        cards.append({"id": f"{lang}-{len(cards) + 1:02d}", "lang": lang, "intent": intent, "text": text,
                      "spec": spec or {}})

    # metro / bus tickets (9)
    for i in range(9):
        a, b = pick2()
        mode = "metro" if i % 3 != 2 else "bus"
        pax = [1, 2, 2, 3, 4, 1, 2, 3, 1][i]
        spec = {"from_location": a, "to_location": b, "transit_mode": mode}
        text = f"You need {'a' if pax == 1 else pax} {mode} ticket{'s' if pax > 1 else ''} from {a} to {b}"
        if pax > 1:
            spec["passengers"] = pax
        if i % 3 == 0:
            day, hm = rng.choice(["tomorrow", "today", "day_after"]), _t(rng.choice([7, 8, 9, 10, 17, 18, 19]), rng.choice([0, 30]))
            spec["travel_datetime"] = {"day": day, "time": hm}
            text += f", {_day_word(day)} at {_say_time(hm)}"
        add("BOOK_TRANSIT_TICKET", text + ".", spec)

    # rides (9)
    for i in range(9):
        a, b = pick2()
        veh = ["auto", "cab", "bike", "cab", "auto", "auto", "cab", "bike", "cab"][i]
        spec = {"from_location": a, "to_location": b, "vehicle_type": veh}
        text = f"Book {'an' if veh == 'auto' else 'a'} {veh} from {a} to {b}"
        if i in (2, 6):
            hm = _t(rng.choice([6, 7, 8, 20, 21]), rng.choice([0, 30]))
            spec["travel_datetime"] = {"day": "tomorrow", "time": hm}
            text += f" for tomorrow {_say_time(hm)}"
        elif i in (1, 4):
            spec["travel_datetime"] = {"day": "now"}
            text += ", right now"
        if i == 8:  # destination only: the app should ask where from
            spec = {"to_location": b, "vehicle_type": veh}
            text = f"Book a {veh} to {b} (don't say where you are starting from)"
        add("BOOK_RIDE", text + ".", spec)

    # delivery (8)
    for i in range(8):
        menu = GROCERY if i in (3, 7) else FOOD[lang]
        n = 1 if i in (0, 5) else 2
        chosen = rng.sample(menu, n)
        qty = [rng.choice([1, 2, 2, 3]) for _ in chosen]
        items = ", ".join(f"{q} {c}" for q, c in zip(qty, chosen))
        spec = {"items": [{"name": c, "quantity": q} for q, c in zip(qty, chosen)]}
        text = f"Order {' and '.join(f'{q} {c}' for q, c in zip(qty, chosen))}"
        if i in (2, 6):
            spec["delivery_address"] = "Home"
            text += ", delivered home"
        add("ORDER_DELIVERY", text + ".", spec)
        del items

    # reminders (5)
    for i in range(5):
        what = rng.choice(REMIND)
        day = ["today", "tomorrow", "today", "tomorrow", "day_after"][i]
        hm = _t(rng.choice([6, 7, 9, 11, 14, 16, 18, 20, 21]), rng.choice([0, 0, 30]))
        add("SET_REMINDER", f"Ask for a reminder to {what}, {_day_word(day)} at {_say_time(hm)}.",
            {"reminder_text": what, "reminder_datetime": {"day": day, "time": hm}})

    # navigation (3)
    for b in rng.sample(places, 3):
        add("NAVIGATE", f"Ask for directions to {b}.", {"to_location": b})

    # status / cancel (2 + 2)
    add("CHECK_STATUS", "Ask where your food order is / when it will arrive.")
    add("CHECK_STATUS", "Ask for the status of your ticket or ride booking.")
    add("CANCEL_BOOKING", "Ask to cancel the booking you just made.")
    add("CANCEL_BOOKING", "Say you don't want the cab any more, cancel it.")

    # short replies in a conversation (affirm, deny, inform)
    add("AFFIRM", "The assistant asked \"Shall I confirm?\". Say YES, in a short casual way.")
    add("DENY", "The assistant asked \"Shall I confirm?\". Say NO, don't book it.")
    add("INFORM", "The assistant asked \"How many people?\". Answer only: 3 people.", {"passengers": 3})
    add("INFORM", f"The assistant asked \"Where are you starting from?\". Answer only: {places[0]}.",
        {"from_location": places[0]})

    # not a command: the app must not act
    add("SMALLTALK", "Greet the assistant or thank it, like you'd chat with a friend.")
    add("UNKNOWN", "Say something unrelated: talk about the weather, a cricket match or a movie.")
    return cards


CARDS: list[dict] = [c for lang in ("kn", "te", "hi") for c in _cards_for(lang)]
BY_ID = {c["id"]: c for c in CARDS}


def _resolve_dt(v: dict, now: datetime) -> str:
    if v.get("day") == "now":
        return now.astimezone(IST).replace(second=0, microsecond=0).isoformat(timespec="minutes")
    h, m = map(int, v["time"].split(":"))
    days = {"today": 0, "tomorrow": 1, "day_after": 2}.get(v.get("day") or "today", 0)
    d = (now + timedelta(days=days)).date()
    return datetime(d.year, d.month, d.day, h, m, tzinfo=IST).isoformat(timespec="minutes")


def parse_items(text: str) -> list[dict]:
    """'2 masala dosa, 1 filter coffee' -> [{'name': 'masala dosa', 'quantity': 2}, ...]"""
    out = []
    for part in re.split(r",|\band\b", text or ""):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"(\d+)\s*x?\s+(.+)", part)
        out.append({"name": m.group(2).strip(), "quantity": int(m.group(1))} if m else {"name": part, "quantity": 1})
    return out


def resolve(spec: dict, now: datetime) -> dict:
    """Card spec (or the speaker's edited spec) -> gold slots in the app's format, dates relative to `now`."""
    gold = {}
    for k, v in (spec or {}).items():
        if v in (None, "", []):
            continue
        if k.endswith("_datetime"):
            if isinstance(v, dict) and (v.get("time") or v.get("day") == "now"):
                gold[k] = _resolve_dt(v, now)
        elif k == "items":
            gold[k] = parse_items(v) if isinstance(v, str) else v
        elif k == "passengers":
            gold[k] = int(v)
        else:
            gold[k] = str(v).strip()
    return gold


def public(card: dict) -> dict:
    """What the phone page shows: the situation plus an editable copy of the labels."""
    spec = dict(card["spec"])
    if "items" in spec:
        spec["items"] = ", ".join(f"{i['quantity']} {i['name']}" for i in spec["items"])
    return {"id": card["id"], "lang": card["lang"], "language": LANG_LABEL[card["lang"]], "intent": card["intent"],
            "text": card["text"], "spec": spec}
