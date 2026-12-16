"""Test a counter-trend pulse outside the target panel on agreement rows only."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_paired_bands import calendar
from .city_reversal_metrics import paired
from .run_city_band_speed import project, speed
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-band-speed-20261213-v1.json"
PARENT_SHA = "a3e067e3d007a136d23ae2b501a0859c59e42792f9de12053694218a427c5051"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAND_PULSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "638473df18adcbacd02aecbc3502e37f6d5f4896a308b80c48673a6e0325987a"


def signal(ticks: tuple, side: int) -> tuple[bool, bool]:
    prior = (ticks[0] * ticks[1] - 10**6) * side < 0
    return prior and speed(ticks) == side, prior


def ballot(rows: list, k: str, resale: tuple, side: int) -> tuple | None:
    pulses = []
    against = []
    for market in ("old", "new"):
        series = [r[market].get(k) for r in rows]
        if not all(x and None not in x for x in series):
            return None
        flags = [signal(col, side) for col in zip(*series, strict=True)]
        pulses.append(sum(p for p, _ in flags) >= 2)
        against.append(sum(a for _, a in flags) >= 2)
    home = tuple(r["overall"][k] for r in rows)
    return *pulses, all(against), signal(home, side)[0] and signal(resale, side)[0]


def decide(n: float, local: float, votes: list, prior: dict) -> dict:
    valid = [v for v in votes if v is not None]
    if len(valid) != prior["complete"] or len(votes) != prior["outside"]:
        raise ValueError("donor pool changed")
    counts = {
        "B": sum(x and y for x, y, _, _ in valid),
        "M": prior["B"],
        "A": sum(a for _, _, a, _ in valid),
        "W": min(sum(v[i] for v in valid) for i in (0, 1)),
        "total": sum(t for _, _, _, t in valid),
    }
    if counts["B"] > min(counts[q] for q in "MAW"):
        raise ValueError("pulse without supporting votes")
    agreed = direction(n) * direction(local) > 0
    flags = {q: agreed and v * 2 > len(votes) for q, v in counts.items()}
    pct = {q: -n / 2 if active else n for q, active in flags.items()}
    pct.update(N=n, I=local, H=n / 2 if flags["B"] else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "votes": counts,
        "flip": flags["B"],
        "roll": agreed,
    }


def evaluate(price: dict, cal: dict, stage: str) -> dict:
    groups = price["groups"]
    panels = project(price, cal, stage)
    panels.pop("joint")
    step = int(stage == "revision")
    months = sorted(cal)
    source = joint(
        {k: p["windows"] for k, p in price["publication_proxy"].items()}, groups
    )
    for j, original in enumerate(source):
        i = j + step
        rows = [cal[m] for m in months[i : i + 3]]
        ballots = {
            side: {
                k: ballot(rows, k, tuple(c["ticks"][step : step + 3]), side)
                for k, c in original["cities"].items()
            }
            for side in (-1, 1)
        }
        for name, ws in panels.items():
            w = ws[j - len(source)]
            outside = {
                s: [v for k, v in b.items() if groups[k] != name]
                for s, b in ballots.items()
            }
            for k, c in w["cities"].items():
                n, local = (c["forecast_pct"][q] for q in "NI")
                side = 1 if local > 0 else -1
                call = decide(n, local, outside[side], c["votes"])
                if call["roll"] and c["roll"]:
                    raise ValueError("reused disagreement")
                w["cities"][k] = {
                    **call,
                    "month": c["month"],
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
    panels["joint"] = joint(panels, groups)
    return panels


def study(parent: dict, price: dict, cal: dict, stage: str) -> dict:
    panels = evaluate(price, cal, stage)
    reports = {k: summary(ws) for k, ws in panels.items()}
    checks = {}
    for name, report in reports.items():
        for period, row in report.items():
            row["agreed"] = row.pop("exit_count")
            if (
                row["scores"]["N"]
                != parent[stage]["reports"][name][period]["scores"]["N"]
            ):
                raise ValueError("changed reference scores")
            if name in ("primary", "external", "joint") and period != "press":
                checks[name + "_" + period] = acceptable(
                    row, period in ("all", "census")
                )
    common = panels["joint"]
    agreed = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["roll"]
    ]
    old = {(c["origin"], c["city"]) for c in parent[stage]["actions"]}
    if any((c["origin"], c["city"]) in old for c in agreed):
        raise ValueError("overlapping studies")
    actions = [c for c in agreed if c["flip"]]
    g = reports["joint"]
    net = g["all"]["pairs"]["B"]["net"]
    checks["periods"] = net > g["census"]["pairs"]["B"]["net"] > 0
    stable = stability(common, "B")
    outside = net - stable["annual"]["2023"]
    checks["events"] = (
        min(
            stable["drop_two"],
            stable["drop_year_window"],
            stable["first"]["net"],
            outside,
        )
        > 0
    )
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["all"]["intervals"].values()
    )
    comparisons = {q: paired(agreed, q, "N") for q in ("total", *"BMAW")}
    checks["control"] = all(
        net > comparisons[q]["net"]
        and comparisons["B"]["mae_delta_pp"] <= comparisons[q]["mae_delta_pp"]
        for q in ("total", *"MAW")
    )
    return {
        "reports": reports,
        "actions": actions,
        "comparisons": comparisons,
        "months": len({c["month"] for c in actions}),
        "without_2023": outside,
        "stability": stable,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(name: str) -> dict:
        return json.loads(_verified(OUTPUT_ROOT / name, parent["inputs"][name]))

    price = read(PRICE)
    cal = calendar(parent["inputs"], read(SOURCE.name))
    results = {s: study(parent, price, cal, s) for s in ("initial", "revision")}
    first, second = [
        {(c["month"], c["city"]) for c in r["actions"]} for r in results.values()
    ]
    file = "scripts/analysis/run_city_band_pulse.py"
    return {
        **parent,
        "kind": "city_band_pulse_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **results,
        "same_quote": len(first & second),
        "passed": all(x["passed"] for x in results.values())
        and all(acceptable(x, False) for x in parent["extra"].values()),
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
