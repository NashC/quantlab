# Toronto CAD accounting rehearsal

`quantlab.studio_cad.preflight(history)` takes the serialized Toronto history from the [XIU pilot](INTERNATIONAL_PILOT.md). It checks the source and issuer cash against the complete 2025 XTSE calendar with the preceding close. Even a passing source remains blocked for scoring. Independent listing continuity, exchange exceptions and no-split evidence remain open.

`quantlab.studio_cad.rehearse({"2024-12-31": 10000, "2025-06-30": 5000}, fee_bp=5)` uses generated prices only. The CAD 10,000 account starts in cash. Each decision specifies a target in basis points of liquid capital and fills at the following Toronto close. Canada Day moves the June 30 decision to July 2. Both purchases and sales pay the stated fee on traded value. Fractional shares target the allocation after fees. The ledger reconciles every close using exact fractions and displays 40 significant digits.

The generated raw price falls by the cash distribution on each ex-date. Opening shares earn a receivable before that close's trade. Until verified settlement dates are available, claims stay in portfolio value and outside spendable cash. The flat economic path should lose precisely the trading fees. The adjusted price serves only as an input check. No currency conversion, interest, tax, settlement model or live portfolio is included.

Run `.venv/bin/python -IB -m unittest discover -s tests -p test_studio_cad.py` from the repository root.

## Synthetic USD translation

`quantlab.studio_fx.rehearse({"2025-06-30": 10000}, fee_bp=5, conversion_bp=10)` funds the CAD 10,000 sleeve on December 31, 2024. At the generated USD 0.70 per CAD rate, funding costs USD 7,007 including a single USD 7 conversion charge. The synthetic rate changes to 0.75 on the first Toronto close after Canada Day. The engine requires a quote observed within the preceding hour and available by that Toronto close, including early closes. Missing sessions block translation.

Each USD mark includes receivables. Currency profit uses opening CAD value times the rate change. Local profit uses the CAD value change times the closing rate, including the interaction between local and currency moves. The opening fee reduces cumulative profit once. There is no terminal sale, conversion of unpaid claims, US trading calendar, vendor FX feed or permission to score a live portfolio.

Run `.venv/bin/python -IB -m unittest discover -s tests -p test_studio_fx.py` to check the rehearsal.

## Toronto and New York close alignment

`quantlab.studio_alignment.rehearse({"2025-07-02": 10000})` freezes the Toronto target at the July 2 joint close. New York closes early on July 3 and stays closed on July 4. The target fills on July 7, the next simultaneous close. Only dates with a common closing instant and a later joint fill can generate signals.

The generated Toronto sleeve and a constant USD 10,000 New York sleeve have 257 valuation dates including the December 31, 2024 anchor and 244 simultaneous closes. Each valuation uses the later closing instant for that date. The output gives both mark ages in seconds. A holiday carries the previous mark, including its original FX rate. An early close leaves a stale mark at the other market’s closing time. Stale marks support display only. Combined values exclude the opening conversion charge, which is included in Toronto funding. No real quotes or cross-border performance are authorized.

Run `.venv/bin/python -IB -m unittest discover -s tests -p test_studio_alignment.py` for the alignment checks.
