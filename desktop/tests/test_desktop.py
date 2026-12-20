"""Tests for the desktop assistant's planning, speech end detection, messages and local bridge.

    backend\\venv\\Scripts\\python -m pytest desktop\\tests -q
"""
import asyncio
import json
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import planner  # noqa: E402
from audio import EndOfSpeech  # noqa: E402
from messages import M, say  # noqa: E402


# -- planner ----------------------------------------------------------------------------------------------------
def test_food_order_goes_to_swiggy_search_with_all_items():
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "masala dosa", "quantity": 2}, {"name": "filter coffee",
                                                                                      "quantity": 1}]})
    assert t["kind"] == "browser" and t["site"] == "swiggy" and t["action"] == "order_food"
    assert parse_qs(urlparse(t["url"]).query)["query"] == ["masala dosa"]
    assert t["items"] == [{"name": "masala dosa", "quantity": 2}, {"name": "filter coffee", "quantity": 1}]
    assert planner.is_final_button("swiggy", "Proceed to Pay")


def test_food_order_without_items_asks():
    assert planner.plan("ORDER_DELIVERY", {"items": []}) == {"kind": "none", "say": "which_food"}


def test_ride_uses_uber_link_with_pickup_and_drop_and_vehicle():
    t = planner.plan("BOOK_RIDE", {"from_location": "Charminar", "to_location": "Kukatpally", "vehicle_type": "auto"})
    assert t["site"] == "uber" and t["vehicle"] == "auto"
    q = parse_qs(urlparse(t["url"]).query)
    assert json.loads(unquote(q["pickup"][0]))["addressLine1"] == "Charminar"
    assert json.loads(unquote(q["drop[0]"][0]))["addressLine1"] == "Kukatpally"
    import re
    assert re.search(t["product"], "Auto", re.I) and not re.search(t["product"], "Uber Go", re.I)
    assert planner.is_final_button("uber", "Request Auto") and not planner.is_final_button("uber", "Auto ₹120")


def test_ride_to_unknown_place_falls_back_to_maps_route():
    t = planner.plan("BOOK_RIDE", {"from_location": "Charminar", "to_location": "Some Unknown Lane"})
    assert t["site"] == "maps" and t["note"] == "no_coords" and "google.com/maps/dir" in t["url"]


def test_navigate_and_transit_open_maps_routes():
    nav = planner.plan("NAVIGATE", {"to_location": "Hitech City"})
    assert nav["site"] == "maps" and "dir_action=navigate" in nav["url"]
    tr = planner.plan("BOOK_TRANSIT_TICKET", {"from_location": "Majestic", "to_location": "Whitefield",
                                              "transit_mode": "metro"})
    assert tr["site"] == "maps" and "travelmode=transit" in tr["url"] and tr["note"] == "no_ticket_site"


def test_named_app_wins_and_its_name_is_not_an_item():
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "zomato", "quantity": 1}, {"name": "biryani", "quantity": 2}]},
                     text="zomato lo biryani order cheyi")
    assert t["site"] == "zomato" and t["items"] == [{"name": "biryani", "quantity": 2}] and t["stage"] == "list:0"
    assert t["url"].endswith("/delivery/dish-biryani")
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "filter coffee", "quantity": 1}]}, text="జొమాటో filter coffee")
    assert t["site"] == "zomato" and t["fallbacks"][0].endswith("dish-coffee")   # dish page may not exist


def test_groceries_go_to_blinkit_by_default_and_zepto_when_named():
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "doodh", "quantity": 2}, {"name": "bread", "quantity": 1}]},
                     text="2 litre doodh aur bread")
    assert t["site"] == "blinkit" and t["action"] == "order_groceries"
    assert [i["query"] for i in t["items"]] == ["milk", "bread"] and t["url"] == "https://blinkit.com/s/?q=milk"
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "zepto", "quantity": 1}, {"name": "motte", "quantity": 1}]},
                     text="zepto inda motte order maadi")
    assert t["site"] == "zepto" and t["items"][0]["query"] == "eggs"
    # mixed food + grocery without a named app stays on Swiggy (restaurant order)
    assert planner.plan("ORDER_DELIVERY", {"items": [{"name": "masala dosa", "quantity": 1},
                                                     {"name": "milk", "quantity": 1}]})["site"] == "swiggy"


