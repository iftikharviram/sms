"""Display formatting shared by every PDF, report and label the backend renders.

The school runs on Pakistan wall-clock time - Python, Postgres and the frontend
all agree on Asia/Karachi - so these helpers pin the zone explicitly instead of
inheriting whatever the host machine happens to be set to. Dates read
DD/MM/YYYY and clocks read 12-hour AM/PM, matching `formatDate()` / `formatTime()`
in the frontend, so a challan in the UI and the same challan as a PDF never
disagree about the day.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

PK_TZ = ZoneInfo("Asia/Karachi")


def display_date(value: date | datetime | None) -> str:
    """DD/MM/YYYY - `05/12/2026`. Empty string for a missing date.

    A bare `date` carries no zone to convert, so it is formatted as the calendar
    day it already is; an aware `datetime` is moved to Pakistan first, which is
    what makes a 23:30 UTC stamp print as the next day here.
    """
    if value is None:
        return ""
    if isinstance(value, datetime) and value.tzinfo is not None:
        value = value.astimezone(PK_TZ)
    return value.strftime("%d/%m/%Y")


def display_datetime(value: datetime | None) -> str:
    """DD/MM/YYYY plus a 12-hour clock - `05/12/2026, 03:30 PM`."""
    if value is None:
        return ""
    if value.tzinfo is None:
        # Naive stamps come from `datetime.now()`, which is already local/PKT
        # on this host; attaching the zone makes that assumption explicit.
        value = value.replace(tzinfo=PK_TZ)
    else:
        value = value.astimezone(PK_TZ)
    return value.strftime("%d/%m/%Y, %I:%M %p")


def now_pk() -> datetime:
    """The current instant in Pakistan wall-clock time."""
    return datetime.now(PK_TZ)
