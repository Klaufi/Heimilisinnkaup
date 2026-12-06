"""Authenticated WebSocket access to the shopping list and its settings."""

import probatio

from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from .const import DOMAIN
from .domain import Conflict


@callback
def register_commands(hass):
    for handler in (get, subscribe, mutate, query):
        websocket_api.async_register_command(hass, handler)


def _runtime(hass):
    runtime = hass.data.get(DOMAIN)
    if runtime is None:
        raise HomeAssistantError("Household integration is unavailable")
    return runtime


@callback
@websocket_api.websocket_command({"type": f"{DOMAIN}/get"})
def get(hass, connection, msg):
    connection.send_result(msg["id"], _runtime(hass).snapshot(connection.user))


@callback
@websocket_api.websocket_command({"type": f"{DOMAIN}/subscribe"})
def subscribe(hass, connection, msg):
    runtime = _runtime(hass)
    message_id = msg["id"]
    initial = runtime.snapshot(connection.user)

    @callback
    def update():
        if not runtime.allowed(connection.user):
            if unsubscribe := connection.subscriptions.pop(message_id, None):
                unsubscribe()
            connection.send_event(message_id, {"unavailable": True})
            return
        connection.send_event(message_id, runtime.snapshot(connection.user))

    connection.subscriptions[message_id] = runtime.listen(update)
    connection.send_result(message_id)
    connection.send_event(message_id, initial)


def _send_error(connection, msg, error):
    if isinstance(error, Unauthorized):
        connection.send_error(msg["id"], "unauthorized", "Access denied")
    elif isinstance(error, Conflict):
        connection.send_error(msg["id"], "conflict", "Refresh and retry")
    elif isinstance(error, ValueError):
        connection.send_error(msg["id"], "validation_error", str(error))
    else:
        connection.send_error(msg["id"], "operation_failed", "Household operation failed")


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/mutate",
    probatio.Required("action"): str,
    probatio.Optional("data", default=dict): dict,
    probatio.Optional("revision"): probatio.All(int, probatio.Range(min=0)),
})
@websocket_api.async_response
async def mutate(hass, connection, msg):
    try:
        result = await _runtime(hass).async_mutate(
            connection.user, msg["action"], msg["data"], msg.get("revision"),
        )
    except (HomeAssistantError, ValueError) as error:
        _send_error(connection, msg, error)
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/query",
    probatio.Required("action"): str,
    probatio.Optional("data", default=dict): dict,
})
@websocket_api.async_response
async def query(hass, connection, msg):
    try:
        result = await _runtime(hass).async_query(connection.user, msg["action"], msg["data"])
    except (HomeAssistantError, ValueError) as error:
        _send_error(connection, msg, error)
        return
    connection.send_result(msg["id"], result)
