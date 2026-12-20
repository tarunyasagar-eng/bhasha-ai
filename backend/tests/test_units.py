"""Unit tests: executor, NLU parsing/fallback, confidence, audio reading, evaluation metrics."""
import asyncio
import importlib.util
import json
import wave
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import datetime

from app import executor, lexicon, nlu, nlu_local
from app.main import _combined_confidence


# ---------------------------------------------------------------- executor

def test_fare_is_deterministic_per_route(tmp_db):
    a = executor.execute("BOOK_TRANSIT_TICKET", {"from_location": "Majestic", "to_location": "Whitefield",
                                                 "transit_mode": "metro", "passengers": 2})
    b = executor.execute("BOOK_TRANSIT_TICKET", {"from_location": "majestic ", "to_location": "Whitefield",
                                                 "transit_mode": "metro", "passengers": 2})
    assert a["total_fare"] == b["total_fare"] == 2 * a["fare_per_person"]
    assert a["id"] != b["id"]


def test_delivery_status_moves_with_time(tmp_db, monkeypatch):
    order = executor.execute("ORDER_DELIVERY", {"items": [{"name": "idli", "quantity": 3}]})
    assert order["total"] == 3 * 50 + 25        # below ₹299 → ₹25 delivery fee
    start = executor._now()
    for minutes, expected in [(0.5, "placed"), (2, "preparing"), (5, "out_for_delivery"), (10, "delivered")]:
        monkeypatch.setattr(executor, "_now", lambda m=minutes: start + timedelta(minutes=m))
        assert executor.refresh_status(dict(order))["status"] == expected


def test_cannot_cancel_delivered_order(tmp_db, monkeypatch):
    order = executor.execute("ORDER_DELIVERY", {"items": [{"name": "tea", "quantity": 1}]})
    later = executor._now() + timedelta(minutes=30)
    monkeypatch.setattr(executor, "_now", lambda: later)
    assert executor.execute("CANCEL_BOOKING", {"reference_id": order["id"]})["status"] == "too_late"


def test_navigation_url():
    r = executor.navigate({"to_location": "Silk Board", "from_location": "Majestic", "transit_mode": "metro"})
    assert "destination=Silk+Board" in r["maps_url"] and "travelmode=transit" in r["maps_url"]


# ---------------------------------------------------------------- NLU

def test_missing_slots():
    assert nlu.missing_slots("BOOK_RIDE", {"from_location": "A", "to_location": None}) == ["to_location"]
    assert nlu.missing_slots("ORDER_DELIVERY", {"items": []}) == ["items"]
    assert nlu.missing_slots("CHECK_STATUS", {}) == []


@pytest.mark.parametrize("text,intent", [
    ("Majestic inda Whitefield ge metro ticket book maadi", "BOOK_TRANSIT_TICKET"),
    ("Connaught Place se Noida ke liye auto book karo", "BOOK_RIDE"),
    ("2 biryani order", "ORDER_DELIVERY"),
    ("mera order kahan hai", "CHECK_STATUS"),
])
def test_rule_fallback_intents(text, intent):
    assert nlu.rule_fallback(text, None)["intent"] == intent


def test_rule_fallback_confirm_keeps_pending():
    pending = {"intent": "BOOK_RIDE", "slots": {"from_location": "A", "to_location": "B"}}
    f = nlu.rule_fallback("houdu", pending)
    assert f["dialog_act"] == "confirm" and f["slots"] == pending["slots"]


class _FakeClient:
    def __init__(self, payload=None, stop_reason="end_turn"):
        self.payload, self.stop_reason, self.kwargs = payload, stop_reason, None
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason, model="claude-test",
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload or {}))])


def _frame(**over):
    slots = {k: None for k in nlu.SCHEMA["properties"]["slots"]["required"]}
    slots.update(items=[], from_location="Majestic", to_location="Whitefield", passengers=2)
    f = {"dialog_act": "new_request", "intent": "BOOK_TRANSIT_TICKET", "slots": slots, "confidence": 1.4,
         "detected_languages": ["kn", "en"], "english_gloss": "g", "reply": "r", "reply_language": "kn-IN"}
    f.update(over)
    return f


