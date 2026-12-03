# Pet food signup fraud detection (prototype)

Detects signups that are aliases or extensions of existing accounts, so the 10% first-order discount is not given to reseller accounts like `poonam+1@gmail.com` or `poonam2@gmail.com`.

All data is synthetic. The Python code uses only the standard library.

**Live demo:** https://d3lyod7bg3s7ww.cloudfront.net (the live API may be switched off to save cost; the Try-it page then runs in the browser).

Testing guide: [`TESTING.md`](TESTING.md).

## Run it

```
python3 src/generate_data.py     # creates data/signups.csv (74,000 accounts)
python3 src/analyze.py           # replays signups in time order, prints results
python3 src/normalize.py         # shows email normalisation examples
```

## Website (PawfectGuard)

`site/` is a static site: story page, "Try it" signup check, replay dashboard and "How it works".

```
python3 src/export_site_data.py            # regenerates site/data/*.json from the replay
cd site && python3 -m http.server 8000     # open http://localhost:8000
```

The Try-it page uses the live AWS API when `site/assets/config.js` has an `API_URL` and the API is on. Otherwise, or if the API is off, throttled or failing, it uses the in-browser JavaScript engine. Check that the Python and JavaScript engines agree:

```
python3 tests/dump_python_results.py > /tmp/py.json && node tests/parity_check.js /tmp/py.json
```

## AWS (deployed: API in us-east-1)

Live endpoint: `https://aglkn84ayk.execute-api.us-east-1.amazonaws.com/check`

Scripts live in `aws/`. Set your AWS CLI profile first (`export AWS_PROFILE=<your-sso-profile>`, then `aws sso login`). The scripts read your account number from the profile and use region `us-east-1`.

| Script | Purpose |
|---|---|
| `aws/provision_fraud_api.sh` | DynamoDB table, check Lambda, throttled HTTP API, budget and automatic cost guard. Needs `ALERT_EMAIL`. |
| `aws/deploy_site.sh` | Private S3 bucket and CloudFront for the site. |
| `aws/kill_switch.sh off\|on\|status` | Manual off switch for the live API. |
| `aws/teardown_fraud_api.sh [--site]` | Deletes everything these scripts created. |

Cost controls: API throttle 2 requests per second (burst 5), 7-day logs, on-demand DynamoDB, and a $5 monthly budget with alerts at 50%, 80% (which also switches the API off) and a 100% forecast. This account's Lambda concurrency limit is too low to reserve capacity, so the throttle and the off switch are the main controls.

## Files

| File | Purpose |
|---|---|
| `src/normalize.py` | Email, address and phone normalisation into matching keys |
| `src/generate_data.py` | Synthetic data: 50,000 genuine customers and 24,000 reseller accounts in 4 rings |
| `src/checker.py` | `FraudChecker`: scoring rules and the allow / review / block decision |
| `src/analyze.py` | Replays the data through the checker and reports catch and false-positive rates |
| `src/scoring.py` | Pure scoring function shared by the replay and the Lambda |
| `src/export_site_data.py` | Replays the data and writes the website JSON |
| `site/` | The website |
| `aws/` | Lambda code and deployment, kill switch and teardown scripts |
| `tests/` | Python and JavaScript parity check |
| `ravelin-reference.html` | Printable Ravelin reference sheet |

## Synthetic data

| Group | Accounts | Behaviour |
|---|---|---|
| Genuine | 50,000 | Mostly unique. About 6% are households sharing device, IP and address. About 4% sit behind shared office or university IPs. Some use birth-year emails (`anna1990`) or one honest `+tag`. |
| R1 | 6,500 | Lazy. `name+N@` tags, 8 devices, 3 IPs, phone reuse. |
| R2 | 7,000 | Trailing digits (`katzenfutter482@`), 40 devices, 25 IPs, no phone. |
| R3 | 5,500 | Gmail dot tricks plus digits, 120 devices, 400 proxy IPs. |
| R4 | 5,000 | Hardest. Random-looking names, about 1 device per 5 accounts, 1,500 IPs. Only 5 delivery addresses repeat. |

