"""Does same-direction resale activity confirm a reversal or just echo it?"""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_registered_volume import CITIES
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, START, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-registered-gz-20261213-v1.json"
PARENT_SHA = "2eca0906fc86ce9048928895332051d1b727b4af20b9e74494d01b166e280c22"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REGISTERED_ECHO_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4c9e977b78174ab2956e0873a6505e36d50d7f1879c089b5489ece7a587fff08"


def decide(n: float, local: float, ticks: list[int], info: dict, lag: int) -> dict:
    sign = direction(n)
    if ticks and len(ticks) != 6:
        raise ValueError("partial price path")
    switched = bool(
        ticks
        and sign
        and sign == direction(local)
        and (prod(ticks[:3]) - 10**9) * sign < 0
        and (prod(ticks[3:]) - 10**9) * sign > 0
    )
    turn = switched and (prod(ticks) - 10**18) * sign < 0
    valid = info["status"] == "ok"
    m = valid and turn
    b = m and info["steady"] == sign
    flags = {
        "B": b,
        "M": m,
        "A": m and info["net"] == sign,
        "W": valid and switched and info["steady"] == sign,
        "price_only": turn,
        "not_older": b and info["lag"] <= lag,
        "matched": b and info["lag"] == lag,
        "cancel_up": b and sign == 1,
    }
    pct = {k: -n / 2 if flag else n for k, flag in flags.items()}
    pct.update(N=n, I=local, H=n / 2 if b else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "volume": info,
        "flip": b,
        "roll": m,
        "ticks": ticks,
    }


def panel(ws: list[dict], local: list[dict], daily: dict, stage: str) -> list[dict]:
    result = []
    initial = stage == "I"
    lag = 2 if initial else 1
    for i, (w, other) in enumerate(zip(ws, local, strict=True)):
        t = w["origin"]
        at = t if initial else w["issued_on"]
        if t != other["origin"] or (t in daily and daily[t]["issued_on"] != at):
            raise ValueError("wrong forecast clock")
        cells = {}
        for k, c in w["cities"].items():
            ticks = []
            if i >= lag + 1:
                prior = ws[i - lag - 1]
                if not prior["issued_on"] < at:
                    raise ValueError("premature history")
                new = c["ticks"][:3] if initial else c["ticks"][1:]
                old = prior["cities"][k]["ticks"]
                # Three earlier returns end three months before the current last return.
                ticks = old[:3] + new
            a = c["forecast_pct"][stage]
            b = other["cities"][k]["forecast_pct"][stage]
            info = {"status": "outside"}
            if t >= START and k in CITIES:
                entry = daily[t]["cities"][k]
                if (a, b) != (
                    entry["forecast_pct"]["N"],
                    entry["forecast_pct"]["I"],
                ) or not ticks:
                    raise ValueError("changed reference")
                info = entry["volume"]
            cell = decide(a, b, ticks, info, lag)
            cells[k] = {
                **cell,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        result.append({"origin": t, "issued_on": at, "cities": cells})
    return result


def detail(cs: list[dict]) -> dict:
    return {
        "available": sum(c["volume"]["status"] == "ok" for c in cs),
        "pairs": {
            k: paired(cs, k, "N")
            for k in (
                "B",
                "M",
                "A",
                "W",
                "H",
                "not_older",
                "matched",
                "cancel_up",
                "price_only",
            )
        },
        "missing": paired(
            [c for c in cs if c["volume"]["status"] != "ok"], "price_only", "N"
        ),
    }


def contrast(ws: list[dict]) -> dict:
    rows = [c for w in ws for k, c in w["cities"].items() if k not in CITIES]
    return {
        "with_history": sum(bool(c["ticks"]) for c in rows),
        "total": paired(rows, "price_only", "N"),
        "up_call": paired(
            [c for c in rows if c["forecast_sign"]["N"] > 0], "price_only", "N"
        ),
        "down_call": paired(
            [c for c in rows if c["forecast_sign"]["N"] < 0], "price_only", "N"
        ),
    }


def study(parent: dict, price: dict, groups: dict, stage: str) -> dict:
    daily = {w["origin"]: w for w in parent["windows"]}
    panels = {
        name: panel(
            p["windows"],
            price["transfer"]["publication_proxy"][name]["windows"],
            daily,
            stage,
        )
        for name, p in price["publication_proxy"].items()
    }
    common = joint(panels, groups)
    reports = {name: summary(ws) for name, ws in {**panels, "joint": common}.items()}
    checks = {
        k + "_" + s: acceptable(reports[k][s], s in ("all", "census"))
        for k in ("primary", "external", "joint")
        for s in ("all", "press", "census", "recent", "weak_years")
    }
    for s, g in parent["extra"].items():
        checks[s] = acceptable(g, False)
    for parts in reports.values():
        for metrics in parts.values():
            metrics["price_trigger_count"] = metrics.pop("exit_count")
    stable = {k: stability(common, k) for k in "BMAW"}
    checks["events"] = (
        min(
            stable["B"]["first"]["net"],
            stable["B"]["drop_two"],
            stable["B"]["drop_year_window"],
        )
        > 0
    )
    full = reports["joint"]["all"]
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    sc = full["scores"]
    checks["control"] = (
        sc["B"]["hits"] > sc["M"]["hits"] and sc["B"]["mae_pp"] <= sc["M"]["mae_pp"]
    )
    windows = [
        {**w, "cities": {k: w["cities"][k] for k in CITIES}}
        for w in common
        if w["origin"] >= START
    ]
    local = {}
    for k in CITIES:
        cells = [w["cities"][k] for w in windows]
        local[k] = {
            "all": detail(cells),
            "matched": detail(cells[-34:]),
            "before_last_five": detail(cells[:-5]),
        }
        checks[k] = all(
            local[k][part]["pairs"]["B"]["net"] > 0
            for part in ("all", "before_last_five")
        )
    return {
        "reports": reports,
        "windows": windows,
        "local": local,
        "extra": parent["extra"],
        "stability": stable,
        "checks": checks,
        "passed": all(checks.values()),
        "comparison_49": {
            "prior": contrast([w for w in common if w["origin"] < START]),
            "recent": contrast([w for w in common if w["origin"] >= START]),
        },
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    result = {
        name: study(parent[name], price, parent["groups"], stage)
        for name, stage in (("initial", "I"), ("revision", "N"))
    }
    file = "scripts/analysis/run_city_registered_echo.py"
    return {
        **parent,
        "kind": "city_registered_echo_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **result,
        "passed": all(r["passed"] for r in result.values()),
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
