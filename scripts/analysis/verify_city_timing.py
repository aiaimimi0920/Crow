"""Verify the new eight cities independently and bound the two missing size reports."""

from __future__ import annotations

import json
from fractions import Fraction
from hashlib import sha256
from itertools import product
from math import prod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "artifacts" / "analysis"
REPORT = "city-timing-20261213-v1.json"
DIGEST = "f21f7c99bf69c1cff390fb75b61f5118c4864df90949a7972141f512149b3dfd"
SIZE = "144m2以上"


def read(name: str, digest: str) -> dict:
    raw = (ROOT / name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"changed timing evidence: {name}")
    return json.loads(raw)


def month(text: str) -> int:
    return (int(text[:4]) - 2013) * 12 + int(text[5:7]) - 1


def sign(v: float) -> int:
    return int(v > 1e-10) - int(v < -1e-10)


def change(values: list[float]) -> float:
    return float(100 * (prod(Fraction(str(x)) / 100 for x in values) - 1))


def local(
    rows: list[dict],
    end: int,
    group: list[str],
    city: str,
    case: tuple[int, ...] | None,
) -> tuple[float, bool | None]:
    """case: February/March signs and three final March-May trend votes."""
    data = rows[end - 2 : end + 1]
    market = [s["city_indices"][city] for s in data]
    a = change(market)
    flip = sign(a) * sign(market[-1] - 100) < 0
    net = 0
    opposite = 0
    for band in data[-1]["bands"]:
        series = [s["bands"][band][city] for s in data]
        latest = data[-1]["bands"][band]
        if case is None and any(
            r["bands"][band][k] is None for k in group for r in data
        ):
            u = -a / 2 if flip else a
            return u, abs(u) < 0.3 if sign(u) else None

        def side(value: float | None, index: int, key: str, size: str = band) -> int:
            if value is not None:
                return sign(value - 100)
            if case is None or key != "徐州" or index not in (1, 2) or size != SIZE:
                raise ValueError("unexpected missing observation")
            return case[index - 1]

        net += sum((2**i) * side(v, end - 2 + i, city) for i, v in enumerate(series))
        if None in series:
            if not case or end not in (2, 3, 4):
                raise ValueError("unexpected unobserved three-month vote")
            vote = case[end]  # March, April, May correspond to indices 2, 3, 4.
        else:
            vote = sign(change(series))
            current = sign(series[-1] - 100)
            peers = sum(side(latest[k], end, k) == current for k in group if k != city)
            if current * vote < 0 and peers >= 2:
                vote = -vote
        opposite += vote * sign(a) < 0
    u = -a / 2 if flip or opposite >= 2 else a
    return u, (abs(u) < 0.3 or net * sign(u) <= 7) if sign(u) else None


def forecasts(u: float, risk: bool | None, sides: list[int], warm: bool) -> dict:
    same = sides.count(sign(u))
    opposite = sides.count(-sign(u))
    a = -u / 2 if risk and opposite > same else u
    f = -u / 2 if risk and opposite >= 11 else u
    return {"U": u, "F": f, "A": a, "S": a if warm else u, "T": f if warm else u}


def verify(report: dict, source: dict, refs: list[list[dict]], stage: str) -> dict:
    rows = source["sources"]
    schedule = report["publication_proxy"]["fresh"][stage]
    gap = 2 if stage == "initial" else 1
    fixed = {k: 0 for k in "UFAST"}
    affected = []
    for i, w in enumerate(schedule["windows"]):
        t = i + 4
        end = t - gap
        at = w["issued_on"]
        ready = rows[t + 6]["public_by_day"]
        warm = end >= 11 + 35 + gap + 6
        if (
            month(w["origin"]) != t
            or month(w["target_month"]) != t + 6
            or max(j for j, r in enumerate(rows) if r["public_by_day"] <= at) != end
            or any(s[end]["public_by_day"] > at for s in refs)
            or ready != w["label_ready"]
            or ready <= at
            or warm != w["warm"]
        ):
            raise ValueError("unmatched issuance or training clock")
        sides = [sign(v - 100) for s in refs for v in s[end]["city_indices"].values()]
        for group in source["groups"].values():
            for city in group:
                u, risk = local(rows, end, group, city, None)
                pct = forecasts(u, risk, sides, warm)
                y = change([r["city_indices"][city] for r in rows[t + 1 : t + 7]])
                c = w["cities"][city]
                if (
                    c["observed_pct"] != y
                    or c["observed_sign"] != sign(y)
                    or c["forecast_pct"] != pct
                    or c["high_risk"] is not risk
                    or c["forecast_sign"] != {k: sign(v) for k, v in pct.items()}
                ):
                    raise ValueError(f"unmatched decision: {city} {at}")
                if "徐州" in group and end <= 4:
                    affected.append((end, group, city, sides, y))
                else:
                    for k, v in pct.items():
                        fixed[k] += sign(v) == sign(y)
    results = []
    for case in product((-1, 0, 1), repeat=5):
        hits = fixed.copy()
        for end, group, city, sides, y in affected:
            u, risk = local(rows, end, group, city, case)
            for k, v in forecasts(u, risk, sides, False).items():
                hits[k] += sign(v) == sign(y)
        results.append(
            {**hits, "A-U": hits["A"] - hits["U"], "A-F": hits["A"] - hits["F"]}
        )
    return {
        "checked": len(schedule["windows"]) * 8,
        "affected": len(affected),
        "cases": len(results),
        "bounds": {
            k: [min(r[k] for r in results), max(r[k] for r in results)]
            for k in results[0]
        },
    }


def main() -> None:
    report = read(REPORT, DIGEST)

    def load(name: str) -> dict:
        return read(name, report["inputs"][name])

    source = load("city-timing-source-20261213-v2.json")
    refs = [
        load(f"city-{k}-source-20261213-v1.json")["sources"]
        for k in ("diffusion-gap", "region")
    ]
    for stage in ("initial", "revision"):
        print(stage, verify(report, source, refs, stage))


if __name__ == "__main__":
    main()
