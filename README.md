# ProAir (Tecnosystemi) for Home Assistant

Home Assistant custom integration for **Tecnosystemi ProAir** multizone
climate control units (cloud-based, Azure backend). Built against the
real protocol used by the official ProAir Android app, reverse-engineered
and verified on a real installation.

## Features

- One **climate** entity per zone: on/off, target temperature, current
  temperature and humidity.
- One **switch** entity for the whole control unit (all zones at once).
- Configuration entirely via the UI (no YAML), with real login/PIN
  validation during setup.
- Cloud polling via a single shared coordinator per account.

## Not yet supported

- Heat/cool mode switching at the control-unit level (the cloud command
  is known but not yet exercised with values other than the ones
  observed on the author's installation).
- Fine-grained shutter/fancoil control (auto / position 1-2-3) — only
  on/off per zone for now.

## Installation

### Via HACS (recommended)

1. HACS → the three-dot menu (top right) → **Custom repositories**.
2. Add `https://github.com/amedeozottola/proair-hacs`, category
   **Integration**.
3. Install **ProAir (Tecnosystemi)** from HACS, restart Home Assistant.

### Manual

Copy this repository's contents into
`<config>/custom_components/proair/` and restart Home Assistant.

## Setup

Settings → Devices & services → Add integration → **ProAir** → enter
your ProAir account email/password, then the control unit PIN (factory
default is often `1234`).

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md) — free for any non-commercial
use. Interested in commercial use? Open an issue or get in touch.
