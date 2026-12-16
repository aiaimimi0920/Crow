"""Compare Beijing signing histories without changing the existing J-to-K rule."""

import csv
import re
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_contract_finance import credit
from .city_fold_harness import project
from .city_registered_volume import Record
from .city_resale_localcredit import crossing
from .city_resale_misscope import majority
from .city_resale_signedrelease import view, weak
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_SIGNREFILL_SOURCES_20261215.csv"
MANIFEST_SHA = "9be13b269999af074e360d30cd890804c6d0d78519edfc0597e5f9eb88b63a70"
ARMS = "SALRPHV"
CITY = "北京"


def sources(cache=None):
    raw = _verified(ROOT / MANIFEST, MANIFEST_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if [r["id"] for r in rows] != list("01234"):
        raise ValueError("unexpected editions")
    for r in rows:
        day = date.fromisoformat(r["published"])
        taken = datetime.fromisoformat(r["checked_at"])
        if taken.utcoffset() != timedelta(hours=8) or taken.date() < day:
            raise ValueError("wrong acquisition date")
        if cache is not None:
            from bs4 import BeautifulSoup

            html = _verified(cache / (r["id"] + ".html"), r["sha256"]).decode()
            parts = list(BeautifulSoup(html, "html.parser").stripped_strings)
            if not any(r["published"] in s for s in parts) or not any(
                r["anchor"] in s for s in parts
            ):
                raise ValueError("missing dated quotation")
    return rows


def histories(base, rows):
    def records(i, first, values):
        public = date.fromisoformat(rows[i]["published"])
        for j, units in enumerate(values):
            m = add_months(first, j)
            yield Record(m, add_months(m, 1) - timedelta(days=1), public, units)

    def amounts(i):
        return list(map(int, re.findall(r"([0-9]+)套", rows[i]["anchor"])))

    def table(i):
        payload = rows[i]["anchor"].split("分别为")[1].removesuffix("套")
        return list(records(i, date(2023, 4, 1), map(int, payload.split("、"))))

    original, copy = table(2), table(3)
    may = date(2023, 5, 1)
    sep = date(2024, 9, 1)
    (n,) = amounts(0)
    (n2, april) = amounts(1)
    part, final = amounts(4)
    if (
        len(original) != 18
        or [r.units for r in original] != [r.units for r in copy]
        or not n == n2 == original[1].units
        or april != original[0].units
        or may in base
        or sep in base
    ):
        raise ValueError("unexpected gap or incompatible editions")
    early, late = (list(records(i, may, [n])) for i in (0, 1))
    parts = list(records(4, sep, [part + final]))
    main = early + late + [original[-1]]
    additions = {
        "K": [],
        "S": main,
        "A": early + late + original,
        "L": late + [copy[-1]],
        "R": [copy[1], copy[-1]],
        "P": early + late + parts,
        "H": main + parts,
    }
    out = {}
    for key, seq in additions.items():
        data = dict(base)
        for r in seq:
            data[r.start] = [*data.get(r.start, ()), r]
        out[key] = data
    return out


def windows(data, t):
    current, previous = (view(data, t, t, lag) for lag in (1, 2))
    if any(v.get("published", "") >= t for v in (current, previous)):
        raise ValueError("late signing")
    return {
        "b_ok": current["status"] == "ok",
        "c_ok": previous["status"] == "ok",
        "steady": current.get("steady") == 1,
        "net": previous.get("net") == 1,
    }


def decision(j, bearish, down, cross, versions):
    eligible = j < 0 and bearish
    flags = {}
    for key, v in versions.items():
        flags[key] = eligible and ((down and v["steady"]) or (cross and v["net"]))
    s, k = versions["S"], versions["K"]
    flags["V"] = flags["S"] or (
        eligible and ((s["steady"] and not k["b_ok"]) or (s["net"] and not k["c_ok"]))
    )
    return {key: -j / 2 if active else j for key, active in flags.items()}


def origin(w, c, peers, cal, loans, data):
    t = w["origin"]
    issued = w["issued_on"]
    market, _, counts = peers[t]
    j = c["forecast_pct"]["J"]
    if (
        issued < t
        or issued != market["issued_on"]
        or market["cities"][CITY]["forecast_pct"]["J"] != j
    ):
        raise ValueError("different peer clock or prediction")
    first = date.fromisoformat(t).replace(day=1)
    months = [str(add_months(first, i))[:7] for i in range(-8, -1)]
    loan = credit(loans, CITY, months, issued)
    if loan.get("last_day", "") >= issued or any(
        cal[add_months(first, i)]["public_by_day"] >= t for i in range(-4, -1)
    ):
        raise ValueError("late loan or price input")
    down = weak(cal, CITY, t, 1)
    cross = crossing(loan)
    bearish = majority(counts, c["forecast_sign"]["J"]) == -1
    versions = {k: windows(v, t) for k, v in data.items()}
    predictions = decision(j, bearish, down, cross, versions)
    if predictions["K"] != c["forecast_pct"]["K"]:
        raise ValueError("failed to reproduce Beijing K")
    return predictions, {
        "origin": t,
        "issued": issued,
        "j": j,
        "bearish": bearish,
        "weak": down,
        "loan": loan["state"],
        "cross": cross,
        "versions": versions,
        "changed": "".join(k for k in ARMS if predictions[k] != predictions["K"]),
    }


def replay(rows, peers, cal, loans, data):
    result, ledger = [], []
    for w in rows:
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            values = dict.fromkeys(ARMS + "K", f["K"])
            if k == CITY and w["origin"] >= "2021-07":
                values, entry = origin(w, c, peers, cal, loans, data)
                ledger.append({**entry, "observed": c["observed_pct"]})
            cells[k] = project(c, {**values, "N": f["N"]})
        result.append({**w, "cities": cells})
    return result, ledger