def test_intercity_bus_goes_to_redbus_and_train_to_irctc():
    b = planner.plan("BOOK_TRANSIT_TICKET", {"from_location": "Hyderabad", "to_location": "Bangalore",
                                             "transit_mode": "bus", "travel_datetime": "2026-12-25T21:00"})
    assert b["site"] == "redbus" and "/bus-tickets/hyderabad-to-bangalore?" in b["url"] and "doj=25-Dec-2026" in b["url"]
    assert b["hour"] == 21
    tr = planner.plan("BOOK_TRANSIT_TICKET", {"from_location": "Vijayawada", "to_location": "Hyderabad",
                                              "transit_mode": "train", "travel_datetime": "2026-12-24T09:00"})
    assert tr["site"] == "irctc" and (tr["from_code"], tr["to_code"], tr["date"]) == ("BZA", "SC", [24, 12, 2026])
    # the train word alone (no mode slot) is enough
    assert planner.plan("BOOK_TRANSIT_TICKET", {"from_location": "Chennai", "to_location": "Bengaluru"},
                        text="chennai se bengaluru train")["site"] == "irctc"


def test_final_buttons_are_never_ordinary_steps():
    for site, final, ordinary in [("zomato", "Place Order", "Continue"), ("zomato", "Pay ₹140", "Add to order - ₹70"),
                                  ("blinkit", "Proceed To Pay", "Login to Proceed"), ("zepto", "Click to Pay ₹150", "ADD"),
                                  ("redbus", "Proceed to book", "View seats"), ("irctc", "Book Now", "Search Trains")]:
        assert planner.is_final_button(site, final), (site, final)
        assert not planner.is_final_button(site, ordinary), (site, ordinary)


def test_reminder_is_a_windows_task_with_calendar_option():
    t = planner.plan("SET_REMINDER", {"reminder_text": "call amma", "reminder_datetime": "2027-01-02T18:00:00"})
    assert t["kind"] == "windows" and t["text"] == "call amma" and t["at"] == "2027-01-02T18:00"
    assert t["calendar_url"].startswith("https://calendar.google.com/")
    assert planner.plan("SET_REMINDER", {"reminder_text": "x", "reminder_datetime": "not a date"})["say"] == "which_time"


def test_status_and_cancel_open_the_last_used_site():
    assert planner.plan("CHECK_STATUS", {}, last_site="uber")["url"] == "https://riders.uber.com/trips"
    c = planner.plan("CANCEL_BOOKING", {}, last_site=None)
    assert c["site"] == "swiggy" and c["cancel"] is True and c["final"] is None


def test_unknown_intent_does_nothing():
    assert planner.plan("UNKNOWN", {}) == {"kind": "none", "say": "not_understood"}


# -- end of speech ----------------------------------------------------------------------------------------------
def _run(rms_at, **kw):
    d, t = EndOfSpeech(**kw), 0
    while not d.push(rms_at(t)):
        t += 80
    return (t + 80) / 1000


def test_stops_soon_after_speech_even_when_noise_rises():
    import math
    speech = lambda t: 0.10 * (0.6 + 0.4 * abs(math.sin(t / 90))) if 500 <= t < 4500 else 0
    rising_noise = lambda t: speech(t) + min(0.04, 0.004 + t * 0.00003)
    assert _run(rising_noise) < 6.0          # the old detector ran to its 15 s limit here


def test_does_not_cut_a_short_pause_mid_sentence():
    import math
    s = lambda t: 0.10 * (0.6 + 0.4 * abs(math.sin(t / 90))) if (500 <= t < 2500 or 3200 <= t < 5000) else 0
    assert _run(lambda t: s(t) + 0.02) > 5.0


def test_gives_up_when_nobody_speaks():
    assert 5.9 < _run(lambda t: 0.005) < 6.3


# -- messages ---------------------------------------------------------------------------------------------------
def test_every_message_has_all_four_languages():
    for key, entry in M.items():
        assert set(entry) == {"en", "hi", "te", "kn"}, key


def test_say_fills_placeholders_and_falls_back_to_english():
    native, english = say("opening", "te", site="swiggy")
    assert "Swiggy" in native and "Swiggy" in english and native != english
    assert say("ready_food", "hi")[0].startswith("Cart")          # missing {total} becomes empty, not an error


# -- bridge -----------------------------------------------------------------------------------------------------
@pytest.fixture()
def bridge():
    from bridge import Bridge
    events = []
    b = Bridge(events.append, port=18765).start()
    assert b.error is None
    yield b, events
    b.stop()


def test_bridge_accepts_the_extension_and_delivers_tasks(bridge):
    import websockets
    b, events = bridge

    async def extension():
        async with websockets.connect("ws://127.0.0.1:18765", origin="chrome-extension://abc") as ws:
            await ws.send(json.dumps({"type": "hello"}))
            for _ in range(50):
                if b.connected:
                    break
                await asyncio.sleep(0.05)
            tid = b.send_task({"site": "maps", "url": "https://www.google.com/maps"})
            msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
            await ws.send(json.dumps({"type": "done", "id": tid, "status": "done", "message": "page_open"}))
            await asyncio.sleep(0.2)
            return tid, msg

    tid, msg = asyncio.run(extension())
    assert msg == {"type": "task", "id": tid, "task": {"site": "maps", "url": "https://www.google.com/maps"}}
    assert {"type": "done", "id": tid, "status": "done", "message": "page_open"} in events
    assert {"type": "extension", "connected": True} in events


