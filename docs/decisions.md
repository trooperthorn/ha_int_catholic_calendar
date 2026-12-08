# Decisions

## 2026-09-03: adopt the trooperthorn release and security baseline

Applied the CalVer release pipeline, SHA-pinned validate/security workflows,
`SECURITY.md`, `CODEOWNERS`, and `dependabot.yml` used across trooperthorn's
other Home Assistant repositories. The fork had no releases of its own yet
(no tags, no GitHub Releases on `trooperthorn/ha_int_catholic_calendar`), so
the manifest version moved from `1.0.0` to `2026.09.03.1` (CalVer
`YYYY.MM.DD.N`) with no compatibility break for existing installs.

Corrected on 2026-12-07: this entry first called `1.0.0` the upstream
project's version. It was not. The upstream manifest at the fork point was
`1.0.1` (jmacri01 commit `2101d16`, 2023-12-30, "up version"). The `1.0.0`
came from the fork's own manifest rewrite on 2026-08-01 (commit `a1633aa`),
which added `config_flow` and set the version back a step. CalVer sorts above
both, so the conclusion about existing installs stands.

Not applied yet: `test.yml`, `release.yml`, and `prepare-release.yml`. The
release workflow's `tests` job calls `test.yml`, which runs `pytest tests/`;
this repository ships no `tests/` directory, so wiring those three workflows
now would either fail CI on every push or require faking a passing test
step. A test suite is a prerequisite, not something to skip past. See
`docs/backlog.md`.

## 2026-09-03: add a pytest-homeassistant-custom-component test suite, then wire `test.yml` and `release.yml`

Added `tests/` (30 tests: `LiturgicalGrade`, `CalendarGenerator` self-consistency
checks against the liturgical calendar's own weekday guarantees, the config
flow, config-entry setup/unload, the calendar entity's event loading and
filtering with the RSS fetch mocked out, the RSS feed parser in isolation,
the legacy sensor platform, and `translations/en.json` content). Run with
`pytest-homeassistant-custom-component==0.13.362` under Python 3.14 in WSL
(this repo's own dev environment has no native Linux `fcntl`, which the
harness imports; native Windows cannot run it). All 30 pass, and `ruff` and
`mypy --python-version 3.14` are both clean.

Writing the tests surfaced three real bugs, fixed here rather than only
noted, since each now has a regression test:
- `calendar.py` used `if not channel:` on an `xml.etree.ElementTree` Element
  after `root.find('channel')` (a documented Python footgun: an Element with
  no children is falsy even when found). Changed to `if channel is None:`.
- `calendar.py` built `_attr_device_info` as a raw `dict` with
  `"entry_type": "service"` (a plain string); `DeviceInfo` is a `TypedDict`
  expecting `DeviceEntryType.SERVICE`. Switched to constructing `DeviceInfo`
  properly.
- `sensor.py` typed `native_value` as returning `StateType` but actually
  returns a `datetime.date`; `SensorEntity.native_value`'s real signature is
  `StateType | date | datetime | Decimal`. Widened the override to match.

Also removed dead code ruff caught along the way: an unused
`usccb_date_str` computation and an unused `timedelta` import.

With the suite green, wired `test.yml` (no `bundle-drift` job; no
frontend) and `release.yml` into CI. This repository is tree-installed
(`hacs.json` has `"zip_release": false`), so `release.yml` has no archive,
SBOM, checksum, or attestation steps: HACS reads
`custom_components/catholic_calendar` directly from the tagged tree, and
the release exists to give that tag a changelog, not to distribute a signed
asset. `prepare-release.yml` (zero-touch CalVer bump PRs) is still not
added; it needs the release-automation GitHub App installed first, and the
baseline document is explicit that a repository can release without it by
running `scripts/set_version.py` on a branch by hand.

## 2026-09-03: fix a package-import bug in `prepare-release.yml`, found by watching its first real run

