"""Self-contained, synthetic research dashboard with no archive or provider inputs."""

from pathlib import Path

from quantlab.codec import json_bytes
from quantlab.dashboard import lab_allocation, lab_macro
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.research_demo import run_demo
from quantlab.risk_simulation import simulate_mandates


def _risk_grid(dataset, allocation, demo):
    """Share scenarios for identical mandates, including the fixed statistical family."""
    def identity(weights):
        return tuple(sorted(weights.items()))

    baseline = demo["scenarios"]["equal_weight"]
    mandates = [baseline["weights"]]
    indices = {identity(mandates[0]): 0}
    links = {}
    for case, methods in allocation["cases"].items():
        links[case] = {}
        for method, fit in methods.items():
            key = identity(fit.weights)
            if key not in indices:
                indices[key] = len(mandates)
                mandates.append(fit.weights)
            links[case][method] = indices[key]
        if links[case]["equal_weight"] != 0:
            raise ValueError("The matched comparison needs the same equal-weight control in every case")

    results = simulate_mandates(
        dataset, mandates, **demo["fit"], paths=baseline["paths_per_model"],
        horizon=baseline["horizon_sessions"], block=baseline["block_sessions"], seed=baseline["seed"],
    )
    # Resolve each statistics row to the precise fit displayed by the optimizer.
    for trial in demo["inference"]["trials"]:
        p = trial["parameter"]
        key = f"0/{int(demo['cap'] * 100)}/{int(p * 100)}"
        if allocation["cases"][key]["risk_parity"].weights != demo["scenarios"][str(p)]["weights"]:
            raise ValueError("Statistical portfolio differs from the optimizer mandate")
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
