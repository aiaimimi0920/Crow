"""Pair adjacent calls on identical resale releases, scoring only the later target."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_early_cross import cold
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable, summarize

PARENT = OUTPUT_ROOT / "city-registered-tide-20261213-v1.json"
PARENT_SHA = "524c44473633926fe40ab38a38743afba2ac21baee4b4ba2f4362188defe6c43"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAME_QUOTE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0c268c5b3d877ea3710414a714a5359d53cf46ee2e98de85bdf1c3a84aaf903a"
LAYERS = "UQTDZXNB"
PACE = "city-pace-partition-20261213-v1.json"


def decide(n: float, old: float | None, ticks: list[int], home: int | None) -> dict:
    if len(ticks) != 3:
        raise ValueError("need exactly three known resale returns")
    local = cold(ticks)
    p = old if old is not None else n
    change = direction(n) * direction(p) < 0
    lapse = change and direction(n) == direction(local)
    added = change and direction(p) == direction(local)
    confirmed = lapse and home is not None and (home - 1000) * p > 0
    pct = {
        "N": n,
        "I": local,
        "M": p if change else n,
        "B": p if lapse else n,
        "A": p if added else n,
        "W": p if confirmed else n,
        "H": n / 2 if lapse else n,
    }
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": lapse,
        "roll": change,
    }


def clock(w: dict, prior: dict | None) -> str:
    t = date.fromisoformat(w["origin"])
    m = str(add_months(t, -2))[:7]
    if (
        t.day != 12
        or w["reference_month"] != str(add_months(t, -1))[:7]
        or not w["origin"] < w["issued_on"] < w["label_ready"]
        or (
            prior is not None
            and (
                prior["origin"] != str(add_months(t, -1))
                or prior["reference_month"] != m
                or not prior["origin"] < prior["issued_on"] < w["origin"]
                or prior["cities"].keys() != w["cities"].keys()
            )
        )
    ):
        raise ValueError("misaligned release clock")
    return m


def replay(ws: list[dict], path: dict | None, model: str) -> list[dict]:
    result = []
    for i, w in enumerate(ws):
        prior = ws[i - 1] if i else None
        m = clock(w, prior)
        t = w["origin"]
        early = late = None
        if path:
            early = path["initial"]["windows"][i]
            late = path["revision"]["windows"][i - 1] if prior else None
            for entry, at, source in (
                (early, t, w),
                (late, prior["issued_on"] if prior else None, prior),
            ):
                if entry and (
                    entry["issued_on"] != at
                    or entry["reference_month"] != m
                    or entry["origin"] != source["origin"]
                ):
                    raise ValueError("wrong price vintage")
        cells = {}
        for k, c in w["cities"].items():
            ticks = c["ticks"][:3]
            prev = prior["cities"][k] if prior else None
            if prev and prev["ticks"][1:] != ticks:
                raise ValueError("changed resale evidence")
            now = (
                early["cities"][k]["forecast_pct"]
                if early
                else {"B": c["forecast_pct"]["I"]}
            )
            past = (
                late["cities"][k]["forecast_pct"]
                if late
                else ({"B": prev["forecast_pct"]["N"]} if prev else None)
            )
            if now["B"] != c["forecast_pct"]["I"] or (
                prev and past and past["B"] != prev["forecast_pct"]["N"]
            ):
                raise ValueError("unmatched benchmark")
            old = past[model] if past else None
            home = prev["newhome"][-1] if prev else None
            cell = decide(now[model], old, ticks, home)
            if cell["roll"] and past:
                cell.update(
                    ticks=ticks,
                    newhome=home,
                    previous=old,
                    changed_layers=[
                        q for q in LAYERS if q in now and now[q] != past[q]
                    ],
                    audit_revision_sign=path["revision"]["windows"][i]["cities"][k][
                        "forecast_sign"
                    ][model]
                    if path
                    else c["forecast_sign"]["N"],
                )
            cells[k] = {
                **cell,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        result.append(
            {"origin": t, "issued_on": t, "reference_month": m, "cities": cells}
        )
    return result


def study(price: dict, paths: dict, model: str) -> dict:
    panels = {
        k: replay(v["windows"], paths[k], model)
        for k, v in price["publication_proxy"].items()
    }
    common = joint(panels, price["groups"])
    reports = {k: summary(v) for k, v in {**panels, "joint": common}.items()}
    for series in reports.values():
        for row in series.values():
            row["opposite"] = row.pop("exit_count")
    changes = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["roll"]
    ]
    layers = {c["changed_layers"][0] for c in changes}
    diagnostic = {}
    for layer in sorted(layers):
        subset = [c for c in changes if c["changed_layers"][0] == layer]
        diagnostic[layer] = {
            "comparisons": {k: paired(subset, k, "N") for k in "BMAW"},
            "update_restores_previous": sum(
                c["audit_revision_sign"] == direction(c["previous"]) for c in subset
            ),
        }
    return {
        "reports": reports,
        "stability": {k: stability(common, k) for k in "BMAW"},
        "changes": changes,
        "first_difference": diagnostic,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    paths = json.loads(_verified(OUTPUT_ROOT / PACE, parent["inputs"][PACE]))
    main, control = [study(price, paths["publication_proxy"], k) for k in "BX"]
    early = replay(price["extra"]["windows"], None, "B")
    if any(c["roll"] for w in early for c in w["cities"].values()):
        raise ValueError("unexpected cold-start disagreement")
    extra = {
        k: summarize(v)
        for k, v in (("main", early[:9]), ("bridge", early[9:]), ("full", early))
    }
    checks = {k: acceptable(v, False) for k, v in extra.items()}
    for k in ("primary", "external", "joint"):
        for name in ("all", "recent", "weak_years", "census"):
            checks[k + "_" + name] = acceptable(
                main["reports"][k][name], name in ("all", "census")
            )
        checks[k + "_E"] = acceptable(control["reports"][k]["all"], False)
    g = main["reports"]["joint"]["all"]
    b = main["stability"]["B"]
    checks["events"] = min(b["drop_two"], b["drop_year_window"], b["first"]["net"]) > 0
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["intervals"].values()
    )
    x, y = g["scores"]["B"], g["scores"]["M"]
    checks["control"] = x["hits"] > y["hits"] and x["mae_pp"] <= y["mae_pp"]
    file = "scripts/analysis/run_city_same_quote.py"
    return {
        **{k: v for k, v in parent.items() if k not in ("initial", "revision")},
        "kind": "city_same_quote_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "initial": main,
        "control_E": control,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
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
