"""Replay the synthetic signups in time order through the checker and report results.

Run: python3 src/analyze.py
"""
from __future__ import annotations

import csv
import os
from collections import Counter, defaultdict
from datetime import datetime

from checker import FraudChecker, Signup

DATA = os.path.join(os.path.dirname(__file__), "..", "data", "signups.csv")
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "decisions.csv")


def load():
    with open(DATA, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            yield r


def pct(a, b):
    return f"{100 * a / b:5.1f}%" if b else "  n/a"


def main():
    checker = FraudChecker()
    by_label = defaultdict(Counter)       # label/ring -> action counts
    first_of_ring = set()
    rows_out = []
    reason_counts = defaultdict(Counter)

    for r in load():
        s = Signup(account_id=r["account_id"], ts=datetime.fromisoformat(r["signup_ts"]),
                   email=r["email"], device_id=r["device_id"], ip=r["ip"], phone=r["phone"],
                   address=r["address"], postcode=r["postcode"])
        d = checker.check_and_record(s)
        group = r["ring"] or "genuine"
        by_label[group][d.action] += 1
        by_label[group]["discount"] += 0 if d.withhold_discount else 1
        for reason in d.reasons:
            reason_counts[group][reason.split(" ")[0] + " " + reason.split(" ")[1]] += 1
        rows_out.append([r["account_id"], group, d.score, d.action, "; ".join(d.reasons)])

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["account_id", "group", "score", "action", "reasons"])
        w.writerows(rows_out)

    print(f"{'group':10} {'total':>7} {'allow':>7} {'review':>7} {'block':>7} {'got 10%':>8}   caught (review+block)")
    for g in ["R1", "R2", "R3", "R4", "genuine"]:
        c = by_label[g]
        total = c['allow'] + c['review'] + c['block']
        caught = c["review"] + c["block"]
        print(f"{g:10} {total:7d} {c['allow']:7d} {c['review']:7d} {c['block']:7d} {c['discount']:8d}   {pct(caught, total)}")

    rs = Counter()
    for g in ["R1", "R2", "R3", "R4"]:
        rs.update(by_label[g])
    rt = rs['allow'] + rs['review'] + rs['block']
    gen = by_label["genuine"]
    gt = gen['allow'] + gen['review'] + gen['block']
    print()
    print(f"Resellers : {rt} accounts, caught {pct(rs['review'] + rs['block'], rt)}, "
          f"hard-blocked {pct(rs['block'], rt)}, got the discount {rs['discount']}")
    print(f"Genuine   : {gt} accounts, wrongly blocked {pct(gen['block'], gt)} ({gen['block']}), "
          f"lost discount {pct(gt - gen['discount'], gt)} ({gt - gen['discount']})")
    print(f"\nDecisions written to {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()
