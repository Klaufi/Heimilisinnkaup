"""Count pending product types for dashboard compatibility."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback

from .const import DOMAIN


async def async_setup_entry(_hass, entry, async_add_entities):
    async_add_entities([PendingProducts(entry.runtime_data)])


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
