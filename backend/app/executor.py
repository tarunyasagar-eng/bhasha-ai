"""Action executor: turns a confirmed intent frame into a real, persisted result.

The transit, ride and delivery services below are self-contained demo services
(a hackathon cannot book a real BMTC ticket), but they behave like the real
thing: they issue IDs, compute fares, generate a scannable QR ticket, move
orders through statuses over time, and can be queried or cancelled later by
voice. Reminders and navigation are real device actions carried out by the
frontend (browser notification / Google Maps).
"""
import hashlib
import random
import string
from datetime import datetime, timedelta, timezone

import segno

from app import db, handoff

IST = timezone(timedelta(hours=5, minutes=30))

# Actions that spend money or change a booking always need an explicit "yes".
# Messages are sent on the user's behalf, so they are confirmed too.
NEEDS_CONFIRMATION = {"BOOK_TRANSIT_TICKET", "BOOK_RIDE", "ORDER_DELIVERY", "CANCEL_BOOKING", "SHOP_ONLINE",
                      "BOOK_MOVIE", "SEND_MESSAGE"}

MENU = {  # hyperlocal store catalogue, price in INR
    "biryani": 220, "chicken biryani": 240, "veg biryani": 180, "dosa": 80, "masala dosa": 90,
    "idli": 50, "vada": 40, "coffee": 30, "filter coffee": 35, "tea": 20, "chai": 20,
    "pizza": 299, "burger": 149, "milk": 30, "bread": 45, "eggs": 72, "rice": 65,
    "curd": 40, "water": 20, "paneer": 90, "samosa": 25,
}


def _now():
    return datetime.now(IST)


def _id(prefix):
    return prefix + "-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))


def _distance_km(a: str, b: str) -> float:
    """Deterministic pseudo-distance so the same route always costs the same."""
    h = int(hashlib.md5(f"{a.lower().strip()}|{b.lower().strip()}".encode()).hexdigest(), 16)
    return round(3 + (h % 2200) / 100, 1)  # 3.0 - 25.0 km


def _when(iso: str | None):
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso)
        return dt if dt.tzinfo else dt.replace(tzinfo=IST)
    except ValueError:
        return None


# ------------------------------------------------------------------ services

def book_transit_ticket(s):
    mode = (s.get("transit_mode") or "bus").lower()
    pax = max(1, int(s.get("passengers") or 1))
    km = _distance_km(s["from_location"], s["to_location"])
    per = round(10 + km * 1.6) if mode == "metro" else round(5 + km * 1.2) if mode == "bus" else round(15 + km * 0.8)
    tid = _id("TKT")
    when = _when(s.get("travel_datetime")) or _now()
    qr_payload = f"VOXNOVA|{tid}|{mode}|{s['from_location']}>{s['to_location']}|{pax}pax|{when:%Y-%m-%d %H:%M}"
    return {
        "id": tid, "kind": "transit_ticket", "status": "confirmed", "created_at": _now().isoformat(),
        "mode": mode, "from": s["from_location"], "to": s["to_location"], "passengers": pax,
        "distance_km": km, "fare_per_person": per, "total_fare": per * pax,
        "valid_from": when.isoformat(), "valid_until": (when + timedelta(hours=3)).isoformat(),
        "qr_svg": segno.make(qr_payload, error="m").svg_inline(scale=4, dark="#0b1020", light="#ffffff"),
    }


def book_ride(s):
    vt = (s.get("vehicle_type") or "auto").lower()
    km = _distance_km(s["from_location"], s["to_location"])
    base, per_km = {"auto": (30, 15), "bike": (20, 8), "cab": (60, 20)}.get(vt, (30, 15))
    pickup = _when(s.get("travel_datetime"))
    driver = random.choice(["Ramesh K", "Manjunath S", "Imran P", "Suresh R", "Lakshmi D"])
    return {
        "id": _id("RIDE"), "kind": "ride", "status": "scheduled" if pickup and pickup > _now() + timedelta(minutes=15) else "driver_assigned",
        "created_at": _now().isoformat(), "vehicle_type": vt, "from": s["from_location"], "to": s["to_location"],
        "distance_km": km, "fare_estimate": round(base + km * per_km), "pickup_time": (pickup or _now()).isoformat(),
        "driver": driver, "vehicle_no": f"KA-{random.randint(1, 60):02d}-{random.choice('ABCDEFGHJK')}{random.choice('ABCDEFGHJK')}-{random.randint(1000, 9999)}",
        "eta_min": random.randint(3, 9),
    }


def order_delivery(s):
    lines = []
    for it in s.get("items") or []:
        name = it["name"].strip().lower()
        price = MENU.get(name) or next((p for k, p in MENU.items() if k in name or name in k), 100)
        qty = max(1, int(it.get("quantity") or 1))
        lines.append({"name": it["name"], "quantity": qty, "unit_price": price, "amount": price * qty})
    subtotal = sum(l["amount"] for l in lines)
    fee = 0 if subtotal >= 299 else 25
    return {
        "id": _id("ORD"), "kind": "delivery_order", "status": "placed", "created_at": _now().isoformat(),
        "items": lines, "subtotal": subtotal, "delivery_fee": fee, "total": subtotal + fee,
        "address": s.get("delivery_address") or "Saved home address", "eta_min": random.randint(18, 35),
        "payment": "Cash on delivery",
    }


def set_reminder(s):
    when = _when(s.get("reminder_datetime")) or (_now() + timedelta(minutes=5))
    return {"id": _id("REM"), "kind": "reminder", "status": "scheduled", "created_at": _now().isoformat(),
            "text": s["reminder_text"], "remind_at": when.isoformat()}


