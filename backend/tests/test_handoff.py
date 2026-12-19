"""Open-in-the-real-app links (Uber, Google Maps, Swiggy, calendars)."""
import json
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app import executor, handoff, lexicon
from app.main import app


def q(url):
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def by_app(links):
    return {l["app"]: l for l in links}


def test_every_known_place_has_checked_coordinates():
    geo = handoff._geo()
    assert set(geo) == lexicon._KNOWN
    for name, g in geo.items():
        assert 8 < g["lat"] < 37 and 68 < g["lng"] < 98, name      # inside India


def test_uber_link_has_pickup_and_drop_coordinates():
    links = handoff.links("BOOK_RIDE", {"from_location": "Charminar", "to_location": "Kukatpally",
                                        "vehicle_type": "cab"}, {})
    uber = by_app(links)["Uber"]
    assert uber["primary"] and uber["url"].startswith("https://m.uber.com/looking?")
    p = q(uber["url"])
    pickup, drop = json.loads(p["pickup"]), json.loads(p["drop[0]"])
    assert pickup["addressLine1"] == "Charminar" and drop["addressLine1"] == "Kukatpally"
    assert abs(drop["latitude"] - 17.49) < 0.05 and abs(drop["longitude"] - 78.41) < 0.05


def test_uber_without_pickup_uses_current_location_and_unknown_places_fall_back_to_maps():
    p = q(by_app(handoff.links("BOOK_RIDE", {"to_location": "Hitech City"}, {}))["Uber"]["url"])
    assert "pickup" not in p and "drop[0]" in p
    links = by_app(handoff.links("BOOK_RIDE", {"from_location": "My Office", "to_location": "Some Lane"}, {}))
    assert "Uber" not in links and q(links["Google Maps"]["url"])["destination"] == "Some Lane"


def test_maps_adds_the_city_and_picks_a_travel_mode():
    p = q(handoff.links("BOOK_TRANSIT_TICKET", {"from_location": "Majestic", "to_location": "Whitefield",
                                                 "transit_mode": "metro"}, {})[0]["url"])
    assert p == {"api": "1", "origin": "Majestic, Bengaluru", "destination": "Whitefield, Bengaluru", "travelmode": "transit"}
    nav = q(handoff.links("NAVIGATE", {"to_location": "Koti"}, {})[0]["url"])
    assert nav["destination"] == "Koti, Hyderabad" and nav["dir_action"] == "navigate"
    ride = q(by_app(handoff.links("BOOK_RIDE", {"to_location": "Koti", "vehicle_type": "bike"}, {}))["Google Maps"]["url"])
    assert ride["travelmode"] == "two-wheeler"


def test_food_opens_swiggy_search_per_dish():
    links = handoff.links("ORDER_DELIVERY", {"items": [{"name": "masala dosa", "quantity": 2},
                                                       {"name": "filter coffee", "quantity": 1}]}, {})
    swiggy = [l for l in links if l["app"] == "Swiggy"]
    assert [q(l["url"])["query"] for l in swiggy] == ["masala dosa", "filter coffee"]
    assert swiggy[0]["primary"] and not swiggy[1]["primary"]


def test_reminder_calendar_links_use_indian_time():
    r = executor.set_reminder({"reminder_text": "call amma", "reminder_datetime": "2026-12-20T18:00+05:30"})
    links = by_app(handoff.links("SET_REMINDER", {}, r))
    g = q(links["Google Calendar"]["url"])
    assert g["dates"] == "20261220T180000/20261220T181500" and g["ctz"] == "Asia/Kolkata" and g["text"] == "call amma"
    assert links["Calendar"]["url"].startswith("/api/reminder.ics?")


def test_ics_file_alerts_at_the_right_moment():
    body = handoff.ics("call amma, then dad", datetime.fromisoformat("2026-12-20T18:00+05:30"), "x")
    assert "DTSTART:20261220T123000Z" in body and "TRIGGER:PT0M" in body
    assert "SUMMARY:call amma\\, then dad" in body and body.endswith("END:VCALENDAR\r\n")


def test_ics_endpoint():
    with TestClient(app) as c:
        r = c.get("/api/reminder.ics", params={"text": "take medicine", "at": "2026-12-20T21:00+05:30"})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
        assert "DTSTART:20261220T153000Z" in r.text
        assert c.get("/api/reminder.ics", params={"text": "x", "at": "tomorrow"}).status_code == 400


def test_executed_bookings_carry_their_links():
    r = executor.execute("BOOK_RIDE", {"from_location": "Majestic", "to_location": "Whitefield", "vehicle_type": "auto"})
    assert r["handoff"] and r["handoff"][0]["app"] == "Uber"
    assert executor.execute("CHECK_STATUS", {}).get("handoff") is None     # nothing to open for a status check
