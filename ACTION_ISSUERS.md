# Toronto cash distributions · Wave 21

**Data quality only.** No new admissions, price changes or strategy inputs.

[Vanguard Canada's final December cash announcement](https://www.vanguard.ca/content/dam/intl/americas/canada/en/documents/TSXVIC_Press_Release_December2025_Distributions_EN.pdf) supersedes its [December 19 estimate](https://www.vanguard.ca/content/dam/intl/americas/canada/fr/documents/PressRelease_December192025Distributions-French.pdf). I compared its TSX symbols and ISINs with the frozen active Toronto directory, then compared CAD per unit with the original dividend response's unadjustedValue. All 25 overlapping action-only listings matched on identity, record date (2025-12-30) and payment date (2026-01-07).

| 2025 daily return screen | December cash comparison | Listings |
| --- | --- | --- |
| Within one basis point throughout | 22 exact | VAB, VBAL, VCB, VCE, VCN, VDU, VEE, VEF, VEQT, VFV, VGG, VGH, VGRO, VLB, VMO, VSB, VSC, VSP, VUN, VUS, VVL, VXC |
| Within one basis point throughout | 1 discrepancy | VDY |
| At least one discrepancy | 2 exact for this payment | VI, VIU |

**VDY (CA92203Q1046)** has CAD 0.16700 in the archive and 0.16670 in both issuer announcements. The difference of 0.00030 divided by the previous close of 62.17 changes the daily return by about 0.0483 basis points. Rounding to three decimals could explain the mismatch. Preserve the raw amount and flag the difference for review even when return arithmetic passes.

**VEQT, VMO and VVL** each have one archived 2025 cash event and annual issuer frequency. Their per-unit amounts of CAD 0.76018, 0.66661 and 1.16491 agree. The issuer's release establishes the record and payment dates only. Verify ex-dates, splits, noncash events and full-year completeness separately. Do not infer historical membership from the active directory or treat final amounts as available on the earlier estimate date.

The exact comparison covers one cash distribution per listing. It does not
resolve the other events for those funds. A one-basis-point consistency test
cannot certify an individual cash amount. Keep the VDY discrepancy open.

## Reproduction scope

Use the frozen panel pinned by quantlab.coverage_gaps.PANEL and the adjacent Wave 21 archive. Restrict quantlab.coverage_actions output to the Toronto listings above, then join each original dividend response by its cache reference and date 2025-12-30. Compare decimal amounts exactly. The hash-verified active TO directory is row 9, SHA-256 `18384d8f18b865e98c81ec31cf75db4f647d581328e0bcf4b87dc1866fdd174b`. The VDY dividend response is row 110851, SHA-256 `75160cdbaf168e0a0eca72f18750a65291145f476022d624b76894e507d5dcc3`.
