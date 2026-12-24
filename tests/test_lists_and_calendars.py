"""Tests of the tools for lists and calendars."""

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from .conftest import MakeAgent


async def test_change_list(make_agent: MakeAgent) -> None:
    """Items are added, completed, reopened, renamed and removed."""
    agent = await make_agent(lists="write")
    name = (await agent.call("get_list_items"))["lists"][0]["name"]

    async def change(change: str, *items: str, **more: str) -> list[str]:
        result = await agent.call("change_list", list=name, change=change, items=items, **more)
        return result["open_items"]

    async def fail(change: str, *items: str, **more: str) -> str:
        return await agent.fail("change_list", list=name, change=change, items=items, **more)

    assert await change("add", "Oat milk", "Bread") == ["Oat milk", "Bread"]
    assert await change("complete", "bread") == ["Oat milk"]
    # The open one is completed, not the one with the same text that is already completed.
    assert await change("add", "Bread") == ["Oat milk", "Bread"]
    assert await change("complete", "Bread") == ["Oat milk"]
    assert "No item" in await fail("complete", "Bread")
    assert await change("remove", "Bread") == ["Oat milk"]
    assert await change("reopen", "Bread") == ["Oat milk", "Bread"]
    assert await change("update", "Bread", rename="Rye bread") == ["Oat milk", "Rye bread"]
    # A typing error in one item changes nothing.
    assert "Nothing was changed" in await fail("remove", "Rye bread", "Jam")
    assert "due" in await fail("complete", "Rye bread", due="2026-01-31")
    assert "Give rename" in await fail("update", "Rye bread")
    assert await change("remove", "Rye bread", "Oat milk") == []
    assert (await agent.call("get_list_items", list=name, status="all"))["lists"][0]["items"] == []
    assert "Available" in await agent.fail("get_list_items", list="Nothing")


async def test_read_only_list(make_agent: MakeAgent) -> None:
    """Reading a list does not give a way to change it."""
    agent = await make_agent(lists="read")
    await agent.call("get_list_items")
    assert "not found" in await agent.fail("change_list", list="x", change="add", items=["x"])


async def test_calendar(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """Events are created and read."""
    assert await async_setup_component(server, "calendar", {})
    # The calendar is saved here, and the tests do not create the folder.
    folder = Path(server.config.path(".storage"))
    await server.async_add_executor_job(lambda: folder.mkdir(exist_ok=True))
    entry = MockConfigEntry(
        domain="local_calendar", data={"calendar_name": "Family", "storage_key": "family"}
    )
    entry.add_to_hass(server)
    assert await server.config_entries.async_setup(entry.entry_id)
    await server.async_block_till_done()
    agent = await make_agent(calendars="write")
    for summary, start, end in (
        ("Holiday", "2030-01-02", "2030-01-03"),
        ("Dentist", "2030-01-03T10:00:00", "2030-01-03T11:00:00"),
    ):
        await agent.call("create_event", calendar="family", summary=summary, start=start, end=end)
    mixed = {"start": "2030-01-02", "end": "2030-01-03T10:00:00"}
    assert "both" in await agent.fail("create_event", calendar="family", summary="x", **mixed)
    result = await agent.call("get_events", start="2030-01-01")
    assert [event["summary"] for event in result["calendars"][0]["events"]] == [
        "Holiday",
        "Dentist",
    ]
    assert (await agent.call("get_events", start="2030-01-01", days=1))["calendars"][0][
        "events"
    ] == []
    assert "not a date" in await agent.fail("get_events", start="soon")
    agent.give(calendars="read")
    assert "ha__create_event" not in await agent.tools()
