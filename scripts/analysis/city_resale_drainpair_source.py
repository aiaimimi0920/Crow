"""Recover only absorption periods from pre-tier BOC monthly tables."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_five_panels import load_inputs
from .run_city_regime import _verified
from .run_city_resale_borrow import BJ
from .run_city_resale_demandclock_source import CAPTION, HEAD
from .run_city_resale_monthly import SOURCE, SOURCE_SHA

OUTPUT = "docs/analysis/six-month/CITY_RESALE_DRAINPAIR_SOURCES_20261216.json"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRAINPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "85206f5210d32c97a8d4aeb3935687b965cc10e82c9f6877944c65a014a03446"
FIRST = "AP202108101509281582"


def layout(words, code):
    for word in words:
        if word[4] != "去化周期":
            continue
        top = word[1]
        caption = "".join(w[4] for w in sorted(words) if top - 24 < w[1] < top - 2)
        m = CAPTION.fullmatch(caption)
        if not m:
            continue
        head = sorted(v for v in words if abs(v[1] - top) < 2)
        labels = [v[4] for v in head]
        if labels == HEAD:
            continue
        expected = HEAD[1:]
        if code == FIRST:
            expected[1] = "成交面积"
        if labels != expected:
            raise ValueError("unexpected legacy header")
        bottom, label = min(
            (w[1], w[4]) for w in words if w[1] > top and w[4].startswith("资料来源")
        )
        if not label.startswith("资料来源：万得"):
            raise ValueError("changed legacy vendor")
        yield f"{m[1]}-{int(m[2]):02}", head, bottom


def rates(words, head, bottom, cities, plain):
    rows = {}
    skipped = []
    for x, y, x2, _, city, *_ in words:
        if not head[0][1] + 2 < y < bottom or city not in cities:
            continue
        if (
            abs(x + x2 - head[0][0] - head[0][2]) > 18
            or city in rows
            or city in skipped
        ):
            raise ValueError("ambiguous legacy city")
        # Never use the first three values: the first edition labels them inconsistently.
        values = []
        for h in head[-3:]:
            found = [
                v[4]
                for v in words
                if abs(v[1] - y) < 2 and abs(v[0] + v[2] - h[0] - h[2]) < 36
            ]
            if len(found) > 1:
                raise ValueError("ambiguous duration")
            values.append(found[0] if found else "")
        if not all(
            re.fullmatch(r"\d+(?:\.\d+)?" if i == 0 else r"-?\d+(?:\.\d+)?%", v)
            for i, v in enumerate(values)
        ):
            skipped.append(city)
            continue
        prefix = r"\d+(?:\.\d+)?(?:-?\d+(?:\.\d+)?%){2}"
        if len(re.findall(city + prefix + re.escape("".join(values)), plain)) != 1:
            raise ValueError(("different text extraction", city, values))
        rows[city] = values
    if not rows:
        raise ValueError("empty legacy table")
    return rows, skipped


def extract(folder, r, cities):
    import pymupdf
    from pypdf import PdfReader

    code = r["id"]
    if not re.fullmatch("AP[0-9]{18}", code):
        raise ValueError("unexpected report code")
    path = (folder / (code + ".pdf")).resolve()
    if path.parent != folder.resolve():
        raise ValueError("outside report directory")
    raw = _verified(path, r["pdf"][1])
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        found = []
        for i in range(6, min(len(doc), 16)):
            words = doc[i].get_text("words")
            for m, head, bottom in layout(words, code):
                found.append((i, m, words, head, bottom))
        if not found:
            return None
        ((i, m, words, head, bottom),) = found
    if m != r.get("month", m) or not re.match(
        rf"房地产行业(?:{m[:4]}年)?{int(m[5:])}月月报", r["title"]
    ):
        raise ValueError("wrong inventory month")
    plain = "".join(PdfReader(path).pages[i].extract_text().split())
    rows, skipped = rates(words, head, bottom, cities, plain)
    return {
        "id": code,
        "sha256": r["pdf"][1],
        "page": i + 1,
        "month": m,
        "vendor": "万得",
        "rows": rows,
        "skipped": skipped,
    }


def rebuild(folder):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    ref, cal = load_inputs()[1:3]
    cities = set().union(*(set(g[min(g)][1]) for g in (ref, *cal.values())))
    if len(cities) != 68 or cities.intersection(HOLDOUT_CITIES):
        raise ValueError("unexpected city universe")
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    rows = [z for r in reports if (z := extract(folder, r, cities))]
    if len(rows) != 15 or len({r["month"] for r in rows}) != 15:
        raise ValueError("incomplete legacy report set")
    return {"protocol": PROTOCOL_SHA, "catalog": SOURCE_SHA, "reports": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    facts = rebuild(args.copies)
    path = ROOT / OUTPUT
    if args.create:
        data = {**facts, "extracted": datetime.now(BJ).isoformat()}
        with path.open("xb") as f:
            f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    raw = path.read_bytes()
    archived = json.loads(raw)
    print(archived.pop("extracted"), sha256(raw).hexdigest())
    if archived != facts:
        raise ValueError("different absorption data")
