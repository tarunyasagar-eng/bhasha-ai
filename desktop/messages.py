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
    "device_done": {
        "en": "Done: {what}.", "hi": "हो गया: {what}।", "te": "అయిపోయింది: {what}.", "kn": "ಆಯ್ತು: {what}.",
    },
    "device_failed": {
        "en": "Sorry, {what}.", "hi": "माफ़ कीजिए, {what}।", "te": "క్షమించండి, {what}.", "kn": "ಕ್ಷಮಿಸಿ, {what}.",
    },
    "playing": {
        "en": "Playing on YouTube: {what}", "hi": "YouTube पर चल रहा है: {what}",
        "te": "YouTube లో play అవుతోంది: {what}", "kn": "YouTube ಅಲ್ಲಿ play ಆಗ್ತಿದೆ: {what}",
    },
    "media_pause": {
        "en": "Paused.", "hi": "रोक दिया।", "te": "ఆపేశాను.", "kn": "ನಿಲ್ಲಿಸಿದೆ.",
    },
    "media_resume": {
        "en": "Playing again.", "hi": "फिर से चला दिया।", "te": "మళ్ళీ play చేశాను.", "kn": "ಮತ್ತೆ play ಮಾಡಿದೆ.",
    },
    "media_next": {
        "en": "Next one.", "hi": "अगला चला दिया।", "te": "తర్వాతది పెట్టాను.", "kn": "ಮುಂದಿನದು ಹಾಕಿದೆ.",
    },
    "media_none": {
        "en": "Nothing is playing in Chrome.", "hi": "Chrome में कुछ नहीं चल रहा।",
        "te": "Chrome లో ఏమీ play అవ్వట్లేదు.", "kn": "Chrome ಅಲ್ಲಿ ಏನೂ play ಆಗ್ತಿಲ್ಲ.",
    },
    "agent_done": {
        "en": "Done on {site}.", "hi": "{site} पर हो गया।", "te": "{site} లో అయిపోయింది.", "kn": "{site} ಅಲ್ಲಿ ಆಯ್ತು.",
    },
    "agent_ask": {
        "en": "Please take over on {site}: {what}", "hi": "{site} पर आप संभालिए: {what}",
        "te": "{site} లో మీరు చూసుకోండి: {what}", "kn": "{site} ಅಲ್ಲಿ ನೀವು ನೋಡಿಕೊಳ್ಳಿ: {what}",
    },
    "agent_unavailable": {
        "en": "The any-website helper is not answering right now. Please finish it on the screen.",
        "hi": "Any-website helper अभी जवाब नहीं दे रहा। Screen पर पूरा कर लीजिए।",
        "te": "Any-website helper ఇప్పుడు జవాబు ఇవ్వట్లేదు. Screen మీద పూర్తి చేయండి.",
        "kn": "Any-website helper ಈಗ ಉತ್ತರ ಕೊಡ್ತಿಲ್ಲ. Screen ಮೇಲೆ ಮುಗಿಸಿ.",
    },
    "press_play": {
        "en": "The video is open. Press play: Chrome did not let it start by itself.",
        "hi": "Video खुल गया। Play दबाइए: Chrome ने अपने आप चलने नहीं दिया।",
        "te": "Video ఓపెన్ అయింది. Play నొక్కండి: Chrome దానంతట అదే start చేయనివ్వలేదు.",
        "kn": "Video ಓಪನ್ ಆಯ್ತು. Play ಒತ್ತಿ: Chrome ತಾನಾಗೇ start ಮಾಡೋಕೆ ಬಿಡಲಿಲ್ಲ.",
    },
    "movie_open": {
        "en": "{what} is open on BookMyShow. Choose the language, show and seats, then book it yourself.",
        "hi": "BookMyShow पर {what} खुल गई। भाषा, show और seats चुनकर booking आप कीजिए।",
        "te": "BookMyShow లో {what} ఓపెన్ అయ్యింది. భాష, show, seats ఎంచుకుని మీరే book చేయండి.",
        "kn": "BookMyShow ನಲ್ಲಿ {what} ಓಪನ್ ಆಗಿದೆ. ಭಾಷೆ, show, seats ಆರಿಸಿ ನೀವೇ book ಮಾಡಿ.",
    },
    "which_movie": {
        "en": "Which movie?", "hi": "कौन सी movie?", "te": "ఏ movie?", "kn": "ಯಾವ movie?",
    },
    "amazon_search": {
        "en": "Here is the search on Amazon. I can fill the cart for you on Flipkart; on Amazon please pick it yourself.",
        "hi": "Amazon पर search खोल दिया। Flipkart पर cart मैं भर सकता हूँ; Amazon पर आप चुन लीजिए।",
        "te": "Amazon లో search ఓపెన్ చేశా. Flipkart లో cart నేను నింపగలను; Amazon లో మీరే ఎంచుకోండి.",
        "kn": "Amazon ನಲ್ಲಿ search ಓಪನ್ ಮಾಡಿದೆ. Flipkart ನಲ್ಲಿ cart ನಾನು ತುಂಬಬಲ್ಲೆ; Amazon ನಲ್ಲಿ ನೀವೇ ಆರಿಸಿ.",
    },
    "message_typed": {
        "en": "The message is typed in WhatsApp. Read it and press Send yourself.",
        "hi": "WhatsApp में message लिख दिया। पढ़कर Send आप दबाइए।",
        "te": "WhatsApp లో message type చేశా. చదివి Send మీరే నొక్కండి.",
        "kn": "WhatsApp ನಲ್ಲಿ message type ಮಾಡಿದ್ದೀನಿ. ಓದಿ Send ನೀವೇ ಒತ್ತಿ.",
    },
    "message_pick_chat": {
        "en": "WhatsApp is open with the message typed. Pick the chat and press Send yourself. Add numbers under Contacts to skip this.",
        "hi": "WhatsApp में message लिखा है। Chat चुनकर Send आप दबाइए। Contacts में number जोड़ेंगे तो यह step नहीं होगा।",
        "te": "WhatsApp లో message రెడీ. Chat ఎంచుకుని Send మీరే నొక్కండి. Contacts లో number add చేస్తే ఈ step ఉండదు.",
        "kn": "WhatsApp ನಲ್ಲಿ message ರೆಡಿ. Chat ಆರಿಸಿ Send ನೀವೇ ಒತ್ತಿ. Contacts ಅಲ್ಲಿ number ಸೇರಿಸಿದರೆ ಈ step ಇರಲ್ಲ.",
    },
    "ready_cart": {
        "en": "Your {site} cart is ready{total}. Check it, then press the highlighted button yourself.",
        "hi": "{site} cart तैयार है{total}। देख लीजिए, फिर highlighted button आप दबाइए।",
        "te": "{site} cart రెడీ{total}. ఒకసారి చూసి, highlight చేసిన button మీరే నొక్కండి.",
        "kn": "{site} cart ರೆಡಿ{total}. ಒಮ್ಮೆ ನೋಡಿ, highlight ಮಾಡಿದ button ನೀವೇ ಒತ್ತಿ.",
    },
    "ready_bus": {
        "en": "Found {count} buses. {bus} at {time} for {fare} is highlighted. Choose your seat and book it yourself.",
        "hi": "{count} buses मिलीं। {time} बजे की {bus} ({fare}) highlight की है। Seat चुनकर book आप कीजिए।",
        "te": "{count} buses దొరికాయి. {time} కి {bus} ({fare}) highlight చేశా. Seat ఎంచుకుని మీరే book చేయండి.",
        "kn": "{count} buses ಸಿಕ್ಕಿವೆ. {time} ಕ್ಕೆ {bus} ({fare}) highlight ಮಾಡಿದ್ದೀನಿ. Seat ಆರಿಸಿ ನೀವೇ book ಮಾಡಿ.",
    },
    "ready_train": {
        "en": "Found {count} trains. Pick the train and class, then sign in and book on IRCTC yourself.",
        "hi": "{count} trains मिलीं। Train और class चुनिए, फिर IRCTC पर sign in करके book आप कीजिए।",
        "te": "{count} trains దొరికాయి. Train, class ఎంచుకుని IRCTC లో sign in చేసి మీరే book చేయండి.",
        "kn": "{count} trains ಸಿಕ್ಕಿವೆ. Train, class ಆರಿಸಿ IRCTC ನಲ್ಲಿ sign in ಮಾಡಿ ನೀವೇ book ಮಾಡಿ.",
    },
    "site_message": {
        "en": "{site} says: {what}",
        "hi": "{site} कह रहा है: {what}",
        "te": "{site} ఇలా చెప్తోంది: {what}",
        "kn": "{site} ಹೀಗೆ ಹೇಳ್ತಿದೆ: {what}",
    },
    "form_partly_filled": {
        "en": "I couldn't fill everything on {site}. Please finish the form yourself.",
        "hi": "{site} पर सब नहीं भर पाया। बाकी form आप भर दीजिए।",
        "te": "{site} లో అన్నీ fill చేయలేకపోయా. మిగతా form మీరే fill చేయండి.",
        "kn": "{site} ನಲ್ಲಿ ಎಲ್ಲಾ fill ಮಾಡೋಕೆ ಆಗಲಿಲ್ಲ. ಉಳಿದ form ನೀವೇ fill ಮಾಡಿ.",
    },
    "missing_items": {
        "en": "I couldn't find {what} on {site}, so it isn't in the cart.",
        "hi": "{site} पर {what} नहीं मिला, इसलिए cart में नहीं है।",
        "te": "{site} లో {what} దొరకలేదు, అందుకే cart లో లేదు.",
        "kn": "{site} ನಲ್ಲಿ {what} ಸಿಗಲಿಲ್ಲ, ಅದಕ್ಕೆ cart ನಲ್ಲಿ ಇಲ್ಲ.",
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
