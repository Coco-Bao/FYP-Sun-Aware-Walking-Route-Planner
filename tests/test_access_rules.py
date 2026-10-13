"""Access behavior at boundaries, midnight, holidays and invalid source rules."""
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from sunroute.contracts import ContractError
from sunroute.network.access import AccessRules, HolidayCalendar

HK = timezone(timedelta(hours=8))


def rules(rows,kind="OPEN"):
    return AccessRules({"AccessTime":[{"AccessTimeID":1,"AccessTimeType":kind}],
        "AccessTimeDetails":[{"AccessTimeID":1,"DayCode":day,"FromTime":start,"ToTime":end} for day,start,end in rows]})


def when(text):
    return datetime.fromisoformat(text).replace(tzinfo=HK)


class AccessTests(unittest.TestCase):
    def decision(self,rule,stamp,calendar=None):
        return rule.for_route({"Enabled":1,"AccessTimeID":1},when(stamp),calendar).status

    def test_open_time_boundaries_are_half_open(self):
        r = rules([("ED",600,1900)])
        self.assertEqual(self.decision(r,"2026-10-13T06:00"),"open")
        self.assertEqual(self.decision(r,"2026-10-13T05:59:59"),"closed")
        self.assertEqual(self.decision(r,"2026-10-13T19:00"),"closed")

    def test_close_windows_invert_availability(self):
        r = rules([("ED",600,1900)],"CLOSE")
        self.assertEqual(self.decision(r,"2026-10-13T12:00"),"closed")
        self.assertEqual(self.decision(r,"2026-10-13T20:00"),"open")

    def test_full_day_2359_includes_last_minute(self):
        self.assertEqual(self.decision(rules([("ED",0,2359)]),"2026-10-13T23:59:59"),"open")

    def test_cross_midnight_uses_start_day(self):
        r = rules([("MON",2200,200)])
        self.assertEqual(self.decision(r,"2026-10-13T01:00"),"open")
        self.assertEqual(self.decision(r,"2026-10-13T02:00"),"closed")
        self.assertEqual(self.decision(r,"2026-10-14T01:00"),"closed")

    def test_multiple_windows_preserve_midday_closure(self):
        r = rules([("ED",800,1200),("ED",1400,1800)])
        self.assertEqual(self.decision(r,"2026-10-13T13:00"),"closed")
        self.assertEqual(self.decision(r,"2026-10-13T14:00"),"open")

    def test_weekday_and_weekend_codes(self):
        self.assertEqual(self.decision(rules([("WD",0,2359)]),"2026-10-17T12:00"),"closed")
        self.assertEqual(self.decision(rules([("WE",0,2359)]),"2026-10-17T12:00"),"open")

    def test_holiday_rules_require_a_calendar_and_override_weekdays(self):
        r = rules([("WD",800,2000),("PH",1000,1400)])
        calendar = HolidayCalendar(frozenset([date(2026,10,13)]),date(2026,10,1),date(2026,10,31))
        self.assertEqual(self.decision(r,"2026-10-13T09:00"),"unknown")
        self.assertEqual(self.decision(r,"2026-10-13T09:00",calendar),"closed")
        self.assertEqual(self.decision(r,"2026-10-13T12:00",calendar),"open")
        self.assertEqual(self.decision(r,"2026-10-14T09:00",calendar),"open")

    def test_holiday_eve_and_calendar_coverage(self):
        r = rules([("ED",800,2000),("EPH",1000,1400)])
        calendar = HolidayCalendar(frozenset([date(2026,10,14)]),date(2026,10,12),date(2026,10,14))
        self.assertEqual(self.decision(r,"2026-10-13T09:00",calendar),"closed")
        self.assertEqual(self.decision(r,"2026-10-14T12:00",calendar),"unknown")

    def test_no_rule_disabled_and_missing_details_remain_distinct(self):
        empty = AccessRules({})
        self.assertEqual(empty.for_route({"Enabled":1},when("2026-10-13T12:00")).status,"open")
        self.assertEqual(empty.for_route({"Enabled":2},when("2026-10-13T12:00")).status,"closed")
        self.assertEqual(empty.for_route({"Enabled":1,"AccessTimeID":99},when("2026-10-13T12:00")).status,"unknown")
        self.assertEqual(self.decision(rules([]),"2026-10-13T12:00"),"unknown")

    def test_malformed_and_equal_time_windows_do_not_become_open(self):
        for window in [("ED",600,600),("ED",900,1260),("MYSTERY",0,2359),(["ED"],0,2359)]:
            self.assertEqual(self.decision(rules([window]),"2026-10-13T12:00"),"unknown")

    def test_utc_and_local_time_are_equivalent(self):
        r = rules([("ED",600,1900)])
        self.assertEqual(r.for_route({"Enabled":1,"AccessTimeID":1},datetime.fromisoformat("2026-10-13T04:00:00+00:00")).status,"open")
        with self.assertRaises(ContractError):
            r.for_route({"Enabled":1},datetime(2026,10,13,12))

    def test_duplicate_headers_and_incomplete_calendar_are_unknown(self):
        r = AccessRules({"AccessTime":[{"AccessTimeID":1,"AccessTimeType":"OPEN"}]*2,
                        "AccessTimeDetails":[{"AccessTimeID":1,"DayCode":"ED","FromTime":0,"ToTime":2359}]})
        self.assertEqual(self.decision(r,"2026-10-13T12:00"),"unknown")
        calendar = HolidayCalendar(frozenset(),date(2026,10,1),date(2026,10,10))
        self.assertEqual(self.decision(rules([("PH",0,2359)]),"2026-10-13T12:00",calendar),"unknown")

    def test_holiday_overnight_carries_from_previous_start_day(self):
        calendar = HolidayCalendar(frozenset([date(2026,10,12)]),date(2026,10,1),date(2026,10,31))
        r = rules([("PH",2200,200)])
        self.assertEqual(self.decision(r,"2026-10-13T01:00",calendar),"open")
        self.assertEqual(self.decision(r,"2026-10-13T02:00",calendar),"closed")


if __name__ == "__main__":
    unittest.main()
