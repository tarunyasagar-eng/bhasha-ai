"""Our own understanding model: MuRIL joint intent + slot tagger (training/nlu), run with ONNX Runtime.

No API, no GPU: one int8 forward pass on CPU per utterance. Produces the same frame shape as the
Claude path in nlu.py, so the dialog manager doesn't care which one ran.
"""
import json
import os
from datetime import datetime
from pathlib import Path

import re

import numpy as np

from app import lexicon

BACKEND_DIR = Path(__file__).resolve().parent.parent
TASK_INTENTS = {"BOOK_TRANSIT_TICKET", "BOOK_RIDE", "ORDER_DELIVERY", "SET_REMINDER", "NAVIGATE",
                "CHECK_STATUS", "CANCEL_BOOKING", "SHOP_ONLINE", "BOOK_MOVIE", "SEND_MESSAGE", "PLAY_MEDIA",
                "DEVICE_CONTROL"}

REPLIES = {
    "kn": {"from_location": "ಎಲ್ಲಿಂದ ಹೊರಡಬೇಕು?", "to_location": "ಎಲ್ಲಿಗೆ ಹೋಗಬೇಕು?", "items": "ಏನು order ಮಾಡಬೇಕು?",
           "reminder_text": "ಏನು ನೆನಪಿಸಬೇಕು?", "reminder_datetime": "ಯಾವಾಗ ನೆನಪಿಸಬೇಕು?",
           "confirm": "{summary}. Confirm ಮಾಡಲಾ?", "guess": "ನಿಮಗೆ ಇದು ಬೇಕಾ: {summary}?", "unclear": "ಕ್ಷಮಿಸಿ, ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ಇನ್ನೊಮ್ಮೆ ಹೇಳಿ.",
           "smalltalk": "ನಮಸ್ಕಾರ! Ticket, auto ಅಥವಾ food order, ಏನು ಬೇಕು?", "ok": "ಸರಿ.", "cancelled": "ಸರಿ, ಅದನ್ನು ಮಾಡುವುದಿಲ್ಲ.",
           "nothing_pending": "ಈಗ confirm ಮಾಡಲು ಏನೂ ಇಲ್ಲ. ಏನು ಮಾಡಬೇಕು?", "movie": "ಯಾವ movie?",
           "contact": "ಯಾರಿಗೆ message ಕಳಿಸಬೇಕು?", "message_text": "Message ಅಲ್ಲಿ ಏನು ಬರೆಯಬೇಕು?"},
    "hi": {"from_location": "कहाँ से निकलना है?", "to_location": "कहाँ जाना है?", "items": "क्या order करना है?",
           "reminder_text": "किस बात की याद दिलाऊँ?", "reminder_datetime": "कब याद दिलाऊँ?",
           "confirm": "{summary}. Confirm करूँ?", "guess": "क्या आपका मतलब है: {summary}?", "unclear": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। फिर से बोलिए।",
           "smalltalk": "नमस्ते! Ticket, auto या खाना, क्या चाहिए?", "ok": "ठीक है।", "cancelled": "ठीक है, नहीं करता।",
           "nothing_pending": "अभी confirm करने के लिए कुछ नहीं है। क्या करना है?", "movie": "कौन सी movie?",
           "contact": "किसको message भेजना है?", "message_text": "Message में क्या लिखूँ?"},
    "te": {"from_location": "ఎక్కడి నుంచి బయలుదేరాలి?", "to_location": "ఎక్కడికి వెళ్ళాలి?", "items": "ఏమి order చేయాలి?",
           "reminder_text": "ఏమి గుర్తు చేయాలి?", "reminder_datetime": "ఎప్పుడు గుర్తు చేయాలి?",
           "confirm": "{summary}. Confirm చేయనా?", "guess": "మీ ఉద్దేశం ఇదేనా: {summary}?", "unclear": "క్షమించండి, సరిగ్గా వినపడలేదు. మళ్ళీ చెప్పండి.",
           "smalltalk": "నమస్కారం! Ticket, auto లేదా food order, ఏం కావాలి?", "ok": "సరే.", "cancelled": "సరే, అది చేయను.",
           "nothing_pending": "ఇప్పుడు confirm చేయడానికి ఏమీ లేదు. ఏం చేయాలి?", "movie": "ఏ movie?",
           "contact": "ఎవరికి message పంపాలి?", "message_text": "Message లో ఏమి రాయాలి?"},
    "en": {"from_location": "Where are you starting from?", "to_location": "Where do you want to go?",
           "items": "What would you like to order?", "reminder_text": "What should I remind you about?",
           "reminder_datetime": "When should I remind you?", "confirm": "{summary}. Shall I confirm?", "guess": "Did you mean: {summary}?",
           "unclear": "Sorry, I didn't catch that. Please say it again.",
           "smalltalk": "Hello! Tickets, rides or food: what do you need?", "ok": "Okay.", "cancelled": "Okay, I won't do that.",
           "nothing_pending": "There's nothing waiting for a yes right now. What would you like to do?",
           "movie": "Which movie?", "contact": "Who should I send it to?", "message_text": "What should the message say?"},
}
BCP47 = {"kn": "kn-IN", "hi": "hi-IN", "te": "te-IN", "en": "en-IN"}


