"""Transfer format tests independent of any live Home Assistant deployment."""

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from importlib.util import find_spec
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from custom_components.heimilisinnkaup import domain, sessions, stores, transfer
from custom_components.heimilisinnkaup.const import DEFAULT_SETTINGS


NOW = datetime(2026, 11, 1, 15, 0, tzinfo=timezone.utc)
UTC = ZoneInfo("UTC")


def blank_state():
    return {
        "revision": 0,
        "settings": deepcopy(DEFAULT_SETTINGS),
        **{key: {} for key in (
            "categories", "products", "stores", "members", "batches",
            "sessions", "visits", "legacy_migrations",
        )},
    }


def product_state():
    state = blank_state()
    category = domain.mutate(state, "category_save", {"name": "Bathroom"}, None, NOW)
    product = domain.mutate(state, "product_save", {
        "name": "Sápa", "category": category["id"], "unit": "stk.",
    }, None, NOW)
    return state, product["id"]


def validate_state(state):
    domain.validate(state)
    sessions.validate(state)
    stores.validate(state)
    transfer.validate(state)


class FormatTests(unittest.TestCase):
    def test_catalog_round_trip_preserves_existing_active_request(self):
        source, product_id = product_state()
        target = deepcopy(source)
        domain.mutate(source, "product_save", {
            "id": product_id, "revision": 0, "name": "Handsápa",
        }, None, NOW)
        domain.mutate(target, "request", {"id": product_id, "revision": 0}, "reader", NOW)
        request_before = deepcopy(target["products"][product_id]["request"])

        scope, document = transfer.load(transfer.dump(source, "catalog"))
        transfer.apply_document(target, scope, document)
        validate_state(target)

        self.assertEqual(target["products"][product_id]["name"], "Handsápa")
        self.assertEqual(target["products"][product_id]["request"], request_before)
        self.assertEqual(target["products"][product_id]["revision"], 2)
        self.assertNotIn("request", document["products"][product_id])

    def test_history_restores_fixed_and_temporary_purchases(self):
        source, product_id = product_state()
        target = deepcopy(source)
        product = domain.mutate(source, "request", {"id": product_id, "revision": 0}, "buyer", NOW)
        domain.mutate(source, "purchase", product, "buyer", NOW)
        temp = domain.mutate(source, "temporary", {"name": "Mjólk", "quantity": 2}, "buyer", NOW)
        domain.mutate(source, "purchase", temp, "buyer", NOW)

        scope, document = transfer.load(transfer.dump(source, "history"))
        summary = transfer.apply_document(target, scope, document)
        validate_state(target)

        self.assertEqual(summary["purchases"], 2)
        self.assertEqual(target["products"][product_id]["history"], source["products"][product_id]["history"])
        self.assertEqual(target["products"][temp["id"]]["history"], source["products"][temp["id"]]["history"])
        self.assertTrue(target["products"][temp["id"]]["archived"])
        self.assertIsNone(target["products"][temp["id"]]["request"])

    def test_full_backup_keeps_undo_but_rejects_stale_product_revisions(self):
        source, product_id = product_state()
        request = domain.mutate(source, "request", {"id": product_id, "revision": 0}, "reader", NOW)
        purchase = domain.mutate(source, "purchase", request, "buyer", NOW)
        current = deepcopy(source)
        domain.mutate(current, "product_save", {
            "id": product_id, "revision": purchase["revision"], "name": "Renamed",
        }, None, NOW)

        scope, document = transfer.load(transfer.dump(source, "backup"))
        transfer.apply_document(current, scope, document)
        validate_state(current)
        restored = current["products"][product_id]
        self.assertEqual(restored["name"], source["products"][product_id]["name"])
        self.assertEqual(restored["undo"]["revision"], restored["revision"])
        self.assertGreater(restored["revision"], purchase["revision"] + 1)
        domain.mutate(current, "undo", {
            "id": product_id, "revision": restored["revision"], "purchase_id": purchase["purchase_id"],
        }, "buyer", NOW)
        self.assertEqual(current["products"][product_id]["request"]["actor"], "reader")

    def test_yaml_format_rejects_duplicate_keys_aliases_code_and_unknown_version(self):
        source = transfer.dump(blank_state(), "settings")
        malformed = [
            source + "scope: settings\n",
            source.replace("scope: settings", "scope: !!python/object/apply:os.getcwd []"),
            source.replace("version: 1", "version: 2"),
            source.replace("version: 1", "version: true"),
            source.replace("  stores: {}", "  stores: &s {}").replace("  members: {}", "  members: *s"),
            'x: ' + '[' * 40 + '1' + ']' * 40,
            source.replace("scope: settings", "scope: .nan"),
        ]
        for document in malformed:
            with self.subTest(document=document[:60]), self.assertRaises(ValueError):
                transfer.load(document)

    def test_imported_recipients_need_confirmation_on_a_new_home(self):
        source = blank_state()
        recipient = {"kind": "action", "id": "notify.mobile_app_sample", "confirmed": True, "binding": "local-device"}
        member = {
            "id": "test-member", "name": "Fictional member", "person": "person.example",
            "user_id": "demo-user", "mode": "manual", "recipients": [recipient], "revision": 0,
        }
        source["members"][member["id"]] = member
        source["settings"]["notifications_enabled"] = True
        target = blank_state()

        scope, document = transfer.load(transfer.dump(source, "settings"))
        transfer.apply_document(target, scope, document)
        validate_state(target)
        restored = target["members"][member["id"]]["recipients"][0]
        self.assertFalse(restored["confirmed"])
        self.assertNotIn("binding", restored)
        self.assertFalse(target["settings"]["notifications_enabled"])
        self.assertTrue(recipient["confirmed"])


