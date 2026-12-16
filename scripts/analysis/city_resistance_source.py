"""Extract only the remaining twenty non-reserved city columns, with source checks."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_barometer_source import TARGETS, no_trade_note
from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_direction import _local_day
from .city_timing_source import NEW, select
from .city_transfer import Panel
from .city_transfer_tables import (
    CITIES,
    EN_MONTHS,
    _market_cn,
    _parts,
    english,
    market,
    sizes,
)
from .city_triage import number
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import MONTHS, load

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_RESISTANCE_TRANSFER_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "cb791a026c72c55d1e5c90414a32369d0844419279cc5016a5f181ef36269701"
PARENT = OUTPUT_ROOT / "city-resistance-20261213-v1.json"
PARENT_SHA = "26d74fdb5686195098db3d283d91c757480c931edb8a6cf2dddf744ef1bb6797"
GROUPS = {
    "north": ("包头", "锦州", "吉林", "牡丹江"),
    "bohai": ("秦皇岛", "烟台", "济宁", "平顶山"),
    "southeast": ("安庆", "泉州", "赣州", "韶关"),
    "south": ("襄阳", "岳阳", "常德", "北海"),
    "southwest": ("泸州", "南充", "遵义", "大理"),
}
WIDE = tuple(city for group in GROUPS.values() for city in group)
NAMES = dict(
    zip(
        [
            "Baotou",
            "Jinzhou",
            "Jilin",
            "Mudanjiang",
            "Qinhuangdao",
            "Yantai",
            "Jining",
            "Pingdingshan",
            "Anqing",
            "Quanzhou",
            "Ganzhou",
            "Shaoguan",
            "Xiangfan",
            "Yueyang",
            "Changde",
            "Beihai",
            "Luzhou",
            "Nanchong",
            "Zunyi",
            "Dali",
        ],
        WIDE,
        strict=True,
    )
)
if len(set(WIDE)) != 20 or set(WIDE).intersection(
    (*CITIES, *BASKET, *TARGETS, *NEW, *HOLDOUT_CITIES)
):
    raise ValueError("unexpected overlap with old or reserved cities")


LIMITS = ROOT / "docs/analysis/six-month/CITY_RESISTANCE_TRANSFER_LIMITS_20261213.md"
LIMITS_SHA = "1cd2eff70290621c31cd2b5bb747506b518411ab37dcc6ba2a0e66fd4bed5a1f"
CORRUPT = "3db5004959eecbd9a2c98e57dd51b79d45ab5cf783deb6de5bffc90fb46f774b"
READABLE = "8d69b6e9220ebc6a263f5ccb5e579f1ec9ee431adf16b0e90a02e600682d8a00"


def verified() -> dict:
    _verified(LIMITS, LIMITS_SHA)
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(PARENT, PARENT_SHA))
    for name, digest in old["code_sha256"].items():
        _verified(ROOT / name, digest)
    if old["inputs"][SOURCE.name] != SOURCE_SHA:
        raise ValueError("changed reference panel")
    return old


def extract(ref: dict, pages: dict, detail: bool) -> dict:
    m = ref["observation_month"]
    en = m in EN_MONTHS
    names = NAMES if en else {k: k for k in WIDE}
    copies = []
    for h in ref["size_pages" if detail else "market_pages"]:
        page = pages[h]
        if detail:
            old = sizes(page, m)
            if any(
                old[b][k] != v for b, r in ref["bands"].items() for k, v in r.items()
            ):
                raise ValueError("changed reference sizes")
            parts = _parts(page, m)
        else:
            known = market(page, m)
            if any(known[k] != v for k, v in ref["city_indices"].items()):
                raise ValueError("changed reference prices")
            parts = [(english(page, m, sizes=False), 4) if en else _market_cn(page, m)]
        copies.append(select(parts, names, detail, no_trade_note(page.text)))
    if not copies or any(c != copies[0] for c in copies):
        raise ValueError("conflicting or missing copies")
    return copies[0]


def single_copy(r: dict, pages: dict) -> tuple[dict, dict]:
    if r["observation_month"] != "2017-02" or set(r["size_pages"]) != {
        CORRUPT,
        READABLE,
    }:
        raise ValueError("unexpected source exception")
    values = extract({**r, "size_pages": [READABLE]}, pages, True)
    bad = pages[CORRUPT]
    parts = _parts(bad, "2017-02")
    (tokens,) = [
        row[1::stride]
        for rows, stride in parts
        for row in rows
        if row and row[0] == "大理"
    ]
    if tokens != ["99.n7", "100.2", "99.8"] or [values[b]["大理"] for b in BANDS] != [
        99.7,
        100.2,
        99.8,
    ]:
        raise ValueError("changed damaged row")
    anchors = sizes(bad, "2017-02")
    others = select(
        parts, {k: k for k in WIDE if k != "大理"}, True, no_trade_note(bad.text)
    )
    for b in BANDS:
        if any(anchors[b][k] != v for k, v in r["bands"][b].items()) or any(
            values[b][k] != v for k, v in others[b].items()
        ):
            raise ValueError("disagreement outside damaged cell")
    return values, {
        "month": "2017-02",
        "city": "大理",
        "band": BANDS[0],
        "token": tokens[0],
        "index": values[BANDS[0]]["大理"],
        "pages": r["size_pages"],
    }


def panel(rows: list[dict], refs: list[dict]) -> tuple[Panel, list[dict], date]:
    if tuple(r["observation_month"] for r in rows) != MONTHS:
        raise ValueError("unexpected origin calendar")
    prices: Calendar = {}
    bands: dict[str, Calendar] = {k: {} for k in BANDS}
    first = date.max
    gaps = []
    for r, ref in zip(rows, refs, strict=True):
        m = date.fromisoformat(r["observation_month"] + "-01")
        public = date.fromisoformat(r["public_by_day"])
        seen = _local_day(r["input_available_at"])
        first = min(first, seen)
        if (
            any(r[k] != ref[k] for k in ("observation_month", "public_by_day"))
            or public.replace(day=1) != add_months(m, 1)
            or not public <= seen <= datetime.now(BEIJING).date()
            or r["city_indices"].keys() != set(WIDE)
            or any(number(v) <= 0 for v in r["city_indices"].values())
            or r["bands"].keys() != set(BANDS)
        ):
            raise ValueError("unexpected city panel or release")
        prices[m] = public, r["city_indices"]
        for b, values in r["bands"].items():
            if values.keys() != set(WIDE) or any(
                number(v) <= 0 for v in values.values() if v is not None
            ):
                raise ValueError("invalid size band")
            for k, v in values.items():
                if v is None:
                    gaps.append(
                        {
                            "month": str(m)[:7],
                            "city": k,
                            "band": b,
                            "pages": ref["size_pages"],
                        }
                    )
            bands[b][m] = public, {k: v for k, v in values.items() if v is not None}
    return (prices, bands), gaps, first


def collect(cache: Path, sensitivity: bool = False) -> dict:
    verified()
    refs = json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    index = json.loads(cache.read_bytes())
    expected = {h for r in refs for k in ("market_pages", "size_pages") for h in r[k]}
    if not isinstance(index, dict) or len(expected) != 172 or index.keys() != expected:
        raise ValueError("unexpected original page inventory")
    rows = []
    damaged = None
    for r in refs:
        pages = {
            h: load(cache.resolve().parent, index[h], h)
            for h in {**r["market_pages"], **r["size_pages"]}
        }
        try:
            values = extract(r, pages, False)
            if sensitivity and r["observation_month"] == "2017-02":
                bands, damaged = single_copy(r, pages)
            else:
                bands = extract(r, pages, True)
        except ValueError as exc:
            raise ValueError(f"{r['observation_month']}: {exc}") from exc
        rows.append(
            {
                "observation_month": r["observation_month"],
                "public_by_day": r["public_by_day"],
                "city_indices": values,
                "bands": bands,
                "input_available_at": datetime.now(BEIJING).isoformat(),
            }
        )
    _, gaps, _ = panel(rows, refs)
    return {
        "kind": "resale_resistance_source_v1",
        "limits_sha256": LIMITS_SHA,
        "damaged": damaged,
        "sensitivity_only": sensitivity or bool(gaps),
        "protocol_sha256": PROTOCOL_SHA,
        "parent_sha256": PARENT_SHA,
        "reference_sha256": SOURCE_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "groups": GROUPS,
        "gaps": gaps,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    data = collect(args.cache_index, args.sensitivity)
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), len(data["gaps"]))


if __name__ == "__main__":
    main()
