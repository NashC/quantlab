# ETF lifecycle qualification

Run with the private directory containing the paired SQLite and JSON outputs
for eligibility-2021-25, attribution and exposure-study. Keep the files private.
The CLI verifies checksums, associated metadata and shared checkpoint before
publishing to a new file in a private directory. Capture its stdout for a receipt.

```sh
umask 077
set -C
PYTHONPATH=src python -B -m quantlab.lifecycle_qualification "$PRIVATE" "$PRIVATE/lifecycle.sqlite" > "$PRIVATE/lifecycle.json"
```

Check exit status before reading redirected output. Each input pair must come
from a trusted upstream run. Locally matched hashes cannot authenticate a source.

- The universe view retains the full frozen 9,045-code denominator across 60
  monthly fills in 2021–25, including active and delisted directory records.
  Absence from the trailing eligibility screen is explicit. The directory
  cannot establish complete contemporaneous coverage.
- Eligibility overlays public notices on trailing-price candidates. Only
  publications strictly earlier than the prior session date affect decisions.
  The conservative screen avoids announced closures and changes. Listing
  continuity checks based on later historical reviews mark uncertainty separately.
  Neither a candidate nor a snapshot identifier constitutes certified membership.
- Settlement separates reported final distribution rates and successor links
  from evidenced cash. Rates that may overlap vendor dividends are withheld.
  Two matched cash events use the stock-action ledger to test one hypothetical
  unit on the documented payment date. This is not a portfolio cash posting.
  Missing amounts remain null. Alias links do not splice prices.
- Holdings checks the rolling study and the 28 exposure-study paths, counting
  each shared 15-year path once. Planned exits, unfilled slots and recorded
  events are distinct. No recorded event means only that no matching registered
  event was found. Historical omissions or revisions can remain.
- Certification stays closed pending complete dated membership and event evidence.
  This audit changes no strategies or stored paths.
