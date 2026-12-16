"""Read the household deposit section of the same PBC releases as the credit study."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_credit_source import LABELS, PDF_SHA, PDF_URL, _amount
from .market_release_2026 import BEIJING
from .run_city_credit_source import MONTHS, read
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAVING_RELEASE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "7561fb7ab9fcd8a3c2ff19141ba00c0ce0a08e81c5feacb91b8f09880db749a5"
LEDGER = OUTPUT_ROOT / "pbc-household-20261212-v1.json"
LEDGER_SHA = "bb180be19e0ec3cbe4e77b8c49d87c3bff630e532e79de16aef3daa920c17a54"

SECTOR = r"(?:住户|居民户)存款"
ENTRY = re.compile(
    r"(当月|当季|[0-9]{1,2}月份?|20[0-9]{2}年|"
    + "|".join(LABELS)
    + r"),?人民币(?:各项)?存款"
    r"(?:累计|净)?(?:增加|减少|下降)[0-9.]+万?亿元(?:,同比[^。]{1,34})?[。,]"
    r"(?:其中,|分部门(?:情况)?看[,:]|受春节因素影响,企业存款向个人存款转移较多,企业存款减少2.37万亿元,)?"
    + SECTOR
    + r"(?:累计|净)?(增加|减少|下降)([0-9]+(?:\.[0-9]+)?)(万?亿元)[,。;]"
)
SPECIAL = "前4个月住户存款和非金融企业存款分别增加7.12万亿元和1.27万亿元"


def basis(tag: str, month: str) -> str:
    n = int(month[-2:])
    if tag in ("当月", f"{n}月份", f"{n}月"):
        return "monthly"
    if (
        LABELS.get(tag) == n
        or (n == 12 and tag == month[:4] + "年")
        or (month == "2010-03" and tag == "当季")
    ):
        return "ytd"
    raise ValueError(f"{month}: inconsistent deposit period")


def parse(text: str, month: str) -> dict:
    result = {}
    for hit in ENTRY.finditer(text):
        key = basis(hit[1], month)
        if key in result:
            raise ValueError(f"{month}: duplicate deposit amount")
        if hit[2] == "下降" and month != "2011-10":
            raise ValueError("unreviewed decline wording")
        result[key] = _amount("减少" if hit[2] == "下降" else hit[2], hit[3], hit[4])
        result[key]["text"] = "".join(hit.groups()[1:])
    if month == "2022-04":
        if text.count(SPECIAL) != 1 or set(result) != {"monthly"}:
            raise ValueError("changed April totals")
        result["ytd"] = _amount("增加", "7.12", "万亿元")
    if not result or len(result) != len(re.findall(SECTOR, text)):
        raise ValueError(f"{month}: unmatched deposit section")
    return result


def deposits(cache: Path, row: dict) -> dict:
    month = row["observation_month"]
    raw = read(cache, month + ".html", row["source_url"])
    if sha256(raw).hexdigest() != row["snapshot_sha256"]:
        raise ValueError("changed PBC release")
    if month == "2011-05":
        attachment = read(cache, "2011-05.pdf", PDF_URL)
        if (
            sha256(attachment).hexdigest() != PDF_SHA
            or row["attachment_sha256"] != PDF_SHA
        ):
            raise ValueError("changed deposit PDF")
        # Page 2, section III: 住户存款增加713亿元.
        return {"monthly": _amount("增加", "713", "亿元")}
    body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
    stamp = datetime.fromisoformat(row["published_at"]).strftime("%Y-%m-%d %H:%M:%S")
    if body.count(stamp) != 1:
        raise ValueError("changed PBC publication date")
    text = unicodedata.normalize("NFKC", "".join(body.partition(stamp)[2].split()))
    return parse(text, month)


def collect(cache: Path) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = {}
    for name, key in (
        ("city_credit_source", "extractor_sha256"),
        ("run_city_credit_source", "collector_sha256"),
        ("city_saving_source", None),
    ):
        path = f"scripts/analysis/{name}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
        if key and prior[key] != code[path]:
            raise ValueError("changed credit source")
    if tuple(r["observation_month"] for r in prior["sources"]) != MONTHS:
        raise ValueError("incomplete reports")
    sources = []
    for row in prior["sources"]:
        flows = deposits(cache, row)
        at = datetime.now(BEIJING)
        if at < datetime.fromisoformat(row["input_available_at"]):
            raise ValueError("clock predates snapshot")
        sources.append(
            {
                **row,
                "flows": flows,
                "credit_available_at": row["input_available_at"],
                "input_available_at": at.isoformat(),
            }
        )
    return {
        "kind": "pbc_household_rmb_deposits_v1",
        "historical_vintage_verified": False,
        "unit": "CNY_100_million",
        "inputs": {LEDGER.name: LEDGER_SHA},
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "sources": sources,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    opt = parser.parse_args()
    path = safe_output(opt.output)
    raw = (
        json.dumps(collect(opt.cache), ensure_ascii=False, indent=2, allow_nan=False)
        + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
