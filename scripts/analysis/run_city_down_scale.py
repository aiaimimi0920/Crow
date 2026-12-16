"""Audit missed rebounds without selecting on subsequent price movements."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from hashlib import sha256
from math import prod
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_direction_metrics import scores
from .city_down_diagnostics import credible, describe
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable, report, summarize

PARENT = OUTPUT_ROOT / "city-revision-transfer-20261213-v1.json"
PARENT_SHA = "e5544c9cd2e207a55f58c1a5a8d4d0af2242363ec83f270e89e38d605ccb71ac"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DOWN_SCALE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "90ec5ea42683d44d71985a4ead9a5004d86543da43fc67f4d09010b5ad632fb4"
CSV = ROOT / "docs/analysis/six-month/CITY_DOWN_SCALE_SOURCES_20261213.csv"
CSV_SHA = "f4690000e67168a6442482d72caacd0b0b81fd229168897973773b1fb39a4a81"


def editions(groups: dict) -> dict:
    rows = csv.DictReader(_verified(CSV, CSV_SHA).decode("utf-8").splitlines())
    result = {}
    for r in rows:
        key = r["source"]
        tiers = {}
        for tier, col in enumerate(("large", "mega"), 1):
            for token in r[col].split():
                city, _, number = token.partition(":")
                if city not in groups or city in tiers:
                    raise ValueError("unexpected scale city")
                if key == "census" and not (
                    500 <= int(number) and tier == 1 + int(int(number) >= 1000)
                ):
                    raise ValueError("wrong urban scale")
                tiers[city] = tier
        result[key] = (date.fromisoformat(r["public_day"]), tiers)
    return result


def edition(table: dict, at: str, delayed: bool = False) -> str:
    day = date.fromisoformat(at)
    if day > table["repeat" if delayed else "census"][0]:
        return "census"
    return "press" if day > table["press"][0] else "unknown"


def predict(c: dict, other: dict, tier: int, mid: float | None) -> dict:
    unanimous = all(a["forecast_sign"][q] == -1 for a in (c, other) for q in "IN")
    v = c["ticks"]
    x = c["newhome"][-1]
    if tier >= 0 and mid is None:
        raise ValueError("missing cross section")
    local = (
        unanimous
        and tier >= 0
        and x is not None
        and x > 1000
        and v[-1] > v[-2]
        and mid is not None
        and prod(v[1:]) > mid
    )
    change = local and tier > 0
    p = c["forecast_pct"]
    n = p["N"]
    if unanimous and p["B"] != n:
        raise ValueError("overlapping revisions")
    pct = {
        "I": p["I"],
        "N": n,
        "B": -n / 2 if change else n,
        "M": -n / 2 if local else n,
        "A": -n / 2 if local and tier == 2 else n,
        "W": -n / 2 if unanimous and tier > 0 else n,
        "H": n / 2 if change else n,
        "prior": p["B"],
        "stack": -n / 2 if change else p["B"],
    }
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "tier": tier,
        "unanimous": unanimous,
        "local": local,
        "flip": c["flip"],
        "roll": c["roll"],
    }


def replay(doc: dict, table: dict) -> tuple[dict, list[dict]]:
    groups = doc["groups"]
    data = doc["publication_proxy"]
    mirrors = doc["transfer"]["publication_proxy"]
    pairs = {
        name: list(zip(p["windows"], mirrors[name]["windows"], strict=True))
        for name, p in data.items()
    }
    pairs["extra"] = list(
        zip(doc["extra"]["windows"], doc["transfer"]["extra"]["windows"], strict=True)
    )
    cross: dict = {}
    for name, panel in pairs.items():
        for a, b in panel:
            t = a["origin"]
            at = a["issued_on"]
            if (
                not t < at < a["label_ready"]
                or any(
                    a[q] != b[q]
                    for q in ("origin", "issued_on", "reference_month", "label_ready")
                )
                or a["cities"].keys() != b["cities"].keys()
            ):
                raise ValueError("unaligned prices or calls")
            row = cross.setdefault(t, {"at": at, "products": {}})
            if row["at"] != at:
                raise ValueError("asynchronous cities")
            for k, c in a["cities"].items():
                peer = b["cities"][k]
                if k in row["products"] or any(
                    c[q] != peer[q]
                    for q in ("ticks", "newhome", "observed_pct", "observed_sign")
                ):
                    raise ValueError("inconsistent city inputs")
                row["products"][k] = prod(c["ticks"][1:])
    result: dict = {}
    for name, panel in pairs.items():
        ws = []
        for a, b in panel:
            row = cross[a["origin"]]
            version = edition(table, row["at"])
            products = row["products"]
            mid = None
            if version != "unknown":
                if products.keys() != groups.keys():
                    raise ValueError("incomplete scale universe")
                mid = median(products.values())
            cells = {}
            for k, c in a["cities"].items():
                tier = -1 if version == "unknown" else table[version][1].get(k, 0)
                call = predict(c, b["cities"][k], tier, mid)
                cells[k] = {
                    **call,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
            ws.append({**a, "edition": version, "median": mid, "cities": cells})
        result[name] = ws
    extra = result.pop("extra")
    return result, extra


def joint(panels: dict, groups: dict) -> list[dict]:
    ws = []
    for batch in zip(*(panel[-156:] for panel in panels.values()), strict=True):
        cities = {k: c for w in batch for k, c in w["cities"].items()}
        if (
            len(cities) != 52
            or cities.keys() != groups.keys()
            or len({w["origin"] for w in batch}) != 1
        ):
            raise ValueError("unmatched groups")
        ws.append({**batch[0], "cities": cities})
    return ws


def assess(ws: list[dict]) -> dict:
    out = report(ws)
    for version in ("press", "census"):
        part = [w for w in ws if w["edition"] == version]
        out[version] = summarize(part)
    cs = [c for w in ws for c in w["cities"].values()]
    out["stack"] = {
        "score": scores(cs, "stack"),
        "vs_prior": paired(cs, "stack", "prior"),
        "vs_original": paired(cs, "stack", "N"),
    }
    return out


def evaluate(panels: dict, extra: list[dict], common: list[dict]) -> dict:
    proxy = {k: {"windows": ws, **assess(ws)} for k, ws in panels.items()}
    group = assess(common)
    early: dict = {
        "windows": extra,
        "main": summarize(extra[:9]),
        "bridge": summarize(extra[9:]),
        "full": summarize(extra),
    }
    checks = {
        k + "_" + s: acceptable(g[s], s in ("all", "census"))
        for k, g in (
            ("primary", proxy["primary"]),
            ("external", proxy["external"]),
            ("joint", group),
        )
        for s in ("all", "recent", "weak_years", "press", "census")
    }
    for s in ("main", "bridge", "full"):
        checks[s] = acceptable(early[s], False)
    stable = {k: stability(common, k) for k in "BMAW"}
    checks["events"] = (
        min(
            stable["B"]["first"]["net"],
            stable["B"]["drop_two"],
            stable["B"]["drop_year_window"],
        )
        > 0
    )
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in group["all"]["intervals"].values()
    )
    all_scores = group["all"]["scores"]
    checks["control"] = (
        all_scores["B"]["hits"] > all_scores["M"]["hits"]
        and all_scores["B"]["mae_pp"] <= all_scores["M"]["mae_pp"]
    )
    return {
        "publication_proxy": proxy,
        "joint": group,
        "extra": early,
        "stability": stable,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    table = editions(parent["groups"])
    panels, extra = replay(parent, table)
    common = joint(panels, parent["groups"])
    diagnostics = {
        name: describe(ws) for name, ws in (("all", common), ("recent", common[-70:]))
    }
    for key in ("press", "census"):
        for name, ws in (
            ("", common),
            ("_external", panels["external"]),
            ("_primary", panels["primary"]),
        ):
            diagnostics[key + name] = describe(
                [w for w in ws if w["edition"] == key], True
            )
    files = [
        "scripts/analysis/run_city_down_scale.py",
        "scripts/analysis/city_down_diagnostics.py",
    ]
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
                "sensitivity_only",
            )
        },
        "kind": "city_down_scale_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "scale_csv_sha256": CSV_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            **{file: sha256((ROOT / file).read_bytes()).hexdigest() for file in files},
        },
        "delayed_changes": [
            w["origin"]
            for w in common
            if w["edition"] != edition(table, w["issued_on"], True)
        ],
        "diagnostics": diagnostics,
        "credible_rank": credible(diagnostics["press"], diagnostics["census"]),
        **evaluate(panels, extra, common),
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
