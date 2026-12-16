"""Replay the four-week volume protocol and check separately published weeks."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_volume_chain import chains, corroborate, independent, project
from .city_weekly_turnover import calendar
from .run_city_regime import _verified
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA, focus

PROTOCOL = DOCS / "CITY_VOLUME_CHAIN_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0fba673614d2cb5d0fd4eb1ffdb5aca4112b3933d6c93120ef95377001466f4b"
TABLE = DOCS / "CITY_VOLUME_CHAIN_SOURCES_20261213.csv"
TABLE_SHA = "18e3aeac0226794a4e5b2817fe3d4a1135205a47c3393e37bb6dd26a5791f87a"
OTHER = DOCS / "CITY_VOLUME_CHAIN_CRIC_20261213.csv"
OTHER_SHA = "ebd1502be02aed46dad0fc989d08cc3488635a116149454e65886bfb22eac7c7"
PRIOR = OUTPUT_ROOT / "city-volume-absorption-20261213-v1.json"
PRIOR_SHA = "767920fbacefc49a51c86d64fd74ba99dbdace82c8fdbe4b7ab302badaefde02"
PAIRS = tuple("B-" + k for k in "UQTDZMNX") + (
    "Z-D",
    "M-D",
    "N-D",
    "X-D",
    "C-H",
    "C-D",
    "H-D",
)


def summary(rows: list[dict]) -> dict:
    stats = summarize(rows, PAIRS)
    due: dict[str, date] = {}
    first = []
    phases: list[list] = [[] for _ in range(6)]
    covered = common = 0
    for w in rows:
        day = date.fromisoformat(w["origin"])
        for city, c in w["cities"].items():
            covered += c["weeks"] is not None
            common += c["common"]
            phases[(day.month - 1) % 6].append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["D"] and day >= due.get(
                city, day
            ):
                first.append(c)
                due[city] = add_months(day, 6)
    return {
        **stats,
        "covered": covered,
        "common": common,
        "separated": paired(first, "B", "D"),
        "phases": [paired(cs, "B", "D") for cs in phases],
    }


def cross_check(rows: list[dict], reports: list[dict]) -> list[dict]:
    cases = []
    for w in rows:
        day = date.fromisoformat(w["origin"])
        if day.year != 2024:
            continue
        for city in ("北京", "深圳", "成都"):
            signs = w["cities"][city]["forecast_sign"]
            keys = [k for k in "BZ" if signs[k] > 0 and signs["D"] < 0]
            if keys:
                cases.append(
                    {
                        "origin": str(day),
                        "city": city,
                        "keys": keys,
                        **corroborate(reports, city, day),
                    }
                )
    return cases


def checks(proxy: dict, six: dict) -> dict:
    out = {}
    for name in PRIMARY:
        for stage, g in proxy[name].items():
            for period in ("all", "recent"):
                v = g[period]
                b, d = (v["scores"][k] for k in "BD")
                out[f"{name}_{stage}_{period}"] = (
                    b["hits"] >= d["hits"] + int(stage == "initial")
                    and b["mae_pp"] <= d["mae_pp"] + EPSILON_PP
                    and all(v["by_truth"][s]["B-D"]["net"] >= 0 for s in ("-1", "1"))
                )
    for stage, v in six.items():
        b, d = (v["scores"][k] for k in "BD")
        out[stage] = (
            b["hits"] > d["hits"]
            and b["mae_pp"] <= d["mae_pp"] + EPSILON_PP
            and all(v["by_truth"][s]["B-D"]["net"] >= 0 for s in ("-1", "1"))
            and all(v["pairs"]["B-" + k]["net"] >= 0 for k in "ZMNX")
        )
    g = six["initial"]
    out.update(
        omit_year=all(v["B-D"] > 0 for v in g["omit_year"].values()),
        blocks=all(v["B-D"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()),
        spaced=g["separated"]["net"] > 0,
        common=g["common"] > 0 and g["pairs"]["C-H"]["net"] >= 0,
    )
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    verified = calendar(_verified(SOURCE, SOURCE_SHA))
    history = chains(_verified(TABLE, TABLE_SHA), verified)
    reports = independent(_verified(OTHER, OTHER_SHA))
    meta, _, prices, _, _ = load_inputs()
    if old["source_sha256"] != SOURCE_SHA or old["retrieval"] != meta["retrieval"]:
        raise ValueError("changed history")
    proxy: dict = {}
    for name, stages in old["publication_proxy"].items():
        proxy[name] = {}
        for stage, b in stages.items():
            ws = b["windows"]
            calls = [project(prices[name], w, history) for w in ws]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            result: dict = {"windows": rows}
            for period, group in (("all", rows), ("recent", rows[-70:])):
                g = summary(group)
                if any(
                    g["scores"][k] != b[period]["scores"]["B" if k == "Z" else k]
                    for k in "UQTDZ"
                ):
                    raise ValueError("changed reference scores")
                result[period] = g
            proxy[name][stage] = result
    groups = {s: focus(proxy, s) for s in ("initial", "revision")}
    six = {s: summary(ws) for s, ws in groups.items()}
    gates = checks(proxy, six)
    code = old["code_sha256"].copy()
    for module in ("run_city_volume_chain", "city_volume_chain"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return {
        **meta,
        "kind": "resale_four_week_chain_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "first_retrieval": {
            **old["first_retrieval"],
            "chain": "2026-12-13",
            "cric": "2026-12-13",
        },
        "source_sha256": SOURCE_SHA,
        "table_sha256": TABLE_SHA,
        "other_sha256": OTHER_SHA,
        "history": history,
        "publication_proxy": proxy,
        "six": six,
        "corroboration": cross_check(groups["initial"], reports),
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
