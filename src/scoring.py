"""Pure scoring function. No state, no I/O.

Input: counts looked up for one signup. Output: score, action and reasons.
Used by the offline replay (checker.py), the AWS Lambda and, ported line by
line, the in-browser demo (site/assets/scoring.js).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

BLOCK_AT = 70
REVIEW_AT = 40
# Household = accounts sharing one normalised delivery address. Up to this many
# accounts per household may each get the first-order discount.
HOUSEHOLD_CAP = 4


@dataclass
class Features:
    email_count: int = 0          # existing accounts with the same email key
    email_had_plus: bool = False  # the new email uses a +tag
    email_recent_24h: int = 0     # same email key created in the last 24h
    device_count: int = 0         # existing accounts on this device
    ip_recent_1h: int = 0         # signups from this IP in the last hour
    ip_total: int = 0             # accounts ever seen from this IP
    address_count: int = 0        # existing accounts at this delivery address
    address_discounts: int = 0    # of those, how many got the first-order discount
    phone_count: int = 0          # existing accounts with this phone number


@dataclass
class Decision:
    score: int
    action: str                   # allow | review | block
    withhold_discount: bool
    reasons: List[str] = field(default_factory=list)
    linked_accounts: List[str] = field(default_factory=list)


def score_features(f: Features) -> Decision:
    score = 0   # email and IP-burst signals
    hh = 0      # household-type signals: device, address, phone
    reasons: List[str] = []

    if f.email_count:
        # A shared key alone is weak evidence (many people are "anna12").
        # It becomes strong when combined with other links or a burst.
        if f.email_count >= 5:
            score += 20
            reasons.append(f"email alias of {f.email_count} existing accounts")
        else:
            score += 10
            reasons.append(f"email alias of {f.email_count} existing account(s)")
        if f.email_had_plus:
            score += 10
            reasons.append("alias uses +tag")
        if f.email_recent_24h >= 5:
            score += 40
            reasons.append(f"{f.email_recent_24h} aliases of this email created in 24h")
        elif f.email_recent_24h >= 2:
            score += 25
            reasons.append(f"{f.email_recent_24h} aliases of this email created in 24h")

    if f.device_count >= HOUSEHOLD_CAP:
        hh += 40
        reasons.append(f"device already used by {f.device_count} accounts")
    elif f.device_count >= 1:
        hh += 15
        reasons.append(f"device already used by {f.device_count} account(s)")

    if f.ip_recent_1h >= 20:
        score += 35
        reasons.append(f"{f.ip_recent_1h} signups from this IP in the last hour")
    elif f.ip_recent_1h >= 5:
        score += 25
        reasons.append(f"{f.ip_recent_1h} signups from this IP in the last hour")
    if f.ip_total >= 50:
        score += 10
        reasons.append(f"IP seen on {f.ip_total} accounts overall")

    if f.address_count >= HOUSEHOLD_CAP + 1:
        hh += 40
        reasons.append(f"delivery address on {f.address_count} accounts")

    if f.phone_count:
        hh += 15 if f.phone_count < HOUSEHOLD_CAP else 35
        reasons.append(f"phone number on {f.phone_count} account(s)")

    # Shared device/address/phone alone is what a big household looks like,
    # so by itself it can lead to "review" (discount withheld) but not "block".
    if score == 0:
        hh = min(hh, BLOCK_AT - 10)
    score = min(score + hh, 100)

    if score >= BLOCK_AT:
        action = "block"
    elif score >= REVIEW_AT:
        action = "review"
    else:
        action = "allow"

    withhold = action != "allow"
    if f.address_discounts >= HOUSEHOLD_CAP:
        withhold = True
        reasons.append(f"household cap: {HOUSEHOLD_CAP} accounts at this address already got the discount")

    return Decision(score=score, action=action, withhold_discount=withhold, reasons=reasons)
