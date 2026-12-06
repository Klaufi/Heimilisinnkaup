"""Behavior of transaction-ready shopping mutations."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import sys
from pathlib import Path
from unittest import TestCase
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from core import _domain as domain

NOW = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)


class DomainTests(TestCase):
    def setUp(self):
        self.state = {
            "products": {},
            "categories": {},
            "stores": {"market": {"id": "market"}},
            "batches": {},
            "settings": {},
        }
        self.category = self.apply("category_save", {"name": "Supplies"})

    def apply(self, action, data, at=NOW, actor="member"):
        result = domain.mutate(self.state, action, data, actor, at)
        domain.validate(self.state)
        return result

    def add_product(self, name, **fields):
        return self.apply("product_save", {"category": self.category["id"], "name": name, **fields})

    def product(self, reference):
        return self.state["products"][reference["id"]]

    def test_batch_purchase_uses_snapshot_and_undo_is_atomic(self):
        first = self.apply("request", self.add_product("Soap"))
        second = self.apply("temporary", {"name": "Newsprint", "quantity": 2, "note": "Bring bag"})
        third = self.apply("request", self.add_product("Batteries"))
        originals = {item["id"]: deepcopy(self.product(item)) for item in (first, second, third)}

        batch = self.apply("purchase_all", {"items": [first, second], "store": "market"}, actor="buyer")
        self.assertEqual(self.product(third), originals[third["id"]])
        for item in (first, second):
            self.assertIsNone(self.product(item)["request"])
            self.assertEqual(self.product(item)["history"][-1]["actor"], "buyer")
            self.assertEqual(self.product(item)["history"][-1]["product_id"], item["id"])
        self.assertTrue(self.product(second)["archived"])

        self.apply("undo_batch", {"batch_id": batch["batch_id"]}, NOW + timedelta(hours=24))
        for item in (first, second):
            self.assertEqual(self.product(item)["request"], originals[item["id"]]["request"])
            self.assertEqual(self.product(item)["history"], originals[item["id"]]["history"])
            self.assertFalse(self.product(item)["archived"])

    def test_stale_batch_leaves_all_items_untouched(self):
        first = self.apply("request", self.add_product("Soap"))
        second = self.apply("request", self.add_product("Batteries"))
        self.apply("edit_request", {**second, "note": "AA"})
        before = deepcopy(self.state)
        with self.assertRaises(domain.Conflict):
            self.apply("purchase_all", {"items": [first, second]})
        self.assertEqual(self.state, before)
        with self.assertRaises(ValueError):
            self.apply("purchase_all", {"items": [first, first]})
        self.assertEqual(self.state, before)

    def test_batch_undo_rejects_a_newer_request_without_restoring_others(self):
        first = self.apply("request", self.add_product("Soap"))
        second = self.apply("request", self.add_product("Batteries"))
        batch = self.apply("purchase_all", {"items": [first, second]})
        purchased_second = batch["items"][1]
        self.apply("request", {"id": purchased_second["id"], "revision": purchased_second["revision"]}, actor="new-member")
        before = deepcopy(self.state)
        with self.assertRaises(domain.Conflict):
            self.apply("undo_batch", {"batch_id": batch["batch_id"]})
        self.assertEqual(self.state, before)

    def test_renaming_and_moving_preserve_identity_and_undo_baseline(self):
        initial = self.apply("request", self.add_product("Soap", unit="pack"), actor="requester")
        original_request = deepcopy(self.product(initial)["request"])
        bought = self.apply("purchase", initial, actor="buyer")
        renamed = self.apply("product_save", {
            "id": bought["id"], "revision": bought["revision"], "name": "Unscented soap",
        })
        destination = self.apply("category_save", {"name": "Bathroom"})
        self.apply("category_archive", {**self.category, "category": destination["id"]})
        moved = self.product(renamed)
        self.apply("undo", {"id": moved["id"], "revision": moved["revision"], "purchase_id": bought["purchase_id"]})
        self.assertEqual(self.product(initial)["id"], initial["id"])
        self.assertEqual(self.product(initial)["name"], "Unscented soap")
        self.assertEqual(self.product(initial)["unit"], "pack")
        self.assertEqual(self.product(initial)["category"], destination["id"])
        self.assertEqual(self.product(initial)["request"], original_request)

    def test_unit_edits_preserve_prior_requests_purchases_and_undo(self):
        product = self.add_product("Soap", unit="pack")
        active = self.apply("request", {**product, "quantity": 2})
        renamed_unit = self.apply("product_save", {**active, "unit": "bar"})
        self.assertEqual(self.product(active)["request"]["unit"], "pack")

        bought = self.apply("purchase", renamed_unit)
        self.assertEqual(self.product(bought)["history"][-1]["unit"], "pack")
        restored = self.apply("undo", bought)
        self.assertEqual(self.product(restored)["request"]["unit"], "pack")
        self.assertEqual(self.product(restored)["unit"], "bar")

        canceled = self.apply("cancel", restored)
        fresh = self.apply("request", canceled)
        self.assertEqual(self.product(fresh)["request"]["unit"], "bar")

    def test_stale_and_unauthenticated_input_is_rejected(self):
        product = self.add_product("Soap", default_quantity=2, preferred_stores=["market"])
        for data in (
            {**product, "quantity": True},
            {**product, "quantity": None},
            {**product, "quantity": 0},
            {**product, "actor": "untrusted"},
            {**product, "stores": ["unknown-store"]},
            {**product, "note": "X\x00Y"},
        ):
            with self.assertRaises(ValueError):
                self.apply("request", data)
        with self.assertRaises(ValueError):
            self.apply("request", product, actor=None)
        requested = self.apply("request", product)
        self.assertEqual(self.product(requested)["request"]["quantity"], 2)
        self.assertEqual(self.product(requested)["request"]["stores"], ["market"])
        with self.assertRaises(domain.Conflict):
            self.apply("purchase", product)
        with self.assertRaises(domain.Conflict):
            self.apply("product_archive", requested)

    def test_imported_request_and_purchase_unknowns_remain_unknown(self):
        product = self.add_product("Soap")
        current = self.product(product)
        current["request"] = {
            "id": "legacy-request", "actor": None, "at": None, "quantity": None, "note": "", "stores": [],
        }
        current["history"] = [{
            "id": "legacy-history", "product_id": product["id"], "at": "2026-11-14",
            "actor": None, "store": None, "quantity": None, "request": None,
        }]
        domain.validate(self.state)
        edited = self.apply("edit_request", {**product, "note": "Any kind"})
        bought = self.apply("purchase", edited)
        self.assertIsNone(self.product(bought)["history"][-1]["quantity"])
        self.assertIsNone(self.product(bought)["history"][-1]["unit"])
        self.assertEqual(self.product(bought)["history"][-1]["request"]["note"], "Any kind")
        self.assertEqual(self.product(bought)["history"][0]["at"], "2026-11-14")

    def test_hints_use_distinct_home_assistant_dates(self):
        product = self.add_product("Paper")
        for purchase_at in (
            datetime(2026, 10, 10, 22, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 10, 23, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 20, 22, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 30, 22, 0, tzinfo=timezone.utc),
            datetime(2026, 11, 9, 22, 0, tzinfo=timezone.utc),
        ):
            current = self.product(product)
            active = self.apply("request", {"id": current["id"], "revision": current["revision"]}, purchase_at)
            self.apply("purchase", active, purchase_at)
        home_now = datetime(2026, 11, 19, 10, tzinfo=ZoneInfo("Europe/Helsinki"))
        stats = domain.hints(self.state, home_now)[product["id"]]
        self.assertEqual(stats["average_days"], 10)
        self.assertEqual(stats["next_purchase"], "2026-11-20")
        self.assertEqual(stats["days_since"], 9)
        self.assertTrue(stats["check_stock"])
        self.assertEqual(stats["last_purchase"], "2026-11-09T22:00:00+00:00")
        self.state["settings"]["hints_enabled"] = False
        self.assertFalse(domain.hints(self.state, home_now)[product["id"]]["check_stock"])

    def test_undo_window_uses_elapsed_utc_time_across_dst(self):
        local_zone = ZoneInfo("Europe/London")
        bought_at = datetime(2026, 3, 28, 12, tzinfo=local_zone)
        active = self.apply("request", self.add_product("Soap"), bought_at)
        bought = self.apply("purchase", active, bought_at)
        undo_at = datetime(2026, 3, 29, 13, tzinfo=local_zone)
        self.apply("undo", bought, undo_at)
        self.assertIsNotNone(self.product(bought)["request"])

    def test_retention_change_keeps_action_and_trims_undo_baseline(self):
        product = self.add_product("Soap")
        for offset in (0, 1, 2):
            now = NOW + timedelta(days=offset)
            active = self.apply("request", {"id": product["id"], "revision": self.product(product)["revision"]}, now)
            bought = self.apply("purchase", active, now)
        self.state["settings"]["history_limit"] = 1
        domain.prune_history(self.state)
        domain.validate(self.state)
        current = self.product(product)
        self.assertEqual(len(current["history"]), 1)
        self.assertEqual(len(current["undo"]["history"]), 1)
        self.apply("undo", {**bought, "revision": current["revision"]}, now)
        self.assertEqual(self.product(product)["history"][0]["at"], (NOW + timedelta(days=1)).isoformat())

    def test_seed_is_optional_idempotent_and_language_aware(self):
        self.assertFalse(self.state["products"])
        self.assertEqual(self.apply("seed", {"language": "en"}, actor=None)["created"], 16)
        self.assertEqual(self.apply("seed", {"language": "en"})["created"], 0)
        self.assertIn("Toilet paper", {item["name"] for item in self.state["products"].values()})
