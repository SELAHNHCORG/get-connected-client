"""The date arithmetic behind ``galaxy hours update``.

``PUT /hours/{id}`` saves ``hour_date_start`` and ``hour_date_end`` as sent
and never recalculates the end, so the client has to. Everything here is pure
and uses only the standard library.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

#: A date, optionally with a time to the minute or second, and no offset.
#: Spelled out so every Python version accepts the same forms.
_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}([ T]([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?)?", re.ASCII
)


def parse_time(value: Any) -> datetime | None:
    """*value* as a naive datetime, or None when it is not an accepted form.

    A date alone means midnight. A timezone offset (or ``Z``) is not accepted.
    """
    if not isinstance(value, str) or not _TIME.fullmatch(value.strip()):
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:  # month 13 and the like
        return None


def format_time(value: datetime) -> str:
    """*value* as ``YYYY-MM-DD HH:MM:SS``, the form the API reads back."""
    return value.isoformat(sep=" ", timespec="seconds")


def _parse_hours(value: Any) -> Decimal | None:
    try:
        hours = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return hours if hours.is_finite() else None


def _differs(parse: Callable[[Any], Any], new: Any, old: Any) -> bool:
    """True unless *new* and *old* mean the same; unparseable ones as written."""
    parsed_new, parsed_old = parse(new), parse(old)
    if parsed_new is None or parsed_old is None:
        return new != old
    return parsed_new != parsed_old


def _shifted(begins: datetime, span: timedelta) -> str | None:
    try:
        return format_time(begins + span)
    except OverflowError:
        return None


def _after_hours(begins: datetime | None, hours: Any) -> str | None:
    length = _parse_hours(hours)
    if begins is None or length is None:
        return None
    try:
        span = timedelta(seconds=round(float(length) * 3600))
    except OverflowError:
        return None
    return _shifted(begins, span)


def merged_end(
    fields: dict[str, Any], start: Any, end: Any, hours: Any
) -> tuple[bool, str | None]:
    """The new end for *fields* laid over a record with *start*, *end*, *hours*.

    A change of the start alone moves the stored end by the same amount, so a
    record whose span differs from its hours (a break, say) keeps it; without
    a usable stored start and end it is start plus hours. A change of the
    hours makes it start plus hours.

    :return: whether the start or the hours really change, and the new end --
        None when nothing changes or it cannot be worked out.
    """
    new_start = fields.get("hour_date_start", start)
    new_hours = fields.get("hour_hours", hours)
    start_changes = "hour_date_start" in fields and _differs(
        parse_time, new_start, start
    )
    hours_change = "hour_hours" in fields and _differs(_parse_hours, new_hours, hours)
    if not (start_changes or hours_change):
        return False, None
    begins = parse_time(new_start)
    if begins is not None and not hours_change:
        old_start, old_end = parse_time(start), parse_time(end)
        if old_start is not None and old_end is not None:
            return True, _shifted(begins, old_end - old_start)
    return True, _after_hours(begins, new_hours)


def replaced_end(fields: dict[str, Any]) -> str | None:
    """The end for a ``--replace`` body: start plus hours, when it has both."""
    return _after_hours(
        parse_time(fields.get("hour_date_start")), fields.get("hour_hours")
    )
