# US ETF identity registry

Run with private catalog and original study folders, including the eligibility, attribution and exposure-study reports and their SQLite files.

```sh
umask 077
PYTHONPATH=src python -B -m quantlab.security_registry "$CATALOG" "$STUDIES" "$PRIVATE/registry.sqlite"
```

Security IDs are deterministic UUIDs namespaced to validated ISINs. Identifier changes require manual review. Pending IDs are receipt-scoped and must never be joined across vintages. A directory match is insufficient for historical membership. Historical joins remain disabled pending contemporaneous listing and mandate evidence. Document dates are separate from first affected sessions and source retrieval times. An alias does not authorize splicing prices. A merger does not make its successor the same security.

The input folder must contain eligibility-2021-25, attribution and exposure-study as paired JSON and SQLite files. The catalog folder must contain the digest-named catalog and mandates files. The existing directory and both output and input folders must be private. The command checks the input byte hashes, embedded manifests, shared checkpoint and parent IDs before publishing a new SQLite file. Preserve the printed JSON receipt alongside the file. Reusing a destination fails without replacing the existing snapshot.

## Scope of evidence

- listings links every original directory row to a security or pending identity. The directory acquisition timestamp is received. A security may span ticker changes only where an exact two-name duplicate ISIN pair has corroborating alias evidence. A third listing blocks consolidation. Missing or invalid ISINs, unresolved duplicate identifiers and known conflicts remain in exceptions. Pending identities have no cross-vintage continuity guarantee.
- aliases stores the first affected session where documented, plus source and document date. Approximate changes and changes without an effective date are labeled. The published column is the document date, which can precede the release timestamp. SEC supplements with changes at market close map to the next session. No price history is joined or inferred from these records.
- mandates preserves signed target changes separately from changes in absolute exposure. The changes helper returns only documents dated strictly before the requested as-of date and effective by the session, excluding quarantined identities and blocked events. These are partial evidence records, unsuitable as proof of historical mandate continuity. Artifact retrieval times for individual notices remain unknown.
- exposure stores the retrospective classifications, evidence and 492 primary group assignments. Treat family and objective as snapshot annotations. In particular inspect the AAPB, GOOL, TIER and GET conflicts before any use. issuer_reviewed refers to the catalog review. It gives no independent approval of historical prices.
- outcomes keeps the original attrition findings intact. Compare aliases for additional ticker evidence. lifecycle and listing_evidence preserve event notices separately from prices. No exit cash, exchange ratio or approval is inferred from the last observation.
