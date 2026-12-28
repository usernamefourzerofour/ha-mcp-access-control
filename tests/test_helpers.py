"""Tests of helpers: their value, and creating and editing them."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.mcp_access_control.areas import HELPER_DOMAINS, area_of
from custom_components.mcp_access_control.const import DOMAIN

from .conftest import MakeAgent

# What to create, what to change, an action and its fields.
CASES: dict[str, tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]] = {
    "input_boolean": ({}, {}, "turn_on", {}),
    "input_button": ({}, {}, "press", {}),
    "input_datetime": ({"has_time": True}, {"has_date": True}, "set_datetime", {"time": "07:30"}),
    "input_number": ({"min": 0, "max": 10}, {"max": 20}, "set_value", {"value": 5}),
    "input_select": ({"options": ["a", "b"]}, {"options": ["c"]}, "select_next", {}),
    "input_text": ({}, {"max": 20}, "set_value", {"value": "Hi"}),
    "counter": ({"step": 2}, {"maximum": 9}, "increment", {}),
    "schedule": (
        {"monday": [{"from": "08:00:00", "to": "10:00:00"}]},
        {"sunday": [{"from": "08:00:00", "to": "24:00:00"}]},
        "",
        {},
    ),
    "timer": ({"duration": "00:05:00"}, {"duration": "01:00:00"}, "start", {}),
}


@pytest.fixture
async def home(server: HomeAssistant) -> HomeAssistant:
    """Set up every kind of helper, one of them in YAML."""
    for kind in HELPER_DOMAINS:
        config = {"yaml": {"name": "From YAML"}} if kind == "input_boolean" else {}
        assert await async_setup_component(server, kind, {kind: config})
    await server.async_block_till_done()
    return server


def test_every_kind_is_tested() -> None:
    """The cases cover the whole list."""
    assert set(CASES) == set(HELPER_DOMAINS)


@pytest.mark.parametrize("kind", HELPER_DOMAINS)
async def test_create_edit_control_undo(
    home: HomeAssistant, make_agent: MakeAgent, hass_ws_client: Any, kind: str
) -> None:
    """A helper is there at once, can be changed, and every change can be undone."""
    client = await hass_ws_client(home)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": command, **data})
        return await client.receive_json()

    first, change, action, data = CASES[kind]
    agent = await make_agent(helpers="write")
    config = {"name": "Garden", **first}
    saved = await agent.call("save_helper", kind=kind, config=config)
    entity_id = f"{kind}.garden"
    assert saved == {"saved": entity_id, "created": True}
    assert home.states.get(entity_id).name == "Garden"
    assert area_of(home, entity_id) == "helpers"
    if action:
        old = home.states.get(entity_id)
        call = {"action": f"{kind}.{action}", "entity_id": [entity_id], "data": data}
        await agent.call("control_helpers", **call)
        assert home.states.get(entity_id) != old

    before = (await agent.call("get_helper_config", entity_id=entity_id))["config"]
    assert before.items() >= {"name": "Garden"}.items() and "id" not in before
    new = {**before, "name": "Yard", **change, "id": "other"}
    saved = await agent.call("save_helper", kind=kind, entity_id=entity_id, config=new)
    assert saved == {"saved": entity_id, "created": False}
    after = (await agent.call("get_helper_config", entity_id=entity_id))["config"]
    assert after["name"] == "Yard" and after != before
    # The page for helpers in Home Assistant shows the same.
    (item,) = (await send(f"{kind}/list"))["result"]
    assert item["name"] == "Yard" and item["id"] == "garden"

    edited, created = (await send(f"{DOMAIN}/get"))["result"]["changes"]
    assert (created["created"], edited["created"]) == (True, False)
    assert not (await send(f"{DOMAIN}/undo", change=created["id"]))["success"]
    assert (await send(f"{DOMAIN}/undo", change=edited["id"]))["success"]
    assert (await agent.call("get_helper_config", entity_id=entity_id))["config"] == before
    assert (await send(f"{DOMAIN}/undo", change=created["id"]))["success"]
    assert home.states.get(entity_id) is None
    assert (await send(f"{kind}/list"))["result"] == []


async def test_refused(home: HomeAssistant, make_agent: MakeAgent) -> None:
    """What is wrong, not allowed or not from the page for helpers changes nothing."""
    agent = await make_agent(helpers="read")
    toggle = {"kind": "input_boolean", "config": {"name": "Garden"}}
    assert "not found" in await agent.fail("save_helper", **toggle)
    call = {"action": "input_boolean.turn_on", "entity_id": ["input_boolean.yaml"]}
    assert "not found" in await agent.fail("control_helpers", **call)
    assert (await agent.call("get_states", domain="input_boolean"))["total"] == 1

    agent.give(helpers="write")
    await agent.call("control_helpers", **call)
    assert home.states.get("input_boolean.yaml").state == "on"
    for kind, config, entity_id in (
        ("input_boolean", {}, None),
        ("input_boolean", {"name": "A", "nonsense": 1}, None),
        ("input_number", {"name": "A", "min": 5, "max": 1}, None),
        ("input_boolean", {"name": "A"}, "input_boolean.yaml"),
        ("input_boolean", {"name": "A"}, "input_boolean.gone"),
        ("input_boolean", {"name": "A"}, "switch.plug"),
        ("person", {"name": "A"}, None),
    ):
        extra = {"entity_id": entity_id} if entity_id else {}
        await agent.fail("save_helper", kind=kind, config=config, **extra)
    for entity_id in ("input_boolean.yaml", "switch.plug", "nothing"):
        await agent.fail("get_helper_config", entity_id=entity_id)
    states = await agent.call("get_states")
    assert [state["entity_id"] for state in states["states"]] == ["input_boolean.yaml"]


async def test_not_loaded(make_agent: MakeAgent) -> None:
    """A kind that Home Assistant has not loaded is refused."""
    agent = await make_agent(helpers="write")
    error = await agent.fail("save_helper", kind="input_text", config={"name": "A"})
    assert "not available" in error


async def test_upgrade_keeps_what_could_be_read(hass: HomeAssistant) -> None:
    """Helpers get the access they had as a part of everything else, also the time limit."""
    assert await async_setup_component(hass, "homeassistant", {})
    limit = {"until": 9e9, "then": "none"}
    options = {
        "access": {"a": {"other": "read"}, "b": {"other": "none"}, "c": {"lists": "write"}},
        "limits": {"a": {"area": {"other": limit}, "toolset": {}}},
    }
    entry = MockConfigEntry(domain=DOMAIN, minor_version=2, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.options["access"] == {
        "a": {"other": "read", "helpers": "read"},
        "b": {"other": "none", "helpers": "none"},
        "c": {"lists": "write"},
    }
    assert entry.options["limits"]["a"]["area"] == {"other": limit, "helpers": limit}
