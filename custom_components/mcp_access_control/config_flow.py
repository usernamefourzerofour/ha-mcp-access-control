"""Config flow. The settings are on the page in the sidebar."""

from typing import Any, override

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import API_NAME, DOMAIN


class AccessControlConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the integration."""

    # See async_migrate_entry.
    MINOR_VERSION = 2

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Create the entry."""
        if user_input is not None:
            return self.async_create_entry(title=API_NAME, data={})
        return self.async_show_form(step_id="user")
