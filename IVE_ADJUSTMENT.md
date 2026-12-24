# IVE.AU dividend adjustment review

On 29 December 2025 the Australian [iShares MSCI EAFE ETF](https://www.blackrock.com/au/products/273432/) went ex-distribution. BlackRock’s [final ASX notice, page 1](https://investorpa.com/announcement-pdf/20251229/240289.pdf#page=1) confirms 218.647889 Australian cents per unit, payable 9 January 2026. The [23 December estimate](https://investorpa.com/announcement-pdf/20251223/239392.pdf#page=1) had the same amount. The archived cash amount agrees with AUD 2.18647889 rounded to five decimal places.

## Arithmetic

The frozen Wave 21 AU IVE price, dividend and split receipts occupy rows 340867–340869. The previous session was 24 December. Let P and Q denote the raw closes on those two sessions, A and B their adjusted closes, and D the archived cash per unit. The signed gap is 10,000 times the candidate gross return factor minus B/A, with the subtraction inside the multiplication.

| Candidate | Gross return factor | Gap in basis points |
|---|---|---:|
| Cash received | (Q + D) / P | −2.366366 |
| Dividend factor based on prior close | Q / (P − D) | −2.625358 |
| Dividend factor based on ex-date close | (Q / P) × Q / (Q − D) | −0.000561 |

Using the ex-date close as the factor base accounts for this numerical residual. The provider’s method remains unconfirmed. This convention was identified after investigating IVE. Its agreement here cannot establish a general rule or justify rewriting a price.

## Scope

Running `python -m quantlab.coverage_conflicts PATH_TO_INTLFRESH` checked all 326 flagged intervals on 222 listings. At one basis point, 228 matched the prior-close factor alone, 97 matched both factors and only IVE matched the ex-date factor alone. Both alternatives preserve the original gross-return discrepancy and are undefined for nonpositive adjusted denominators. No listing gained eligibility. This is a data-quality check outside the strategy discovery period.
