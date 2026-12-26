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

## Remaining gaps after five reviewed dates

Studio subtracts the reviewed holding cells and groups each blocked comparison
by the exact remaining set. A pair needs both observations. The first 586
completions leave 104 single-gap, 138 two-gap and 2,452 larger cases. The
95 EZJ cases for August 7 and 10, 2015 need a missing session and the next
return. Do not interpolate or forward-fill.

Run `python -m quantlab.gold_etf_next PACKAGE BREADTH QUOTES` on the frozen
release, private breadth-v14 Parquet and the two Jackson Crow files for CURE
and ASHR. This offline report grants no approvals.

* CURE has 48 single gaps. [OCC 33711](https://infomemo.theocc.com/infomemos?number=33711)
  supports $0.856860. The [2015 four-for-one split](https://www.prnewswire.com/news-releases/direxion-investments-announces-reverse-and-forward-share-splits-of-19-leveraged-etfs-300068857.html)
  puts both comparisons on the event basis. The prior archived $64.7999
  differs by $0.0001 from the independent $64.80. The RXL grid rule does
  not apply here.
* ASHR has 32 single gaps. Its [total cash history](https://www.dividendchannel.com/symbol/ashr/)
  gives $8.429. [OCC 38013](https://www.miaxglobal.com/sites/default/files/alert-files/ASHR_Distribution___38013.pdf)
  lists gains totaling $8.10081. The $0.32819 difference is unclassified.
  Do not add the gains to the total.
* Another 24 require both. These 104 potential completions differ from the
  104 single-gap cases across all listings. The two populations share 80 cases.