class LegacyTests(unittest.TestCase):
    def test_import_preserves_dates_and_unknowns_and_is_idempotent(self):
        state, product_id = product_state()
        items = transfer._normalize_legacy_items("todo.demo", [
            {
                "uid": "existing", "summary": "Sápa", "status": "needs_action",
                "description": "Síðast keypt: 2026-10-04\nOfnæmisprófuð",
            },
            {
                "uid": "new", "summary": "Tannkrem", "status": "completed",
                "description": "Last purchase: 9.10.2026",
            },
            {"uid": "no-date", "summary": "Brauð", "status": "completed"},
        ])

        counts, warnings, _ = transfer.import_legacy(state, "todo.demo", items, "is", UTC)
        validate_state(state)
        product = state["products"][product_id]
        self.assertEqual(counts["products"], 2)
        self.assertEqual(counts["requests"], 1)
        self.assertEqual(counts["purchases"], 2)
        self.assertIn("unknown_purchase_date", warnings)
        self.assertEqual(product["history"][0]["at"], "2026-10-04")
        self.assertIsNone(product["history"][0]["quantity"])
        self.assertIsNone(product["history"][0]["actor"])
        self.assertIsNone(product["request"]["actor"])
        self.assertIsNone(product["request"]["quantity"])
        self.assertIsNone(product["request"]["at"])
        self.assertEqual(product["request"]["note"], "Ofnæmisprófuð")
        original = deepcopy(state)

        counts, _, _ = transfer.import_legacy(state, "todo.demo", items, "is", UTC)
        self.assertEqual(counts["already_imported"], 3)
        self.assertEqual(state, original)

    def test_stale_old_todo_cannot_reinstate_a_newly_purchased_request(self):
        state, product_id = product_state()
        items = transfer._normalize_legacy_items("todo.demo", [
            {"uid": "same", "summary": "Sápa", "status": "needs_action"},
        ])
        transfer.import_legacy(state, "todo.demo", items, "en", UTC)
        current = state["products"][product_id]
        domain.mutate(state, "purchase", {"id": product_id, "revision": current["revision"]}, "buyer", NOW)
        original = deepcopy(state)

        transfer.import_legacy(state, "todo.demo", items, "en", UTC)
        self.assertEqual(state, original)

    def test_import_does_not_overwrite_a_newer_active_request(self):
        state, product_id = product_state()
        request = domain.mutate(state, "request", {"id": product_id, "revision": 0}, "reader", NOW)
        items = transfer._normalize_legacy_items("todo.demo", [
            {
                "uid": "same", "summary": "Sápa", "status": "needs_action",
                "description": "last_purchased: 2026-10-05",
            },
        ])
        _, warnings, _ = transfer.import_legacy(state, "todo.demo", items, "en", UTC)
        self.assertEqual(state["products"][product_id]["request"]["actor"], "reader")
        self.assertGreater(state["products"][product_id]["revision"], request["revision"])
        self.assertIn("existing_request_preserved", warnings)


class FakeServices:
    def __init__(self):
        self.items = [{"uid": "one", "summary": "Dish soap", "status": "needs_action"}]
        self.calls = []

    def has_service(self, domain_name, service):
        return (domain_name, service) == ("todo", "get_items")

    async def async_call(self, domain_name, service, data, *, blocking, return_response):
        self.calls.append((domain_name, service, data, blocking, return_response))
        return {data["entity_id"]: {"items": self.items}}


class FakeRuntime:
    def __init__(self):
        self.state = blank_state()
        self.hass = SimpleNamespace(
            services=FakeServices(),
            config=SimpleNamespace(language="en", time_zone="UTC"),
            async_add_executor_job=asyncio.to_thread,
        )

    async def transact(self, callback, *, expected_revision):
        if self.state["revision"] != expected_revision:
            raise domain.Conflict("stale")
        copy = deepcopy(self.state)
        result = callback(copy)
        validate_state(copy)
        if copy != self.state:
            copy["revision"] += 1
            self.state = copy
        return result


