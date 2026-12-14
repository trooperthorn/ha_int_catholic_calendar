"""CatholicCalendar calendar"""
from __future__ import annotations

import asyncio
import dataclasses
import http.client
import logging
import datetime
import html
import urllib.parse
import re
from html.parser import HTMLParser
import urllib.request
import xml.etree.ElementTree as ET

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .calendar_generator import CalendarGenerator

_LOGGER = logging.getLogger(__name__)

__version__ = "1.0.1"

# How far past today the entity keeps events loaded. From 25 December this
# reaches into the next year, so the 1 January events already exist when the
# date rolls over and the state moves straight to New Year's Day instead of
# going blank until a poll loads the new year.
NEXT_YEAR_LOOKAHEAD = datetime.timedelta(days=7)

RSS_FEED_URL = "https://catholic-daily-reflections.com/feed/"

# How long a fetched reflections feed is used before a poll fetches it again.
# The feed gains one item a day, so fetching more often would only repeat the
# same request to a third-party server. A failed attempt waits the same
# interval, so an unreachable feed is not requested on every 60-second poll.
RSS_REFRESH_INTERVAL = datetime.timedelta(days=1)


@dataclasses.dataclass(frozen=True, slots=True)
class _Observance:
    """One generated calendar entry, kept so its description can be rebuilt.

    A newer reflections feed changes the description of the days it covers.
    Keeping what the generator produced lets those events be rebuilt without
    running the generator again.
    """

    day: datetime.date
    summary: str
    color: str
    grade_name: str


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the CatholicCalendar platform from a UI config entry."""
    name = entry.title or "Catholic Calendar"
    
    async_add_entities(
        [
            CatholicCalendar(
                name=name,
                unique_id=entry.entry_id,
                hass=hass,
            ),
        ],
        update_before_add=True,
    )


class _TextExtractor(HTMLParser):
    """Collect visible text from HTML, dropping script and style content.

    A real parser handles what a regular expression cannot: tag names in any
    case, attributes containing ">", and unterminated tags.
    """

    _SKIP = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag == "br":
            self._parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br":
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "p":
            self._parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._skip_depth:
            self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self._skip_depth:
            self._parts.append(f"&#{name};")

    def text(self) -> str:
        return "".join(self._parts)


class CatholicCalendar(CalendarEntity):
    """Representation of a Catholic Calendar."""

    def __init__(self, name: str, unique_id: str, hass: HomeAssistant) -> None:
        """Initialize the calendar."""
        self.hass = hass
        self._attr_name = name
        self._attr_unique_id = unique_id
        
        self._attr_device_info = DeviceInfo(
            identifiers={("catholic_calendar", unique_id)},
            name=name,
            manufacturer="Catholic Calendar",
            entry_type=DeviceEntryType.SERVICE,
        )
        
        self._years_loaded: list[int] = []
        # Sorted by day. _events[i] is always built from _observances[i].
        self._observances: list[_Observance] = []
        self._events: list[CalendarEvent] = []
        self._reflections: dict[datetime.date, dict[str, str]] = {}
        self._reflections_attempted_at: datetime.datetime | None = None
        # Polling and calendar views can ask for the same year at the same
        # time; without the lock both pass the "already loaded" check before
        # either finishes and every event of that year is added twice. The
        # feed refresh rewrites the same lists, so it takes the lock too.
        self._load_lock = asyncio.Lock()

    def _clean_html(self, raw_html: str) -> str:
        """Strip HTML tags and clean up whitespace for calendar display."""
        if not raw_html:
            return ""
        parser = _TextExtractor()
        parser.feed(raw_html)
        parser.close()
        clean = html.unescape(parser.text())
        for typographic, plain in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"), (" ", " ")):
            clean = clean.replace(typographic, plain)
        clean = re.sub(r"\n\s*\n", "\n\n", clean)
        return clean.strip()

    async def _fetch_rss_reflections(self) -> dict:
        """Fetch and parse My Catholic Life RSS feed in a background thread."""
        def _pull_and_parse():
            reflections = {}
            try:
                req = urllib.request.Request(
                    RSS_FEED_URL,
                    headers={'User-Agent': 'HomeAssistant-CatholicCalendar/1.0'}
                )
                with urllib.request.urlopen(req, timeout=10) as response:  # nosec B310  # RSS_FEED_URL is a fixed https constant
                    xml_data = response.read()
                
                root = ET.fromstring(xml_data)  # nosec B314  # ElementTree fetches no external entities or DTDs; Expat 2.4.1+ (Python 3.14) limits entity expansion
                channel = root.find('channel')
                if channel is None:
                    return reflections

                for item in channel.findall('item'):
                    title_el = item.find('title')
                    pub_date_el = item.find('pubDate')
                    link_el = item.find('link')
                    desc_el = item.find('{http://purl.org/rss/1.0/modules/content/}encoded')
                    if desc_el is None:
                        desc_el = item.find('description')

                    if title_el is not None and pub_date_el is not None:
                        title = title_el.text or ""
                        pub_str = pub_date_el.text or ""
                        link = link_el.text if link_el is not None else ""
                        content = desc_el.text if desc_el is not None else ""

                        for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
                            try:
                                dt_obj = datetime.datetime.strptime(pub_str.strip(), fmt)
                                date_key = dt_obj.date()
                                reflections[date_key] = {
                                    "title": title,
                                    "link": link,
                                    "content": content
                                }
                                break
                            except ValueError:
                                continue
            except (OSError, http.client.HTTPException) as err:
                # DNS failures, refused or reset connections, timeouts and
                # HTTP error statuses all arrive as one of these. They are
                # expected from a third-party feed, the events keep their
                # fallback links, and a traceback would say nothing more.
                _LOGGER.warning(
                    "Could not fetch the daily reflections feed %s: %s",
                    RSS_FEED_URL,
                    err,
                )
            except ET.ParseError as err:
                _LOGGER.warning(
                    "The daily reflections feed %s is not valid XML: %s",
                    RSS_FEED_URL,
                    err,
                )
            except Exception:
                # Anything else is a bug in this parser, not an outage. Keep
                # the traceback so it can be reported, and return what was
                # parsed so the calendar still loads.
                _LOGGER.exception(
                    "Unexpected error reading the daily reflections feed %s",
                    RSS_FEED_URL,
                )

            return reflections

        return await self.hass.async_add_executor_job(_pull_and_parse)

    async def async_update(self) -> None:
        """Load the events the entity state is read from.

        Home Assistant calls this before it adds the entity and then on every
        poll. Without it the events were only loaded when a calendar view
        called async_get_events, so the state had no event until then.
        """
        today = dt_util.now().date()
        async with self._load_lock:
            await self._async_refresh_reflections()
        for year in sorted({today.year, (today + NEXT_YEAR_LOOKAHEAD).year}):
            await self.async_load_year(year)

    async def _async_refresh_reflections(self) -> None:
        """Fetch the reflections feed again once the last attempt is a day old.

        The feed carries only the most recent days. It used to be fetched
        only when a year was first loaded, so every day after that fetch kept
        the fallback links for as long as Home Assistant ran.
        """
        now = dt_util.utcnow()
        if (
            self._reflections_attempted_at is not None
            and now - self._reflections_attempted_at < RSS_REFRESH_INTERVAL
        ):
            return
        self._reflections_attempted_at = now
        fresh = await self._fetch_rss_reflections()
        if not fresh:
            return
        # Merge rather than replace, so a day that has dropped out of the
        # feed keeps the reflection it was shown with. This grows by about
        # one entry a day and starts empty at each restart.
        self._reflections.update(fresh)
        self._events = [
            self._build_event(observance) if observance.day in fresh else event
            for observance, event in zip(self._observances, self._events, strict=True)
        ]

    async def async_load_year(self, year: int) -> None:
        """Load one year of events unless it is already loaded."""
        async with self._load_lock:
            if year in self._years_loaded:
                return
            await self._async_generate_year(year)

    async def _async_generate_year(self, year: int) -> None:
        """Run the heavy synchronous generator and build the year's events."""
        # Generate base liturgical calendar data in background thread
        generator = CalendarGenerator(year)
        returned_data = await self.hass.async_add_executor_job(
            generator.generate_festivities
        )

        normalized_festivities = []
        if isinstance(returned_data, dict):
            for key, val in returned_data.items():
                if isinstance(val, list):
                    normalized_festivities.extend(val)
                elif isinstance(val, dict):
                    if "date" not in val:
                        val["date"] = key
                    normalized_festivities.append(val)
        elif isinstance(returned_data, list):
            normalized_festivities = returned_data

        seen_observances: dict[tuple[datetime.date, str], _Observance] = {}

        GRADE_MAP = {
            0: "Weekday",
            1: "Commemoration",
            2: "Optional Memorial",
            3: "Memorial",
            4: "Feast",
            5: "Feast of the Lord",
            6: "Solemnity",
            7: "High Solemnity"
        }

        for festivity in normalized_festivities:
            if not isinstance(festivity, dict):
                continue

            summary = festivity.get("name", "Unknown Liturgical Day")
            date_val = festivity.get("date")
            
            if isinstance(date_val, datetime.datetime):
                date_val = date_val.date()
                
            if not date_val:
                continue

            raw_grade = festivity.get('liturgical_grade', 0)
            try:
                grade_name = GRADE_MAP.get(int(raw_grade), str(raw_grade))
            except (ValueError, TypeError):
                grade_name = str(raw_grade)

            color = str(festivity.get('liturgical_color', 'Unknown')).capitalize()

            event_key = (date_val, summary.strip().lower())
            seen_observances[event_key] = _Observance(
                day=date_val,
                summary=summary,
                color=color,
                grade_name=grade_name,
            )

        self._observances.extend(seen_observances.values())
        self._observances.sort(key=lambda observance: observance.day)
        self._events = [self._build_event(observance) for observance in self._observances]
        self._years_loaded.append(year)

    def _build_event(self, observance: _Observance) -> CalendarEvent:
        """Turn one observance into an all-day event."""
        return CalendarEvent(
            summary=observance.summary,
            start=observance.day,
            end=observance.day + datetime.timedelta(days=1),
            description=self._describe(observance),
        )

    def _describe(self, observance: _Observance) -> str:
        """Build an event description, with the day's reflection if the feed has one."""
        color = observance.color
        grade_name = observance.grade_name
        usccb_url = "https://bible.usccb.org/bible/readings/"

        # Check for live RSS reflection matching this date
        rss_entry = self._reflections.get(observance.day)

        if rss_entry:
            reflection_link = rss_entry["link"]
            reflection_body = self._clean_html(rss_entry["content"])
            return (
                f"Vestment Color: {color}\n"
                f"Rank: {grade_name}\n\n"
                f"📖 USCCB Daily Readings:\n{usccb_url}\n\n"
                f"🎧 Listen on Spotify:\nhttps://open.spotify.com/show/2uQGw4NXrRGubjtbeLKiTs\n\n"
                f"🕊️ Daily Reflection Link:\n{reflection_link}\n\n"
                f"--- DAILY REFLECTION ---\n"
                f"{reflection_body}"
            )

        encoded_name = urllib.parse.quote(observance.summary)
        return (
            f"Vestment Color: {color}\n"
            f"Rank: {grade_name}\n\n"
            f"📖 USCCB Daily Readings:\n{usccb_url}\n\n"
            f"🎧 Listen on Spotify:\nhttps://open.spotify.com/show/2uQGw4NXrRGubjtbeLKiTs\n\n"
            f"🕊️ My Catholic Life! Calendar:\nhttps://mycatholic.life/liturgy/liturgical-calendar/\n\n"
            f"🔍 Search:\nhttps://mycatholic.life/?s={encoded_name}"
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the next upcoming event for Home Assistant state."""
        if not hasattr(self, "_events") or not self._events:
            return None
        
        curr_date = dt_util.now().date()
        
        for event in self._events:
            event_date = event.start if isinstance(event.start, datetime.date) else event.start.date()
            if event_date >= curr_date:
                return event
                
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime.datetime,
        end_date: datetime.datetime,
    ) -> list[CalendarEvent]:
        """Return calendar events within a datetime range."""
        years_needed = set(range(start_date.year, end_date.year + 1))
        
        for year in years_needed:
            if year not in self._years_loaded:
                await self.async_load_year(year)

        calendar_events = []
        for event in self._events:
            event_date = event.start if isinstance(event.start, datetime.date) else event.start.date()
            
            if start_date.date() <= event_date <= end_date.date():
                calendar_events.append(event)

        return calendar_events
