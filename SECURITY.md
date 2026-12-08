# Security Policy

## Reporting a vulnerability

Do not open a public issue containing exploit details, credentials, private
addresses, or logs. Use GitHub's private vulnerability-reporting feature for
this repository. If private reporting is unavailable, open a minimal issue
asking the maintainer to establish a private channel; omit technical details.

Include the affected version/commit, prerequisites, impact, a minimal
reproduction, and suggested remediation.

## Response targets

These are project targets, not an SLA: acknowledge critical/high reports in
three business days, establish severity and containment in seven, and publish
a coordinated fix as soon as safely validated. Lower-severity issues are
prioritized by exploitability and impact.

## Supported version

Only the latest published release and the default branch receive security
fixes.

## Security boundaries

Catholic Calendar is a Home Assistant custom integration, not a sandbox. It
runs in the same Python process as Home Assistant Core and any other
integration, so it cannot prevent a malicious integration from reading its
data or interfering with its execution.

The liturgical calendar is computed locally. The one outbound request the
integration makes is an HTTPS GET of the daily reflections RSS feed at
`https://catholic-daily-reflections.com/feed/`. It fetches the feed when the
calendar entity is first updated after Home Assistant starts or the
integration is reloaded, and after that at most once a day, on the first
poll at least a day after the previous attempt, whether that attempt
succeeded or failed. Python's `urllib` follows HTTP redirects, so a redirect
from that server is followed to wherever it points. The integration does not
authenticate to the feed and sends no Home Assistant data beyond the request
itself. Reflection text from the feed is
reduced to plain text with an HTML parser before it is placed in an event
description.

Event descriptions also contain links. Home Assistant never fetches them; a
browser follows one only when a person opens it. They point to these hosts:

- `bible.usccb.org`, for the USCCB daily readings, on every event.
- `open.spotify.com`, for a Spotify show, on every event.
- `mycatholic.life`, for its liturgical calendar and a search for the
  day's observance, on events for days the feed has no reflection for.
- The host in the feed item's own `<link>`, on events for days the feed has a
  reflection for. That is expected to be a `catholic-daily-reflections.com`
  page, but the link is copied from the feed as published, so a compromised
  feed could point it at any host.

A failure or compromise of those third-party endpoints affects calendar event
content, not Home Assistant's own state.
