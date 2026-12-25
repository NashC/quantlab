# Gold recovery through 2020

Use private copies of the frozen discovery package. Keep exports out of the live research library.

* G27. Run `python -m quantlab.gold_bangkok REPLAY BK_PANEL PACKAGE PRIVATE_OUT` against the standalone 412638 replay and breadth-v26 BK panel. The [SET notice](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=2020033663&symbol=S11) restores April 13–15, 2020. Of 894 directory rows, 335 had receipts in this copy. The three sessions supplied 119, 175 and 174 valid prices. Of 54 gaps with eligible anchors, 48 had complete chains. The 192 daily returns are diagnostics only. Obtain the remaining receipts, verify the December calendar, rebuild session indices and rerun eligibility, rankings and execution before promotion.
* G28. Run `python -m quantlab.gold_exchange_days PACKAGE SCHEDULES`. Each full schedule records its sources in venue_years.csv. NYSE 2014–20 and ASX 2020 matched exactly. A schedule match does not establish security eligibility or validate every listing's trading venue.
* G29. Use the documented returns.csv from gold_insert_replay. Call `gold_scan.scan(package, out, review=cash_folder, combined=returns_csv)` with Path objects. Both releases are pinned. The combined scan completed 514 of 2,964 single strategy paths, the union of 512 reviewed cash and 507 calendar paths with 505 in common. No Korean reference marks, Bangkok chains or Philippine calendar changes enter this result.
* G30. Run `python -m quantlab.etf_lab --gold-folder PACKAGE --gold-reviewed CASH_FOLDER --gold-combined RETURNS_CSV --gold-readiness OUT/combined_trials.csv`. Leaving off the combined flag requires a matching earlier readiness file. The Paris 2014 quarterly ETF comparison supports save and replay with holiday evidence. Supplements apply to held positions only. Historical discovery results can include leveraged or inverse ETFs and omit FX, taxes and market impact.

## Market-wide calendar scenarios

Run `python -m quantlab.gold_market_rebuild HISTORY PACKAGE BANGKOK_OUTPUT NEW_PRIVATE_OUTPUT` with the original discovery panels and the two pinned G27 CSVs. The three workers cover every market with a calendar difference. The remaining calendars stay unchanged. Results through December 2020 are retrospective.

For each market, compare the original signal set and 63-session momentum and volatility to the frozen release. Any mismatch sets the market to investigate. The corrected run uses 252 preceding traded returns, checks peer price paths and excludes reviewed cash windows. A bar on a removed date blocks that listing from the conflict forward. A missing inserted return interrupts the window. The Bangkok April chains are used only in subsequent monthly decisions.

| Market | Frozen listing-months | Corrected candidates | Added | Added with strict fill |
| --- | ---: | ---: | ---: | ---: |
| Bangkok | 1,704 | 1,818 | 114 | 114 |
| Manila | 577 | 718 | 141 | 141 |
| Bucharest | 36 | 38 | 2 | 0 |

The strict fill column is an after-the-fact execution check. Never use it to rank securities or replace missing trades. The two Bucharest candidates lack traded closes on May 3, 2016. Keep all three scenarios separate from Gold until the calendar evidence, holdings, rebalance trades and exits pass review. Calendar corrections cover specific dates and do not establish complete exchange calendars.
