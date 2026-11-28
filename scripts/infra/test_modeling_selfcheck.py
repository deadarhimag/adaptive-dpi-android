"""Автоматизированные тесты проверочных расчётов (pytest).

Запуск: python -m pytest scripts/infra/test_modeling_selfcheck.py -q
"""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "modeling_selfcheck", Path(__file__).with_name("modeling-selfcheck.py"))
selfcheck = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(selfcheck)


def test_numerical():
    result = selfcheck.numerical_check()
    assert result["ok"], result


def test_analytical():
    result = selfcheck.analytical_check()
    assert result["ok"], result


def test_statistical():
    result = selfcheck.statistical_check()
    assert result["ok"], result


def test_data_and_plot(tmp_path):
    result = selfcheck.data_and_plot_check(tmp_path)
    assert result["ok"], result
    assert (tmp_path / "modeling-series.csv").exists()
    assert (tmp_path / "modeling-plot.png").exists()
