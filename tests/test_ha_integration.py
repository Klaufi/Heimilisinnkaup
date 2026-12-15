"""Test the custom integration through Home Assistant's normal entry points."""

import asyncio
import json
from pathlib import Path
import stat
from unittest import SkipTest

try:
    import pytest_homeassistant  # noqa: F401
except ModuleNotFoundError as err:
    if err.name != "pytest_homeassistant":
        raise
    raise SkipTest("Home Assistant tests require requirements-test.txt") from err

import pytest

from homeassistant import loader
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components.todo import TodoServices
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, frame, storage
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, async_test_home_assistant

from custom_components.heimilisinnkaup.const import DOMAIN, RESOURCE_URL, STORE_KEY


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    """Use separate, disposable Home Assistant configuration directories."""
    return hass_tmp_config_dir


@pytest.fixture
def hass_storage():
    """Leave Home Assistant storage I/O active for restart and migration checks."""
    return {}


async def configure(hass, *, language="en", starter_catalog=False):
    """Complete the flow as if started from Home Assistant settings."""
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert form["type"] == FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"language": language, "starter_catalog": starter_catalog}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED
    return result["result"]


async def call(client, endpoint, **payload):
    """Send a WebSocket command and return its result envelope."""
    await client.send_json_auto_id({"type": f"{DOMAIN}/{endpoint}", **payload})
    message = await client.receive_json(timeout=3)
    assert message["type"] == "result"
    return message


def store_path(hass):
    return Path(hass.config.path(".storage", STORE_KEY))


def read_store(hass):
    return json.loads(store_path(hass).read_text(encoding="utf-8"))


async def test_config_flow_loads_sensor_and_card(hass, hass_client):
    entry = await configure(hass, language="is", starter_catalog=True)
    state = hass.states.get("sensor.heimilisvorur")
    assert state is not None and state.state == "0"
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "heimilisinnkaup_pending") == state.entity_id

    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert duplicate["type"] == FlowResultType.ABORT
    assert hass.config_entries.async_entries(DOMAIN) == [entry]

    saved = await hass.async_add_executor_job(read_store, hass)
    assert saved["data"]["settings"]["language"] == "is"
    assert saved["data"]["products"]

    client = await hass_client()
    resource = await client.get(RESOURCE_URL)
    assert resource.status == 200
    assert "javascript" in resource.content_type
    assert "customElements.define" in await resource.text()


async def test_persistence_and_sensor_across_entry_reload(hass, hass_ws_client):
    entry = await configure(hass)
    client = await hass_ws_client()
    initial = (await call(client, "get"))["result"]
    assert initial["revision"] >= 0
    response = await call(
        client,
        "mutate",
        action="temporary",
        data={"name": "Milk", "quantity": 3, "note": "Whole milk"},
        revision=initial["revision"],
    )
    assert response["success"], response
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heimilisvorur").state == "1"
    saved = await hass.async_add_executor_job(read_store, hass)
    assert (saved["version"], saved["minor_version"]) == (1, 3)
    assert saved["data"]["revision"] > initial["revision"]
    products = saved["data"]["products"]
    assert len(products) == 1
    assert next(iter(products.values()))["request"]["quantity"] == 3
    file_stat = await hass.async_add_executor_job(store_path(hass).stat)
    assert stat.S_IMODE(file_stat.st_mode) & 0o077 == 0

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    unloaded = hass.states.get("sensor.heimilisvorur")
    assert unloaded is None or unloaded.state == STATE_UNAVAILABLE
    assert not (await call(client, "get"))["success"]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heimilisvorur").state == "1"
    persisted = await call(client, "get")
    assert persisted["success"], persisted
    assert persisted["result"]["revision"] == saved["data"]["revision"]


async def test_failed_storage_write_keeps_state_and_future_updates_usable(
    hass, hass_ws_client, monkeypatch,
):
    entry = await configure(hass)
    client = await hass_ws_client()
    before = (await call(client, "get"))["result"]

    def fail_household_write(*args, **kwargs):
        raise storage.WriteError("Injected failure writing household storage")

    with monkeypatch.context() as patch:
        patch.setattr(storage, "write_utf8_file_atomic", fail_household_write)
        response = await call(
            client, "mutate", action="temporary", data={"name": "Milk", "quantity": 2},
            revision=before["revision"],
        )
    assert not response["success"] and response["error"]["code"] == "operation_failed"
    unchanged = (await call(client, "get"))["result"]
    assert unchanged["revision"] == before["revision"]
    assert unchanged["products"] == before["products"]
    assert hass.states.get("sensor.heimilisvorur").state == "0"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heimilisvorur").state == "0"
    recovered = await call(
        client, "mutate", action="temporary", data={"name": "Milk", "quantity": 2},
        revision=before["revision"],
    )
    assert recovered["success"], recovered
    assert hass.states.get("sensor.heimilisvorur").state == "1"


