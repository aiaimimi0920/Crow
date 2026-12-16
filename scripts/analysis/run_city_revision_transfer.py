"""Falsification study: rerun the same upside filter from pure local price calls."""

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
from .run_city_early_cross import cold, extend
from .run_city_regime import _verified
from .run_city_repeat_warning import path
from .run_city_revision_consensus import stability, windows
from .run_city_revision_exit import acceptable, predict, report, summarize
from .run_city_revision_isolation import evaluate as isolate
from .run_city_revision_learning import evaluate as learn
from .run_city_revision_newhome import history as newhomes
from .run_city_revision_newhome import recent
from .run_city_revision_repartition import decide, stress

PARENT = OUTPUT_ROOT / "city-revision-newhome-20261213-v1.json"
PARENT_SHA = "f331639cc997d2c5ea0af1c6cf3427869f950cfbc8a57fe2453f0425a5f8fb06"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_TRANSFER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "c853033a72e87dfb6f0a870cdd7dc1608871f7b409381166b4043ba8f40edb25"


def local(w: dict, ref: Calendar) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    peers = [path(ref, k, m, at, 3) for k in PEERS]
    last = [p[-1] for p in peers]
    cells = {}
    for k, c in w["cities"].items():
        v = c["ticks"]
        i, n = cold(v[:3]), cold(v[1:])
        if w["origin"] < "2013-05" and any(
            abs(c["forecast_pct"][q] - z) > 1e-10 for q, z in (("I", i), ("N", n))
        ):
            raise ValueError("unmatched earlier local forecast")
        s = direction(i)
        votes = [
            sum((x - 1000) * s > 0 for x in last),
            sum((prod(p) - 10**9) * s > 0 for p in peers),
        ]
        cells[k] = {
            **predict(i, n, v, last),
            "votes": votes,
            "observed_pct": c["observed_pct"],
            "observed_sign": c["observed_sign"],
        }
    return {**w, "cities": cells}


def combine(c: dict, series: list[int | None]) -> dict:
    p = c["forecast_pct"]
    n = p["N"]
    b, m, count = c["tallies"]
    if (m * 2 > count) != (n != p["M"]) or b > m:
        raise ValueError("inconsistent alert")
    prev, latest = series[-2:]
    worse = prev is not None and latest is not None and latest < min(1000, prev)
    fitted = 2 * b > count
    act = (worse or fitted) and n != p["M"]
    pct = {
        "I": p["I"],
        "N": n,
        "M": p["M"],
        "A": p["M"] if fitted else n,
        "B": p["M"] if act else n,
        "W": p["M"] if worse else n,
        "H": n / 2 if act else n,
    }
    return {
        **c,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "newhome": series,
    }


def window(cal: dict, w: dict) -> dict:
    return {
        **w,
        "cities": {
            k: combine(c, recent(cal, k, w["reference_month"], w["issued_on"]))
            for k, c in w["cities"].items()
        },
    }


def evaluate(parent: dict, cal: dict) -> dict:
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

    return {
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
        "stability": {k: stability(common, k) for k in "BMAW"},
    }


def transfer(parent: dict, ref: Calendar, cal: dict) -> dict:
    panels = {
        name: {"windows": [local(w, ref) for w in p["windows"]]}
        for name, p in {**parent["publication_proxy"], "extra": parent["extra"]}.items()
    }
    rebuilt = learn({"extra": panels.pop("extra"), "publication_proxy": panels}, ref)
    isolated = isolate(rebuilt, decide)
    experiment = stress(isolated)
    calls, early, _ = windows({**isolated, "repartition": experiment})
    output = evaluate(
        {
            "publication_proxy": {name: {"windows": ws} for name, ws in calls.items()},
            "extra": {"windows": early},
        },
        cal,
    )
    return {
        **output,
        "fits": rebuilt["fits"],
        "groups": rebuilt["groups"],
        "repartition": experiment,
    }


def changes(doc: dict) -> dict:
    return {
        (w["origin"], k): -c["observed_sign"]
        for p in doc["publication_proxy"].values()
        for w in p["windows"][-156:]
        for k, c in w["cities"].items()
        if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(CSV, parent["early_csv_sha256"])), ref, panels)
    cal = newhomes()
    original = evaluate(parent, cal)
    other = transfer(parent, history, cal)
    a, b = changes(original), changes(other)
    shared = a.keys() & b.keys()
    if any(a[k] != b[k] for k in shared):
        raise ValueError("inconsistent outcomes")
    overlap = {
        "shared": sum(a[k] for k in shared),
        "count": len(shared),
        "original_only": sum(a[k] for k in a.keys() - shared),
        "local_only": sum(b[k] for k in b.keys() - shared),
    }
    file = "scripts/analysis/run_city_revision_transfer.py"
    return {
        **parent,
        **original,
        "kind": "city_revision_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "transfer": other,
        "overlap": overlap,
        "original_passed": original["passed"],
        "passed": original["passed"] and other["passed"],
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
