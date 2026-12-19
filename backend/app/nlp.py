
import re
from datetime import datetime

INTENT_RULES = {
    "BOOK_RIDE": ["cab", "ride", "taxi", "auto", "bike"],
    "BOOK_TICKET": ["ticket", "train", "bus", "metro", "flight"],
    "ORDER_FOOD": ["food", "order", "pizza", "biryani", "దోస"],
    "FIND_LOCATION": ["where", "location", "near", "దారి", "route"],
    "SET_REMINDER": ["remind", "reminder", "గుర్తు"],
    "CHECK_STATUS": ["status", "track", "ఎక్కడుంది"],
}

def analyse_text(text: str) -> dict:
    lowered = text.lower()
    scores = {}
    for intent, terms in INTENT_RULES.items():
        hits = sum(1 for term in terms if term.lower() in lowered)
        if hits:
            scores[intent] = hits

    if scores:
        intent = max(scores, key=scores.get)
        # This is a heuristic score, not a calibrated ML probability.
        confidence = min(0.92, 0.55 + 0.12 * scores[intent])
    else:
        intent, confidence = "UNKNOWN", 0.25

    entities = []
    time_match = re.search(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b', lowered)
    if time_match:
        entities.append({"type": "TIME", "value": time_match.group(0), "source": "rule"})
    if "tomorrow" in lowered or "రేపు" in text:
        entities.append({"type": "DATE", "value": "tomorrow / రేపు", "source": "rule"})

    known_places = ["Hyderabad", "Secunderabad", "ECIL", "Miyapur", "Gachibowli", "Ameerpet", "Majestic",
                    "Whitefield", "Electronic City", "Koramangala", "Indiranagar", "Jayanagar", "Silk Board",
                    "Hebbal", "Yeshwanthpur", "Marathahalli", "MG Road", "KR Puram", "Banashankari",
                    "Connaught Place", "Noida", "Gurgaon", "Andheri", "Dadar"]
    # keep the order in which places are spoken: "X to Y" -> from X, to Y
    for place in sorted(known_places, key=lambda p: lowered.find(p.lower())):
        if place.lower() in lowered:
            entities.append({"type": "LOCATION", "value": place, "source": "rule"})

    quantity = re.search(r'\b(\d+)\b', lowered)
    if quantity and not time_match:
        entities.append({"type": "QUANTITY", "value": quantity.group(1), "source": "rule"})

    required = {
        "BOOK_RIDE": ["LOCATION"],
        "BOOK_TICKET": ["DATE"],
        "ORDER_FOOD": [],
        "SET_REMINDER": ["TIME"],
    }.get(intent, [])
    present = {e["type"] for e in entities}
    missing = [x for x in required if x not in present]
    clarification = None
    if missing:
        clarification = f"Please provide: {', '.join(missing).lower()}."

    action = {
        "BOOK_RIDE": "Prepare a ride request",
        "BOOK_TICKET": "Prepare a ticket search",
        "ORDER_FOOD": "Prepare a food order",
        "FIND_LOCATION": "Prepare a location search",
        "SET_REMINDER": "Prepare a reminder",
        "CHECK_STATUS": "Prepare a status lookup",
        "UNKNOWN": "No action suggested"
    }[intent]

    return {
        "intent": intent,
        "confidence": round(confidence, 2),
        "confidence_type": "heuristic_demo_score",
        "entities": entities,
        "missing_fields": missing,
        "clarification_question": clarification,
        "suggested_action": action,
        "requires_user_confirmation": True
    }