async def test_store_migrates_previous_minor_schema(hass):
    def write_previous_schema():
        path = store_path(hass)
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            json.dumps({
                "key": STORE_KEY,
                "version": 1,
                "minor_version": 1,
                "data": {"revision": 8, "settings": {"language": "is"}, "products": {}},
            }),
            encoding="utf-8",
        )

    await hass.async_add_executor_job(write_previous_schema)
    await configure(hass)
    saved = await hass.async_add_executor_job(read_store, hass)
    assert (saved["version"], saved["minor_version"]) == (1, 3)
    assert saved["data"]["revision"] == 8
    assert saved["data"]["settings"]["language"] == "is"
    assert saved["data"]["settings"]["notifications_enabled"] is False
    assert saved["data"]["legacy_migrations"] == {}


async def test_store_reopens_in_new_home_assistant_runtime(hass, hass_ws_client):
    entry = await configure(hass)
    client = await hass_ws_client()
    saved = await call(
        client, "mutate", action="temporary", data={"name": "Milk", "quantity": 2}
    )
    assert saved["success"], saved
    assert await hass.config_entries.async_unload(entry.entry_id)

    async with async_test_home_assistant(config_dir=hass.config.config_dir) as restarted:
        restarted.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
        frame.async_setup(restarted)
        restarted_entry = MockConfigEntry(
            domain=DOMAIN, entry_id=entry.entry_id, unique_id=DOMAIN, data=entry.data
        )
        restarted_entry.add_to_hass(restarted)
        try:
            assert await restarted.config_entries.async_setup(restarted_entry.entry_id)
            await restarted.async_block_till_done()
            assert restarted.states.get("sensor.heimilisvorur").state == "1"
            restored = await restarted.async_add_executor_job(read_store, restarted)
            product = next(iter(restored["data"]["products"].values()))
            assert product["name"] == "Milk"
            assert product["request"]["quantity"] == 2
            assert await restarted.config_entries.async_unload(restarted_entry.entry_id)
        finally:
            await restarted.async_stop(force=True)


async def test_authenticated_actor_permissions_and_live_subscription(hass, hass_ws_client):
    await configure(hass)
    admin = await hass_ws_client()
    user = await hass.auth.async_create_user("Household member", group_ids=[GROUP_ID_USER])
    token = await hass.auth.async_create_refresh_token(user, "http://example.com")
    access_token = hass.auth.async_create_access_token(token)
    member = await hass_ws_client(access_token=access_token)

    rejected = await call(member, "get")
    assert not rejected["success"] and rejected["error"]["code"] == "unauthorized"
    initial = await call(admin, "get")
    assert initial["success"], initial
    response = await call(
        admin,
        "mutate",
        action="member_save",
        data={"name": "Household member", "user_id": user.id, "mode": "off"},
        revision=initial["result"]["revision"],
    )
    assert response["success"], response

    listener = await hass_ws_client(access_token=access_token)
    subscribed = await call(listener, "subscribe")
    assert subscribed["success"], subscribed
    first = await listener.receive_json(timeout=3)
    assert first["type"] == "event" and first["id"] == subscribed["id"]
    revision = first["event"]["revision"]

    rejected = await call(
        member,
        "mutate",
        action="settings_save",
        data={"language": "is"},
        revision=revision,
    )
    assert not rejected["success"] and rejected["error"]["code"] == "unauthorized"
    rejected = await call(member, "query", action="discovery", data={})
    assert not rejected["success"] and rejected["error"]["code"] == "unauthorized"

    added = await call(
        admin,
        "mutate",
        action="temporary",
        data={"name": "Coffee", "quantity": 1},
        revision=revision,
    )
    assert added["success"], added
    update = await listener.receive_json(timeout=3)
    assert update["type"] == "event" and update["id"] == subscribed["id"]
    assert update["event"]["revision"] > revision

    stale = await call(
        member,
        "mutate",
        action="temporary",
        data={"name": "Would overwrite current revision", "quantity": 1},
        revision=revision,
    )
    assert not stale["success"] and stale["error"]["code"] == "conflict"

    revision = update["event"]["revision"]
    result = await call(
        member,
        "mutate",
        action="temporary",
        data={"name": "Milk", "quantity": 2, "actor": "forged-actor"},
        revision=revision,
    )
    if not result["success"]:
        assert result["error"]["code"] == "validation_error"
        result = await call(
            member,
            "mutate",
            action="temporary",
            data={"name": "Milk", "quantity": 2},
            revision=revision,
        )
    assert result["success"], result
    saved = await hass.async_add_executor_job(read_store, hass)
    milk = next(p for p in saved["data"]["products"].values() if p["name"] == "Milk")
    assert milk["request"]["actor"] == user.id


