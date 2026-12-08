"""The calendar entity: event loading, filtering, and HTML cleanup.

_fetch_rss_reflections is patched to return no reflections in every test
here so the suite never makes a real network call and stays deterministic;
its own parsing logic is covered separately in test_rss_reflections.py.
"""
import asyncio
import datetime
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.catholic_calendar.calendar import (
    CatholicCalendar,
    async_setup_entry,
)
from custom_components.catholic_calendar.const import DOMAIN


def _entity(hass) -> CatholicCalendar:
    return CatholicCalendar(name="Catholic Calendar", unique_id="entry-1", hass=hass)


async def _set_up_entry(hass) -> str:
    """Set the integration up the way the UI does and return the calendar's entity ID."""
    entry = MockConfigEntry(domain=DOMAIN, title="Catholic Calendar", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id("calendar", DOMAIN, entry.entry_id)
    assert entity_id is not None
    return entity_id


@pytest.fixture(autouse=True)
def no_rss(hass):
    with patch(
        "custom_components.catholic_calendar.calendar.CatholicCalendar._fetch_rss_reflections",
        AsyncMock(return_value={}),
    ):
        yield


async def test_async_setup_entry_adds_one_entity_named_after_the_entry(hass):
    entry = type("Entry", (), {"title": "My Parish Calendar", "entry_id": "abc123"})()
    added: list = []

    await async_setup_entry(hass, entry, lambda entities, **_: added.extend(entities))

    assert len(added) == 1
    entity = added[0]
    assert isinstance(entity, CatholicCalendar)
    assert entity.name == "My Parish Calendar"
    assert entity.unique_id == "abc123"


async def test_async_setup_entry_falls_back_to_a_default_name(hass):
    entry = type("Entry", (), {"title": None, "entry_id": "abc123"})()
    added: list = []

    await async_setup_entry(hass, entry, lambda entities, **_: added.extend(entities))

    assert added[0].name == "Catholic Calendar"


async def test_load_year_populates_and_sorts_events(hass):
    entity = _entity(hass)
    await entity.async_load_year(2026)

    assert 2026 in entity._years_loaded
    assert entity._events
    starts = [event.start for event in entity._events]
    assert starts == sorted(starts)
    christmas = [e for e in entity._events if e.summary == "Christmas"]
    assert len(christmas) == 1
    assert christmas[0].start == datetime.date(2026, 12, 25)
    assert christmas[0].end == datetime.date(2026, 12, 26)


async def test_load_year_is_idempotent(hass):
    entity = _entity(hass)
    await entity.async_load_year(2026)
    count_after_first_load = len(entity._events)
    await entity.async_load_year(2026)
    assert len(entity._events) == count_after_first_load


async def test_concurrent_loads_of_one_year_add_its_events_once(hass):
    # A poll and a calendar view can ask for the same year at the same time.
    entity = _entity(hass)
    await asyncio.gather(entity.async_load_year(2026), entity.async_load_year(2026))

    christmas = [e for e in entity._events if e.summary == "Christmas"]
    assert len(christmas) == 1
    assert entity._years_loaded == [2026]


async def test_setup_fills_the_state_without_a_calendar_view(hass, freezer):
    # Noon on Christmas Day in US/Pacific, the time zone of the hass fixture.
    # Nothing here calls async_get_events, which is what a calendar card does;
    # the entity's own update has to load the events behind its state.
    freezer.move_to("2026-12-25 20:00:00+00:00")

    entity_id = await _set_up_entry(hass)

    state = hass.states.get(entity_id)
    assert state.state == "on"
    assert state.attributes["message"] == "Christmas"
    assert state.attributes["all_day"] is True
    assert state.attributes["start_time"] == "2026-12-25 00:00:00"


@pytest.mark.parametrize(
    ("now", "expected_years"),
    [
        ("2026-06-15 19:00:00+00:00", [2026]),
        ("2026-12-24 20:00:00+00:00", [2026]),
        ("2026-12-25 20:00:00+00:00", [2026, 2027]),
    ],
)
async def test_update_loads_the_next_year_only_in_late_december(
    hass, freezer, now, expected_years
):
    freezer.move_to(now)
    entity = _entity(hass)

    await entity.async_update()

    assert sorted(entity._years_loaded) == expected_years


async def test_polling_keeps_the_state_current_as_the_date_changes(hass, freezer):
    # Noon on 3 September in US/Pacific; a day later the state has to show
    # 4 September without anything calling async_get_events.
    freezer.move_to("2026-09-03 19:00:00+00:00")
    entity_id = await _set_up_entry(hass)
    assert hass.states.get(entity_id).attributes["start_time"] == "2026-09-03 00:00:00"

    freezer.tick(datetime.timedelta(days=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).attributes["start_time"] == "2026-09-04 00:00:00"


async def test_event_property_returns_the_first_future_event(hass):
    entity = _entity(hass)
    entity._events = [
        _fake_event(datetime.date(2020, 1, 1)),
        _fake_event(datetime.date(2099, 1, 1)),
        _fake_event(datetime.date(2099, 6, 1)),
    ]
    assert entity.event.start == datetime.date(2099, 1, 1)


async def test_event_property_returns_none_with_no_events(hass):
    entity = _entity(hass)
    assert entity.event is None


async def test_async_get_events_filters_to_the_requested_range(hass):
    entity = _entity(hass)
    await entity.async_load_year(2026)

    events = await entity.async_get_events(
        hass,
        datetime.datetime(2026, 12, 25),
        datetime.datetime(2026, 12, 25),
    )
    assert {e.summary for e in events} == {"Christmas"}


def test_clean_html_strips_tags_and_decodes_entities():
    entity = CatholicCalendar(name="x", unique_id="y", hass=None)
    raw = "<p>Grace &amp; peace&#8217;s here<br>Line two</p>"
    cleaned = entity._clean_html(raw)
    assert "<" not in cleaned
    assert "&amp;" not in cleaned
    assert "Grace & peace's here" in cleaned
    assert "Line two" in cleaned


def test_clean_html_handles_empty_input():
    entity = CatholicCalendar(name="x", unique_id="y", hass=None)
    assert entity._clean_html("") == ""
    assert entity._clean_html(None) == ""


def _fake_event(start: datetime.date):
    return type("Event", (), {"start": start})()


def test_clean_html_drops_script_in_any_case_and_keeps_text(hass):
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)
    raw = (
        '<p>Keep this.</p><SCRIPT type="text/javascript">alert("no")</SCRIPT>'
        '<Style>p{color:red}</Style><p title="a > b">And this &amp; that.</p>'
    )
    cleaned = entity._clean_html(raw)
    assert "alert" not in cleaned
    assert "color" not in cleaned
    assert "Keep this." in cleaned
    assert "And this & that." in cleaned
