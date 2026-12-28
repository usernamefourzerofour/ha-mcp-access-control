"""ha-mcp-access-control: choose what an AI may see and do, for each user."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, llm
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .limits import async_end_expired
from .llm_api import AccessControlAPI
from .panel import async_register_panel, async_unregister_panel
from .websocket import async_register_commands

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket commands for the panel."""
    async_register_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the LLM API and the panel."""
    entry.async_on_unload(llm.async_register_api(hass, AccessControlAPI(hass, entry)))
    # Access that ended while Home Assistant was off, and from now on.
    async_end_expired(hass, entry)
    entry.async_on_unload(
        async_track_time_interval(
            hass, callback(lambda _now: async_end_expired(hass, entry)), timedelta(minutes=1)
        )
    )
    integration = await async_get_integration(hass, DOMAIN)
    await async_register_panel(hass, str(integration.version))
    entry.async_on_unload(lambda: async_unregister_panel(hass))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the entry. What was registered is removed by async_on_unload."""
    return True
