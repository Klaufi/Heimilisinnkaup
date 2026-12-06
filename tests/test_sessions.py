"""Presence and session behavior with synthetic HA state snapshots."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import unittest

from custom_components.heimilisinnkaup import sessions

NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)


def entity(entity_id, state, **attributes):
    return SimpleNamespace(entity_id=entity_id, state=state, attributes=attributes)


def state():
    return {
        "settings": {},
        "stores": {
            "first": {"enabled": True, "zone": "zone.example"},
            "second": {"enabled": True, "zone": "zone.other"},
        },
        "members": {},
        "sessions": {},
        "visits": {},
    }


class SessionTests(unittest.TestCase):
    def test_overlap_and_accuracy_fail_closed_for_reminders(self):
        zones = {
            "zone.example": entity("zone.example", "1", latitude=65, longitude=-20, radius=40),
            "zone.other": entity("zone.other", "1", latitude=65, longitude=-20.0006, radius=40),
        }
        person = entity("person.fixture", "Example", latitude=65, longitude=-20, gps_accuracy=15)
        location = sessions.locate(state()["stores"], person, zones)
        self.assertEqual(location.inside, {"first"})
        self.assertEqual(location.possible, {"second"})
        self.assertIsNone(location.unique_store)
        zones["zone.other"] = entity("zone.other", "0", latitude=65, longitude=-20.005, radius=40)
        location = sessions.locate(state()["stores"], person, zones)
        self.assertEqual(location.unique_store, "first")
        self.assertEqual(location.outside, {"second"})
        person.state = "unavailable"
        self.assertEqual(sessions.locate(state()["stores"], person, zones), sessions.Location())

    def test_two_sessions_unknown_location_breaks_departure_clock(self):
        household = state()
        sessions.mutate(household, "session_start", {"store": "first"}, "one", NOW)
        sessions.mutate(household, "session_start", {"store": "second"}, "two", NOW)
        away = sessions.Location(outside=frozenset({"first"}))
        sessions.update_sessions(household, {"one": away}, NOW)
        sessions.update_sessions(household, {}, NOW + timedelta(minutes=4))
        sessions.update_sessions(household, {"one": away}, NOW + timedelta(minutes=6))
        self.assertEqual(len(household["sessions"]), 2)
        sessions.update_sessions(household, {"one": away}, NOW + timedelta(minutes=11))
        self.assertEqual(set(household["sessions"]), {"two"})
        sessions.update_sessions(household, {}, NOW + timedelta(minutes=120))
        self.assertEqual(household["sessions"], {})
        sessions.validate(household)

    def test_manual_store_change_preserves_session_start(self):
        household = state()
        sessions.mutate(household, "session_start", {}, "one", NOW)
        sessions.mutate(household, "session_start", {"store": "second"}, "one", NOW + timedelta(minutes=15))
        self.assertEqual(household["sessions"]["one"]["at"], NOW.isoformat())
        self.assertEqual(household["sessions"]["one"]["store"], "second")
        sessions.mutate(household, "session_stop", {}, "one", NOW)
        self.assertEqual(household["sessions"], {})

    def test_visit_suppression_survives_fluctuations_and_runtime_reset(self):
        visit = sessions.new_visit()
        inside = sessions.Location(inside=frozenset({"first"}))
        outside = sessions.Location(outside=frozenset({"first"}))
        sessions.update_visit(visit, inside, NOW)
        self.assertFalse(sessions.due(visit, NOW + timedelta(seconds=59), 60, 30))
        self.assertTrue(sessions.due(visit, NOW + timedelta(seconds=60), 60, 30))
        sent_at = NOW + timedelta(seconds=60)
        visit.update(sent_at=sent_at.isoformat(), last_sent=sent_at.isoformat())
        sessions.update_visit(visit, outside, NOW + timedelta(minutes=2))
        sessions.update_visit(visit, inside, NOW + timedelta(minutes=2, seconds=10), reset=True)
        self.assertFalse(sessions.due(visit, NOW + timedelta(minutes=40), 60, 30))
        sessions.update_visit(visit, outside, NOW + timedelta(minutes=41))
        sessions.update_visit(visit, outside, NOW + timedelta(minutes=42))
        sessions.update_visit(visit, inside, NOW + timedelta(minutes=43))
        self.assertTrue(sessions.due(visit, NOW + timedelta(minutes=44), 60, 30))

    def test_unknown_location_breaks_dwell_even_after_reload(self):
        visit = sessions.new_visit()
        inside = sessions.Location(inside=frozenset({"first"}))
        sessions.update_visit(visit, inside, NOW)
        sessions.update_visit(visit, sessions.Location(), NOW + timedelta(seconds=59))
        sessions.update_visit(visit, inside, NOW + timedelta(seconds=60), reset=True)
        self.assertFalse(sessions.due(visit, NOW + timedelta(seconds=119), 60, 30))
        self.assertTrue(sessions.due(visit, NOW + timedelta(seconds=120), 60, 30))

    def test_member_authorization_data_requires_confirmed_binding(self):
        household = state()
        data = {
            "name": "Example member",
            "person": "person.example",
            "user_id": "user-1",
            "mode": "manual",
            "recipients": [{"kind": "entity", "id": "notify.example", "confirmed": True}],
        }
        with self.assertRaises(ValueError):
            sessions.mutate(household, "member_save", data, "admin", NOW)
        data["recipients"][0]["binding"] = "entity:fixture"
        member = sessions.mutate(household, "member_save", data, "admin", NOW)
        sessions.validate(household)
        sessions.mutate(household, "member_remove", member, "admin", NOW)
        self.assertEqual(household["members"], {})
