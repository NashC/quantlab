"""Retrospective ETF Lab labels from immutable catalog fields and explicit name clues.

A positive flag is a screening candidate. An absent flag does not establish
a unit target. Neither a directory name nor issuer review proves a past mandate.
"""
import re
import unicodedata


# Only fill missing asset classes. Avoid mapping ambiguous resource producers
# to commodities and short-duration bonds to directional short positions.
_ASSETS = (
    ("Preferred", r"preferred"),
    ("Fixed income", r"cmbs|ibonds|sukuk|vrdo|inflation.protected securities|local debt|"
                     r"investment grade|high yield|convertible securities|short duration u.s. government"),
    ("Currency", r"proshares ultra(?:short)? euro"),
    ("Equity", r"midcap400|smallcap600|russell(?:2000| 2500| top 200)|s&p 100|dow 30|"
               r"nasdaq composite|jpx.nikkei|chinext|small company index|large company index|"
               r"pharmaceutical & medical|consumer goods|cybersecurity|homebuilders|"
               r"cloud computing|select sector spdr|buyback|shareholder yield|"
               r"dividend|superdividend|ipo|spin.off|ex.state.owned enterprises|"
               r"electric vehicles|s&p (?:retail|software|transportation|telecom|insurance)"),
)


def classify(item):
    """Keep the issuer-review boundary intact, including unspecified targets."""
    status = item.get("classification_review")
    if status in ("ambiguous_identity", "identity_mismatch", "reorganization_review"):
        return dict(asset="Unknown", exposure="Unknown", flagged=False,
                    basis="Identity unresolved", reviewed=False)
    reviewed = status == "issuer_review"
    asset = item.get("asset_class") or "Unknown"
    direction = item.get("direction")
    inverse = direction == "inverse"
    geared = item.get("leverage") in ("amplified", "amplified_signal")
    basis = "Issuer review" if reviewed else "Name signal"
    if reviewed:
        target = item.get("issuer_target")
        if target is not None:
            inverse = target < 0
            geared = abs(target) > 1
            direction = "long" if target > 0 else "inverse"
    else:
        text = unicodedata.normalize("NFKC", item.get("name") or "").casefold()
        text = re.sub("[−–—]", "-", text)
        if asset == "Unknown":
            for label, pattern in _ASSETS:
                if re.search(r"\b(?:" + pattern + r")\b", text):
                    asset = label
                    break
        # Permit metadata from earlier snapshots. Never infer from ticker alone.
        multiple = re.search(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s*x\b", text)
        if multiple:
            value = float(multiple[1])
            inverse |= value < 0
            geared |= abs(value) > 1
        inverse |= bool(re.search(r"\b(?:inverse|bear|double short|ultrapro short|"
                                  r"proshares (?:ultrashort|short(?![- ]term)))\b", text))
        geared |= bool(re.search(r"\b(?:leveraged|double (?:short|long)|"
                                 r"proshares ultra(?:pro|short)?)\b", text))
    if inverse:
        exposure = "Leveraged inverse" if geared else "Inverse"
    elif geared:
        exposure = "Leveraged"
    elif direction == "long":
        exposure = "Long"
    else:
        exposure = "Unknown"
    if not reviewed and exposure == "Unknown" and asset == "Unknown":
        basis = "Unknown"
    return dict(asset=asset, exposure=exposure, flagged=geared or inverse,
                basis=basis, reviewed=reviewed)
