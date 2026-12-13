# Historical data quality dashboard

Use this private, offline page to decide which gaps and discrepancies to investigate. It renders the current [qualification report](HISTORY_QUALIFICATION.md) for one verified [snapshot](HISTORY.md). Opening the HTML makes no requests and requires no JavaScript.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history dashboard "$SNAPSHOT_SHA256" \
  --out "$PRIVATE_DIR/history-quality.html"
```

Choose a new filename in an existing private directory outside the archive, Git and synced folders. Add `--events "$EVENTS_DIR"` for [independent action checks](HISTORY_EVENTS.md) or `--inventory "$INVENTORY_SHA256"` to show a separate staged download. Both are optional. The command can write a page for a blocked dataset. Use `history qualify` for automation and check its exit status.

## Qualification by ETF

Select the ticker in the summary table to open its blockers. The link beside the detailed heading returns to the same fund. On narrow screens each fund has its own labeled list. The suggested next step highlights one issue. Read all the findings before collecting a replacement.

- **Closes** counts sessions with one close for this fund in the snapshot. Staged prices have their own summary below the table. The overview counts funds with a close in the shared window. A staged pair counts as complete only with usable raw and adjusted rows on every expected date. Open a staged fund for the first unpaired date and the number of adjacent return intervals. The summary identifies funds lacking both snapshot closes and any staged price file.
- **Cash and splits** describe the date span of each independent ledger. Full covers every requested return date, Partial overlaps only part, Outside misses the requested dates, and Missing means no ledger was provided. A one-close window has no returns and shows N/A. A full span can still contain discrepancies.
- **Returns checked** includes flagged and partial comparisons. Read the independent action result and dated findings to distinguish a successful check from a disagreement.
- **Volume** and the **fund result** come directly from qualification. Dataset blockers, such as incompatible retrieval days across funds, can still block a snapshot even if each fund passes.

## How to investigate

1. The overview names funds missing from the price snapshot. **Qualification and shared gaps** shows the dataset blockers, the longest continuous run of common sessions and all missing intervals. A common return requires an unambiguous close on two adjacent trading days for every fund. A missing close can remove both neighboring returns.
2. **ETF coverage** uses one time scale across the ten rows, starting on May 30, 2007. Green marks observed closes and amber marks gaps. Very short intervals can merge visually. Open a row with a click, tap or Enter for exact counts, dates and reasons. Full history uses each fund’s own target start. An earlier gap can leave the shared window intact.
3. **Source returns** covers the full imported series. Look for an absent fund, missing action coverage or a dated mismatch. **Independent actions** checks returns ending after the opening close in the shared window. Look for evidence dates, discrepancies and diagnostics. A partial overlap reports only the dates and returns checked. It cannot clear the whole window. Paired price discrepancies list the affected OHLC fields. Expand long findings lists for dates and values. A price-only match on a cash date warrants investigation. A backward adjustment can explain a discrepancy without clearing it. Share-unit checks appear under Volume.
4. **Separate Marilux downloads** shows staged raw and adjusted prices and dividend files, if supplied. Open each staged fund to compare dates present across its full history with usable sessions inside the shared window. Invalid bars still count as dates present. A staged usable row has passed basic row checks only. It cannot fill the snapshot’s gaps or change its status.

   Dividend comparisons use the union of cash dates reported by either source over the evidence overlap. Exact matches, unmatched dates and differences in USD per share are shown separately. No overlapping payments leave the comparison inconclusive. The total of exact matches includes provisional matches, which also have their own count. A flagged secondary receipt or a calendar used to support scheduled ex-dates still needs review even if amounts match.
5. **Snapshot and evidence** lists hashes, capture and retrieval times, the trading calendar and volume basis. Retain the original private inputs. Regenerate the page from the same IDs after changing software or supplying new evidence.

The page reports data quality alone. A pass requires a separate research decision before the dataset can be used in a portfolio study. The [browser suite](tests/browser/README.md) checks the page using synthetic data.
