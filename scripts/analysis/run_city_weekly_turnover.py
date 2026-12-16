"""Paired replay of the locked six-city turnover confirmation study."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_weekly_turnover import CITIES, calendar, project
from .run_city_regime import _verified

DOCS = ROOT / "docs/analysis/six-month"
PROTOCOL = DOCS / "CITY_WEEKLY_TURNOVER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3e6af49e732784b69d52a420b494434e458e79a0c81bbfa0ee29c070cd66aed2"
SOURCE = DOCS / "CITY_WEEKLY_TURNOVER_SOURCES_20261213.csv"
SOURCE_SHA = "23230dbc9d87579e7dd43cd6e44b5bb51c18481de6d560202209c4284aff92f2"
PRIOR = OUTPUT_ROOT / "city-sustained-turn-20261213-v1.json"
PRIOR_SHA = "3d734ef90871cf744791a0ece752c0932e9a5b05a6890c24e7e07e5ca27e47d9"
PAIRS = tuple("B-" + k for k in "UQTDMNXWY") + tuple(k + "-D" for k in "MNXWY")


def summary(rows: list[dict]) -> dict:
    result = summarize(rows, PAIRS)

    def comparison(ws: list[dict]) -> dict:
        return paired([c for w in ws for c in w["cities"].values()], "B", "D")

    result["available"] = sum(
        c["volume"] is not None for w in rows for c in w["cities"].values()
    )
    result["omit_known"] = comparison([w for w in rows if w["origin"] != "2022-07-12"])
    result["phases"] = [
        comparison([w for w in rows if (int(w["origin"][5:7]) - 1) % 6 == i])
        for i in range(6)
    ]
    return result


def focus(proxy: dict, stage: str) -> list[dict]:
    rows = []
    for group in zip(
        *(p[stage]["windows"][-156:] for p in proxy.values()), strict=True
    ):
        w = group[0]
        if not "2022-01" <= w["origin"][:7] <= "2025-12":
            continue
        if any(
            any(
                r[k] != w[k]
                for k in ("origin", "issued_on", "reference_month", "report")
            )
            for r in group
        ):
            raise ValueError("unaligned city forecasts")
        cells = {
            city: c for r in group for city, c in r["cities"].items() if city in CITIES
        }
        if cells.keys() != set(CITIES):
            raise ValueError("incomplete city panel")
        rows.append({**w, "cities": cells})
    if len(rows) != 48:
        raise ValueError("incomplete calendar")
    return rows


def checks(proxy: dict, six: dict) -> dict:
    out = {}
    for name in PRIMARY:
        for stage, p in proxy[name].items():
            for period in ("all", "recent"):
                g = p[period]
                b, d = (g["scores"][k] for k in "BD")
                out[f"{name}_{stage}_{period}"] = (
                    b["hits"] >= d["hits"] + int(stage == "initial")
                    and b["directional_n"] == d["directional_n"]
                    and b["mae_pp"] <= d["mae_pp"] + EPSILON_PP
                    and b["balanced"] >= d["balanced"]
                    and all(g["by_truth"][s]["B-D"]["net"] >= 0 for s in ("-1", "1"))
                )
            if stage == "initial":
                out[name + "_controls"] = all(
                    p["all"]["pairs"]["B-" + k]["net"] >= 0 for k in "MNX"
                )
    g = six["initial"]
    out.update(
        omit_known=g["omit_known"]["net"] > 0,
        omit_year=all(v["B-D"] > 0 for v in g["omit_year"].values()),
        blocks=all(v["B-D"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()),
        controls=all(g["pairs"]["B-" + k]["net"] >= 0 for k in "MNX"),
    )
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    reports = calendar(_verified(SOURCE, SOURCE_SHA))
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    code = old["code_sha256"].copy()
    for path, h in code.items():
        _verified(ROOT / path, h)
    for path, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, h)
    for module in ("city_weekly_turnover", "run_city_weekly_turnover"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    meta, _, prices, _, _ = load_inputs()
    first = min(o["taken"] for o in reports.values())
    if meta["retrieval"] != old["retrieval"] or first <= "2026-04-30":
        raise ValueError("review actual clock")
    proxy: dict = {}
    for name, stages in old["publication_proxy"].items():
        proxy[name] = {}
        for stage, b in stages.items():
            windows = b["windows"]
            calls = [
                project(prices[name], reports, w, "publication_proxy") for w in windows
            ]
            rows = [
                score(prices[name], call, w)
                for call, w in zip(calls, windows, strict=True)
            ]
            result: dict = {"windows": rows}
            for key, ws in (("all", rows), ("recent", rows[-70:])):
                stats = summary(ws)
                if any(
                    stats["scores"][k] != b[key]["scores"]["B" if k == "D" else k]
                    for k in "UQTD"
                ):
                    raise ValueError("changed reference scores")
                result[key] = stats
            proxy[name][stage] = result
    groups = {stage: focus(proxy, stage) for stage in ("initial", "revision")}
    six = {stage: summary(group) for stage, group in groups.items()}
    local = {
        stage: summary([{**w, "cities": {"扬州": w["cities"]["扬州"]}} for w in group])
        for stage, group in groups.items()
    }
    gates = checks(proxy, six)
    return {
        **meta,
        "kind": "resale_weekly_turnover_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "code_sha256": code,
        "source_sha256": SOURCE_SHA,
        "first_retrieval": {**old["first_retrieval"], "turnover": first},
        "publication_proxy": proxy,
        "six": six,
        "yangzhou": local,
        "checks": gates,
        "passed": all(gates.values()),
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
