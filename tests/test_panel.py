"""Tests of the setup and of the commands behind the page in the sidebar."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component

from custom_components.mcp_access_control.const import DOMAIN

from .conftest import MakeAgent


async def test_add_and_remove(hass: HomeAssistant) -> None:
    """The integration is added without questions, once, and leaves nothing behind."""
    assert await async_setup_component(hass, "homeassistant", {})
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert DOMAIN in {api.id for api in llm.async_get_apis(hass)}
    assert "mcp-access-control" in hass.data["frontend_panels"]
    second = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert second["reason"] == "single_instance_allowed"
    assert await hass.config_entries.async_remove(result["result"].entry_id)
    assert DOMAIN not in {api.id for api in llm.async_get_apis(hass)}
    assert "mcp-access-control" not in hass.data["frontend_panels"]


async def test_page(server: HomeAssistant, make_agent: MakeAgent, hass_ws_client: Any) -> None:
    """The page sets access and instructions, which apply at once."""
    agent = await make_agent()
    client = await hass_ws_client(server)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    data = (await send("get"))["result"]
    assert set(data["access"][agent.user_id].values()) == {"none"}
    assert data["server"]["selected"] is True
    assert data["server"]["bypasses"] == []

    user = {"user": agent.user_id}
    assert (await send("set_access", **user, area="lists", level="write"))["success"]
    assert (await send("set_access", **user, area="devices", level="read"))["success"]
    assert {"ha__change_list", "ha__get_states"} <= await agent.tools()
    data = (await send("get"))["result"]
    assert data["access"][agent.user_id]["lists"] == "write"
    assert data["access"][agent.user_id]["security"] == "none"

    assert not (await send("set_access", **user, area="system", level="write"))["success"]
    assert not (await send("set_access", **user, area="nothing", level="read"))["success"]
    assert not (await send("set_access", user="gone", area="lists", level="read"))["success"]

    assert (await send("set_instructions", instructions=" Ask first. "))["success"]
    assert await agent.call("get_instructions") == {"instructions": "Ask first."}
    assert "ha__change_list" in await agent.tools()

    entry = server.config_entries.async_entries("mcp_server")[0]
    server.config_entries.async_update_entry(
        entry, data={**entry.data, "llm_hass_api": ["assist"], "require_admin": True}
    )
    status = (await send("get"))["result"]["server"]
    assert status["selected"] is False
    assert status["require_admin"] is True
    assert status["bypasses"] == ["Device control"]


async def test_page_is_for_administrators(
    server: HomeAssistant, hass_ws_client: Any, hass_read_only_access_token: str
) -> None:
    """An AI cannot give itself access through the websocket."""
    client = await hass_ws_client(server, hass_read_only_access_token)
    for command in (
        {"type": f"{DOMAIN}/get"},
        {"type": f"{DOMAIN}/set_access", "user": "x", "area": "lists", "level": "write"},
        {"type": f"{DOMAIN}/set_action", "user": "x", "action": "a.b", "allowed": True},
        {"type": f"{DOMAIN}/set_instructions", "instructions": "x"},
    ):
        await client.send_json_auto_id(command)
        assert (await client.receive_json())["error"]["code"] == "unauthorized"