## How decisions work

The discount is **per account**. A household can have up to **4 accounts** that each get the first-order discount. A household is the accounts sharing one normalised delivery address (unit and flat numbers are ignored). Set `HOUSEHOLD_CAP` in `src/checker.py` to change the limit.

Each signup also gets a risk score from 0 to 100:

| Signal | Weight |
|---|---|
| Email key already used (+tag, trailing digits, Gmail dots removed) | +10, or +20 for 5 or more accounts |
| Alias uses a `+tag` | +10 |
| 2+ or 5+ aliases of the same email key in 24 hours | +25 / +40 |
| 5+ / 20+ signups from the same IP in 1 hour | +25 / +35 |
| IP seen on 50+ accounts overall | +10 |
| Device already on 1-3 / 4+ accounts | +15 / +40 |
| Delivery address already on 5+ accounts | +40 |
| Phone number on 1-3 / 4+ accounts | +15 / +35 |

Decision:
- Score 70 or more: **block** the signup.
- Score 40 to 69: **review**. The account is created, but the discount is withheld.
- Below 40: **allow**. The account gets the discount unless its household already has 4 discounted accounts.

Two safeguards protect genuine households:
- A shared email key alone is weak, because many genuine people are `anna12` or `anna34`.
- Shared device, address and phone signals alone are capped at review. They can lead to a withheld discount but never a block. Blocking needs an email alias pattern or a burst of signups from one IP.

## Results (seed 42)

Households in the synthetic data have 2 to 5 members, so the cap is tested on 5-person households.

| Group | Total | Allowed | Review | Block | Got 10% |
|---|---|---|---|---|---|
| R1 | 6,500 | 5 | 3 | 6,492 | 5 |
| R2 | 7,000 | 15 | 22 | 6,963 | 14 |
| R3 | 5,500 | 11 | 14 | 5,475 | 11 |
| R4 | 5,000 | 25 | 4,881 | 94 | 20 |
| Genuine | 50,000 | 49,480 | 508 | 12 | 49,480 |

- Resellers: 99.8% flagged, 50 accounts got the discount.
- Genuine customers: 12 blocked (0.02%). 520 (1.0%) lost the discount, about two thirds because their household was already at the 4-account cap, the rest because of shared device or phone patterns.
- R4 reuses 5 delivery addresses. The cap allows at most 4 discounts per address, so at most 20 accounts. R4 got exactly 20.

## Read these results with caution

- **The data is synthetic and I wrote both the generator and the rules.** Real resellers will behave differently. Treat the numbers as a demonstration that the method works, not as a forecast.
- **The first account of each ring cannot be detected.** The scores above are for signups after the ring already has some accounts. In production the first few accounts per reseller get through.
- **Blocked attempts are recorded as evidence.** This makes later signups from the same ring easier to catch.
- **A careful reseller who changes email, device, IP, phone and address for every account** will not be caught by these signals. Extra layers would be card fingerprint at checkout, fuzzy name matching and manual review of the review queue.
- **The household cap can be gamed with many addresses.** A reseller who spreads accounts over many addresses (parcel lockers, friends, address variants) gets 4 discounts per address. Watch for addresses that hit the cap quickly, and consider a lower cap for new addresses.
- **The 4-account cap is a policy choice.** Households with 5 or more members lose the discount on the extra accounts.

## Next steps

1. Deploy: log in to AWS, run `provision_fraud_api.sh`, set `API_URL` in `site/assets/config.js`, run `deploy_site.sh`.
2. Link the site from the portfolio as a tile.
3. Voucher check at checkout (delivery address, card fingerprint).
4. Flag addresses that reach the household cap quickly.
5. Try tougher reseller behaviour in the generator and tune the thresholds.
