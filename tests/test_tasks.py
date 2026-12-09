"""Cross-platform task runner (tasks.py) and its Makefile alias."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _tasks_module():
    spec = importlib.util.spec_from_file_location("tasks", ROOT / "tasks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_required_tasks_exist():
    tasks = _tasks_module().TASKS
    assert {"setup", "test", "eval", "demo", "report", "lint", "all"} <= set(tasks)


def test_unknown_task_is_rejected_without_running(capsys):
    assert _tasks_module().main(["does-not-exist"]) == 2
    assert "unknown task" in capsys.readouterr().out


def test_makefile_targets_forward_to_tasks_py():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    targets = set(re.search(r"^TASKS := (.+)$", makefile, re.MULTILINE).group(1).split())
    assert targets == set(_tasks_module().TASKS)
    assert "tasks.py $@" in makefile