def test_bridge_refuses_web_pages_and_unknown_clients(bridge):
    import websockets
    b, _ = bridge
    for origin in ("https://evil.example", None):
        async def page():
            async with websockets.connect("ws://127.0.0.1:18765", origin=origin):
                pass
        with pytest.raises(websockets.exceptions.InvalidStatus) as e:
            asyncio.run(page())
        assert e.value.response.status_code == 403
    assert not b.connected and b.send_task({"x": 1}) is None


# -- v2 request types ---------------------------------------------------------------------------------------------
def test_shopping_goes_to_flipkart_and_amazon_only_opens_the_search():
    t = planner.plan("SHOP_ONLINE", {"items": [{"name": "headphones", "quantity": 1}]})
    assert t["site"] == "flipkart" and t["stage"] == "search" and "q=headphones" in t["url"]
    assert planner.is_final_button("flipkart", "Place Order") and not planner.is_final_button("flipkart", "Add to cart")
    a = planner.plan("SHOP_ONLINE", {"items": [{"name": "charger", "quantity": 1}], "app": "amazon"})
    assert a["site"] == "amazon" and a["note"] == "amazon_search" and a["final"] is None


def test_movie_message_and_media_plans():
    m = planner.plan("BOOK_MOVIE", {"movie": "Dune Part Three"})
    assert m["site"] == "bookmyshow" and m["url"].endswith("/explore/movies-" + planner.CITY)
    listing = planner.plan("BOOK_MOVIE", {})      # "em cinema undi": what is playing
    assert listing["site"] == "bookmyshow" and listing["simple"] and listing["url"].endswith("movies-" + planner.CITY)
    planner.CONTACTS = {"amma": "919876543210"}
    w = planner.plan("SEND_MESSAGE", {"contact": "Amma", "message_text": "late avthanu"})
    assert w["url"].startswith("https://web.whatsapp.com/send?phone=919876543210&text=late") and w["final"] is None
    assert planner.plan("SEND_MESSAGE", {"contact": "Ravi", "message_text": "hi"})["note"] == "message_pick_chat"
    y = planner.plan("PLAY_MEDIA", {})
    assert y["site"] == "youtube" and "search_query=songs" in y["url"]


def test_device_control_only_does_safe_things(monkeypatch):
    import device
    pressed, opened = [], []
    monkeypatch.setattr(device, "_key", lambda vk, times=1: pressed.append((vk, times)))
    monkeypatch.setattr(device, "_open", lambda cmd: opened.append(cmd) or True)
    assert device.run("volume", "down", None) == (True, "volume down") and pressed == [(0xAE, 5)]
    assert device.run(None, "open", "notepad") == (True, "opened notepad")
    assert device.run("wifi", "off", None) == (True, "opened wifi settings")       # radios: Settings page only
    assert device.run(None, "open", "regedit")[0] is False                          # not on the list
    t = planner.plan("DEVICE_CONTROL", {"setting": "brightness", "device_action": "up"})
    assert t["kind"] == "windows" and t["action"] == "device"


# -- extension set-up help ----------------------------------------------------------------------------------------
def test_setup_steps_are_numbered_and_name_the_chrome_page():
    import setup_help
    text = setup_help.steps_text()
    assert text.startswith("1.  ") and f"{len(setup_help.STEPS)}.  " in text
    assert "chrome://extensions" in text and "Load unpacked" in text


def test_repo_run_points_chrome_at_the_repo_extension():
    import setup_help
    folder = setup_help.extension_folder()
    assert folder == setup_help.HERE / "extension" and (folder / "manifest.json").exists()


def test_exe_copy_of_the_extension_lands_in_a_lasting_folder(tmp_path):
    import setup_help
    src = tmp_path / "bundle" / "extension"
    src.mkdir(parents=True)
    (src / "manifest.json").write_text("{}", encoding="utf-8")
    target = tmp_path / "BhashaAI" / "extension"
    assert setup_help.extension_folder(src, target) == target
    assert (target / "manifest.json").read_text(encoding="utf-8") == "{}"
    (src / "manifest.json").write_text('{"v": 2}', encoding="utf-8")       # an update refreshes the copy
    setup_help.extension_folder(src, target)
    assert (target / "manifest.json").read_text(encoding="utf-8") == '{"v": 2}'