def test_claude_frame_is_parsed_and_clamped(monkeypatch):
    monkeypatch.setenv("NLU_PROVIDER", "claude")
    fake = _FakeClient(_frame())
    monkeypatch.setattr(nlu, "_get_client", lambda: fake)
    f = asyncio.run(nlu.understand("Majestic inda Whitefield ge ticket"))
    assert f["intent"] == "BOOK_TRANSIT_TICKET" and f["slots"]["passengers"] == 2
    assert f["confidence"] == 1.0                               # clamped to [0, 1]
    assert f["nlu_provider"] == "CLAUDE claude-test"
    assert fake.kwargs["output_config"]["format"]["type"] == "json_schema"


def test_claude_refusal_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("NLU_PROVIDER", "claude")
    monkeypatch.setattr(nlu, "_get_client", lambda: _FakeClient(_frame(), stop_reason="refusal"))
    f = asyncio.run(nlu.understand("2 biryani order"))
    assert f["nlu_provider"] == "RULES_FALLBACK" and "declined" in f["nlu_error"]


# ---------------------------------------------------------------- confidence & audio

def test_combined_confidence():
    assert _combined_confidence(0.9, None)[0] == 0.9                          # typed text: no ASR penalty
    assert _combined_confidence(0.9, {"asr_confidence": 0.5})[0] == pytest.approx(0.9 * 0.8)
    assert _combined_confidence(0.9, {"language_probability": 1.0})[0] == 0.9


def test_read_wav_16k(tmp_path):
    from app.asr import _read_wav_16k
    p = tmp_path / "a.wav"
    samples = (np.sin(np.linspace(0, 100, 16000)) * 10000).astype(np.int16)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(samples.tobytes())
    audio = _read_wav_16k(p)
    assert audio.dtype == np.float32 and len(audio) == 16000 and abs(audio).max() <= 1.0


# ---------------------------------------------------------------- evaluation metrics

