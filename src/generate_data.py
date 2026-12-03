"""Generate SYNTHETIC signup data: genuine customers plus 4 reseller rings.

All names, emails, addresses, phones and IPs are invented. IPs use the
reserved documentation/test ranges only in spirit; values are random.

Output: data/signups.csv (one row per account creation, sorted by time).
Run:    python3 src/generate_data.py [--seed 42]
"""
from __future__ import annotations

import argparse
import csv
import os
import random
from datetime import datetime, timedelta

FIRST = ["anna", "lena", "marie", "sophie", "laura", "julia", "katrin", "nina", "eva", "clara",
         "max", "paul", "jonas", "felix", "lukas", "tim", "jan", "tom", "ben", "david",
         "poonam", "priya", "ayse", "mehmet", "olga", "ivan", "sara", "leo", "mia", "noah"]
LAST = ["mueller", "schmidt", "schneider", "fischer", "weber", "meyer", "wagner", "becker",
        "hoffmann", "schulz", "koch", "richter", "klein", "wolf", "neumann", "braun",
        "krueger", "hofmann", "lange", "schmitt", "bhadane", "kaya", "petrov", "rossi"]
DOMAINS = ["gmail.com"] * 5 + ["web.de", "gmx.de", "outlook.com", "yahoo.com", "t-online.de"]
STREETS = ["Hauptstrasse", "Bahnhofstrasse", "Gartenweg", "Schillerstrasse", "Goethestrasse",
           "Lindenallee", "Ringstrasse", "Kirchweg", "Waldstrasse", "Marktplatz", "Bergstrasse"]
CITIES = [("Berlin", "10115"), ("Hamburg", "20095"), ("Muenchen", "80331"), ("Koeln", "50667"),
          ("Frankfurt", "60311"), ("Stuttgart", "70173"), ("Leipzig", "04109"), ("Dresden", "01067"),
          ("Hannover", "30159"), ("Bremen", "28195")]

START = datetime(2026, 1, 1)
DAYS = 330
END = START + timedelta(days=DAYS)

FIELDS = ["account_id", "signup_ts", "email", "device_id", "ip", "phone", "address",
          "postcode", "label", "ring"]


def rand_ip(rng):
    return f"{rng.randint(11, 223)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"


def rand_phone(rng):
    return f"+49 1{rng.choice([51, 52, 57, 60, 62, 70, 75, 76])} {rng.randint(1000000, 9999999)}"


STREET_PREFIX = ["Haupt", "Bahnhof", "Garten", "Schiller", "Goethe", "Linden", "Ring", "Kirch", "Wald",
                 "Markt", "Berg", "Mozart", "Bach", "Rosen", "Birken", "Eichen", "Schul", "Muehlen", "Dorf",
                 "Wiesen", "Fliederweg", "Park", "Sonnen", "Gaertner", "Brunnen"]
STREET_SUFFIX = ["strasse", "weg", "allee", "platz", "gasse", "ring"]


def rand_address(rng):
    """Random German-style address. ~25 x 6 streets x 150 numbers x 900 postcodes: collisions are rare."""
    city, pc = rng.choice(CITIES)
    pc = f"{int(pc[:2]) * 1000 + rng.randint(0, 899):05d}"
    street = rng.choice(STREET_PREFIX) + rng.choice(STREET_SUFFIX)
    return f"{street} {rng.randint(1, 150)}", pc


def rand_ts(rng, start=None, days=DAYS):
    start = start or START
    return start + timedelta(seconds=rng.randint(0, days * 86400))


SYL = ["an", "el", "mar", "ka", "lo", "ri", "tho", "mi", "sa", "be", "ha", "jo", "fe", "ul", "wi",
       "nor", "vi", "da", "ste", "ro", "ger", "lu", "ni", "ba", "ti", "re", "go", "pe", "ze", "hu"]
END_F = ["a", "e", "o", "in", "ke", "as", "er", "ina", "ian", "ia", "an", "is"]
END_L = ["mann", "berg", "feld", "bach", "stein", "hof", "er", "ner", "ler", "ing", "sen", "witz", "kamp"]


def gen_first(rng):
    if rng.random() < 0.4:
        return rng.choice(FIRST)
    return rng.choice(SYL) + rng.choice(SYL) + rng.choice(END_F)


def gen_last(rng):
    if rng.random() < 0.3:
        return rng.choice(LAST)
    return rng.choice(SYL) + rng.choice(SYL) + rng.choice(END_L)


def genuine_email(rng):
    f, l = gen_first(rng), gen_last(rng)
    style = rng.random()
    if style < 0.40:
        local = f"{f}.{l}"
    elif style < 0.55:
        local = f"{f}{l}"
    elif style < 0.75:
        local = f"{f}.{l}{rng.randint(1950, 2008)}"      # birth-year suffix
    elif style < 0.85:
        local = f"{f}{rng.randint(1, 99)}"               # honest trailing number
    elif style < 0.95:
        local = f"{f[0]}{l}"
    else:
        local = f"{f}.{l}+pets"                          # honest plus tag, one-off
    return f"{local}@{rng.choice(DOMAINS)}"


