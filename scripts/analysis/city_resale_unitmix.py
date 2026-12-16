"""Separate changes in district unit size from shifts in transaction shares."""

import csv
import json
from datetime import date
from fractions import Fraction as Q

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_registered_volume import CSV, DISTRICTS, guangzhou, read
from .city_resale_flatfill import history
from .run_city_regime import _verified

AREA = "docs/analysis/six-month/CITY_RESALE_UNITMIX_GZ_20261215.csv"
AREA_SHA = "f71d81f9cdd8aab960bb55578335d085e4a00d04796bd0b243ffa29d95f1c75d"
WH = "city-wuhan-district-source-20261213-v1.json"
WH_SHA = "804412c795f0f86c658d46a7aee71a8979284d7ba1e2acc948cad0c6185358dc"
MANIFEST = "docs/analysis/six-month/CITY_WUHAN_DISTRICT_SOURCES_20261213.csv"
ARMS = "PVRWMD"


def checked_areas(rows):
    names = ("合计", *DISTRICTS)
    columns = ("month", *names, *("累计" + k for k in names))
    out: dict = {}
    if len(rows) != 62:
        raise ValueError("unexpected area calendar")
    prev = [0] * 12
    for i, r in enumerate(rows):
        m = add_months(date(2021, 1, 1), i)
        if tuple(r) != columns or r["month"] != str(m)[:7]:
            raise ValueError("wrong unit area layout")
        now = [int(r[k]) for k in names]
        total = [int(r["累计" + k]) for k in names]
        if m.month == 1:
            prev = [0] * 12
        if any(min(v) <= 0 or abs(sum(v[1:]) - v[0]) > 6 for v in (now, total)) or any(
            abs(a + b - c) > 1 for a, b, c in zip(prev, now, total, strict=True)
        ):
            raise ValueError("area reconciliation failed")
        prev = total
        out[m] = now
    return out


def gz_rows(doc):
    facts = checked_areas(
        list(csv.DictReader(_verified(ROOT / AREA, AREA_SHA).decode().splitlines()))
    )
    doc["sources"][AREA] = AREA_SHA
    book = guangzhou(read(CSV))
    rows = {}
    for m, (record,) in book.items():
        area = facts.get(m)
        row = {
            "by": record.public,
            "state": "missing_area"
            if not area
            else "overlap"
            if m == date(2021, 12, 1)
            else "ok",
        }
        if area:
            row.update(
                scope=record.end.day == 25,
                days=(record.end - record.start).days + 1,
                total=area[0],
                tick=Q(100),
                values={
                    k: (n, a)
                    for k, n, a in zip(
                        DISTRICTS, record.sections, area[1:], strict=True
                    )
                },
            )
        rows[m] = row
    return rows


def wh_rows(doc):
    src = json.loads(_verified(OUTPUT_ROOT / WH, WH_SHA))
    doc["inputs"][WH] = WH_SHA
    for files, base, tag in [
        (src["inputs"], OUTPUT_ROOT, "inputs"),
        (src["code_sha256"], ROOT, "code_sha256"),
        ({MANIFEST: src["manifest_sha256"]}, ROOT, "sources"),
    ]:
        for f, h in files.items():
            _verified(base / f, h)
            doc[tag][f] = h
    rows = {}
    for r in src["sources"]:
        m = date.fromisoformat(r["month"] + "-01")
        values = r["values"]
        rows[m] = {
            "by": date.fromisoformat(r["by"]),
            "state": "ok" if r["usable"] else "quarantine",
            "scope": frozenset(values),
            "days": (add_months(m, 1) - m).days,
            "values": values,
            "tick": Q(1, 100),
            "total": sum(x[1] for x in values.values()),
        }
    return rows


def pool(rows):
    x, y = rows
    if x["values"].keys() != y["values"].keys() or x["tick"] != y["tick"]:
        raise ValueError("different coverage")
    by = {}
    count = sum(v[0] for r in rows for v in r["values"].values())
    for k, (n, a) in x["values"].items():
        u, b = y["values"][k]
        by[k] = (Q(n + u, count), (a + b) * x["tick"] / (n + u), x["tick"] / (n + u))
    return (
        by,
        Q(count, x["days"] + y["days"]),
        (x["total"] + y["total"]) * x["tick"] / count,
        x["tick"] / count,
    )


def sign(x, radius=0):
    return int(x > radius) - int(x < -radius)


def decompose(rows):
    old, l, r, s = pool(rows[:2])
    new, h, t, u = pool(rows[2:])
    within = mix = dw = dm = direct = Q(0)
    votes = []
    for k, (p, x, a) in old.items():
        q, y, b = new[k]
        within += (p + q) * (y - x) / 2
        dw += (p + q) * (a + b) / 2
        mix += (q - p) * (x + y) / 2
        dm += abs(q - p) * (a + b) / 2
        direct += q * y - p * x
        votes.append(sign(y - x, a + b))
    if within + mix != direct:
        raise ValueError("unit size decomposition mismatch")
    return {
        "V": sign(h - l),
        "W": sign(within, dw),
        "M": sign(mix, dm),
        "R": sign(t - r, s + u),
        "districts": len(votes),
        "larger": votes.count(1),
        "smaller": votes.count(-1),
        "delta_m2": [float(v) for v in (t - r, within, mix)],
        "radius_m2": [float(v) for v in (s + u, dw, dm)],
    }


def signal(book, t, day):
    latest = max((m for m, r in book.items() if m < t and r["by"] < day), default=None)
    if not latest or latest < add_months(t, -2):
        return {"state": "absent" if not latest else "stale"}
    proof = {"month": str(latest)[:7]}
    rows = []
    for j in range(4):
        r = book.get(add_months(latest, -j))
        if not r or r["by"] >= day:
            return {**proof, "state": "gap"}
        if r["state"] != "ok":
            return {**proof, "state": r["state"]}
        rows.append(r)
    if len({r["scope"] for r in rows}) != 1:
        return {**proof, "state": "scope"}
    return {**proof, "state": "ok", **decompose(rows[::-1])}


def flags(proof, base):
    if proof.get("V", 0) * base != -1:
        return ""
    v = proof["V"]
    larger = proof["larger"] * 2 > proof["districts"]
    smaller = proof["smaller"] * 2 > proof["districts"]
    consensus = int(larger) - int(smaller)
    return (
        ("P" if consensus == v == proof["W"] else "")
        + "V"
        + "".join(a for a in "RWM" if proof[a] == v)
        + ("D" if consensus == -v == proof["W"] else "")
    )


def replay(g, cal, lag, books):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        t = date.fromisoformat(w["origin"]).replace(day=1)
        day = date.fromisoformat(w["issued_on"])
        signals = {k: signal(b, t, day) for k, b in books.items()}
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            flips = flags(signals.get(k, {}), direction(f["J"]))
            f.update({a: -f["J"] / 2 if a in flips else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if any(bool(signs[a]) != bool(signs["J"]) for a in ARMS):
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "units": signals,
                "cities": cells,
            }
        )
    return tape
