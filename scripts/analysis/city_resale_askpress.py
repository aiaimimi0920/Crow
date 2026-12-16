"""Publication-clock supply veto and separate non-signing city experiment."""

import csv
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import project
from .city_resale_misscope import majority
from .city_resale_weakclock import prices
from .city_reversal_metrics import paired
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_ASKPRESS_SOURCES_20261215.csv"
DIGEST = "f33e880d17ebe3b9993b5e916033cfa945088d373acb3fad3b49acaddbe115c2"
LOCAL = ("北京", "深圳")
PAIRS = tuple(a + "-F" for a in "PVDYAML") + ("T-B", "P-B", "P-K", "P-N", "P-J")
OUTSIDE = tuple(a + "-J" for a in "RSHE")


def reports():
    raw = _verified(ROOT / MANIFEST, DIGEST)
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    if len({r["code"] for r in rows}) != len(rows) or len(rows) != 116:
        raise ValueError("unexpected report count")
    return rows


def schedule(rows, origins):
    selected, status = {}, {}
    for r in rows:
        day = max(r[k] for k in ("listed", "notice", "entered", "linked"))
        if day != r["visible"]:
            raise ValueError("different availability")
        status[r["code"]] = "outside_window" if r["status"] == "valid" else r["status"]
    for t in origins:
        issue = date.fromisoformat(t)
        if issue.day != 12:
            raise ValueError("not initial clock")
        eligible = [
            r
            for r in rows
            if r["status"] == "valid"
            and r["visible"] < t
            and 0 < (issue - date.fromisoformat(r["end"])).days <= 28
        ]
        if eligible:
            r = max(eligible, key=lambda x: (x["end"], x["visible"], x["code"]))
            if t in selected or any(status[x["code"]] == "selected" for x in eligible):
                raise ValueError("duplicate report or issue")
            for x in eligible:
                status[x["code"]] = "superseded"
            status[r["code"]] = "selected"
            selected[t] = {
                "code": r["code"],
                "basket": int(r["basket"]),
                **{k: float(r[k]) for k in ("supply", "ask", "yoy", "flow")},
            }
    return selected, status


def veto(j, f, b, credit, report):
    p = dict.fromkeys("PVDYAML", f)
    p["T"] = b
    if not report or f == j or credit:
        return p
    if not j < 0 < f:
        raise ValueError("unexpected volume call")
    v, d, y = report["supply"] > 0, report["ask"] < 0, report["yoy"] > 0
    for a, yes in zip(
        "PVDYAM", (v and d, v, d, y, y and d, report["flow"] > 0 and d), strict=True
    ):
        if yes:
            p[a] = j
    if v and d:
        p.update(L=j / 2, T=j)
    return p


def local(rows, ledger, selected):
    events = {(r["origin"], r["city"]): r for r in ledger}
    if len(events) != len(ledger):
        raise ValueError("duplicate event")
    tape, seq = [], []
    cross = {"gz": [], "weekly": []}
    for w in rows:
        t = w["origin"]
        report = selected.get(t)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            r = events.pop((t, k), None)
            if r and (
                j != r["j"]
                or w["issued_on"] != r["issued"]
                or f["K"] != (r["forecast"]["K"] if k in LOCAL else j)
            ):
                raise ValueError("different forecast clock or baseline")
            b, base = (r["forecast"][a] for a in "BF") if r else (j, j)
            credit = bool(r and r["credit"])
            p = veto(j, base, b, credit, report)
            cells[k] = project(c, {**p, "F": base, "B": b, **{a: f[a] for a in "NJK"}})
            if base != j:
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "credit": credit,
                        "report": report,
                        "j": j,
                        "f": base,
                        "calls": p,
                        "truth": c["observed_sign"],
                    }
                )
            if r and k not in LOCAL and r["trial"]:
                o = r["trial"]["O"]
                call = veto(j, o, o, False, report)["P"]
                cross[r["volume"]["type"]].append(
                    {
                        **project(c, {"P": call, "O": o, "J": j}),
                        "available": bool(report),
                    }
                )
        seq.append({**w, "cities": cells})
    if events:
        raise ValueError("unmatched prior events")
    transfer = {}
    for key, cs in cross.items():
        covered = [c for c in cs if c["available"] and c["forecast_sign"]["O"] > 0]
        transfer[key] = {**paired(cs, "P", "O"), "matched": paired(covered, "O", "J")}
    return seq, tape, transfer


def alert(j, report):
    small, firm = report["supply"] < 0, report["ask"] >= 0
    return {
        a: -j / 2 if ok else j
        for a, ok in zip("RSHE", (small and firm, small, firm, True), strict=True)
    }


def outside(rows, cal, selected):
    seq, tape = [], []
    for w in rows:
        t = w["origin"]
        report = selected.get(t)
        pool = {k: c for k, c in w["cities"].items() if k not in LOCAL}
        counts = Counter(c["forecast_sign"]["J"] for c in pool.values())
        cells = {}
        for k, c in pool.items():
            j = c["forecast_pct"]["J"]
            p = dict.fromkeys("RSHE", j)
            if (
                report
                and j < 0
                and majority(counts, -1) == -1
                and max(prices(cal, k, t)) < 1000
            ):
                p = alert(j, report)
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "report": report,
                        "truth": c["observed_sign"],
                        "j": j,
                        "calls": p,
                    }
                )
            cells[k] = project(c, {**p, "J": j})
        seq.append({**w, "cities": cells})
    return seq, tape
