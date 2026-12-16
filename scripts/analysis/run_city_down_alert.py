"""Fixed-capacity review queues for simultaneous negative forecasts."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_size_stability import sample
from .run_city_down_scale import CSV, CSV_SHA, evaluate, joint
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-down-scale-20261213-v1.json"
PARENT_SHA = "d200ff11a9e86346a6a1deac94624d88662c1f6c9531659b9e469afd099c9b33"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DOWN_ALERT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5193304e776a60af775bc863fb6563ea186df15ef44b1cd763af3d00e3b36e70"
MODES = "BMSN"


def select(origin: str, values: dict, limit: int) -> tuple[list[str], dict]:
    if not 0 <= limit <= len(values):
        raise ValueError("invalid review capacity")
    if not limit:
        return [], {}
    order = sorted(values, key=lambda k: sha256((origin + ":" + k).encode()).digest())
    order.sort(key=values.__getitem__, reverse=True)
    threshold = values[order[limit - 1]]
    above = sum(v > threshold for v in values.values())
    tied = sum(v == threshold for v in values.values())
    weights = {
        k: (limit - above) / tied if v == threshold else float(v > threshold)
        for k, v in values.items()
    }
    return order[:limit], weights


def queue(w: dict, products: dict, one: bool) -> dict:
    candidates = {k: c for k, c in w["cities"].items() if c["unanimous"]}
    n = len(candidates)
    if any(c["tier"] < 0 for c in candidates.values()):
        raise ValueError("not a public tier")
    limit = int(n > 0) if one else (n + 9) // 10
    scores = {
        "S": {k: c["tier"] for k, c in candidates.items()},
        "N": {k: c["forecast_pct"]["N"] for k, c in candidates.items()},
        "M": {k: products[k] for k in candidates},
        "B": {k: (c["tier"], products[k]) for k, c in candidates.items()},
    }
    selected = {}
    expected = {}
    for mode, s in scores.items():
        selected[mode], expected[mode] = select(w["origin"], s, limit)
    return {"selected": selected, "weights": expected, "capacity": limit, "n": n}


def measure(ws: list[dict], queues: list[dict]) -> dict:
    history: dict = {k: {} for k in MODES}
    records = []
    for w, q in zip(ws, queues, strict=True):
        t = date.fromisoformat(w["origin"])
        up = {
            k
            for k, c in w["cities"].items()
            if c["unanimous"] and c["observed_sign"] == 1
        }
        big = {k for k in up if w["cities"][k]["observed_pct"] > 1}
        row = {
            "origin": w["origin"],
            "n": q["n"],
            "capacity": q["capacity"],
            "up": len(up),
            "big": len(big),
            "U": len(up) * q["capacity"] / q["n"] if q["n"] else 0,
        }
        for mode, selection in q["selected"].items():
            last = history[mode]
            first = {
                k for k in selection if k not in last or t >= add_months(last[k], 6)
            }
            last.update(dict.fromkeys(selection, t))
            row[mode] = {
                "cities": selection,
                "hits": len(up.intersection(selection)),
                "big_hits": len(big.intersection(selection)),
                "expected": sum(q["weights"][mode][k] for k in sorted(up)),
                "first": len(first),
                "first_hits": len(first & up),
            }
        records.append(row)
    return summarize(records)


def ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def summarize(rows: list[dict]) -> dict:
    totals = {k: sum(r[k] for r in rows) for k in ("n", "capacity", "up", "big", "U")}
    stats = {}
    for mode in MODES:
        s = {
            k: sum(r[mode][k] for r in rows)
            for k in ("hits", "big_hits", "first", "first_hits", "expected")
        }
        stats[mode] = {
            **s,
            "precision": ratio(s["hits"], totals["capacity"]),
            "false": totals["capacity"] - s["hits"],
            "recall": ratio(s["hits"], totals["up"]),
            "big_recall": ratio(s["big_hits"], totals["big"]),
            "first_precision": ratio(s["first_hits"], s["first"]),
        }
    days = [r["origin"] for r in rows]
    annual = {
        y: {
            mode: sum(r[mode]["hits"] for r in rows if r["origin"].startswith(y))
            for mode in MODES
        }
        for y in sorted({d[:4] for d in days})
    }
    intervals: dict = {}
    for length in (12, 24):
        ix = sample(days, length)
        intervals[length] = {}
        for key in "MSNU":
            diff = np.array(
                [
                    r["B"]["hits"] - (r["U"] if key == "U" else r[key]["hits"])
                    for r in rows
                ]
            )
            intervals[length][key] = np.quantile(
                diff[ix].sum(1), [0.025, 0.975]
            ).tolist()
    return {
        **totals,
        "scores": stats,
        "annual": annual,
        "intervals": intervals,
        "months": rows,
    }


def checks(r: dict) -> dict:
    out = {}
    for group in ("joint", "external"):
        a = r[group]["census"]
        s = a["scores"]
        out[group + "_blocks"] = all(
            block[k][0] > 0 for block in a["intervals"].values() for k in "MNU"
        )
        for mode in "MN":
            prefix = group + "_" + mode + "_"
            out[prefix + "ties"] = s["B"]["expected"] > s[mode]["expected"]
            out[prefix + "events"] = (s["B"]["first_precision"] or 0) > (
                s[mode]["first_precision"] or 0
            )
            out[prefix + "years"] = all(
                s["B"]["hits"] - v["B"] > s[mode]["hits"] - v[mode]
                for v in a["annual"].values()
            )
    for name, period in (("no_beijing", "census"), ("joint", "press")):
        scores = r[name][period]["scores"]
        out[name + "_" + period] = all(
            scores["B"]["hits"] - scores[k]["hits"] >= int(name == "no_beijing")
            for k in "MN"
        )
    return out


def pressure(w: dict, q: dict | None) -> dict:
    cells = {}
    for k, c in w["cities"].items():
        n = c["forecast_pct"]["N"]
        pct = {"I": c["forecast_pct"]["I"], "N": n}
        for key, mode in zip("BMAW", "BMSN", strict=True):
            pct[key] = -n / 2 if q and k in q["selected"][mode] else n
        pct["H"] = n / 2 if pct["B"] != n else n
        pct["prior"] = n
        pct["stack"] = pct["B"]
        cells[k] = {
            **c,
            "forecast_pct": pct,
            "forecast_sign": {j: direction(x) for j, x in pct.items()},
        }
    return {**w, "cities": cells}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["scale_csv_sha256"])
    if CSV_SHA != parent["scale_csv_sha256"]:
        raise ValueError("inconsistent snapshots")
    prices = json.loads(
        _verified(
            OUTPUT_ROOT / "city-revision-transfer-20261213-v1.json",
            parent["inputs"]["city-revision-transfer-20261213-v1.json"],
        )
    )
    products: dict = {}
    for p in prices["publication_proxy"].values():
        for w in p["windows"]:
            d = products.setdefault(w["origin"], {})
            for k, c in w["cities"].items():
                d[k] = prod(c["ticks"][1:])
    panels = {k: p["windows"] for k, p in parent["publication_proxy"].items()}
    common = joint(panels, parent["groups"])
    reduced = [
        {**w, "cities": {k: c for k, c in w["cities"].items() if k != "北京"}}
        for w in common
    ]
    reports: dict = {}
    global_queues = {}
    for strategy in ("tenth", "one"):
        report: dict = {}
        for name, ws in (
            ("joint", common),
            ("no_beijing", reduced),
            ("primary", panels["primary"]),
            ("external", panels["external"]),
        ):
            report[name] = {}
            for era in ("press", "census"):
                months = [w for w in ws if w["edition"] == era]
                qs = [
                    queue(w, products[w["origin"]], strategy == "one") for w in months
                ]
                report[name][era] = measure(months, qs)
                if name == "joint" and strategy == "tenth":
                    global_queues.update(
                        {w["origin"]: q for w, q in zip(months, qs, strict=True)}
                    )
        reports[strategy] = report
    guard = checks(reports["tenth"])
    stress = {
        k: [pressure(w, global_queues.get(w["origin"])) for w in ws]
        for k, ws in panels.items()
    }
    result = evaluate(
        stress,
        [pressure(w, None) for w in parent["extra"]["windows"]],
        joint(stress, parent["groups"]),
    )
    for section in (result["joint"], *result["publication_proxy"].values()):
        section.pop("stack")
    for panel in (*result["publication_proxy"].values(), result["extra"]):
        for w in panel["windows"]:
            for c in w["cities"].values():
                for field in ("forecast_sign", "forecast_pct"):
                    del c[field]["prior"], c[field]["stack"]
    file = "scripts/analysis/run_city_down_alert.py"
    return {
        **{
            k: parent[k]
            for k in (
                "verified_forecast_accuracy",
                "historical_vintage_verified",
                "groups",
                "draws",
                "seed",
                "early_csv_sha256",
                "newhome_csv_sha256",
                "scale_csv_sha256",
                "sensitivity_only",
            )
        },
        "kind": "city_down_alert_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "queues": reports,
        "alert_checks": guard,
        "alert_passed": all(guard.values()),
        **result,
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
