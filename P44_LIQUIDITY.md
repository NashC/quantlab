# P44 · What execution evidence supports the bond comparison?

The frozen archive supports an order-size check and modeled growth crossovers. It has no historical quotes or broker executions. The original P44 run used no private sample. Daily volume cannot establish the price available for a particular trade.

| Workstream | Method |
|---|---|
| P44.1 | Match each raw close to the scoring panel. Use the median of raw closing price times share volume over the preceding 20 sessions. Require a complete positive window. |
| P44.2 | Accept optional private quotes and linked fills. Summarize quoted spreads separately from signed one-way fill costs. |
| P44.3 | Independently solve trading costs between resets. Reproduce the 25 P43 growth factors before locating sign changes between 0, 1, 5, 15 and 30 bp. |
| P44.4 | Rebuild the five 5 bp accounts from the P43 receipt. Check ledger identities and reconcile order counts to all ten ETFs. |
| P44.5 | Show observed evidence, modeled cost crossovers and volume coverage in a replayable offline report. |

## Growth crossovers

The following comparisons use the same assumed cost per dollar bought or sold for both rules. The 20% threshold and monthly mix both use the same four underlying strategies. Each quarterly control holds the remainder in BIL.

| Comparator | Common cost where the growth ranking changed | Threshold rule as cost increases |
|---|---:|---|
| Monthly mix | 0.38–0.39 bp | Moves ahead |
| Quarterly 80% equally weighted bonds | 13.68–13.69 bp | Falls behind |
| Quarterly 70% equally weighted bonds | 21.10–21.11 bp | Falls behind |
| Quarterly 80% AGG | None detected | Ahead at all five tested rates |

The intervals reflect numerical resolution within a historical model. They do not measure actual spreads. The search examines intervals with opposite signs at the endpoints and can miss multiple crossings within one interval. The results reuse previously studied history and do not provide prospective validation.

## Liquidity coverage

All 3,580 modeled orders across five portfolios had complete trailing volume data in 2011–2025. The largest order relative to trailing volume was 2.925 bp of median daily dollar volume for BIL in the monthly portfolio on December 2, 2013. The threshold portfolio’s largest ratio was 1.705 bp for BIV on August 1, 2011. These ratios describe size relative to daily activity. They cannot establish intraday depth, price impact or available liquidity at the close.

## Private quote and execution evidence

The optional CSV uses this exact UTF-8 header.

```csv
symbol,quote_utc,bid,ask,fill_utc,side,shares,fill_price,commission_usd
```

Use an owner-only file outside the checkout, up to 4 MiB. Freezing retains the CSV in a private content-addressed record for replay. Include only these fields. Each row represents one unique symbol and quote timestamp. Times must use UTC with Z or +00:00 during regular exchange hours in 2011–2025. Leave all five fill fields blank for a quote alone. Otherwise supply a BUY or SELL fill within 60 seconds after or at the quote, including commission in USD. The importer rejects crossed prices, duplicate quotes and repeated fills.

Median quoted spread is the full ask minus bid divided by midpoint. Realized cost sums signed execution shortfall plus commissions, divided by total midpoint notional. A negative cost represents price improvement after commissions. Sample summaries do not alter the modeled returns. Coverage and relevance to the modeled reset dates require separate review.

## Reproduce

Use the private P43 receipt. Add `--quotes "$CSV"` to freeze for a separate sample-backed study. Pass the returned plan identifier to run and the result identifier to replay.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore liquidity freeze --fees-sha256 "$P43"
uv run --offline --locked python -IB -m quantlab explore liquidity run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore liquidity replay --sha256 "$RESULT"
```

Local replay at `dea9758` reproduced the receipt and dashboard. Encrypted recovery verified 33 files and reproduced the dashboard. Independent checks reconciled 3,580 orders and three crossover brackets. Full integration passed at `ddd28ac`. No prospective approval.
