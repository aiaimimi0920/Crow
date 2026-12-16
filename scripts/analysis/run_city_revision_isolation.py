"""Only undo a reversal if it is isolated outside the entire target panel."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_early_cross_source import CSV
from .run_city_regime import _verified
from .run_city_revision_exit import acceptable, report, summarize
from .run_city_revision_learning import DONORS

PARENT = OUTPUT_ROOT / "city-revision-learning-20261213-v1.json"
PARENT_SHA = "54e0a2d3abfa32bcd617d35340ed5cdf67d3d609bbc3cfc2100edf159ed02247"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_ISOLATION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0b47516214333b85fb1d9c334c696401d67c13065fc884ad2b22140b58cf6cf7"
Peers = list[tuple[int, int]]


def cohort(parent: dict) -> dict:
    panels = parent["publication_proxy"]
    result = {}
    for group in zip(
        *(panels[name]["windows"] for name in sorted(DONORS)), strict=True
    ):
        if any(
            len({w[k] for w in group}) != 1
            for k in ("origin", "issued_on", "reference_month")
        ):
            raise ValueError("unsynchronized donors")
        first = group[0]
        if (
            first["origin"] < "2013-05"
            or not first["origin"] < first["issued_on"] < first["label_ready"]
        ):
            raise ValueError("invalid donor date")
        key = (first["origin"], first["issued_on"], first["reference_month"])
        entries = {}
        for name, w in zip(sorted(DONORS), group, strict=True):
            for k, c in w["cities"].items():
                if parent["groups"][k] != name or k in entries:
                    raise ValueError("invalid donor")
                s = c["forecast_sign"]
                entries[k] = (name, (s["I"], s["N"]))
        if len(entries) != 36 or key in result:
            raise ValueError("incomplete or duplicate donor month")
        result[key] = list(entries.values())
    return result


def decide(c: dict, peers: Peers) -> dict:
    p = c["forecast_pct"]
    d = direction(p["N"])
    same = sum(a == -d and b == d for a, b in peers) if d else 0
    against = sum(b == -d for a, b in peers) if d else 0
    eligible = bool(peers) and c["flip"]
    alone = eligible and same == 0
    majority = eligible and 2 * against > len(peers)
    alert = p["B"] != p["N"]
    n = p["N"]
    flags = {
        "B": alert and alone and majority,
        "M": alone and majority,
        "A": alert and alone,
        "W": alert and majority,
    }
    pct = {"I": p["I"], "N": n, "H": n / 2 if flags["B"] else n}
    for j, f in flags.items():
        pct[j] = p["I"] if f else n
    return {
        "learned_alert": alert,
        "cohort": [len(peers), same, against],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def diagnostics(ws: list[dict]) -> dict:
    result = {}
    for side in (-1, 1):
        kept: Counter[str] = Counter()
        avoided: Counter[str] = Counter()
        annual: Counter[str] = Counter()
        for w in ws:
            for c in w["cities"].values():
                if c["forecast_sign"]["N"] != side or not c["learned_alert"]:
                    continue
                delta = -c["observed_sign"] * side
                if c["forecast_sign"]["B"] != side:
                    kept[str(delta)] += 1
                    annual[w["origin"][:4]] += delta
                else:
                    avoided[str(delta)] += 1
        result[str(side)] = {
            "gained": kept["1"],
            "lost": kept["-1"],
            "avoided": avoided["-1"],
            "missed": avoided["1"],
            "annual": dict(annual),
            "drop_two": sum(annual.values())
            - sum(sorted([0, 0, *annual.values()])[-2:]),
        }
    return result


def evaluate(parent: dict, rule: Callable[[dict, Peers], dict]) -> dict:
    groups = parent["groups"]
    data = cohort(parent)

    def window(w: dict) -> dict:
        donors = (
            data[(w["origin"], w["issued_on"], w["reference_month"])]
            if w["origin"] >= "2013-05"
            else []
        )
        cells = {}
        for k, c in w["cities"].items():
            peers = [pair for group, pair in donors if group != groups[k]]
            out = rule(c, peers)
            if any(out["forecast_pct"][j] != c["forecast_pct"][j] for j in "IN"):
                raise ValueError("control changed")
            cells[k] = {**c, **out}
        return {**w, "cities": cells}

    proxy = {}
    for name, p in parent["publication_proxy"].items():
        ws = [window(w) for w in p["windows"]]
        proxy[name] = {"windows": ws, "diagnostics": diagnostics(ws), **report(ws)}
    ws = [window(w) for w in parent["extra"]["windows"]]
    extra: dict = {
        "windows": ws,
        "diagnostics": diagnostics(ws),
        "main": summarize(ws[:9]),
        "bridge": summarize(ws[9:]),
        "full": summarize(ws),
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
    return {
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
        "groups": groups,
        "diagnostics": diagnostics(common),
    }


def replay(
    protocol: Path, digest: str, module: str, rule: Callable[[dict, Peers], dict]
) -> dict:
    _verified(protocol, digest)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["early_csv_sha256"])
    code = parent["code_sha256"].copy()
    for name in ("run_city_revision_isolation", module):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **parent,
        "kind": module + "_v1",
        "protocol_sha256": digest,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        **evaluate(parent, rule),
    }


def build() -> dict:
    return replay(PROTOCOL, PROTOCOL_SHA, "run_city_revision_isolation", decide)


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
