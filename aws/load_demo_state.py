"""Load site/data/demo_state.json into the DynamoDB table (uses the AWS CLI, no boto3 needed).

Usage: python3 aws/load_demo_state.py <profile> <region> <table>
"""
import json
import os
import subprocess
import sys
import tempfile

profile, region, table = sys.argv[1:4]
state = json.load(open(os.path.join(os.path.dirname(__file__), "..", "site", "data", "demo_state.json")))


def n(v):
    return {"N": str(int(v))}


items = []
for k, v in state["emails"].items():
    items.append({"pk": {"S": "email#" + k}, "count": n(v["count"]), "recent24h": n(v["recent24h"])})
for k, v in state["devices"].items():
    items.append({"pk": {"S": "device#" + k}, "count": n(v)})
for k, v in state["ips"].items():
    items.append({"pk": {"S": "ip#" + k}, "total": n(v["total"]), "recent1h": n(v["recent1h"])})
for k, v in state["addresses"].items():
    items.append({"pk": {"S": "addr#" + k}, "count": n(v["count"]), "discounts": n(v["discounts"])})
for k, v in state["phones"].items():
    items.append({"pk": {"S": "phone#" + k}, "count": n(v)})

print(f"loading {len(items)} items into {table}")
for i in range(0, len(items), 25):
    batch = items[i:i + 25]
    req = {table: [{"PutRequest": {"Item": it}} for it in batch]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(req, fh)
        path = fh.name
    for attempt in range(5):
        out = subprocess.run(["aws", "dynamodb", "batch-write-item", "--request-items", "file://" + path,
                              "--profile", profile, "--region", region],
                             capture_output=True, text=True)
        if out.returncode == 0:
            try:
                unprocessed = json.loads(out.stdout or "{}").get("UnprocessedItems", {})
            except ValueError:
                unprocessed = {}
            if not unprocessed:
                break
            req = unprocessed
            json.dump(req, open(path, "w"))
        else:
            print(out.stderr.strip()[:300])
    os.unlink(path)
    if (i // 25) % 40 == 0:
        print(f"  {i + len(batch)}/{len(items)}")
print("done")
