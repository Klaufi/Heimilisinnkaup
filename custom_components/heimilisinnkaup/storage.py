"""Versioned local state backed by Home Assistant Store."""

from copy import deepcopy

from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import DEFAULT_SETTINGS, STORE_KEY
from .settings import validate_settings

SCHEMA_VERSION = 1
SCHEMA_MINOR_VERSION = 3
_BUCKETS = (
    "products", "categories", "stores", "members", "sessions", "visits",
    "batches", "legacy_migrations",
)


def empty_state():
    """Build a fresh, independent state."""
    return {
        "revision": 0,
        "settings": deepcopy(DEFAULT_SETTINGS),
        **{key: {} for key in _BUCKETS},
    }


def validate_state(state):
    """Validate complete state before it is persisted or published."""
    from . import domain, sessions, stores, transfer

    expected = {"revision", "settings", *_BUCKETS}
    if not isinstance(state, dict) or state.keys() != expected:
        raise ValueError("Invalid storage schema")
    if type(state["revision"]) is not int or state["revision"] < 0:
        raise ValueError("Invalid storage revision")
    if any(not isinstance(state[key], dict) for key in _BUCKETS):
        raise ValueError("Invalid storage collection")
    validate_settings(state["settings"])
    domain.validate(state)
    stores.validate(state)
    sessions.validate(state)
    transfer.validate(state)


class HouseholdStore(Store):
    """Store household data privately and check persistence before publishing."""

    def __init__(self, hass):
        super().__init__(
            hass, SCHEMA_VERSION, STORE_KEY, private=True, atomic_writes=True,
            minor_version=SCHEMA_MINOR_VERSION, serialize_in_event_loop=False,
        )
        self._household_hass = hass

    async def _async_migrate_func(self, old_major_version, old_minor_version, old_data):
        if old_major_version != 1 or old_minor_version not in (1, 2):
            raise ValueError("Unsupported household storage version")
        if not isinstance(old_data, dict) or not isinstance(old_data.get("settings", {}), dict):
            raise ValueError("Invalid previous household storage")
        candidate = empty_state()
        candidate.update(deepcopy(old_data))
        candidate["settings"] = {**deepcopy(DEFAULT_SETTINGS), **candidate["settings"]}
        if not isinstance(candidate["products"], dict):
            raise ValueError("Invalid previous household products")
        for product_id, product in candidate["products"].items():
            if not isinstance(product, dict):
                raise ValueError("Invalid previous household product")
            product.setdefault("unit", None)
            retained = list(product.get("history", ()))
            if undo := product.get("undo"):
                retained.extend(undo.get("history", ()))
            for purchase in retained:
                purchase.setdefault("product_id", product_id)
        validate_state(candidate)
        return candidate

    async def async_save(self, data):
        if self._household_hass.state is CoreState.stopping:
            raise HomeAssistantError("Home Assistant is shutting down")
        await super().async_save(data)
        # Store logs and absorbs some write errors. A separate, read-only
        # Store checks the disk while keeping the transaction uncommitted.
        reader = Store(
            self._household_hass, SCHEMA_VERSION, STORE_KEY, private=True,
            minor_version=SCHEMA_MINOR_VERSION, read_only=True,
        )
        if await reader.async_load() != data:
            raise HomeAssistantError("Household data could not be saved")
