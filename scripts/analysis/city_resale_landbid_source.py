"""Read the month-specific residential land auction premium, not all land or annual means."""

import json
import re
import sys
from pathlib import Path

from .city_resale_borrow_source import checked

SOURCE = "docs/analysis/six-month/CITY_RESALE_MONTHLY_SOURCES_20261214.json"
SHA = "e672f5b5334d99169bdfd852426bd376617ac3dc6e26aa4e33abf49919d607d4"
CAPTION = re.compile(
    r"图表\d+[.．](\d+)月(?:本月)?(百城|全国)住宅类用地(?:成交)?平均溢价率为?(\d+(?:\.\d+)?)%"
)


def extract(root):
    import pymupdf
    from pypdf import PdfReader

    path = Path(__file__).resolve().parents[2] / SOURCE
    out = {}
    for r in json.loads(checked(path, SHA))["reports"]:
        code = r["id"]
        f = root / (code + ".pdf")
        with pymupdf.open(stream=checked(f, r["pdf"][1]), filetype="pdf") as doc:
            texts = {i: "".join(doc[i].get_text().split()) for i in range(9, 19)}
        ((i, match),) = [(i, m) for i, s in texts.items() for m in CAPTION.finditer(s)]
        month, scope, value = match.groups()
        if int(month) != int(re.search(r"(\d+)月月报", r["title"])[1]):
            raise ValueError(f"{code}: incorrect period")
        if scope == "全国" and not any(
            "全国（300城）住宅类用地" in s for s in texts.values()
        ):
            raise ValueError(f"{code}: unknown scope")
        independent = "".join(PdfReader(f).pages[i].extract_text().split())
        if match[0] not in independent:
            raise ValueError(f"{code}: unconfirmed premium")
        out[code] = {
            "page": i + 1,
            "period": int(month),
            "scope": 100 if scope == "百城" else 300,
            "pct": value,
        }
    return out


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1])), ensure_ascii=False, indent=2))
