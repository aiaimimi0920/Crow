"""Preserve the vintage of both sides of household balance sheets."""

import csv
from datetime import date
from fractions import Fraction

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_provinceflow import PROVINCE, read, signal
from .city_resale_provincesave_source import FIELDS, OUTPUT
from .run_city_regime import _verified

DIGEST = "d14391b5f688e9dedcde9f78d1ba99cfc868ea8980ea8ca411d609ce7af54967"
ARMS = "PDCSRUH"


def attach(books, raw):
    reader = csv.DictReader(raw.decode().splitlines(), strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected deposit fields")
    pending = {
        (p, r["month"]): r
        for p, book in books.items()
        for r in book.values()
        if r["status"] == "ok"
    }
    for row in reader:
        key = (row["province"], row["month"])
        r = pending.pop(key, None)
        if r is None or row["sha256"] != (r["file_hash"] or r["article_hash"]):
            raise ValueError("different report")
        d, a = int(row["deposits"]), int(row["all_deposits"])
        r.update(d=d, a=a)
        if not 5 < d < a - 10:
            r["status"] = "invalid_deposits"
    if pending:
        raise ValueError("missing deposit report")
    return books


def load():
    return attach(read(), _verified(ROOT / OUTPUT, DIGEST))


def strict(points, num, sign, den=None):
    """Minimum signed year-on-year change in quarterly increments."""
    bound = Fraction()
    for r, w in zip(points, (1, -1, -1, 1), strict=True):
        s = w * sign
        bound += Fraction(s * r[num] - 5, r[den] + s * 5 if den else 1)
    return bound > 0


def flags(points):
    d = strict(points, "d", 1)
    c = strict(points, "household", -1)
    return {
        "P": d and c,
        "D": d,
        "C": c,
        "U": d or c,
        "S": d
        and c
        and strict(points, "d", 1, "a")
        and strict(points, "household", -1, "total"),
        "R": strict(points, "household", -1, "d"),
    }


def snapshot(book, t, at):
    info = signal(book, t, at)
    if info["state"] != "ok":
        return info
    end = date.fromisoformat(info["month"] + "-01")
    pts = [book[add_months(end, -j)] for j in (0, 3, 12, 15)]
    return {k: info[k] for k in ("state", "month", "lag", "last_day")} | {
        "flags": flags(pts)
    }


def overlay(l, ticks, info):
    bull = direction(l) > 0 and min(ticks[:2]) > 1000
    eligible = bull and info["state"] == "ok"
    out = dict.fromkeys(ARMS, l)
    if eligible:
        for a, on in info["flags"].items():
            if on:
                out[a] = -l / 2
        if info["flags"]["P"]:
            out["H"] = l / 2
    return out, bull, eligible


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        history(cal, w, lag)
        t, at = w["origin"], w["issued_on"]
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at:
            raise ValueError("unpublished price")
        reports = {p: snapshot(book, t, at) for p, book in books.items()}
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            info = reports.get(PROVINCE.get(k), {"state": "outside"})
            delta, bull, eligible = overlay(f["L"], sheet["ticks"]["resale"][k], info)
            f.update(delta)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "bull": bull,
                "eligible": eligible,
                "state": info["state"],
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "reports": reports,
                "cities": cities,
            }
        )
    return tape
