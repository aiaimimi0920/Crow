"""Credit corroboration for the inventory-based veto, not a second credit vote."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_credit import schedule, signal
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .run_city_credit import AS_OF, CREDIT, CREDIT_SHA
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_INVENTORY_CREDIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "bf48caf773a6d7c06e021f6b0a544acb123aecd850f1a6c45832b32daa69d4bd"
PARENT = OUTPUT_ROOT / "city-inventory-brake-20261213-v1.json"
PARENT_SHA = "885896c3cd3bdf2ddde5691851c89895afd1fb7b21577328ccbb1882368aabe7"
FLOW = OUTPUT_ROOT / "city-pressure-flow-20261213-v1.json"
FLOW_SHA = "0e3cd10cadeaed7ec89e8b489a223df10f7dfd63c5b32849324862bc306486fa"


def decide(f: dict, old: dict, flow: dict) -> dict:
    x = f["B"]
    prev = old["B"] != x
    dual = old["N"] != x
    if old["X"] != x or any(old[k] != f[k] for k in "UQTDZ"):
        raise ValueError("unmatched credit baseline")
    veto = dual and not prev
    if veto and (old["M"] != x or old["N"] != -x / 2 or x <= 0):
        raise ValueError("unexpected veto")
    evidence = {k: v for k, v in flow.items() if k != "coefficients"} if veto else None
    out = forecast(
        f,
        (prev or (veto and flow["sign"] != 1), prev, dual),
        credit=evidence,
        extra=prev and not dual,
    )
    if out["forecast_pct"]["M"] != old["B"] or out["forecast_pct"]["N"] != old["N"]:
        raise ValueError("changed controls")
    return out


def focus(ws: list[dict]) -> dict:
    months = {}
    for w in ws:
        relevant = [c for c in w["cities"].values() if c["credit"] is not None]
        if relevant:
            months[w["origin"]] = {
                "credit": relevant[0]["credit"],
                "q_down": sum(c["forecast_sign"]["Q"] < 0 for c in relevant),
                "against_inventory": paired(relevant, "B", "M"),
                "against_downside": paired(relevant, "B", "N"),
            }
    base = summarize(ws)
    year = base["by_year"]
    cells = [c for w in ws for c in w["cities"].values()]
    return {
        **base,
        "months": months,
        "vs_prior": {k: paired(cells, "B", k) for k in "MN"},
        "no_extra": paired([c for c in cells if not c["extra"]], "B", "X"),
        "non_2021": sum(
            v["B"]["net"] - v["M"]["net"] for y, v in year.items() if y != "2021"
        ),
        "non_2014": sum(
            v["B"]["net"] - v["N"]["net"] for y, v in year.items() if y != "2014"
        ),
    }


def comparable(stats: dict) -> bool:
    x, y = [stats["scores"][k] for k in "BM"]
    return (
        x["hits"] >= y["hits"]
        and x["directional_n"] >= y["directional_n"]
        and x["mae_pp"] <= y["mae_pp"] + EPSILON_PP
        and all(stats["by_truth"][s]["B-M"]["net"] >= 0 for s in ("-1", "1"))
    )


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    prior = json.loads(_verified(FLOW, FLOW_SHA))
    for doc in (parent, prior):
        for file, h in doc["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    if prior["inputs"][CREDIT.name] != CREDIT_SHA:
        raise ValueError("changed loan evidence")
    sources = json.loads(_verified(CREDIT, CREDIT_SHA))["sources"]
    public = schedule(sources, AS_OF, "publication_proxy")
    first = min(d for d, _ in schedule(sources, AS_OF, "retrieval").values())
    old_calls = frozen(parent)
    old_flows = {
        (w["origin"], w["issued_on"], w["reference_month"]): w["credit"]
        for g in prior["publication_proxy"]["primary"].values()
        for w in g["windows"]
    }

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        key = (w["origin"], w["issued_on"], w["reference_month"])
        at = date.fromisoformat(w["issued_on"])
        flow = signal(public, at - timedelta(days=1))
        if (
            at >= first
            or flow != old_flows[key]
            or w["issued_on"] >= parent["inventory_available_at"][:10]
        ):
            raise ValueError("changed visibility or household flow")
        return {
            k: decide(c["forecast_pct"], old_calls[(*key, k)], flow)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_inventory_credit", rule, focus)
    for artifact, h, ancestor in (
        (PARENT, PARENT_SHA, parent),
        (FLOW, FLOW_SHA, prior),
    ):
        doc["code_sha256"].update(ancestor["code_sha256"])
        doc["inputs"][artifact.name] = h
    doc["inputs"][CREDIT.name] = CREDIT_SHA
    doc["inventory_available_at"] = parent["inventory_available_at"]
    doc["credit_first_available_day"] = str(first)
    for stage, g in doc["joint"].items():
        info = g["focus"]
        doc["checks"][stage + "_year_removal"] = (
            info["non_2021"] > 0 and info["non_2014"] > 0
        )
        changed = [
            row
            for row in info["months"].values()
            if row["against_inventory"]["net"] != 0
        ]
        doc["checks"][stage + "_independent_reports"] = all(
            len({r["credit"][field] for r in changed}) > 1
            for field in ("month", "state")
        )
        for name in ("primary", "external", "joint"):
            stats = g if name == "joint" else doc["publication_proxy"][name][stage]
            for period in ("all", "recent"):
                doc["checks"][f"{name}_{stage}_{period}_inventory"] = comparable(
                    stats[period]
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
