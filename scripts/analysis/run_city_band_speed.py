"""Use acceleration outside the target panel to arbitrate local disagreements."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_paired_bands import calendar
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE, replay
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-band-market-20261213-v1.json"
PARENT_SHA = "431f89755405ab691754c5da4928cc4c57eaec9a0162f8295b8bb2643ca5876c"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAND_SPEED_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9785cb0886b30bcb2124ad004b25f3b5423451e4f8059682e7376866c1a3382b"


def speed(ticks) -> int:
    a, b, c = ticks
    return direction(c * c - a * b)


def ballot(rows: list, k: str, resale: list) -> tuple | None:
    votes = []
    for market in ("old", "new"):
        series = [r[market].get(k) for r in rows]
        if not all(x and None not in x for x in series):
            return None
        votes.append(sorted(speed(col) for col in zip(*series, strict=True))[1])
    return *votes, speed(resale), speed(r["overall"][k] for r in rows)


def count(votes: dict, groups: dict, group: str, side: int) -> dict:
    outside = [votes[k] for k, g in groups.items() if g != group]
    valid = [v for v in outside if v is not None]
    return {
        "outside": len(outside),
        "complete": len(valid),
        "B": sum(x == y == side for x, y, _, _ in valid),
        "M": sum(x == side for x, _, _, _ in valid),
        "A": sum(y == side for _, y, _, _ in valid),
        "total": sum(x == y == side for _, _, x, y in valid),
    }


def decide(n: float, local: float, evidence: dict) -> dict:
    opposite = direction(n) * direction(local) < 0
    flags = {
        key: opposite and 2 * evidence[key] > evidence["outside"]
        for key in ("B", "M", "A", "total")
    }
    flags.update(W=flags["M"] and flags["A"], always=opposite)
    pct = {k: -n / 2 if v else n for k, v in flags.items()}
    pct.update(N=n, I=local, H=n / 2 if flags["B"] else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "flip": flags["B"],
        "roll": opposite,
    }


def project(price: dict, cal: dict, stage: str) -> dict:
    groups = price["groups"]
    panels = replay(price, cal, stage)
    panels.pop("joint")
    offset = int(stage == "revision")
    months = sorted(cal)
    source = joint(
        {k: p["windows"] for k, p in price["publication_proxy"].items()}, groups
    )
    for j, original in enumerate(source):
        i = j + offset
        rows = [cal[m] for m in months[i : i + 3]]
        votes = {
            k: ballot(rows, k, c["ticks"][offset : offset + 3])
            for k, c in original["cities"].items()
        }
        for name, ws in panels.items():
            w = ws[j - len(source)]
            at = w["issued_on"]
            if not (
                w["origin"] == original["origin"]
                and rows[0]["public"]
                < rows[1]["public"]
                < rows[2]["public"]
                <= at
                < cal[months[i + 3]]["public"]
            ):
                raise ValueError("unavailable price quarter")
            counts = {s: count(votes, groups, name, s) for s in (-1, 1)}
            for k, c in w["cities"].items():
                n, local = (c["forecast_pct"][q] for q in "NI")
                evidence = counts[1 if local > 0 else -1]
                w["cities"][k] = {
                    **decide(n, local, evidence),
                    "month": months[i + 2],
                    "votes": evidence,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
    panels["joint"] = joint(panels, groups)
    return panels


def study(parent: dict, price: dict, cal: dict, stage: str) -> dict:
    panels = project(price, cal, stage)
    reports = {k: summary(ws) for k, ws in panels.items()}
    checks = {}
    for k, report in reports.items():
        for period, row in report.items():
            row["opposite"] = row.pop("exit_count")
            if row["scores"]["N"] != parent[stage]["reports"][k][period]["scores"]["N"]:
                raise ValueError("changed reference scores")
            if k in ("primary", "external", "joint") and period != "press":
                checks[k + "_" + period] = acceptable(row, period in ("all", "census"))
    common = panels["joint"]
    actions = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["roll"]
    ]
    g = reports["joint"]
    net = g["all"]["pairs"]["B"]["net"]
    later = g["census"]["pairs"]["B"]["net"]
    checks["periods"] = net > later > 0
    stable = {k: stability(common, k) for k in "BMAW"}
    b = stable["B"]
    checks["events"] = min(b["drop_two"], b["drop_year_window"], b["first"]["net"]) > 0
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["all"]["intervals"].values()
    )
    base = g["all"]["pairs"]["B"]
    comparisons = {q: paired(actions, q, "N") for q in ("always", "total", *"BMAW")}
    checks["control"] = all(
        base["net"] > comparisons[q]["net"]
        and comparisons["B"]["mae_delta_pp"] <= comparisons[q]["mae_delta_pp"]
        for q in ("total", *"MAW")
    )
    changed = [c for c in actions if c["flip"]]
    return {
        "reports": reports,
        "actions": actions,
        "comparisons": comparisons,
        "months": len({c["month"] for c in changed}),
        "to_local": {
            str(s): paired(
                [c for c in changed if c["forecast_sign"]["I"] == s], "B", "N"
            )
            for s in (-1, 1)
        },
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
        {(c["month"], c["city"]) for c in r["actions"] if c["flip"]}
        for r in results.values()
    ]
    file = "scripts/analysis/run_city_band_speed.py"
    return {
        **parent,
        "kind": "city_band_speed_v1",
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
