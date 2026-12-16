"""Post-hoc: separate broad market timing from within-month upward selection."""

import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction import direction
from .city_fold_harness import run
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_termlift import PARENT as TERMS
from .run_city_resale_termlift import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_termsplit import PARENT as CALLS
from .run_city_resale_trail import corrected

PARENT = "city-resale-termlift-20261214-v1.json"
PARENT_SHA = "aff783e1a38d8890fd9097011661717a4ebb4fec315eb5f39f603fba8edda4b2"


def expected(cells, chosen, arms):
    strata = defaultdict(Counter)
    for k, cell in cells.items():
        key = tuple(direction(cell["forecast_pct"][a]) for a in arms)
        strata[key].update(
            n=1, up=int(cell["observed_sign"] > 0), selected=int(k in chosen)
        )
    return sum(Fraction(c["up"] * c["selected"], c["n"]) for c in strata.values())


def summarize(windows, events, ledger):
    by = defaultdict(dict)
    for t, k, _, _, path, _ in events:
        if k in by[t]:
            raise ValueError("duplicate revision")
        by[t][k] = path["truth"]
    if [w["origin"] for w in windows] != list(ledger) or by.keys() - ledger.keys():
        raise ValueError("unmatched credit calendar")
    groups = defaultdict(Counter)
    for w in windows:
        t, cells = w["origin"], w["cities"]
        ev = ledger[t]
        chosen = by[t]
        if any(cells[k]["observed_sign"] != y for k, y in chosen.items()):
            raise ValueError("different revision target")
        if ev["state"] != "paired":
            continue
        key = "/".join(
            "+" if x > r else "-" if x < -r else "0"
            for x, r in (ev["long"], ev["short"])
        )
        groups[key].update(
            months=1,
            active=int(bool(chosen)),
            cities=len(cells),
            up=sum(c["observed_sign"] > 0 for c in cells.values()),
            selected=len(chosen),
            hits=sum(y > 0 for y in chosen.values()),
            **{
                "matched_" + (arms or "month"): expected(cells, chosen, arms)
                for arms in ("", "N", "NU")
            },
        )
    return {
        k: {j: float(n) if isinstance(n, Fraction) else n for j, n in v.items()}
        for k, v in groups.items()
    }


def build():
    doc, proxy, markets, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    old, terms = [
        json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))["publication_proxy"][
            "revision"
        ]
        for f in (CALLS, TERMS)
    ]
    panels = {"joint": join(proxy, "revision")}
    panels.update(
        {k: proxy[k]["revision"]["windows"][-156:] for k in ("primary", "external")}
    )
    panels.update({k: v["primary"]["revision"]["windows"] for k, v in markets.items()})
    out = {}
    for name, windows in panels.items():
        key = "transfer" if name in markets else "results"
        events = old[key][name]["all"]["audit"]["rebound"]["events"]
        audit = terms[key][name]["all"]["audit"]["terms"]
        result = summarize(windows, events, audit["ledger"])
        for tag, values in result.items():
            if values["selected"] != audit["groups"].get(tag, {}).get("n", 0):
                raise ValueError("different selection count")
        out[name] = result
    return {
        "kind": "city_resale_termmatch_posthoc_v1",
        "parent_sha256": PARENT_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "verified_forecast_accuracy": None,
        "publication_proxy": out,
    }


if __name__ == "__main__":
    run(build)
