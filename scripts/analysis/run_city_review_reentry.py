"""Re-enter the review pool only on new evidence published since the last selection."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_review_rotation import PRICES, PRICES_SHA, compare
from .run_city_rise_episode import events, orderings, score

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVIEW_REENTRY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "86d116cc3967aa1faa4d46bf911bb7dcf41e4808807f8211b5d92f8e77255221"
PARENT = OUTPUT_ROOT / "city-review-rotation-20261213-v1.json"
PARENT_SHA = "89748091194bcdb69ebed899300da65b14a5233a07c2b6d3186c12d6ed95462b"


def observations(proxy: dict, prices: dict, stage: str) -> list[dict]:
    ticks: list[dict] = [{} for _ in range(147)]
    for name, p in proxy.items():
        cal = prices[name]
        for i, w in enumerate(p[stage]["windows"][-147:]):
            t = add_months(date(2014, 2, 12), i)
            m = add_months(t.replace(day=1), -2 if stage == "initial" else -1)
            issued = date.fromisoformat(w["issued_on"])
            if (
                str(t) != w["origin"]
                or str(m)[:7] != w["reference_month"]
                or cal[m][0] > issued
                or issued < t
                or (issued == t) != (stage == "initial")
            ):
                raise ValueError("unavailable monthly evidence")
            for k in w["cities"]:
                ticks[i][k] = round(cal[m][1][k] * 10)
    return ticks


def schedule(
    ws: list[dict], ticks: list[dict], orders: list[list[str]], policy: str
) -> tuple[list[list[str]], list[dict]]:
    last: dict[str, int] = {}
    picks = []
    records = []
    for i, (w, order) in enumerate(zip(ws, orders, strict=True)):
        recent = {}
        blocked = set()
        for k in order:
            j = last.get(k)
            if j is None or i - j > 5:
                continue
            ratio = prod(ticks[h][k] for h in range(j + 1, i + 1)) / 1000 ** (i - j)
            prev = ws[j]["cities"][k]["forecast_pct"]["X"]
            x = w["cities"][k]["forecast_pct"]["X"]
            better = direction(x - prev) > 0
            rise = ratio > 1
            release = {"both": rise and better, "rise": rise, "better": better}[policy]
            recent[k] = {
                "previous": ws[j]["origin"],
                "ratio": ratio,
                "previous_pct": prev,
                "release": release,
            }
            if not release:
                blocked.add(k)
        chosen = sorted(order, key=blocked.__contains__)[:5]
        for k in chosen:
            last[k] = i
        picks.append(chosen)
        records.append(recent)
    return picks, records


def assess(ws: list[dict], ticks: list[dict], prior: dict) -> tuple[dict, dict]:
    orders = [orderings(w)["short"] for w in ws]
    selected = {}
    ledger = {}
    for policy in ("both", "rise", "better"):
        picks, records = schedule(ws, ticks, orders, policy)
        selected[policy] = picks
        for i, (w, row) in enumerate(zip(ws, picks, strict=True)):
            if len(row) != len(prior["selected"]["short5"][i]) or len(set(row)) != len(
                row
            ):
                raise ValueError("unmatched capacity")
            if policy == "both":
                ledger[w["origin"]] = {
                    k: {
                        "selected": k in row,
                        "recent": records[i].get(k),
                        "short": w["cities"][k]["speeds"][0],
                        "baseline": w["cities"][k]["forecast_pct"]["X"],
                    }
                    for k in orders[i]
                }
    groups = events(ws)
    scores = {name: score(groups, v) for name, v in selected.items()}
    checks = {
        "hash": scores["both"]["all"]["any"] > prior["scores"]["hash5"]["all"]["any"]
    }
    comparisons = {}
    for base in ("short0", "shallow0", "short5"):
        result = compare(ws, groups, selected["both"], prior["selected"][base])
        comparisons[base] = result
        for period in ("all", "weak", "primary", "external", "other"):
            a, b = scores["both"][period], prior["scores"][base][period]
            strict = period in ("all", "weak")
            if base == "short5":
                if strict:
                    checks[base + "_" + period] = a["any"] >= b["any"] and a[
                        "first"
                    ] >= b["first"] + int(period == "weak")
            else:
                checks[base + "_" + period] = a["any"] >= b["any"] + int(strict) and (
                    not strict or a["first"] >= b["first"]
                )
        if base != "short5":
            checks[base + "_years"] = (
                min(v[0] for v in result["omit_year"].values()) > 0
            )
            checks[base + "_blocks"] = (
                min(v["any"][0] for v in result["intervals"].values()) > 0
            )
    changes = []
    for w, new, old in zip(
        ws, selected["both"], prior["selected"]["short5"], strict=True
    ):
        changes.append(
            {
                "origin": w["origin"],
                "in": sorted(set(new) - set(old)),
                "out": sorted(set(old) - set(new)),
            }
        )
    return ledger, {
        "selected": selected,
        "scores": scores,
        "paired": comparisons,
        "changes": changes,
        "checks": checks,
        "passed": all(checks.values()),
    }


def decide(f: dict, row: dict | None) -> dict:
    x = f["B"]
    if row and row["baseline"] != x:
        raise ValueError("changed reference decision")
    record = row["recent"] if row and row["selected"] else None
    if row is None or not record or not record["release"] or direction(x) >= 0:
        return forecast(f, (False, False, False), review=row)
    strong = direction(record["ratio"] * (100 + x) - 100) > 0
    return forecast(f, (strong, True, direction(row["short"]) > 0), review=row)


def focus(ws: list[dict]) -> dict:
    def subset(block: list[dict]) -> dict:
        cs = [c for w in block for c in w["cities"].values()]
        return {key: paired(cs, key, "X") for key in "BMN"}

    return {
        "weak": subset(ws[-52:-4]),
        "last": subset(ws[-5:]),
        "earlier": subset(ws[:-5]),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(PRICES, PRICES_SHA))["publication_proxy"]
    _, _, prices, *_ = load_inputs()
    data = {}
    alerts = {}
    for stage in ("initial", "revision"):
        ws = join(proxy, stage)[-147:]
        data[stage], alerts[stage] = assess(
            ws, observations(proxy, prices, stage), parent["results"][stage]
        )

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        stage = "initial" if w["origin"] == w["issued_on"] else "revision"
        rows = data[stage].get(w["origin"], {})
        return {
            k: decide(c["forecast_pct"], rows.get(k)) for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_review_reentry", rule, focus)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"].update({**parent["inputs"], PARENT.name: PARENT_SHA})
    return {
        **doc,
        "alerts": alerts,
        "alert_passed": all(g["passed"] for g in alerts.values()),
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
