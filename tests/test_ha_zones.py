"""Exercise HA's native, authenticated Zone create command in a test instance."""

from unittest import SkipTest

try:
    import pytest_homeassistant  # noqa: F401
except ModuleNotFoundError as err:
    if err.name != "pytest_homeassistant":
        raise
    raise SkipTest("Home Assistant tests require requirements-test.txt") from err

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.heimilisinnkaup.const import DOMAIN
from custom_components.heimilisinnkaup.stores import mutate, validate
from custom_components.heimilisinnkaup.zones import ZoneAdapter


async def test_native_zone_creation_stores_actual_entity_id(hass, hass_ws_client):
    assert await async_setup_component(hass, "zone", {})
    await hass.async_block_till_done()
    admin = await hass_ws_client()

    adapter = ZoneAdapter(hass)
    state = {"stores": {}}
    data = {"draft": {"name": "Fixture Market", "latitude": 65.5, "longitude": -18.5}}
    assert adapter.preview(state, data)["stores"][0]["status"] == "missing"
    prepared = adapter.prepare(state, data)
    assert adapter.prepare(state, data)["create"] == []
    [work] = prepared["create"]
    assert work["config"]["radius"] == 40

    user = await hass.auth.async_create_user("Fixture member", group_ids=[GROUP_ID_USER])
    refresh = await hass.auth.async_create_refresh_token(user, "http://example.com")
    member = await hass_ws_client(access_token=hass.auth.async_create_access_token(refresh))
    command = {"type": "zone/create", **work["config"]}
    await member.send_json_auto_id(command)
    refused = await member.receive_json(timeout=3)
    assert not refused["success"]
    assert refused["error"]["code"] == "unauthorized"

    await admin.send_json_auto_id(command)
    created = await admin.receive_json(timeout=3)
    assert created["success"], created
    storage_id = created["result"]["id"]
    registry = er.async_get(hass)
    suggested_id = registry.async_get_entity_id("zone", "zone", storage_id)
    assert suggested_id
    actual_id = "zone.fixture_admin_selected"
    registry.async_update_entity(suggested_id, new_entity_id=actual_id)
    await hass.async_block_till_done()
    assert hass.states.get(actual_id).attributes["radius"] == 40

    result = adapter.confirm(state, {
        **data, "token": prepared["token"], "created": {work["id"]: storage_id},
    })
    [linked] = result["results"]
    assert linked["status"] == "created"
    assert linked["store"]["zone"] == actual_id
    assert linked["store"]["zone_owned"] is True
    assert adapter.prepare(state, data)["create"] == []
    assert adapter.confirm(state, data)["results"][0]["store"] == linked["store"]
    assert len(state["stores"]) == 1

    saved = linked["store"]
    mutate(state, "store_archive", {"id": saved["id"], "revision": saved["revision"]})
    assert hass.states.get(actual_id) is not None
    validate(state)


async def test_confirmed_zone_plan_through_integration_websocket(hass, hass_ws_client, monkeypatch):
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"language": "en", "starter_catalog": False},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    client = await hass_ws_client()

    async def command(cmd, **payload):
        await client.send_json_auto_id({"type": cmd, **payload})
        response = await client.receive_json(timeout=3)
        assert response["success"], response
        return response["result"]

    data = {
        "draft": {
            "name": "Example Shop",
            "latitude": 64.5,
            "longitude": -18.5,
            "hours": {"mon": {"from": "08:00", "to": "00:00"}},
        },
    }
    preview = await command(f"{DOMAIN}/query", action="zone_preview", data=data)
    assert preview["stores"][0]["status"] == "missing"
    assert "zone.example_shop" not in hass.states.async_entity_ids("zone")
    prepared = await command(f"{DOMAIN}/query", action="zone_prepare", data=data)
    [work] = prepared["create"]
    item = await command("zone/create", **work["config"])
    confirmation = {**data, "token": prepared["token"], "created": {work["id"]: item["id"]}}

    async def fail_save(_candidate):
        raise HomeAssistantError("Test write failure")

    with monkeypatch.context() as patch:
        patch.setattr(entry.runtime_data.store, "async_save", fail_save)
        await client.send_json_auto_id({
            "type": f"{DOMAIN}/mutate", "action": "zone_confirm", "data": confirmation,
        })
        failed = await client.receive_json(timeout=3)
        assert not failed["success"] and failed["error"]["code"] == "operation_failed"
    assert not entry.runtime_data.state["stores"]

    result = await command(f"{DOMAIN}/mutate", action="zone_confirm", data=confirmation)
    [outcome] = result["results"]
    assert outcome["status"] == "created"
    store = outcome["store"]
    registry = er.async_get(hass)
    assert store["zone"] == registry.async_get_entity_id("zone", "zone", item["id"])
    assert store["hours"]["mon"] == [["08:00", "24:00"]]
    assert store["zone_owned"]
    recorded_revision = entry.runtime_data.state["revision"]
    replayed = await command(f"{DOMAIN}/mutate", action="zone_confirm", data=confirmation)
    assert replayed == result
    assert entry.runtime_data.state["revision"] == recorded_revision

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    prepared = await command(f"{DOMAIN}/query", action="zone_prepare", data=data)
    assert prepared["create"] == []
    retried = await command(f"{DOMAIN}/mutate", action="zone_confirm", data=data)
    assert retried["results"][0]["store"] == store
    assert hass.states.get(store["zone"]) is not None