Added `prepare-release.yml`, reusing the release-automation GitHub App
already installed for `ha_Int_soc` (`RELEASE_AUTOMATION_CLIENT_ID` variable
copied to this repo). Its first push-triggered run failed, but not on the
credential check it was expected to fail on until the App is granted access
and its private key is added: it failed one step earlier, on

```
ModuleNotFoundError: No module named 'release_config'
```

The "Decide whether main contains unpublished product changes" step called
`from scripts.build_release_artifacts import validate_versions` (a package
import) and the "Update the controlled release branch" step called
`python3 -m scripts.set_version` (a module invocation). Both
`build_release_artifacts.py` and `set_version.py` only add their own
directory to `sys.path` when `__package__` is empty
(`if __package__ in {None, ""}: sys.path.insert(...)`), which is true when
run as a standalone script and false under either import form, so their own
`from release_config import ...` fails. `release.yml` never hit this because
it already invokes the script directly
(`python3 scripts/build_release_artifacts.py --validate-only`). Changed both
`prepare-release.yml` steps to the same direct-script form and verified
locally in WSL: `build_release_artifacts.py --validate-only` prints the
current version, and `set_version.py --next-from-tags` (run against a
throwaway copy of the repo) correctly computed the next sequence after the
published tag.

## 2026-09-03: `en.json` moved to `translations/en.json`

The config flow strings shipped as `custom_components/catholic_calendar/en.json`.
hassfest and Home Assistant Core both read translations from
`custom_components/<domain>/translations/en.json`; a file at the component
root is never loaded, so the config flow's UI text ("Do you want to set up
the Catholic Calendar integration?") was not actually reaching users. Moved
the file into `translations/` with no content changes.

## 2026-09-03: forward the sensor platform through the config entry instead of leaving it as legacy YAML

`sensor.py` used the legacy `PLATFORM_SCHEMA` / `async_setup_platform`
pattern, but `__init__.py` only ever forwarded the config entry to
`PLATFORMS = ["calendar"]`. Anyone who added the integration through the UI
(the only documented path, and the only one `manifest.json`'s
`"config_flow": true` really supports) never got a sensor entity; the
platform only ran for a user who separately had a
`sensor: - platform: catholic_calendar` entry in `configuration.yaml` left
over from before the config flow existed.

Chose to forward it through the config entry, matching `calendar.py`,
rather than delete it: converted `CatholicCalendarSensor` to take a
`unique_id` and a `DeviceInfo` with the same
`identifiers={("catholic_calendar", entry.entry_id)}` as the calendar
entity, so both entities group under one device; added
`sensor.async_setup_entry`; added `"sensor"` to `PLATFORMS` in
`__init__.py`. Removed `PLATFORM_SCHEMA`, `async_setup_platform`, and the
now-unused `voluptuous`/`config_validation`/`CONF_NAME` imports, along with
`COMPONENT_REPO`, `DEFAULT_THUMBNAIL`, and the empty `REQUIREMENTS` list
(leftover metadata from the pre-config-flow platform era, unreferenced
anywhere else in the repo).

**Breaking change, not a bug fix with no consequences**: a user who still
has the legacy `sensor: - platform: catholic_calendar` YAML entry will get
an error in the log after this update, since
`async_setup_platform` no longer exists. Existing UI-configured entries
need no action; the new sensor entity appears automatically on the next
reload or restart. No import flow was added for the YAML case; if a user
who depends on it turns up, `docs/backlog.md` is where to record it.

Corrected on 2026-12-07: this entry first said no import flow was needed
because the YAML platform was never documented as a standard setup step, so
no user was known to depend on it. That was wrong. The upstream README at
the fork point (jmacri01 commit `2101d16`) documented YAML as the only way
to set the integration up, with both a `sensor: - platform: catholic_calendar`
and a `calendar: - platform: catholic_calendar` entry, each with a required
`name`. Anyone who followed it is a YAML user.

