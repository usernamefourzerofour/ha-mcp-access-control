"""Tests of access that ends by itself."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockUser, async_fire_time_changed

from custom_components.mcp_access_control.const import DOMAIN

from .conftest import Agent, MakeAgent
from .test_toolsets import READS, FakeAPI, FakeTool


@pytest.fixture
async def send(server: HomeAssistant, hass_ws_client: Any) -> Any:
    """Return a function that sends a command as the page does."""
    group = await server.auth.async_get_group("system-admin")
    user = MockUser(groups=[group]).add_to_hass(server)
    token = await server.auth.async_create_refresh_token(
        user, "https://example.com/app", access_token_expiration=timedelta(days=1)
    )

    async def _send(command: str, **data: Any) -> dict[str, Any]:
        # A new one each time: Home Assistant closes a connection when the clock jumps.
        client = await hass_ws_client(server, server.auth.async_create_access_token(token))
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        answer = await client.receive_json()
        await client.close()
        return answer

    return _send


def _area(agent: Agent, area: str, minutes: int | None, **more: str) -> dict[str, Any]:
    return {"user": agent.user_id, "kind": "area", "key": area, "minutes": minutes, **more}


@pytest.mark.parametrize("tick", [False, True])
async def test_ends_on_time(
    server: HomeAssistant,
    make_agent: MakeAgent,
    send: Any,
    freezer: FrozenDateTimeFactory,
    tick: bool,
) -> None:
    """Access ends at the time, before and after the end is saved. The rest stays."""
    agent = await make_agent(lists="write", security="write", calendars="read")
    assert (await send("set_limit", **_area(agent, "lists", 60, then="read")))["success"]
    assert (await send("set_limit", **_area(agent, "security", 60)))["success"]
    limits = (await send("get"))["result"]["limits"][agent.user_id]["area"]
    assert limits["lists"]["until"] == pytest.approx(dt_util.utcnow().timestamp() + 3600, abs=5)
    assert {"ha__change_list", "ha__control_security"} <= await agent.tools()

    freezer.tick(timedelta(minutes=59))
    assert {"ha__change_list", "ha__control_security"} <= await agent.tools()
    freezer.tick(timedelta(minutes=1, seconds=1))
    if tick:
        async_fire_time_changed(server, dt_util.utcnow() + timedelta(minutes=1))
        await server.async_block_till_done()
        # A clock that goes back does not open it again.
        freezer.tick(timedelta(hours=-1))
    tools = await agent.tools()
    assert not {"ha__change_list", "ha__control_security"} & tools
    assert {"ha__get_list_items", "ha__get_events"} <= tools
    assert (await agent.call("get_states", domain="lock"))["total"] == 0
    data = (await send("get"))["result"]
    assert data["limits"][agent.user_id]["area"] == {}
    assert data["access"][agent.user_id]["lists"] == "read"
    assert data["access"][agent.user_id]["security"] == "none"

    # Removing the limit of what has ended does not open it.
    assert not (await send("set_limit", **_area(agent, "security", None)))["success"]
    assert "ha__control_security" not in await agent.tools()


async def test_new_choice_and_no_limit(
    make_agent: MakeAgent, send: Any, freezer: FrozenDateTimeFactory
) -> None:
    """A new choice, or no limit, lasts."""
    agent = await make_agent(lists="write", calendars="write", devices="write")
    for area in ("lists", "calendars", "devices"):
        assert (await send("set_limit", **_area(agent, area, 15)))["success"]
    assert (await send("set_limit", **_area(agent, "lists", None)))["success"]
    new = {"user": agent.user_id, "area": "calendars", "level": "read"}
    assert (await send("set_access", **new))["success"]
    freezer.tick(timedelta(hours=1))
    assert (await send("set_access", **{**new, "area": "media"}))["success"]
    access = (await send("get"))["result"]["access"][agent.user_id]
    assert (access["lists"], access["calendars"]) == ("write", "read")
    assert access["devices"] == "none"
    # Also a new choice after the old one ended.
    assert (await send("set_access", **{**new, "area": "devices"}))["success"]
    assert (await send("get"))["result"]["access"][agent.user_id]["devices"] == "read"


async def test_refused(make_agent: MakeAgent, send: Any) -> None:
    """A limit cannot give access."""
    agent = await make_agent(lists="read")
    for bad in (
        _area(agent, "security", 15),
        _area(agent, "nothing", 15),
        _area(agent, "lists", 0),
        _area(agent, "lists", 15, then="write"),
        _area(agent, "lists", 15, then="read"),
        {**_area(agent, "lists", 15), "user": "gone"},
    ):
        assert not (await send("set_limit", **bad))["success"], bad


async def test_unreadable_limit_has_ended(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """Something wrong in the settings closes the access instead of opening it."""
    agent = await make_agent(lists="write")
    entry = server.config_entries.async_entries(DOMAIN)[0]
    limits = {agent.user_id: {"area": {"lists": {"until": "soon"}}}}
    server.config_entries.async_update_entry(entry, options={**entry.options, "limits": limits})
    assert await agent.tools() == set()


async def test_tools_of_other_integrations(
    server: HomeAssistant, make_agent: MakeAgent, send: Any, freezer: FrozenDateTimeFactory
) -> None:
    """Tools end as well, and choosing them one by one keeps the time but leaves nothing."""
    names = [FakeTool("router_status", READS), FakeTool("router_more", READS), FakeTool("reboot")]
    llm.async_register_api(server, FakeAPI(server, "router", names))
    agent = await make_agent()
    user = {"user": agent.user_id}
    limit = {**user, "kind": "toolset", "key": "router", "minutes": 60, "then": "read"}
    assert not (await send("set_limit", **limit))["success"]
    assert (await send("set_toolset", **user, toolset="router", level="write"))["success"]
    assert (await send("set_limit", **limit))["success"]
    freezer.tick(timedelta(minutes=61))
    assert {"router_status", "router_more"} <= await agent.tools()
    assert "reboot" not in await agent.tools()

    assert (await send("set_toolset", **user, toolset="router", level="write"))["success"]
    freezer.tick(timedelta(minutes=61))
    assert "reboot" in await agent.tools()
    assert (await send("set_limit", **limit))["success"]
    tool = {**user, "toolset": "router", "tool": "router_more", "allowed": False}
    assert (await send("set_tool", **tool))["success"]
    assert not (await send("set_limit", **limit))["success"]
    assert {"router_status", "reboot"} <= await agent.tools()
    freezer.tick(timedelta(minutes=61))
    assert await agent.tools() == set()
    # Ticking one after the end starts from nothing, without the old limit.
    assert (await send("set_tool", **{**tool, "allowed": True}))["success"]
    assert "router_more" in await agent.tools()
    assert "router_status" not in await agent.tools()


async def test_ended_while_off(
    server: HomeAssistant, make_agent: MakeAgent, send: Any, freezer: FrozenDateTimeFactory
) -> None:
    """The end is saved when the integration starts."""
    agent = await make_agent(lists="write")
    assert (await send("set_limit", **_area(agent, "lists", 15)))["success"]
    entry = server.config_entries.async_entries(DOMAIN)[0]
    assert await server.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=1))
    assert await server.config_entries.async_setup(entry.entry_id)
    assert entry.options["access"][agent.user_id]["lists"] == "none"