def genuine_rows(rng, n):
    rows = []
    nat_ips = [rand_ip(rng) for _ in range(20)]          # offices / universities (NAT)
    made = 0
    while made < n:
        roll = rng.random()
        if roll < 0.06:
            # household: 2-3 people share device, IP, address, sometimes phone
            size = rng.choice([2, 2, 2, 3, 3, 4, 5])
            dev, ip, (addr, pc) = f"dev-{rng.getrandbits(48):012x}", rand_ip(rng), rand_address(rng)
            phone = rand_phone(rng) if rng.random() < 0.3 else ""
            base_ts = rand_ts(rng)
            for _ in range(size):
                ts = min(base_ts + timedelta(days=rng.randint(0, 120)), END)
                rows.append((ts, genuine_email(rng), dev, ip, phone or rand_phone(rng), addr, pc, "genuine", ""))
                made += 1
        elif roll < 0.10:
            # office / university NAT: shared IP only
            ip = rng.choice(nat_ips)
            addr, pc = rand_address(rng)
            rows.append((rand_ts(rng), genuine_email(rng), f"dev-{rng.getrandbits(48):012x}", ip,
                         rand_phone(rng) if rng.random() < 0.6 else "", addr, pc, "genuine", ""))
            made += 1
        else:
            addr, pc = rand_address(rng)
            rows.append((rand_ts(rng), genuine_email(rng), f"dev-{rng.getrandbits(48):012x}", rand_ip(rng),
                         rand_phone(rng) if rng.random() < 0.6 else "", addr, pc, "genuine", ""))
            made += 1
    return rows


def ring_rows(rng, ring_id, n, bases, email_style, n_devices, n_ips, n_addresses,
              use_phone, start_day, active_days):
    """One reseller ring. Accounts are created in bursts."""
    devices = [f"dev-{rng.getrandbits(48):012x}" for _ in range(n_devices)]
    ips = [rand_ip(rng) for _ in range(n_ips)]
    addrs = [rand_address(rng) for _ in range(n_addresses)]
    phones = [rand_phone(rng) for _ in range(use_phone)] if use_phone else []
    start = START + timedelta(days=start_day)
    rows = []
    # burst days: accounts cluster on a subset of days
    burst_days = sorted(rng.sample(range(active_days), k=max(10, active_days // 4)))
    for i in range(n):
        day = rng.choice(burst_days)
        ts = start + timedelta(days=day, seconds=rng.randint(0, 86399))
        base = rng.choice(bases)
        email = email_style(rng, base, i)
        addr, pc = rng.choice(addrs)
        # reseller varies the unit number to look different
        addr = f"{addr} {rng.choice(['', 'Apt ' + str(rng.randint(1, 30)), 'Whg ' + str(rng.randint(1, 9))])}".strip()
        rows.append((ts, email, rng.choice(devices), rng.choice(ips),
                     rng.choice(phones) if phones else "", addr, pc, "reseller", ring_id))
    return rows


def style_plus(rng, base, i):                 # poonam+37@gmail.com
    local, dom = base.split("@")
    return f"{local}+{i + 1}@{dom}"


def style_digits(rng, base, i):               # poonam482@gmail.com
    local, dom = base.split("@")
    return f"{local}{rng.randint(1, 9999)}@{dom}"


def style_mixed(rng, base, i):                # p.oonam+x / po.onam12 mixes
    local, dom = base.split("@")
    chars = list(local)
    for _ in range(rng.randint(1, 2)):
        pos = rng.randint(1, len(chars) - 1)
        chars.insert(pos, ".")
    local = "".join(chars)
    return rng.choice([f"{local}{rng.randint(1, 999)}@{dom}", f"{local}+{rng.randint(1, 999)}@{dom}"])


def style_random_names(rng, base, i):         # looks like a different real person
    f, l = gen_first(rng), gen_last(rng)
    return f"{f}.{l}{rng.randint(1, 99999)}@{rng.choice(['gmail.com', 'web.de', 'gmx.de'])}"


def build(seed):
    rng = random.Random(seed)
    rows = []
    rows += genuine_rows(rng, 50000)
    # ring 1: lazy, +N tags, few devices, few IPs, phone reuse
    rows += ring_rows(rng, "R1", 6500, ["petlover.shop@gmail.com", "dogfood.deals@gmail.com", "poonam.b@gmail.com"],
                      style_plus, n_devices=8, n_ips=3, n_addresses=4, use_phone=5,
                      start_day=10, active_days=300)
    # ring 2: trailing digits, rotates devices and IPs more, no phone
    rows += ring_rows(rng, "R2", 7000, ["katzenfutter@gmail.com", "bestpets24@gmail.com", "maxhund@web.de", "tierwelt@gmx.de"],
                      style_digits, n_devices=40, n_ips=25, n_addresses=6, use_phone=0,
                      start_day=40, active_days=280)
    # ring 3: gmail dot tricks + digits, 120 devices, proxy IPs, parcel-locker addresses
    rows += ring_rows(rng, "R3", 5500, ["hundekuchen@gmail.com", "pawsandmore@gmail.com", "frischfutter@gmail.com"],
                      style_mixed, n_devices=120, n_ips=400, n_addresses=10, use_phone=0,
                      start_day=70, active_days=250)
    # ring 4: sophisticated. Random-looking names, ~1 device per 5 accounts, proxies; only addresses repeat
    rows += ring_rows(rng, "R4", 5000, ["x@gmail.com"],
                      style_random_names, n_devices=1000, n_ips=1500, n_addresses=5, use_phone=0,
                      start_day=100, active_days=220)

    rows.sort(key=lambda r: r[0])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data", "signups.csv"))
    args = ap.parse_args()

    rows = build(args.seed)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for i, (ts, email, dev, ip, phone, addr, pc, label, ring) in enumerate(rows, 1):
            w.writerow([f"A{i:06d}", ts.strftime("%Y-%m-%dT%H:%M:%S"), email, dev, ip, phone, addr, pc, label, ring])

    resellers = sum(1 for r in rows if r[7] == "reseller")
    print(f"Wrote {len(rows)} rows to {out} ({resellers} reseller, {len(rows) - resellers} genuine)")


if __name__ == "__main__":
    main()
