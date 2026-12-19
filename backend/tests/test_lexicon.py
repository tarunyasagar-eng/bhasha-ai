"""Slot value normalisation: what the dialog manager and executor actually receive."""
from datetime import datetime, timedelta, timezone

import pytest

from app import lexicon, nlu_local

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 18, 20, 0, tzinfo=IST)          # a Friday, 8 pm


@pytest.mark.parametrize("raw,expected", [
    ("Whitefieldge", "Whitefield"), ("Majestic", "Majestic"), ("majestic inda", "Majestic"),
    ("silk boardinda", "Silk Board"), ("Ameerpetki", "Ameerpet"), ("ಮೆಜೆಸ್ಟಿಕ್", "Majestic"),
    ("ಮೆಜೆಸ್ಟಿಕ್‌ನಿಂದ", "Majestic"), ("नोएडा", "Noida"), ("koramangla", "Koramangala"),
    ("ganesh nagar", "Ganesh Nagar"), ("Bridge", "Bridge"), ("connaught place se", "Connaught Place"),
])
def test_place(raw, expected):
    assert lexicon.place(raw) == expected


@pytest.mark.parametrize("raw,n", [("ibbaru jana", 2), ("do log", 2), ("mugguru", 3), ("3 tickets", 3),
                                   ("ಇಬ್ಬರು", 2), ("eradu", 2), ("two people", 2), ("teen", 3)])
def test_number(raw, n):
    assert lexicon.number(raw) == n


@pytest.mark.parametrize("date,time,expected", [
    ("naale", "belige 9 ge", "2026-12-19T09:00"),
    ("kal", "shaam 6 baje", "2026-12-19T18:00"),
    ("repu", "udayam 9 gantalaki", "2026-12-19T09:00"),
    (None, "9 ge", "2026-12-19T09:00"),               # 9 am already passed today → tomorrow
    (None, "raatri 10 ge", "2026-12-18T22:00"),
    ("ivattu", "sanje 6 ge", "2026-12-18T18:00"),     # explicit "today" is respected, never moved silently
    ("naadiddu", None, "2026-12-20T09:00"),
    (None, "saade 9 baje", "2026-12-19T09:30"),
    (None, "at 7 in the evening", "2026-12-19T19:00"),
    ("on monday", "at 10", "2026-12-21T10:00"),
    (None, "10:30 baje", "2026-12-19T10:30"),
    (None, "ಸಂಜೆ 6 ಗಂಟೆಗೆ", "2026-12-19T18:00"),
])
def test_datetime(date, time, expected):
    assert lexicon.datetime_from(date, time, NOW)[:16] == expected


def test_now():
    assert lexicon.datetime_from(None, "abhi", NOW)[:16] == "2026-12-18T20:00"


def test_categoricals():
    assert lexicon.vehicle("bike taxi") == "bike" and lexicon.vehicle("rickshaw") == "auto"
    assert lexicon.mode("BMTC bus") == "bus" and lexicon.mode("ಮೆಟ್ರೋ") == "metro"
    assert lexicon.address("mane ge") == "Home"


@pytest.mark.parametrize("text,lang", [("Majestic inda Whitefield ge ticket book maadi", "kn"),
                                       ("Noida ke liye auto book karo", "hi"),
                                       ("Ameerpet ki auto kavali", "te"), ("book a cab to the airport", "en"),
                                       ("ಎರಡು dosa order ಮಾಡಿ", "kn"), ("मेरा ऑर्डर कहाँ है", "hi")])
def test_detect_lang(text, lang):
    assert lexicon.detect_lang(text.split()) == lang


def test_clean_words_keeps_refs_and_times():
    assert lexicon.clean_words("Cancel TKT-AB12CD, at 9:30!") == ["Cancel", "TKT-AB12CD", "at", "9:30"]


def test_build_slots_from_tagged_spans():
    sp = [("FROM", "Majestic inda"), ("TO", "Whitefieldge"), ("DATE", "naale"), ("TIME", "belige 9 ge"),
          ("PAX", "ibbaru jana"), ("MODE", "metro")]
    s = nlu_local.build_slots(sp, "BOOK_TRANSIT_TICKET", NOW)
    assert (s["from_location"], s["to_location"], s["passengers"], s["transit_mode"]) == ("Majestic", "Whitefield", 2, "metro")
    assert s["travel_datetime"].startswith("2026-12-19T09:00")


