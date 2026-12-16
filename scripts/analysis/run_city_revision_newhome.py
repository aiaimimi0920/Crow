"""Use commercial new-home prices as contemporaneous confirmation, never as labels."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_dual_study import DUAL, DUAL_SHA
from .city_early_cross_source import CSV as EARLY
from .city_revision_newhome_source import CSV, PROTOCOL, PROTOCOL_SHA, decode
from .run_city_regime import _verified
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable, report, summarize

PARENT = OUTPUT_ROOT / "city-revision-consensus-20261213-v1.json"
PARENT_SHA = "8ce7a36713b3a78949ed47adfc74fe96e53c2f25d71e2a5aa3245995b7c83c10"
CSV_SHA = "65c7933146a2f9948f14f8f21ff0dc63cd278f4654f26f45f4b9d566f9aa2c73"


def history() -> dict:
    cal = decode(_verified(CSV, CSV_SHA))
    dual = json.loads(_verified(DUAL, DUAL_SHA))
    if dual["basis"] != ["previous_month_1000", "previous_year_same_month_1000"]:
        raise ValueError("unexpected new-home basis")
    for row in dual["sources"]:
        m = row["observation_month"]
        if m in cal or m < "2013-01":
            raise ValueError("overlapping inputs")
        cal[m] = (row["public_by_day"], {k: x[0] for k, x in row["ticks"].items()})
    return cal


def recent(cal: dict, k: str, m: str, at: str) -> list[int | None]:
    path: list[int | None] = []
    for lag in (-2, -1, 0):
        key = str(add_months(date.fromisoformat(m + "-01"), lag))[:7]
        if key not in cal:
            path.append(None)
            continue
        day, values = cal[key]
        if day > at:
            raise ValueError("unpublished new-home price")
        path.append(values[k])
    return path


def decide(c: dict, series: list[int | None]) -> dict:
    p = c["forecast_pct"]
    n, m = p["N"], p["M"]
    last = series[-1] is not None and series[-1] <= 1000
    values = [x for x in series if x is not None]
    quarter = len(values) == 3 and prod(values) <= 10**9
    if n != m and not m < 0 < n:
        raise ValueError("ineligible alert")
    pct = {
        "I": p["I"],
        "N": n,
        "M": m,
        "B": m if last else n,
        "A": m if quarter else n,
        "W": m if last and quarter else n,
        "H": n / 2 if n != m and last else n,
    }
    return {
        **c,
        "newhome": series,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def window(cal: dict, w: dict) -> dict:
    return {
        **w,
        "cities": {
            k: decide(c, recent(cal, k, w["reference_month"], w["issued_on"]))
            for k, c in w["cities"].items()
        },
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(EARLY, parent["early_csv_sha256"])
    cal = history()
    proxy = {}
    for name, p in parent["publication_proxy"].items():
        ws = [window(cal, w) for w in p["windows"]]
        proxy[name] = {"windows": ws, **report(ws)}
    ws = [window(cal, w) for w in parent["extra"]["windows"]]
    extra: dict = {
        "windows": ws,
        "main": summarize(ws[:9]),
        "bridge": summarize(ws[9:]),
        "full": summarize(ws),
    }
    common = []
    for group in zip(*(p["windows"][-156:] for p in proxy.values()), strict=True):
        cities = {k: c for w in group for k, c in w["cities"].items()}
        if len(cities) != 52 or len({w["origin"] for w in group}) != 1:
            raise ValueError("unmatched groups")
        common.append({"origin": group[0]["origin"], "cities": cities})
    joint = report(common)
    checks = {
        name + "_" + period: acceptable(g[period], period == "all")
        for name, g in (
            ("primary", proxy["primary"]),
            ("external", proxy["external"]),
            ("joint", joint),
        )
        for period in ("all", "recent", "weak_years")
    }
    for s in ("main", "bridge", "full"):
        checks[s] = acceptable(extra[s], False)
    checks["drop_two"] = joint["all"]["drop_two"] > 0
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in joint["all"]["intervals"].values()
    )
    scores = joint["all"]["scores"]
    checks["beats_control"] = (
        scores["B"]["hits"] > scores["M"]["hits"]
        and scores["B"]["mae_pp"] <= scores["M"]["mae_pp"]
    )

    code = parent["code_sha256"].copy()
    for name in ("city_revision_newhome_source", "run_city_revision_newhome"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in parent.items() if k != "early"},
        "kind": "city_revision_newhome_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "newhome_csv_sha256": CSV_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA, DUAL.name: DUAL_SHA},
        "code_sha256": code,
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
        "stability": {k: stability(common, k) for k in "BMAW"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
