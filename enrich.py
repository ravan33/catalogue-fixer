"""
Catalogue Fixer - Step 2: AI enrichment.

For each product (from output/products.json), asks an LLM to return STRICT JSON:
  - a standardised title in one house format
  - a short, accurate product description for customers and Google
  - structured attributes (product type, thread size, flow rate, colour,
    compatible models, cistern type ...)
  - anything it is unsure about, so a person checks it before publishing

Design choices worth explaining in an interview:
  * Rules first, AI second: audit.py catches the mechanical problems for free;
    the LLM only does the language work.
  * The model is told to use ONLY facts in the input and to list unknowns,
    so it doesn't invent compatibility (a wrong "fits" claim = a return).
  * JSON output is validated; anything malformed is retried once, then skipped
    and logged, so one bad response never breaks a 5,000-product run.
  * Results are cached by product id, so re-running only processes new items.
  * Nothing is published automatically: the output is a CSV for a person to
    approve and import.

Setup:   pip install anthropic
         export ANTHROPIC_API_KEY=...        (never hard-code keys)
Usage:   python enrich.py --limit 20          # try 20 products first
"""
import argparse
import csv
import json
import os
import time
from pathlib import Path

MODEL = os.environ.get("ENRICH_MODEL", "claude-haiku-5-5")  # small + cheap is enough for this job

PROMPT = """You are a product data specialist for Bathroom Spare Parts, a UK online shop for bathroom spares.
Improve ONE product listing. Use ONLY the facts given below. Never invent compatibility, sizes or specs.

House title format: <Brand> <Range/Model if known> <Product type> <Key spec(s)> <Part code>
e.g. "Geberit Type 290 Dual Flush Valve for Ceramic Cisterns 312-450mm 243.320.00.1"

Return JSON only:
{{
 "new_title": string,
 "description": string (2-4 short sentences, UK English, plain and accurate: what it is, what it fits, what problem it fixes),
 "attributes": {{"product_type": string, "brand": string, "part_code": string,
                "thread_size": string|null, "flow_rate": string|null, "colour": string|null,
                "compatible_with": [string], "cistern_type": string|null}},
 "changes": [string]   (what you changed and why, short),
 "needs_human_check": [string]  (anything uncertain or that looks wrong in the source data)
}}

PRODUCT
Category: {category}
Current title: {title}
Part code: {code}
Price: £{price:.2f}
Known issues from audit: {issues}
"""


def call_llm(client, prompt):
    msg = client.messages.create(model=MODEL, max_tokens=900,
                                 messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(text), msg.usage


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--only-issues", action="store_true", help="only products the audit flagged")
    args = ap.parse_args()

    from anthropic import Anthropic  # imported here so audit.py works without it
    client = Anthropic()

    products = json.loads(Path("output/products.json").read_text(encoding="utf-8"))
    if args.only_issues:
        products = [p for p in products if p["issues"]]
    cache_path = Path("output/enriched_cache.json")
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    done, failed, tokens_in, tokens_out = 0, [], 0, 0
    t0 = time.time()
    for p in products[: args.limit]:
        if p["id"] in cache:
            continue
        prompt = PROMPT.format(category=p["category"], title=p["title"], code=p["code"] or "unknown",
                               price=p["price"],
                               issues="; ".join(i["detail"] for i in p["issues"]) or "none")
        for attempt in (1, 2):
            try:
                result, usage = call_llm(client, prompt)
                tokens_in += usage.input_tokens
                tokens_out += usage.output_tokens
                cache[p["id"]] = {"original": p, "ai": result}
                done += 1
                break
            except (json.JSONDecodeError, KeyError) as e:
                if attempt == 2:
                    failed.append((p["id"], str(e)))
            except Exception as e:  # rate limit / network: wait and retry once
                if attempt == 2:
                    failed.append((p["id"], str(e)))
                time.sleep(5)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))

    with open("output/enriched_for_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "url", "old_title", "new_title", "description", "compatible_with",
                    "thread_size", "flow_rate", "colour", "needs_human_check", "approved (Y/N)"])
        for pid, row in cache.items():
            o, a = row["original"], row["ai"]
            at = a.get("attributes", {})
            w.writerow([pid, o["url"], o["title"], a.get("new_title"), a.get("description"),
                        "; ".join(at.get("compatible_with") or []), at.get("thread_size"),
                        at.get("flow_rate"), at.get("colour"),
                        "; ".join(a.get("needs_human_check") or []), ""])

    secs = time.time() - t0
    print(f"Enriched {done} products in {secs:.0f}s ({secs / max(done, 1):.1f}s each). "
          f"Failed: {len(failed)}. Tokens in/out: {tokens_in}/{tokens_out}.")
    for pid, err in failed:
        print("  failed", pid, err)


if __name__ == "__main__":
    main()
