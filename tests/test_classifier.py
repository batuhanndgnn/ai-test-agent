"""
mock_task_classifier() için unit testler.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from main import mock_task_classifier  # noqa: E402


def test_short_diff_is_simple():
    assert mock_task_classifier("x = 1") == "simple_task"


def test_readme_change_is_simple():
    diff = "Dosya: README.md\n" + ("+ yeni satır\n" * 50)
    assert mock_task_classifier(diff) == "simple_task"


def test_long_non_readme_diff_is_complex():
    diff = "Dosya: core/engine.py\n" + ("+ some_real_logic_line()\n" * 50)
    assert mock_task_classifier(diff) == "complex_task"
