"""What the desktop assistant says, in Telugu, Hindi, Kannada and English (code-mixed the way people speak).
The English line is also what is spoken when Windows has no voice for the language."""
from __future__ import annotations

SITE = {"swiggy": "Swiggy", "uber": "Uber", "maps": "Google Maps"}

M = {
    "opening": {
        "en": "Opening {site}. I'll stop before the final step.",
        "hi": "{site} खोल रहा हूँ। आख़िरी step से पहले रुकूँगा।",
        "te": "{site} ఓపెన్ చేస్తున్నా. చివరి step ముందు ఆగుతాను.",
        "kn": "{site} ಓಪನ್ ಮಾಡ್ತಿದ್ದೀನಿ. ಕೊನೆಯ step ಮುಂಚೆ ನಿಲ್ಲುತ್ತೇನೆ.",
    },
    "ready_food": {
        "en": "Your cart is ready{total}. Check the address and press Proceed to Pay yourself.",
        "hi": "Cart तैयार है{total}। Address check करके Proceed to Pay आप दबाइए।",
        "te": "Cart రెడీ{total}. Address చూసి Proceed to Pay మీరే నొక్కండి.",
        "kn": "Cart ರೆಡಿ{total}. Address ನೋಡಿ Proceed to Pay ನೀವೇ ಒತ್ತಿ.",
    },
    "ready_ride": {
        "en": "{option} is selected{fare}. Check pickup and drop, then press Request yourself.",
        "hi": "{option} चुन लिया{fare}। Pickup और drop देखकर Request आप दबाइए।",
        "te": "{option} select చేశా{fare}. Pickup, drop చూసి Request మీరే నొక్కండి.",
        "kn": "{option} select ಮಾಡಿದೆ{fare}. Pickup, drop ನೋಡಿ Request ನೀವೇ ಒತ್ತಿ.",
    },
    "page_open": {
        "en": "{site} is open.", "hi": "{site} खुल गया।", "te": "{site} ఓపెన్ అయింది.", "kn": "{site} ಓಪನ್ ಆಯ್ತು.",
    },
    "no_ticket_site": {
        "en": "Metro and city bus tickets can't be booked on a website, so here is the route in Google Maps.",
        "hi": "Metro और bus ticket website पर book नहीं होते, इसलिए Google Maps में route दिखा रहा हूँ।",
        "te": "Metro, bus tickets website లో book అవ్వవు, అందుకే Google Maps లో route చూపిస్తున్నా.",
        "kn": "Metro, bus ticket website ನಲ್ಲಿ book ಆಗಲ್ಲ, ಅದಕ್ಕೆ Google Maps ನಲ್ಲಿ route ತೋರಿಸ್ತಿದ್ದೀನಿ.",
    },
    "no_coords": {
        "en": "I don't know that place well enough for Uber, so here is the route in Google Maps.",
        "hi": "Uber के लिए ये जगह पक्की नहीं मिली, इसलिए Google Maps में route दिखा रहा हूँ।",
        "te": "Uber కోసం ఆ place సరిగ్గా దొరకలేదు, అందుకే Google Maps లో route చూపిస్తున్నా.",
        "kn": "Uber ಗೆ ಆ place ಸರಿಯಾಗಿ ಸಿಗಲಿಲ್ಲ, ಅದಕ್ಕೆ Google Maps ನಲ್ಲಿ route ತೋರಿಸ್ತಿದ್ದೀನಿ.",
    },
    "sign_in": {
        "en": "Please sign in to {site} once in Chrome. After that I can do it for you.",
        "hi": "Chrome में एक बार {site} पर sign in कर लीजिए। फिर मैं कर दूँगा।",
        "te": "Chrome లో ఒక్కసారి {site} sign in చేయండి. తర్వాత నేను చేస్తాను.",
        "kn": "Chrome ನಲ್ಲಿ ಒಮ್ಮೆ {site} sign in ಮಾಡಿ. ಆಮೇಲೆ ನಾನು ಮಾಡ್ತೀನಿ.",
    },
    "address": {
        "en": "Please choose the delivery address, then press Proceed to Pay.",
        "hi": "Delivery address चुनिए, फिर Proceed to Pay दबाइए।",
        "te": "Delivery address select చేసి Proceed to Pay నొక్కండి.",
        "kn": "Delivery address ಆಯ್ಕೆ ಮಾಡಿ Proceed to Pay ಒತ್ತಿ.",
    },
    "cart_has_other_restaurant": {
        "en": "Your Swiggy cart has food from another restaurant. Choose what to keep, then ask me again.",
        "hi": "आपके cart में दूसरे restaurant का खाना है। क्या रखना है चुनिए, फिर दोबारा बोलिए।",
        "te": "మీ cart లో వేరే restaurant food ఉంది. ఏది ఉంచాలో select చేసి మళ్ళీ చెప్పండి.",
        "kn": "ನಿಮ್ಮ cart ನಲ್ಲಿ ಬೇರೆ restaurant food ಇದೆ. ಯಾವುದು ಇಡಬೇಕು ಆಯ್ಕೆ ಮಾಡಿ, ಮತ್ತೆ ಹೇಳಿ.",
    },
    "vehicle_unavailable": {
        "en": "That vehicle type isn't available right now. Please pick one on Uber.",
        "hi": "ये vehicle अभी available नहीं है। Uber पर कोई और चुन लीजिए।",
        "te": "ఆ vehicle ఇప్పుడు available లేదు. Uber లో వేరేది select చేయండి.",
        "kn": "ಆ vehicle ಈಗ available ಇಲ್ಲ. Uber ನಲ್ಲಿ ಬೇರೆ ಆಯ್ಕೆ ಮಾಡಿ.",
    },
    "no_match": {
        "en": "I couldn't find {what} on Swiggy here. Please pick from the results.",
        "hi": "Swiggy पर {what} नहीं मिला। Results में से चुन लीजिए।",
        "te": "Swiggy లో {what} దొరకలేదు. Results లో నుంచి select చేయండి.",
        "kn": "Swiggy ನಲ್ಲಿ {what} ಸಿಗಲಿಲ್ಲ. Results ನಿಂದ ಆಯ್ಕೆ ಮಾಡಿ.",
    },
    "handed_over": {
        "en": "I've taken it as far as I could. Please finish it on the screen.",
        "hi": "जहाँ तक हो सका कर दिया। बाकी screen पर पूरा कर लीजिए।",
        "te": "నేను చేయగలిగినంత చేశా. మిగతాది screen మీద పూర్తి చేయండి.",
        "kn": "ನಾನು ಮಾಡೋಷ್ಟು ಮಾಡಿದೆ. ಉಳಿದದ್ದು screen ಮೇಲೆ ಮುಗಿಸಿ.",
    },
    "orders_open": {
        "en": "Here are your {site} orders.", "hi": "ये रहे आपके {site} orders।",
        "te": "ఇవిగో మీ {site} orders.", "kn": "ಇಲ್ಲಿವೆ ನಿಮ್ಮ {site} orders.",
    },
    "cancel_here": {
        "en": "Here are your {site} orders. Open the one to cancel; you confirm the cancellation.",
        "hi": "ये रहे आपके {site} orders। Cancel करने वाला खोलिए, confirm आप करेंगे।",
        "te": "ఇవిగో మీ {site} orders. Cancel చేయాల్సింది ఓపెన్ చేయండి, confirm మీరే చేయాలి.",
        "kn": "ಇಲ್ಲಿವೆ ನಿಮ್ಮ {site} orders. Cancel ಮಾಡಬೇಕಾದ್ದು ಓಪನ್ ಮಾಡಿ, confirm ನೀವೇ ಮಾಡಿ.",
    },
    "reminder_ask": {
        "en": "Reminder \"{text}\" at {when}. Press Set reminder to save it.",
        "hi": "\"{text}\" का reminder {when} पर। Save करने के लिए Set reminder दबाइए।",
        "te": "\"{text}\" reminder {when} కి. Save చేయడానికి Set reminder నొక్కండి.",
        "kn": "\"{text}\" reminder {when} ಕ್ಕೆ. Save ಮಾಡಲು Set reminder ಒತ್ತಿ.",
    },
    "reminder_set": {
        "en": "Done. I'll remind you at {when}.", "hi": "हो गया। {when} पर याद दिलाऊँगा।",
        "te": "అయిపోయింది. {when} కి గుర్తు చేస్తా.", "kn": "ಆಯ್ತು. {when} ಕ್ಕೆ ನೆನಪಿಸ್ತೀನಿ.",
    },
    "no_extension": {
        "en": "The Chrome extension isn't connected, so I opened the page for you to finish.",
        "hi": "Chrome extension जुड़ा नहीं है, इसलिए page खोल दिया, आगे आप कीजिए।",
        "te": "Chrome extension connect అవ్వలేదు, అందుకే page ఓపెన్ చేశా, మిగతాది మీరు చేయండి.",
        "kn": "Chrome extension connect ಆಗಿಲ್ಲ, ಅದಕ್ಕೆ page ಓಪನ್ ಮಾಡಿದೆ, ಉಳಿದದ್ದು ನೀವು ಮಾಡಿ.",
    },
    "failed": {
        "en": "Something went wrong on the page. Please finish it there.",
        "hi": "Page पर कुछ गड़बड़ हुई। वहीं पूरा कर लीजिए।",
        "te": "Page లో ఏదో problem వచ్చింది. అక్కడే పూర్తి చేయండి.",
        "kn": "Page ನಲ್ಲಿ ಏನೋ problem ಆಯ್ತು. ಅಲ್ಲೇ ಮುಗಿಸಿ.",
    },
    "not_understood": {
        "en": "Sorry, I didn't get that. Please say it again.", "hi": "माफ़ कीजिए, समझ नहीं आया। फिर से बोलिए।",
        "te": "Sorry, అర్థం కాలేదు. మళ్ళీ చెప్పండి.", "kn": "Sorry, ಅರ್ಥ ಆಗಲಿಲ್ಲ. ಮತ್ತೆ ಹೇಳಿ.",
    },
    "which_food": {
        "en": "What should I order?", "hi": "क्या order करूँ?", "te": "ఏం order చేయాలి?", "kn": "ಏನು order ಮಾಡಲಿ?",
    },
    "which_time": {
        "en": "At what time should I remind you?", "hi": "किस समय याद दिलाऊँ?",
        "te": "ఏ టైమ్ కి గుర్తు చేయాలి?", "kn": "ಯಾವ ಸಮಯಕ್ಕೆ ನೆನಪಿಸಲಿ?",
    },
}


def say(key: str, lang: str = "en", **kw) -> tuple[str, str]:
    """(text in the user's language, English text) for a message key."""
    entry = M.get(key) or M["handed_over"]
    kw = {"site": SITE.get(kw.get("site", ""), kw.get("site", "")), **{k: v for k, v in kw.items() if k != "site"}}
    fmt = lambda t: t.format_map(_Blank(kw))
    return fmt(entry.get(lang) or entry["en"]), fmt(entry["en"])


class _Blank(dict):
    def __missing__(self, key):
        return ""
