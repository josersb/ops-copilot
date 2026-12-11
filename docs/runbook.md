# Operations runbook

This is the demo runbook for a shared audiovisual venue: a small control room, a
state broker, and a set of TVs fed by HDMI-over-IP decoders. Everything here is
synthetic: the asset ids, the zones and the procedures exist only to exercise the
copilot.

## Restart a DTV4 decoder

A DTV4 decoder that stops answering on the control network can be restarted
without touching the rack.

1. Identify the decoder from the asset id: `TV-14` maps to decoder `DTV4` in the
   inventory database.
2. From the control host, run `dtvctl restart DTV4`. The command drains the
   current stream, reboots the decoder and waits for the health probe.
3. Watch the broker: the asset should return to `online` within 45 seconds.
4. If the asset is still `offline` after 45 seconds, do not restart it twice.
   Open an incident with severity `medium` and check the switch port.

Restarting a decoder interrupts every TV mapped to it, so prefer a maintenance
window when the venue is open.

## TVs are black

When one or more TVs show a black screen, triage in this order:

1. Check the broker status for the affected asset. `offline` means the decoder
   is not reachable; `degraded` means the stream is unstable.
2. If a single TV is black and the broker reports `online`, reseat the HDMI cable
   and confirm the TV input is on the correct HDMI port.
3. If several TVs on the same decoder are black, restart the decoder following
   the procedure above.
4. If the whole zone is black, check the state broker before touching decoders.

## State broker restart

The state broker keeps the desired routing for every destination. Restart it only
when the API answers but the reported state does not match reality.

1. Announce the restart in the operations channel.
2. Run `systemctl restart state-broker` on the broker host.
3. Wait for `GET /health` to return `ok`.
4. Re-apply the active preset so the broker reconciles hardware with intent.

## Nightly checks

- Confirm every asset is either `online` or has an open incident.
- Verify the broker responded to the health probe in the last five minutes.
- Check that no decoder has rebooted more than twice in the last hour.