The calendar side broke a month before this change. The fork's move to a
config flow on 2026-08-01 (commit `8864b54`) replaced `async_setup_platform`
in `calendar.py` with `async_setup_entry`, so from that commit on a YAML
`calendar:` entry creates no calendar entity. Home Assistant logs an error
that the platform does not support platform setup and raises a repair asking
for the entry to be removed (`homeassistant/helpers/entity_platform.py`,
read in core 2026.9.0 and 2026.12.0).
The sensor entry stopped working in the same way with this change. A user
who set the integration up from the upstream README has to delete both YAML
entries and add the integration under **Settings > Devices & Services**
instead. The YAML `name` was the only setting. The config flow always
titles the entry "Catholic Calendar", so a user who chose another name has
to rename the entities, and automations that used the old entity IDs need
updating.

## 2026-12-07: tests run on `pytest-homeassistant` 2026.12.0, and the minimum Home Assistant is 2026.12.0

The community `pytest-homeassistant-custom-component` harness this suite was
written against is frozen at 0.13.375, which pins core 2026.10.4; with core
2026.11.0 a suite on it fails to load (`RuntimeError: httpx was already
imported`). Home Assistant now publishes its own
harness, `pytest-homeassistant`, from `packages/pytest-homeassistant` in
`home-assistant/core`, with the same version number as core. Each release pins
`homeassistant`, `pytest` and its pytest plugins, so `requirements_test.txt`
no longer pins `pytest` or `pytest-asyncio` itself, and keeps
`homeassistant==2026.12.0` next to `pytest-homeassistant==2026.12.0`.
`.github/dependabot.yml` groups the two, because a bump of only one of them
cannot install. The test job fails unless the installed `homeassistant` and
`pytest-homeassistant` equal the pin and Python is 3.14.2 or later, the floor
that core 2026.12 sets (`REQUIRED_PYTHON_VER` in `homeassistant/const.py`) and
the harness requires.

`pytest.ini` carries the settings from the harness README, including
`-p no:respx`, which keeps the respx pytest plugin from importing httpx before
Home Assistant installs its alias. `tests/conftest.py` is removed: it only
loaded the old plugin and requested `enable_custom_integrations`, and the new
`hass` fixture enables custom integrations by default.

The tests now prove core 2026.12.0 only, so `hacs.json` sets it as the
minimum Home Assistant version.

Rejected: keeping the community harness, which cannot load current core, and
installing both harnesses, which the `pytest-homeassistant` README forbids
because they supply the same fixtures.

## 2026-12-07: Marketplace metadata: categories, connectivity, README markers and HACS checks

`categories` is `productivity_information.calendars_todos`. The integration is
a calendar, with a sensor for the day's feasts, and core's `local_calendar`
uses the same subcategory. One category is enough, as the categories guidance
asks for most integrations.

`connectivity` is `cloud`. The liturgical calendar itself is calculated
locally, but whenever the calendar entity loads a year, `_fetch_rss_reflections`
in `calendar.py` also fetches the daily reflection feed from
`catholic-daily-reflections.com` over HTTPS and adds each reflection to that
day's event. The connectivity docs ask for every way an integration reaches
its devices or service; integrations in core leave the key out only when they
are helpers or only calculate their result. Rejected: leaving the key out,
which would tell the Marketplace that the integration talks to nothing.

The README is this repository's own: it has diverged from the upstream
project's README since 2026-09-03. Its install section only matters on
GitHub, so it sits between the `ha-marketplace:exclude` markers, and starting
with Home Assistant 2026.12 the Marketplace leaves it out. The section gives
the Marketplace path with the `marketplace_repository` My link and keeps the
manual copy. The HACS step is gone, because Home Assistant 2026.11 and later
blocks the HACS integration, and the Marketplace replaces it.

The HACS action no longer skips the `license` check on branches other than
`main`. The Marketplace docs do not list `license` among the checks a
repository may skip, and the catalog accepts no ignored checks. The `brands`
check needs no ignore either: there is no local `brand/icon.png`, but the
domain has images in `home-assistant/brands`, which the check accepts.

## 2026-12-07: the calendar entity loads its own events in `async_update`

