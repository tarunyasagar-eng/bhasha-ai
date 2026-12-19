"""Turn an understood request (intent + slots from the BHASHA backend) into a task for the desktop assistant.

A task says which site or Windows feature to use, the page to open, what the Chrome extension should do there, and
which button is the *final* step. The assistant never presses that button: it highlights it and the user decides.
Pure function, no I/O, so it is unit-tested (desktop/tests/test_planner.py).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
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
    "uber": r"^\s*(request|confirm)\b",
}


def _transit_mode(slots: dict) -> str:
    return {"metro": "transit", "bus": "transit", "train": "transit"}.get((slots.get("transit_mode") or "").lower(),
                                                                         "transit")


def _when(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def plan(intent: str, slots: dict, last_site: str | None = None) -> dict:
    """Return a task dict. kind is 'browser' (run by the Chrome extension), 'windows' (run by the desktop app)
    or 'none' (nothing to do; 'say' explains why)."""
    s = {k: v for k, v in (slots or {}).items() if v not in (None, [], "")}
    frm, to = s.get("from_location"), s.get("to_location")

    if intent == "ORDER_DELIVERY":
        items = [{"name": i["name"].strip(), "quantity": max(1, int(i.get("quantity") or 1))}
                 for i in s.get("items", []) if i.get("name", "").strip()]
        if not items:
            return {"kind": "none", "say": "which_food"}
        return {"kind": "browser", "site": "swiggy", "action": "order_food", "url": handoff.swiggy(items[0]["name"]),
                "items": items, "final": FINAL_BUTTONS["swiggy"],
                "summary": ", ".join(f"{i['quantity']} × {i['name']}" for i in items)}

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

    if intent in ("CHECK_STATUS", "CANCEL_BOOKING"):
        site = last_site if last_site in ("swiggy", "uber") else "swiggy"
        url = {"swiggy": "https://www.swiggy.com/my-account/orders", "uber": "https://riders.uber.com/trips"}[site]
        return {"kind": "browser", "site": site, "action": "open_orders", "url": url, "final": None,
                "cancel": intent == "CANCEL_BOOKING", "summary": "orders" if site == "swiggy" else "trips"}

    return {"kind": "none", "say": "not_understood"}


def is_final_button(site: str, text: str) -> bool:
    """True if a button's text is the booking/payment step for that site (used by tests and the vision check)."""
    pat = FINAL_BUTTONS.get(site)
    return bool(pat and re.search(pat, text or "", re.I))
