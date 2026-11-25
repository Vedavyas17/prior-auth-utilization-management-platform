"""Injectable clock so date rules ("not in the past") are testable and timezone-correct."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


class Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def today_in(self, tz_name: str) -> date:
        """Calendar date right now in the given IANA zone (a Honolulu office's 'today' is not UTC's)."""
        return self.now().astimezone(ZoneInfo(tz_name)).date()
