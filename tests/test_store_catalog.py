"""Contract tests for the opt-in store metadata projection."""

from datetime import datetime, timezone
import unittest

from custom_components.heimilisinnkaup.stores import automation_catalog, new_store


class StoreCatalogTest(unittest.TestCase):
    def test_only_enabled_linked_stores_and_no_private_fields(self):
        rows = {
            "active": new_store({
                "name": "Example market", "zone": "zone.example_market",
                "hours": {"mon": [["10:00", "20:00"]]},
            }, store_id="active"),
            "disabled": new_store({
                "name": "Disabled", "zone": "zone.disabled", "enabled": False,
            }, store_id="disabled"),
            "unlinked": new_store({"name": "Unlinked"}, store_id="unlinked"),
            "archived": new_store({
                "name": "Archived", "zone": "zone.archived", "enabled": False,
            }, store_id="archived"),
        }
        rows["archived"]["archived"] = True
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        result = automation_catalog(rows, now)
        self.assertEqual(len(result), 1)
        self.assertEqual(set(result[0]), {"id", "name", "zone", "enabled", "hours", "is_open"})
        self.assertEqual(result[0]["id"], "active")
        self.assertEqual(result[0]["zone"], "zone.example_market")
        self.assertTrue(result[0]["is_open"])
        self.assertFalse(automation_catalog(rows, now.replace(hour=20))[0]["is_open"])
        result[0]["hours"]["mon"].clear()
        self.assertEqual(rows["active"]["hours"]["mon"], [["10:00", "20:00"]])

    def test_weekly_schedule_applies_even_on_holidays_and_across_midnight(self):
        record = new_store({
            "name": "Late shop", "zone": "zone.late_shop",
            "hours": {"thu": [["22:00", "02:00"]]},
        }, store_id="late")
        records = {"late": record}
        # Friday Dec 25: no automatic holiday exception.
        now = datetime(2026, 12, 25, 1, 59, tzinfo=timezone.utc)
        self.assertTrue(automation_catalog(records, now)[0]["is_open"])
        self.assertFalse(automation_catalog(records, now.replace(hour=2, minute=0))[0]["is_open"])
        record["enabled"] = False
        self.assertEqual(automation_catalog(records, now), [])
