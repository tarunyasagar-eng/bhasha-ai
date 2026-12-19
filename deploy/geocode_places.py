"""One-off: look up coordinates for every place the app knows (OpenStreetMap Nominatim) -> backend/app/places_geo.json.

Coordinates let "open in Uber" pre-fill pickup and drop. Run again only when places are added to lexicon.PLACES.
Respects Nominatim's usage policy: one request per second, an identifying User-Agent, results cached in the file.
Data (c) OpenStreetMap contributors, ODbL.
"""
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import lexicon  # noqa: E402

OUT = ROOT / "backend" / "app" / "places_geo.json"
CITY = {  # (city, centre lat, centre lng, max km from centre)
    "Bengaluru": (12.972, 77.594, 45), "Hyderabad": (17.385, 78.487, 45), "Delhi": (28.614, 77.209, 45),
    "Mumbai": (19.076, 72.878, 45), "Chennai": (13.083, 80.271, 40), "Pune": (18.520, 73.857, 35),
    "Kolkata": (22.573, 88.364, 30), "Mysuru": (12.296, 76.640, 20), "Tumakuru": (13.340, 77.101, 30),
}
GROUPS = {
    "Bengaluru": "Majestic, Kempegowda Bus Station, Whitefield, Electronic City, Koramangala, Indiranagar, Jayanagar, "
                 "Silk Board, Hebbal, Yeshwanthpur, Marathahalli, MG Road, KR Puram, Banashankari, BTM Layout, HSR Layout, "
                 "Malleshwaram, Rajajinagar, Vijayanagar, Basavanagudi, Kengeri, Yelahanka, Airport, Bannerghatta Road, "
                 "Bellandur, Cubbon Park, Domlur, Frazer Town, Hennur, Hosur Road, JP Nagar, Lalbagh, Mysore Road, "
                 "Nagasandra, Peenya, RR Nagar, Sarjapur, Shivajinagar, Ulsoor, Vidhana Soudha",
    "Hyderabad": "Abids, Ameerpet, Attapur, Banjara Hills, Begumpet, Charminar, Dilsukhnagar, Gachibowli, Hayathnagar, "
                 "Hitech City, Jubilee Hills, Kachiguda, Kompally, Kondapur, Koti, Kukatpally, LB Nagar, Lingampally, "
                 "Madhapur, Mehdipatnam, Miyapur, Nampally, Secunderabad, Shamshabad, Tarnaka, Uppal, Hyderabad",
    "Delhi": "Chandni Chowk, Connaught Place, Cyber City, Dwarka, Gurgaon, Hauz Khas, Karol Bagh, Kashmere Gate, "
             "Lajpat Nagar, New Delhi Station, Noida, Noida Sector 18, Rajiv Chowk, Saket",
    "Mumbai": "Andheri, Bandra, Borivali, Churchgate, Dadar, Ghatkopar, Kurla, Powai, Thane",
    "Chennai": "Adyar, Anna Nagar, Chennai Central, Egmore, Guindy, T Nagar, Tambaram, Velachery",
    "Pune": "Hinjewadi, Kothrud, Pune Station", "Kolkata": "Howrah, Park Street, Salt Lake",
    "Mysuru": "Mysore", "Tumakuru": "Tumkur",
}
QUERY = {  # names OpenStreetMap knows better
    "Majestic": "Kempegowda Bus Station, Bengaluru", "Airport": "Kempegowda International Airport, Bengaluru",
    "Silk Board": "Silk Board Junction, Bengaluru", "Hitech City": "HITEC City, Hyderabad",
    "Shamshabad": "Shamshabad, Telangana", "New Delhi Station": "New Delhi Railway Station",
    "Pune Station": "Pune Junction railway station", "Chennai Central": "Chennai Central railway station",
    "Cyber City": "DLF Cyber City, Gurugram", "Rajiv Chowk": "Rajiv Chowk, New Delhi",
    "Gurgaon": "Gurugram, Haryana", "Noida": "Noida, Uttar Pradesh", "Noida Sector 18": "Sector 18, Noida",
    "Thane": "Thane, Maharashtra", "Howrah": "Howrah railway station", "Vidhana Soudha": "Vidhana Soudha, Bengaluru",
    "Hyderabad": "Hyderabad, Telangana", "Mysore": "Mysuru, Karnataka", "Tumkur": "Tumakuru railway station",
    "Koti": "Koti, Hyderabad, Telangana", "Salt Lake": "Bidhannagar, West Bengal",
    "Sarjapur": "Sarjapur Road, Bengaluru", "Hinjewadi": "Hinjawadi, Pune", "Thane": "Thane railway station",
}


def km(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def main():
    have = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    city_of = {p.strip(): c for c, names in GROUPS.items() for p in names.split(",")}
    missing = sorted(lexicon._KNOWN - set(city_of))
    if missing:
        sys.exit(f"assign a city to: {missing}")
    bad = []
    for name in sorted(lexicon._KNOWN):
        if name in have:
            continue
        city = city_of[name]
        q = QUERY.get(name, f"{name}, {city}")
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": q, "format": "jsonv2", "limit": 1, "countrycodes": "in"})
        req = urllib.request.Request(url, headers={"User-Agent": "voxnova-hackathon-geocoder/1.0 (one-off place list)"})
        res = json.load(urllib.request.urlopen(req, timeout=30))
        time.sleep(1.1)
        if not res:
            bad.append((name, "not found")); continue
        lat, lng = float(res[0]["lat"]), float(res[0]["lon"])
        clat, clng, maxkm = CITY[city]
        dist = km(lat, lng, clat, clng)
        if dist > maxkm:
            bad.append((name, f"{dist:.0f} km from {city}: {res[0]['display_name'][:70]}")); continue
        have[name] = {"lat": round(lat, 5), "lng": round(lng, 5), "city": city,
                      "address": ", ".join(res[0]["display_name"].split(", ")[:3])}
        print(f"{name:24s} {lat:.4f},{lng:.4f}  {dist:4.0f} km  {have[name]['address']}")
    OUT.write_text(json.dumps(dict(sorted(have.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(have)} places saved to {OUT.name}; problems: {bad or 'none'}")


if __name__ == "__main__":
    main()
