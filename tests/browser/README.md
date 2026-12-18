# Offline dashboard checks

Use a clean checkout, the [locked Python environments](../../ROADMAP.md#verify-the-combined-build-offline),
Node.js and an installed Google Chrome. Keep Playwright outside the checkout and the
research environment. On a new machine install the test dependency once with npm,
or point `NODE_PATH` at an existing installation.

```sh
tools="$HOME/.cache/quantlab-browser"
npm install --prefix "$tools" --no-audit --no-fund --ignore-scripts playwright@1.62.1
export NODE_PATH="$tools/node_modules"
```

Run all checks from the repository root with the dependencies cached.

```sh
python3.13 -I -B verify.py --browser
```

For just the browser suite during development, use a synced research environment.

```sh
QUANTLAB_TEST_PYTHON="$(uv run --locked --offline python -c 'import sys; print(sys.executable)')" \
  node tests/browser/run.cjs
```

The suite creates temporary files from invented inputs, opens local pages in
offline Chrome contexts and deletes the temporary pages and downloads on exit.
No running server, Pi connection, API token or private archive is needed.

The [research workspace](../../P15_WORKSPACE.md) checks question selection, evidence navigation, draft export through the Python validator, review holds and both result pages at 1360, 390 and 320 pixels in light and dark modes. Run just this group with the same environment and `node tests/browser/research_workspace.cjs`.

The [ETF explorer](../../P13_EXPLORER.md) test uses the market interpreter supplied by `verify.py`. It checks desktop and 320-pixel touch layouts, discontinuous prices, record navigation, empty windows and literal display of untrusted text.

- Desktop at 1360 × 900 and touch emulation at 390 × 844 exercise both dashboard
  themes. The standalone health page has a single theme. Emulation does not test
  hardware, mobile Safari or a screen reader.
- In the stress dashboard, check gradual and front-loaded 80/20 shocks by hand,
  inspect open losses and trade costs, check a delayed fill across a holiday and
  verify stability controls. Exercise the walk-forward chart down to 320 pixels.
  In desktop dark mode, compare displayed wealth, drawdowns and charges for all
  456 paths and compare every walk-forward return against its holding period.
- In the research lab, change constraints, carry weights into both risk models,
  inspect missing and revised macro observations and switch statistical intervals.
  Test keyboard tab navigation, touch controls and all four views down to 320 pixels.
  In desktop dark mode, resolve the expected portfolio by weight and cross-check
  the displayed risk statistics and matched path counts for all 756 combinations.
- Edit allocations and schedules in the synthetic portfolio builder. Confirm
  invalid entries hide prior results and block downloads. Inspect both paths
  by touch or mouse and keyboard. Check all four correlation samples, then
  rebuild every exported balance, drawdown, fee and turnover from the initial
  shares in two portfolios whose holdings stay fixed. Check each of 35 monthly
  resets with a separate two-asset formula. Follow peak, trough, recovery and
  trade links and verify the selected closes. The companion
  [Node tests](../dashboard-portfolio.test.cjs) compare all four schedules
  against the Decimal simulator and reconstruct risk directly from prices.
- Check keyboard focus, date limits, trade details and recovery links. Drag the
  selected period with the mouse or an emulated touch gesture, then check that
  Overview and Timeline still agree on the exact closes. Compare
  visible numbers and downloaded CSV rows with [hand calculations](../fixtures/dashboard-hand.cjs)
  and independently recompute rolling returns from the daily download.
- Open the CAGR and drawdown dialogs under zoom with both benchmarks. Verify
  the retained decimal inputs and the previous range and pin. Compare waterfall
  totals to downloaded ending balances. Rebuild every populated heatmap cell
  from the daily CSV for both benchmarks and all three horizons. Exercise
  keyboard navigation, exact window selection and restoration. Follow a metric
  date beyond the zoomed range and check the old pin on return. Verify a
  simulated calendar break removes the affected windows from the heatmap
  and CSV. Check that changing horizons preserves horizontal position.
- Check ten ETF rows in both health views, including keyboard scrolling when
  columns extend beyond the screen. Repeat with a missing manifest and with a
  backup taken before the latest deadline. Check a simulated frozen result
  awaiting replay. This uses a disposable receipt
  and invented prices without calling the release command.

- Expand a historical qualification report by touch or keyboard. Check the ten ETF rows,
  absent and unverified states, a dated cash discrepancy, the shared gap and snapshot identity.
  Open one staged ETF independently. Check that its invalid date reduces usable coverage
  and that a cash mismatch remains visible. Repeat the layout audit at 320 pixels with the evidence open.
- Open a linked research registry, expand evidence by keyboard or tap, follow a stopped frozen run and check the archived notice and decision. Return to the index from Run details. All events in these pages are synthetic.

A failure reports the viewport, theme, page and failing assertion. Check console
or network errors in the output. The suite also rejects unnamed controls,
unreachable controls and clipped content in the tested views.

The [exploratory workspace test](explore_workspace.cjs) creates fresh v2 exports from synthetic data. It checks metric switching, keyboard navigation, the full-period table, warnings and the blocked page without scores at 1360, 390 and 320 pixels in both color schemes. It runs under `verify.py --browser`.

The [interactive backtester test](explore_studio.cjs) starts a disposable loopback server against synthetic ETF histories. Chrome can reach that one local address. It applies overlapping price dates, checks suggested and custom titles, edits allocations and schedules, checks invalid totals, switches charts, exercises a blocked history and reopens an earlier comparison after a reload. Changing the saved selection hides the previous chart and download. It runs with the same viewport and theme matrix under `verify.py --browser`.

The [paper rehearsal test](observation.cjs) checks synthetic order counts, the missing fill and the final verified ledger row at desktop and two phone widths in both color schemes. It verifies that the simulated fill status is visible without horizontal scrolling.

The [forecast comparison test](forecast.cjs) opens the 108 synthetic forecasts, nine forecast and nine portfolio year omissions, six portfolio paths and the incomplete last window at 1360, 390 and 320 pixels in both color schemes. It runs under `verify.py --browser`.

The [P23 diagnostic report test](diagnostics.cjs) checks the year charts, month omissions, paired resampling, matched drawdowns, dollar attribution and all monthly rows offline in both color schemes at 1360, 390 and 320 pixels.

The [P24 transfer test](transfer.cjs) checks the three comparison cards, failure reasons, passive wealth and drawdown gaps, separate SPY replication, 24 account rows, calendar sensitivity, resampling and receipt hashes across all six offline display configurations.

The [fixed allocation test](allocations.cjs) verifies both costs for all four ETFs, the rolling comparison matrix, all 96 accounts and their individual recovery dates, and nested 73-window tables on desktop and mobile in both color schemes.

The [P26 annual allocation test](annual.cjs) exercises the 24 January decisions, 32 accounts, all calendar years and receipt identities at three widths in light and dark modes. It runs offline with synthetic histories.

The [P27 portfolio dashboard test](multi.cjs) exercises both trading costs, allocation and control selection, the rolling chart, monthly risk contributions, source warnings and all ledger identities at three widths in light and dark modes.

The [P28 equity comparison test](equity.cjs) checks the wealth and drawdown chart, its portfolio selector, the cost switch, matched monthly benchmark, allocation details and 24 account hashes on desktop and mobile.
