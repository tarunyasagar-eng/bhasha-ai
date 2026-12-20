"""Hand an understood request to the real app, pre-filled ("open in Uber", "open in Swiggy", ...).

The user still taps the final Book / Pay / Save button in that app, so nothing is booked or paid without them seeing
it. Every link format here is documented or was checked by hand on 2026-12-19:

* Uber universal link (developer.uber.com, rides deep links): https://m.uber.com/looking?pickup=<json>&drop[0]=<json>
  with Location JSON {latitude, longitude, addressLine1, addressLine2}. Needs coordinates, so only for places in
  places_geo.json (OpenStreetMap). Without a pickup, Uber starts from the rider's current location.
* Google Maps URLs (developers.google.com/maps/documentation/urls): /maps/dir/?api=1 with origin, destination,
  travelmode (driving | walking | bicycling | two-wheeler | transit) and dir_action=navigate; /maps/search/?api=1&query=.
* Swiggy search page https://www.swiggy.com/search?query=<dish> (checked by hand; no official deep-link docs).
* Google Calendar event template (widely used, not in Google's docs) and a standard iCalendar (.ics) file with an
  alarm, served by /api/reminder.ics, which any phone calendar can import.
Ola documents deep links only with a partner token, and Zomato dish pages exist only for popular dishes, so neither
is used (yet).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlencode

GEO_FILE = Path(__file__).with_name("places_geo.json")
IST = timezone(timedelta(hours=5, minutes=30))


@lru_cache(maxsize=1)
def _geo() -> dict:
    try:
        return json.loads(GEO_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def coords(place: str | None) -> dict | None:
    return _geo().get(place or "")


def _maps_place(name: str) -> str:
    """Text Google Maps searches for: the place plus its city when we know it (avoids a 'Koti' in another state)."""
    g = coords(name)
    return f"{name}, {g['city']}" if g and g["city"].lower() not in name.lower() else name


def maps_directions(dest: str, origin: str | None = None, mode: str = "driving", navigate: bool = False) -> str:
    q = {"api": "1", "destination": _maps_place(dest), "travelmode": mode}
    if origin and origin != "Current location":            # no origin: Maps starts from where the user is
        q["origin"] = _maps_place(origin)
    if navigate:
        q["dir_action"] = "navigate"
    return "https://www.google.com/maps/dir/?" + urlencode(q)


def uber(dest: str, origin: str | None = None) -> str | None:
    d = coords(dest)
    if not d:
        return None
    loc = lambda name, g: json.dumps({"latitude": g["lat"], "longitude": g["lng"], "addressLine1": name,
                                      "addressLine2": g["address"]}, separators=(",", ":"))
    q = {"drop[0]": loc(dest, d)}
    o = coords(origin) if origin != "Current location" else None   # no pickup: Uber uses the user's location
    if o:
        q = {"pickup": loc(origin, o), **q}
    return "https://m.uber.com/looking?" + urlencode(q, quote_via=quote)


def swiggy(dish: str) -> str:
    return "https://www.swiggy.com/search?" + urlencode({"query": dish}, quote_via=quote)


def maps_search(query: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": query})


def _gcal_time(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def google_calendar(text: str, at: datetime) -> str:
    q = {"action": "TEMPLATE", "text": text, "dates": f"{_gcal_time(at)}/{_gcal_time(at + timedelta(minutes=15))}",
         "ctz": "Asia/Kolkata", "details": "Reminder set by voice with BHASHA AI"}
    return "https://calendar.google.com/calendar/render?" + urlencode(q)


def ics_url(text: str, at: datetime) -> str:
    return "/api/reminder.ics?" + urlencode({"text": text, "at": at.isoformat(timespec="minutes")})


def _utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def ics(text: str, at: datetime, uid: str) -> str:
    """A one-event iCalendar file with an alert at the reminder time (RFC 5545)."""
    esc = lambda s: re.sub(r"([,;\\])", r"\\\1", s).replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//VOXNOVA//BHASHA AI//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
             f"UID:{uid}@bhasha-ai", f"DTSTAMP:{_utc(datetime.now(timezone.utc))}", f"DTSTART:{_utc(at)}",
             f"DTEND:{_utc(at + timedelta(minutes=15))}", f"SUMMARY:{esc(text)}",
             "DESCRIPTION:Reminder set by voice with BHASHA AI",
             "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{esc(text)}", "TRIGGER:PT0M", "END:VALARM",
             "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def amazon(query: str) -> str:
    return "https://www.amazon.in/s?" + urlencode({"k": query})


def flipkart(query: str) -> str:
    return "https://www.flipkart.com/search?" + urlencode({"q": query})


def youtube(query: str) -> str:
    return "https://www.youtube.com/results?" + urlencode({"search_query": query})


def whatsapp_share(text: str) -> str:
    """WhatsApp's own click-to-chat link: opens WhatsApp with the text typed; the user picks the chat and sends."""
    return "https://wa.me/?" + urlencode({"text": text}, quote_via=quote)


