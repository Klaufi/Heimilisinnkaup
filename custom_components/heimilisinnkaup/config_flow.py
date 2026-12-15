"""Set up a local household and adjust its language from Home Assistant."""

import probatio

from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector

from .const import DOMAIN


def _language_selector():
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=["ha", "is", "en"],
        translation_key="language",
        mode=selector.SelectSelectorMode.DROPDOWN,
    ))


class HouseholdConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure the single local household."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Heimilisinnkaup", data=user_input)
        return self.async_show_form(step_id="user", data_schema=probatio.Schema({
            probatio.Required("language", default="ha"): _language_selector(),
            probatio.Required("starter_catalog", default=True): selector.BooleanSelector(),
        }))

    @staticmethod
    def async_get_options_flow(config_entry):
        return HouseholdOptionsFlow()


class HouseholdOptionsFlow(config_entries.OptionsFlow):
    """Change language and explain where full household settings live."""

    async def async_step_init(self, user_input=None):
        runtime = self.hass.data.get(DOMAIN)
        if runtime is None:
            return self.async_abort(reason="unavailable")
        errors = {}
        if user_input is not None:
            try:
                await runtime.transact(lambda state: runtime._save_settings(state, user_input))
            except (HomeAssistantError, ValueError):
                errors["base"] = "cannot_save"
            else:
                return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema({
                probatio.Required("language", default=runtime.state["settings"]["language"]):
                    _language_selector(),
                probatio.Required(
                    "store_catalog_enabled", default=runtime.state["settings"]["store_catalog_enabled"],
                ): selector.BooleanSelector(),
            }),
            errors=errors,
        )
