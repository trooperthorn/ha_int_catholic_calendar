# Backlog

- 2026-09-03: `calendar.py`'s event description links to a generic USCCB
  daily-readings page (`https://bible.usccb.org/bible/readings/`) rather
  than the specific day's readings, even though the code computes the
  event's date. It's unverified whether USCCB's URL scheme supports a
  date-specific link (their site would need checking), so this was left as
  a cosmetic/content gap rather than guessed at.
- 2026-09-03: `prepare-release.yml` is now added, reusing the release-automation
  GitHub App already installed for `ha_Int_soc` (`RELEASE_AUTOMATION_CLIENT_ID`
  set on this repo). It still needs two things only Sean can do: grant that
  App access to this repository at github.com/settings/installations, and
  add its private key as the `RELEASE_AUTOMATION_PRIVATE_KEY` secret. Until
  both exist, the workflow's credential check fails fast with a clear error
  on every Release completion; a release can still be cut manually with
  `python scripts/set_version.py --next-from-tags --timezone America/Chicago`
  on a branch, committing the version bump, and merging it. (The first real
  run actually failed one step earlier than the credential check, on a
  `python3 -m scripts.build_release_artifacts` package-import bug; fixed the
  same day, see `docs/decisions.md`.)
- 2026-12-07: `security.yml` still installs `bandit==1.8.6`. Under Python 3.14
  it raises an exception on every file, skips the file and still exits 0, so
  the "Python static security checks" job passes without scanning anything
  (main's Security run 42666885197 logs "Exception occurred when executing
  tests against" for all seven files). `bandit==1.9.4` scans every file, and
  the job's command (`bandit -q -r custom_components/catholic_calendar -ll`)
  then reports two Medium findings that were already on `main`, both in
  `_fetch_rss_reflections` in `calendar.py`: B310 for
  `urllib.request.urlopen`, and B314 for parsing the feed with
  `xml.etree.ElementTree.fromstring`. The pin stays at 1.8.6 until Sean
  decides between changing that code and recording a reasoned exception;
  suppressing the findings without that decision would hide them.
