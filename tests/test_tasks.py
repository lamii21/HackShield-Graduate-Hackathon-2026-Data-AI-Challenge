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
    targets |= set(re.findall(r"^(\w+):\n\t\$\(PY\) tasks\.py \1\b", makefile, re.MULTILINE))
    assert targets - {"help"} == set(_tasks_module().TASKS)
    assert "tasks.py $@" in makefile
    assert "tasks.py freeze --seed $(SEED)" in makefile


def test_task_arguments_go_to_the_preceding_task(monkeypatch):
    mod = _tasks_module()
    calls = []
    monkeypatch.setattr(
        mod,
        "TASKS",
        {"freeze": lambda *a: calls.append(("freeze", a)), "test": lambda: calls.append(("test", ()))},
    )
    assert mod.main(["freeze", "--seed", "123", "test"]) == 0
    assert calls == [("freeze", ("--seed", "123")), ("test", ())]
