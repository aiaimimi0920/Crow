"""Joint monthly resampling across cities and sizes, never wrapping across a gap."""

from __future__ import annotations

from datetime import date
from random import Random
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_metrics import summarize
from .city_breadth_source import BANDS
from .city_credit_metrics import acceptable
from .city_decay_stability import DRAWS, SEED
from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_size_vote import CONTROLS


def align(bands: dict[str, list[dict]]) -> dict[str, dict[str, list[dict]]]:
    result: dict[str, dict[str, list[dict]]] = {}
    for group in zip(*(bands[b] for b in BANDS), strict=True):
        day = group[0]["origin"]
        if (result and day <= next(reversed(result))) or any(
            w[k] != group[0][k]
            for w in group
            for k in ("origin", "issued_on", "target_month")
        ):
            raise ValueError("unmatched band calendars")
        result[day] = {k: [w["cities"][k] for w in group] for k in TRAIN_CITIES}
    return result


def sample(days: list[str], length: int, draws: int = DRAWS) -> np.ndarray:
    if days != sorted(set(days)) or not days or length < 1 or draws < 1:
        raise ValueError("invalid joint calendar")
    segments: list[list[int]] = []
    for i, d in enumerate(days):
        if i == 0 or add_months(
            date.fromisoformat(days[i - 1]), 1
        ) != date.fromisoformat(d):
            segments.append([])
        segments[-1].append(i)
    if any(len(s) < length for s in segments):
        raise ValueError("block exceeds observation segment")
    rng = Random(SEED)
    samples = []
    for segment in segments:
        n = len(segment)
        starts = np.array(
            [[rng.randrange(n) for _ in range(0, n, length)] for _ in range(draws)]
        )
        idx = (starts[:, :, None] + np.arange(length)) % n
        samples.append(segment[0] + idx.reshape(draws, -1)[:, :n])
    return np.concatenate(samples, axis=1)


def variation(panel: dict) -> dict:
    monthly = [
        [c for band in cities.values() for c in band] for cities in panel.values()
    ]
    data: dict[str, tuple[np.ndarray, float]] = {}
    n = len(monthly) * len(TRAIN_CITIES) * len(BANDS)
    for ref in ("initial", "pivot"):
        # Sum integer wins before scaling. A zero lower bound must not pass
        # a strict positive gate because 100/12 is rounded in each month.
        data[ref + "_hits_pp"] = (
            np.array(
                [
                    sum(hit(c, "candidate") - hit(c, ref) for c in cells)
                    for cells in monthly
                ]
            ),
            100 / n,
        )
        data[ref + "_mae_pp"] = (
            np.array(
                [
                    mean(error(c, "candidate") - error(c, ref) for c in cells)
                    for cells in monthly
                ]
            ),
            1 / len(monthly),
        )
    result = {}
    for size in (12, 24):
        indices = sample(list(panel), size)
        result[size] = {
            key: (
                np.quantile(values[indices].sum(axis=1), [0.025, 0.975]) * scale
            ).tolist()
            for key, (values, scale) in data.items()
        }
    return result


def joint(panel: dict) -> dict:
    rows = [
        (day, k, c)
        for day, by_city in panel.items()
        for k, band in by_city.items()
        for c in band
    ]
    cells = [c for _, _, c in rows]
    changes = {
        (day, k)
        for day, k, c in rows
        if c["forecast_sign"]["candidate"] != c["forecast_sign"]["initial"]
    }
    return {
        "months": len(panel),
        "changed_months": len({day for day, _ in changes}),
        "changed_city_months": len(changes),
        "overall": {
            **paired(cells, "candidate", "initial"),
            **{name: scores(cells, name) for name in ("initial", "pivot", "candidate")},
        },
        "vs_pivot": paired(cells, "candidate", "pivot"),
        "exclude_city": {
            k: paired([c for _, j, c in rows if j != k], "candidate", "initial")
            for k in TRAIN_CITIES
        },
        "exclude_year": {
            year: paired(
                [c for d, _, c in rows if d[:4] != year], "candidate", "initial"
            )
            for year in sorted({d[:4] for d in panel})
        },
        "six_offsets": [
            paired(
                [c for d, _, c in rows if int(d[5:7]) in (i, i + 6)],
                "candidate",
                "initial",
            )
            for i in range(1, 7)
        ],
        "intervals": variation(panel) if panel else None,
    }


def evaluate(ws: list[dict], bands: dict[str, list[dict]]) -> dict:
    def summary(group: list[dict], intervals: bool = False) -> dict:
        cells = [c for w in group for c in w["cities"].values()]
        return {
            **summarize(group, intervals=intervals),
            "controls": {k: scores(cells, k) for k in CONTROLS},
        }

    aligned = align(bands)
    ready = [w for w in ws if w["size_ready"]]
    return {
        "windows": ws,
        "all": summary(ws, True),
        "recent": summary([w for w in ws if w["origin"][:7] >= "2020-07"], True),
        "ready": summary(ready),
        "additional": summary([w for w in ready if not w["size_scored"]]),
        "size_all": joint(aligned),
        "size_recent": joint({k: v for k, v in aligned.items() if k[:7] >= "2020-07"}),
    }


def decision(proxy: dict) -> dict:
    def improves(group: dict) -> bool:
        a, b = [group["overall"][k]["balanced"] for k in ("initial", "candidate")]
        return (
            acceptable(group, gain=True) and a is not None and b is not None and b > a
        )

    first, new = proxy["initial"], proxy["revision"]
    main = first["all"]
    market = {
        "all": improves(main),
        "recent": improves(first["recent"]),
        "controls": all(
            main["overall"]["candidate"]["hits"] > c["hits"]
            for c in main["controls"].values()
        ),
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["net"] >= 0 for x in main["exclude_year"].values()),
        "revision": all(acceptable(new[k], gain=False) for k in ("all", "recent")),
    }
    sizes = {}
    for stage, group in proxy.items():
        full = group["size_all"]
        sizes[stage + "_all"] = improves(full)
        sizes[stage + "_recent"] = improves(group["size_recent"])
        sizes[stage + "_pivot"] = full["vs_pivot"]["net"] > 0
        sizes[stage + "_robust"] = bool(full["exclude_year"]) and all(
            x["net"] > 0
            for key in ("exclude_year", "exclude_city")
            for x in full[key].values()
        )
        sizes[stage + "_blocks"] = bool(full["intervals"]) and all(
            part["initial_hits_pp"][0] > 0 for part in full["intervals"].values()
        )
    return {
        "market_checks": market,
        "size_checks": sizes,
        "retain_market": all(market.values()),
        "retain_sizes": all(sizes.values()),
    }
