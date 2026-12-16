# Worldwide acquisition dashboard

From the active checkout, run either command for the current UTC day.

```sh
uv run --offline --locked python -B -m quantlab.historian_dashboard
uv run --offline --locked python -B -m quantlab.historian_dashboard --json
```

The report reads local snapshots and worker files. It does not wake the downloader, use provider calls, start a backup or authorize research. Retry if a group committed during the read.

- Worker status comes from the last checkpoint. The space and backup check reads current local evidence separately. Other gates can still prevent dispatch.
- Time categories partition the elapsed window. Unattributed time has no established cause. Transfer speed measures saved responses over transfer spans. Daily transfer hours assume the same mix and exclude pauses, outages and unsuccessful requests.
- A trio means three stored endpoints for one address, including empty responses. The final trio count uses the shortest of the imported, replayed and restore-verified prefixes published by maintenance. Lag is the age of the first receipt beyond that common prefix, which can precede a successful backup while maintenance catches up.
- The target uses the known remaining queue and starts tomorrow. Realized rates include closed zero-intake windows. Missing prior reports suppress the realized forecast. Shortfall assumes those rates persist through the policy cutoff, while the cap scenario assumes perfect utilization. Neither forecasts new directory discoveries or earlier subscription expiry.

A dispatch still in flight at close makes the current window provisional.
The realized rate excludes it until the worker resolves it. Pending restore
counts use the maintenance restore prefix. Combined coverage also requires
import and replay, and counts no confirmed coverage when a prefix is unknown.
