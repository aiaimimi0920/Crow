"""Prefer finishing started scan groups without starving old deep pages."""

from datetime import timedelta
from itertools import cycle

from sqlalchemy import case, func, select

from .models import CollectionSeedScanJob, CollectionSeedScanProgress

WAIT_PROTECTION_SECONDS = 1800
REGION_TAIL_LIMIT = 3


def region_closure_slots():
    # One bounded opportunity per four claim calls; a fresh worker starts on the normal lane.
    return cycle((False, False, False, True))


def near_region_priority():
    """Prefer the shortest clean regional tail without changing claim eligibility."""
    job, page = CollectionSeedScanJob, CollectionSeedScanProgress
    remaining = func.sum(case((page.status != "exhausted", 1), else_=0))
    # One shared aggregate for all ranks. A blocked or retrying sibling in
    # another category also keeps this region on the ordinary fair queue.
    clean = (page.status == "exhausted") | (
        page.status.in_(("pending", "in_progress")) & page.last_error.is_(None)
    )
    tails = (
        select(job.location_code, remaining.label("remaining"))
        .join(page, page.job_key == job.job_key)
        .where(
            job.status != "archived", job.location_code != "", page.status != "archived"
        )
        .group_by(job.location_code)
        .having(
            remaining.between(1, REGION_TAIL_LIMIT),
            func.count(page.progress_key) > remaining,
            func.min(case((clean, 1), else_=0)) == 1,
        )
        .cte("region_tails")
    )
    return case(
        *(
            (
                job.location_code.in_(
                    select(tails.c.location_code).where(tails.c.remaining == n)
                ),
                n,
            )
            for n in range(1, REGION_TAIL_LIMIT + 1)
        ),
        else_=REGION_TAIL_LIMIT + 1,
    )


def closure_groups():
    """Aggregate within a job, never mix ownership across source policies."""
    page = CollectionSeedScanProgress
    return (
        select(
            page.job_key.label("job_key"),
            func.max(
                case(
                    ((page.last_success_page > 0) | (page.status == "exhausted"), 1),
                    else_=0,
                )
            ).label("started"),
            func.sum(case((page.status != "exhausted", 1), else_=0)).label("remaining"),
        )
        .where(page.status != "archived")
        .group_by(page.job_key)
        .subquery()
    )


def closure_order(groups, now):
    page = CollectionSeedScanProgress
    # updated_at measures queue touch (including claims/failures), not success.
    touched = func.coalesce(page.updated_at, page.created_at, now)
    overdue = touched <= now - timedelta(seconds=WAIT_PROTECTION_SECONDS)
    return (
        case((overdue, 0), else_=1),
        case((overdue, touched), else_=now),
        case((groups.c.started > 0, 0), else_=1),
        case((groups.c.started > 0, groups.c.remaining), else_=0),
    )
