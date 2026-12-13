"""Self-contained, synthetic research dashboard with no archive or provider inputs."""

from pathlib import Path

from quantlab.codec import json_bytes
from quantlab.dashboard import lab_allocation, lab_macro
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.research_demo import run_demo
from quantlab.risk_simulation import simulate_risk


def _risk_grid(dataset, allocation, demo):
    """Share scenarios for identical mandates, including the fixed statistical family."""
    def identity(weights):
        return tuple(sorted(weights.items()))

    baseline = demo["scenarios"]["equal_weight"]
    results = []
    indices = {}

    def add(result):
        key = identity(result["weights"])
        if key not in indices:
            indices[key] = len(indices)
            results.append(result)

    for scenario in demo["scenarios"].values():
        add(scenario)

    links = {}
    for case, methods in allocation["cases"].items():
        links[case] = {}
        for method, fit in methods.items():
            key = identity(fit.weights)
            if key not in indices:
                add(simulate_risk(
                    dataset, fit.weights, **demo["fit"], paths=baseline["paths_per_model"],
                    horizon=baseline["horizon_sessions"], block=baseline["block_sessions"], seed=baseline["seed"],
                ))
            links[case][method] = indices[key]
    return dict(links=links, results=results)


def lab_data():
    dataset = synthetic_dataset()
    allocation = lab_allocation.build(dataset)
    demo = run_demo(dataset)
    return dict(allocation=allocation, demo=demo, macro=lab_macro.build(),
                risk=_risk_grid(dataset, allocation, demo))


def render_lab() -> str:
    assets = Path(__file__).parent

    def bundle(*names):
        return "\n".join((assets / name).read_text(encoding="utf-8") for name in names)

    panels = ("lab_allocation", "lab_macro", "lab_stats")
    styles = bundle("style.css", "lab.css", *(name + ".css" for name in panels))
    scripts = bundle("lab.js", *(name + ".js" for name in panels))
    data = json_bytes(lab_data()).decode().replace("<", r"\u003c")
    return (bundle("lab.html").replace("/*STYLE*/", styles)
            .replace("/*APP*/", scripts).replace("/*DATA*/", data))
