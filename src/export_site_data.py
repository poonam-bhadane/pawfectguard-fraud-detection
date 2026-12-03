"""Replay the synthetic signups and export JSON for the website and the AWS demo table.

Outputs
  site/data/dashboard.json   daily counts, per-ring summary, review queue sample, money
  site/data/demo_state.json  lookup counts used by the "Try it" page and loaded into DynamoDB

Run: python3 src/export_site_data.py
"""
from __future__ import annotations

import csv
import json
import os
from collections import Counter, defaultdict
from datetime import datetime

from checker import FraudChecker, Signup
from normalize import normalize_address, normalize_email, normalize_phone

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "data", "signups.csv")
OUT_DIR = os.path.join(ROOT, "site", "data")

ORDER_VALUE_EUR = 30        # ASSUMPTION: average first order
DISCOUNT_PCT = 10           # the first-order discount
RINGS = ["R1", "R2", "R3", "R4"]
RING_INFO = {
    "R1": ("Lazy tags", "Adds +1, +2, +3 to the same few email addresses. 8 devices, 3 IPs, 5 phone numbers.", "poonam.b+N@gmail.com"),
    "R2": ("Trailing digits", "Appends random numbers (name4821@). 40 devices, 25 IPs, no phone.", "katzenfutter4821@gmail.com"),
    "R3": ("Dots and digits", "Mixes Gmail dot tricks with digits and tags. 120 devices, 400 proxy IPs.", "hund.ekuchen77@gmail.com"),
    "R4": ("Looks like real people", "Different random names on every account, about one device per 5 accounts, 1,500 IPs. Only 5 delivery addresses repeat.", "ivan.rossi48213@web.de"),
}


