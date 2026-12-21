# ETF rotation and comparison

Run `quantlab explore studio --open-browser` from a clean checkout. To restrict the input to an existing verified bundle, add `--bundle "$PIN"`. For a D5 handoff include its independent manifest digest with `--handoff-sha256`.

* **Single ETF.** Follow a strategy link from archive search, holdings or coverage. Confirm the selected symbol and run the exact check. Transferring a ticker does not transfer qualification.
* **Multi-ETF.** Choose **Compare ETF rotation**. Enter two to eleven eligible US ETFs, excluding BIL. List all equity funds separately. Review this classification because it controls the cap. Choose the number of holdings, frequency, lookback, equity cap and cost. Run **Check dataset**, then **Run comparison**. Save the result ID and separate report checksum.
* **Replay.** Paste the original result ID in the rotation page and select **Replay result**. For encrypted recovery use the browser audit in [P59 and P60](P59_P60.md) after the default research library has been backed up.

## Assumptions

The common input window runs from December 31, 2015 through December 31, 2025. All three accounts enter January 3, 2017 with $10,000. Rank by trailing total return at the previous period close, resolving ties alphabetically. The top group is equally weighted even if all returns are negative. Reduce excess equity proportionally and park the difference in BIL. Weights can drift after a fill. Charge the same basis points per dollar traded on entry and later trades. There is no terminal sale.

The reset control applies the same cap to the full equal-weight universe at every scheduled close. The hold control applies it only at entry. Wealth includes fees. Drawdown is a positive loss from peak wealth including initial capital. Longest and open durations count consecutive trading sessions below a prior high. Mean non-bill exposure excludes the last mark.

## Verification example

A private SPY, QQQ and BIL pin blocked the wider default selection. A separate top-one test between SPY and QQQ used a 252-session lookback, quarterly rotation, a 70% equity cap and 5 bp per traded dollar. It passed 36 scheduled fills and exact replay. The example checks implementation on previously seen history. It provides no prospective approval.

| Account | CAGR | Maximum drawdown |
|---|---:|---:|
| Rotation | 14.15% | 20.45% |
| Equal reset | 13.50% | 21.85% |
| Equal hold | 14.97% | 26.55% |

The broader top-three study still needs a qualified common universe, a predeclared question and a matched comparison. The current interface uses the fixed historical window and manual multi-ETF entry.

On revision `54b73b2` the encrypted recovery audit requalified the input, reproduced all three accounts and matched the stored report exactly. Full integration of the new workstreams is pending.