def model_dir() -> Path:
    p = Path(os.getenv("NLU_MODEL", "models/voxnova-nlu"))
    return p if p.is_absolute() else BACKEND_DIR / p


def available() -> bool:
    d = model_dir()
    return (d / "model.onnx").exists() and (d / "tokenizer.json").exists() and (d / "config.json").exists()


class _Model:
    def __init__(self, d: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_truncation(self.cfg.get("max_len", 64))
        self.tok.no_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.getenv("NLU_THREADS", "4"))
        self.sess = ort.InferenceSession(str(d / "model.onnx"), so, providers=["CPUExecutionProvider"])
        self.intents, self.tags, self.T = self.cfg["intents"], self.cfg["tags"], float(self.cfg.get("temperature", 1.0))

    def __call__(self, words):
        enc = self.tok.encode(words, is_pretokenized=True)
        ids = np.array([enc.ids], dtype=np.int64)
        mask = np.array([enc.attention_mask], dtype=np.int64)
        il, sl = self.sess.run(None, {"input_ids": ids, "attention_mask": mask})
        z = il[0] / self.T
        p_int = np.exp(z - z.max()); p_int /= p_int.sum()
        s = sl[0]; p_slot = np.exp(s - s.max(-1, keepdims=True)); p_slot /= p_slot.sum(-1, keepdims=True)
        word_tags, word_conf, prev = ["O"] * len(words), [1.0] * len(words), None
        for j, w in enumerate(enc.word_ids):
            if w is not None and w != prev:
                k = int(p_slot[j].argmax()); word_tags[w] = self.tags[k]; word_conf[w] = float(p_slot[j, k])
            prev = w
        k = int(p_int.argmax())
        self.last_probs = {name: float(p) for name, p in zip(self.intents, p_int)}   # for "did you mean ...?"
        return self.intents[k], float(p_int[k]), word_tags, word_conf


_model: _Model | None = None


APP_NAMES = {"swiggy", "zomato", "blinkit", "zepto", "instamart", "bigbasket", "uber", "ola", "rapido", "namma yatri",
             "amazon", "flipkart", "myntra", "meesho", "redbus", "irctc", "bookmyshow", "youtube", "whatsapp"}
NEW_TYPES = {"SHOP_ONLINE", "BOOK_MOVIE", "SEND_MESSAGE", "PLAY_MEDIA", "DEVICE_CONTROL"}
_extra: _Model | None = None
_extra_tried = False


def _get_extra() -> _Model | None:
    """The second model (17 request types). On our recorded clips it was worse than the main model at the original
    tasks, so it only decides when a word points to a newer type (see lexicon.NEW_TASK_CUES)."""
    global _extra, _extra_tried
    if not _extra_tried:
        _extra_tried = True
        d = Path(os.getenv("NLU_MODEL_NEWTYPES", "models/voxnova-nlu-newtypes"))
        d = d if d.is_absolute() else BACKEND_DIR / d
        if os.getenv("NLU_NEWTYPES", "true").lower() == "true" and all((d / f).exists() for f in
                                                                       ("model.onnx", "tokenizer.json", "config.json")):
            _extra = _Model(d)
    return _extra


def _get() -> _Model:
    global _model
    if _model is None:
        _model = _Model(model_dir())
    return _model


