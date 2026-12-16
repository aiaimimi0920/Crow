"""Check a previously observed resale-only control on unchanged floor-area cohorts."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import isclose
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth import update_panel
from .city_breadth_metrics import summarize
from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA
from .city_direction import direction, records
from .city_precision_source import PERIODS
from .city_rolling import EPSILON_PP, Bulletin, Clock
from .run_city_breadth import SIZES, SIZES_SHA
from .run_city_precision import AS_OF, BREADTH, BREADTH_SHA, EARLY, EARLY_SHA, STAGES
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PIVOT_PROTOCOL_20261212.md"
PROTOCOL_SHA = "e723399032ffccb547b3f9c8a16c133e98bbf1fc63d72767902a589581dc1c3a"
FILES = {
    "primary": (PREVIOUS, PREVIOUS_SHA),
    "recent": (SIZES, SIZES_SHA),
    "early": (EARLY, EARLY_SHA),
    "breadth": (BREADTH, BREADTH_SHA),
    "precision": (
        OUTPUT_ROOT / "city-precision-20261212-v1.json",
        "b228662a8f87d3dd66d643998787d081549dcd3a5c9e4658c6f26824efa07bf1",
    ),
    "confirm": (
        OUTPUT_ROOT / "city-confirm-20261212-v1.json",
        "91e233506cb7c1d5220ed908b490252af5fcb4601a0f604a42e5893c689807ac",
    ),
}


def pivot(a: float, last: float) -> float:
    return -a / 2 if direction(a) * direction(last - 100) < 0 else a


def compare(
    rows: list[Bulletin], timing: list[dict], stage: str, clock: Clock
) -> list[dict]:
    if stage not in STAGES or clock not in ("publication_proxy", "retrieval"):
        raise ValueError("unexpected stage or clock")
    index = {str(b.release.month)[:7]: b for b in rows}
    out = []
    for w in timing:
        if not w["revised_on"] or w["revision"] != w["month_end"]:
            raise ValueError("requires a matched in-month update")
        at = w["origin"] if stage == "initial" else w["revised_on"]
        month = date.fromisoformat(at).replace(day=1)
        stamp = (
            w["last_observation"]
            if stage == "initial"
            else str(add_months(month, -1))[:7]
        )
        row = index[stamp]
        visible = row.release.available if clock == "retrieval" else row.published
        if visible > date.fromisoformat(at):
            raise ValueError("future pivot input")
        cities = {}
        for city in TRAIN_CITIES:
            last = row.release.indices[city]
            a = w[stage][city]
            values = {"initial": a, "candidate": pivot(a, last)}
            c = w["cities"][city]
            cities[city] = {
                "forecast_pct": values,
                "forecast_sign": {k: direction(v) for k, v in values.items()},
                "last_index": last,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        out.append(
            {
                "origin": w["origin"],
                "issued_on": at,
                "target_month": w["target_month"],
                "last_observation": stamp,
                "cities": cities,
            }
        )
    return out


def reconcile(ws: list[dict], known: list[dict]) -> None:
    paired = [w for w in known if w["status"] == "paired"]
    for w, v in zip(ws, paired, strict=True):
        if (
            w["origin"][:7] != v["origin"][:7]
            or w["target_month"] != v["target_month"]
            or w["last_observation"] != v["last_observation"]
        ):
            raise ValueError("different forecast window")
        for city, c in w["cities"].items():
            other = v["cities"][city]
            for name, orig in (("initial", "initial"), ("candidate", "resale_only")):
                if (
                    not isclose(
                        c["forecast_pct"][name],
                        other["forecast_pct"][orig],
                        abs_tol=EPSILON_PP,
                        rel_tol=0,
                    )
                    or c["forecast_sign"][name] != other["forecast_sign"][orig]
                    or c["last_index"] != other["latest_resale_index"]
                    or not isclose(
                        c["observed_pct"],
                        other["observed_pct"],
                        abs_tol=EPSILON_PP,
                        rel_tol=0,
                    )
                ):
                    raise ValueError("changed resale control or target")


def _sizes(data: dict, band: str, clock: Clock) -> dict:
    known = (
        data["precision"][clock]["sizes"][band]["windows"]["timing"]
        + data["breadth"][clock]["size_windows"][band]
    )
    merged: dict[str, list[dict]] = {stage: [] for stage in STAGES}
    replay = []
    for lo, hi in (*PERIODS, ("2019-12", "2026-10")):
        sources = data["recent" if lo == "2019-12" else "early"]["sources"]
        subset = [
            {**s, "city_indices": s["bands"][band]}
            for s in sources
            if lo <= s["observation_month"] <= hi
        ]
        rows = records(subset, AS_OF)
        days = [r.release.month.replace(day=12) for r in rows[7:-6]]
        timing = update_panel(rows, days, AS_OF, clock)
        replay.extend(timing)
        for stage in STAGES:
            merged[stage].extend(compare(rows, timing, stage, clock))
    if replay != known:
        raise ValueError("area cohort changed")
    return {
        k: {
            "windows": v,
            **summarize(v, intervals=False),
            "earlier": summarize(
                [w for w in v if w["origin"][:7] < "2020-07"], intervals=False
            )["overall"],
            "recent": summarize(
                [w for w in v if w["origin"][:7] >= "2020-07"], intervals=False
            )["overall"],
        }
        for k, v in merged.items()
    }


def study(data: dict, clock: Clock) -> dict:
    sizes = {band: _sizes(data, band, clock) for band in BANDS}
    shared = {w["origin"] for w in sizes[BANDS[0]]["initial"]["windows"]}
    if any(
        {w["origin"] for w in b[k]["windows"]} != shared
        for b in sizes.values()
        for k in STAGES
    ):
        raise ValueError("unmatched area samples")
    rows = records(data["primary"]["sources"], AS_OF)
    days = [
        date.fromisoformat(w["origin"])
        for w in data["primary"][clock]["day_12"]["windows"]
    ]
    timing = update_panel(rows, days, AS_OF, clock)
    if timing != data["breadth"][clock]["windows"]:
        raise ValueError("aggregate cohort changed")
    total = {}
    for stage, tag in zip(STAGES, ("day_12", "month_end"), strict=True):
        ws = compare(rows, timing, stage, clock)
        reconcile(ws, data["confirm"][clock][tag]["windows"])
        total[stage] = {
            "windows": ws,
            **summarize(ws),
            "overlap": summarize(
                [w for w in ws if w["origin"] in shared], intervals=False
            )["overall"],
            "other": summarize(
                [w for w in ws if w["origin"] not in shared], intervals=False
            )["overall"],
        }
    return {"sizes": sizes, "aggregate": total}


def improves(group: dict, *, balanced: bool) -> bool:
    o = group["overall"]
    a, b = o["initial"], o["candidate"]
    return (
        o["net"] > 0
        and o["mae_delta_pp"] <= EPSILON_PP
        and b["directional_n"] >= a["directional_n"]
        and (
            not balanced
            or (
                a["balanced"] is not None
                and b["balanced"] is not None
                and b["balanced"] > a["balanced"]
            )
        )
    )


def decision(proxy: dict) -> dict:
    whole = proxy["aggregate"]
    stats = whole["initial"]
    checks = {
        "both_schedules": all(improves(whole[k], balanced=True) for k in STAGES),
        "three_cities": sum(c["net"] > 0 for c in stats["by_city"].values()) >= 3,
        "exclude_year": bool(stats["exclude_year"])
        and all(v["net"] >= 0 for v in stats["exclude_year"].values()),
    }
    for k in STAGES:
        checks[k + "_two_bands"] = (
            sum(improves(x[k], balanced=False) for x in proxy["sizes"].values()) >= 2
        )
    return {"checks": checks, "eligible_for_forward_comparison": all(checks.values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    data = {k: json.loads(_verified(p, digest)) for k, (p, digest) in FILES.items()}
    for key in ("precision", "confirm"):
        for name, digest in data[key]["code_sha256"].items():
            _verified(ROOT / name, digest)
    proxy = study(data, "publication_proxy")
    result = {
        "kind": "four_city_resale_pivot_crosscheck_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {p.name: v for p, v in FILES.values()},
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "retrieval": study(data, "retrieval"),
        "publication_proxy": proxy,
        "decision": decision(proxy),
    }
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(path, sha256(payload.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
