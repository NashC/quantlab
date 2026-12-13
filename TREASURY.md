# Treasury yields and cash quotes

**Question** — How did the level and slope of the US nominal yield curve and the quoted cost of short-term cash vary over the data window? The collector preserves inputs for descriptive checks. It does not calculate returns, change the archived study or schedule work on the Pi.

## Collect or replay one year

Set `QL_HOME` to a private location outside the checkout. Run one command per requested series and calendar year. Omitting `--file` makes one HTTPS request to the official [Treasury XML service](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed). The service publishes annual files for nominal par rates from 1990 and for bill rates from 2002. No API key is required.

```sh
python -m quantlab reference treasury curve 2026
python -m quantlab reference treasury bills 2026
python -m quantlab reference treasury bills 2026 --file /private/path/to/bills.xml
```

Use annual XML for offline import. For the current year, expect a partial file. Preserve each retrieval independently. Compare observation counts, date bounds and overlapping quotes across vintages before combining years. Neither an observation date nor an XML update timestamp proves when a historical quote first became available.

## Interpret the rows

Each row has an ISO observation `date`. All `_pct` fields are **annual percentage points**. A quote of 3.72 represents 3.72%. The [Treasury rate definitions](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_bill_rates&field_tdr_date_value=2026) explain both conventions.

| Fields | Meaning |
| --- | --- |
| `par_1m_pct`, `par_1_5m_pct`, other months and `par_10y_pct` etc. | Nominal constant maturity par yields interpolated from indicative bids. Use the primary `BC_30YEAR` field only. The display field can contain zero during missing periods. |
| `discount_4w_pct` through `discount_52w_pct` | Most recent bill's bank discount quote, relative to face value on a 360-day basis. |
| `coupon_4w_pct` through `coupon_52w_pct` | Coupon-equivalent bill quote, based on purchase price and a 365- or 366-day year. Use the four-week field as the short-rate reference. |

A 10-year minus 2-year spread in basis points equals `100 * (par_10y_pct - par_2y_pct)`. A bill quote alone cannot determine a realized BIL or cash holding-period return. Any future investable simulation needs its own price, accrual, roll, timing and cost assumptions.

## Limits and checks

- The parser preserves zero and negative bill quotes. Absent optional maturities become null. It never fills gaps, substitutes averages or forces Treasury dates onto the stock exchange calendar.
- A valid row requires 3- and 6-month and 1-, 2-, 3-, 5-, 7- and 10-year curve quotes, or paired 4-, 13- and 26-week bill quotes. Other bill maturities must also be paired when present. Unexpected rate columns, duplicate dates or fields, weekend dates, malformed numbers, quotes outside the review range of −10% to 30% and mixed years fail validation.
- The importer rejects feeds advertising a next page. Explicit XML nulls on optional tenors count as missing. A valid file can still omit dates. New receipts report `quoted_rows` for every tenor, including zeros. These counts cannot certify the annual calendar.
- [TreasuryDirect](https://treasurydirect.gov/research-center/timeline/bills/) reports a suspension of 52-week issuance in 2001 and a resumption in June 2008. The 2002 XML contains five isolated 52-week quote pairs from January 30 through February 5 matching the four-week quotes. That combination warrants review, without proving an error. New imports retain all source bytes, set both 52-week fields to null for any quotes before June 2008, mark those rows with `review_52w` and list `quarantined_52w_dates` in the receipt. Other maturities remain available. Reimport old files to apply this check. Schema 1 replay preserves the original quotes.
- [Treasury's methodology notes](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve&field_tdr_date_value=2026) document unavailable tenors, including the 30-year suspension from February 18, 2002 through February 8, 2006. The curve fitting method changed on December 6, 2021.
