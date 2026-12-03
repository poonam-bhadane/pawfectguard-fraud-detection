"""Live signup check: API Gateway (HTTP API) -> this Lambda -> DynamoDB (read-only).

Request  POST  {"email","address","postcode","phone","device","ip"}
Response 200   {"score","action","withhold_discount","reasons","email_key"}

The table is a read-only snapshot of the synthetic data. Nothing a visitor
sends is stored. normalize.py and scoring.py are copied in by the build step.
"""
import json
import os

import boto3

from normalize import normalize_address, normalize_email, normalize_phone
from scoring import Features, score_features

TABLE = os.environ.get("TABLE_NAME", "pfg-demo-state")
_ddb = boto3.client("dynamodb")

MAX_FIELD = 200
FIELDS = ("email", "address", "postcode", "phone", "device", "ip")
HEADERS = {"Content-Type": "application/json"}   # CORS is handled by API Gateway


def _resp(code, body):
    return {"statusCode": code, "headers": HEADERS, "body": json.dumps(body)}


def _clean(body):
    out = {}
    for f in FIELDS:
        v = body.get(f, "")
        out[f] = v.strip()[:MAX_FIELD] if isinstance(v, str) else ""
    return out


def _lookup(keys):
    """BatchGetItem for up to 5 keys. Missing keys simply return no item."""
    keys = sorted(set(k for k in keys if k))
    if not keys:
        return {}
    r = _ddb.batch_get_item(RequestItems={TABLE: {"Keys": [{"pk": {"S": k}} for k in keys]}})
    items = {}
    for it in r["Responses"].get(TABLE, []):
        items[it["pk"]["S"]] = {k: int(v["N"]) for k, v in it.items() if "N" in v}
    return items


def handler(event, context):
    try:
        raw = event.get("body") or "{}"
        if len(raw) > 4000:
            return _resp(413, {"error": "body too large"})
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError("body must be an object")
    except ValueError:
        return _resp(400, {"error": "invalid JSON"})

    s = _clean(body)
    if "@" not in s["email"]:
        return _resp(400, {"error": "email required"})

    e = normalize_email(s["email"])
    keys = {
        "email": "email#" + e.key,
        "device": "device#" + s["device"] if s["device"] else "",
        "ip": "ip#" + s["ip"] if s["ip"] else "",
        "address": "addr#" + normalize_address(s["address"], s["postcode"]) if s["address"] else "",
        "phone": "phone#" + normalize_phone(s["phone"]) if normalize_phone(s["phone"]) else "",
    }
    found = _lookup(keys.values())
    em = found.get(keys["email"], {})
    ad = found.get(keys["address"], {})
    ip = found.get(keys["ip"], {})
    f = Features(
        email_count=em.get("count", 0),
        email_had_plus=e.had_plus_tag,
        email_recent_24h=em.get("recent24h", 0),
        device_count=found.get(keys["device"], {}).get("count", 0),
        ip_recent_1h=ip.get("recent1h", 0),
        ip_total=ip.get("total", 0),
        address_count=ad.get("count", 0),
        address_discounts=ad.get("discounts", 0),
        phone_count=found.get(keys["phone"], {}).get("count", 0),
    )
    d = score_features(f)
    return _resp(200, {"score": d.score, "action": d.action, "withhold_discount": d.withhold_discount,
                       "reasons": d.reasons, "email_key": e.key})
