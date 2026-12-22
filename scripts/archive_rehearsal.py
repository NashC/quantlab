"""Run from the repository root with PYTHONPATH=src python -B scripts/archive_rehearsal.py."""

import hashlib
import json
from time import perf_counter

import numpy as np

from quantlab import archive_engine, rotation_dates


def rehearse():
    """Time only validated engine runs, excluding calendar and matrix construction."""
    settings = dict(start_year=2021, end_year=2025, lookback=252,
                    fee_bp=10, frequency="monthly")
    days = rotation_dates.sessions(settings)
    symbols = [f"SYN{i:04d}" for i in range(1000)]
    seed = 8101
    rng = np.random.Generator(np.random.PCG64(seed))
    matrix = rng.integers(-200, 201, size=(len(days)-1, len(symbols))) / 10000.
    matrix.flags.writeable = False
    runs = {}
    for name, count in (("equal", 0), ("momentum", 20)):
        spec = dict(settings, top_n=count)
        started = perf_counter()
        result = archive_engine.run(days, symbols, matrix, spec)
        elapsed = perf_counter() - started
        if name == "equal":
            controls = result["wealth"]
            if controls["strategy"] != controls["reset"]:
                raise ValueError("Equal weighting failed to match reset")
        elif any(result["wealth"][key] != controls[key] for key in ("reset", "hold")):
            raise ValueError("Passive controls changed across strategies")
        runs[name] = dict(settings=spec, engine_seconds=elapsed, fills=result["fills"],
                          accounts=result["accounts"])
    return dict(kind="synthetic_engine_rehearsal", research_authorized=False,
                seed=seed, columns=len(symbols), matrix_bytes=matrix.nbytes,
                matrix_sha256=hashlib.sha256(matrix.astype("<f8", copy=False)).hexdigest(),
                start=result["days"][0], end=result["days"][-1],
                sessions=len(result["days"]), runs=runs)


if __name__ == "__main__":
    print(json.dumps(rehearse(), allow_nan=False, indent=2))
