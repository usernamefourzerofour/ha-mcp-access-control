"""Tests of the actions that an administrator chooses by name."""

from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv
import pytest
import voluptuous as vol

from custom_components.mcp_access_control.actions import can_be_chosen
from custom_components.mcp_access_control.const import DOMAIN

from .conftest import Agent, MakeAgent

TOOLS = {"ha__list_actions", "ha__call_action"}


def allow(agent: Agent, *actions: str) -> None:
    """Choose the actions of the user."""
    entry = agent.hass.config_entries.async_entries(DOMAIN)[0]
    agent.hass.config_entries.async_update_entry(
        entry, options={**entry.options, "actions": {agent.user_id: list(actions)}}
    )


@pytest.fixture
def calls(server: HomeAssistant) -> list[ServiceCall]:
    """Register the actions of an integration that knows nothing about this one."""
    calls: list[ServiceCall] = []

    async def look_up(call: ServiceCall) -> dict[str, Any]:
        calls.append(call)
        return {"data": dict(call.data)}

    async def change(call: ServiceCall) -> None:
        calls.append(call)

    async def refuse(call: ServiceCall) -> None:
        raise Unauthorized

    server.services.async_register(
        "other",
        "look_up",
        look_up,
        vol.Schema({vol.Optional("entity_id"): cv.entity_ids, vol.Optional("text"): str}),
        SupportsResponse.ONLY,
    )
    server.services.async_register("other", "change", change)
    server.services.async_register("other", "refuse", refuse)
    return calls


async def test_only_chosen_actions(make_agent: MakeAgent, calls: list[ServiceCall]) -> None:
    """Only the user that an action was chosen for can run it, and only while it is chosen."""
    agent = await make_agent(other="read")
    stranger = await make_agent("system-admin", other="read")
    assert not TOOLS & await agent.tools()
    allow(agent, "other.look_up", "other.gone", "homeassistant.restart")
    assert await agent.tools() >= TOOLS
    assert not TOOLS & await stranger.tools()
    actions = (await agent.call("list_actions"))["actions"]
    assert [(a["action"], a["only_returns_data"]) for a in actions] == [("other.look_up", True)]

    result = await agent.call("call_action", action="other.look_up", data={"text": "hello"})
    assert result == {"success": True, "response": {"data": {"text": "hello"}}}
    # The integration knows who asks.
    assert calls[0].context.user_id == agent.user_id
    for action in ("other.change", "other.gone", "homeassistant.restart", "nothing"):
        assert "Not found" in await agent.fail("call_action", action=action)
    assert "text" in await agent.fail("call_action", action="other.look_up", data={"text": []})
    allow(agent)
    assert not TOOLS & await agent.tools()
    assert len(calls) == 1


async def test_without_an_answer(make_agent: MakeAgent, calls: list[ServiceCall]) -> None:
    """An action can have no answer, and its integration can refuse the user."""
    agent = await make_agent()
    allow(agent, "other.change", "other.refuse")
    assert await agent.call("call_action", action="other.change") == {"success": True}
    assert "refused this user" in await agent.fail("call_action", action="other.refuse")


async def test_hidden_entities(make_agent: MakeAgent, calls: list[ServiceCall]) -> None:
    """An action cannot reach a hidden entity, which looks like one that does not exist."""
    agent = await make_agent(other="read")
    allow(agent, "other.look_up", "other.change")
    ids = {"entity_id": ["sensor.outdoor"]}
    await agent.call("call_action", action="other.look_up", data=ids)
    assert len(calls) == 1
    for data in (
        {"entity_id": "lock.door"},
        {"entity_id": "sensor.outdoor, lock.door"},
        {"nested": [{"anything": "lock.door"}]},
        {"entity_id": "lock.gone"},
        {"entity_id": "all"},
    ):
        assert "Not found" in await agent.fail("call_action", action="other.change", data=data)
    for data in ({"area_id": "hall"}, {"target": {"entity_id": "sensor.outdoor"}}):
        assert "entity_id" in await agent.fail("call_action", action="other.change", data=data)
    for data in ({"text": "{{ states('lock.door') }}"}, {"text": ["{% set x = 1 %}"]}):
        assert "Templates" in await agent.fail("call_action", action="other.change", data=data)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "action",
    [
        "homeassistant.turn_on",
        "homeassistant.restart",
        "conversation.process",
        "lock.unlock",
        "cover.open_cover",
        "script.turn_on",
        "other.reload",
        "other.reload_all",
        "other",
        "",
    ],
)
def test_never(action: str) -> None:
    """Some actions can never be chosen."""
    assert not can_be_chosen(action)


async def test_page(
    server: HomeAssistant, make_agent: MakeAgent, calls: list[ServiceCall], hass_ws_client: Any
) -> None:
    """An administrator chooses the actions on the page."""
    agent = await make_agent(lists="read")
    client = await hass_ws_client(server)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    data = (await send("get"))["result"]
    names = {item["action"] for item in data["actions"]}
    assert {"other.look_up", "other.change"} <= names
    assert all(can_be_chosen(name) for name in names)
    assert data["allowed_actions"][agent.user_id] == []
    choice = {"user": agent.user_id, "action": "other.look_up"}
    assert (await send("set_action", **choice, allowed=True))["success"]
    assert await agent.tools() >= TOOLS
    data = (await send("get"))["result"]
    assert data["allowed_actions"][agent.user_id] == ["other.look_up"]
    assert data["access"][agent.user_id]["lists"] == "read"
    assert (await send("set_action", **choice, allowed=False))["success"]
    assert not TOOLS & await agent.tools()
    for change in ({"user": "gone"}, {"action": "homeassistant.restart"}, {"action": "no.such"}):
        assert not (await send("set_action", **{**choice, **change}, allowed=True))["success"]
