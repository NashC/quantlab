# Versioned cash and split decisions

Use a private verified snapshot with action records. Each chain covers exactly one snapshot and one ETF. A later delivery starts a new chain. Keep the original price and action files intact. [Investigate discrepancies](ACTION_RESOLUTION.md) first, then record only the terms supported by the evidence.

## Review and record

Place a decision JSON file and its source documents together in a private directory. The following example uses invented data. Replace both hashes, the timestamp, source details and terms before use.

```json
{
  "schema": 1,
  "snapshot_sha256": "FULL_SNAPSHOT_SHA256",
  "symbol": "XHB",
  "previous_sha256": null,
  "decided_at_utc": "2026-12-13T19:30:00Z",
  "changes": [
    {
      "date": "2025-01-03",
      "kind": "cash",
      "before": "0.12",
      "after": null,
      "status": "CORRECTED",
      "reason": "The issuer withdrew this payment.",
      "sources": [
        {
          "file": "notice.pdf",
          "sha256": "FULL_DOCUMENT_SHA256",
          "url": "https://example.org/notice.pdf",
          "locator": "Page 1, withdrawal for January 3",
          "type": "issuer"
        }
      ]
    }
  ]
}
```

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab action-corrections list
uv run --locked --offline python -m quantlab action-corrections scan "$PRIVATE_DIR/decision.json"
uv run --locked --offline python -m quantlab action-corrections record "$PRIVATE_DIR/decision.json"
uv run --locked --offline python -m quantlab action-corrections replay "$CORRECTION_ID"
```

- Set `previous_sha256` to the current correction ID from `list` for a revision. Submit only changed dates and kinds. Other decisions carry forward. A stale writer cannot create a competing branch. Identical retries of the current record return the same ID.
- Always copy `before` exactly from the normalized **original** capture. A missing row is null. Use positive fixed-point strings for USD per post-event share (`cash`) or new shares per old share (`split`). To change the date, remove the old event and add the new one in a single revision. Do not encode property distributions as cash or splits.
- `OPEN` preserves the original terms and marks uncertainty. Reopening restores the original terms in the scenario. `CONFIRMED` also keeps the original terms, with supporting evidence. `CORRECTED` requires a different value. Use null in `after` to exclude the row. Neither an absent workbook entry nor an annual total alone establishes a cancellation.
- Use `issuer`, `exchange`, `filing` or `review` for each document. A local transcription is a review. Include a public HTTPS URL and precise locator. Never include credentials or signed links. Each source must be a regular file of at most 32 MiB. Resolving a decision requires at least one primary document. The reviewer must check the publication, terms and units. Replay verifies bytes, scope and chronology, and cannot authenticate a transcription or establish what was known on the ex-date.

## Read a version

The receipt retains the submitted changes, effective decisions in `entries`, derived `effective_actions`, and fresh `validation` against the original bars. The original data and the vendor's adjusted prices remain unchanged. A new return gap can indicate that the adjusted series still includes a disputed payment. Never add the cash again to an adjusted return. Use an independently checked raw-close reconstruction for economic returns. See [distribution evidence](DISTRIBUTION_EVIDENCE.md).

`scan` previews the scenario. `record` stores the evidence under `history/objects` and the version under `history/action-corrections`. `replay` rebuilds the entire chain from these objects. Keep the ID with each dated review. The [individual ETF assessment](ETF_QUALIFICATION.md) discovers current chains on both sides of each price comparison. Open or changed terms in scope block the original series. New dataset releases also check decisions on the snapshot being released. Prior release receipts remain replayable against their original evidence. No scenario modifies a research panel or authorizes a study.

## Compare a fiscal year with State Street

Use a correction ID for a fund with the original issuer workbook attached. Copy the workbook SHA-256 from the receipt. Supply the absolute value of the fiscal distribution total from Financial Highlights to cents. For example, this checks [XHB in fiscal 2026](DISTRIBUTION_EVIDENCE.md).

```sh
uv run --locked --offline python -m quantlab action-corrections cash-audit "$XHB_CORRECTION_ID" \
  --workbook-sha256 "$WORKBOOK_SHA256" --fiscal-end 2026-06-30 --filed-total 0.72
```

The audit reconstructs the pinned version and compares the original, corrected and issuer cash totals by ex-date. It reads the archived workbook and requires that every cash decision in the year cites that version. It checks the capture spans the fiscal window, and stops if payments might require conversion across a split. Check issuer and vendor coverage separately. The dated rows distinguish an issuer zero from an absent date, and report agreement to half a mill separately from exact matches. The annual screen includes the half-cent boundary and always returns REVIEW. The filed total is a manual transcription. Record the page number and document hash with the review.

Use public links without credentials, query strings or fragments. The fixed State Street financial statement viewer query and PDF page anchors are supported. Scanning and recording both check the current predecessor. Use replay to inspect a superseded version.
