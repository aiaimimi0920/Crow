"""Separate local new-home weakness from simultaneous national declines."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_paired_bands import PANEL, calendar
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE, replay
from .run_city_paired_drag import falling
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-paired-drag-20261213-v1.json"
PARENT_SHA = "57ccbfa0891f7819ac8310ad424c69058249a406465c90c8f2530d2e9d890821"
STOCK = OUTPUT_ROOT / "city-equity-clock-20261213-v1.json"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAND_MARKET_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3bee53455d1ac287e04ecdc1d7719ed89585130681ceb558fd3984defbdd0fa6"
MODES = (*"BMAW", "prior", "omit", "three")


def poll(rows: list) -> dict:
    if len(rows) != 3:
        raise ValueError("incomplete quarter")
    counts = {}
    total = set()
    valid = set()
    for k in PANEL:
        if falling([row["overall"][k] for row in rows]):
            total.add(k)
        values = [row["new"].get(k) for row in rows]
        if not all(v and None not in v for v in values):
            continue
        counts[k] = sum(falling(list(col)) for col in zip(*values, strict=True))
        if all(None not in row["old"][k] for row in rows):
            valid.add(k)
    return {
        "by_city": counts,
        "weak": {k for k, x in counts.items() if x >= 2},
        "total": total,
        "valid": valid,
    }


def decide(k: str, n: float, local: float, others: int, now: dict, past: list) -> dict:
    eligible = n > 0 and local > 0 and others >= 26 and k in now["valid"]
    count = len(now["weak"] - {k})
    a = eligible and k in now["weak"]
    m = eligible and count >= 26
    b = m and a
    flags = {
        "B": b,
        "M": m,
        "A": a,
        "W": eligible and k in now["total"] and len(now["total"] - {k}) >= 26,
        "prior": b and any(len(p["weak"] - {k}) >= 26 for p in past),
        "omit": b and count >= 27,
        "three": b and now["by_city"][k] == 3,
    }
    pct = {q: -n / 2 if v else n for q, v in flags.items()}
    pct.update(N=n, I=local, H=n / 2 if b else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": b,
        "roll": m,
        "eligible": eligible,
        "peers": count,
        "local_count": now["by_city"].get(k),
    }


def project(price: dict, cal: dict, stage: str) -> dict:
    panels = replay(price, cal, stage)
    panels.pop("joint")
    months = sorted(cal)
    polls = [
        poll([cal[m] for m in months[i - 2 : i + 1]]) for i in range(2, len(months))
    ]
    for ws in panels.values():
        for i, w in enumerate(ws[-156:], int(stage == "revision")):
            if (
                not cal[months[i + 2]]["public"]
                <= w["issued_on"]
                < cal[months[i + 3]]["public"]
            ):
                raise ValueError("unexpected quote month")
            for k, c in w["cities"].items():
                p = c["forecast_pct"]
                v = decide(
                    k, p["N"], p["I"], c["others"], polls[i], polls[max(0, i - 2) : i]
                )
                w["cities"][k] = {
                    **v,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
    panels["joint"] = joint(panels, price["groups"])
    return panels


def details(ws: list) -> dict:
    valid = [c for w in ws for c in w["cities"].values() if c["eligible"]]
    return {
        "valid": len(valid),
        "missed": sum(c["observed_sign"] < 0 for c in valid),
        "pairs": {q: paired(valid, q, "N") for q in MODES},
        "blocked": paired([c for c in valid if c["roll"] and not c["flip"]], "M", "N"),
    }


def study(parent: dict, price: dict, cal: dict, stock: dict, stage: str) -> dict:
    panels = project(price, cal, stage)
    common = panels["joint"]
    reports = {k: summary(ws) for k, ws in panels.items()}
    checks = {}
    for k, report in reports.items():
        for period, row in report.items():
            row["market_changes"] = row.pop("exit_count")
            if row["scores"]["N"] != parent[stage]["reports"][k][period]["scores"]["N"]:
                raise ValueError("changed reference scores")
            if k in ("primary", "external", "joint") and period != "press":
                checks[k + "_" + period] = acceptable(row, period in ("all", "census"))
        for period, rows in (
            ("all", panels[k]),
            ("prior", panels[k][:-55]),
            ("census", panels[k][-55:]),
        ):
            info = details(rows)
            prev = parent[stage]["reports"][k][period]["diagnostics"]
            if info["pairs"]["A"] != prev["contrasts"]["new"]:
                raise ValueError("different local comparator")
            report.setdefault(period, {})["diagnostics"] = info
    g = reports["joint"]
    checks["periods"] = all(
        g[s]["diagnostics"]["pairs"]["B"]["net"] > 0 for s in ("prior", "census")
    )
    stable = {k: stability(common, k) for k in "BMAW"}
    b = stable["B"]
    checks["events"] = min(b["drop_two"], b["drop_year_window"], b["first"]["net"]) > 0
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["all"]["intervals"].values()
    )
    scores = g["all"]["scores"]
    checks["control"] = all(
        scores["B"]["hits"] > scores[q]["hits"]
        and scores["B"]["mae_pp"] <= scores[q]["mae_pp"]
        for q in "MAW"
    )
    changes = {(x["origin"], x["city"]) for x in stock[stage]["actions"] if x["flip"]}
    actions = [
        {
            "origin": w["origin"],
            "city": k,
            "stock_change": (w["origin"], k) in changes,
            **c,
        }
        for w in common
        for k, c in w["cities"].items()
        if c["eligible"]
    ]
    return {
        "reports": reports,
        "actions": actions,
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
    stock = read(STOCK.name)
    cal = calendar(parent["inputs"], read(SOURCE.name))
    results = {s: study(parent, price, cal, stock, s) for s in ("initial", "revision")}
    file = "scripts/analysis/run_city_band_market.py"
    return {
        **parent,
        "kind": "city_band_market_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **results,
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
