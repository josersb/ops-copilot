# Asset inventory guide

The inventory database is the only source of truth for asset ids, zones, owners
and current status. The copilot can read it; it can never write to it.

## Asset naming

Assets use a two-part id:

- `TV-<n>` is a screen. Screens are identified by their location, not by brand.
- `DTV<n>` is the decoder that feeds one or more screens.

A screen is always mapped to exactly one decoder. Decoder `DTV4` feeds screens
`TV-13`, `TV-14` and `TV-15`, so a failure in `DTV4` affects the three of them.

## Status values

- `online`: the health probe answered and the stream is stable.
- `degraded`: the probe answered but frames are being dropped.
- `offline`: the probe did not answer; the asset is unreachable.
- `maintenance`: the asset was intentionally taken out of service.

`maintenance` is set by hand. The copilot must never change status by itself.

## Zones

Screens are grouped into zones: `Bar`, `Terrace` and `VIP`. A zone failure is
almost always a broker or network problem, not a screen problem.

## Ownership

The AV operations team owns decoders and screens. The network team owns switches,
cabling and the control VLAN. When an incident crosses both teams, open it with
severity `high` and name both owners in the summary.
