"""Weekly hours, catalog validation and safe Zone import behavior."""

from datetime import datetime, timezone
from itertools import combinations
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from custom_components.heimilisinnkaup import stores, zones


DRAFT = Path(__file__).resolve().parents[1] / "data_draft" / stores.CATALOG_FILENAME


def sample_row(store_id, name, longitude):
    return {
        "id": store_id,
        "name": name,
        "chain": "Test markets",
        "address": "1 Example Street",
        "municipality": "Akureyri",
        "region": "Akureyri",
        "weekly_hours": {day: {"from": "08:00", "to": "22:00"} for day in stores.DAYS},
        "latitude": 65,
        "longitude": longitude,
        "suggested_radius_m": 40,
        "source_url": "https://example.invalid/opening-hours",
        "status": "address_matched",
        "hms_match": {"id": 1},
    }


def sample_catalog():
    return {
        "schema_version": 1,
        "country": "IS",
        "status": "release_reviewed",
        "release_review": {
            "reviewed_at": "2026-12-06",
            "redistribution_evidence": "https://example.invalid/redistribution",
        },
        "coordinate_source": {
            "attribution": "Synthetic test dataset",
            "url": "https://example.invalid/coordinates",
            "sha256": "0" * 64,
        },
        "stores": [sample_row("test_store", "Test Store", -18.0)],
    }


def zone_state(entity_id, name, longitude, radius=40):
    return SimpleNamespace(
        entity_id=entity_id, state="0",
        attributes={"friendly_name": name, "latitude": 65, "longitude": longitude, "radius": radius},
    )


