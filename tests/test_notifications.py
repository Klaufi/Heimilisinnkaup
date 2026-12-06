"""Real HA registries and service dispatch with synthetic Companion devices."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from unittest import SkipTest

try:
    import pytest_homeassistant  # noqa: F401
except ModuleNotFoundError as err:
    if err.name != "pytest_homeassistant":
        raise
    raise SkipTest("Home Assistant tests require requirements-test.txt") from err

import pytest

from homeassistant.core import Context, Event, EventOrigin
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.heimilisinnkaup import sessions
from custom_components.heimilisinnkaup.const import DEFAULT_SETTINGS
from custom_components.heimilisinnkaup.notify import NotificationEngine

NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)


class Runtime:
    def __init__(self, hass):
        self.hass = hass
        self.at = NOW
        self.state = {
            "settings": {**DEFAULT_SETTINGS, "notifications_enabled": True, "language": "en"},
            "stores": {},
            "products": {},
            "members": {},
            "sessions": {},
            "visits": {},
        }

    def now(self):
        return self.at

    def refresh_presence(self):
        pass

    async def transact(self, operation):
        candidate = deepcopy(self.state)
        result = operation(candidate)
        sessions.validate(candidate)
        self.state = candidate
        return result

    def allowed(self, user, state=None):
        household = self.state if state is None else state
        return user and user.is_active and any(
            member["user_id"] == user.id for member in household["members"].values()
        )


def register_phone(hass, user, calls, *, name="Fixture Android", os="Android"):
    entry = MockConfigEntry(
        domain="mobile_app", title=name,
        data={"device_name": name, "user_id": user.id, "os_name": os},
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", entry.entry_id)},
    )
    tracker = er.async_get(hass).async_get_or_create(
        "device_tracker", "mobile_app", entry.entry_id,
        config_entry=entry, device_id=device.id, suggested_object_id=name,
    )
    action = f"mobile_app_{name.lower().replace(' ', '_')}"
    hass.services.async_register("notify", action, lambda call: calls.append(call.data))
    return tracker.entity_id, f"notify.{action}", entry


def prepare_location(hass, user, tracker):
    hass.states.async_set(tracker, "Fixture Shop", {"latitude": 65, "longitude": -20})
    hass.states.async_set("zone.fixture_shop", "1", {
        "latitude": 65, "longitude": -20, "radius": 40, "friendly_name": "Fixture Shop",
    })
    hass.states.async_set("person.fixture_shopper", "Fixture Shop", {
        "latitude": 65, "longitude": -20, "gps_accuracy": 5, "user_id": user.id,
        "source": tracker, "device_trackers": [tracker],
    })


async def add_member(engine, user, action):
    data = await engine.prepare_member({
        "person": "person.fixture_shopper", "user_id": user.id, "name": "Fixture shopper",
        "mode": "auto", "recipients": [{"kind": "action", "id": action, "confirmed": True}],
    })
    return await engine.runtime.transact(
        lambda candidate: sessions.mutate(candidate, "member_save", data, user.id, engine.runtime.now())
    )


async def test_discovery_manual_entity_and_changed_mobile_binding(hass):
    user = await hass.auth.async_create_user("Fixture Shopper")
    other = await hass.auth.async_create_user("Other Shopper")
    calls = []
    tracker, action, entry = register_phone(hass, user, calls)
    _, other_action, _ = register_phone(hass, other, calls, name="Other Phone", os="iOS")
    prepare_location(hass, user, tracker)
    hass.states.async_set("notify.fixture_entity", "unknown", {"friendly_name": "Fixture entity"})

    entity_calls = []
    hass.services.async_register("notify", "send_message", lambda call: entity_calls.append(call.data))
    engine = NotificationEngine(Runtime(hass))
    discovery = await engine.discover("person.fixture_shopper")
    assert discovery["suggested"] == [action]
    recipients = {row["id"]: row for row in discovery["recipients"]}
    assert recipients[action]["actions"]
    assert not recipients["notify.fixture_entity"]["actions"]
    assert recipients["notify.fixture_entity"]["available"]
    member = await add_member(engine, user, action)
    previous = deepcopy(engine.runtime.state["members"][member["id"]])
    with pytest.raises(ValueError, match="belongs to another"):
        await engine.prepare_member({
            **previous, "mode": "manual",
            "recipients": [{"kind": "action", "id": other_action, "confirmed": True}],
        })
    result = await engine.test({
        "recipients": [{"kind": "entity", "id": "notify.fixture_entity"}],
    })
    assert result["results"] == [{"kind": "entity", "id": "notify.fixture_entity", "ok": True}]
    assert entity_calls[0]["entity_id"] == "notify.fixture_entity"
    assert "data" not in entity_calls[0]

    hass.config_entries.async_update_entry(entry, data={**entry.data, "device_name": "Old phone"})
    new_tracker, _, _ = register_phone(hass, user, calls)
    prepare_location(hass, user, new_tracker)
    replacement = next(
        row for row in (await engine.discover("person.fixture_shopper"))["recipients"]
        if row["id"] == action
    )
    assert replacement["binding"] != previous["recipients"][0]["binding"]
    assert not engine.has_ready_member(engine.runtime.state)
    with pytest.raises(ValueError, match="device has changed"):
        await engine.prepare_member(previous)
    with pytest.raises(ValueError, match="device has changed"):
        await engine.prepare_member({
            **previous,
            "recipients": [{"kind": "action", "id": action, "confirmed": True}],
        })
    reconfirm = {
        **previous, "recipients": [{
            "kind": "action", "id": action, "confirmed": True, "binding": replacement["binding"],
        }],
    }
    confirmed = await engine.prepare_member(reconfirm)
    assert confirmed["recipients"][0]["binding"] == replacement["binding"]
    await engine.runtime.transact(lambda candidate: sessions.mutate(
        candidate, "member_save", confirmed, user.id, engine.runtime.now(),
    ))
    assert engine.has_ready_member(engine.runtime.state)
    hass.services.async_remove("notify", action.split(".", 1)[1])
    with pytest.raises(ValueError, match="recipient is unavailable"):
        await engine.prepare_member(reconfirm)


async def test_opening_dispatch_revalidation_and_actor_bound_action(hass):
    user = await hass.auth.async_create_user("Fixture Shopper")
    other = await hass.auth.async_create_user("Other Shopper")
    calls = []
    tracker, action, _ = register_phone(hass, user, calls)
    prepare_location(hass, user, tracker)
    runtime = Runtime(hass)
    engine = NotificationEngine(runtime)
    engine._started = True
    member = await add_member(engine, user, action)
    await runtime.transact(lambda candidate: sessions.mutate(
        candidate, "member_save", {"user_id": other.id, "name": "Other", "mode": "off"},
        user.id, runtime.now(),
    ))
    runtime.state["stores"]["shop"] = {
        "id": "shop", "name": "Fixture Shop", "zone": "zone.fixture_shop",
        "enabled": True, "hours": {"sun": [["10:00", "11:00"]]},
    }
    runtime.state["products"]["milk"] = {
        "name": "Milk", "request": {"quantity": 2, "stores": ["shop"]},
    }
    runtime.at = NOW - timedelta(minutes=2)
    advance = lambda: runtime.transact(lambda candidate: engine._advance(candidate, None, False))
    assert await advance() == []
    runtime.at = NOW - timedelta(minutes=1)
    assert await advance() == []
    runtime.at = NOW
    reservation = (await advance())[0]
    product = runtime.state["products"].pop("milk")
    await engine._deliver(*reservation)
    assert not calls
    assert runtime.state["visits"][member["id"]]["last_sent"] is None
    runtime.state["products"]["milk"] = product
    runtime.at += timedelta(seconds=1)
    await engine._deliver(*(await advance())[0])
    assert len(calls) == 1
    payload = calls[0]["data"]
    action_token = payload["actions"][0]["action"]
    assert payload["clickAction"] == "/lovelace"
    assert "url" not in payload and "push" not in payload
    assert payload["actions"][1]["uri"] == "/lovelace"
    assert "Milk × 2" in calls[0]["message"]

    event_type = "mobile_app_notification_action"
    engine._notification_action(Event(
        event_type, {"action": action_token},
        origin=EventOrigin.local, context=Context(user_id=user.id),
    ))
    assert not engine._tasks
    await engine._handle_action(action_token, other.id)
    assert not runtime.state["sessions"]
    engine._notification_action(Event(
        event_type, {"action": action_token},
        origin=EventOrigin.remote, context=Context(user_id=user.id),
    ))
    await asyncio.gather(*engine._tasks)
    assert runtime.state["sessions"][user.id]["store"] == "shop"
    sessions.mutate(runtime.state, "session_stop", {}, user.id, runtime.now())
    await engine._handle_action(action_token, user.id)
    assert not runtime.state["sessions"]

    runtime.at += timedelta(minutes=30)
    assert await runtime.transact(lambda candidate: engine._advance(candidate, None, True)) == []
    assert len(calls) == 1


async def test_ios_test_payload_supports_link_without_session_token(hass):
    user = await hass.auth.async_create_user("Fixture Shopper")
    calls = []
    _, action, _ = register_phone(hass, user, calls, name="Fixture iOS", os="iOS")
    engine = NotificationEngine(Runtime(hass))
    result = await engine.test({
        "recipients": [{"kind": "action", "id": action}],
        "dashboard_path": "/dashboard-home/shopping", "language": "is",
    })
    assert result["results"][0]["ok"]
    assert calls[0]["data"]["url"] == "/dashboard-home/shopping"
    assert "clickAction" not in calls[0]["data"]
    assert [row["action"] for row in calls[0]["data"]["actions"]] == ["URI"]
    assert "Prufutilkynning" in calls[0]["message"]
