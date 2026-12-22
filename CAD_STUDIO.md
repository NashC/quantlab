# Toronto CAD accounting rehearsal

`quantlab.studio_cad.preflight(history)` takes the serialized Toronto history from the [XIU pilot](INTERNATIONAL_PILOT.md). It checks the source and issuer cash against the complete 2025 XTSE calendar with the preceding close. Even a passing source remains blocked for scoring. Independent listing continuity, exchange exceptions and no-split evidence remain open.

`quantlab.studio_cad.rehearse({"2024-12-31": 10000, "2025-06-30": 5000}, fee_bp=5)` uses generated prices only. The CAD 10,000 account starts in cash. Each decision specifies a target in basis points of liquid capital and fills at the following Toronto close. Canada Day moves the June 30 decision to July 2. Both purchases and sales pay the stated fee on traded value. Fractional shares target the allocation after fees. The ledger reconciles every close using exact fractions and displays 40 significant digits.

The generated raw price falls by the cash distribution on each ex-date. Opening shares earn a receivable before that close's trade. Until verified settlement dates are available, claims stay in portfolio value and outside spendable cash. The flat economic path should lose precisely the trading fees. The adjusted price serves only as an input check. No currency conversion, interest, tax, settlement model or live portfolio is included.

Run `.venv/bin/python -IB -m unittest discover -s tests -p test_studio_cad.py` from the repository root.
