"""Paired inventory protection on locked downside warnings."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import advance_gate, latest
from .run_city_funds_downside import summarize
from .run_city_inventory_cover_source import PROTOCOL, PROTOCOL_SHA
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-funds-downside-20261213-v1.json"
PARENT_SHA = "3bacbc70dc1dad9b70f4efffe83272e1eaa7ea8267af014889f25a759f86c22c"
SOURCE = OUTPUT_ROOT / "city-inventory-cover-source-20261213-v1.json"
SOURCE_SHA = "2a555549606088e3636dd8f23f440d64401c83d76dfa5f342be44e87964ea816"


def decide(f: dict, old: dict, row: dict | None) -> dict:
    x = f["B"]
    if x != old["X"] or any(f[k] != old[k] for k in "UQTDZ"):
        raise ValueError("unmatched downside baseline")
    funds = old["M"] != x
    weak = old["N"] != x
    if funds and weak or old["B"] != (old["M"] if funds else old["N"]):
        raise ValueError("unexpected combined signal")
    stock = row["unsold_yoy_tenths"] if row else None
    if funds and row is None:
        raise ValueError("missing funds release")
    declining = stock is not None and stock < 0
    tighter = (
        stock is not None
        and row is not None
        and row["residential_yoy_tenths"] - stock > 1
    )
    return forecast(
        f,
        (
            weak or (funds and not declining),
            weak or (funds and not tighter),
            weak or funds,
        ),
        funds=funds,
        report=row["observation_month"] if row else None,
        stock=stock,
    )


def focus(ws: list[dict]) -> dict:
    funds = [c for w in ws for c in w["cities"].values() if c["funds"]]
    return {
        **summarize(ws),
        "funds_n": len(funds),
        "missing": sum(c["stock"] is None for c in funds),
        "protected": {
            k: paired(
                [c for c in funds if c["forecast_pct"][k] != c["forecast_pct"]["N"]],
                k,
                "N",
            )
            for k in "BM"
        },
    }


def gates(doc: dict) -> dict:
    checks = doc["checks"]
    for stage, g in doc["joint"].items():
        info = g["focus"]
        panels = {
            name: paired(
                [c for w in p[stage]["windows"][-156:] for c in w["cities"].values()],
                "B",
                "X",
            )
            for name, p in doc["publication_proxy"].items()
        }
        info["panels"] = panels
        info["worst_panel_omitted"] = info["all"]["B"]["net"] - max(
            v["net"] for v in panels.values()
        )
        for key in ("worst_panel_omitted", "worst_city_omitted", "worst_two_omitted"):
            checks[stage + "_" + key] = info[key] > 0
        checks[stage + "_split"] = info["stress"]["split"]["net"] > 0
        for name in ("primary", "external", "joint"):
            stats = g if name == "joint" else doc["publication_proxy"][name][stage]
            for period in ("all", "recent"):
                strict = name == "joint" and period == "all" and stage == "initial"
                checks[f"{name}_{stage}_{period}_protection"] = advance_gate(
                    stats[period], "initial" if strict else "revision"
                )
    return {**doc, "passed": all(checks.values())}


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    for prior in (parent, source):
        for file, h in prior["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in prior["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    if source["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("wrong source protocol")
    calls = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for p in parent["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= source["input_available_at"][:10]:
            raise ValueError("review acquisition clock")
        r = latest(source["sources"], t, issued)
        out = {}
        for k, c in w["cities"].items():
            old = calls[t, issued, m, k]
            out[k] = decide(c["forecast_pct"], old, r)
            if out[k]["forecast_pct"]["N"] != old["B"]:
                raise ValueError("changed downside warning")
        return out

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_inventory_cover", rule, focus)
    for artifact, h, prior in (
        (PARENT, PARENT_SHA, parent),
        (SOURCE, SOURCE_SHA, source),
    ):
        doc["code_sha256"].update(prior["code_sha256"])
        doc["inputs"][artifact.name] = h
    doc["inventory_available_at"] = source["input_available_at"]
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
