"""
Catalogue Fixer - Step 1: rule-based audit.

Reads a product listing export (category | title | part code | price | url),
checks every product against a set of data-quality rules, and writes:
  - output/products.json      clean structured data (used by the web app)
  - output/audit_issues.csv   one row per issue, ready to hand to the team
  - output/audit_summary.json headline numbers

No AI is used in this step on purpose: these checks are cheap, fast and
100% repeatable. AI is only used afterwards (enrich.py) for the work that
needs language understanding: rewriting titles/descriptions and pulling out
attributes such as thread size, flow rate and compatible models.

Usage:  python audit.py data/raw_listings.txt
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

BASE_URL = "https://www.bathroomspareparts.co.uk/"

# Known misspellings seen in real listings -> correct spelling.
SPELLING = {
    "thermostaic": "thermostatic",
    "nickle": "nickel",
    "honeycombe": "honeycomb",
    "incldues": "includes",
    "gpn": "gpm",
}

# Words that should keep a fixed form in titles.
BRAND_FORMS = {"neoperl", "geberit", "aqualisa", "adora", "alpi", "aqata", "abacus",
               "burlington", "bristan", "cifial", "axor", "bathstore", "armitage", "shanks"}

SEVERITY = {
    "zero_price": "High",
    "duplicate_listing": "High",
    "near_duplicate_code": "High",
    "price_mismatch_same_code": "Medium",
    "missing_part_code": "Medium",
    "spelling": "Medium",
    "formatting": "Low",
    "inconsistent_case": "Low",
}

FIX_MINUTES = {  # rough minutes a person needs to find and fix each issue by hand
    "zero_price": 5, "duplicate_listing": 10, "near_duplicate_code": 10,
    "price_mismatch_same_code": 5, "missing_part_code": 8, "spelling": 2,
    "formatting": 1, "inconsistent_case": 1,
}


def parse(path):
    products = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        category, rest = line.split("|", 1)
        title, code, price, slug = rest.rsplit("|", 3)  # titles can contain '|'
        products.append({
            "id": f"P{i:03d}",
            "category": category.strip(),
            "title": title,
            "code": code.strip(),
            "price": float(price),
            "url": BASE_URL + slug.strip(),
            "brand": guess_brand(title),
        })
    return products


def guess_brand(title):
    t = title.lower()
    if t.startswith("armitage shanks"):
        return "Armitage Shanks"
    if t.startswith("bc designs"):
        return "BC Designs"
    if t.startswith("alca plast"):
        return "Alca Plast"
    if t.startswith("a&j gummers"):
        return "A&J Gummers"
    first = title.split()[0]
    return first if first.lower() in BRAND_FORMS or first[0].isalpha() and not first[0].isdigit() else "Unbranded"


def norm_code(code):
    """Normalise a part code so near-identical codes can be compared."""
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def audit(products):
    issues = []

    def add(p, kind, detail, fix):
        issues.append({"id": p["id"], "title": p["title"], "code": p["code"], "url": p["url"],
                       "issue": kind, "severity": SEVERITY[kind], "detail": detail, "suggested_fix": fix})

    by_code = defaultdict(list)
    by_norm = defaultdict(list)
    by_title_core = defaultdict(list)

    for p in products:
        t = p["title"]
        if p["price"] <= 0:
            add(p, "zero_price", f"Listed at £{p['price']:.2f}.",
                "Set the correct price or hide the product if it is unavailable.")
        if not p["code"]:
            add(p, "missing_part_code", "No manufacturer part code in the title.",
                "Add the manufacturer part number so customers and Google can match it.")
        for wrong, right in SPELLING.items():
            if re.search(rf"\b{wrong}\b", t, re.I):
                add(p, "spelling", f"'{wrong}' should be '{right}'.", f"Replace '{wrong}' with '{right}'.")
        if "  " in t or re.search(r"\s[-:]\s*[-:]", t) or t != t.strip():
            add(p, "formatting", "Double spaces or stray punctuation in the title.",
                "Tidy spacing and punctuation.")
        words = t.split()
        if len(words) > 1 and words[1][0].islower() and words[1].lower() not in {"m22", "m24"}:
            add(p, "inconsistent_case", "Title is not in title case like the rest of the range.",
                "Use the standard title format.")
        if p["code"]:
            by_code[p["code"]].append(p)
            by_norm[norm_code(p["code"])].append(p)
        core = re.sub(r"\bassembled\b", "", t, flags=re.I).strip().lower()
        by_title_core[core].append(p)

    # Same code on several listings (ASSEMBLED versions are a legitimate variant)
    for code, group in by_code.items():
        plain = [p for p in group if "assembled" not in p["title"].lower()]
        if len(plain) > 1:
            for p in plain:
                others = ", ".join(o["id"] for o in plain if o is not p)
                add(p, "duplicate_listing", f"Part code {code} is also listed as {others}.",
                    "If it is the same part, merge into one page that lists every compatible valve/model "
                    "and redirect the other URLs (stops duplicate-content SEO penalties and split reviews).")
        prices = {o["price"] for o in plain}
        if len(prices) > 1:
            for p in plain:
                add(p, "price_mismatch_same_code",
                    f"Same part code sold at different prices: {', '.join(f'£{x:.2f}' for x in sorted(prices))}.",
                    "Pick one price for this part.")

    # Codes that differ only by punctuation, or by two swapped letters (typos)
    codes = list(by_norm.keys())
    seen = set()
    for a in codes:
        for b in codes:
            if a >= b or (a, b) in seen:
                continue
            if len(a) == len(b) and len(a) >= 5:
                diff = [i for i in range(len(a)) if a[i] != b[i]]
                if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
                    seen.add((a, b))
                    for p in by_norm[a] + by_norm[b]:
                        add(p, "near_duplicate_code",
                            f"Codes '{by_norm[a][0]['code']}' and '{by_norm[b][0]['code']}' differ only by two swapped letters - probably a typo.",
                            "Check the manufacturer code and correct the wrong one.")
    for n, group in by_norm.items():
        raw = {p["code"] for p in group}
        if len(raw) > 1:
            for p in group:
                add(p, "near_duplicate_code",
                    f"The same code is written differently: {', '.join(sorted(raw))}.",
                    "Use one consistent code format.")
    return issues


def main(src):
    out = Path("output")
    out.mkdir(exist_ok=True)
    products = parse(src)
    issues = audit(products)

    flagged = {i["id"] for i in issues}
    by_type = defaultdict(int)
    for i in issues:
        by_type[i["issue"]] += 1
    minutes = sum(FIX_MINUTES[i["issue"]] for i in issues)

    for p in products:
        p["issues"] = [{k: i[k] for k in ("issue", "severity", "detail", "suggested_fix")}
                       for i in issues if i["id"] == p["id"]]
    (out / "products.json").write_text(json.dumps(products, ensure_ascii=False, indent=1), encoding="utf-8")

    with open(out / "audit_issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(issues[0].keys()))
        w.writeheader()
        w.writerows(sorted(issues, key=lambda i: ("High", "Medium", "Low").index(i["severity"])))

    summary = {
        "products_checked": len(products),
        "products_with_issues": len(flagged),
        "issues_found": len(issues),
        "issues_by_type": dict(sorted(by_type.items(), key=lambda kv: -kv[1])),
        "high_severity": sum(1 for i in issues if i["severity"] == "High"),
        "estimated_manual_fix_minutes": minutes,
        "categories": sorted({p["category"] for p in products}),
    }
    (out / "audit_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/raw_listings.txt")
