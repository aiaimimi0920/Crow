"""Reconstruct the two original as-issued confidence panels, never backfill a call."""

import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from statistics import mean

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_direction_metrics import scores
from .city_fold_harness import project
from .city_resale_bandtrust import replay
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_bandtrap import PARENT as LEDGER
from .run_city_resale_sizesort import sizes

TRUST = "city-resale-bandtrust-20261214-v1.json"


@dataclass(frozen=True)
class Call:
    value: float
    prob: dict | None
    flags: dict | None


def calendar(first, last):
    t = date.fromisoformat(first["origin"]).replace(day=1)
    if (
        any(first[k] != last[k] for k in ("origin", "target_month", "label_ready"))
        or first["issued_on"] != first["origin"]
        or not first["issued_on"] < last["issued_on"] < first["label_ready"]
        or first["target_month"] != str(add_months(t, 6))[:7]
        or first["reference_month"] != str(add_months(t, -2))[:7]
        or last["reference_month"] != str(add_months(t, -1))[:7]
    ):
        raise ValueError("unmatched editions")


def verify(rows, prior, ref):
    for period, batch in (("all", rows), ("recent", rows[-70:])):
        cs = [c for w in batch for c in w["cities"].values()]
        for key in ("N", "A"):
            if scores(cs, key) != prior[period]["scores"][key]:
                raise ValueError("unmatched forecast ledger")
        r = ref[period]
        if (
            len(cs) != r["n"]
            or sum(c["call"].prob is not None for c in cs) != r["n_ready"]
        ):
            raise ValueError("confidence coverage changed")
        for arm, loss in r["all_scores"].items():
            value = mean(
                (
                    (c["call"].prob[arm] if c["call"].prob else 0.5)
                    - int(c["forecast_sign"]["A"] == c["observed_sign"])
                )
                ** 2
                for c in cs
            )
            if abs(value - loss) > 1e-12:
                raise ValueError("confidence replay changed")


def edition(s, proxy, markets, books, bands, ledger, trust):
    ids = {k: g for g, q in proxy.items() for k in q[s]["windows"][-1]["cities"]}
    small = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    clock = {w["origin"]: w for w in proxy["primary"][s]["windows"]}
    panels = {}
    for name in ("joint", "primary", "external", "market52", "market16"):
        base = ledger["transfer" if name.startswith("market") else "results"][name]
        data = base["all"]["audit"]["ledger"]
        if name in ("primary", "external"):
            windows = proxy[name][s]["windows"]
            index = {w["origin"]: w["cities"] for w in panels["joint"]}
        else:
            extra = name == "market16"
            windows = (
                join(proxy, s)
                if name == "joint"
                else markets[name]["primary"][s]["windows"]
            )
            combined = {
                w["origin"]: {**clock[w["origin"]], "cities": w["cities"]}
                for w in windows
            }
            history = replay(
                data,
                combined,
                books[extra],
                bands[extra],
                small if extra else ids,
                set(small.values()) if extra else TRAIN,
            )
            index = {w["origin"]: w["cities"] for w in history}
        rows = []
        for (t, cities), w in zip(data, windows, strict=True):
            if w["origin"] != t or cities.keys() != w["cities"].keys():
                raise ValueError("different panel grid")
            cs = {}
            for k, (n, a) in cities.items():
                c = w["cities"][k]
                if t not in index:
                    if (
                        name != "primary"
                        or t >= panels["joint"][0]["origin"]
                        or n != a
                        or n != c["forecast_pct"]["N"]
                    ):
                        raise ValueError("unexpected prehistory")
                    call = Call(a, None, None)
                elif name in ("primary", "external"):
                    call = index[t][k]["call"]
                    if call.value != a:
                        raise ValueError("inconsistent subgroup call")
                else:
                    z = index[t][k]
                    call = Call(a, z["prob"], z["feature"][1] if z["feature"] else None)
                cs[k] = {**project(c, {"N": n, "A": a}), "call": call}
            rows.append({**clock[t], "cities": cs})
        verify(rows, base, trust["results"][name])
        panels[name] = rows
    return panels


def paired_calls(doc, proxy, markets, books):
    def source(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    ledger = source(LEDGER)
    trust = source(TRUST)
    bands = sizes(doc, books)
    path = "scripts/analysis/city_resale_callpair.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    first, last = [
        edition(s, proxy, markets, books, bands, ledger[s], trust[s])
        for s in ("initial", "revision")
    ]
    for name, rows in last.items():
        for w, v in zip(first[name], rows, strict=True):
            calendar(w, v)
            if w["cities"].keys() != v["cities"].keys():
                raise ValueError("different cities")
            for k, c in v["cities"].items():
                early = w["cities"][k]
                if early["observed_pct"] != c["observed_pct"]:
                    raise ValueError("different target")
                c["early"] = early["call"]
    return last