The calendar entity had no update method, and its `event` property only
read events that were already loaded. Events were loaded only by
`async_get_events`, which runs when a calendar card or the calendar panel
asks for a date range. Until something did, the entity's state stayed `off`
with no `message`, `start_time`, or `description` attributes, so
automations and templates that read the state saw nothing. The upstream
project did not have this problem: its `event` property generated the
current year on demand. The fork's 2026-08-01 rewrite of `calendar.py`
dropped that.

`async_update` now loads the current year and, once today plus seven days
falls in the next year (from 25 December), the next year too. Home
Assistant calls it before adding the entity (`update_before_add=True`) and
on every calendar poll (every 60 seconds). The seven-day window means the
1 January events already exist when the date rolls over at midnight, so the
state moves straight to New Year's Day instead of going blank until the
next poll loads the new year. Loading the next year all year round, as the
sensor does, was the alternative; it doubles the startup work for no
benefit for most of the year.

Polling made a race reachable that was only theoretical before: a poll and
a calendar view can ask for the same year at once, and both would pass the
"already loaded" check before either finished, adding every event of that
year twice. An `asyncio.Lock` now serializes year loading.

## 2026-12-07: refresh the reflections feed once a day, not once per year load

`async_load_year` fetched the reflections RSS feed and then returned early
for any year it had already loaded. The feed carries only the most recent
days, and it was fetched once for each year the entity loaded, which in
practice meant once per Home Assistant run: the days it covered at that
moment got their reflection, and every later day kept the fallback
`mycatholic.life` links until the next restart.

The fetch now lives in `async_update`, behind a one-day interval
(`RSS_REFRESH_INTERVAL`). The first update after a start or reload fetches
the feed, and the first poll at least a day after the previous attempt
fetches it again. The events for the days the new feed covers are rebuilt
with the reflection; the rest are left as they were. To make that possible
without running the generator again, the entity keeps what the generator
produced for each day (`_Observance`) next to the event built from it.

Choices made along the way:

- A failed attempt also waits a day. The alternative, retrying sooner after
  a failure, would send a request every 60-second poll while the feed is
  down unless it had its own backoff. A day of fallback links after a failed
  fetch is acceptable for optional content, and better than before, when a
  failed fetch at startup left them in place until the next restart.
- Reflections from earlier fetches are kept and merged with each new one,
  so a day that drops out of the feed keeps the reflection it was shown
  with, and a failed fetch takes nothing away. This grows by about one
  entry a day and is cleared at each restart.
- The interval is measured from the last attempt, not anchored to midnight.
  A fetch just after midnight could run before the feed has published the
  new day's item, and the next chance would then be a day later.

The fetch also caught every exception and logged it at error level without
a traceback. Network failures (`OSError`, which covers `URLError`,
timeouts, and refused or reset connections, plus `http.client.HTTPException`)
and an unparseable feed (`ET.ParseError`) are now warnings without a
traceback: they are expected from a third-party server and the events keep
their fallback links. Any other exception is a bug in the parser, so it is
logged with `_LOGGER.exception` to keep the traceback. It is still caught,
so a parser bug costs the reflections and not the whole calendar.

## 2026-12-07: `iot_class` is `cloud_polling`

The manifest said `calculated`, which the developer docs define as an
integration that "does not talk to anything" and calculates its result.
This integration fetches an RSS feed over HTTPS from a third-party server on
a schedule, which is what `cloud_polling` describes: it goes through the
cloud and asks for updates at an interval. The liturgical calendar itself
is still computed locally and keeps working without internet access; only
the reflection text and its link depend on the feed. Making the fetch an
option that is off by default, and keeping `calculated`, was the
alternative; it would change what existing users see, so it was not done
here. hassfest's `SUPPORTED_IOT_CLASSES` in core 2026.12.0 lists
`cloud_polling`, and the `ghcr.io/home-assistant/hassfest` image that the
Validate workflow runs reported 0 invalid integrations for this manifest on
2026-12-07 (with an invalid value as a control, it reported the error).
