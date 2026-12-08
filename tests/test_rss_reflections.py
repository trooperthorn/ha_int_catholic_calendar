"""RSS feed parsing and refresh, with the network call mocked out."""
import contextlib
import datetime
import http.client
import logging
import urllib.error
from unittest.mock import patch

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.catholic_calendar.calendar import CatholicCalendar
from custom_components.catholic_calendar.const import DOMAIN

pytestmark = pytest.mark.asyncio

CALENDAR_LOGGER = "custom_components.catholic_calendar.calendar"

SAMPLE_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Catholic Daily Reflections</title>
    <item>
      <title>Reflecting on Grace</title>
      <link>https://catholic-daily-reflections.com/2026/09/03/reflecting-on-grace/</link>
      <pubDate>Thu, 03 Sep 2026 04:00:00 +0000</pubDate>
      <description>&lt;p&gt;A reflection.&lt;/p&gt;</description>
    </item>
  </channel>
</rss>
"""


class _FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


async def test_fetch_rss_reflections_parses_title_link_and_date(hass):
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)

    with patch(
        "urllib.request.urlopen",
        return_value=contextlib.nullcontext(_FakeResponse(SAMPLE_FEED)),
    ):
        reflections = await entity._fetch_rss_reflections()

    assert list(reflections.keys()) == [datetime.date(2026, 9, 3)]
    entry = reflections[datetime.date(2026, 9, 3)]
    assert entry["title"] == "Reflecting on Grace"
    assert entry["link"] == (
        "https://catholic-daily-reflections.com/2026/09/03/reflecting-on-grace/"
    )


async def test_fetch_rss_reflections_returns_empty_on_network_error(hass):
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)

    with patch("urllib.request.urlopen", side_effect=OSError("network down")):
        reflections = await entity._fetch_rss_reflections()

    assert reflections == {}


def _feed(*days: int) -> bytes:
    """Build a feed with one item for each given day of September 2026."""
    items = "".join(
        f"""
    <item>
      <title>Reflection for September {day}</title>
      <link>{_reflection_link(day)}</link>
      <pubDate>{datetime.date(2026, 9, day):%a}, {day:02d} Sep 2026 04:00:00 +0000</pubDate>
      <description>&lt;p&gt;Reflection text for September {day}.&lt;/p&gt;</description>
    </item>"""
        for day in days
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>Catholic Daily Reflections</title>{items}</channel></rss>"
    ).encode()


def _reflection_link(day: int) -> str:
    return f"https://catholic-daily-reflections.com/2026/09/{day:02d}/reflection/"


async def test_feed_is_fetched_again_a_day_later_and_adds_the_new_day(hass, freezer):
    # Noon on 3 September in US/Pacific. The feed then carries 3 September;
    # by the next day it also carries 4 September.
    freezer.move_to("2026-09-03 19:00:00+00:00")
    responses = [
        contextlib.nullcontext(_FakeResponse(_feed(3))),
        contextlib.nullcontext(_FakeResponse(_feed(3, 4))),
    ]
    with patch("urllib.request.urlopen", side_effect=responses) as urlopen:
        entry = MockConfigEntry(domain=DOMAIN, title="Catholic Calendar", data={})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entity_id = er.async_get(hass).async_get_entity_id(
            "calendar", DOMAIN, entry.entry_id
        )

        assert urlopen.call_count == 1
        assert _reflection_link(3) in hass.states.get(entity_id).attributes["description"]

        # Polls within the day reuse the feed already fetched.
        freezer.tick(datetime.timedelta(hours=11))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert urlopen.call_count == 1

        # 25 hours after the first fetch it is the afternoon of 4 September.
        freezer.tick(datetime.timedelta(hours=14))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert urlopen.call_count == 2

    description = hass.states.get(entity_id).attributes["description"]
    assert hass.states.get(entity_id).attributes["start_time"] == "2026-09-04 00:00:00"
    assert _reflection_link(4) in description
    assert "Reflection text for September 4." in description
    assert "mycatholic.life" not in description


async def test_failed_refresh_keeps_earlier_reflections_and_waits_a_day(hass, freezer):
    freezer.move_to("2026-09-03 19:00:00+00:00")
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)
    responses = [
        contextlib.nullcontext(_FakeResponse(_feed(3))),
        OSError("network down"),
    ]
    with patch("urllib.request.urlopen", side_effect=responses) as urlopen:
        await entity.async_update()
        # The second fetch, a day later, fails.
        freezer.tick(datetime.timedelta(days=1, hours=1))
        await entity.async_update()
        # An hour after the failure is too soon to ask the feed again.
        freezer.tick(datetime.timedelta(hours=1))
        await entity.async_update()

    assert urlopen.call_count == 2
    september_3 = [e for e in entity._events if e.start == datetime.date(2026, 9, 3)]
    assert september_3
    assert all(_reflection_link(3) in event.description for event in september_3)


def _calendar_log_records(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == CALENDAR_LOGGER]


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError("name or service not known"),
        TimeoutError("timed out"),
        ConnectionResetError("connection reset by peer"),
        http.client.IncompleteRead(b""),
    ],
    ids=["dns", "timeout", "reset", "incomplete-read"],
)
async def test_network_failure_is_a_warning_without_a_traceback(hass, caplog, failure):
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)

    with patch("urllib.request.urlopen", side_effect=failure):
        reflections = await entity._fetch_rss_reflections()

    assert reflections == {}
    [record] = _calendar_log_records(caplog)
    assert record.levelno == logging.WARNING
    assert record.exc_info is None


async def test_malformed_feed_is_a_warning_without_a_traceback(hass, caplog):
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)

    with patch(
        "urllib.request.urlopen",
        return_value=contextlib.nullcontext(_FakeResponse(b"<rss><channel>")),
    ):
        reflections = await entity._fetch_rss_reflections()

    assert reflections == {}
    [record] = _calendar_log_records(caplog)
    assert record.levelno == logging.WARNING
    assert record.exc_info is None


async def test_unexpected_error_keeps_its_traceback(hass, caplog):
    # A failure that is not a network or feed problem is a bug in the parser;
    # it is still logged, with the traceback that makes it reportable, and the
    # calendar still gets an answer.
    entity = CatholicCalendar(name="x", unique_id="y", hass=hass)

    with patch("urllib.request.urlopen", side_effect=RuntimeError("bug")):
        reflections = await entity._fetch_rss_reflections()

    assert reflections == {}
    [record] = _calendar_log_records(caplog)
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
