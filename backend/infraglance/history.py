"""The daily history: how many resources each account had, kept after the snapshot they came from is replaced.

AWS only answers for now: nothing in its APIs says how many resources there were last week, or how many of them
were tagged. So a few numbers per account are kept per day, and the names of what appeared and went away."""

from collections import Counter
from datetime import date

from infraglance.models import Change, Day, Resource

KEEP_DAYS = 90


def known(resources: list[Resource]) -> dict[str, Change]:
    """What there is, in the form one day is compared with the next."""
    return {r.id: Change(id=r.id, type=r.type, name=r.name) for r in resources}


def summarise(day: date, account: str, resources: list[Resource], before: dict[str, Change] | None) -> Day:
    """One account's day. `before` is what was there on the day recorded last; None = this is the first day,
    so nothing counts as added."""
    now = known(resources)
    return Day(
        day=day,
        account=account,
        resources=len(resources),
        untagged=sum(r.group is None for r in resources),
        by_type=dict(sorted(Counter(r.type for r in resources).items())),
        by_health=dict(sorted(Counter(r.health for r in resources).items())),
        added=[] if before is None else _sorted(c for id_, c in now.items() if id_ not in before),
        removed=[] if before is None else _sorted(c for id_, c in before.items() if id_ not in now),
    )


def _sorted(changes) -> list[Change]:
    return sorted(changes, key=lambda c: (c.type, c.name, c.id))
