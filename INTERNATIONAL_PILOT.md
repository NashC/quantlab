# Toronto ETF qualification pilot

Run `.venv/bin/python -IB -m quantlab.studio_international` in the isolated research checkout. This reads the verified local projection and matching quality snapshot. It performs no downloads or portfolio scoring. The JSON identifies the exact source dataset and checkpoint. Compare hashes before interpreting a later run as a reproduction.

## 2025 result

At checkpoint 209,338, Toronto XIU (CA46428D1087, CAD) passed the pilot's local source checks. The receipt-linked extraction used all rows without cleanup. The full price history carried a zero-volume warning, but no unusable sessions occurred in the requested window. All 251 expected 2025 XTSE closes and the 2024-12-31 anchor were present once each. The four cash amounts and ex-dates matched [BlackRock’s 2025 distribution table, page 16](https://www.blackrock.com/ca/investors/en/literature/tax-information/distribution-characteristics-2025-q4-en-ca.pdf#page=16). They total CAD 1.125 per share. The December row reports zero cash. The absence of splits has only one source.

Both adjustment models met the existing 1 bp daily tolerance. Only backward cash discounting also met the 1 bp path tolerance, with a worst cumulative discrepancy of 0.01560 bp. Reinvestment at the ex-date close reached 1.61603 bp. These checks explain how the adjusted series was constructed. Crediting dividends again on top of that series would double count them.

## Remaining gates

- CAD execution remains blocked. The existing studio requires USD quotes and XNYS sessions. Validate XTSE scheduling, corporate-action handling and CAD accounting before enabling a separate foreign ledger. A 2025 source check does not establish warm-up history.
- Independent evidence is still required for formal conclusions about listing continuity, exchange exceptions and the absence of splits. A split within the pilot window requires explicit share-basis review.
- USD evaluation also needs verified conversion rates available at each decision, close and cash event, rules for mismatched holidays, and conversion costs.

No USD conversion, performance result or research approval follows from this report.