def navigate(s):
    dest = s["to_location"]
    origin = s.get("from_location")
    mode = {"metro": "transit", "bus": "transit", "train": "transit"}.get((s.get("transit_mode") or "").lower(), "driving")
    url = handoff.maps_directions(dest, origin, mode, navigate=True)
    return {"id": _id("NAV"), "kind": "navigation", "status": "opened", "created_at": _now().isoformat(),
            "to": dest, "from": origin, "maps_url": url}


# --------------------------------------------------------------- live status

def refresh_status(b: dict) -> dict:
    """Advance demo bookings through realistic states based on elapsed time."""
    if not b or b["status"] == "cancelled":
        return b
    age_min = (_now() - datetime.fromisoformat(b["created_at"])).total_seconds() / 60
    new = b["status"]
    if b["kind"] == "delivery_order":
        new = "delivered" if age_min > 8 else "out_for_delivery" if age_min > 3 else "preparing" if age_min > 1 else "placed"
    elif b["kind"] == "ride" and b["status"] != "scheduled":
        new = "completed" if age_min > 25 else "on_trip" if age_min > 6 else "driver_assigned"
    elif b["kind"] == "transit_ticket" and _now() > datetime.fromisoformat(b["valid_until"]):
        new = "expired"
    if new != b["status"]:
        b["status"] = new
        db.save_booking(b)
    return b


def check_status(s):
    ref = s.get("reference_id")
    # "where is my order/ride/ticket" means a booking, not a reminder or a map link
    b = db.get_booking(ref) if ref else db.latest_booking(exclude_kinds=("reminder", "navigation"))
    if not b:
        return {"kind": "status", "status": "not_found", "message": "No bookings found yet."}
    return {"kind": "status", "status": "found", "booking": refresh_status(b)}


def cancel_booking(s):
    ref = s.get("reference_id")
    b = db.get_booking(ref) if ref else db.latest_booking(active_only=True, exclude_kinds=("navigation",))
    if not b:
        return {"kind": "cancellation", "status": "not_found", "message": "Nothing active to cancel."}
    b = refresh_status(b)
    if b["status"] in ("delivered", "completed", "expired"):
        return {"kind": "cancellation", "status": "too_late", "booking": b}
    b["status"] = "cancelled"
    db.save_booking(b)
    return {"kind": "cancellation", "status": "cancelled", "booking": b}


def _handoff_only(kind):
    """New request types: the web app opens the real app pre-filled; the desktop app carries them out."""
    def run(s):
        r = {"id": _id({"shopping": "SHOP", "movie": "MOV", "message": "MSG", "media": "PLAY", "device": "DEV"}[kind]),
             "kind": kind, "status": "ready", "created_at": _now().isoformat(),
             "slots": {k: v for k, v in s.items() if v not in (None, [], "")}}
        r["handoff"] = handoff.links({"shopping": "SHOP_ONLINE", "movie": "BOOK_MOVIE", "message": "SEND_MESSAGE",
                                      "media": "PLAY_MEDIA", "device": "DEVICE_CONTROL"}[kind], s, r)
        return r
    return run


HANDLERS = {
    "BOOK_TRANSIT_TICKET": book_transit_ticket, "BOOK_RIDE": book_ride, "ORDER_DELIVERY": order_delivery,
    "SET_REMINDER": set_reminder, "NAVIGATE": navigate, "CHECK_STATUS": check_status,
    "CANCEL_BOOKING": cancel_booking, "SHOP_ONLINE": _handoff_only("shopping"), "BOOK_MOVIE": _handoff_only("movie"),
    "SEND_MESSAGE": _handoff_only("message"), "PLAY_MEDIA": _handoff_only("media"),
    "DEVICE_CONTROL": _handoff_only("device"),
}


def execute(intent: str, slots: dict) -> dict:
    result = HANDLERS[intent](slots)
    if result.get("id"):
        result["handoff"] = handoff.links(intent, slots, result)   # open the real app, pre-filled
        db.save_booking(result)
    return result


def summarise(intent: str, slots: dict) -> str:
    """Plain-English action preview shown on the confirmation card."""
    s = slots
    if intent == "BOOK_TRANSIT_TICKET":
        pax = s.get("passengers") or 1
        km = _distance_km(s["from_location"], s["to_location"])
        mode = s.get("transit_mode") or "bus"
        per = round(10 + km * 1.6) if mode == "metro" else round(5 + km * 1.2) if mode == "bus" else round(15 + km * 0.8)
        return f"{mode.title()} ticket {s['from_location']} → {s['to_location']}, {pax} passenger(s), ₹{per * pax}"
    if intent == "BOOK_RIDE":
        return f"{(s.get('vehicle_type') or 'auto').title()} from {s['from_location']} to {s['to_location']}"
    if intent == "ORDER_DELIVERY":
        return "Order " + ", ".join(f"{i['quantity']}× {i['name']}" for i in s.get("items") or [])
    if intent == "CANCEL_BOOKING":
        return f"Cancel booking {s.get('reference_id') or '(most recent active)'}"
    if intent == "SET_REMINDER":
        return f"Remind '{s.get('reminder_text')}' at {s.get('reminder_datetime')}"
    if intent == "NAVIGATE":
        return f"Directions to {s.get('to_location')}"
    if intent == "SHOP_ONLINE":
        where = (s.get("app") or "amazon").title()
        return f"Find {', '.join(i['name'] for i in s.get('items') or [])} on {where} and add to cart"
    if intent == "BOOK_MOVIE":
        extra = f", {s['passengers']} ticket(s)" if s.get("passengers") else ""
        if not s.get("movie"):
            return "Movies showing now on BookMyShow"
        return f"Tickets for {s.get('movie')}{extra} on BookMyShow"
    if intent == "SEND_MESSAGE":
        return f"WhatsApp {s.get('contact')}: \"{s.get('message_text')}\""
    return intent
