"""Tests for the extra slots, using a made-up program with one Test Badge."""

import pytest
from extras import run_extras

BADGE = {"name": "Test Badge", "line": "Only a test.", "rule": "None.", "color": "#000", "icon": "<path/>",
         "revealed": 5, "closed": False, "entries": [{"time": 1, "who": ["Ann"], "text": "Something"}]}
OLD = [{**BADGE, "name": "Already shown"}]


def ask(tmp_path, program, slots=4):
    (tmp_path / "main.py").write_text(program)
    return run_extras({"shown": OLD}, slots, tmp_path)


def test_without_a_program_nothing_changes(monkeypatch):
    monkeypatch.delenv("EXTRAS_DIR", raising=False)
    assert run_extras({"shown": OLD}, 4) == OLD


def test_shows_what_the_program_returns_and_nothing_more(tmp_path):
    answer = [{**BADGE, "secret": "x"}] * 5
    assert ask(tmp_path, f"import json; print(json.dumps({answer!r}))") == [BADGE] * 4


@pytest.mark.parametrize("program", [
    "raise ValueError('Test Badge')",
    "import sys; print('Test Badge', file=sys.stderr); sys.exit(1)",
    "print('Test Badge')",
    "print('[{\"name\": \"Test Badge\"}]')",
    "this is not Python: Test Badge",
])
def test_a_failure_keeps_the_old_badges_and_says_nothing(tmp_path, capfd, program):
    assert ask(tmp_path, program) == OLD
    out, err = capfd.readouterr()
    assert out == "extras failed\n" and err == ""


def test_a_missing_folder_is_a_failure(tmp_path, capfd):
    assert run_extras({"shown": OLD}, 4, tmp_path / "nowhere") == OLD
    assert capfd.readouterr().out == "extras failed\n"
