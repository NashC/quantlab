# Pi acquisition pilot

**Inactive.** The Mac remains the only live worldwide writer. The existing Pi socket
continues to serve it. Files here are for a one-day pilot, with no automatic takeover.
Do not load the timer or write an ownership pin on a running Mac queue.

## Evidence and limits

- On December 16 the Pi had 57 GiB free on its only microSD device. The current
  research vault shares that disk and cannot back up new Pi receipts independently.
- A synthetic receipt encrypted by the actual Pi was copied once over pinned SSH,
  verified again without copying, decrypted on the Mac and restored byte for byte
  through a temporary local Restic repository. This test cannot authorize cutover.
- The service retains the existing shared ledger, protected scheduled jobs,
  provider headroom, 54,000-unit daily ceiling, 300 jobs per group, backup breaks,
  Saturday exclusion, 20:00 UTC stop and January 10 UTC exclusive cutoff.
  The pilot admits history jobs only. The initial pilot should use 300 jobs.
- Pi spool and Mac inbox each stop at 1 GiB, with a 50 GiB free floor, additional
  1 GiB margin and simultaneous restore allowance. No automatic deletion.
- The Mac signs a short-lived assertion of space and both backup checks. The Pi
  requires both checks since the latest hourly :35 boundary. Loss of the Mac
  after a valid check allows only the remainder of that interval. A Pi alone
  cannot renew this evidence. Full overnight autonomy still needs independent
  backup and verification of the collector and research inventories.

## Disabled deployment components

1. Use the same private collector service account and paid ledger. The system
   timer invokes pi_runner.py only if the administrator pins the queue and
   runner configuration. The service never accepts a caller-selected role.
   The bridge has a separate nash-only Unix socket, no network listener and no
   provider credential. The Mac's pi_mac.sync_agent renders a two-minute
   LaunchAgent for the private Python runtime containing quantlab and the
   adjacent pi_stage.py. It pulls authenticated ciphertext and signs readiness
   with a different key. A failed sync cannot renew readiness.
2. Provision a physically separate encrypted repository with dedicated SFTP
   access and Restic on the Pi. Pin the numeric server address, SSH identity,
   ED25519 host key and repository ID. pi_vault.protect must prove a restore
   from that host and the Mac must decrypt the restored sample. Test recovery
   of the private decryption key independently. Keep keys out of the checkout.
3. The root-owned pi-runner.json selects queue, spool, gate, mac_signer,
   recipient, recipient_sha256, restore_bytes and vault. Vault fields are
   repository, repository_id, password_file and identity_file. The host pin
   lives alongside password_file with suffix .known_hosts. Use a dedicated inbox and spool per handoff. Keep the spool under a private
   service-owned parent on the same filesystem as its restore workspace.
   Keep other service files outside the spool. Ensure
   the existing export inventory still passes before allowing a live pilot.
4. Only after a quiet, fully reconciled Mac window, obtain the exact
   audit_world.reconcile verified prefix. pi_mac.queue verifies it against
   the full archive and filters deferred and already saved jobs. Drain and
   disable Mac launch paths before pinning the fresh UTC day. Record the
   queue epoch, restored_prefix, restored_sha256, idle_sha256, vault_sha256
   and day in a root-owned pi-handoff.json after verifying the underlying
   artifacts. Hashes alone do not prove idle state or vault independence.
   prepare_pi refuses a day with prior grouped dispatches. Retain an encrypted
   copy of handoff evidence and the ownership database for recovery.
5. Prove both sides of the fence and replay the first complete inbox batch
   against a scratch copy using historian.receive_group. Match original job
   order, payloads and ledger reservation. Require a new Mac archive replay
   and encrypted restore before extending the pilot. Inbox delivery alone
   never promotes data to the live database. Production merge and automated
   rollover remain disabled pending this check.

## Failure handling

An unresolved intent, partial provider response, vault outage or stale gate
blocks further progress. Keep the original reservation charged. Never edit a
cursor to force progress. Preserve both copies, reconcile with the shared
ledger and restore originals before a new handoff. Do not remove the
ownership database to recover a stalled job. Either the pin or database
fences the Mac. A rollback requires stopping the Pi timer, draining requests,
proving no unresolved reservations, importing and restoring verified receipts,
and rebuilding the Mac queue before releasing ownership.

## Rehearsal

Run from the checkout with its Python environment and PYTHONPATH=src.
The first two commands use isolated tests. The last uses temporary directories
on the Pi and Mac, the existing SSH host pin and a disposable public certificate.
Neither uses provider credentials or a live reservation.

```sh
python -B -m unittest discover -s collector -p 'test_*.py'
python -B -m unittest discover -s collector -p '*_tests.py'
python -B collector/pi_rehearsal.py
```

## Removing the hourly Mac dependency

**Decision on December 16.** Keep the signed Mac gate until a separate always-on
verifier can demonstrate equivalent coverage. Moving the timer alone cannot do
that. The current Pi has one microSD device, with 57 GiB free at inspection.
The Pi research repository and collector share that device. The collector
repository is on the Mac. No independent staged-receipt repository has passed
a restore. Neither a longer signature lifetime nor a second directory on the
Pi protects against loss of that device.

### What must move

