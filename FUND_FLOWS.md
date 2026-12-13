# ETF NAV and estimated net issuance

**Question.** Can changes in an ETF's reported size be separated into changes in NAV and changes in shares outstanding? This offline diagnostic covers the five iShares funds with private issuer workbooks on hand. It does not qualify prices, verify all split history or supply investable signals.

## Import an existing workbook

Use the original US iShares spreadsheet with the Holdings and Historical sheets. Keep the workbook, notices and acquisition receipt together in private storage. No issuer scraping, spreadsheet execution or external upload is needed.

```sh
# From the project environment with QL_HOME set outside the checkout
for symbol in EEM EFA IEF IWM TLT; do
    python -m quantlab reference flows "$symbol" "$QL_HOME/history/issuers-20261212/$symbol.xls" || break
done
```

The reader checks the fund name and accepts the observed SpreadsheetML format only. It uses NAV per Share in USD, ignoring the optional Non-FV NAV column. It rejects duplicate dates, unexpected columns, nonpositive values and fractional shares. Only the issuer marker `--` denotes missing data. The other five ETFs require their own issuer evidence and format checks.

## Check a complete period

Use the printed snapshot ID. This command replays the private workbook first.

```sh
python -m quantlab reference flow-summary SNAPSHOT --start 2007-06-21 --end 2007-07-02
```

The window includes each XNYS session ending within the two dates. Its first interval requires a baseline from the preceding session. The result reports expected and estimated interval counts and the date and reason for each exclusion. Even one missing or flagged interval makes the total `null`. With the current IWM workbook all eight intervals in this example are withheld. No partial sum is displayed.

## Interpret the estimates

For adjacent XNYS sessions in one workbook, the diagnostic computes

```text
net_flow_usd[t] = nav_usd[t] × (shares_outstanding[t] − shares_outstanding[t−1])
```

The signed estimate values net creations or redemptions at today's NAV. A rising NAV with unchanged shares gives zero. This eliminates the valuation change on the prior shares. Distributions receive no separate flow adjustment. The [ICI guide to ETF primary markets](https://www.ici.org/faqs/faqs_etfs) explains how creations and redemptions can involve baskets of securities. Secondary-market turnover, investor cash transfers and execution prices cannot be inferred from this estimate.

Rows preserve the observation `date`, `symbol`, `nav_usd`, `shares_outstanding`, `flow_status` and `net_flow_usd`. Dollar amounts are decimal strings. Shares are integers. Missing fields are null. Only `estimated` has a numeric flow. Never sum a period with missing intervals as if those flows were zero.

| Other flow status | Why the estimate is withheld |
|---|---|
| `first_session`, `session_gap` | No baseline or a missing XNYS session. No filling or bridging. |
| `non_session` | Extra issuer observation retained for inspection and excluded from comparisons. |
| `missing_input`, `missing_previous` | NAV or shares absent at either endpoint. |
| `split_review` | Known split boundary. Preserve reported units and skip the transition to avoid double adjustment. |
| `basis_review`, `previous_basis_review` | A NAV or share level changed by a factor of 1.25 or more in either direction. Suppress both the jump and the following interval for review. |

The 1.25 ratio is a conservative engineering screen. It can suppress genuine large flows and miss smaller unit errors. The exception list includes the June 9, 2005 splits reported for [EEM](https://www.sec.gov/Archives/edgar/data/83246/000114420410047411/v195623_424b2.htm), [EFA (three for one, issuer annual report, note 4)](https://www.sec.gov/Archives/edgar/data/1100663/000119312505198412/dncsr.htm) and [IWM (two for one, CME filing, page 1)](https://www.cftc.gov/sites/default/files/files/submissions/rules/selfcertifications/2006/rul011306cme001.pdf#page=1), plus the [July 24, 2008 EEM split](https://www.nasdaqtrader.com/content/phlxmemos/2008/Jul/1410-08.pdf). Further corporate actions and the issuer's historical unit conventions still need independent confirmation.

## Investigate withheld intervals

Use the snapshot ID from the workbook import. The command verifies the archived bytes and replays the original parser offline.

```sh
python -m quantlab reference flow-review SNAPSHOT
python -m quantlab reference flow-review SNAPSHOT --baseline 2007-05-30 --through 2026-12-11
```

The first command reviews the whole workbook. The second counts intervals ending **after** the opening close up to and including the cutoff. Supply both bounds on regular XNYS sessions in the source range. The baseline observation must exist. An absent cutoff observation within that range appears in `missing_sessions`. The first interval retains the actual preceding observation, including a jump at the baseline. A following guard links to its original `trigger_date`. The session count reconciles to estimated rows, initial rows, withheld rows and absent dates.

- `withheld` reconciles to the dashboard count across the entire workbook. `reasons` separates initial jumps, following guards, split dates, missing inputs and gaps. Absent sessions appear in `missing_sessions` separately because they have no issuer row. The next observed session after a gap cannot use the older observation as its baseline.
- `clusters` groups consecutive withheld XNYS sessions. A holiday or extra issuer row leaves session adjacency intact. A missing session breaks a cluster. Use `findings` to inspect each date and the prior session’s inputs. For a comparison starting with a baseline close, count interval ends strictly after the baseline through the cutoff.
- `jump_fields` counts the fields responsible for each primary jump, counting a simultaneous move once. Each finding shows current divided by prior levels rounded to ten significant digits. The screen uses unrounded inputs. A split date can show large changes while retaining its separate split status. Missing endpoints have no ratio.
- Review source units and effective dates against independent records. Look for large reversals in shares while NAV changes little. Smooth levels around a split cannot establish how the source restated history. Keep estimates withheld until the evidence supports a separate correction. The review never edits a receipt or issues a price qualification decision.

Keep the report private with its snapshot ID. It contains issuer observations.

## Review before use

The December 12, 2026 local checks found every expected XNYS date in the five workbooks from May 30, 2007 through December 11, 2026. There were 15 additional non-session observations across the funds. Large changes in IWM shares leave every interval ending June 21 through July 2, 2007 under review. Resolve those source discrepancies independently before interpreting the period.

Treat the workbook as a single current vintage. A row's date is a valuation label. Release times, creation and redemption settlement lags, revisions and historical publication availability are unverified. Preserve retrieval timestamps and never backdate availability to a row's date. Keep this diagnostic separate from portfolio inputs and the frozen study.
