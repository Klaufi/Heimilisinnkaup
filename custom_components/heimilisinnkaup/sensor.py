"""Shopping count and optional store metadata for HA automations."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change

from .const import DOMAIN
from .stores import automation_catalog


async def async_setup_entry(_hass, entry, async_add_entities):
    async_add_entities([PendingProducts(entry.runtime_data), StoreCatalog(entry.runtime_data)])


class PendingProducts(SensorEntity):
    """Expose a count without sending household content to Recorder."""

    _attr_has_entity_name = True
    _attr_translation_key = "pending_products"
    _attr_unique_id = f"{DOMAIN}_pending"
    _attr_icon = "mdi:cart-outline"
    _attr_should_poll = False

    def __init__(self, runtime):
        self._runtime = runtime
        self.entity_id = "sensor.heimilisvorur"

    @property
    def native_value(self):
        return sum(
            product["request"] is not None
            for product in self._runtime.state["products"].values()
        )

    async def async_added_to_hass(self):
        @callback
        def update():
            self.async_write_ha_state()

        self.async_on_remove(self._runtime.listen(update))


class StoreCatalog(SensorEntity):
    """Opt-in public-to-HA-entities view of configured store metadata."""

    _attr_has_entity_name = True
    _attr_translation_key = "store_catalog"
    _attr_unique_id = f"{DOMAIN}_store_catalog"
    _attr_icon = "mdi:store-marker-outline"
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"stores"})

    def __init__(self, runtime):
        self._runtime = runtime
        self.entity_id = "sensor.heimilisinnkaup_verslanir"
        self._refresh()

    @callback
    def _refresh(self, _now=None):
        enabled = self._runtime.state["settings"]["store_catalog_enabled"]
        rows = automation_catalog(self._runtime.state["stores"], self._runtime.now()) if enabled else []
        attrs = {"schema_version": 1, "stores": rows} if enabled else {}
        if (
            getattr(self, "_attr_available", None) == enabled
            and getattr(self, "_attr_extra_state_attributes", None) == attrs
        ):
            return
        self._attr_available = enabled
        self._attr_native_value = len(rows) if enabled else None
        self._attr_extra_state_attributes = attrs
        if self.hass is not None:
            self.async_write_ha_state()

    async def async_added_to_hass(self):
        # Register both subscriptions with the entity lifecycle (also on reload).
        self.async_on_remove(self._runtime.listen(self._refresh))
        self.async_on_remove(async_track_time_change(self.hass, self._refresh, second=0))
        self._refresh()
