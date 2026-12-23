"""Verify a clean QuantLab checkout in disposable, independently locked environments."""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    if git("status", "--porcelain", "--untracked-files=normal"):
        raise SystemExit("Verification needs a clean checkout. Leave ongoing work in its own worktree.")
    return git("rev-parse", "HEAD")


def environment(project, destination, prepare, env):
    command = ["uv", "sync", "--locked", "--python", sys.executable]
    if not prepare:
        command.append("--offline")
    if project == ROOT / "market":
        command.append("--no-build")
    subprocess.run(command, cwd=project, env=dict(env, UV_PROJECT_ENVIRONMENT=str(destination)), check=True)
    return destination / "bin/python"


def verify(tmp, prepare, browser):
    expected = (ROOT / ".python-version").read_text().strip()
    if platform.python_version() != expected:
        raise SystemExit(f"Use Python {expected} to match the checkout.")
    if not shutil.which("node"):
        raise SystemExit("Install Node.js to run the dashboard tests.")
    head = revision()
    print(f"Checking {head}", flush=True)
    env = {k: v for k, v in os.environ.items() if k not in (
        "VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "PYTHONSAFEPATH", "UV_PROJECT", "UV_PROJECT_ENVIRONMENT"
    )}
    env.update(QL_HOME=str(tmp / "synthetic"), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               UV_PYTHON_DOWNLOADS="never")
    research = environment(ROOT, tmp / "research", prepare, env)
    market = environment(ROOT / "market", tmp / "market", prepare, env)
    source = subprocess.check_output(
        [research, "-B", "-c", "import quantlab; print(quantlab.__file__)"],
        cwd=ROOT, env=env, text=True,
    )
    if Path(source.strip()).resolve() != ROOT / "src/quantlab/__init__.py":
        raise SystemExit("Research interpreter imported QuantLab from another checkout.")

    # generate_calendar writes beside its own file. Never regenerate over the tracked calendar.
    generator = shutil.copy(ROOT / "collector/generate_calendar.py", tmp)
    subprocess.run([research, "-I", "-B", generator], cwd=tmp, env=env, check=True)
    if (tmp / "xnys.txt").read_bytes() != (ROOT / "collector/xnys.txt").read_bytes():
        raise SystemExit("The locked research calendar differs from the collector calendar.")
    for script in ("collector/install-pi.sh", "collector/backup/install-mac.sh",
                   "collector/backup/install-references.sh", "collector/install-study-readiness-mac.sh",
                   "market/install-mac.sh"):
        subprocess.run(["sh", "-n", script], cwd=ROOT, env=env, check=True)

    # Fresh processes keep the Pi and Mac modules out of each other's import paths.
    for directory, interpreter, start in (
        (".", [research], "tests"),
        ("collector", [sys.executable, "-S"], "."),
        ("collector/backup", [sys.executable, "-S"], "."),
        ("market", [market], "."),
    ):
        print(f"Running {directory if directory != '.' else start}", flush=True)
        subprocess.run([*interpreter, "-B", "-m", "unittest", "discover", "-s", start, "-v"],
                       cwd=ROOT / directory, env=env, check=True)
    # Mac integrations depend on the research stack. Ordinary test_*.py
    # discovery in these directories must still work on a standard-library Pi.
    for directory in ("collector", "collector/backup"):
        print(f"Running Mac integrations in {directory}", flush=True)
        subprocess.run([research, "-B", "-m", "unittest", "discover", "-p", "*_tests.py", "-v"],
                       cwd=ROOT / directory, env=env, check=True)
    print("Running dashboard JavaScript tests", flush=True)
    scripts = sorted((ROOT / "tests").glob("dashboard*.test.cjs"))
    if not scripts:
        raise SystemExit("Missing dashboard JavaScript tests.")
    env["QUANTLAB_TEST_PYTHON"] = str(research)
    subprocess.run(["node", "--test", *scripts], cwd=ROOT, env=env, check=True)
    if browser:
        print("Running offline dashboard browser tests", flush=True)
        env["QUANTLAB_MARKET_PYTHON"] = str(market)
        for suite in ("run.cjs", "history_audit.cjs", "command_center.cjs", "explorer.cjs",
                      "research_workspace.cjs", "explore_workspace.cjs", "explore_studio.cjs",
                      "strategy_report.cjs", "robust_report.cjs", "observation.cjs", "forecast.cjs",
                      "diagnostics.cjs", "transfer.cjs", "allocations.cjs", "annual.cjs", "multi.cjs", "equity.cjs",
                      "history_comparison.cjs", "dynamic.cjs", "resilience.cjs", "downside.cjs", "tails.cjs", "blend.cjs", "chrono.cjs", "general.cjs", "overlays.cjs", "mix.cjs", "matched.cjs", "friction.cjs", "bands.cjs", "bond_check.cjs", "fees.cjs", "liquidity.cjs", "quote_plan.cjs", "quote_pilot.cjs", "lag.cjs", "feedback.cjs", "influence.cjs", "missed.cjs", "semideviation.cjs", "downmatch.cjs", "reserves.cjs", "batches.cjs", "eligibility.cjs", "momentum.cjs", "exposure.cjs", "studio_builder.cjs", "experiment_library.cjs", "universe.cjs", "portfolio_studio.cjs", "archive.cjs", "archive_dashboard.cjs", "stock_cohorts.cjs", "stock_study.cjs", "etf_lab.cjs"):
            subprocess.run(["node", "tests/browser/" + suite], cwd=ROOT, env=env, check=True)
    if revision() != head:
        raise SystemExit("The checkout changed during verification.")
    print(f"Verified {head}. Review any platform-specific skips above.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Allow uv to fetch missing locked dependencies")
    parser.add_argument("--browser", action="store_true", help="Also run the offline Playwright suite in Chrome")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="quantlab-verify-") as folder:
        verify(Path(folder).resolve(), args.prepare, args.browser)