def bookmyshow(movie: str) -> str:
    return "https://in.bookmyshow.com/explore/home?" + urlencode({"q": movie})


def links(intent: str, slots: dict, result: dict) -> list[dict]:
    """Buttons for the result card: [{app, label, url, primary}], best first. Empty when there's nothing to open."""
    out = []
    add = lambda app, label, url, primary=False: url and out.append({"app": app, "label": label, "url": url,
                                                                      "primary": primary})
    frm, to = slots.get("from_location"), slots.get("to_location")
    if intent == "BOOK_RIDE" and to:
        add("Uber", "Book in Uber", uber(to, frm), primary=True)
        mode = {"bike": "two-wheeler", "auto": "two-wheeler"}.get(slots.get("vehicle_type") or "", "driving")
        add("Google Maps", "See the route", maps_directions(to, frm, mode))
    elif intent == "BOOK_TRANSIT_TICKET" and to:
        add("Google Maps", f"{(slots.get('transit_mode') or 'transit').title()} route in Maps",
            maps_directions(to, frm, "transit"), primary=True)
    elif intent == "NAVIGATE" and to:
        mode = "transit" if (slots.get("transit_mode") or "") in ("metro", "bus") else "driving"
        add("Google Maps", "Start navigation", maps_directions(to, frm, mode, navigate=True), primary=True)
    elif intent == "ORDER_DELIVERY":
        dishes = [i["name"] for i in slots.get("items") or [] if i.get("name")][:3]
        for n, dish in enumerate(dishes):
            add("Swiggy", f"Find {dish} on Swiggy", swiggy(dish), primary=n == 0)
        if dishes:
            add("Google Maps", f"{dishes[0].title()} near me", maps_search(f"{dishes[0]} restaurants near me"))
    elif intent == "SHOP_ONLINE":
        q = " ".join(i["name"] for i in slots.get("items") or [] if i.get("name"))
        if q:
            first = flipkart if (slots.get("app") or "") == "flipkart" else amazon
            add("Flipkart" if first is flipkart else "Amazon", f"Find {q}", first(q), primary=True)
            add("Amazon" if first is flipkart else "Flipkart", f"Find {q}", (amazon if first is flipkart else flipkart)(q))
    elif intent == "BOOK_MOVIE" and slots.get("movie"):
        add("BookMyShow", f"{slots['movie']} on BookMyShow", bookmyshow(slots["movie"]), primary=True)
    elif intent == "BOOK_MOVIE":
        add("BookMyShow", "Movies showing now", "https://in.bookmyshow.com/explore/movies", primary=True)
    elif intent == "SEND_MESSAGE" and slots.get("message_text"):
        add("WhatsApp", f"Send to {slots.get('contact') or 'a chat'} in WhatsApp", whatsapp_share(slots["message_text"]),
            primary=True)
    elif intent == "PLAY_MEDIA":
        add("YouTube", "Play on YouTube", youtube(slots.get("media_query") or "songs"), primary=True)
    elif intent == "SET_REMINDER" and result.get("remind_at"):
        at = datetime.fromisoformat(result["remind_at"])
        text = result.get("text") or "Reminder"
        add("Calendar", "Add to phone calendar", ics_url(text, at), primary=True)
        add("Google Calendar", "Add to Google Calendar", google_calendar(text, at))
    return out
