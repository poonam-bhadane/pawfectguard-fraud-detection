"""Signup risk checker.

State is kept in plain dicts so the same logic can later run in Lambda with
DynamoDB tables in place of the dicts (one table per signal).

Decision:
  score >= BLOCK_AT   -> "block"
  score >= REVIEW_AT  -> "review"  (allow signup, withhold first-order discount)
  otherwise           -> "allow"
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Deque, Dict, List, Optional, Set

from normalize import normalize_address, normalize_email, normalize_phone
from scoring import BLOCK_AT, HOUSEHOLD_CAP, REVIEW_AT, Decision, Features, score_features

IP_WINDOW = timedelta(hours=1)
EMAIL_WINDOW = timedelta(hours=24)


@dataclass
class Signup:
    account_id: str
    ts: datetime
    email: str
    device_id: str = ""
    ip: str = ""
    phone: str = ""
    address: str = ""
    postcode: str = ""


class FraudChecker:
    def __init__(self):
        self.by_email_key: Dict[str, Set[str]] = defaultdict(set)
        self.by_device: Dict[str, Set[str]] = defaultdict(set)
        self.by_ip: Dict[str, Set[str]] = defaultdict(set)
        self.by_ip_recent: Dict[str, Deque[datetime]] = defaultdict(deque)
        self.by_email_recent: Dict[str, Deque[datetime]] = defaultdict(deque)
        self.by_address: Dict[str, Set[str]] = defaultdict(set)
        self.by_phone: Dict[str, Set[str]] = defaultdict(set)
        self.discounts_by_address: Dict[str, int] = defaultdict(int)

    # ---- scoring -------------------------------------------------------
    def features(self, s: Signup):
        """Look up the counts for one signup. Returns (Features, linked account ids)."""
        linked: Set[str] = set()
        f = Features()

        e = normalize_email(s.email)
        ids = self.by_email_key.get(e.key, ())
        f.email_count = len(ids)
        f.email_had_plus = e.had_plus_tag
        if ids:
            linked |= set(ids)
            recent_e = self.by_email_recent.get(e.key)
            if recent_e:
                while recent_e and s.ts - recent_e[0] > EMAIL_WINDOW:
                    recent_e.popleft()
                f.email_recent_24h = len(recent_e)

        if s.device_id:
            ids = self.by_device.get(s.device_id, ())
            f.device_count = len(ids)
            linked |= set(ids)

        if s.ip:
            recent = self.by_ip_recent.get(s.ip)
            if recent:
                while recent and s.ts - recent[0] > IP_WINDOW:
                    recent.popleft()
                f.ip_recent_1h = len(recent)
            f.ip_total = len(self.by_ip.get(s.ip, ()))

        addr_key = normalize_address(s.address, s.postcode)
        if addr_key:
            ids = self.by_address.get(addr_key, ())
            f.address_count = len(ids)
            linked |= set(ids)
            f.address_discounts = self.discounts_by_address.get(addr_key, 0)

        phone_key = normalize_phone(s.phone)
        if phone_key:
            ids = self.by_phone.get(phone_key, ())
            f.phone_count = len(ids)
            linked |= set(ids)
        return f, linked

    def evaluate(self, s: Signup) -> Decision:
        f, linked = self.features(s)
        d = score_features(f)
        linked.discard(s.account_id)
        d.linked_accounts = sorted(linked)[:20]
        return d

    # ---- state update (call after the account is actually created) -------
    def record(self, s: Signup) -> None:
        e = normalize_email(s.email)
        self.by_email_key[e.key].add(s.account_id)
        self.by_email_recent[e.key].append(s.ts)
        if s.device_id:
            self.by_device[s.device_id].add(s.account_id)
        if s.ip:
            self.by_ip[s.ip].add(s.account_id)
            self.by_ip_recent[s.ip].append(s.ts)
        a = normalize_address(s.address, s.postcode)
        if a:
            self.by_address[a].add(s.account_id)
        p = normalize_phone(s.phone)
        if p:
            self.by_phone[p].add(s.account_id)

    def check_and_record(self, s: Signup, record_blocked: bool = True) -> Decision:
        d = self.evaluate(s)
        # Blocked attempts are still recorded: they are evidence of the ring.
        if d.action != "block" or record_blocked:
            self.record(s)
        if not d.withhold_discount:
            a = normalize_address(s.address, s.postcode)
            if a:
                self.discounts_by_address[a] += 1
        return d
