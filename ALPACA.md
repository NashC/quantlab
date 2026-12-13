# P4.9e · Alpaca Basic decision

**12 December 2026 · Defer.** Keep the existing feeds. Alpaca could help investigate recent price and volume differences. Its history starts too late for the full ten-fund comparison starting May 30, 2007. The lab also needs replayable private archives across account closure. No account, subscription, live entitlement test or data download was needed for this evaluation.

## Technical fit

| Question | Finding |
|---|---|
| How much data? | The [individual Basic plan](https://docs.alpaca.markets/us/docs/about-market-data-api) lists US equities and ETFs, $0, historical coverage since 2016 and 200 historical calls per minute. Even a paid upgrade in that table has the same start year. Check each fund's actual first observation independently. |
| Which feed? | [Alpaca's FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) distinguishes real-time IEX from consolidated SIP. IEX alone is unsuitable for consolidated volume checks. For a confirmed SIP entitlement, explicitly request `feed=sip` and set the historical end at least 15 minutes in the past. Never rely on the subscription-dependent default or silently retry with IEX. |
| Which bars? | The [daily bars API](https://docs.alpaca.markets/us/reference/stockbars) supports raw, split, dividend and spin-off adjustments. Compare `raw` and `split,dividend` separately. The `all` option also includes spin-offs. Pin symbol mapping, dates and feed. Follow every page token, since the row limit spans all symbols. |
| Does a match prove the source? | No. Establish the eligible trade, session, close and volume definitions for normal and shortened days. Check for shared suppliers. A third price feed cannot independently establish the amount and date of an issuer dividend. |

## Why a free paper account does not settle the question

The [historical API FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) describes delayed SIP queries without a paid subscription. The [Paper Only account page](https://docs.alpaca.markets/us/docs/paper-trading) specifically limits that account to IEX data. Treat paper-only access as IEX-only unless Alpaca clarifies the entitlement in writing. Even a successful API response would leave permitted use unresolved. Opening a live brokerage account solely for this check is unnecessary.

For the outstanding volume discrepancies, the [bar aggregation rules](https://docs.alpaca.markets/us/docs/market-data-faq) matter even with full SIP. Trades can affect volume without updating prices. The daily high and low can include trades excluded from minute highs and lows. A matching close or a sum of minute bars cannot establish equivalent daily definitions. Check trade conditions, the New York date boundary and the provider's session filter before classifying a discrepancy.

## Which agreement applies?

- **Brokerage-linked Basic.** The [Alpaca terms](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf) cover API use and personal, noncommercial access. [Account and exchange agreements](https://alpaca.markets/disclosures) also matter, including the Nasdaq subscriber and NYSE display agreements. Personal access alone gives insufficient evidence for indefinite retention of historical SIP responses, non-display analytics, two-device replication, encrypted backups and restoration after closure.
- **Standalone market data.** The [October 19, 2026 master agreement](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf) §2(b) separates brokerage-linked Basic/Pro data unless Alpaca gives notice. Sections 3 and 8–9 govern additional product terms, declarations and use restrictions. Section 20(d) generally requires deletion of covered historical copies within five business days after termination, subject to exceptions for qualifying customer output and legally required retention. This conflicts with indefinite replay of raw inputs. Confirm the [current version](https://alpaca.markets/disclosures/market-data) and which terms cover a paper-only account before relying on either path.

## Reopening criteria

First identify a specific unresolved 2016+ discrepancy that could change a qualification decision. Obtain written confirmation of the account and product, applicable exchange permissions and any fees for personal non-display analysis, raw retention, encrypted replicas, machine processing and post-termination use. If any part conflicts with preservation, keep Alpaca out of the permanent archive. Do not send data to an AI service or third party.

If rights are established, start with a bounded private SIP sample including a half-day, a known split and a dividend. Inspect pagination, timing, unadjusted volume and adjustment ratios against dated issuer evidence. Record all differences and preserve source separation. Do not substitute bars in existing snapshots or the frozen study.
