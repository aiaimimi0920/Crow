"""Audit Shenzhen title transfers and signed contracts without splicing their levels."""

import csv
import re
from datetime import date
from decimal import Decimal
from fractions import Fraction

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_twinprice import reports
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_DEEDASK_SOURCES_20261215.csv"
DIGEST = "8bec635f5830e28c3f5df50e930425f8c7512321586d2ff95559e3720efa3e2b"
ARMS = "PVABCTRDSHZJ"
CITY = "深圳"


def validate(n, v, anchor):
    if not n:
        if v or anchor:
            raise ValueError("unpaired amount")
        return
    if not n.isdigit() or int(n) <= 0 or n + "套" not in anchor:
        raise ValueError("missing amount")
    if v == "up":
        if "超过6月的5309套" not in anchor or int(n) <= 5309:
            raise ValueError("wrong comparison")
        return
    if (
        not re.fullmatch(r"-?\d+(?:\.\d+)?", v)
        or not Decimal(v)
        or v.lstrip("-") + "%" not in anchor
        or not re.search(
            "下跌|下滑" if v.startswith("-") else "涨|提升",
            anchor.split(n + "套", 1)[1],
        )
    ):
        raise ValueError("change differs from quote")


def verify(cache, r, source):
    from bs4 import BeautifulSoup

    path = cache / ("zx-detail-" + r["id"] + ".html")
    raw = _verified(path, source["sha256"])
    page = BeautifulSoup(raw.decode(), "html.parser")
    (body,) = page.select(".article-content")
    (stamp,) = page.select(".articleBox .attr")
    text = "".join(body.get_text().split())
    if (
        "更新时间：" + source["published"] not in stamp.get_text(strip=True)
        or any(
            r[k] not in text
            for k in ("transfer_anchor", "contract_anchor", "ask_level_anchor")
        )
        or source["ask_quote"] not in text
    ):
        raise ValueError("different monthly evidence " + r["id"])


def load(cache=None):
    rows = csv.DictReader(
        _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
    )
    by_month = {}
    for r, old in zip(rows, [x for x in reports() if x["city"] == CITY], strict=True):
        m = date.fromisoformat(r["month"] + "-01")
        if (
            r["id"] != old["id"]
            or m in by_month
            or old["month"] not in ("", r["month"])
            or date.fromisoformat(old["published"]).replace(day=1) != add_months(m, 1)
        ):
            raise ValueError("unmatched month " + r["id"])
        validate(r["units"], r["change"], r["transfer_anchor"])
        validate(r["contracts"], r["contract_change"], r["contract_anchor"])
        if cache is not None:
            verify(cache, r, old)
        by_month[m] = {
            **r,
            "published": old["published"],
            "acquired": old["acquired"],
            "ask": {"": None, "0": 0, "+": 1, "-": -1}[old["ask"]],
        }
    return by_month


def change(value, total, prior):
    if not value:
        return {"sign": 0, "status": "absent"}
    s = -1 if value.startswith("-") else 1
    if not prior:
        return {"sign": s, "status": "single"}
    exact = Fraction(100 * (int(total) - int(prior)), int(prior))
    if exact * s <= 0:
        return {"sign": 0, "status": "conflict", "recomputed": float(exact)}
    status = "direction"
    if value != "up":
        tolerance = Fraction(1, 2 * 10 ** len(value.partition(".")[2]))
        status = "matched" if abs(exact - Fraction(value)) <= tolerance else "different"
    return {"sign": s, "status": status, "recomputed": float(exact)}


def snapshot(data, t, at, lag=1):
    m = add_months(date.fromisoformat(t).replace(day=1), -lag)
    current = data.get(m)
    if not current or current["published"] >= at:
        return {}
    previous = data.get(add_months(m, -1), {})
    if previous.get("published", "") >= at:
        previous = {}
    result = {
        "id": current["id"],
        "published": current["published"],
        "ask": current["ask"],
    }
    for field, v in (("units", "change"), ("contracts", "contract_change")):
        result[field] = change(current[v], current[field], previous.get(field))
    if current["ask_level_anchor"] and previous.get("ask_level_anchor"):
        x, y = [
            Decimal(re.findall(r"(\d+\.\d+)万元", row["ask_level_anchor"])[0])
            for row in (current, previous)
        ]
        result["level"] = int(x - y > Decimal("0.01")) - int(y - x > Decimal("0.01"))
    return result


def signals(r):
    ask = r.get("ask") or 0
    c = r.get("contracts", {}).get("sign", 0)
    v = r.get("units", {}).get("sign", 0)
    return ask, c, v


def decide(n, l, r, previous, at_issue):
    a, c, v = signals(r)
    old, contracts, _ = signals(previous)
    price, _, volume = signals(at_issue)
    restore = {
        "P": c > 0 and a < 0,
        "V": v > 0 and a < 0,
        "A": min(v, c) > 0 and a < 0,
        "B": a < 0,
        "C": c > 0,
        "T": a < 0 and c > 0 and old < 0 and contracts > 0,
    }
    out = {k: n if ok and n < 0 < l else l for k, ok in restore.items()}
    for k, s in {
        "R": a if c > 0 else 0,
        "D": a if v > 0 else 0,
        "S": -1 if c < 0 and a < 0 else 0,
        "H": -1 if v < 0 and a < 0 else 0,
        "Z": r.get("level", a) if v > 0 else 0,
        "J": price if volume > 0 else 0,
    }.items():
        out[k] = -l / 2 if l * s < 0 else l
    return out


def replay(rows, data):
    tape = []
    for w in rows:
        t = w["origin"]
        cells = {}
        proof = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            if k == CITY:
                now = snapshot(data, t, t)
                previous = snapshot(data, t, t, 2)
                issued = snapshot(data, t, w["issued_on"])
                f.update(decide(f["N"], f["L"], now, previous, issued))
                proof = {"now": now, "previous": previous, "issued": issued}
            else:
                f.update(dict.fromkeys(ARMS, f["L"]))
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "evidence": proof,
                "cities": cells,
            }
        )
    return tape