def spans(words, tags):
    out, cur = [], None
    for w, t in zip(words + [""], tags + ["O"]):
        if cur and not (t.startswith("I-") and t[2:] == cur[0]):
            out.append((cur[0], " ".join(cur[1]))); cur = None
        if t.startswith("B-") or (t.startswith("I-") and cur is None):
            cur = (t[2:], [w])
        elif t.startswith("I-") and cur:
            cur[1].append(w)
    return out


def build_slots(sp, intent, now, native_sp=None):
    """native_sp: the same spans in the original script, used first for place names we know natively."""
    native = dict(enumerate(native_sp or []))
    s = {"from_location": None, "to_location": None, "transit_mode": None, "passengers": None,
         "travel_datetime": None, "vehicle_type": None, "items": [], "delivery_address": None,
         "reminder_text": None, "reminder_datetime": None, "reference_id": None,
         "app": None, "movie": None, "contact": None, "message_text": None, "media_query": None, "setting": None,
         "device_action": None}
    date_t = " ".join(v for k, v in sp if k == "DATE") or None
    time_t = " ".join(v for k, v in sp if k == "TIME") or None
    qty = None
    for i, (k, v) in enumerate(sp):
        nv = native.get(i, (k, v))[1]
        if k == "FROM":
            s["from_location"] = (nv != v and lexicon.known_place(nv)) or lexicon.place(v)
        elif k == "TO":
            s["to_location"] = (nv != v and lexicon.known_place(nv)) or lexicon.place(v)
        elif k == "PAX":
            # A later span can hold the number when the model also marks "naavu" (we) as part of the count.
            s["passengers"] = lexicon.number(v) or s.get("passengers")
        elif k == "MODE":
            s["transit_mode"] = lexicon.mode(v)
        elif k == "VEHICLE":
            s["vehicle_type"] = lexicon.vehicle(v)
        elif k == "QTY":
            qty = lexicon.number(v) or 1
        elif k == "ITEM":
            s["items"].append({"name": lexicon.item(v), "quantity": qty or 1}); qty = None
        elif k == "ADDRESS":
            s["delivery_address"] = lexicon.address(v)
        elif k == "REMIND":
            s["reminder_text"] = v
        elif k == "REF":
            s["reference_id"] = v.upper()
        elif k == "APP":
            s["app"] = lexicon.romanize(nv).lower() if nv != v else v.lower()
        elif k == "MOVIE":
            s["movie"] = v.title() if v.isascii() else v
        elif k == "CONTACT":
            s["contact"] = nv
        elif k == "MESSAGE":
            s["message_text"] = nv
        elif k == "QUERY":
            s["media_query"] = lexicon.media_query(nv) or v
        elif k == "SETTING":
            s["setting"] = {"awaaz": "volume", "sound": "volume", "screen brightness": "brightness"}.get(v.lower(), v.lower())
    if date_t or time_t:
        key = "reminder_datetime" if intent == "SET_REMINDER" else "travel_datetime"
        s[key] = lexicon.datetime_from(date_t, time_t, now)
    # The main model has no app tag: "swiggy lo biryani" tags Swiggy as an item. App names choose the app instead.
    apps = [i for i in s["items"] if i["name"].lower() in APP_NAMES]
    if apps:
        s["app"] = s.get("app") or apps[0]["name"].lower()
        s["items"] = [i for i in s["items"] if i not in apps]
    if qty and not s.get("passengers") and intent in ("BOOK_TRANSIT_TICKET", "BOOK_RIDE", "BOOK_MOVIE"):
        s["passengers"] = qty          # "eradu bus tickets": a count with no item is the number of tickets
    return s


CONFIRM_MIN = float(os.getenv("NLU_CONFIRM_MIN", "0.9"))
GUESS_MIN = float(os.getenv("NLU_GUESS_MIN", "0.15"))
_GUESS_SLOTS = {"NAVIGATE": {"TO"}, "BOOK_RIDE": {"FROM", "TO", "VEHICLE"}, "BOOK_TRANSIT_TICKET": {"FROM", "TO", "MODE"},
                "ORDER_DELIVERY": {"ITEM"}, "SET_REMINDER": {"REMIND"}}


