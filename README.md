# Catalogue Fixer: AI Challenge for Bathroom Spare Parts

By Sai Kiran Reddy Pullamgari

## The business problem
Bathroom Spare Parts sells thousands of very similar products (flush valves, cartridges, aerators, wastes) that are told apart by part codes and small details. When listings have mistakes, customers order the wrong part (returns), can't find the right one (lost sales, "which part?" emails) and Google ranks the pages lower (duplicates, thin descriptions).

Checking and rewriting listings by hand is slow, so problems build up.

## What it does
1. **Audit (rules, no AI):** `audit.py` checks every listing for £0.00 prices, duplicate listings, mistyped or inconsistent part codes, spelling, formatting and missing part codes.
2. **AI fix:** `enrich.py` (and the web app) asks an LLM to rewrite each listing in one house format, write a short accurate description and extract specs (thread size, flow rate, colour, compatible models) as JSON. It may only use facts it is given, and must list anything uncertain.
3. **Page check:** the AI compares a full product page (title, prices, description, spec table) and finds contradictions.
4. **Photo ID:** the AI reads a customer photo (shape, colour, printed codes), searches the catalogue and returns the closest real products with links, a confidence score and questions to confirm.
5. **Run on any export:** the web app has the same audit rules built in, so the team can choose their full catalogue CSV and audit it in the browser (nothing leaves the computer). It also gives instant rule-based auto-fixes for spelling, capitals and spacing, with no AI needed.
6. **Human approval:** nothing is published automatically. Approved changes export as a CSV for bulk import.

## Results on real data
- 167 public listings from 4 categories (collected 3 Dec 2026)
- **38 faults in 29 listings (17%), 24 high-severity, found in 0.09 seconds**
- Examples:
  - Two products listed at £0.00 (243.094.00.1, 243.095.00.1)
  - The same Aqata cartridge listed three times under three spellings of its code: LINSC50, LINCS50 and LINSC/50
  - Duplicate pages for the same part code (282.350.KD.1, 244.820.00.1, 5E2.1102, MB1113, 214004, CR-101C)
  - Misspellings: "Thermostaic", "Nickle", "Honeycombe"
- Product page example: the Geberit 240.622.00.1 listing shows £23.00, but its page shows £30.44, says "discontinued" and its spec table gives a different part number (244.820.00.1).

## Files
| File | What it is |
|---|---|
| `data/raw_listings.txt` | the collected listings (category, title, code, price, URL) |
| `data/page_details.json` | 3 full product pages used for Page check |
| `audit.py` | rules engine, writes `output/audit_issues.csv`, `products.json`, `audit_summary.json` |
| `enrich.py` | batch AI enrichment with JSON validation, retry, caching and a review CSV |
| `build_app.py` + `app_template.html` | builds the web app (`index.html`) with the audit data inside |

Run it:
```
python audit.py data/raw_listings.txt
pip install anthropic && export ANTHROPIC_API_KEY=...   # needs your own key
python enrich.py --only-issues --limit 20
python build_app.py
```

## How I built it (tools)
- Python for collection, the rules engine and the batch pipeline
- Claude LLM: structured JSON output, vision for photos, model tiers chosen per job (a fast model for bulk rewrites, a stronger one for page checks and photos)
- HTML/JavaScript web app for the demo and human review
- Claude as a coding assistant to build faster

## Design decisions (worth explaining in the interview)
- **Rules first, AI second.** Mechanical checks are free, instant and always give the same answer. AI is only used where language understanding is needed, which keeps cost low and results predictable.
- **No invented facts.** A wrong "fits" claim means a wrong order and a return, so the AI may only use given facts and must list doubts.
- **Human in the loop.** The AI suggests and a person approves. This builds trust and catches mistakes.
- **Built for scale.** Results are cached, bad JSON is retried once then logged, and one failure never stops a 5,000-product run.

## What I'd do next with access to internal systems
- Run the audit nightly on the full catalogue and alert the team only about new faults
- Compare against supplier price lists (below-cost and out-of-date prices)
- Add compatibility from manufacturer diagrams so "find by model" covers every brand
- Put Photo ID on the website and in the phone team's tools, then measure fewer "which part?" emails and returns
- Connect the inbox: sort enquiries, look up orders and draft replies for approval
