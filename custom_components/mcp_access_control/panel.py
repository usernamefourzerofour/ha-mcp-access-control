"""The page in the sidebar."""

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

PANEL_URL_PATH = "mcp-access-control"
STATIC_URL = "/mcp_access_control_static"
_STATIC_REGISTERED = f"{DOMAIN}_static_registered"


async def async_register_panel(hass: HomeAssistant, version: str) -> None:
    """Serve the page and add it to the sidebar, for administrators only."""
    if not hass.data.get(_STATIC_REGISTERED):
        # Static paths cannot be removed again, so they are registered only once.
        folder = str(Path(__file__).parent / "frontend")
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, folder, cache_headers=False)]
        )
        hass.data[_STATIC_REGISTERED] = True
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name="mcp-access-control-panel",
        sidebar_title="MCP access control",
        sidebar_icon="mdi:shield-account-outline",
        module_url=f"{STATIC_URL}/panel.js?v={version}",
        require_admin=True,
        config={},
        # "Configure" on the integration opens the page.
        config_panel_domain=DOMAIN,
        # The page leaves room for the status bar and home indicator itself.
        handle_safe_area=True,
    )


def async_unregister_panel(hass: HomeAssistant) -> None:
    """Remove the page from the sidebar."""
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