def _best_guess(keys: set, probs: dict) -> str | None:
    """When the model can't place a request, a likely task from the details it did pick up, to ask "did you mean
    ...?" about (never run without a yes). None when nothing points to a task: then we ask to repeat."""
    alt = max((i for i in TASK_INTENTS if i in probs), key=probs.get, default=None)
    if alt and probs[alt] >= GUESS_MIN and keys & _GUESS_SLOTS.get(alt, {"__"}):
        return alt
    if "ITEM" in keys:
        return "ORDER_DELIVERY"
    if "REMIND" in keys:
        return "SET_REMINDER"
    if keys & {"FROM", "TO"}:
        if "MODE" in keys:
            return "BOOK_TRANSIT_TICKET"
        if "VEHICLE" in keys:
            return "BOOK_RIDE"
        return "NAVIGATE" if "TO" in keys else None
    return None


def understand(text: str, pending: dict | None, now: datetime, lang_hint: str | None = None) -> dict:
    words = lexicon.clean_words(text)
    if not words:
        raise ValueError("empty transcript")
    m = _get()
    # Native-script transcripts are converted to everyday Roman spelling first: the model learned mostly from
    # Roman-letter code-mixed text (84.5% vs 61.3% intent accuracy on native-script input in our test).
    rom = lexicon.fix_roman([lexicon.romanize(w) for w in words])
    label, p_intent, tags, tag_conf = m(rom)
    if lexicon.new_task_cue(rom) and not (pending and pending.get("stage") == "awaiting_confirmation"):
        extra = _get_extra()
        if extra is not None:
            e = extra(rom)
            if e[0] in NEW_TYPES:
                label, p_intent, tags, tag_conf = e
                m = extra
    sp = spans(rom, tags)
    native_sp = spans(words, tags) if rom != words else None
    slot_conf = [c for c, t in zip(tag_conf, tags) if t != "O"]
    conf = p_intent * (float(np.mean(slot_conf)) ** 0.5 if slot_conf else 1.0)
    lang = lexicon.detect_lang(words, lang_hint)
    if pending and pending.get("lang") and lang == "en" and not lang_hint and not _clearly_english(words):
        lang = pending["lang"]          # "No, Charminar to Kukatpally" mid-conversation keeps the user's language

    pending_intent = pending["intent"] if pending else None
    if label == "AFFIRM":
        act, intent = "confirm", pending_intent or "UNKNOWN"
    elif label == "DENY" or (label == "CANCEL_BOOKING" and pending and len(words) <= 3
                             and not any(k == "REF" for k, _ in sp)):
        act, intent = "deny", pending_intent or "UNKNOWN"
    elif label == "INFORM":
        act, intent = ("provide_info", pending_intent) if pending else ("unclear", "UNKNOWN")
    elif label == "SMALLTALK":
        act, intent = "smalltalk", "UNKNOWN"
    elif label == "UNKNOWN":
        act, intent = "unclear", "UNKNOWN"
    else:
        act, intent = ("provide_info" if label == pending_intent else "new_request"), label

    # Two requests the models keep missing, decided from the words: "blinkit open cheyi" (open an app, also when its
    # name was misheard) and "em cinema undi" (films showing, which is BookMyShow, not YouTube).
    confirming = bool(pending and pending.get("stage") == "awaiting_confirmation")
    app = lexicon.app_named(rom)
    rule = None
    keys = {k for k, _ in sp}
    if not confirming and app and lexicon.wants_open(rom) and not keys & {"ITEM", "FROM", "TO", "QUERY", "MOVIE"}:
        act, intent, label = "new_request", "DEVICE_CONTROL", "DEVICE_CONTROL"
        sp = [(k, v) for k, v in sp if k not in ("ITEM",)] + [("APP", app)]
        native_sp = None                         # spans changed: keep native names out of step
    elif (not confirming and lexicon.movie_request(rom)
          and label not in ("CHECK_STATUS", "CANCEL_BOOKING", "AFFIRM", "DENY", "SET_REMINDER")):
        act, intent, label = "new_request", "BOOK_MOVIE", "BOOK_MOVIE"
    elif not confirming and lexicon.media_control(rom):
        # "arijit singh ke gaane band karo", "paata aapu", "next song": control what is playing
        act, intent, label = "new_request", "DEVICE_CONTROL", "DEVICE_CONTROL"
        rule = ("media", lexicon.media_control(rom))
    elif not confirming and label == "NAVIGATE" and lexicon.ride_request(rom):
        act, intent, label = "new_request", "BOOK_RIDE", "BOOK_RIDE"      # "iruva jaagadinda airport ge cab book maadi"
    elif not confirming and lexicon.play_request(rom) and label not in ("CANCEL_BOOKING", "SET_REMINDER", "SEND_MESSAGE"):
        # "spotify lo arijit songs play cheyi", "arijit singh ke gaane bajao" (heard "bachao"): play, whatever else
        # the model thought (it read these as a trip or a food order).
        act, intent, label = "new_request", "PLAY_MEDIA", "PLAY_MEDIA"
        rule = ("play", app if app in lexicon.MEDIA_APPS else None)
    elif (not confirming and lexicon.search_request(rom)
          and (app in lexicon.SHOP_APPS or (app is None and not keys & {"FROM", "TO"} and (
              label == "SHOP_ONLINE" or lexicon.is_product(lexicon.rest_words(rom, None)))))):
        # (with no shop named, only for things shops sell: "hotel room search" is not a shopping request)
        # "myntra lo black shoes search cheyi" (also with the site misheard): search a shop for it.
        act, intent, label = "new_request", "SHOP_ONLINE", "SHOP_ONLINE"
        rule = ("shop", app)

    guessed = False
    if act == "unclear" and not pending:
        g = _best_guess({k for k, _ in sp}, getattr(m, "last_probs", {}))
        if g:
            act, intent, guessed = "new_request", g, True

    # Safety net for money: at the confirmation step a clear yes/no word decides ("no" wins), and the
    # model alone may only confirm when it is very sure; otherwise we ask again.
    if pending and pending.get("stage") == "awaiting_confirmation":
        yn = lexicon.yes_no(rom) or lexicon.yes_no(words)
        corrected = any(k in ("FROM", "TO", "DATE", "TIME", "PAX", "MODE", "VEHICLE", "ITEM", "ADDRESS")
                        for k, _ in sp)
        if corrected and label not in ("CANCEL_BOOKING",):
            # "No, Charminar to Kukatpally": a correction, not a refusal. Update the booking and confirm again.
            act, intent = "provide_info", pending_intent
        elif yn == "no":
            act, intent = "deny", pending_intent
        elif yn == "yes" and label not in ("DENY", "CANCEL_BOOKING"):
            act, intent = "confirm", pending_intent
        elif act == "confirm" and p_intent < CONFIRM_MIN:
            act, intent = "unclear", pending_intent

    slots = build_slots(sp, intent, now, native_sp)
    if slots.get("items"):                       # an app heard as an item ("billinkid") chooses the app instead
        named = [i for i in slots["items"] if lexicon.app_named([i["name"]])]
        if named:
            slots["app"] = slots.get("app") or lexicon.app_named([named[0]["name"]])
            slots["items"] = [i for i in slots["items"] if i not in named]
    slots["items"] = [i for i in slots.get("items") or [] if not (lexicon.is_pack_word(i["name"])
                                                                  or lexicon.is_filler_item(i["name"]))]
    if intent == "ORDER_DELIVERY" and not slots.get("items") and (slots.get("from_location") or slots.get("to_location")):
        # "patme se nikal kar sirf biryani order karo": the model read "X se ... Y" as a trip. In a food order
        # those words are the food.
        for v in (slots.get("to_location"), slots.get("from_location")):
            words_v = [w for w in (v or "").split() if not lexicon.is_filler_item(w)]
            name = lexicon.item(" ".join(words_v)) if words_v else None
            if name and name.lower() in lexicon.KNOWN_FOOD:
                slots["items"] = [{"name": name, "quantity": 1}]
                break
        slots["from_location"] = slots["to_location"] = None
    if intent == "ORDER_DELIVERY" and not slots.get("items"):
        slots["items"] = lexicon.items_from_words(rom) or lexicon.items_from_words(words)
    if (slots.get("items") and all(lexicon.is_product(i["name"]) for i in slots["items"])
            and (intent == "ORDER_DELIVERY" or (intent == "BOOK_RIDE" and not slots.get("to_location")))):
        intent = "SHOP_ONLINE"                   # "black shoes" is a shop, not Swiggy, Blinkit or a ride
        what, items = lexicon.rest_words(rom, None), slots["items"]
        what = re.sub(r"\b(order|kharido|konu|konandi|tago|tagondu|beku|kavali|chahiye)\b", "", what).strip()
        ws = what.split()
        last = max((i for i, w in enumerate(ws) if w in lexicon.PRODUCT_WORDS), default=-1)
        what = " ".join(ws[:last + 1])           # "black shoes such ayyi" -> "black shoes"
        slots = {k: None for k in slots}
        slots.update(items=[{"name": what, "quantity": 1}] if lexicon.is_product(what) else items,
                     app=app if app in lexicon.SHOP_APPS else None)
    if intent in ("BOOK_RIDE", "NAVIGATE"):
        # "naa location nunchi X ki auto", "illinda X ge", or no pickup at all: start from where the user is.
        frm = (slots.get("from_location") or "").lower()
        here_said = lexicon.is_here(" ".join(rom)) and (not frm or frm in lexicon.HERE_LEFTOVERS or lexicon.is_here(frm))
        heard_here = frm in ("jagad", "jaagad", "sagad", "jaaga", "jaga")      # "<misheard iruva> jaagadinda"
        if here_said or heard_here or lexicon.is_here(frm) or (not frm and slots.get("to_location")):
            slots["from_location"] = lexicon.HERE if intent == "BOOK_RIDE" else None
        if lexicon.is_here(slots.get("to_location")):
            slots["to_location"] = None
    if rule:                                     # decided from the words above: take the slots from the words too
        what = lexicon.rest_words(rom, rule[1] or app)
        slots = {k: None for k in slots}
        if rule[0] == "media":
            slots.update(app=app if app in lexicon.MEDIA_APPS else "youtube", device_action=rule[1])
        elif rule[0] == "play":
            slots.update(media_query=lexicon.media_query(what) or "songs", app=rule[1])
        else:
            slots.update(items=[{"name": what, "quantity": 1}] if what else [], app=app)
    if app and not slots.get("app") and intent in ("ORDER_DELIVERY", "SHOP_ONLINE", "BOOK_RIDE", "DEVICE_CONTROL"):
        slots["app"] = app
    if intent == "BOOK_MOVIE" and slots.get("media_query"):
        slots["media_query"] = None              # "em sinimalu" is the question, not a search
    if intent == "DEVICE_CONTROL" and not (rule and rule[0] == "media"):
        slots["device_action"] = lexicon.device_action(words) or ("open" if slots.get("app") else None)
    if act == "confirm" and pending:
        slots = pending["slots"]
    # Places matched by sound rather than heard exactly ("Erbal" -> Hebbal) are confirmed even for free actions.
    sounds_like = [v for k, v in (native_sp or sp) if k in ("FROM", "TO") and lexicon.is_sound_guess(v)]
    langs = [lang] + (["en"] if lang != "en" and any(w.isascii() and w.isalpha() for w in words) else [])
    return {
        "dialog_act": act, "intent": intent, "slots": slots, "confidence": round(conf, 4),
        "guessed": guessed, "places_by_sound": sounds_like,
        "detected_languages": langs, "english_gloss": "",
        "reply": None,                       # filled by build_reply() once the dialog state is known
        "reply_language": BCP47[lang], "lang": lang, "model_intent": label,
        "tagged": [[w, t] for w, t in zip(rom, tags)],
        "romanized": " ".join(rom) if rom != words else None,
        "nlu_provider": f"LOCAL {m.cfg.get('base_model', 'model')} (ONNX {m.cfg.get('onnx_format', 'int8').split(' (')[0]})",
    }


_EN = {"the", "please", "my", "is", "want", "book", "a", "for", "me", "i", "and", "of", "can", "you", "what", "where"}
DONE = {"kn": "ಆಯ್ತು! ", "hi": "हो गया! ", "te": "అయిపోయింది! ", "en": ""}


def _clearly_english(words) -> bool:
    return sum(w.lower() in _EN for w in words) >= 2


def done_prefix(lang: str) -> str:
    return DONE.get(lang, "")


def build_reply(lang: str, status: str, missing: list, preview: str | None, guessed: bool = False) -> str:
    r = REPLIES.get(lang, REPLIES["en"])
    if status == "awaiting_confirmation" and guessed:
        return r["guess"].format(summary=preview or "")
    if status == "needs_info" and missing:
        return r.get(missing[0], r["unclear"])
    if status == "awaiting_confirmation":
        return r["confirm"].format(summary=preview or "")
    if status == "unclear":
        return r["unclear"]
    if status == "smalltalk":
        return r["smalltalk"]
    if status == "cancelled":
        return r["cancelled"]
    if status == "nothing_pending":
        return r["nothing_pending"]
    return r["ok"]
