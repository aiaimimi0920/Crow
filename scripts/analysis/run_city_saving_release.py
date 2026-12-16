"""Audit local price repairs against household deposit and loan impulses."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_credit import schedule, signal
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .city_saving_source import LEDGER, LEDGER_SHA, PROTOCOL, PROTOCOL_SHA
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pace-partition-20261213-v1.json"
PARENT_SHA = "31ed063d9b92adde0c317d90e32c7ae7e111c7e857ee3a6c0ec35568a0037385"


SOURCE = OUTPUT_ROOT / "city-saving-source-20261213-v1.json"
SOURCE_SHA = "c25ba8ba7d421f8d3319002e521ea0d06907f4620f23de353839f7d0d9badc57"


def repair(ticks: list[int]) -> bool:
    if len(ticks) != 6:
        raise ValueError("need a complete half-year")
    return max(ticks[-4:-1]) <= 1000 and ticks[-1] > max(ticks[:-1])


def impulses(saving: dict, credit: dict, issued: str, reference: str) -> dict:
    cutoff = date.fromisoformat(issued) - timedelta(days=1)
    s, l = signal(saving, cutoff), signal(credit, cutoff)
    if s["month"] != l["month"] or s.get("visible_on") != l.get("visible_on"):
        raise ValueError("mismatched release clocks")
    return {
        "saving": s["sign"],
        "loan": l["sign"],
        "end": s["month"],
        "ahead": s["month"] is not None and s["month"] > reference,
        "states": [s["state"], l["state"]],
    }


def decide(f: dict, old: dict, ticks: list[int], flow: dict) -> dict:
    x = f["B"]
    prior = old["B"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["B"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) < 0 and x == f["Z"] == f["D"]

    local = eligible and bool(ticks) and repair(ticks)
    joint = local and flow["saving"] < 0 < flow["loan"]
    return forecast(
        f,
        (prior or joint, prior or local, prior),
        local=local,
        eligible=eligible,
        flow=flow,
    )


def focus(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        return {key: paired(group, key, "N") for key in "BM"}

    cells = [c for w in ws for c in w["cities"].values()]
    pool = [c for c in cells if c["local"]]
    known = [c for c in pool if c["flow"]["saving"] and c["flow"]["loan"]]
    combinations = {
        f"{s}/{l}": subset(
            [c for c in known if (c["flow"]["saving"], c["flow"]["loan"]) == (s, l)]
        )
        for s in (-1, 1)
        for l in (-1, 1)
    }
    return {
        **summarize(ws),
        "local": subset(pool),
        "known": subset(known),
        "missing": subset(
            [c for c in pool if not c["flow"]["saving"] or not c["flow"]["loan"]]
        ),
        "combinations": combinations,
        "saving_only": paired([c for c in known if c["flow"]["saving"] < 0], "M", "N"),
        "loan_only": paired([c for c in known if c["flow"]["loan"] > 0], "M", "N"),
        "ahead": subset([c for c in known if c["flow"]["ahead"]]),
        "non_beijing": subset(
            [c for w in ws for k, c in w["cities"].items() if k != "北京"]
        ),
        "by_report": {
            e: subset([c for c in known if c["flow"]["end"] == e])
            for e in sorted({c["flow"]["end"] for c in known})
        },
    }


def balances() -> tuple[dict, dict, dict]:
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    credit = json.loads(_verified(LEDGER, LEDGER_SHA))
    if source["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("changed deposit protocol")
    for path, h in source["code_sha256"].items():
        _verified(ROOT / path, h)
    day = date(2026, 12, 13)
    for a, b in zip(source["sources"], credit["sources"], strict=True):
        if any(
            a[k] != b[k]
            for k in (
                "observation_month",
                "snapshot_sha256",
                "published_at",
                "source_url",
            )
        ):
            raise ValueError("changed common release")
    return (
        source,
        schedule(source["sources"], day, "publication_proxy"),
        schedule(credit["sources"], day, "publication_proxy"),
    )


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)

    source, saving, credit = balances()
    acquired = min(row["input_available_at"] for row in source["sources"])

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"],
            parent["inventory_available_at"][:10],
            acquired[:10],
        ):
            raise ValueError("review acquisition clock")
        flow = impulses(saving, credit, issued, m)
        end = date.fromisoformat(m + "-01")
        months = (
            [add_months(end, j) for j in range(-5, 1)]
            if add_months(end, -5) >= min(cal)
            else []
        )
        if any(str(cal[d][0]) > issued for d in months):
            raise ValueError("unpublished price")
        return {
            k: decide(
                c["forecast_pct"],
                old[t, issued, m, k],
                [round(cal[d][1][k] * 10) for d in months],
                flow,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_saving_release", rule, focus)
    events(doc)
    for prior in (parent, source):
        doc["code_sha256"].update(prior["code_sha256"])
        doc["inputs"].update(prior["inputs"])
    doc["inputs"].update({PARENT.name: PARENT_SHA, SOURCE.name: SOURCE_SHA})
    doc["saving_first_available_at"] = acquired
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    for stage, g in doc["joint"].items():
        info = g["focus"]
        doc["checks"][stage + "_outside_beijing"] = info["non_beijing"]["B"]["net"] > 0
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        doc["checks"][stage + "_over_loan"] = (
            info["known"]["B"]["net"] > info["loan_only"]["net"]
        )
    return gates(doc)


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
