# Speed Queen for Home Assistant

Monitors a Speed Queen / Alliance Laundry Systems laundry room and exposes every
washer and dryer in it, along with room level availability statistics.

## Installation

### HACS

HACS → three-dot menu → **Custom repositories**, add this repository's URL with type
**Integration**. Then find "Speed Queen" in HACS, download it, and restart Home
Assistant.

### Manual

Copy `custom_components/speedqueen` into your Home Assistant `config/custom_components`
directory and restart Home Assistant.

## Setup

**Settings → Devices & Services → Add Integration → Speed Queen.**

Sign in with the phone number and password you use in the Speed Queen mobile app,
then pick your laundry room from the dropdown. The dropdown is populated from every
room your account can see; if yours is missing you can type the numeric room ID in
directly. Add the integration again for each additional room you want to track.

## Entities

Each laundry room gets a device with four statistics:

| Entity | Description |
| --- | --- |
| Washers available | Number of free washers, with a `total` attribute |
| Dryers available | Number of free dryers, with a `total` attribute |
| Next washer available in | Minutes until a washer frees up (`0` if one is free now) |
| Next dryer available in | Minutes until a dryer frees up (`0` if one is free now) |

Each machine gets its own device, linked to the room, with two sensors:

| Entity | Description |
| --- | --- |
| Status | `available`, `in_use`, `network_error`, … plus machine details as attributes |
| Time remaining | Minutes left in the running cycle, unknown when the machine is idle |

The room device also carries a diagnostic **Live updates** binary sensor showing
whether the status stream is currently connected.

Devices are named after the machine kind and its room number, so a room looks like:

```
Haas Hall
├── Washer 1   in_use          · 10 min
├── Washer 5   available       · unknown
├── Dryer 6    network_error   · unknown
└── Dryer 8    in_use          · 16 min
```

The name the API itself reports (`Machine Node - 5`) is kept on the status sensor as
the `machine_name` attribute.

## How updates arrive

Status is pushed, not polled. The integration subscribes to the room's topic on the
Speed Queen websocket and updates entities the moment a machine changes, reconnecting
with backoff if the connection drops.

The websocket only carries status payloads — they have no machine name or
washer/dryer flag — so the machine roster still comes from the REST API. That roster
is re-fetched every 30 minutes, which is what picks up machines added to or removed
from the room; it is not what keeps their status current.

## Example automation

```yaml
automation:
  - alias: Laundry is done
    triggers:
      - trigger: state
        entity_id: sensor.washer_1_status
        to: available
    actions:
      - action: notify.mobile_app
        data:
          message: Your washer has finished.
```

## Development

```bash
make install
make test
make lint
```

## Notes

This integration talks to the same private API as the Speed Queen mobile app. It is
not affiliated with or endorsed by Alliance Laundry Systems.
