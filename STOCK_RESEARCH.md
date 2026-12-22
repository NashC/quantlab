# US stock research · P82

## Reproduce the inventory

Run `.venv/bin/python -IB -m quantlab.stock_coverage` from a clean research checkout. The audit checks the local Historian and matching quality receipt lineage before reading prices. On macOS it works from a private clone so the scheduled writer can continue. The report is aggregate only and cannot authorize a backtest.

At the December 13 directory vintage with 304,038 responses, the US Common Stock directory had 17,524 active and 33,458 delisted listings. All active and 33,356 delisted listings had all three response types. An empty response still counts as a response. The other 102 delisted listings lacked all three. Missing or shared ISINs affected 6,642 active and 26,387 delisted listings.

| Period | Active observed | Delisted observed | Active preliminary | Delisted preliminary |
|---|---:|---:|---:|---:|
| 2025 | 15,288 | 4,635 | 3,770 | 213 |
| 2021–2025 | 16,264 | 16,396 | 2,751 | 126 |
| 2016–2025 | 16,290 | 24,655 | 2,012 | 81 |
| 2011–2025 | 16,294 | 26,585 | 1,545 | 57 |

Observed listings have a unique address and at least one expected US session in the requested period with positive raw close, adjusted close and volume. Preliminary counts additionally require exact sessions including the ETF engine’s warm-up, one receipt per endpoint, a unique nonempty ISIN, USD and supported venue. Neither count proves tradability. Delisted is a directory label at the snapshot date. A listing may have exited after the period. A partial history can reflect a genuine listing or exit. Never use the preliminary list as the historical universe.

## Reproduce the synthetic portfolio

Run `.venv/bin/python -IB -m unittest discover -s tests -p 'test_stock*.py'`. The end-to-end fixture in [test_stock_portfolio.py](tests/test_stock_portfolio.py) demonstrates these contracts.

1. Supply a scoped, complete primary listing history to `stock_master`. Give each security and listing a stable ID and a source. Store an inclusive start, exclusive end and the first close at which a record was known. A ticker change can keep the same security. Ticker reuse cannot transfer shares.
2. Give `stock_universe.select` explicit membership events and raw USD bars with their availability dates. At each decision close it resolves ticker history and screens trailing mean daily dollar volume over 1–252 sessions. Missing membership blocks a decision. Missing liquidity observations exclude that member.
3. Supply every session’s actions, including explicit empty lists. `stock_actions` applies documented terms to opening shares before the close. Dividends use pre-split shares. Same-session settlement is required. A missing terminal payment cannot be treated as zero. Deferred payments, unresolved chains and unsupported terms block this version.
4. `stock_portfolio.simulate_fixture` fills equal weights at the next close. It cancels retired targets and divides the allocation among remaining targets. An empty target returns to cash. The fee is charged on gross traded dollars. The ledger retains decisions, signed dollar orders, shares, actions, cash, fees, turnover and net wealth. It assumes fractional shares, no taxes, no market impact and no interest.

## Historical release remains blocked

The current directory does not provide authenticated membership histories or terminal proceeds. The synthetic interface trusts the caller to supply a complete scoped event record. It cannot detect an event omitted from an asserted empty day. The next pilot needs independently sourced dated changes, cash receivables through settlement, and reconciliation of raw bars and corporate actions. Include a ticker reuse, acquisition and documented loss in the pilot. Require independent account reconciliation and encrypted replay before publishing results.
