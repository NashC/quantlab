"""Interleave ranked asset classes before applying constrained ETF selection."""
from itertools import zip_longest

import numpy as np

from quantlab import etf_replace
from quantlab.historian import require


def diversify(history, labels, top_n, controls):
    """Take one candidate per group per round, with Unknown last in each round.

    The first appearance of each known asset fixes group priority. Skipped
    candidates do not reorder the list. The selector owns equal slot sizing,
    replacement, exposure limits and any residual cash.
    """
    require(isinstance(history, np.ndarray) and history.ndim == 2
            and history.shape == (252, len(labels)), "ETF history and labels differ")
    groups = {}
    for i, label in enumerate(labels):
        require(type(label) is dict and type(label.get("asset")) is str
                and label["asset"].strip(), "Invalid ETF group")
        groups.setdefault(label["asset"], []).append(i)
    if "Unknown" in groups:
        groups["Unknown"] = groups.pop("Unknown")
    order = [i for row in zip_longest(*groups.values()) for i in row if i is not None]
    weights = np.zeros(len(labels))
    weights[order] = etf_replace.select(history[:, order], [labels[i] for i in order],
                                        top_n, controls)
    return weights