async def test_simultaneous_purchases_commit_once(hass, hass_ws_client):
    await configure(hass)
    first = await hass_ws_client()
    second = await hass_ws_client()
    added = await call(
        first, "mutate", action="temporary", data={"name": "Coffee", "quantity": 3}
    )
    assert added["success"], added
    snapshot = (await call(first, "get"))["result"]
    (product,) = snapshot["products"].values()
    purchase = {"id": product["id"], "revision": product["revision"]}
    results = await asyncio.gather(*(
        call(client, "mutate", action="purchase", data=purchase, revision=snapshot["revision"])
        for client in (first, second)
    ))
    assert sum(result["success"] for result in results) == 1
    rejected = next(result for result in results if not result["success"])
    assert rejected["error"]["code"] == "conflict"
    saved = await hass.async_add_executor_job(read_store, hass)
    item = saved["data"]["products"][product["id"]]
    assert item["request"] is None
    assert len(item["history"]) == 1 and item["history"][0]["quantity"] == 3


async def test_legacy_migration_uses_home_assistant_todo_read_only(hass, hass_ws_client):
    await configure(hass)
    flow = await hass.config_entries.flow.async_init("local_todo", context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"todo_list_name": "Previous groceries"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entity_id = "todo.previous_groceries"
    target = {"entity_id": entity_id}

    for item, description in (("Milk", "Whole milk"), ("Tea", "Last purchased: 2026-12-01")):
        await hass.services.async_call(
            "todo", TodoServices.ADD_ITEM, {"item": item, "description": description},
            blocking=True, target=target,
        )
    await hass.services.async_call(
        "todo", TodoServices.UPDATE_ITEM, {"item": "Tea", "status": "completed"},
        blocking=True, target=target,
    )

    async def get_previous_list():
        response = await hass.services.async_call(
            "todo", TodoServices.GET_ITEMS, {"status": ["needs_action", "completed"]},
            blocking=True, target=target, return_response=True,
        )
        return response[entity_id]["items"]

    previous = await get_previous_list()
    assert {row["status"] for row in previous} == {"needs_action", "completed"}
    client = await hass_ws_client()
    assert (await call(client, "get"))["result"]["products"] == {}

    async def run_import():
        planned = await call(client, "query", action="legacy_preview", data=target)
        assert planned["success"], planned
        preview = planned["result"]
        assert preview["backup"]
        applied = await call(
            client, "mutate", action="legacy_apply",
            data={**target, "confirmed": True, "digest": preview["digest"], "revision": preview["revision"]},
        )
        assert applied["success"], applied
        return preview

    assert (await run_import())["summary"]["requests"] == 1
    state = (await call(client, "get"))["result"]
    products = {row["name"]: row for row in state["products"].values()}
    assert products["Milk"]["request"]["note"] == "Whole milk"
    assert products["Milk"]["request"]["actor"] is None
    assert products["Milk"]["request"]["quantity"] is None
    (purchase,) = products["Tea"]["history"]
    assert purchase["at"] == "2026-12-01"
    assert purchase["actor"] is None and purchase["quantity"] is None
    assert hass.states.get("sensor.heimilisvorur").state == "1"

    assert (await run_import())["summary"]["already_imported"] == 2
    assert (await call(client, "get"))["result"]["revision"] == state["revision"]
    assert await get_previous_list() == previous


async def test_first_config_after_home_assistant_components_start(hass, hass_ws_client):
    assert await async_setup_component(hass, "frontend", {})
    client = await hass_ws_client()
    await client.send_json_auto_id({"type": "frontend/subscribe_extra_js"})
    subscribed = await client.receive_json(timeout=3)
    assert subscribed["success"]

    # Starting Home Assistant keeps its router mutable for entry setup after boot.
    entry = await configure(hass)
    registered = await client.receive_json(timeout=3)
    assert registered["type"] == "event" and registered["id"] == subscribed["id"]
    assert registered["event"] == {
        "change_type": "added", "item": {"type": "module", "url": RESOURCE_URL},
    }
    assert await hass.config_entries.async_unload(entry.entry_id)
    removed = await client.receive_json(timeout=3)
    assert removed["type"] == "event" and removed["id"] == subscribed["id"]
    assert removed["event"] == {
        "change_type": "removed", "item": {"type": "module", "url": RESOURCE_URL},
    }


async def test_remove_and_readd_preserves_household_and_admin_panel_access(hass, hass_ws_client):
    entry = await configure(hass)
    admin = await hass_ws_client()
    user = await hass.auth.async_create_user("Regular user", group_ids=[GROUP_ID_USER])
    token = await hass.auth.async_create_refresh_token(user, "http://example.com")
    regular = await hass_ws_client(access_token=hass.auth.async_create_access_token(token))

    async def panels(client):
        await client.send_json_auto_id({"type": "get_panels"})
        result = await client.receive_json(timeout=3)
        assert result["success"], result
        return result["result"]

    panel_id = "heimilisinnkaup-admin"
    panel = (await panels(admin))[panel_id]
    assert panel["require_admin"] is True
    assert panel["config_panel_domain"] == DOMAIN
    assert panel_id not in await panels(regular)

    created = await call(
        admin, "mutate", action="temporary", data={"name": "Milk", "quantity": 2}
    )
    assert created["success"], created
    await admin.send_json_auto_id({"type": "frontend/subscribe_extra_js"})
    subscribed = await admin.receive_json(timeout=3)
    assert subscribed["success"]

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.config_entries.async_entries(DOMAIN) == []
    removed = await admin.receive_json(timeout=3)
    assert removed["type"] == "event" and removed["id"] == subscribed["id"]
    assert removed["event"] == {
        "change_type": "removed", "item": {"type": "module", "url": RESOURCE_URL},
    }
    assert panel_id not in await panels(admin)
    assert hass.states.get("sensor.heimilisvorur") is None
    assert not (await call(admin, "get"))["success"]

    readded = await configure(hass, language="is", starter_catalog=True)
    assert readded.entry_id != entry.entry_id
    restored = await admin.receive_json(timeout=3)
    assert restored["type"] == "event" and restored["id"] == subscribed["id"]
    assert restored["event"] == {
        "change_type": "added", "item": {"type": "module", "url": RESOURCE_URL},
    }
    assert (await panels(admin))[panel_id]["require_admin"] is True
    assert hass.states.get("sensor.heimilisvorur").state == "1"
    snapshot = (await call(admin, "get"))["result"]
    assert snapshot["settings"]["language"] == "en"
    (previous_item,) = snapshot["products"].values()
    assert previous_item["name"] == "Milk"


async def test_optional_store_catalog_entity(hass, monkeypatch):
    from datetime import datetime, timezone
    from custom_components.heimilisinnkaup.stores import new_store

    entry = await configure(hass)
    registry = er.async_get(hass)
    eid = registry.async_get_entity_id("sensor", DOMAIN, "heimilisinnkaup_store_catalog")
    assert eid == "sensor.heimilisinnkaup_verslanir"
    assert registry.async_get(eid).disabled_by is None
    assert hass.states.get(eid).state == STATE_UNAVAILABLE
    assert "stores" not in hass.states.get(eid).attributes

    runtime = entry.runtime_data
    monkeypatch.setattr(runtime, "now", lambda: datetime(2026, 12, 7, 12, tzinfo=timezone.utc))
    await runtime.transact(lambda state: runtime._save_settings(state, {"store_catalog_enabled": True}))
    assert hass.states.get(eid).state == "0"

    def add(state):
        state["stores"]["market"] = new_store({
            "name": "Test market", "zone": "zone.test_market",
            "hours": {"mon": [["10:00", "20:00"]]},
        }, store_id="market")

    await runtime.transact(add)
    state = hass.states.get(eid)
    assert state.state == "1"
    assert state.attributes["schema_version"] == 1
    assert state.attributes["stores"][0]["is_open"] is True
    assert state.attributes["stores"][0]["zone"] == "zone.test_market"
    assert hass.states.get("sensor.heimilisvorur").state == "0"
    await runtime.transact(lambda state: runtime._save_settings(state, {"store_catalog_enabled": False}))
    assert hass.states.get(eid).state == STATE_UNAVAILABLE
    assert "stores" not in hass.states.get(eid).attributes
    await runtime.transact(lambda state: runtime._save_settings(state, {"store_catalog_enabled": True}))
    assert hass.states.get(eid).state == "1"

    def disable(state):
        state["stores"]["market"]["enabled"] = False

    await runtime.transact(disable)
    assert hass.states.get(eid).state == "0"
    assert hass.states.get(eid).attributes["stores"] == []
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(eid) is None or hass.states.get(eid).state == STATE_UNAVAILABLE


async def test_store_catalog_migrates_beta4_settings(hass):
    from custom_components.heimilisinnkaup.storage import empty_state

    def write_previous_schema():
        path = store_path(hass)
        path.parent.mkdir(exist_ok=True)
        state = empty_state()
        state["settings"].pop("store_catalog_enabled")
        state["settings"]["language"] = "is"
        state["revision"] = 12
        path.write_text(json.dumps({
            "key": STORE_KEY, "version": 1, "minor_version": 2, "data": state,
        }), encoding="utf-8")

    await hass.async_add_executor_job(write_previous_schema)
    entry = await configure(hass)
    assert entry.runtime_data.state["revision"] == 12
    assert entry.runtime_data.state["settings"]["language"] == "is"
    assert entry.runtime_data.state["settings"]["store_catalog_enabled"] is False
    assert hass.states.get("sensor.heimilisinnkaup_verslanir").state == STATE_UNAVAILABLE
