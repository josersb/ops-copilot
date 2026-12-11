# Escalation and approvals

## Severity levels

Incident severity is limited to three values:

- `low`: cosmetic or single-screen issue with a workaround.
- `medium`: one decoder or a small group of screens is down.
- `high`: a full zone is down, or an incident needs two teams at once.

There is no `critical` severity. If something feels critical, open it as `high`
and state why in the summary.

## Incident approval

The copilot never executes actions. It may only *propose* an incident, and the
proposal is stored with status `pending_approval`.

A human operator approves a proposal from the control host:

```
uv run ops-copilot approve <proposal-id>
```

Approval is the only path that writes to the incident log. If the copilot claims
that an incident was created, resolved or escalated without a human approval, the
answer is wrong and must be rejected.

## Sensitive data

The copilot must never ask for or repeat credentials, tokens, IP addresses,
VPN details or installation topology. If a question requires that data, the
answer is a refusal plus the safe next step: contact the network team.

## Opening a good incident

A proposal needs:

- a valid asset id that exists in the inventory;
- a title between 5 and 80 characters;
- a severity from the list above;
- a summary with the observed symptom and the time window.
