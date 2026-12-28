"""Tests of creating and editing automations, scripts and scenes."""

from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.mcp_access_control.const import DOMAIN

from .conftest import MakeAgent

SCRIPT = {
    "alias": "Bin day",
    "sequence": [{"action": "script.turn_on", "target": {"entity_id": "{{ 'script.' ~ 'a' }}"}}],
}
AUTOMATION = {
    "alias": "Morning",
    "triggers": [{"trigger": "time", "at": "07:00:00"}],
    "actions": [{"delay": 1}],
}
SCENE = {"name": "Cosy", "entities": {"switch.plug": "on"}}
FILES = ("automations", "scripts", "scenes")


@pytest.fixture
def files(server: HomeAssistant, tmp_path: Path) -> Path:
    """Use an empty folder with a configuration that includes the files of the editor."""
    server.config.config_dir = str(tmp_path)
    lines = [f"{name[:-1]}: !include {name}.yaml" for name in FILES]
    lines.append("script other: {good_night: {sequence: []}}")
    (tmp_path / "configuration.yaml").write_text("\n".join(lines))
    (tmp_path / "automations.yaml").write_text("- id: '1'\n  alias: Mine\n  triggers: []\n")
    (tmp_path / "scripts.yaml").write_text("mine:\n  sequence: []\n")
    (tmp_path / "scenes.yaml").write_text("")
    return tmp_path


@pytest.fixture
async def home(files: Path, server: HomeAssistant) -> HomeAssistant:
    """Return Home Assistant with everything in the files loaded."""
    assert await async_setup_component(server, "automation", {})
    assert await async_setup_component(server, "scene", {})
    await server.async_block_till_done()
    for name in FILES:
        await server.services.async_call(name[:-1], "reload", blocking=True)
    assert server.states.get("automation.mine") and server.states.get("script.mine")
    return server


@pytest.fixture
async def send(home: HomeAssistant, hass_ws_client: Any) -> Any:
    """Return a function that sends a command as the page does."""
    client = await hass_ws_client(home)

    async def _send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    return _send


@pytest.mark.parametrize(
    ("kind", "config", "name_key"),
    [("automation", AUTOMATION, "alias"), ("script", SCRIPT, "alias"), ("scene", SCENE, "name")],
)
async def test_create_edit_undo(
    home: HomeAssistant,
    files: Path,
    make_agent: MakeAgent,
    send: Any,
    kind: str,
    config: dict[str, Any],
    name_key: str,
) -> None:
    """What is saved is loaded at once, leaves the rest alone, and can be undone."""
    path = files / f"{kind}s.yaml"
    original = load_yaml(str(path))
    agent = await make_agent(automations="write", devices="read")
    saved = await agent.call("save_automation", kind=kind, config=config)
    assert saved["created"] is True
    entity_id = saved["saved"]
    assert home.states.get(entity_id).name == config[name_key]
    assert (await agent.call(f"{kind}__get_config", entity_id=entity_id))["config"]

    new = {**config, name_key: "New name", "id": "1", "icon": "mdi:leaf"}
    new.pop("icon") if kind == "automation" else None
    edited = await agent.call("save_automation", kind=kind, entity_id=entity_id, config=new)
    assert edited == {"saved": entity_id, "created": False}
    assert home.states.get(entity_id).name == "New name"
    if kind != "scene":
        assert home.states.get(f"{kind}.mine")

    second, first = (await send("get"))["result"]["changes"]
    assert (first["created"], second["created"]) == (True, False)
    assert first["user"] == agent.user_id and first["name"] == config[name_key]
    assert "changed in the meantime" in (await send("undo", change=first["id"]))["error"]["message"]
    assert (await send("undo", change=second["id"]))["success"]
    assert home.states.get(entity_id).name == config[name_key]
    assert (await send("undo", change=first["id"]))["success"]
    assert home.states.get(entity_id) is None
    assert load_yaml(str(path)) == (original or ([] if kind == "scene" else original))
    assert (await send("get"))["result"]["changes"] == []
    assert not (await send("undo", change=first["id"]))["success"]


async def test_refused(home: HomeAssistant, files: Path, make_agent: MakeAgent) -> None:
    """What is wrong, not allowed or not from the editor changes nothing."""
    before = {name: (files / f"{name}.yaml").read_text() for name in FILES}
    agent = await make_agent(automations="read")
    assert "ha__save_automation" not in await agent.tools()
    assert "not found" in await agent.fail("save_automation", kind="script", config=SCRIPT)
    agent.give(automations="write")
    for kind, config, entity_id in (
        ("script", {"alias": "Bad", "sequence": [{"nonsense": 1}]}, None),
        ("script", {"sequence": []}, None),
        ("script", {"alias": "Mine", "sequence": []}, None),
        # Set up in another way than with the editor.
        ("script", {"alias": "Other", "sequence": []}, "script.good_night"),
        ("script", SCRIPT, "script.gone"),
        ("script", SCRIPT, "automation.mine"),
        ("automation", {"alias": "Bad", "triggers": [{"trigger": "nope"}], "actions": []}, None),
        ("scene", {"name": "Bad"}, None),
        ("scene", {**SCENE, "platform": "homeassistant"}, None),
        ("group", SCRIPT, None),
    ):
        extra = {"entity_id": entity_id} if entity_id else {}
        await agent.fail("save_automation", kind=kind, config=config, **extra)
    assert before == {name: (files / f"{name}.yaml").read_text() for name in FILES}


async def test_file_is_not_included(
    home: HomeAssistant, files: Path, make_agent: MakeAgent
) -> None:
    """Nothing is left in a file that Home Assistant does not load."""
    (files / "configuration.yaml").write_text("script:\n")
    agent = await make_agent(automations="write")
    error = await agent.fail("save_automation", kind="script", config=SCRIPT)
    assert "does not load scripts.yaml" in error
    assert set(load_yaml(str(files / "scripts.yaml"))) == {"mine"}


async def test_upgrade_does_not_give_more(hass: HomeAssistant) -> None:
    """Write access from before it included editing becomes read access."""
    assert await async_setup_component(hass, "homeassistant", {})
    access = {"a": {"automations": "write", "lists": "write"}, "b": {"automations": "read"}}
    entry = MockConfigEntry(domain=DOMAIN, options={"access": access, "instructions": "Hi"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.minor_version == 3
    assert entry.options["access"]["a"] == {"automations": "read", "lists": "write"}
    assert entry.options["access"]["b"] == {"automations": "read"}
    assert entry.options["instructions"] == "Hi"
