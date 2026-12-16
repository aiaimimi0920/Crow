"""Extract new-home inventory and absorption periods from the same documents as the resale table."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_five_panels import load_inputs
from .run_city_regime import _verified
from .run_city_resale_borrow import BJ
from .run_city_resale_monthly import SOURCE, SOURCE_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDCLOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "564c45ff0d748e9f6265ea8a2032d0dfa188d1d61a310942095baaa94ed08d8c"
HEAD = ["能级", "城市", "库存面积", "环比", "同比", "去化周期", "环比", "同比"]
CAPTION = re.compile(
    r"(20\d\d)年(\d{1,2})月全国重点城市新房库存面积及去化周期（单位：万平、月）"
)


def table(words, cities):
    top = min((w[1] for w in words if w[4] == "能级"), default=None)
    if top is None:
        return None
    caption = "".join(w[4] for w in sorted(words) if top - 24 < w[1] < top - 2)
    m = CAPTION.fullmatch(caption)
    if not m:
        return None
    header = sorted(w for w in words if abs(w[1] - top) < 2)
    if [w[4] for w in header] != HEAD:
        raise ValueError("unrecognized inventory columns")
    bottom, label = min(
        (w[1], w[4]) for w in words if w[1] > top and w[4].startswith("资料来源")
    )
    vendor = re.match("资料来源：(万得|同花顺)", label)
    if not vendor:
        raise ValueError("unknown data provider")
    rows = {}
    for x, y, x2, _, city, *_ in words:
        if not top + 2 < y < bottom or city not in cities:
            continue
        if city in rows:
            raise ValueError("repeated location")
        if abs(header[1][0] + header[1][2] - x - x2) > 18:
            raise ValueError("unexpected inventory layout")
        values = []
        for h in header[2:]:
            cells = [
                v[4]
                for v in words
                if abs(v[1] - y) < 2 and abs((v[0] + v[2] - h[0] - h[2]) / 2) < 14
            ]
            if len(cells) > 1:
                raise ValueError("ambiguous inventory cell")
            values.append(cells[0] if cells else None)
        rows[city] = values
    if not rows:
        raise ValueError("incomplete monthly inventory panel")
    return {"month": f"{m[1]}-{int(m[2]):02}", "vendor": vendor[1], "rows": rows}


def confirm(rows, text):
    verified = {}
    rejected = []
    plain = "".join(text.split())
    for k, row in rows.items():
        if not all(
            re.fullmatch(
                r"\d+(?:\.\d+)?" if i in (0, 3) else r"-?\d+(?:\.\d+)?%", v or ""
            )
            for i, v in enumerate(row)
        ):
            rejected.append([k, "incomplete"])
        elif plain.count(k + "".join(row)) != 1:
            rejected.append([k, "secondary"])
        else:
            verified[k] = row
    return verified, rejected


def repeated(code, report_month, table_month):
    return (code, report_month, table_month) == (
        "AP202402201622410156",
        "2024-01",
        "2023-12",
    )


def extract(cache, r, cities):
    import pymupdf
    from pypdf import PdfReader

    code = r["id"]
    if not re.fullmatch("AP[0-9]{18}", code):
        raise ValueError("invalid document code")
    path = (cache / (code + ".pdf")).resolve()
    if path.parent != cache.resolve():
        raise ValueError("invalid cache path")
    with pymupdf.open(stream=_verified(path, r["pdf"][1]), filetype="pdf") as doc:
        found = [
            (i, z)
            for i in range(6, 16)
            if (z := table(doc[i].get_text("words"), cities))
        ]
    if not found:
        return {"id": code, "status": "no_table"}
    ((j, z),) = found
    month = z["month"]
    if repeated(code, r.get("month"), month):
        return {
            "id": code,
            "status": "prior_month_table",
            "page": j + 1,
            "month": month,
        }
    if month != r.get("month", month) or not re.match(
        rf"房地产行业(?:{month[:4]}年)?{int(month[5:])}月月报", r["title"]
    ):
        raise ValueError("month mismatch")
    z["rows"], rejected = confirm(z["rows"], PdfReader(path).pages[j].extract_text())
    return dict(id=code, status="matched", page=j + 1, rejected=rejected, **z)


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    ref, cal = load_inputs()[1:3]
    cities = set().union(*(set(g[min(g)][1]) for g in (ref, *cal.values())))
    if len(cities) != 68 or cities.intersection(HOLDOUT_CITIES):
        raise ValueError("unexpected city scope")
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    rows = [extract(cache, r, cities) for r in reports]
    return {
        "catalog_sha256": SOURCE_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_available_at": datetime.now(BJ).isoformat(),
        "historical_vintage_verified": False,
        "reports": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with out.open("xb") as f:
        f.write(raw)
    print(out, sha256(raw).hexdigest())