@pytest.fixture(scope="module")
def ev():
    path = Path(__file__).resolve().parents[2] / "eval" / "eval.py"
    spec = importlib.util.spec_from_file_location("eval_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_wer_building_blocks(ev):
    assert ev.edit_distance("kitten".split(), "kitten".split()) == 0
    assert ev.edit_distance(list("kitten"), list("sitting")) == 3
    # punctuation goes; native script is compared in the same Roman spelling as typed references
    assert ev.norm_text("Majestic, ಟಿಕೆಟ್!") == ["majestic", "ticket"]
    assert ev.norm_text("ఒక క్యాబ్ బుక్ చేయండి") == ev.norm_text("oka cab book cheyyandi")


def test_slot_scores_normalise_values(ev):
    gold = {"to_location": "Whitefield", "items": [{"name": "Dosa", "quantity": 2}]}
    pred = {"to_location": "whitefield", "items": [{"name": "dosa", "quantity": 2}], "from_location": None}
    assert ev.slot_scores(gold, pred) == (2, 2, 2)


def test_calibration_perfect_confidence_has_zero_ece(ev):
    recs = [{"intent": "A", "pred_intent": "A", "gold_slots": {}, "pred_slots": {}, "confidence": 0.95}] * 10
    assert ev.calibration(recs, 0.55)["ece"] == pytest.approx(0.05, abs=1e-6)


# -- desktop testing, Dec 2026: errors seen in real speech ---------------------------------------------------------
def test_glued_loanwords_are_split_but_place_names_stay_whole():
    from app import lexicon
    assert [lexicon.romanize(w) for w in lexicon.clean_words("క్యాబ్\u200cబుక్\u200c చేయి")] == ["cab", "book", "cheyi"]
    assert lexicon.clean_words("charminar se cabbook karo") == ["charminar", "se", "cab", "book", "karo"]
    assert lexicon.clean_words("కూకట్\u200cపల్లికి") == ["కూకట్\u200cపల్లికి"]


def test_misheard_and_sound_alike_places():
    from app import lexicon
    assert lexicon.place("Hinsabad") == "Shamshabad"          # Telugu model's version of "Shamshabad"
    assert lexicon.place("sikundrabad") == "Secunderabad"
    assert lexicon.place("indra nagar") == "Indiranagar"
    for not_a_place in ("office", "bus stand", "masala dosa", "my house"):
        assert lexicon.place(not_a_place) not in lexicon._KNOWN


def test_misheard_telugu_cab_request_is_a_ride_not_navigation():
    from datetime import datetime
    from app import nlu_local
    f = nlu_local.understand("హింసాబాద్\u200c నుంచి కూకట్\u200cపల్లికి క్యాబ్\u200cబుక్\u200c చేయి", None, datetime(2026, 12, 20, 9))
    assert f["intent"] == "BOOK_RIDE"
    assert (f["slots"]["from_location"], f["slots"]["to_location"]) == ("Shamshabad", "Kukatpally")


# -- mishearings from the recorded test set (Dec 2026) -------------------------------------------------------------
@pytest.mark.parametrize("heard,place", [
    ("Mejestigeyulu", "Majestic"),        # "Majestic ge ondu" glued into one word
    ("Marataliyondu", "Marathahalli"),    # "Marathahalli ge ondu"
    ("Mainistikge", "Majestic"),
    ("Erbalge", "Hebbal"),                # the h is often dropped
    ("Malleshvarange", "Malleshwaram"),
])
def test_glued_and_misheard_places(heard, place):
    assert lexicon.place(heard) == place


@pytest.mark.parametrize("word", ["office", "bus stand", "masala dosa", "college", "Ganesh Nagar", "Rama Nagar",
                                  "Ivan", "Honga", "Marning Gantege", "Kirimandara", "Hospital", "Sai Colony"])
def test_ordinary_words_do_not_become_known_places(word):
    assert lexicon.place(word) not in lexicon._KNOWN or lexicon.place(word).lower() == word.lower()


def test_glued_command_words_are_split():
    assert [lexicon.romanize(w) for w in lexicon.clean_words("ondu bastiket beku")][1] == "bus"
    assert lexicon.clean_words("ಎರಡು ಬಿಸಿ ಬಿಲ್ಯಾಬಾತ್ ಆರ್ಡ್ರಮದಿ")[-2:] == ["order", "madi"]
    assert lexicon.clean_words("checkmate") == ["checkmate"]


def test_we_are_three_people_keeps_the_number():
    now = datetime.datetime(2026, 12, 20, 10, 0)
    f = nlu_local.understand("naavu mooru jana iddivi", {"intent": "BOOK_TRANSIT_TICKET", "stage": "collecting",
                                                          "slots": {}}, now, "kn")
    assert f["dialog_act"] == "provide_info" and f["slots"]["passengers"] == 3


def test_unclear_request_with_a_place_asks_did_you_mean():
    from app import main
    r = asyncio.run(main.handle_turn("t-guess", "elektranik sitige ondage rudiyalli", {"language_code": "kn-IN"}, "test"))
    assert r["status"] == "awaiting_confirmation" and r["intent"] == "NAVIGATE"
    assert "Electronic City" in r["reply"] and r["reply"].endswith("?")
    off_topic = asyncio.run(main.handle_turn("t-joke", "tell me a joke", {"language_code": "en-IN"}, "test"))
    assert off_topic["status"] == "unclear"          # nothing to guess from: ask to repeat, never invent a task


def test_place_matched_by_sound_is_confirmed_even_for_directions():
    from app import main
    r = asyncio.run(main.handle_turn("t-sound", "Erbal ge hogakke route heli", {"language_code": "kn-IN"}, "test"))
    assert r["status"] == "awaiting_confirmation" and "Hebbal" in r["reply"]
    ok = asyncio.run(main.handle_turn("t-exact", "malleshwaram ge hogakke route heli", {"language_code": "kn-IN"}, "test"))
    assert ok["status"] == "executed"


@pytest.mark.parametrize("heard,name", [("filtar coffee", "filter coffee"), ("kesaribat", "kesari bath"),
                                        ("bisi bilyabat", "bisi bele bath"), ("haliyu", "milk"), ("motte", "eggs"),
                                        ("phone cover", "phone cover"), ("vada pav", "vada pav")])
def test_food_names_are_spelled_the_usual_way(heard, name):
    assert lexicon.item(heard) == name


def test_ticket_counts():
    now = datetime.datetime(2026, 12, 20, 10, 0)
    for text, n in [("banashankari inda rajajinagar ge eradu bus tickets beku", 2),
                    ("koti nunchi shamshabad ki mudu metro ticketlu book cheyi", 3)]:
        assert nlu_local.understand(text, None, now, None)["slots"]["passengers"] == n
    assert nlu_local.understand("eradu dosa order maadi", None, now, None)["slots"]["items"][0]["quantity"] == 2


def test_app_names_choose_the_app_not_an_item():
    now = datetime.datetime(2026, 12, 20, 10, 0)
    s = nlu_local.understand("swiggy lo biryani order cheyi", None, now, None)["slots"]
    assert s["app"] == "swiggy" and [i["name"] for i in s["items"]] == ["biryani"]


@pytest.mark.skipif(nlu_local._get_extra() is None, reason="second model not downloaded")
@pytest.mark.parametrize("text,intent", [("youtube lo arijit singh songs play cheyi", "PLAY_MEDIA"),
                                         ("amma ki whatsapp lo nenu late avthanu ani message pampu", "SEND_MESSAGE"),
                                         ("volume kammi maadi", "DEVICE_CONTROL"),
                                         ("pushpa movie tickets book maadi", "BOOK_MOVIE"),
                                         ("flipkart se headphones mangwa do", "SHOP_ONLINE"),
                                         ("charminar se kukatpally cab book karo", "BOOK_RIDE"),       # stays with the main model
                                         ("nanna ticket booking status enu", "CHECK_STATUS")])
def test_new_request_types_only_with_a_clear_word(text, intent):
    assert nlu_local.understand(text, None, datetime.datetime(2026, 12, 20, 10, 0), None)["intent"] == intent


@pytest.mark.parametrize("text,kn", [
    ("banashankariyinda rajajinagarge iradu bus ticket biku", True),       # detector said Hindi; words say Kannada
    ("malleshvarange hongakke rut heli", True),
    ("navu muru jana idivi", True),
    ("rajiv chauk se noida ke liye do metro tikat chahiye", False),       # Hindi keeps its own words
    ("hum log ghar jayenge", False),                                      # Hindi "-nge" is not the Kannada "-ge"
    ("book an auto from koramangala to hsr layout", False),
    ("koti nunchi shanshabad ki mudu metro tiketlu book cheyi", False),   # Telugu stays Telugu
])
def test_kannada_is_recognised_from_its_words(text, kn):
    assert lexicon.sounds_kannada(text.split()) is kn


# -- from a desktop test run on 20 Dec: Telugu requests that failed --------------------------------------------
def _u(text):
    from app import nlu_local
    if nlu_local._get() is None:
        pytest.skip("intent model not downloaded")
    return nlu_local.understand(text, None, datetime.datetime(2026, 12, 20, 10, 0))


def test_glued_milk_packet_is_two_milk():
    f = _u("రెండు పాలప్యాకెట్‌ ఆర్డర్సేయ్యి")
    assert f["intent"] == "ORDER_DELIVERY" and f["slots"]["items"] == [{"name": "milk", "quantity": 2}]


def test_misheard_blinkit_open_opens_blinkit():
    f = _u("బిల్లింకిడ్‌ ఓపెన్‌ చేయి")
    assert f["intent"] == "DEVICE_CONTROL" and f["slots"]["app"] == "blinkit" and f["slots"]["device_action"] == "open"
    assert _u("open zomato")["slots"]["app"] == "zomato"


def test_cinema_questions_are_movies_not_youtube():
    assert _u("ఏదైనా సినిమా ఉందా చూడు")["intent"] == "BOOK_MOVIE"
    assert _u("బుక్‌ మై షోలో సినిమాలు బుక్‌ చేయి")["intent"] == "BOOK_MOVIE"
    assert _u("youtube lo arijit songs play cheyi")["intent"] == "PLAY_MEDIA"


def test_app_names_by_sound_do_not_catch_ordinary_words():
    from app import lexicon
    for text in ["order madi", "naaku rendu idli kavali", "kal subah alarm lagao", "bus ticket beku",
                 "metro station ki vellali", "bring bread", "blanket kavali"]:
        assert lexicon.app_named(text.split()) is None, text
    assert lexicon.app_named("book mai sholo".split()) == "bookmyshow"


def test_telugu_words_overrule_a_hindi_guess():
    from app import lexicon
    assert lexicon.sounds_telugu("masala dosa order cheyi".split())
    assert not lexicon.sounds_telugu("masala dosa order karo".split())
    assert not lexicon.sounds_telugu("ondu masala dose order maadi".split())


def test_pack_words_and_kannada_verbs_are_not_items():
    assert _u("eradu packet haalu order maadi")["slots"]["items"] == [{"name": "milk", "quantity": 2}]
    items = _u("ondu packet bread mattu eradu haalu beku")["slots"]["items"]
    assert {i["name"] for i in items} == {"bread", "milk"}


# -- second desktop test run, 20 Dec -------------------------------------------------------------------------
def test_ride_from_my_location_in_four_languages():
    for text, to in [("naa location nunchi charminar ki auto book cheyi", "Charminar"),
                     ("illinda MG Road ge auto book maadi", "MG Road"), ("yahan se airport ke liye cab book karo", "Airport"),
                     ("book an auto from my location to Koramangala", "Koramangala"), ("Kukatpally ki auto book cheyi", "Kukatpally")]:
        s = _u(text)["slots"]
        assert s["from_location"] == "Current location" and s["to_location"] == to, text
    assert _u("Shamshabad nunchi Kukatpally ki cab book cheyi")["slots"]["from_location"] == "Shamshabad"


def test_current_location_leaves_pickup_to_uber_and_maps():
    from app import handoff
    assert "pickup" not in handoff.uber("Charminar", "Current location")
    assert "origin" not in handoff.maps_directions("Charminar", "Current location")


def test_remove_and_replace_words_are_not_food():
    assert _u("వాటిలో ఉన్నవి తీసేసి బిర్యానీ పెట్టు")["slots"]["items"] == [{"name": "biryani", "quantity": 1}]
    f = _u("पाटमे से निकाल केर सिर्फ वीरियानी एक ऑर्डर करो")
    assert f["intent"] == "ORDER_DELIVERY" and f["slots"]["items"][0]["name"] == "biryani"
    assert not f["slots"]["from_location"] and not f["slots"]["to_location"]


def test_glued_movie_question_and_roman_song_search():
    assert _u("ఇప్పుడు ఏం సినిమాలున్నాయి")["intent"] == "BOOK_MOVIE"
    assert _u("అరిజిత్ సింగ్ పాటలు ప్లే చేయి")["slots"]["media_query"] == "arijit sing songs"


# -- third desktop test run, 20 Dec: other websites, search and play ------------------------------------------
def test_other_shops_in_every_script():
    for text, app, item in [("మింత్రాలో బ్లాక్‌ షూస్‌ సెర్చ్‌ చేయి", "myntra", "black shoes"),
                            ("ಮಿಂತ್ರಾದಲ್ಲಿ ಕಪ್ಪು ಶೂಸ್ ಹುಡುಕು", "myntra", "black shoes"),
                            ("नायका में लिपस्टिक खोजो", "nykaa", "lipstick"),
                            ("myntra mein laal saree dhundo", "myntra", "red saree"),
                            ("amazon lo phone cover search cheyi", "amazon", "phone cover")]:
        f = _u(text)
        assert f["intent"] == "SHOP_ONLINE" and f["slots"]["app"] == app, text
        assert f["slots"]["items"][0]["name"] == item, text


def test_search_with_the_site_misheard_and_products_go_to_shops():
    for text in ("ఇంట్లో బ్లాక్‌ షూస్‌ సెర్చ్‌ చేయి", "తనలో బ్లాక్‌ షూస్‌ సూచ్‌ అయ్యి"):
        f = _u(text)
        assert f["intent"] == "SHOP_ONLINE" and f["slots"]["items"][0]["name"] == "black shoes", text
    assert _u("phone cover order karo")["intent"] == "SHOP_ONLINE"
    assert _u("2 biryani order cheyi")["intent"] == "ORDER_DELIVERY"
    assert _u("biryani search cheyi")["intent"] == "ORDER_DELIVERY"
    assert _u("Charminar ki route chupinchu")["intent"] == "NAVIGATE"


def test_play_songs_in_hindi_also_when_heard_as_bachao():
    f = _u("स्पॉटिफ़ाई में अर्जित सिंह के गाने बचाओ")
    assert f["intent"] == "PLAY_MEDIA" and f["slots"]["app"] == "spotify" and f["slots"]["media_query"] == "arjit sinh songs"
    assert _u("నలభై మే అనర్జిత్‌ సింగ్‌కె గానే బజావో")["intent"] == "PLAY_MEDIA"
    assert _u("spotify lo arijit songs play cheyi")["slots"]["media_query"] == "arijit songs"


def test_fourth_run_cab_heard_as_kyap_and_hindi_plural_biryani():
    f = _u("చార్మినార్‌ నుంచి సికింద్రాబాద్‌కి క్యాప్‌ బుక్‌ చేయి")
    assert f["slots"]["vehicle_type"] == "cab" and f["slots"]["to_location"] == "Secunderabad"
    items = _u("एक मासाला दोषा और दो बीरजानिया ऑर्डर करो")["slots"]["items"]
    assert items == [{"name": "masala dosa", "quantity": 1}, {"name": "biryani", "quantity": 2}]
    assert not _u("బుక్ మై షో లో ఏం సినిమాలు ఉన్నాయి")["slots"].get("media_query")


# -- fifth test run, 20 Dec: stop the song, "from where I am" in Kannada, cab heard as kaip/car ---------------
def test_stop_next_resume_music_in_four_languages():
    for text, action in [("एल्जिट सिंह की गाने बंद करो", "pause"), ("प्रचेत सिंह के गाने पंद करो", "pause"), ("పాట ఆపు", "pause"),
                         ("ಹಾಡು ನಿಲ್ಲಿಸು", "pause"), ("video pause cheyi", "pause"), ("अगला गाना बजाओ", "next"),
                         ("next song play cheyi", "next"), ("music resume karo", "resume")]:
        f = _u(text)
        assert f["intent"] == "DEVICE_CONTROL" and f["slots"]["device_action"] == action, text
    assert _u("order band karo")["intent"] == "CANCEL_BOOKING"          # no song word: not music
    assert _u("wifi band karo")["slots"]["setting"] == "wifi"


def test_kannada_from_where_i_am_and_cab_spellings():
    for text in ("ಇರುವ ಜಾಗದಿಂದ ಏರ್ಪೋರ್ಟ್ಗೆ ಕ್ಯಾಬ್ ಬುಕ್ ಮಾಡಿ", "ಇರುವ ಸಾಗದಿಂದ ಏರ್ಪೋರ್ಡ್ಗೆ ಕ್ಯಾಬ್ ಬುಕ್ ಮಾಡಿ"):
        f = _u(text)
        assert f["intent"] == "BOOK_RIDE" and f["slots"]["from_location"] == "Current location", text
        assert f["slots"]["to_location"] == "Airport" and f["slots"]["vehicle_type"] == "cab"
    assert _u("यहां से चार्मिनार तक कैप बुक करो")["slots"]["vehicle_type"] == "cab"
    assert _u("ಬಾ ಜಾಗದಿಂದ ಕ್ಯಾರ್ ಬುಕ್ ಮಾಡಿ")["slots"]["from_location"] == "Current location"
    assert _u("त्यूप पर अर्चित सिंह के गाने बजाओ")["slots"]["media_query"] == "archit sinh songs"
