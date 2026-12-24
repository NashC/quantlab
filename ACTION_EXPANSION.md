# Independent cash checks for Canada and Korea

The Wave 21 check adds **14 distribution comparisons for ten listings**. Nine amounts agree exactly. Five Canadian amounts differ at published precision. This 2025 review is for data quality only. It leaves the discovery cutoff, raw observations and backtest eligibility unchanged.

## Canada

[Vanguard Canada’s June 24 final release](https://www.vanguard.ca/content/dam/intl/americas/canada/en/documents/CBOE-TSX-VIC_PressRelease_June242025DistributionsEnglish.pdf) identifies these six Toronto funds by ticker and ISIN. All six archived entries match the July 2 record date and July 9 payment date. Amounts are CAD per unit.

| Fund | Issuer | Archive | Archive minus issuer | Dividend row |
|---|---:|---:|---:|---:|
| VAB | 0.065951 | 0.06595 | −0.000001 | 110824 |
| VSB | 0.061920 | 0.06192 | 0 | 110905 |
| VSC | 0.075816 | 0.07582 | +0.000004 | 110908 |
| VCB | 0.081701 | 0.08170 | −0.000001 | 110833 |
| VLB | 0.068604 | 0.06860 | −0.000004 | 110890 |
| VDY | 0.147375 | 0.147 | −0.000375 | 110851 |

The first five values agree at five decimal places. VDY agrees at three decimals, as it did in the [December review](ACTION_ISSUERS.md). This is consistent with reduced precision. The cause remains unverified. Preserve the originals and track the exact differences separately from provider return tolerances.

## Korea

Samsung’s linked factsheets list cash in KRW per unit by distribution record date. The archive matches all eight amounts by exchange code, currency and event month. The archive dates are April 29, July 30 and October 30, one calendar day before the corresponding issuer dates in each observed case. Both record and payment fields are empty in the archive. Verify ex-dates independently before changing any timing.

| Samsung factsheet by code | April 30 | July 31 | October 31 | Dividend row |
|---|---:|---:|---:|---:|
| [091160](https://m.samsungfund.com/sheet/20251013/2ETF07_20250930.pdf) | 416 | — | — | 350108 |
| [102960](https://m.samsungfund.com/sheet/20251107/2ETF16_20251031.pdf) | 59 | — | — | 350144 |
| [379800](https://m.samsungfund.com/sheet/20260406/2ETFE4_20260331.pdf) | 56 | 104 | 110 | 351506 |
| [379810](https://m.samsungfund.com/sheet/20251204/2ETFE3_20251130.pdf) | 33 | 59 | 63 | 351509 |

A dash means no comparison. The Korean factsheets establish code and amount. Historical identity, absence of other events, split histories and the timing of public availability remain open.

## Independent archive recheck

The ten frozen dividend response hashes were rechecked against the original
bytes. All 14 transcribed archive values agreed. The five Canadian differences
remain open at issuer precision. A matching month and amount in Korea cannot
verify the ex-date or the day on which cash was available.

## Reproduction

Use the private Wave 21 snapshot only. Filter the frozen panel cache to listings held solely for action terms. Resolve each dividend reference against the adjacent immutable archive by row, job and digest. Verify SHA-256 on the decompressed response before comparing currency and unadjustedValue. The active directory rows are 9 for Toronto and 35 for Korea. These checks use the event dates above and do not establish historical membership.
