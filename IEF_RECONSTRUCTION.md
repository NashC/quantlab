# IEF distribution correction scenario

**Propose inserting $0.333602 per share on September 4, 2007 in the staged IEF dividend ledger. Leave both raw prices intact.** The [issuer and adjustment review](P13_ACTIONS.md) corroborates the payment. The [price review](DIVIDEND_CLOSES.md) still lacks a primary venue record. Including the distribution gives a daily return of −18.587830 bp at the EODHD $83.65 close and +23.009508 bp at the Marilux $84 close. A cash correction alone cannot settle that disagreement.

The [offline diagnostic](src/quantlab/ief_reconstruction.py) builds a versioned proposal, checks its preconditions and replays its effects in memory. It writes no original, adjusted series, approved release or study score. The proposed overlay preserves the eight other IEF amount differences. The staged pair remains unqualified and the EODHD capture still requires review.

## How much does this matter?

For the [draft 60% SPY, 20% IEF, 20% BIL allocation](PORTFOLIO_STUDY.md), these are changes in basis points over 4,917 sessions with a 5 bp entry fee. Negative drawdown changes mean a smaller loss. Terminal figures are relative to the comparison's ending value. CAGR and maximum drawdown changes are absolute differences.

| Change | Terminal | CAGR | Maximum drawdown |
|---|---:|---:|---:|
| Apply the proposed insert to staged IEF amounts on Marilux quotes | +3.196882 | +0.176860 | −3.892176 |
| Then replace the eight remaining amount differences with issuer amounts | −0.000020 | −0.000001 | +0.000061 |
| Add September cash on EODHD quotes, holding all other cash at issuer amounts | +3.210274 | +0.177600 | −3.905271 |
| Add September cash on Marilux quotes, same assumptions | +3.196882 | +0.176860 | −3.892175 |
| Move from EODHD to Marilux closes with all issuer cash fixed | −0.018211 | −0.001008 | −0.836085 |

Under common issuer distributions and EODHD split terms, the [mixed portfolio bounds](RESEARCH_GRADES.md) allow independent daily choices between the two feeds for each fund. At either 5 or 15 bp entry cost, the candidate's terminal spread is at most **0.018941 bp** and its maximum drawdown spread is at most **0.944151 bp**. The widest interim mark spread reaches 34.484794 bp. The three other fixed mixes hold no IEF, so their cash sensitivity to this event is zero. These results depend on ex-date reinvestment and buy and hold. They do not validate daily trading, vendor-adjusted paths or any close outside the observed pair.

## Replay privately

Use the same inputs as [the disputed close review](DIVIDEND_CLOSES.md), without the supplemental quote file. Redirect to a fresh private location outside the checkout.

```sh
umask 077
uv run --locked --offline python -B -m quantlab.ief_reconstruction \
  --home "$QL_HOME" --reference "$EODHD_SHA256" --events "$ISSUERS" \
  --inventory "$MARILUX_INVENTORY_SHA256" --paired-inventory "$NEW_PRICE_INVENTORY" \
  > "$OUT/ief-reconstruction.json"
```

A completed diagnostic emits JSON and exits 2. The proposal digest covers the evidence identifiers, proposed amount, in-window overlay hash and adjustment checks. The original staged ledger must lack precisely the expected date. The issuer ledger must confirm the amount, EODHD adjustment evidence must admit the issuer amount and rule out zero, and the sole staged backward-adjustment exception above 1 bp must fit price alone within 1 bp.

Each feed has three separate comparisons. `overlay_minus_staged` adds the single event while preserving other staged IEF amounts. `issuer_minus_overlay` measures the remaining amount discrepancies. `insert_cash` isolates the same missing event against an otherwise issuer-based ledger. Other funds always use issuer cash. Each path compounds exact rational returns and independently checks the units held after reinvestment on every session. Portfolio calculations use 60-digit decimal precision, include pre-entry cash as a possible peak and charge the proportional entry fee. The report gives only changes and bounds. Owner approval and study registration remain separate.