@unittest.skipUnless(find_spec("homeassistant"), "Transfer API tests require Home Assistant")
class QueryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.runtime = FakeRuntime()
        self.transfer = transfer.Transfer(self.runtime)

    async def test_legacy_preview_and_apply_verify_source_changed(self):
        preview = await self.transfer.query("legacy_preview", {"entity_id": "todo.demo"})
        self.assertEqual(preview["summary"]["requests"], 1)
        self.assertIn("scope: backup", preview["backup"])
        self.assertEqual(self.runtime.state["products"], {})
        self.assertEqual(self.runtime.hass.services.calls[0], (
            "todo", "get_items", {"entity_id": "todo.demo", "status": ["needs_action", "completed"]}, True, True,
        ))
        confirmation = {
            "entity_id": "todo.demo", "revision": preview["revision"], "digest": preview["digest"], "confirmed": True,
        }
        self.runtime.hass.services.items[0]["description"] = "changed"
        with self.assertRaises(domain.Conflict):
            await self.transfer.apply("legacy_apply", confirmation)
        self.assertEqual(self.runtime.state["products"], {})
        del self.runtime.hass.services.items[0]["description"]
        result = await self.transfer.apply("legacy_apply", confirmation)
        self.assertEqual(result["summary"]["requests"], 1)
        self.assertEqual(len(self.runtime.state["products"]), 1)
        self.assertIn("products: {}", result["backup"])

    async def test_document_apply_needs_confirmation_revision_and_exact_text(self):
        source, product_id = product_state()
        yaml_text = transfer.dump(source, "catalog")
        preview = await self.transfer.query("transfer_preview", {"text": yaml_text})
        confirmation = {
            "text": yaml_text, "revision": preview["revision"], "digest": preview["digest"], "confirmed": True,
        }
        with self.assertRaises(ValueError):
            await self.transfer.apply("transfer_apply", confirmation | {"confirmed": False})
        with self.assertRaises(domain.Conflict):
            await self.transfer.apply("transfer_apply", confirmation | {"text": yaml_text + "\n"})

        from homeassistant.exceptions import Unauthorized

        with self.assertRaises(Unauthorized):
            await self.transfer.apply("transfer_apply", confirmation, authorize=lambda _state: False)
        self.assertEqual(self.runtime.state["products"], {})
        result = await self.transfer.apply("transfer_apply", confirmation)
        self.assertEqual(result["summary"]["products"], 1)
        self.assertIn(product_id, self.runtime.state["products"])
        with self.assertRaises(domain.Conflict):
            await self.transfer.apply("transfer_apply", confirmation)

    async def test_preview_rejects_malformed_member_ids_without_mutating(self):
        state = blank_state()
        state["members"]["example"] = {
            "id": "example", "name": "Example", "person": None, "user_id": [],
            "mode": "off", "recipients": [], "revision": 0,
        }
        original = deepcopy(self.runtime.state)
        with self.assertRaises(ValueError):
            await self.transfer.query("transfer_preview", {"text": transfer.dump(state, "settings")})
        self.assertEqual(self.runtime.state, original)

    async def test_settings_import_honors_retention_and_preserves_undo(self):
        state, product_id = product_state()
        for _ in range(3):
            revision = state["products"][product_id]["revision"]
            active = domain.mutate(state, "request", {"id": product_id, "revision": revision}, "buyer", NOW)
            purchase = domain.mutate(state, "purchase", active, "buyer", NOW)
        self.runtime.state = state
        replacement = deepcopy(state)
        replacement["settings"]["history_limit"] = 1
        yaml_text = transfer.dump(replacement, "settings")
        preview = await self.transfer.query("transfer_preview", {"text": yaml_text})
        await self.transfer.apply("transfer_apply", {
            "text": yaml_text, "revision": preview["revision"], "digest": preview["digest"], "confirmed": True,
        })

        restored = self.runtime.state["products"][product_id]
        self.assertEqual(len(restored["history"]), 1)
        self.assertEqual(restored["history"][0]["id"], purchase["purchase_id"])
        self.assertEqual(restored["undo"]["revision"], restored["revision"])
        self.assertEqual(len(restored["undo"]["history"]), 1)


def test_old_settings_export_defaults_catalog_to_off():
    state = blank_state()
    state["settings"].pop("store_catalog_enabled")
    scope, data = transfer.load(transfer.dump(state, "settings"))
    assert scope == "settings"
    assert data["settings"]["store_catalog_enabled"] is False
