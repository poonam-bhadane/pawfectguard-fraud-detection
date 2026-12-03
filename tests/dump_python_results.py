"""Dump Python normalisation and scoring results for the JS parity check."""
import csv
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from normalize import normalize_address, normalize_email, normalize_phone  # noqa: E402
from scoring import Features, score_features  # noqa: E402

rows = list(csv.DictReader(open(os.path.join(os.path.dirname(__file__), "..", "data", "signups.csv"))))
rng = random.Random(1)
sample = rng.sample(rows, 5000)
extra = [
    {"email": "P.oonam2@googlemail.com", "address": "Hauptstraße 5 Apt 3", "postcode": "10115", "phone": "0049 151 123"},
    {"email": "anna1990@web.de", "address": "Gartenweg 7 Flat 2B", "postcode": "20095", "phone": "+49 (0) 170 555"},
    {"email": "x+y+z@gmail.com", "address": "Marktplatz 1", "postcode": "04109", "phone": ""},
    {"email": "7777@gmail.com", "address": "", "postcode": "", "phone": "0170"},
]
norm = []
for r in sample + extra:
    e = normalize_email(r["email"])
    norm.append({"email": r["email"], "address": r["address"], "postcode": r["postcode"], "phone": r["phone"],
                 "emailKey": e.key, "hadPlus": e.had_plus_tag,
                 "addressKey": normalize_address(r["address"], r["postcode"]),
                 "phoneKey": normalize_phone(r["phone"])})

scoring = []
for _ in range(5000):
    f = Features(email_count=rng.choice([0, 0, 1, 3, 5, 40]), email_had_plus=rng.random() < 0.3,
                 email_recent_24h=rng.choice([0, 0, 1, 2, 5, 30]), device_count=rng.choice([0, 0, 1, 3, 4, 50]),
                 ip_recent_1h=rng.choice([0, 0, 4, 5, 20]), ip_total=rng.choice([0, 10, 50, 900]),
                 address_count=rng.choice([0, 0, 1, 3, 4, 5, 100]), address_discounts=rng.choice([0, 2, 4]),
                 phone_count=rng.choice([0, 0, 1, 3, 4, 20]))
    d = score_features(f)
    scoring.append({"features": {"emailCount": f.email_count, "emailHadPlus": f.email_had_plus,
                                 "emailRecent24h": f.email_recent_24h, "deviceCount": f.device_count,
                                 "ipRecent1h": f.ip_recent_1h, "ipTotal": f.ip_total,
                                 "addressCount": f.address_count, "addressDiscounts": f.address_discounts,
                                 "phoneCount": f.phone_count},
                    "score": d.score, "action": d.action, "withhold": d.withhold_discount, "reasons": d.reasons})
print(json.dumps({"normalize": norm, "scoring": scoring}))
