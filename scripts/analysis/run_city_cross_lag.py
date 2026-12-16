"""Compare the incremental forecast error of both markets in each direction."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars as reference
from .city_calibration_panel import Calendar
from .city_cross_lag import MARKETS, TASKS, mark, project, schedule
from .city_paired_study import decision, month_counts, summarize
from .city_propagation_metrics import better
from .city_relative import GAP
from .city_rolling import EPSILON_PP
from .city_two_markets import calendars
from .run_city_exposure import BASE, DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_two_markets import SOURCE

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CROSS_LAG_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4a765d437c7bfcd0ca26f81823251838c317161dbb949518ec0824cc987347b7"
LEDGER = OUTPUT_ROOT / "city-two-markets-20261213-v2.json"
LEDGER_SHA = "8832c9fe962ca45bf5bdd60cc4c2a36dd82e0d0df3e60cc03ccdbffcaaeda109"
PAIRS = ("D-U", "D-F", "D-A", "D-Q", "D-H", "H-Q", "Q-A")


def losses(rows: list[dict]) -> dict:
    days = tuple(w["origin"] for w in rows)
    stats = {}
    for task in TASKS:
        errors = []
        for w in rows:
            group = [c["relative"][task] for c in w["cities"].values()]
            truth = np.array([v["truth"] for v in group])
            errors.append(
                [
                    np.mean((np.array([v[k] for v in group]) - truth) ** 2, axis=0)
                    for k in "HD"
                ]
            )
        h, d = np.array(errors).transpose(1, 0, 2)
        limits = {
            length: np.quantile(
                month_counts(days, length) @ (d - h) / len(days), [0.025, 0.975], axis=0
            )
            for length in (12, 24)
        }
        stats[task] = {
            name: {
                "H": float(h[:, i].mean()),
                "D": float(d[:, i].mean()),
                "delta": float((d - h)[:, i].mean()),
                "intervals": {k: x[:, i].tolist() for k, x in limits.items()},
            }
            for i, name in enumerate(MARKETS)
        }
    return stats


def evaluate(
    prices: Calendar,
    ref: Calendar,
    new: Calendar,
    previous: dict,
    prior: list,
    models: list,
) -> dict:
    windows = previous["windows"]
    calls = [
        project(prices, new, w, p, f)
        for w, p, f in zip(windows, prior, models[-len(windows) :], strict=True)
    ]
    rows = [mark(prices, ref, new, c, w) for c, w in zip(calls, windows, strict=True)]
    fitted = [w for w in rows if next(iter(w["cities"].values()))["relative"]]
    if len(fitted) < 70 or fitted != rows[-len(fitted) :]:
        raise ValueError("interrupted fitted calendar")
    out: dict = {"windows": rows}
    for key, group in (
        ("all", rows),
        ("recent", rows[-70:]),
        ("matched", rows[-156:]),
        ("fitted", fitted),
    ):
        if key == "matched" and key not in previous:
            continue
        stats = summarize(group, PAIRS)
        if key != "fitted" and any(
            stats["scores"][j] != previous[key]["scores"][j] for j in "UFAQ"
        ):
            raise ValueError("changed reference scores")
        if key in ("recent", "fitted"):
            stats["losses"] = losses(group)
        out[key] = stats
    return out


def checks(panel: dict) -> dict:
    gates = decision(panel, "D", ("H",))
    for stage in GAP:
        for period in ("all", "recent"):
            scores = panel[stage][period]["scores"]
            x, q = scores["D"], scores["Q"]
            gates[f"{stage}_{period}_Q"] = (
                better(x, q, False)
                and (stage != "initial" or x["hits"] > q["hits"])
                and x["mae_pp"] <= q["mae_pp"] + EPSILON_PP
                and x["directional_n"] == q["directional_n"]
            )
    initial = panel["initial"]
    for key in ("D-A", "D-Q"):
        gates[key + "_recent_truth"] = all(
            initial["recent"]["by_truth"][y][key]["net"] >= 0 for y in ("-1", "1")
        )
        gates[key + "_years"] = all(
            v[key] >= 0 for v in initial["all"]["omit_year"].values()
        )
        gates[key + "_blocks"] = all(
            v[key]["hit_delta_pp"][0] > 0 for v in initial["all"]["intervals"].values()
        )
    return gates


def incremental(panel: dict, task: str, market: str) -> bool:
    return all(
        panel[stage][period]["losses"][task][market]["delta"] < 0
        for stage in GAP
        for period in ("fitted", "recent")
    ) and all(
        v[1] < 0
        for v in panel["initial"]["fitted"]["losses"][task][market][
            "intervals"
        ].values()
    )


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_cross_lag", "run_city_cross_lag"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, SOURCE, BASE, *FILES.values())}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, _ = reference(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    new, actual = calendars(docs[SOURCE.name]["sources"], ref)
    first = str(min(day for day, _ in actual.values()))
    base = docs[BASE.name]["publication_proxy"]
    models = {s: schedule(ref, new, s, base["primary"][s]["windows"]) for s in GAP}
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage in GAP:
            prior = base[name][stage]["windows"]
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in prior):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(
                prices,
                ref,
                new,
                old["publication_proxy"][name][stage],
                prior,
                models[stage],
            )
    main = ("primary", "external")
    gates = {k: checks(v) for k, v in proxy.items()}
    gain = {
        task: {
            market: all(incremental(proxy[k], task, market) for k in main)
            for market in MARKETS
        }
        for task in TASKS
    }
    return {
        **old,
        "kind": "resale_new_home_cross_lag_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "models": models,
        "publication_proxy": proxy,
        "checks": gates,
        "incremental": gain,
        "passed": gain["half"]["resale"] and all(all(gates[k].values()) for k in main),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"], data["incremental"])


if __name__ == "__main__":
    main()