def test_open_youtube_opens_the_website_not_a_windows_app():
    t = planner.plan("DEVICE_CONTROL", {"app": "youtube", "device_action": "open"})
    assert t["kind"] == "browser" and t["url"] == "https://www.youtube.com/" and t["simple"] and t["final"] is None
    assert planner.plan("DEVICE_CONTROL", {"app": "Google Maps"})["url"] == "https://www.google.com/maps"


def test_open_notepad_and_volume_stay_windows_actions():
    assert planner.plan("DEVICE_CONTROL", {"app": "notepad", "device_action": "open"})["kind"] == "windows"
    assert planner.plan("DEVICE_CONTROL", {"setting": "volume", "device_action": "down"})["kind"] == "windows"
    assert planner.plan("DEVICE_CONTROL", {"app": "youtube", "device_action": "close"})["kind"] == "windows"


def test_milk_packets_go_to_blinkit():
    t = planner.plan("ORDER_DELIVERY", {"items": [{"name": "milk", "quantity": 2}]})
    assert t["site"] == "blinkit" and t["items"][0]["query"] == "milk"


def test_ride_from_current_location_lets_uber_use_gps():
    t = planner.plan("BOOK_RIDE", {"from_location": "Current location", "to_location": "Charminar", "vehicle_type": "auto"})
    assert t["site"] == "uber" and "pickup" not in t["url"] and "drop" in t["url"]


def test_any_website_helper_planning():
    assert planner.named_site("myntra lo black shoes search cheyi")[0] == "myntra"
    assert planner.named_site("open abc.com and find the price")[1] == "https://www.abc.com/"
    assert planner.named_site("paala packet order cheyi") is None
    t = planner.plan("DEVICE_CONTROL", {"app": "myntra", "device_action": "open"}, None,
                     "open myntra and search black running shoes for men", agent=True)
    assert t["action"] == "agent" and t["stage"] == "agent" and t["url"] == planner.SITES["myntra"]
    assert planner.plan("DEVICE_CONTROL", {"app": "youtube", "device_action": "open"}, None, "open youtube", agent=True)["simple"]
    assert planner.plan("UNKNOWN", {}, None, "nykaa lo lipstick chudu", agent=True)["site"] == "nykaa"
    assert planner.plan("ORDER_DELIVERY", {"items": [{"name": "lipstick", "quantity": 1}]}, None,
                        "nykaa lo lipstick chudu", agent=True)["site"] == "nykaa"
    assert planner.plan("PLAY_MEDIA", {"media_query": "arijit songs"}, None, "spotify lo arijit songs play", agent=True)["site"] == "spotify"
    assert planner.plan("PLAY_MEDIA", {"media_query": "songs"}, None, "ek gaana bajao", agent=True)["site"] == "youtube"
    assert planner.plan("SHOP_ONLINE", {"items": [{"name": "phone cover"}]}, None, "amazon lo phone cover", agent=True)["action"] == "agent"
    # without the helper nothing changes
    assert planner.plan("UNKNOWN", {}, None, "nykaa lo lipstick chudu")["kind"] == "none"
    # scripted sites keep their scripts
    assert planner.plan("PLAY_MEDIA", {"media_query": "arijit songs"}, None, "arijit songs play", agent=True)["site"] == "youtube"
    c = planner.agent_task("play arijit songs", "youtube", "https://www.youtube.com/", continue_id="abc")
    assert c["continue_id"] == "abc" and c["final"] is None


def test_understood_app_picks_the_site_and_its_search_page():
    t = planner.plan("SHOP_ONLINE", {"items": [{"name": "black shoes", "quantity": 1}], "app": "myntra"}, None,
                     "మింత్రాలో బ్లాక్‌ షూస్‌ సెర్చ్‌ చేయి mintralo blak shus serch cheyi", agent=True)
    assert t["action"] == "agent" and t["url"] == "https://www.myntra.com/black-shoes" and "black shoes" in t["goal"]
    t = planner.plan("SHOP_ONLINE", {"items": [{"name": "black shoes", "quantity": 1}], "app": "myntra"}, None, "x")
    assert t["simple"] and t["url"] == "https://www.myntra.com/black-shoes"          # without the helper: results page
    t = planner.plan("PLAY_MEDIA", {"media_query": "arjit sinh songs", "app": "spotify"}, None, "x", agent=True)
    assert t["site"] == "spotify" and t["url"].startswith("https://open.spotify.com/search/")


def test_pause_music_is_a_media_task():
    t = planner.plan("DEVICE_CONTROL", {"app": "youtube", "device_action": "pause"}, None, "gaane band karo")
    assert t == {"kind": "media", "action": "pause", "app": "youtube", "summary": "pause youtube"}
    assert planner.plan("DEVICE_CONTROL", {"setting": "volume", "device_action": "down"}, None, "")["kind"] == "windows"
