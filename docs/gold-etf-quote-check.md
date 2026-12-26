# Two leveraged ETF holding prices

Run `python -m quantlab.gold_etf_quote_check RESEARCH QUOTES --package PACKAGE`
with the ten reviewed Studio files, private TNA.csv and RXL.csv, and the frozen
Gold execution files. The offline check pins the uncompressed files from the
[Jackson Crow archive](https://www.kaggle.com/datasets/jacksoncrow/stock-market-dataset)
ending April 1, 2020. It uses Close and restores the historical share basis.
Adjusted Close would also account for distributions. Cash enters exactly once.

* [TNA splits](https://chartexchange.com/symbol/nyse-tna/historical/splits/).
  Multiply December 11–12, 2013 closes by two for the May 2017 split.
  Both match the tape to native cent precision. Use the
  [OCC distribution](https://www.miaxglobal.com/sites/default/files/alert-files/TNA%20Distribution-33713.pdf).
* [RXL splits](https://chartexchange.com/symbol/nyse-rxl/historical/splits/).
  Multiply September 20–21, 2011 closes by four for June 2013 and May 2015.
  Both differ at the archive's sub-cent precision. With the same cash, the
  independent event return is 0.20893 bp higher. Use the continuous archive prices for held positions only.

The comparison uses two sources whose upstream feeds may overlap. Volumes
are on unresolved bases. No volume, execution or historical membership approval
follows from the closing-price check. The 93 TNA-only windows match to numerical
precision. The largest absolute terminal change per $10,000 is $0.01804 or less
across 33 RXL-only windows and $0.01183 or less across 21 requiring both prices.
These are overlapping sensitivities. The 54 sensitivity reruns add no coverage.


## RXL precision check

Compare sessions 434 through 475 inclusive for ID 20878 on the frozen US
calendar to the matching daily source closes times four. All 42 archive
prices lie on a $0.0016 grid, consistent with four decimal places on the
[split basis](https://chartexchange.com/symbol/nyse-rxl/historical/splits/)
times 16. All 42 independently reconstructed cent closes are within half
a grid step. Half-step ties go in both directions. Do not assume a specific
vendor rounding rule. The interval admits only one cent value per observation.
Both event dates satisfy that condition. This reconciles the price precision
for this pair without claiming knowledge of the provider's internal process.
No subsequent market observations enter signals or returns.
