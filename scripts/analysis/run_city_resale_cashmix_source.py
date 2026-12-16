"""Read the current month only from hash-pinned local RMB statements."""

import argparse
import json
import re
from datetime import datetime
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from urllib.parse import unquote

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import city_beijing_credit_source as bj
from . import run_city_resale_loanparts_source as lp
from .city_local_deposits import units
from .run_city_credit_vintage import filename_day
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHMIX_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a75aad4727fb27dc6317eee869b6a352b167ba9a9f8263b9fc7a7e1bda213a1e"
COAST = "city-resale-loanparts-source-20261214-v1.json"
COAST_SHA = "169a351ea6c262279afcbb3ac88a61e6bcb4edb7534f20eddfdbc985b9be9112"
SPLIT = ["（1）活期存款", "（2）定期及其他存款"]
LABELS = ["1.住户存款", *SPLIT, "2.非金融企业存款", *SPLIT]


def validate(values):
    if (
        len(values) != 6
        or min(values) <= 0
        or any(abs(values[i] - values[i + 1] - values[i + 2]) > 1 for i in (0, 3))
    ):
        raise ValueError("unreconciled deposit split")
    return values


def capital(rows, m):
    modern = m >= "2025-01"
    start = 6 if modern else 5
    i = int(m[-2:]) if modern else 1
    labels = ["".join(str(r[0]).split()) for r in rows]
    block = rows[start : start + 6]
    if (
        labels[start - 1 : start + 6] != ["（一）境内存款", *LABELS]
        or any(labels.count(k) != 1 for k in LABELS[::3])
        or (modern and any(v != "" for r in block for v in r[i + 1 :]))
    ):
        raise ValueError("changed Beijing deposit layout")
    # Enterprise balances exceed the household loan reader's ceiling from 2026-03.
    raw = [r[i] for r in rows[start - 1 : start + 6]]
    if any(type(x) not in (int, float) or not 0 < x < 1_000_000 for x in raw):
        raise ValueError("invalid deposit balance")
    domestic, *vs = (Decimal(str(x)) for x in raw)
    if vs[0] + vs[3] > domestic:
        raise ValueError("sector balances exceed domestic deposits")
    if any(abs(vs[j] - vs[j + 1] - vs[j + 2]) > Decimal("0.000001") for j in (0, 3)):
        raise ValueError("changed Beijing deposit precision")
    return validate([units(x) for x in vs])


def coast(text, m):
    labels = ["（一）境内存款", *LABELS]
    pattern = "".join(re.escape(s) + r"((?:\s+[0-9]+)+)\s*" for s in labels)
    matches = re.findall(pattern + r"3\.(?:广义政府|财政性)存款", text)
    if len(matches) != 1 or any(text.count(k) != 1 for k in LABELS[::3]):
        raise ValueError("ambiguous Qingdao deposits")
    rows = [[int(v) for v in s.split()] for s in matches[0]]
    if any(len(r) != int(m[-2:]) for r in rows):
        raise ValueError("changed Qingdao deposit calendar")
    return validate([r[-1] for r in rows[1:]])


def extract(cache, row, beijing):
    url, link = row["source_url"], row["attachment_url"]
    m = row["observation_month"]

    def read(loc):
        return (
            bj.read(cache, unquote(loc))
            if beijing
            else lp.read(cache, loc.removeprefix(lp.SITE))
        )

    data = read(link)
    if (
        lp.digest(read(url)) != row["snapshot_sha256"]
        or lp.digest(data) != row["attachment_sha256"]
    ):
        raise ValueError("unmatched bulletin or attachment")
    if beijing:
        rows = bj.table(data, link.endswith(".xlsx"))
        if any(row[k] != v for k, v in bj.extract(rows, m).items()):
            raise ValueError("changed Beijing statement")
        values = capital(rows, m)
        stamp = filename_day(row)
        day = max(str(stamp), row["published_at"][:10]) if stamp else None
    else:
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if len(pdf) != 1:
                raise ValueError("expected one page")
            text = pdf[0].get_text()
        if lp.pdf_columns(text, m) != row["columns"]:
            raise ValueError("changed Qingdao statement")
        values = coast(text, m)
        day = lp.latest(row["published_at"], url, link)
        if day != row["public_by_day"]:
            raise ValueError("changed Qingdao day")
    return {
        **{
            k: row[k]
            for k in (
                "source_url",
                "attachment_url",
                "published_at",
                "snapshot_sha256",
                "attachment_sha256",
            )
        },
        "public_by_day": day,
        "balances": values,
    }


def build(beijing, qingdao):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    a = json.loads(_verified(OUTPUT_ROOT / lp.BASE, lp.BASE_SHA))
    q = json.loads(_verified(OUTPUT_ROOT / COAST, COAST_SHA))
    for module, expected in ((bj, a["extractor_sha256"]), (lp, q["script_sha256"])):
        _verified(Path(module.__file__), expected)
    cities = {
        k: {r["observation_month"]: extract(cache, r, k == "北京") for r in series}
        for k, cache, series in (
            ("北京", beijing, a["sources"]),
            ("青岛", qingdao, q["cities"]["青岛"]),
        )
    }
    return {
        "kind": "city_resale_cashmix_source_v1",
        "inputs": {lp.BASE: lp.BASE_SHA, COAST: COAST_SHA},
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": lp.digest(Path(__file__).read_bytes()),
        "input_available_at": datetime.now(bj.BEIJING).isoformat(),
        "historical_vintage_verified": False,
        "versions": {k: version(k) for k in ("python-calamine", "PyMuPDF")},
        "unit": {"北京": "0.01亿元", "青岛": "万元"},
        "fields": LABELS,
        "cities": cities,
    }


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--beijing", type=Path, required=True)
    parser.add_argument("--qingdao", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.beijing, args.qingdao),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with path.open("xb") as file:
        file.write(raw)
    print(path, lp.digest(raw))


if __name__ == "__main__":
    main()
