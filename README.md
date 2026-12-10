# Book Transition Kit

[![ci](https://github.com/pg2342-hub/book-transition-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/book-transition-kit/actions/workflows/ci.yml)

When an advisor moves a book of business to a new custodial platform, every account is re-papered. Moves rarely stall on the transfer form. They stall on what turns up household by household: a name that does not match, an IRA with no beneficiary, a trust with no certification, a fund the receiving custodian will not hold. This kit reads the two exports an advisor already has (the CRM contacts and the current custodian's positions), joins them in code, sends Claude only the accounts code cannot settle, and puts every exception in front of a person with its evidence and the document that clears it. Once a household's exceptions are approved, the household goes into the load file.

Demo page: https://pranavgudise.dev/book-transition-kit/

## The flow

| Step | What happens | Code |
| --- | --- | --- |
| 1. Holdings | Real securities resolved on OpenFIGI (tickers and CUSIPs); Treasury CUSIPs from Treasury auction data; closing prices from a public quote endpoint | `scripts/fetch_securities.py` |
| 2. Synthetic book | About 250 households sized on a real adviser's Form ADV mix, with issues planted at set rates and the answer for each in `data/truth.jsonl` | `btk/gen.py`, `scripts/generate.py` |
| 3. Code first | Parse titles and registrations, join owners on exact names, apply position rules (money market sold to cash, fractional shares as cash in lieu, blockers for annuities, alternatives, foreign ordinaries, advisor-only funds, CDs with no CUSIP) | `btk/core.py` |
| 4. Claude on the rest | Accounts whose names do not join, titles printed last name first, custodian notes on a position, IRAs whose owner has a CRM note. Each answer quotes the title and CRM text it used; code rejects any quote that is not there and sends low-confidence answers to a person | `btk/claude.py`, `scripts/classify.py` |
| 5. Approve and load | Exception queue with evidence and the action that clears each item. A household reaches `out/load_file.csv` only when all of its exceptions are approved | `scripts/assemble.py`, `web/` |

## Results

Synthetic book: 248 households, 743 accounts, 6,038 positions, about $402.1M. 441 planted issues across 17 types.

| | Right owner | Wrong owner | Not matched | Issues caught | Missed | False flags |
| --- | --- | --- | --- | --- | --- | --- |
| Exact name join, no Claude | 576 | 0 | 167 | 255 | 186 | 0 |
| Code + Claude, run 1 | 743 | 0 | 0 | 441 | 0 | 0 |
| Code + Claude, run 2 | 741 | 0 | 2 | 440 | 1 | 0 |
| Code + Claude, run 3 | 743 | 0 | 0 | 441 | 0 | 0 |

- 298 of 743 accounts go to Claude each run; the other 445 are settled in code.
- Run 2 returned two accounts at low confidence; both went to a person as unmatched rather than to a wrong owner. 741 of 743 accounts got the same owners on all three runs.
- Two development runs came first (`runs/archive/`). The first ranked candidate households badly and mismatched 5 accounts; the fix ranks candidates by name and street before the prompt is built. The second raised 2 inherited-IRA flags on the wrong account; code now checks that the account ending Claude quotes is the account in hand.
- Claude calls for everything in `runs/` cost $8.27 (`out/spend.json`).

These are scores against planted issues whose patterns the prompt describes, so they measure the pipeline against known answers, not a real firm's error rate.

## Data

- People, addresses and accounts are synthetic and labeled `SYNTHETIC` in the file names.
- CRM export: Wealthbox-style contacts with household name and household title columns, per [Wealthbox contact import guidance](https://help.wealthbox.com/hc/en-us/articles/29980448521627-How-do-I-import-Contacts).
- Custodian export: modeled on a Schwab Advisor Center account and position export, as described in [this migration guide](https://help.wealthbox.com/hc/en-us/articles/29980346363163-How-can-I-migrate-data-from-Schwab-Advisor). The exact column set is an assumption.
- Holdings: 74 real securities (66 tickers, 8 Treasury CUSIPs) resolved on the [OpenFIGI API](https://www.openfigi.com/api); Treasuries from the [Treasury auctions dataset](https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/). `data/securities.json`.
- Sizing: SEC Form ADV data for a New York adviser with about $472M in regulatory assets and 948 accounts. The firm is not named and none of its clients are modeled.

## Scope

What the receiving custodian will hold (advisor-only funds, foreign ordinaries) is a stated assumption in `btk/config.py`, not any custodian's policy. Treasuries and CDs are valued at par. The demo page replays the recorded Claude answers and re-runs the rules in the browser (a TypeScript port held to the Python by `tests/parity.test.ts`); an uploaded file that changes an account with no recorded answer shows that account as needing mapping by a person.

## Run it yourself

```bash
pip install -r requirements.txt
python scripts/generate.py
ANTHROPIC_API_KEY=... python scripts/classify.py --runs 3
python scripts/assemble.py
pytest -q
npm ci && npm test
```

Model calls go through the Message Batches API with a cached system prompt. An answer whose prompt matches one in `runs/` is reused, never paid for twice. CI runs the tests and re-scores the recorded answers (no API calls) to confirm the committed outputs and page rebuild byte for byte.
