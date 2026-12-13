# P11 · Can the Treasury comparison proceed?

**December 13, 2026 · Blocked.** No release was approved and no portfolio was scored. The comparison needs a single reviewed paired Marilux capture for SPY, IEF and BIL. The existing paired snapshot covers SPY and BIL without original completion times. Staged IEF prices give 4,917 diagnostic raw closes, including 45 exact differences against EODHD. All 45 exceed half a cent. Of those, 43 exceed one basis point of the staged close.

## What changes the next decision

1. [Acquire](HISTORY_ACQUISITION.md) original raw and standard adjusted ZIPs for all three funds. Record each completion time and review the settings. Use the actual requested capture session. Keep the study fixed from May 30, 2007 through December 11, 2026.
2. Inspect IEF on September 4, 2007. The issuer and EODHD both report a September 10 payment. The staged Marilux dividend CSV lacks that ex-date. Adding issuer cash under EODHD share terms changes the modeled one-day return by **39.65 bp**. The EODHD adjusted return is within 0.085 bp of the with-cash model. Both feeds start at $84.14. EODHD closes at $83.65 and staged Marilux at $84.00. The price-only gap of −41.60 bp shrinks to −1.95 bp when adding $0.333602 only to EODHD. The raw price difference could mask a missing payment. Check the paired Marilux adjusted return before drawing a conclusion.
3. Seek [earlier split evidence and original BIL notices](P11_ISSUER.md). The November holiday can explain a published date differing from settlement. Keep the nominal, settlement and investor availability dates distinct.
4. Review [price episodes](P11_PRICES.md) and [per-fund checks](ETF_QUALIFICATION.md). Follow [private release and registration](MARKET_STUDY.md) only after outstanding issues are reviewed. [Daily commissioning](P11_OPERATIONS.md) is independent of historical eligibility.

## Rebuild the read-only brief

Choose a new output directory under a private parent outside Git and the archive. Use the exact identifiers from the [pilot](P10_REFRESH.md) and the [staged inventory](HISTORY.md#incomplete-deliveries) holding the three original dividend CSVs. The additional event folders below reproduce the broader split screen. Omit unavailable folders instead of inferring their coverage.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
base="$QL_HOME/providers/eodhd/historical"
uv run --locked --offline python -m quantlab.study_evidence \
  --batch "$BATCH" --eodhd-snapshot "$EODHD_SHA256" \
  --marilux-snapshot "$MARILUX_SHA256" --issuer "$ISSUERS" \
  --inventory "$MARILUX_INVENTORY_SHA256" --capture-through "$CUTOFF" \
  --extra-events "$base/pilot-20261211/delivery" \
  --extra-events "$base/inception-spy-20261211/delivery" \
  --extra-events "$base/inception-ief-20261211/delivery" \
  --extra-events "$WEEK" --operations "$PRIVATE_DIR/operations.json" \
  --out "$PRIVATE_DIR/brief"
```

Replace `--out` with `--verify` using the same folder to replay every input and compare both files byte for byte. Schema 2 records the per-fund price reference, payment scenarios, split coverage by publisher and unresolved cash conflicts. The Markdown brief identifies the accompanying canonical JSON by SHA-256. Keep the private inputs, Git revision, command arguments and these two files together. A changed action-decision chain, study protocol, input or observation can change a replay. Preserve the previous report and generate a new one to compare. Publication uses a new directory and exclusive files. A partial directory after an interruption fails verification.

- Supply `--release ID` or `--registration ID` to verify an existing owner decision on the selected snapshot. The default evaluates the snapshot alone. No mode creates a decision. The original study checks remain visible separately from diagnostic findings.
- Optionally add `--audit` with the [P9 audit](P9_AUDIT.md), repeat `--diagnostics FILE` for every contributing report and supply `--gld-workbook` if the sponsor workbook was used. Add `--quotes` and `--additional` for private price transcriptions. The integrated check rebuilds diagnostics from archived inputs. Regenerate the audit and diagnostics for every new pilot. The reproducible comparisons cannot authenticate the publications.
- Omit `--operations` when no [delivery report](P11_OPERATIONS.md) is available. This optional input is a dated observation. Use a current report with both scheduled sessions and the primary receipt hash for each supplement. The command checks consistency and hashes its contents. It does not query the Pi or poll for updates.
- Exit 0 means `READY` for a separately requested run. Exit 2 with a written or replayed report means `BLOCKED`, `REVIEW`, `AWAITING_APPROVAL` or `AWAITING_REGISTRATION`. A processing error exits 1. An argument parsing error exits 2 with usage instructions and no successful report message. `REVIEW` highlights disagreements even if formal qualification passed. It never alters a release or an owner decision.

## Interpreting the three-source check

Across 442 fund and ex-date combinations, all three original amounts agree exactly on 75. The issuer and Marilux alone agree on 347, the issuer and EODHD alone on one and the two vendors alone on 14. Four amounts differ across all three. One IEF observation is missing. Among complete triples the largest modeled daily cash difference is below 0.005 bp. Source agreement and small effects cannot establish the correct terms.

Use original cash per share at the ex-date. In the EODHD scenario, multiply the difference between the largest and smallest cash amount by the reported new-to-old share ratio and divide by the prior close. The ratio is one when the EODHD ledger reports no split. This is conditional on that ledger. Missing values have no range. A missing dividend file leaves the comparison unavailable. Only an absent row in an available file can trigger the omission calculation. For an issuer payment also reported by EODHD but absent from Marilux, compare adjusted growth against both price-only and cash-inclusive growth using each feed's adjacent closes separately. The staged comparison requires valid closes for both consecutive sessions, uses the same EODHD split assumption on both paths and excludes cash from the staged side. Neither scenario imputes a value into the source.

Separate exact raw close differences, daily adjusted-return differences above 1 bp and relative drift above 1 bp. Neither the raw archive nor multiple overlapping action records can supply a missing primary series. The report preserves each evidence identifier, per-fund status, current correction references, disputed dates and the original study checks.
