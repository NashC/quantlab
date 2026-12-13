# P4.9e · Alpaca Basic decision

**12 December 2026 · Defer.** Keep the existing feeds. Alpaca could help investigate recent price and volume differences. Its history starts too late for the full ten-fund comparison starting May 30, 2007. The lab also needs replayable private archives across account closure. No account, subscription, live entitlement test or data download was needed for this evaluation.

## Technical fit

| Question | Finding |
|---|---|
| How much data? | The [individual Basic plan](https://docs.alpaca.markets/us/docs/about-market-data-api) lists US equities and ETFs, $0, historical coverage since 2016 and 200 historical calls per minute. Even a paid upgrade in that table has the same start year. Check each fund's actual first observation independently. |
| Which feed? | [Alpaca's FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) distinguishes real-time IEX from consolidated SIP. IEX alone is unsuitable for consolidated volume checks. Only consider historical SIP with an explicit end earlier than the latest 15 minutes. Confirm the account allows that request and fail closed if it does not. |
| Which bars? | The [daily bars API](https://docs.alpaca.markets/us/reference/stockbars) supports raw, split, dividend and spin-off adjustments. Compare `raw` and `split,dividend` separately. The `all` option also includes spin-offs. Pin symbol mapping, dates and feed. Follow every page token, since the row limit spans all symbols. |
| Does a match prove the source? | No. Establish the eligible trade, session, close and volume definitions for normal and shortened days. Check for shared suppliers. A third price feed cannot independently establish the amount and date of an issuer dividend. |

## Which agreement applies?

- **Brokerage-linked Basic.** The [Alpaca terms](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf) cover API use and personal, noncommercial access. [Account and exchange agreements](https://alpaca.markets/disclosures) also matter, including the Nasdaq subscriber and NYSE display agreements. Personal access alone gives insufficient evidence for indefinite retention of historical SIP responses, non-display analytics, two-device replication, encrypted backups and restoration after closure.
- **Standalone market data.** The [October 19, 2026 master agreement](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf) §2(b) separates brokerage-linked Basic/Pro data unless Alpaca gives notice. Sections 3 and 8–9 govern additional product terms, declarations and use restrictions. Section 20(d) generally requires deletion of covered historical copies within five business days after termination, subject to exceptions for qualifying customer output and legally required retention. This conflicts with indefinite replay of raw inputs. Confirm the [current version](https://alpaca.markets/disclosures/market-data) and which terms cover a paper-only account before relying on either path.

## Reopening criteria

First identify a specific unresolved 2016+ discrepancy that could change a qualification decision. Obtain written confirmation of the account and product, applicable exchange permissions and any fees for personal non-display analysis, raw retention, encrypted replicas, machine processing and post-termination use. If any part conflicts with preservation, keep Alpaca out of the permanent archive. Do not send data to an AI service or third party.

If rights are established, start with a bounded private SIP sample including a half-day, a known split and a dividend. Inspect pagination, timing, unadjusted volume and adjustment ratios against dated issuer evidence. Record all differences and preserve source separation. Do not substitute bars in existing snapshots or the frozen study.
