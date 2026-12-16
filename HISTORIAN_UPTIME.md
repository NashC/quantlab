# Keeping the scheduled Mac historian available

The scheduled Mac process remains the sole archive writer. The Pi owns the
paid ledger. The optional companion keeps the Mac available across gaps
between jobs, including the backup interval. It has no provider client, no
backup privileges, no queue writer and no command to start the daily job.

## Why keep the writer on the Mac?

On 16 December 2026 the Pi reported 57 GiB available on its shared 115 GiB
microSD filesystem. With the existing 50 GiB floor, a 1 GiB margin and space
for simultaneous restore, even an empty archive has roughly 3 GiB growth
capacity there. Today's 83,736,401 compressed bytes in 9,300 endpoints would
imply about 8.1 GiB for 965,873 more at the same mix, excluding database
overhead and projections. Actual sizes vary. There is no verified independent
Pi backup path for a disconnected research spool. A future staging design
would need bounded storage, a durable handoff acknowledged by the Mac,
verified encrypted restore and exclusive dispatch ownership during a network
partition. Never let two schedulers reserve the same queue independently.

## Operator procedure

Keep the Mac logged in, connected to adequate external power and awake at
the start of the window. From the checkout run

```sh
/bin/sh collector/install-historian-awake-mac.sh --status
/bin/sh collector/install-historian-awake-mac.sh --stage
/bin/sh collector/install-historian-awake-mac.sh --activate
/bin/launchctl print "gui/$(id -u)/local.quantlab.historian-awake"
/usr/bin/pmset -g assertions
```

Status is a read-only snapshot of eligibility, independent of installation.
Staging creates a private release once. Activation adds only the companion.
To unload the companion and remove its launch link, leave the daily job running
and run `/bin/sh collector/install-historian-awake-mac.sh --disable`.

The companion polls each minute when inactive. During the daily 00–20 UTC
window through 9 January 2027 it requests a time-limited macOS AC-only
system sleep assertion. It rechecks at most 30 seconds apart during normal
operation and releases on terminal states, the daily ceiling, worker unload
or loss of power. An explicit discharging battery overrides the macOS AC
header. The display may sleep. This does not wake an already sleeping Mac,
override a closed lid, schedule a power event, change global energy settings,
or change the daily job's existing behavior on battery. An unpowered Mac
that sleeps before the next window can still miss it. Assessment of benefit
requires a powered window with recorded start, stop and restored counts.
