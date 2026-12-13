# Research registry

Run from the current software checkout with the existing private archive. Open the printed file URL.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab dashboard --registry
```

For a linked copy, choose a **new** folder on a private local disk. The parent directory must already exist. Open `index.html`, select **Open dashboard** and use **Run details → Return to research registry** to return. Keep the folder together. The export includes detailed run dashboards with ledger values for every eligible card.

```sh
uv run --locked --offline python -m quantlab dashboard --registry \
  --pages "$HOME/Library/Application Support/QuantLab/Registry-$(date +%Y%m%d-%H%M%S)"
```

The offline page lists completed market development runs and replayed frozen results, newest first. Each card keeps one scoring period and both passive controls together. Development screens are exploratory. Multiple runs on the same snapshot share evidence. The counts include failed and unfinished development and evaluation attempts. A pending frozen evaluation contributes to the counts only. Fixtures, paper observations and replay attempts have no separate results here.

Expand **Evidence and run command** for the run, freeze or registration ID, code revision, report and input hashes, replay IDs and the command that opens the full dashboard. **Run details** in a frozen dashboard shows the recorded owner decision. A computed Archive screen and an owner Stop are separate records. Only Stop produces the Archived label. The dashboard cannot authorize research or paper activity.

The registry checks the saved artifacts against completion receipts and validates the displayed figures against the ledger. A replayed frozen result must match its archived freeze and seal. A decision must bind the same run, stage, snapshot, report hash and computed disposition to its specific completed replay. A newer replay cannot repair a broken decision. An inconsistency stops publication. The page does not check live release authority, rerun the model or mutate any records. Restore and verify evidence before investigating discrepancies.

Keep generated files private. The index excludes notes, priors, price rows, full reports and error messages. A full run dashboard includes detailed evidence. Use `--out` with a new HTML path outside the checkout and archive to keep a copy. Regenerate the registry to see later events. The scheduled market page continues to use its pinned development view.
