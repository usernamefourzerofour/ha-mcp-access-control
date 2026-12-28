"""Fixtures: a Home Assistant with its MCP server serving only this integration."""

from collections.abc import Awaitable, Callable
from datetime import timedelta
import json
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser

from custom_components.mcp_access_control.const import DOMAIN


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Use a temporary config folder; the shopping list saves its items there."""
    return hass_tmp_config_dir


@pytest.fixture
async def server(recorder_mock: None, hass: HomeAssistant) -> HomeAssistant:
    """Set up the integration, the MCP server and things to read and control."""
    assert await async_setup_component(hass, "homeassistant", {})
    for domain in ("api", "system_log", "config", "history", "repairs", "search", "trace"):
        assert await async_setup_component(hass, domain, {})
    template = {
        "switch": [{"name": "Plug", "turn_on": [], "turn_off": []}],
        "cover": [
            {"name": n, "device_class": c, "open_cover": [], "close_cover": []}
            for n, c in (("Blind", "blind"), ("Garage", "garage"))
        ]
        + [{"name": "Mystery", "open_cover": [], "close_cover": []}],
        "lock": [{"name": "Door", "state": "{{ true }}", "lock": [], "unlock": []}],
        "sensor": [{"name": "Outdoor", "state": "3"}],
    }
    assert await async_setup_component(hass, "template", {"template": [template]})
    assert await async_setup_component(
        hass, "script", {"script": {"good_night": {"alias": "Good night", "sequence": []}}}
    )
    for domain in ("shopping_list", DOMAIN):
        entry = MockConfigEntry(domain=domain)
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    mcp_server = MockConfigEntry(
        domain="mcp_server",
        minor_version=4,
        data={
            "all_llm_apis": False,
            "llm_hass_api": [DOMAIN],
            "require_admin": False,
            "read_only": False,
        },
    )
    mcp_server.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mcp_server.entry_id)
    await hass.async_block_till_done()
    return hass


class Agent:
    """An AI signed in as one user."""

    def __init__(self, hass: HomeAssistant, client: Any, user_id: str) -> None:
        """Initialize the agent."""
        self.hass = hass
        self.client = client
        self.user_id = user_id

    def give(self, **levels: str) -> None:
        """Replace the access of the user."""
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        access = {**entry.options.get("access", {}), self.user_id: levels}
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, "access": access}
        )

    async def rpc(self, method: str, params: dict | None = None) -> Any:
        """Send one MCP request."""
        response = await self.client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={"accept": "application/json"},
        )
        assert response.status == 200
        return (await response.json())["result"]

    async def tools(self) -> set[str]:
        """Return the names of the tools."""
        return {tool["name"] for tool in (await self.rpc("tools/list"))["tools"]}

    async def call(self, tool: str, **arguments: Any) -> Any:
        """Call a tool that must succeed and return its data."""
        result = await self.rpc("tools/call", {"name": f"ha__{tool}", "arguments": arguments})
        assert not result.get("isError"), result
        return json.loads(result["content"][0]["text"])

    async def fail(self, tool: str, **arguments: Any) -> str:
        """Call a tool that must fail and return the message."""
        result = await self.rpc("tools/call", {"name": f"ha__{tool}", "arguments": arguments})
        assert result["isError"] is True, result
        return result["content"][0]["text"]


type MakeAgent = Callable[..., Awaitable[Agent]]


@pytest.fixture
def make_agent(server: HomeAssistant, hass_client: Any) -> MakeAgent:
    """Return a function that signs in as a new user with some access."""

    async def make(group_id: str = "system-users", **levels: str) -> Agent:
        group = await server.auth.async_get_group(group_id)
        user = MockUser(groups=[group]).add_to_hass(server)
        token = await server.auth.async_create_refresh_token(
            user, "https://example.com/app", access_token_expiration=timedelta(days=1)
        )
        client = await hass_client(server.auth.async_create_access_token(token))
        agent = Agent(server, client, user.id)
        if levels:
            agent.give(**levels)
        return agent

    return make
