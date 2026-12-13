# Daily US factor exposures

Use this diagnostic to ask how much of a portfolio's historical daily excess return the US equity factors explain. Keep it separate from the archived trend study and the ten-fund qualification gate. An in-sample fit cannot establish predictive power.

## Source and replay

Choose the daily US [three-factor ZIP](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip) or [five-factor ZIP](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_daily_CSV.zip) from the [Kenneth R. French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html). Use a private, authorized copy. Preserve the attribution to Eugene F. Fama and Kenneth R. French. The library rebuilds history monthly and switched US production to CRSP CIZ with the January 2025 release. Keep each vintage separately. A local import timestamp establishes when the lab observed a file, with no evidence that the revised values were available on each historical date.

With `QL_HOME` pointing outside the checkout, replace the paths and snapshot ID below with your own. The first command returns the snapshot ID.

```sh
python -m quantlab reference factors FILE
python -m quantlab reference verify SNAPSHOT
python -m quantlab reference exposures SNAPSHOT RETURNS.csv
```

The importer accepts the original single-member ZIP or daily CSV up to 4 MiB. It checks the expected columns, dates, numeric percentages, source missing codes and ordering. It converts every percentage including RF to a decimal return. Monthly files, weekly exports and international factors are outside scope. Confirm provenance manually because a stripped CSV header alone cannot prove frequency or region.

## Reading the regression

Supply a UTF-8 CSV with the exact header `date,total_return`. Use ISO dates and **decimal** daily simple total returns including distributions, so 1% is `0.01`. Label a close-to-close return with its ending session. The importer cannot detect every percentage scaling mistake. This diagnostic accepts daily total returns between −100% and +100%.

- Use one contiguous window of XNYS sessions. Both inputs must include exactly those dates between the first and last portfolio observations. Extra factor history outside the window is allowed. No filling or dropping gaps. Very early historical calendars may disagree with XNYS.
- The dependent variable is portfolio total return minus the file's daily RF. The market column already represents excess return. The [three-factor model](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/f-f_factors.html) adds size and value. The [five-factor model](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/f-f_5_factors_2x3.html) uses its own size series and adds profitability and investment. Never splice the two SMB series.
- Ordinary least squares reports daily decimal alpha, dimensionless betas, sample dates and count, residual degrees of freedom, daily residual standard error and in-sample R². Constant excess returns have undefined R², shown as `null`. Residual standard error uses the sum of squared errors divided by residual degrees of freedom, then takes the square root.
- The design must have full rank, a condition number at most 10¹⁰ and positive residual degrees of freedom. These numerical checks alone say little about statistical precision. No significance tests, annualization or strategy selection are performed. Use the snapshot ID and returns file hash to identify the inputs.

The offline tests use synthetic orthogonal factors and hand-computed residual variance for both models.