class HoursTest(unittest.TestCase):
    def test_every_weekday_boundaries_and_overnight(self):
        hours = {
            "mon": {"from": "08:00", "to": "00:00"},
            "wed": {"from": "22:00", "to": "02:00"},
            "fri": {"from": "07:30", "to": "23:59"},
            "sat": {"from": "00:00", "to": "24:00"},
            "sun": {"from": "22:00", "to": "01:00"},
        }
        record = {"enabled": True, "hours": stores.normalize_hours(hours)}
        self.assertEqual(record["hours"]["mon"], [["08:00", "24:00"]])
        self.assertEqual(record["hours"]["fri"], [["07:30", "23:59"]])
        for day, hour, minute, is_open in (
            (7, 0, 59, True), (7, 1, 0, False), (7, 7, 59, False),
            (7, 8, 0, True), (7, 23, 59, True), (8, 0, 0, False),
            (9, 21, 59, False), (9, 22, 0, True), (10, 1, 59, True),
            (10, 2, 0, False), (11, 7, 30, True), (11, 23, 59, False),
            (12, 0, 0, True), (12, 23, 59, True), (13, 21, 59, False),
            (13, 22, 0, True),
        ):
            with self.subTest(day=day, hour=hour, minute=minute):
                instant = datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)
                self.assertEqual(stores.store_open(record, instant), is_open)

    def test_bad_times_fail_closed(self):
        for hours in (
            {"mon": [["24:00", "08:00"]]},
            {"mon": [["08:00", "24:01"]]},
            {"mon": [["8:00", "22:00"]]},
            {"mon": [["08:00", "08:00"]]},
            {"mon": ["08:00", "22:00"]},
            {"2026-12-07": [["08:00", "22:00"]]},
        ):
            with self.subTest(hours=hours):
                instant = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)
                self.assertFalse(stores.store_open({"enabled": True, "hours": hours}, instant))
                with self.assertRaises(ValueError):
                    stores.normalize_hours(hours)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.catalog_path = Path(directory.name) / "catalog.json"

    def read(self, document):
        self.catalog_path.write_text(json.dumps(document), encoding="utf-8")
        return stores.load_catalog(self.catalog_path)

    def test_release_review_and_data_validation(self):
        document = sample_catalog()
        self.assertEqual(list(self.read(document)["records"]), ["test_store"])
        document["stores"][0]["status"] = "user_confirmed_location"
        document["stores"][0]["location_confirmation"] = {"redistribution_source_verified": False}
        with self.assertRaisesRegex(ValueError, "unverified redistribution"):
            self.read(document)
        document["stores"][0]["location_confirmation"] = {"redistribution_source_verified": True}
        with self.assertRaisesRegex(ValueError, "source URL"):
            self.read(document)
        document["stores"][0]["location_confirmation"].update(
            source_url="https://example.invalid/source",
            redistribution_evidence="https://example.invalid/rights",
        )
        self.assertTrue(self.read(document)["available"])
        document["stores"].append(document["stores"][0].copy())
        with self.assertRaisesRegex(ValueError, "Duplicate catalog"):
            self.read(document)
        document["stores"].pop()
        document["stores"][0]["weekly_hours"].pop("sat")
        with self.assertRaisesRegex(ValueError, "seven weekdays"):
            self.read(document)

    @unittest.skipUnless(DRAFT.is_file(), "The private development catalog is absent from public packaging")
    def test_development_catalog_full_count_hours_overlaps_and_gate(self):
        catalog = stores.load_catalog(DRAFT, draft=True)
        self.assertEqual(len(catalog["records"]), 122)
        self.assertEqual(len(catalog["regions"]), 30)
        region_counts = {row["name"]: row["count"] for row in catalog["regions"]}
        self.assertEqual(region_counts["Höfuðborgarsvæðið"], 62)
        self.assertEqual(region_counts["Akureyri"], 9)
        self.assertEqual(len({row["chain"] for row in catalog["records"].values()}), 8)
        self.assertTrue(all(row["radius"] == 40 for row in catalog["records"].values()))
        self.assertTrue(all(set(row["hours"]) == set(stores.DAYS) for row in catalog["records"].values()))
        self.assertTrue(all(
            hours == [["00:00", "24:00"]]
            for row in catalog["records"].values()
            if row["name"] in {"Nettó Mjódd", "Nettó Aðaltorg"}
            for hours in row["hours"].values()
        ))
        pairs = set()
        for a, b in combinations(catalog["records"].values(), 2):
            metres = stores.distance_m(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
            if metres < a["radius"] + b["radius"]:
                pairs.add(frozenset([a["name"], b["name"]]))
        self.assertEqual(pairs, {
            frozenset(["Bónus Kringlan", "Hagkaup Kringlan"]),
            frozenset(["Bónus Miðstræti", "Krónan Vestmannaeyjar"]),
        })
        with self.assertRaisesRegex(ValueError, "redistribution review is incomplete"):
            stores.load_catalog(DRAFT)
        actual = json.loads(DRAFT.read_text(encoding="utf-8"))
        self.assertEqual(sum(
            row.get("location_confirmation", {}).get("redistribution_source_verified") is False
            for row in actual["stores"]
        ), 17)
        actual["status"] = "release_reviewed"
        actual["release_review"] = sample_catalog()["release_review"]
        with self.assertRaisesRegex(ValueError, "unverified redistribution"):
            self.read(actual)


class ZonePreviewTest(unittest.TestCase):
    def setUp(self):
        self.ha_zones = []
        hass = SimpleNamespace(states=SimpleNamespace(async_all=lambda _: list(self.ha_zones)))
        self.adapter = zones.ZoneAdapter(hass)
        self.state = {"stores": {}}
        catalog = stores.new_store({
            "name": "Test Store",
            "latitude": 65,
            "longitude": -18,
        }, store_id="test_store", catalog={"catalog_id": "test_store"})
        self.adapter._catalog["records"]["test_store"] = {
            **catalog, "aliases": ["Former Test Store"],
        }
        self.payload = {"ids": ["test_store"]}

    def test_exact_alias_reuse_and_archive_preserve_existing_zone(self):
        self.ha_zones.append(zone_state("zone.custom", "Former Test Store", -18, 90))
        row = self.adapter.preview(self.state, self.payload)["stores"][0]
        self.assertEqual(row["status"], "existing")
        result = self.adapter.confirm(self.state, self.payload)["results"][0]
        self.assertEqual(result["status"], "reused")
        self.assertEqual(result["store"]["zone"], "zone.custom")
        self.assertEqual(result["store"]["radius"], 90)
        self.assertFalse(result["store"]["zone_owned"])
        self.assertEqual(self.adapter.confirm(self.state, self.payload)["results"][0]["store"], result["store"])
        self.assertEqual(len(self.state["stores"]), 1)
        stores.mutate(self.state, "store_archive", {"id": "test_store", "revision": 0})
        self.assertEqual(self.adapter.zones()[0]["entity_id"], "zone.custom")
        self.assertTrue(self.state["stores"]["test_store"]["archived"])
        stores.validate(self.state)

    def test_nearby_requires_choice_and_preview_returns_overlap(self):
        self.ha_zones.append(zone_state("zone.nearby", "Nearby Supermarket", -18.0003, 70))
        row = self.adapter.preview(self.state, self.payload)["stores"][0]
        self.assertEqual(row["status"], "ambiguous")
        self.assertEqual(row["overlaps"][0]["entity_id"], "zone.nearby")
        self.assertFalse(self.adapter.prepare(self.state, self.payload)["create"])
        self.assertEqual(self.adapter.confirm(self.state, self.payload)["results"][0]["status"], "review")
        picked = {**self.payload, "choices": {"test_store": {"zone": "zone.nearby"}}}
        result = self.adapter.confirm(self.state, picked)["results"][0]
        self.assertEqual(result["store"]["radius"], 70)
        self.assertEqual(result["store"]["zone"], "zone.nearby")

    def test_explicit_new_distinct_zone_and_reserved_preflight(self):
        self.ha_zones.append(zone_state("zone.nearby", "Other Shop", -18.0003))
        picked = {**self.payload, "choices": {"test_store": {"create": True, "radius": 30}}}
        prepared = self.adapter.prepare(self.state, picked)
        self.assertEqual(prepared["create"][0]["config"]["radius"], 30)
        self.assertEqual(prepared["create"][0]["config"]["icon"], "mdi:cart")
        self.assertFalse(self.adapter.prepare(self.state, picked)["create"])
        response = {
            **picked, "token": prepared["token"], "created": {"test_store": None},
        }
        result = self.adapter.confirm(self.state, response)["results"][0]
        self.assertEqual(result["status"], "error")
        self.assertFalse(self.adapter.prepare(self.state, picked)["create"])
        self.adapter.acknowledge(response)
        self.assertTrue(self.adapter.prepare(self.state, picked)["create"])

    def test_manual_zone_radius_cannot_override_existing(self):
        self.ha_zones.append(zone_state("zone.existing", "Existing", -18, 100))
        saved = self.adapter.save(self.state, {
            "name": "Manual Test Store", "zone": "zone.existing", "radius": 40,
        })
        self.assertEqual(saved["radius"], 100)
        self.assertFalse(saved["zone_owned"])
        stores.validate(self.state)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.adapter.save(self.state, {"name": "Missing", "zone": "zone.unavailable"})

    def test_catalog_import_does_not_duplicate_matching_manual_store(self):
        self.ha_zones.append(zone_state("zone.same_store", "Test Store", -18, 80))
        manual = self.adapter.save(self.state, {
            "name": "Test Store", "zone": "zone.same_store",
            "hours": {"sat": {"from": "02:00", "to": "08:00"}},
        })
        result = self.adapter.confirm(self.state, self.payload)["results"][0]["store"]
        self.assertEqual(result["id"], manual["id"])
        self.assertEqual(result["hours"], manual["hours"])
        self.assertEqual(result["catalog_id"], "test_store")
        self.assertEqual(result["revision"], manual["revision"] + 1)
        self.assertEqual(len(self.state["stores"]), 1)
        stores.validate(self.state)
