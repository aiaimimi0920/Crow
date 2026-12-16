"""Forward-only use of Zhejiang's within-year vintage matrix."""

import csv
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_provinceflow import CITIES
from .city_resale_provincesave import load, strict
from .city_resale_zjvintage_source import AMOUNTS, OUTPUT, state
from .run_city_regime import _verified

DIGEST = "5ad7af948be4d9d517ebcbd3bd5bcf3618466a103608445341997e662b095be0"
REGION = CITIES["浙江"]
ARMS = "PMQABOFH"


def offset(t, j):
    return str(add_months(date.fromisoformat(t[:7] + "-01"), j))[:7]


def ledger():
    anchors = {r["month"]: r for r in load()["浙江"].values()}
    panel: dict[str, dict] = {}
    for x in csv.DictReader(
        _verified(ROOT / OUTPUT, DIGEST).decode().splitlines(), strict=True
    ):
        m, r = x["month"], x["report"]
        b = anchors[r]
        v = {k: int(x[k]) for k in AMOUNTS}
        if (
            m[:4] != r[:4]
            or m > r
            or x["available"] != b["available"]
            or x["sha256"] != b["file_hash"]
            or x["state"] != state(v)
            or r in panel.get(m, {})
        ):
            raise ValueError("invalid historical column")
        panel.setdefault(m, {})[r] = {"day": x["available"], "state": x["state"], **v}
    if set(panel) != set(anchors) or any(
        set(panel[m]) != {r for r in anchors if r[:4] == m[:4] and r >= m}
        for m in panel
    ):
        raise ValueError("incomplete matrix")
    return panel


def select(panel, m, end, at, mode):
    visible = [r for r, x in panel.get(m, {}).items() if r <= end and x["day"] < at]
    if mode == "O":
        return m if m in visible else None
    if mode == "F":
        return min(visible, key=lambda r: (panel[m][r]["day"], r), default=None)
    if mode != "latest":
        raise ValueError("unknown mode")
    return max(visible, default=None)


def rules(points):
    m = strict(points, "long", -1)
    q = strict(points, "long", -1, "household")
    d = strict(points, "d", 1)
    return {
        "P": m and q,
        "M": m,
        "Q": q,
        "A": d and m,
        "B": d and strict(points, "household", -1),
    }


def window(panel, end, at, mode):
    if any(offset(end, -15) < cut <= end for cut in ("2023-01", "2025-01")):
        return {"state": "scope"}
    records = []
    used = {}
    for i in range(16):
        m = offset(end, -i)
        r = select(panel, m, end, at, mode)
        if not r:
            return {"state": "gap", "missing": m}
        used[m] = r
        x = panel[m][r]
        if x["state"] != "ok":
            return {"state": "invalid", "missing": m, "report": r}
        records.append(x)
    return {
        "state": "ok",
        "used": used,
        "last_day": max(x["day"] for x in records),
        "flags": rules([records[i] for i in (0, 3, 12, 15)]),
    }


def snapshot(panel, t, at):
    for lag in (1, 2):
        end = offset(t, -lag)
        if end in panel and panel[end][end]["day"] < at:
            return {
                "end": end,
                **{mode: window(panel, end, at, mode) for mode in ("latest", "O", "F")},
            }
    return {mode: {"state": "stale"} for mode in ("latest", "O", "F")}


def overlay(l, bull, info):
    f = dict.fromkeys(ARMS, l)
    if not bull:
        return f
    for a, on in info["latest"].get("flags", {}).items():
        if on:
            f[a] = -l / 2
    for a in "OF":
        if info[a].get("flags", {}).get("P"):
            f[a] = -l / 2
    if f["P"] != l:
        f["H"] = l / 2
    return f


def replay(seq, cal, prices, panel, lag):
    tape = []
    for w in seq:
        history(cal, w, lag)
        at = w["issued_on"]
        info = snapshot(panel, w["origin"], at)
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at:
            raise ValueError("unpublished price")
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            bull = (
                k in REGION
                and direction(f["L"]) > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
            )
            if k in REGION:
                old = info["O"]
                if (old["state"] == "ok") != (r["state"] == "ok") or (
                    bull and old.get("flags", {}).get("B", False)
                ) != (r["forecast_sign"]["P"] != r["forecast_sign"]["L"]):
                    raise ValueError("different original decision")
            f.update(overlay(f["L"], bull, info))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "bull": bull,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "reports": info,
                "cities": cities,
            }
        )
    return tape
