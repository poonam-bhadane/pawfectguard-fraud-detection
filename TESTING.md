# How to test PawfectGuard

Live site: https://d3lyod7bg3s7ww.cloudfront.net
Live API: https://aglkn84ayk.execute-api.us-east-1.amazonaws.com/check

## 1. Quick tour (5 minutes, in a browser)

### Home page
- The paw sits next to the logo and the puppy with the magnifying glass appears on the right.
- The four numbers show: **€72,000**, **99.8%**, **50**, **12 of 50,000**.
- Make the window narrow (or open on a phone). The puppy moves above the headline and nothing overlaps.

### Try it page: the scenario buttons
Click a scenario, then **Create account**. Expected result:

| Scenario | Decision | Score | Discount | Main reason |
|---|---|---|---|---|
| Genuine new customer | ALLOW | 0 | applied | "No link to any existing account" |
| Reseller: +tag alias | BLOCK | 100 | none | email alias of 2,209 accounts, device used by hundreds |
| Reseller: trailing digits | BLOCK | 100 | none | email alias, burst of aliases, shared device |
| Reseller: Gmail dots | BLOCK | 100 | none | email alias of 1,868 accounts, burst of aliases, shared device |
| Reseller: hidden behind a new name | REVIEW | 40 | withheld | only the delivery address repeats (1,000+ accounts), plus the household cap |
| Family: 3rd member | ALLOW | 0 | applied | household is under the cap |
| Family: 5th member | ALLOW | 0 | withheld | household cap: 4 accounts at this address already got the discount |

At the bottom of the result card you should see a green dot and "Answered by the live AWS API ... in N ms".

### Try it page: your own inputs
Clear every field except the email and press Create account.

| Email | Expected | Why |
|---|---|---|
| `katzenfutter99@gmail.com` | REVIEW, 60 | The email key is seen on 1,691 accounts in a burst, but nothing else links it. Review, not block. |
| `poonam.b+12@gmail.com` | BLOCK, 70 | Heavy alias burst plus a +tag |
| `anna12@gmail.com` | ALLOW, 20 | Matches 33 accounts, but a shared name plus number alone is weak evidence |
| `lena.new@gmail.com` | ALLOW, 0 | Unknown email |
| `P.O.ONAM.B+5@googlemail.com` | BLOCK, 70 | Normalised to the same key as `poonamb@gmail.com` |

Also check that the "Email is matched as:" line shows the normalised key.

### Try it page: edge cases
- Empty email: the browser fallback answers with a score of 0 (the live API would answer 400, the page does not show that error).
- A very long email or odd characters: no crash.
- Change one scenario field at a time (for example the device) and watch the score drop. That shows which signal contributes how much.

### Dashboard
- The page opens on the finished year: **24,000** attempted, **50** got the discount, **€71,850** avoided, **49,480** genuine customers got the discount.
- Press **Replay**. Counters and charts rebuild day by day. The red line in the first chart should stay almost flat.
- Drag the slider to the middle. The date label and the numbers change with it.
- Change **Speed** and press **Restart**.
- The four ring cards show: R1 6,500 accounts / 5 got discount, R2 7,000 / 14, R3 5,500 / 11, R4 5,000 / 20.
- "Cost to genuine customers": 1.0% affected, 12 blocked.
- The review queue table lists reasons and the synthetic truth.

### How it works
- The scoring table, the three score bands (0-39, 40-69, 70+), the architecture flow and the cost and off-switch section all render without broken layout.

## 2. Test the off switch (2 minutes)

1. In a terminal: `export AWS_PROFILE=<your-sso-profile>` and `export AWS_PAGER=""`, then `aws sso login`. Run the next commands from the project folder.
2. `zsh aws/kill_switch.sh off`
3. Reload the Try-it page, pick a scenario, press Create account. The answer is the same, but the note at the bottom now says the live API is switched off and the browser engine answered.
4. `zsh aws/kill_switch.sh on`. Wait a few seconds, try again. The green "live AWS API" note returns.
5. `zsh aws/kill_switch.sh status` shows the current state at any time.

## 3. Test from the command line

```
EP=https://aglkn84ayk.execute-api.us-east-1.amazonaws.com/check

# a reseller alias: expect action "block"
curl -s -X POST $EP -H 'content-type: application/json' \
  -d '{"email":"poonam.b+9001@gmail.com","address":"Mozartgasse 111","postcode":"50235"}'

# a genuine customer: expect action "allow", score 0
curl -s -X POST $EP -H 'content-type: application/json' \
  -d '{"email":"lena.demo@gmail.com","address":"Demostrasse 1","postcode":"12345"}'

# invalid input: expect {"error": "invalid JSON"}
curl -s -X POST $EP -d 'nope'

# throttle test: 30 requests at once. Some succeed (200), the rest are rejected
seq 1 30 | xargs -P 30 -I{} curl -s -o /dev/null -w "%{http_code}\n" -X POST $EP \
  -H 'content-type: application/json' -d '{"email":"a@b.com"}' | sort | uniq -c
```

## 4. Automated checks (local)

```
cd pet-food-fraud-detection
python3 src/generate_data.py          # 74,000 synthetic signups
python3 src/analyze.py                # catch rates and false positives
python3 tests/dump_python_results.py > /tmp/py.json
node tests/parity_check.js /tmp/py.json   # expect: mismatches: 0
```

The parity check proves the Python rules (offline replay and Lambda) and the JavaScript rules (website) give the same answers.

## 5. Cost check (do this after a few days)
- AWS console > Billing and Cost Management > Cost Explorer: group by service. Expect cents.
- AWS console > Budgets > `pfg-monthly`: $5 limit, current spend.
- Check the inbox of your alert email for the budget alert confirmation.

## 6. Portfolio tile
```
cd personal-website
npm run dev        # open the address it prints, find the PawfectGuard tile, click it
npm run build      # must finish without errors
```
The tile opens the live site directly.
