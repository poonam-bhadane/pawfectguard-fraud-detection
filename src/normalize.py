"""Normalisation of emails and addresses into stable matching keys.

Email example: poonam+1@gmail.com, poonam1@gmail.com, p.oonam2@googlemail.com
all produce the key "poonam@gmail.com".
"""
from __future__ import annotations

import re
from dataclasses import dataclass

GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}
YEAR_SUFFIX = re.compile(r"(19[4-9]\d|20[0-3]\d)$")
TRAILING_DIGITS = re.compile(r"\d+$")


@dataclass(frozen=True)
class EmailInfo:
    key: str            # canonical key used to detect "same person, new alias"
    exact: str          # lowercase email after +tag/dot cleanup, digits kept
    had_plus_tag: bool
    stripped_digits: bool


def normalize_email(email: str) -> EmailInfo:
    email = (email or "").strip().lower()
    if "@" not in email:
        return EmailInfo(key=email, exact=email, had_plus_tag=False, stripped_digits=False)

    local, domain = email.rsplit("@", 1)
    if domain == "googlemail.com":
        domain = "gmail.com"

    had_plus = "+" in local
    if had_plus:
        local = local.split("+", 1)[0]

    if domain in GMAIL_DOMAINS:
        local = local.replace(".", "")

    exact = f"{local}@{domain}"

    # Trailing digits are the reseller trick (poonam1, poonam2). A birth-year
    # style suffix (anna1990) is common for genuine people, so keep those.
    stripped = False
    base = local
    if not YEAR_SUFFIX.search(local):
        m = TRAILING_DIGITS.search(local)
        if m and m.start() > 0:
            base = local[: m.start()]
            stripped = True

    return EmailInfo(key=f"{base}@{domain}", exact=exact, had_plus_tag=had_plus, stripped_digits=stripped)


_UNIT = re.compile(r"\b(apt|apartment|flat|unit|whg|wohnung)\.?\s*[\w-]*\b")
_ABBREV = (
    ("strasse", "str"), ("straße", "str"), ("street", "str"), ("str.", "str"),
    ("platz", "pl"), ("weg", "weg"),
)


def normalize_address(address: str, postcode: str = "") -> str:
    """Lowercase, drop unit/flat numbers and punctuation, unify 'strasse'."""
    a = (address or "").lower()
    a = _UNIT.sub(" ", a)
    for old, new in _ABBREV:
        a = a.replace(old, new)
    a = re.sub(r"[^a-z0-9 ]", " ", a)
    a = re.sub(r"\bstr\b", "str", a)
    a = re.sub(r"\s+", " ", a).strip()
    # street name may be glued to 'str' ("hauptstr") -> keep as is, it is consistent
    pc = re.sub(r"\D", "", postcode or "")
    return f"{a}|{pc}" if a else ""


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0049"):
        digits = digits[4:]
    elif digits.startswith("49"):
        digits = digits[2:]
    return digits.lstrip("0")


if __name__ == "__main__":
    for e in ["poonam@gmail.com", "poonam+1@gmail.com", "poonam1@gmail.com",
              "P.oonam2@googlemail.com", "anna1990@web.de", "anna1985@web.de"]:
        print(f"{e:28} -> {normalize_email(e).key}")