def test_items_pair_quantity_with_following_item():
    sp = [("QTY", "eradu"), ("ITEM", "masala dosa"), ("ITEM", "filter coffee"), ("QTY", "3"), ("ITEM", "idli")]
    items = nlu_local.build_slots(sp, "ORDER_DELIVERY", NOW)["items"]
    assert items == [{"name": "masala dosa", "quantity": 2}, {"name": "filter coffee", "quantity": 1},
                     {"name": "idli", "quantity": 3}]


def test_spans_from_bio():
    words = ["Majestic", "inda", "Silk", "Board", "ge"]
    tags = ["B-FROM", "O", "B-TO", "I-TO", "O"]
    assert nlu_local.spans(words, tags) == [("FROM", "Majestic"), ("TO", "Silk Board")]


def test_replies_follow_language():
    assert nlu_local.build_reply("kn", "needs_info", ["to_location"], None) == "ಎಲ್ಲಿಗೆ ಹೋಗಬೇಕು?"
    assert "Confirm करूँ" in nlu_local.build_reply("hi", "awaiting_confirmation", [], "Auto from A to B")


# ---------------------------------------------------------------- yes / no safety net
@pytest.mark.parametrize("text,expected", [
    ("houdu", "yes"), ("haan kar do", "yes"), ("avunu", "yes"), ("ok book it", "yes"), ("ಹೌದು", "yes"),
    ("beda", "no"), ("nahi", "no"), ("vaddu", "no"), ("nope", "no"), ("illa beda", "no"),
    ("haan nahi", "no"),            # "no" wins when both appear
    ("ok cancel maadi", "no"),
    ("Majestic inda Whitefield ge metro ticket beku naale", None),   # long sentences are not yes/no
    ("hmm", None),
])
def test_yes_no(text, expected):
    assert lexicon.yes_no(text.split()) == expected


def test_confirmation_safety_net(monkeypatch):
    from app import nlu_local
    pending = {"intent": "BOOK_TICKET", "slots": {"from_location": "Majestic"}, "stage": "awaiting_confirmation"}

    class Fake:                     # a model that wrongly hears "yes"
        cfg = {"base_model": "fake"}
        def __init__(self, label, p): self.label, self.p = label, p
        def __call__(self, words): return self.label, self.p, ["O"] * len(words), [1.0] * len(words)

    monkeypatch.setattr(nlu_local, "_get", lambda: Fake("AFFIRM", 0.99))
    assert nlu_local.understand("beda", pending, NOW)["dialog_act"] == "deny"
    monkeypatch.setattr(nlu_local, "_get", lambda: Fake("AFFIRM", 0.6))
    assert nlu_local.understand("chalo", pending, NOW)["dialog_act"] == "unclear"     # unsure -> ask again
    monkeypatch.setattr(nlu_local, "_get", lambda: Fake("UNKNOWN", 0.5))
    assert nlu_local.understand("haan ji", pending, NOW)["dialog_act"] == "confirm"


@pytest.mark.parametrize("heard,expected", [
    ("Cookat Pali", "Kukatpally"), ("Kukatpallyki", "Kukatpally"), ("charminaar", "Charminar"),
    ("Hytech City", "Hitech City"), ("Banjara Hill", "Banjara Hills"), ("Ameer pet", "Ameerpet"),
    ("Some New Place", "Some New Place"),       # unknown places are kept, not forced onto a wrong match
])
def test_sound_alike_places(heard, expected):
    assert lexicon.place(heard) == expected


def test_language_hint_from_speech_recogniser():
    words = "Charminar to Kukatpally cab book".split()     # no language clues in the words themselves
    assert lexicon.detect_lang(words) == "en"
    assert lexicon.detect_lang(words, "te-IN") == "te"
    assert lexicon.detect_lang(["చార్మినార్"], "hi-IN") == "te"   # native script beats the hint


def test_no_plus_new_details_is_a_correction(monkeypatch):
    from app import nlu_local
    pending = {"intent": "BOOK_RIDE", "slots": {"from_location": "Charminar", "to_location": "Palekhi"},
               "stage": "awaiting_confirmation"}

    class Fake:
        cfg = {"base_model": "fake"}
        def __call__(self, words):
            tags = ["O", "B-FROM", "O", "B-TO", "I-TO"]
            return "UNKNOWN", 0.5, tags, [1.0] * len(words)

    monkeypatch.setattr(nlu_local, "_get", lambda: Fake())
    f = nlu_local.understand("No Charminar to Cookat Pali", pending, NOW)
    assert f["dialog_act"] == "provide_info"
    assert f["slots"]["to_location"] == "Kukatpally"
