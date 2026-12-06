"""Heimilisinnkaup Home Assistant integration."""

from pathlib import Path

from .const import ADMIN_PANEL, DOMAIN, RESOURCE_PATH, RESOURCE_URL

PLATFORMS = ("sensor",)


async def async_setup(hass, _config):
    """Register the frontend and WebSocket endpoints once per HA runtime."""
    from homeassistant.components.http import StaticPathConfig

    from .websocket import register_commands

    await hass.http.async_register_static_paths([
        StaticPathConfig(RESOURCE_PATH, str(Path(__file__).parent / "frontend"), False),
    ])
    register_commands(hass)
    return True


async def async_setup_entry(hass, entry):
    """Load persisted state and activate the household entry."""
    from homeassistant.components import frontend, panel_custom
    from homeassistant.exceptions import ConfigEntryError, HomeAssistantError

    from .runtime import Runtime

    runtime = Runtime(hass, entry)
    try:
        await runtime.async_load()
    except (HomeAssistantError, ValueError, KeyError, TypeError, OSError) as error:
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key="storage_error",
        ) from error

    entry.runtime_data = runtime
    hass.data[DOMAIN] = runtime
    frontend.add_extra_js_url(hass, RESOURCE_URL)
    try:
        await panel_custom.async_register_panel(
            hass, ADMIN_PANEL, ADMIN_PANEL, sidebar_title="Heimilisinnkaup",
            sidebar_icon="mdi:cart-cog", module_url=RESOURCE_URL, require_admin=True,
            config_panel_domain=DOMAIN,
        )
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        hass.data.pop(DOMAIN, None)
        await runtime.stop()
        frontend.remove_extra_js_url(hass, RESOURCE_URL)
        frontend.async_remove_panel(hass, ADMIN_PANEL, warn_if_unknown=False)
        raise
    runtime.start()
    return True


async def async_unload_entry(hass, entry):
    """Stop publishing and unregister dynamic frontend hooks on unload."""
    from homeassistant.components import frontend

    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.stop()
    hass.data.pop(DOMAIN, None)
    frontend.remove_extra_js_url(hass, RESOURCE_URL)
    frontend.async_remove_panel(hass, ADMIN_PANEL)
    return True
