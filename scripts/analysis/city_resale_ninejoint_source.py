"""Read the new-home weekly prints from the same hashed resale snapshots."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

from .run_city_regime import _verified
from .run_city_resale_ninepulse import TABLE as EARLY
from .run_city_resale_ninepulse import TABLE_SHA as EARLY_SHA
from .run_city_resale_nineturn import TABLE as LATE
from .run_city_resale_nineturn import TABLE_SHA as LATE_SHA

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_NINEJOINT_SOURCES_20261216.json"
PRINT = re.compile(
    r"(\d{4})年第(\d+)周，全国(\d+城商品住宅|30大中城市|\d+城)成交面积(\d+)万平米，"
    r"同比(?:(下降|增加|增长)(\d+)%|持平)，"
)


def extract(text, row):
    body = "".join(text.split())
    matches = list(PRINT.finditer(body))
    if len(matches) != 1:
        return {"skip": "missing_or_ambiguous"}
    found = matches[0]
    year, week, scope, area, word, amount = found.groups()
    if (int(year), int(week)) != (row["year"], row["week"]):
        raise ValueError("different observation week")
    if scope == "30大中城市":
        after = body[found.end() :].split("二手房")[0]
        if "全国30大中城市新房成交面积" not in after:
            return {"skip": "unconfirmed"}
    elif scope.endswith("城") and not re.search(
        r"新房：(?:根据房管局数据，)?$", body[: found.start()]
    ):
        return {"skip": "unconfirmed"}
    rate = int(amount or 0) * (-1 if word == "下降" else 1)
    if rate < -100 or not int(area) or scope.startswith("0"):
        raise ValueError("invalid new-home print")
    return {"scope": scope, "area": int(area), "yoy_pct": rate}


def rebuild(early, late):
    out = {}
    for cache, index, digest in ((early, EARLY, EARLY_SHA), (late, LATE, LATE_SHA)):
        for row in json.loads(_verified(index, digest))["reports"]:
            if "skip" in row:
                continue
            code = row["id"]
            if code in out:
                raise ValueError("duplicate weekly report")
            html = _verified(cache / (code + ".html"), row["sha256"]).decode()
            meta = json.loads(re.search(r"var zwinfo = (\{.*\})\s*;", html)[1])
            visible = "".join(
                p.get_text() for p in BeautifulSoup(html, "html.parser").select("p")
            )
            result = extract(visible, row)
            if meta["info_code"] != code or result != extract(
                meta["notice_content"], row
            ):
                raise ValueError(("different new-home print", code))
            out[code] = result
    if len(out) != 199:
        raise ValueError("different weekly universe")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("early", type=Path)
    parser.add_argument("late", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    data = rebuild(args.early, args.late)
    if args.create:
        with TABLE.open("xb") as f:
            f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    if data != json.loads(TABLE.read_bytes()):
        raise ValueError("new-home source mismatch")
    print(sha256(TABLE.read_bytes()).hexdigest())
    print(Counter(r.get("scope", r.get("skip")) for r in data.values()))
