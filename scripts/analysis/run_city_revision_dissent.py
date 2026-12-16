"""Check whether persistent market dissent identifies bad first revisions."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_early_cross_source import CSV, PEERS, decode
from .city_five_panels import load_inputs
from .run_city_early_cross import extend
from .run_city_regime import _verified
from .run_city_repeat_warning import path
from .run_city_revision_exit import acceptable, report, summarize

PARENT = OUTPUT_ROOT / "city-revision-exit-20261213-v1.json"
PARENT_SHA = "967c216d73a9c5a8d1d27a172ace969dd65cf37de354c6908b3d5a0b6f2fd96b"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_DISSENT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4fd7968bcea72c222717fe3a018be302beaa69656f0578e31381c99862b4e02a"


def predict(i: float, n: float, last: int, peers: list[list[int]]) -> dict:
    if len(peers) != 13 or any(len(v) != 3 for v in peers):
        raise ValueError("incomplete peer paths")
    s = direction(i)
    flip = s * direction(n) < 0
    month = sum(s * (p[-1] - 1000) > 0 for p in peers)
    quarter = sum(s * (prod(p) - 10**9) > 0 for p in peers)
    both = flip and min(month, quarter) >= 7
    pct = {
        "I": i,
        "N": n,
        "B": i if both else n,
        "M": i if flip and month >= 7 else n,
        "A": i if flip and quarter >= 7 else n,
        "W": i if both and s * (last - 1000) >= 0 else n,
        "H": n / 2 if both else n,
    }
    return {
        "votes": [month, quarter],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def window(cal: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    if at != cal[m][0] or not w["origin"] < w["issued_on"] < w["label_ready"]:
        raise ValueError("invalid revision day")
    peers = [path(cal, k, m, at, 3) for k in PEERS]
    result = {}
    for k, c in w["cities"].items():
        p = c["forecast_pct"]
        x = predict(p["I"], p["N"], c["ticks"][-1], peers)
        if c["flip"] and x["votes"][0] + c["support"] > 13:
            raise ValueError("contradictory breadth")
        result[k] = {**c, **x}
    return {**w, "cities": result}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(CSV, parent["early_csv_sha256"])), ref, panels)
    proxy = {}
    for name, p in parent["publication_proxy"].items():
        ws = [window(history, w) for w in p["windows"]]
        proxy[name] = {"windows": ws, **report(ws)}
    ws = [window(history, w) for w in parent["extra"]["windows"]]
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
    file = "scripts/analysis/run_city_revision_dissent.py"
    return {
        **parent,
        "kind": "city_revision_dissent_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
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
