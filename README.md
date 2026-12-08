# ha_int_catholic_calendar
Adds a Catholic Calendar sensor and calendar to home assistant.

Based off of https://github.com/Liturgical-Calendar/LiturgicalCalendarAPI for determining calendar logic.

## Support
[![coffee](https://www.buymeacoffee.com/assets/img/custom_images/black_img.png)](https://www.buymeacoffee.com/jmacri)

## Getting Started

This integration needs Home Assistant 2026.12.0 or later.

<!-- ha-marketplace:exclude-start -->
### Install component
Install it from the Marketplace, which is built into Home Assistant since
2026.11 and replaces HACS:

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=trooperthorn&repository=ha_int_catholic_calendar&category=integration)

The badge opens this repository in the Marketplace of your own Home Assistant.
If the Marketplace does not know the repository yet, it offers to add it as a
custom repository first, which needs a GitHub connection. Then install
"Catholic Calendar".

Or copy `/custom_components/catholic_calendar/` to the following directory in Home Assistant:
`<config directory>/custom_components/catholic_calendar/`
<!-- ha-marketplace:exclude-end -->

### Add the integration
The calendar and sensor are both set up together through the Home Assistant
UI: **Settings > Devices & Services > Add Integration**, then search for
"Catholic Calendar". Only one instance is allowed. It takes no
configuration.

See `docs/README.md` for design notes, decisions, and open items.
