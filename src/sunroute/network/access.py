"""Snapshot access rules with explicit unknowns and caller-supplied holidays.

Policy v1: PH/EPH rules override ordinary day rules on those days. Numeric times
are HHMM, intervals are half-open, and an end of 2359 means end of that day.
These are declared interpretation policies, not measured facility availability.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math

from ..contracts import ContractError, aware_utc

HK_TIME = timezone(timedelta(hours=8))
DAY_CODES = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN", "ED", "WD", "WE", "PH", "EPH"}


@dataclass(frozen=True)
class HolidayCalendar:
    """Complete public-holiday dates for an explicit inclusive coverage window.

    The caller must decide the source's meaning of PH (including Sundays, if
    applicable). Outside the window is unknown, never implicitly nonholiday.
    """
    holidays: frozenset[date]
    first_day: date
    last_day: date

    def __post_init__(self):
        if type(self.first_day) is not date or type(self.last_day) is not date or any(type(d) is not date for d in self.holidays):
            raise ContractError("holiday calendar requires date values")
        object.__setattr__(self,"holidays",frozenset(self.holidays))
        if self.first_day > self.last_day or any(not self.first_day <= d <= self.last_day for d in self.holidays):
            raise ContractError("invalid holiday calendar coverage")

    def contains(self, day: date) -> bool | None:
        return day in self.holidays if self.first_day <= day <= self.last_day else None


@dataclass(frozen=True)
class AccessDecision:
    status: str  # open / closed / unknown
    reason: str
    access_time_id: int | None = None


def integer_id(value) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value != int(value) or value <= 0:
        raise ContractError("access reference must be a positive integer")
    return int(value)


def minute(value, *, end=False) -> int:
    if isinstance(value, str):
        if ":" in value:
            pieces = value.split(":")
            if len(pieces) != 2 or not all(p.isdigit() for p in pieces) or len(pieces[1]) != 2:
                raise ContractError("invalid HH:MM time")
            value = int(pieces[0])*100 + int(pieces[1])
        elif value.isdigit():
            value = int(value)
        else:
            raise ContractError("invalid HHMM time")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value != int(value):
        raise ContractError("time must be an integer HHMM value")
    value = int(value)
    if end and value in {2359, 2400}:
        return 1440
    hours, minutes = divmod(value, 100)
    if not 0 <= hours < 24 or not 0 <= minutes < 60:
        raise ContractError("time is outside HHMM range")
    return hours*60 + minutes


@dataclass(frozen=True)
class Window:
    day_code: str
    start: int
    end: int


class AccessRules:
    def __init__(self, tables: dict[str, list[dict]]):
        self.headers = {}
        self.windows: dict[int, list[Window]] = {}
        self.invalid: dict[int, str] = {}
        for row in tables.get("AccessTime", []):
            aid = integer_id(row.get("AccessTimeID"))
            if aid in self.headers:
                self.invalid[aid] = "duplicate_access_header"
            self.headers[aid] = row.get("AccessTimeType")
            if not isinstance(self.headers[aid],str) or self.headers[aid] not in {"OPEN", "CLOSE"}:
                self.invalid[aid] = "unknown_access_type"
        for row in tables.get("AccessTimeDetails", []):
            aid = integer_id(row.get("AccessTimeID"))
            try:
                code = row.get("DayCode")
                if not isinstance(code,str) or code not in DAY_CODES:
                    raise ContractError("unknown_day_code")
                window = Window(code, minute(row.get("FromTime")), minute(row.get("ToTime"), end=True))
                if window.start == window.end:
                    raise ContractError("equal_times_are_ambiguous")
                if window not in self.windows.setdefault(aid, []):
                    self.windows[aid].append(window)
            except ContractError as error:
                self.invalid[aid] = f"invalid_access_window:{error}"

    def _day_windows(self, aid: int, day: date, calendar: HolidayCalendar | None) -> list[Window] | None:
        windows = self.windows[aid]
        codes = {w.day_code for w in windows}
        for special, relevant in [("PH", day), ("EPH", day+timedelta(days=1))]:
            if special not in codes:
                continue
            value = calendar.contains(relevant) if calendar else None
            if value is None:
                return None
            if value:
                return [w for w in windows if w.day_code == special]
        weekday = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"][day.weekday()]
        return [w for w in windows if w.day_code in {"ED", weekday}
                or w.day_code == "WD" and day.weekday() < 5
                or w.day_code == "WE" and day.weekday() >= 5]

    def for_route(self, attributes: dict, when: datetime, calendar: HolidayCalendar | None = None) -> AccessDecision:
        aware_utc(when)
        enabled = attributes.get("Enabled")
        if enabled == 2 and not isinstance(enabled, bool):
            return AccessDecision("closed", "route_disabled")
        if enabled != 1 or isinstance(enabled, bool):
            return AccessDecision("unknown", "unknown_enabled_status")
        raw = attributes.get("AccessTimeID")
        if raw is None:
            return AccessDecision("open", "no_declared_access_rule")
        aid = integer_id(raw)
        if aid not in self.headers:
            return AccessDecision("unknown", "access_header_missing", aid)
        if aid in self.invalid:
            return AccessDecision("unknown", self.invalid[aid], aid)
        if not self.windows.get(aid):
            return AccessDecision("unknown", "access_details_missing", aid)
        local = when.astimezone(HK_TIME)
        if local.year < 1980:
            return AccessDecision("unknown", "historical_hk_timezone_unsupported", aid)
        day = local.date()
        now = local.hour*60 + local.minute + local.second/60 + local.microsecond/60_000_000
        today = self._day_windows(aid, day, calendar)
        previous = self._day_windows(aid, day-timedelta(days=1), calendar)
        # Today matters always; yesterday only matters if an overnight interval
        # can carry into today's clock time. Avoid requiring an unused calendar.
        matched = False
        uncertain = today is None
        if today is not None:
            matched = any(w.start <= now < w.end if w.start < w.end else now >= w.start for w in today)
        if not matched:
            if previous is None:
                uncertain |= any(w.start > w.end and now < w.end for w in self.windows[aid])
            else:
                matched = any(w.start > w.end and now < w.end for w in previous)
        if uncertain:
            return AccessDecision("unknown", "holiday_calendar_required", aid)
        opened = matched if self.headers[aid] == "OPEN" else not matched
        return AccessDecision("open" if opened else "closed", "declared_schedule", aid)
