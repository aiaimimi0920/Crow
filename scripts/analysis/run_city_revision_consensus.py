"""Aggregate prespecified out-of-panel votes; replay price-only rule before 2013."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_early_cross_source import CSV
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_revision_exit import acceptable, report, summarize
from .run_city_revision_learning import DONORS
from .run_city_revision_repartition import TRIALS, partitions

PARENT = OUTPUT_ROOT / "city-revision-repartition-20261213-v1.json"
PARENT_SHA = "0cf96322b68562d246458796ab219f0e21c1af75a07ad232e87da3c05d54349f"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_CONSENSUS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "f05d2d17b7d6f2cd71d00c81435962a6ebd2be39100424ca323e069bb392273e"


def votes(sets: list[frozenset[str]], rising: set[str], falling: set[str]) -> int:
    return sum(
        pool.isdisjoint(rising) and 2 * len(pool & falling) > len(pool) for pool in sets
    )


def predict(c: dict, b: int, m: int, n: int, early: bool) -> dict:
    if n <= 0 or not 0 <= b <= m <= n:
        raise ValueError("invalid or inconsistent tallies")
    p = c["forecast_pct"]
    i, new = p["I"], p["N"]
    if m and not i < 0 < new:
        raise ValueError("not a new upside call")
    change = 2 * b > n and not early
    pct = {
        "I": i,
        "N": new,
        "B": i if change else new,
        "M": i if 2 * m > n else new,
        "A": i if b == n and not early else new,
        "W": p["M"],
        "H": new / 2 if change else new,
    }
    return {
        **c,
        "tallies": [b, m, n],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def clocks(groups: dict, parent: dict) -> dict:
    data: dict = {}
    for p in (*parent["publication_proxy"].values(), parent["extra"]):
        for w in p["windows"]:
            t = w["origin"]
            at = w["issued_on"]
            if not t < at < w["label_ready"]:
                raise ValueError("invalid forecast day")
            entry = data.setdefault(
                t, {"at": at, "donors": set(), "rising": set(), "falling": set()}
            )
            if entry["at"] != at:
                raise ValueError("asynchronous vote")
            for k, c in w["cities"].items():
                if groups[k] not in DONORS:
                    continue
                if k in entry["donors"]:
                    raise ValueError("duplicate vote")
                entry["donors"].add(k)
                s = c["forecast_sign"]
                if s["I"] < 0 < s["N"]:
                    entry["rising"].add(k)
                if s["N"] < 0:
                    entry["falling"].add(k)
    for t, v in data.items():
        if len(v["donors"]) != (22 if t < "2013-05" else 36):
            raise ValueError("missing donor")
    return data


def windows(parent: dict) -> tuple[dict, list, list]:
    groups = parent["groups"]
    data = clocks(groups, parent)
    raw = parent["repartition"]
    donors = sorted(k for k, g in groups.items() if g in DONORS)
    splits = partitions(donors, TRIALS)

    def window(w: dict, cold: bool = False) -> dict:
        t = w["origin"]
        info = data[t]
        active = frozenset(info["donors"])
        cells = {}
        for k, c in w["cities"].items():
            if not (c["forecast_sign"]["I"] < 0 < c["forecast_sign"]["N"]) or (
                t < "2013-05" and not cold
            ):
                cells[k] = predict(c, 0, 0, 1, cold)
                continue
            group = groups[k]
            if group in DONORS:
                pools = [g[k] & active for g in splits]
                tally = raw["frequency"]
            else:
                pools = [active - {j} for j in active]
                tally = raw["omitted"][group]["frequency"]
            m = votes(pools, info["rising"], info["falling"])
            b = 0 if cold else tally.get(t + ":" + k, 0)
            cells[k] = predict(c, b, m, len(pools), cold)
        return {**w, "cities": cells}

    panels = {
        name: [window(w) for w in p["windows"]]
        for name, p in parent["publication_proxy"].items()
    }
    extra = [window(w, True) for w in parent["extra"]["windows"]]
    four = [
        window(w, True) for w in parent["publication_proxy"]["primary"]["windows"][:19]
    ]
    return panels, extra, four


def stability(ws: list[dict], mode: str) -> dict:
    selected = []
    last: dict[str, date] = {}
    net = []
    for w in ws:
        t = date.fromisoformat(w["origin"])
        for k, c in w["cities"].items():
            if c["forecast_sign"][mode] == c["forecast_sign"]["N"]:
                continue
            if k not in last or t >= add_months(last[k], 6):
                selected.append(c)
            last[k] = t
        net.append(paired(list(w["cities"].values()), mode, "N")["net"])
    annual = {
        y: sum(x for x, w in zip(net, ws, strict=True) if w["origin"].startswith(y))
        for y in sorted({w["origin"][:4] for w in ws})
    }
    best = max(range(len(net) - 11), key=lambda j: sum(net[j : j + 12]))
    return {
        "first": paired(selected, mode, "N"),
        "annual": annual,
        "drop_two": sum(net) - sum(sorted(annual.values())[-2:]),
        "best_start": ws[best]["origin"],
        "drop_year_window": sum(net) - sum(net[best : best + 12]),
    }


def cold(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    pair = paired(cells, "M", "N")
    sides = [
        paired([c for c in cells if c["observed_sign"] == d], "M", "N")["net"]
        for d in (-1, 1)
    ]
    active = [
        (w["origin"], k)
        for w in ws
        for k, c in w["cities"].items()
        if c["forecast_sign"]["N"] != c["forecast_sign"]["M"]
    ]
    return {
        "effect": pair,
        "sides": sides,
        "calls": active,
        "safe": pair["net"] >= 0 and pair["mae_delta_pp"] <= 0 and min(sides) >= 0,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["early_csv_sha256"])
    panels, ws, four = windows(parent)
    proxy = {k: {"windows": v, **report(v)} for k, v in panels.items()}
    extra: dict = {
        "windows": ws,
        "main": summarize(ws[:9]),
        "bridge": summarize(ws[9:]),
        "full": summarize(ws),
    }
    early = {
        "four": cold(four),
        "main": cold(ws[:9]),
        "bridge": cold(ws[9:]),
        "full": cold(ws),
    }

    common = []
    for group in zip(*(p["windows"][-156:] for p in proxy.values()), strict=True):
        cities = {k: c for w in group for k, c in w["cities"].items()}
        if len(cities) != 52 or len({w["origin"] for w in group}) != 1:
            raise ValueError("unmatched groups")
        common.append({"origin": group[0]["origin"], "cities": cities})
    joint = report(common)
    checks = {
        name + "_" + period: acceptable(g[period], period == "all")
        for name, g in (
            ("primary", proxy["primary"]),
            ("external", proxy["external"]),
            ("joint", joint),
        )
        for period in ("all", "recent", "weak_years")
    }
    for s in ("main", "bridge", "full"):
        checks[s] = acceptable(extra[s], False)
    checks["drop_two"] = joint["all"]["drop_two"] > 0
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in joint["all"]["intervals"].values()
    )
    scores = joint["all"]["scores"]
    checks["beats_control"] = (
        scores["B"]["hits"] > scores["M"]["hits"]
        and scores["B"]["mae_pp"] <= scores["M"]["mae_pp"]
    )

    checks["early_safe"] = early["four"]["safe"] and early["main"]["safe"]
    file = "scripts/analysis/run_city_revision_consensus.py"
    return {
        **{
            k: v
            for k, v in parent.items()
            if k not in ("diagnostics", "repartition", "fits")
        },
        "kind": "city_revision_consensus_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
        "early": early,
        "stability": {k: stability(common, k) for k in "BMAW"},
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
