"""Cross-platform task runner: the same commands on Windows, macOS and Linux, without ``make``.

Usage:
    python tasks.py <task> [<task> ...]
    python tasks.py help

Each task runs with ``PYTHONPATH=src`` and the current interpreter, so it works inside any
virtual environment. The Makefile only forwards its targets to this file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def _run(*args: str) -> None:
    """Run a command from the repository root with ``src`` on the import path.

    Args:
        *args: Command and arguments.

    Raises:
        SystemExit: With the command's exit code if it fails.
    """
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "src"), os.getenv("PYTHONPATH")])),
    }
    print(f"$ {' '.join(args)}", flush=True)
    code = subprocess.call(list(args), cwd=ROOT, env=env)
    if code:
        raise SystemExit(code)


def setup() -> None:
    """Install the pinned dependencies."""
    _run(PY, "-m", "pip", "install", "-r", "requirements.txt")


def run() -> None:
    """Process the 4 official synthetic claims and write results/."""
    _run(PY, "-m", "vericlaim", "--all")


def sample() -> None:
    """Process data/sample-claim/claim.json."""
    _run(PY, "-m", "vericlaim", "--sample")


def generate() -> None:
    """Generate the seeded dev/test splits into data/generated/."""
    _run(PY, "-m", "vericlaim.eval.generator")


def eval_() -> None:
    """Official cases, perturbations and dev/test splits -> results/metrics.json and plots."""
    _run(PY, "-m", "vericlaim.eval.evaluate")


def tune() -> None:
    """Threshold sweep on the dev split only -> results/tuning.json."""
    _run(PY, "-m", "vericlaim.eval.tune")


def plots() -> None:
    """Redraw results/plots/ from the saved results."""
    _run(PY, "-m", "vericlaim.eval.plots")


def quality() -> None:
    """Data-quality report -> results/data_quality.md (also run by eval)."""
    _run(PY, "-m", "vericlaim.eval.data_quality")


def errors() -> None:
    """Error examples of the test split, with traces -> results/error_examples.md."""
    _run(PY, "-m", "vericlaim.eval.error_analysis")


def freeze(*args: str) -> None:
    """Final test split at code freeze, once: python tasks.py freeze --seed <new seed> (D-16)."""
    _run(PY, "-m", "vericlaim.eval.freeze", *args)


def faults() -> None:
    """Fault injection on the frozen final split, one agent down at a time -> results/faults-final.md."""
    _run(PY, "-m", "vericlaim.eval.faults")


def attacks() -> None:
    """Adversarial claims derived from the official cases -> results/attacks.md."""
    _run(PY, "-m", "vericlaim.eval.attacks")


def docs() -> None:
    """Render docs/ (model card) and report/sections/ from results/ (also run by eval)."""
    _run(PY, "-m", "vericlaim.eval.render")


def test() -> None:
    """Run the automated tests."""
    _run(PY, "-m", "pytest", "-q")


def lint() -> None:
    """Check formatting and lint rules."""
    _run(PY, "-m", "ruff", "check", "src", "tests", "app", "tasks.py")
    _run(PY, "-m", "ruff", "format", "--check", "src", "tests", "app", "tasks.py")


def fmt() -> None:
    """Format the code and apply safe lint fixes."""
    _run(PY, "-m", "ruff", "format", "src", "tests", "app", "tasks.py")
    _run(PY, "-m", "ruff", "check", "--fix", "src", "tests", "app", "tasks.py")


def demo() -> None:
    """Launch the Streamlit demo."""
    _run(PY, "-m", "streamlit", "run", "app/streamlit_app.py")


def report() -> None:
    """Build report/report.pdf from the files in results/."""
    _run(PY, "-m", "vericlaim.report")


def all_() -> None:
    """Install, test, evaluate, then build the report."""
    for task in (setup, test, eval_, report):
        task()


TASKS: dict[str, Callable[[], None]] = {
    "setup": setup,
    "run": run,
    "sample": sample,
    "generate": generate,
    "eval": eval_,
    "tune": tune,
    "plots": plots,
    "quality": quality,
    "errors": errors,
    "docs": docs,
    "freeze": freeze,
    "faults": faults,
    "attacks": attacks,
    "test": test,
    "lint": lint,
    "format": fmt,
    "demo": demo,
    "report": report,
    "all": all_,
}


def usage() -> None:
    """Print the available tasks."""
    print("usage: python tasks.py <task> [<task> ...]\n")
    for name, fn in TASKS.items():
        print(f"  {name:<9} {(fn.__doc__ or '').strip()}")


def main(argv: list[str]) -> int:
    """Run the requested tasks in order.

    Arguments starting with ``-`` (and the value after them) are passed to the preceding
    task, e.g. ``python tasks.py freeze --seed 123``.

    Args:
        argv: Task names, each optionally followed by its own arguments.

    Returns:
        Process exit code (2 for an unknown task).
    """
    if not argv or argv[0] in {"help", "-h", "--help"}:
        usage()
        return 0
    plan: list[tuple[str, list[str]]] = []
    for arg in argv:
        if plan and (arg.startswith("-") or (plan[-1][1] and plan[-1][1][-1].startswith("-"))):
            plan[-1][1].append(arg)
        else:
            plan.append((arg, []))
    unknown = [name for name, _ in plan if name not in TASKS]
    if unknown:
        print(f"unknown task(s): {', '.join(unknown)}\n")
        usage()
        return 2
    for name, args in plan:
        TASKS[name](*args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
