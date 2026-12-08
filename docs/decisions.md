# Decisions

## 2026-09-03: adopt the trooperthorn release and security baseline

Applied the CalVer release pipeline, SHA-pinned validate/security workflows,
`SECURITY.md`, `CODEOWNERS`, and `dependabot.yml` used across trooperthorn's
other Home Assistant repositories. The fork had no releases of its own yet
(no tags, no GitHub Releases on `trooperthorn/ha_int_catholic_calendar`), so
the manifest version moved from the upstream project's `1.0.0` semantic
version to `2026.09.03.1` (CalVer `YYYY.MM.DD.N`) with no compatibility break
for existing installs.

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
a platform-not-found error in the log after this update, since
`async_setup_platform` no longer exists. Existing UI-configured entries
need no action; the new sensor entity appears automatically on the next
reload or restart. No import flow was added for the YAML case because the
platform was never documented as a required or standard setup step (see
the corrected `README.md`), so there is no known user actually depending on
it; if one turns up, `docs/backlog.md` is where to record it.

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
