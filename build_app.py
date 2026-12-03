"""Builds index.html: injects the audit output and page details into the web app template."""
import json
from pathlib import Path
data = {
    "products": json.loads(Path("output/products.json").read_text(encoding="utf-8")),
    "summary": json.loads(Path("output/audit_summary.json").read_text(encoding="utf-8")),
    "pages": json.loads(Path("data/page_details.json").read_text(encoding="utf-8")),
}
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
html = Path("app_template.html").read_text(encoding="utf-8").replace("/*DATA*/", blob)
Path("index.html").write_text(html, encoding="utf-8")
print("index.html", len(html) // 1024, "KB")