| Current check | Where it runs now | Evidence needed without the Mac |
|---|---|---|
| Ledger and daily feeds | Mac pulls the Pi export under the shared archive lock | A separate verifier pulls the same allowlisted export. Replay all reservations and protected feeds, check history monotonicity and cooldowns, and restore the encrypted snapshot. |
| Research archive | Mac inventories both research roots and checks the Pi vault | Pin a complete restored base when ownership changes. During disconnected operation require an enforced read-only base. If any writer can change it, the verifier needs live access to the authoritative files or acquisition must pause. |
| New worldwide receipts | Pi pilot stages encrypted groups | Back up every sealed object, the ordered queue and the ownership journal to independent storage. Restore and verify the exact filename, bytes, batch order, reservation and decryption before crediting coverage. |
| Freshness and storage | The Mac signs both successful checks after :35 | An independent verifier signs a new receipt each interval. Bind it to day, queue digest, restored base, repository IDs, snapshot IDs, ledger position and last acknowledged group. Check expiry, pending and overdue flags, restore ages and weekly full-data checks. Keep the Pi floor, simultaneous restore, margin and spool cap. Recheck Mac space before import. |

The current locked [collector export](collector/backup/quantlab-export@.service)
includes calls, quota and scheduled feeds. It omits the pilot SQLite journal,
queue and sealed spool. Copying that export alone would lose recovery evidence.
Use a consistent SQLite backup under the ownership lock, including any pending
intent, alongside the immutable queue and its pin. Restore on a clean machine
with an independently recoverable decryption key. A restore of ciphertext
alone cannot establish that the research data can be used.

### Recommended trial

1. Use a separate always-on host with dedicated storage, restricted access and
   independent recovery credentials. Run the verifier in observation mode.
   Start with both existing hourly checks and compare signed results against
   the Mac through at least two :35 boundaries. No second provider client.
2. Freeze an isolated copy of the restored research base and simulate Mac
   loss for two hours. Test a changed base, missing receipt, stale signature,
   rolled-back cursor, unavailable vault, mismatched key and occupied writer.
   Every negative case must stop before the next paid reservation. If the
   live research files cannot be frozen, move their authoritative storage
   to the always-on host before removing the gate.
3. Rebuild the base and new groups from independent storage on an empty target.
   Reconcile the exact ledger and replay hashes. Measure elapsed throughput
   including restore time. A timer with a 60-second cooldown after each 300
   responses adds three hours at 54,000 responses, before backup work.
4. Keep daily acquisition on the Mac until the independent recovery exercise
   passes. Any later pilot needs a fresh UTC day and exactly one owner.
   The replacement verifier and autonomous rollover are proposals. The
   committed pilot only accepts the existing signed Mac readiness evidence.

## Cloudflare R2 Standard pilot

Use a dedicated private bucket named `quantlab-pi-pilot` with Standard storage,
default jurisdiction and public access disabled. Check account-wide included
storage and operations before the trial. R2 is metered. Do not proceed with
unknown headroom or enable recurring uploads. Create an Object Read & Write
credential scoped only to this pilot bucket. Keep it and an independent random
Restic password (at least 24 characters) in a password manager.

From collector/ in a private terminal with Restic installed, run
`python3 -B pi_r2_trial.py --initialize` once against the empty pilot bucket.
Save the printed repository ID. For a second trial use
`python3 -B pi_r2_trial.py --repository-id ID` with that trusted ID.
Each of these commands writes one small randomized synthetic snapshot and restores it
with the cache disabled. No real receipts or ledger files are read. The
fixture uses the spool naming convention but contains no CMS data. Restic
encrypts it. The trial leaves the repository intact and never authorizes
dispatch. No credentials belong in the checkout or command line.

Before production, prove recovery from a second host with independently
retained keys, measure storage and request costs, enforce a budget, protect
against deletion with separate recovery controls, and complete the ownership,
ledger and research safeguards above. The scheduled vault remains SFTP only.

### Second-client recovery and ownership evidence

Retain the repository ID, full snapshot ID and SHA-256 from the trial separately.
On another machine use a bucket-scoped Object Read credential, the original
Restic password and `python3 -B pi_r2_trial.py --repository-id ID --restore SNAPSHOT SHA256`.
This checks the repository and dumps the exact sample with locking and cache
disabled. It does not create another snapshot. It cannot sign a live gate.

The offline [recovery helper](collector/pi_recovery.py) captures the journal
through SQLite backup under both scheduler and account locks. The journal
contains the queue, pin, attempts, pending intents and acknowledged snapshots.
The helper includes exact quota files, cooldown marker and sealed receipt
inventory. Treat the returned bytes as private and encrypt immediately into
a separate checkpoint directory. Keep the trusted checkpoint digest and
operator pin outside the backup. The receipt objects themselves must be
backed up separately. Verification reconstructs the ledger in scratch space,
checks the restored journal against each batch and ciphertext, and decrypts
each available receipt using a separately supplied recovery key. It checks
job order, slot, timestamps, framing and payload hashes. A valid partial
receipt remains pending. Verification writes nothing to the collector.

The synthetic scheduler tests exercise these steps. Live publication, retention
and rollback protection, full database replay, scheduled feed
coverage and the hourly independent verifier remain cutover gates. Neither
the trial nor this helper enables the Pi timer.
