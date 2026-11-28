"""Синтетические проверочные расчёты среды математического моделирования.

Подтверждает работоспособность численных, аналитических, статистических расчётов,
обработки данных и построения графиков в изолированном Python-окружении проекта.
Все данные синтетические, зерно генератора фиксировано. Реальные измерения не подменяются.

Запуск: python scripts/infra/modeling-selfcheck.py --outdir каталог
Создаёт modeling-selfcheck.json, modeling-series.csv и modeling-plot.png.
Код возврата: 0 — все проверки прошли; 1 — есть проваленные.
"""

import argparse
import csv
import json
import sys
from pathlib import Path


def numerical_check():
    import numpy as np
    from scipy import linalg

    rng = np.random.default_rng(20261128)
    matrix = rng.normal(size=(64, 64))
    matrix = matrix @ matrix.T + 64 * np.eye(64)
    rhs = rng.normal(size=64)
    solution = linalg.solve(matrix, rhs, assume_a="pos")
    residual = float(np.linalg.norm(matrix @ solution - rhs) / np.linalg.norm(rhs))
    eigenvalues = linalg.eigvalsh(matrix)
    positive = bool(np.all(eigenvalues > 0))
    ok = residual < 1e-10 and positive
    return {"name": "numerical_linear_algebra", "ok": ok,
            "relative_residual": residual, "eigenvalues_positive": positive}


def analytical_check():
    import sympy as sp

    x = sp.Symbol("x", positive=True)
    expr = sp.exp(-x) * sp.sin(x)
    integral = sp.integrate(expr, (x, 0, sp.oo))
    expected = sp.Rational(1, 2)
    derivative = sp.diff(sp.log(x) ** 2, x)
    derivative_ok = sp.simplify(derivative - 2 * sp.log(x) / x) == 0
    ok = sp.simplify(integral - expected) == 0 and derivative_ok
    return {"name": "symbolic_calculus", "ok": bool(ok),
            "integral_exp_sin": str(integral), "derivative_ok": bool(derivative_ok)}


def statistical_check():
    import numpy as np
    from scipy import stats
    import statsmodels.api as sm

    rng = np.random.default_rng(20261128)
    sample = rng.normal(loc=5.0, scale=2.0, size=2000)
    ttest = stats.ttest_1samp(sample, popmean=5.0)
    mean_ok = abs(float(sample.mean()) - 5.0) < 0.1
    pvalue_ok = float(ttest.pvalue) > 0.001
    design = rng.normal(size=(500, 3))
    coefficients = np.array([1.5, -2.0, 0.5])
    response = design @ coefficients + rng.normal(scale=0.1, size=500)
    fit = sm.OLS(response, sm.add_constant(design)).fit()
    recovered = np.allclose(fit.params[1:], coefficients, atol=0.05)
    ok = mean_ok and pvalue_ok and bool(recovered)
    return {"name": "statistics_and_ols", "ok": ok,
            "sample_mean": float(sample.mean()), "ttest_pvalue": float(ttest.pvalue),
            "ols_coefficients": [float(v) for v in fit.params[1:]],
            "ols_r_squared": float(fit.rsquared)}


def data_and_plot_check(outdir):
    import numpy as np
    import pandas as pd
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rng = np.random.default_rng(20261128)
    rows = []
    for strategy in ("baseline", "split", "disorder"):
        for attempt in range(40):
            base = {"baseline": 120.0, "split": 95.0, "disorder": 105.0}[strategy]
            rows.append({"strategy": strategy, "attempt": attempt,
                         "latency_ms": float(base + rng.normal(0, 8.0)),
                         "success": bool(rng.random() < 0.9)})
    frame = pd.DataFrame(rows)
    summary = frame.groupby("strategy")["latency_ms"].agg(["mean", "std", "count"])
    csv_path = outdir / "modeling-series.csv"
    frame.to_csv(csv_path, index=False, quoting=csv.QUOTE_MINIMAL)
    readback = pd.read_csv(csv_path)
    csv_ok = len(readback) == len(frame) and np.allclose(
        readback["latency_ms"].to_numpy(), frame["latency_ms"].to_numpy())
    figure, axis = plt.subplots(figsize=(6, 3.5))
    for strategy in summary.index:
        subset = frame[frame["strategy"] == strategy]["latency_ms"]
        axis.hist(subset, bins=12, alpha=0.6, label=strategy)
    axis.set_xlabel("latency, ms (synthetic)")
    axis.set_ylabel("count")
    axis.legend()
    plot_path = outdir / "modeling-plot.png"
    figure.savefig(plot_path, dpi=120)
    plt.close(figure)
    plot_ok = plot_path.exists() and plot_path.stat().st_size > 5000
    ok = bool(csv_ok and plot_ok and len(summary) == 3)
    return {"name": "dataframe_csv_plot", "ok": ok,
            "csv_rows": len(readback), "csv_roundtrip_ok": bool(csv_ok),
            "plot_bytes": plot_path.stat().st_size if plot_path.exists() else 0,
            "group_means": {str(k): float(v) for k, v in summary["mean"].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)
    results = []
    for check in (numerical_check, analytical_check, statistical_check):
        try:
            results.append(check())
        except Exception as error:  # noqa: BLE001 - отчёт должен пережить отказ библиотеки
            results.append({"name": check.__name__, "ok": False, "error": str(error)})
    try:
        results.append(data_and_plot_check(args.outdir))
    except Exception as error:  # noqa: BLE001
        results.append({"name": "data_and_plot_check", "ok": False, "error": str(error)})
    report = {"schema": 1, "data_scope": "synthetic", "seed": 20261128,
              "python": sys.version.split()[0], "checks": results,
              "all_ok": all(r["ok"] for r in results)}
    report_path = args.outdir / "modeling-selfcheck.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for result in results:
        print(("PASS" if result["ok"] else "FAIL"), result["name"])
    print("Отчёт:", report_path)
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