def reason_label(reason):
    r = reason.lower()
    if r.startswith("email alias"): return "Email alias of existing accounts"
    if r.startswith("alias uses"): return "Alias uses a +tag"
    if r.startswith("phone"): return "Shared phone number"
    if r.startswith("device"): return "Shared device"
    if r.startswith("delivery address"): return "Shared delivery address"
    if r.startswith("household cap"): return "Household cap reached"
    if r.startswith("ip seen"): return "IP seen on many accounts"
    if "aliases of this email" in r: return "Burst of aliases in 24 hours"
    if "from this ip" in r: return "Burst of signups from one IP"
    return reason


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    checker = FraudChecker()

    daily = defaultdict(lambda: {"g": [0, 0, 0], "r": [0, 0, 0]})   # [allow(discount), review, block] ; allow means discount given
    idx = {"allow": 0, "review": 1, "block": 2}
    ring = {k: {"accounts": 0, "discount": 0, "review": 0, "block": 0, "first": None, "reasons": Counter(),
                "devices": set(), "ips": set(), "addresses": set()} for k in RINGS}
    genuine = Counter()
    genuine_cap = 0
    queue = []
    total = 0

    # peak state for the demo
    peak_email = defaultdict(lambda: [0, 0])      # key -> [count, recent24h peak]
    peak_ip = defaultdict(lambda: [0, 0])         # ip -> [total, recent1h peak]
    cum_discount = {"g": 0, "r": 0}
    cum = []                                      # cumulative money story per day

    with open(DATA, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    start_day = datetime.fromisoformat(rows[0]["signup_ts"]).date()

    for r in rows:
        ts = datetime.fromisoformat(r["signup_ts"])
        s = Signup(account_id=r["account_id"], ts=ts, email=r["email"], device_id=r["device_id"], ip=r["ip"],
                   phone=r["phone"], address=r["address"], postcode=r["postcode"])
        f, linked = checker.features(s)
        from scoring import score_features
        d = score_features(f)
        linked.discard(s.account_id)
        d.linked_accounts = sorted(linked)[:20]
        # record exactly like check_and_record()
        checker.record(s)
        if not d.withhold_discount:
            a = normalize_address(s.address, s.postcode)
            if a:
                checker.discounts_by_address[a] += 1
        total += 1

        e = normalize_email(s.email)
        pe = peak_email[e.key]
        pe[0] = f.email_count + 1
        pe[1] = max(pe[1], f.email_recent_24h)
        pi = peak_ip[s.ip]
        pi[0] = f.ip_total + 1
        pi[1] = max(pi[1], f.ip_recent_1h)

        day = (ts.date() - start_day).days
        grp = "r" if r["label"] == "reseller" else "g"
        # "got discount" is tracked separately from action so the chart shows the real outcome
        if d.action == "block":
            daily[day][grp][2] += 1
        elif d.withhold_discount:
            daily[day][grp][1] += 1
        else:
            daily[day][grp][0] += 1
            cum_discount[grp] += 1

        if grp == "r":
            g = ring[r["ring"]]
            g["accounts"] += 1
            g["first"] = g["first"] or r["signup_ts"][:10]
            g["devices"].add(r["device_id"]); g["ips"].add(r["ip"])
            g["addresses"].add(normalize_address(r["address"], r["postcode"]))
            if d.action == "block":
                g["block"] += 1
            elif d.withhold_discount:
                g["review"] += 1
            else:
                g["discount"] += 1
            for reason in d.reasons:
                g["reasons"][reason_label(reason)] += 1
        else:
            if d.action == "block":
                genuine["block"] += 1
            elif d.withhold_discount:
                genuine["review"] += 1
                if any("household cap" in x for x in d.reasons):
                    genuine_cap += 1
            else:
                genuine["discount"] += 1
            if d.action != "allow" and len(queue) < 400:
                queue.append({"id": r["account_id"], "ts": r["signup_ts"], "email": r["email"], "score": d.score,
                              "action": d.action, "reasons": d.reasons, "linked": len(linked), "truth": "genuine"})
        if grp == "r" and d.action != "block" and d.withhold_discount and len(queue) < 400 and r["ring"] == "R4":
            queue.append({"id": r["account_id"], "ts": r["signup_ts"], "email": r["email"], "score": d.score,
                          "action": d.action, "reasons": d.reasons, "linked": len(linked), "truth": "reseller " + r["ring"]})

    days = sorted(daily)
    series = {"days": [], "g": [[], [], []], "r": [[], [], []]}
    cum_r = cum_g = 0
    cumulative = {"reseller_discounts": [], "genuine_discounts": [], "reseller_accounts": []}
    acc_r = 0
    for dday in range(days[0], days[-1] + 1):
        v = daily.get(dday, {"g": [0, 0, 0], "r": [0, 0, 0]})
        series["days"].append(str(start_day.fromordinal(start_day.toordinal() + dday)))
        for i in range(3):
            series["g"][i].append(v["g"][i])
            series["r"][i].append(v["r"][i])
        cum_r += v["r"][0]
        acc_r += sum(v["r"])
        cumulative["reseller_discounts"].append(cum_r)
        cumulative["reseller_accounts"].append(acc_r)

    n_res = sum(g["accounts"] for g in ring.values())
    n_res_disc = sum(g["discount"] for g in ring.values())
    per_discount = ORDER_VALUE_EUR * DISCOUNT_PCT / 100
    n_gen = sum(1 for r in rows if r["label"] == "genuine")

    rings_out = []
    for k in RINGS:
        g = ring[k]
        rings_out.append({
            "ring": k, "name": RING_INFO[k][0], "tactic": RING_INFO[k][1], "example": RING_INFO[k][2],
            "accounts": g["accounts"], "got_discount": g["discount"], "review": g["review"], "block": g["block"],
            "first_signup": g["first"], "distinct_devices": len(g["devices"]), "distinct_ips": len(g["ips"]),
            "distinct_addresses": len(g["addresses"]), "top_reasons": g["reasons"].most_common(5),
        })

    dashboard = {
        "assumptions": {"order_value_eur": ORDER_VALUE_EUR, "discount_pct": DISCOUNT_PCT,
                        "discount_per_account_eur": per_discount,
                        "note": "Each fake account is assumed to place one order of the average value. Synthetic data."},
        "totals": {"signups": total, "genuine": n_gen, "reseller": n_res},
        "reseller": {"accounts": n_res, "got_discount": n_res_disc,
                     "blocked": sum(g["block"] for g in ring.values()),
                     "review": sum(g["review"] for g in ring.values()),
                     "cost_without_check_eur": n_res * per_discount,
                     "cost_with_check_eur": n_res_disc * per_discount,
                     "saved_eur": (n_res - n_res_disc) * per_discount},
        "genuine": {"accounts": n_gen, "got_discount": genuine["discount"], "review": genuine["review"],
                    "block": genuine["block"], "lost_discount_pct": round(100 * (genuine["review"] + genuine["block"]) / n_gen, 2),
                    "lost_to_household_cap": genuine_cap},
        "rings": rings_out,
        "series": series,
        "cumulative": cumulative,
        "queue": queue[:60],
    }
    with open(os.path.join(OUT_DIR, "dashboard.json"), "w") as fh:
        json.dump(dashboard, fh, separators=(",", ":"))

    # ---- demo state: only entries that matter for the demo ---------------
    state = {
        "emails": {k: {"count": v[0], "recent24h": v[1]} for k, v in peak_email.items() if v[0] >= 3},
        "devices": {k: len(v) for k, v in checker.by_device.items() if len(v) >= 2},
        "ips": {k: {"total": v[0], "recent1h": v[1]} for k, v in peak_ip.items() if v[0] >= 10 or v[1] >= 5},
        "addresses": {k: {"count": len(v), "discounts": checker.discounts_by_address.get(k, 0)}
                      for k, v in checker.by_address.items() if len(v) >= 2},
        "phones": {k: len(v) for k, v in checker.by_phone.items() if len(v) >= 2},
    }
    with open(os.path.join(OUT_DIR, "demo_state.json"), "w") as fh:
        json.dump(state, fh, separators=(",", ":"))

    # ---- presets for the Try-it page (real values from the replayed data) ----
    def first_row(ring_id):
        return next(r for r in rows if r["ring"] == ring_id)

    def raw_addr(r):
        # strip unit so the form shows a clean address; normalisation would drop it anyway
        return r["address"].split(" Apt")[0].split(" Whg")[0]

    house = defaultdict(list)
    for r in rows:
        if r["label"] == "genuine":
            house[normalize_address(r["address"], r["postcode"])].append(r)
    fam3 = next(v[0] for k, v in house.items() if checker.discounts_by_address.get(k, 0) == 2 and len(v) == 2)
    fam5 = next(v[0] for k, v in house.items() if checker.discounts_by_address.get(k, 0) == 4 and len(v) == 4)

    r1, r2, r3, r4 = (first_row(x) for x in RINGS)
    def mk(label, desc, email, r=None, device="", ip="", phone="", address="", postcode=""):
        return {"label": label, "description": desc, "email": email, "device": device, "ip": ip,
                "phone": phone, "address": address, "postcode": postcode}
    presets = [
        mk("Genuine new customer", "Nothing in common with any existing account.",
           "lena.demo@gmail.com", address="Demostrasse 1", postcode="12345"),
        mk("Reseller: +tag alias", "Ring R1 adds a number tag to the same email and reuses devices, IP and phone.",
           "poonam.b+9001@gmail.com", device=r1["device_id"], ip=r1["ip"], phone=r1["phone"],
           address=raw_addr(r1), postcode=r1["postcode"]),
        mk("Reseller: trailing digits", "Ring R2 appends random digits and rotates 40 devices.",
           "katzenfutter4821@gmail.com", device=r2["device_id"], ip=r2["ip"],
           address=raw_addr(r2), postcode=r2["postcode"]),
        mk("Reseller: Gmail dots", "Ring R3 inserts dots (Gmail ignores them) and adds digits.",
           "hund.ekuchen77@gmail.com", device=r3["device_id"], ip=r3["ip"],
           address=raw_addr(r3), postcode=r3["postcode"]),
        mk("Reseller: hidden behind a new name", "Ring R4 uses a new name, device and IP. Only the delivery address repeats.",
           "ivan.rossi48213@web.de", address=raw_addr(r4), postcode=r4["postcode"]),
        mk("Family: 3rd member", "A third person at an address where 2 accounts already got the discount.",
           "oma.demo@web.de", address=raw_addr(fam3), postcode=fam3["postcode"]),
        mk("Family: 5th member", "The household cap: 4 accounts at this address already got the discount.",
           "cousin.demo@web.de", address=raw_addr(fam5), postcode=fam5["postcode"]),
    ]
    with open(os.path.join(OUT_DIR, "presets.json"), "w") as fh:
        json.dump(presets, fh, indent=1)

    print("dashboard.json:", os.path.getsize(os.path.join(OUT_DIR, "dashboard.json")) // 1024, "KB")
    print("demo_state.json:", os.path.getsize(os.path.join(OUT_DIR, "demo_state.json")) // 1024, "KB",
          {k: len(v) for k, v in state.items()})
    print("reseller got discount:", n_res_disc, "saved EUR", dashboard["reseller"]["saved_eur"])


if __name__ == "__main__":
    main()
