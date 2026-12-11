"""
Unit tests verifying mathematical correctness, edge-case safety,
and strict absence of look-ahead bias across the pipeline.
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

# Allow running pytest from either the project root or parent directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest import compute_strategy_series, summarize_performance
from src.data import split_train_test
from src.evaluate import compute_qlike, compute_rmse
from src.models import forecast_ewma_vol, forecast_garch_expanding, forecast_rolling_vol


def _make_synthetic_returns(n: int = 300, seed: int = 42) -> pd.Series:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-03", periods=n)
    # Regime-switching synthetic returns to exercise GARCH & EWMA
    vols = np.where(np.arange(n) < 150, 0.01, 0.025)
    rets = rng.normal(loc=0.0003, scale=vols)
    return pd.Series(rets, index=dates, name="log_return")


def test_train_test_split_chronological_and_disjoint():
    rets = _make_synthetic_returns(600)
    df = pd.DataFrame({"log_return": rets})
    train_df, test_df, cutoff = split_train_test(df, test_years=1)

    assert not train_df.empty and not test_df.empty
    assert train_df.index.max() < cutoff <= test_df.index.min()
    assert train_df.index.intersection(test_df.index).empty


def test_no_lookahead_rolling_and_ewma():
    rets = _make_synthetic_returns(200)
    split_pos = 150

    roll_orig = forecast_rolling_vol(rets, window=21)
    ewma_orig = forecast_ewma_vol(rets, lam=0.94, init_window=21)

    # Corrupt all returns from split_pos onward with a massive shock
    rets_shocked = rets.copy()
    rets_shocked.iloc[split_pos:] = 0.50

    roll_shocked = forecast_rolling_vol(rets_shocked, window=21)
    ewma_shocked = forecast_ewma_vol(rets_shocked, lam=0.94, init_window=21)

    # Forecast AT split_pos (and earlier) must be bitwise identical
    np.testing.assert_allclose(
        roll_orig.iloc[21 : split_pos + 1],
        roll_shocked.iloc[21 : split_pos + 1],
        rtol=0,
        atol=0,
    )
    np.testing.assert_allclose(
        ewma_orig.iloc[21 : split_pos + 1],
        ewma_shocked.iloc[21 : split_pos + 1],
        rtol=0,
        atol=0,
    )


def test_no_lookahead_garch_expanding():
    rets = _make_synthetic_returns(260)
    test_start = rets.index[240]

    garch_orig, _ = forecast_garch_expanding(rets, test_start_date=test_start, refit_freq=5)

    # Inject a huge shock on the 3rd test day (index 242)
    rets_shocked = rets.copy()
    rets_shocked.iloc[242:] = -0.35
    garch_shocked, _ = forecast_garch_expanding(rets_shocked, test_start_date=test_start, refit_freq=5)

    # Forecasts for day 240, 241, and 242 itself must NOT change when day 242+ changes
    np.testing.assert_allclose(
        garch_orig.iloc[:3],
        garch_shocked.iloc[:3],
        rtol=1e-12,
        atol=1e-12,
    )


def test_evaluation_metrics_properties():
    v = pd.Series([0.0001, 0.0004, 0.0])
    h_exact = pd.Series([0.0001, 0.0004, 1e-12])

    assert np.isclose(compute_rmse(v, v), 0.0)
    qlike_val = compute_qlike(v, h_exact, eps=1e-12)
    assert np.isfinite(qlike_val) and np.isclose(qlike_val, 0.0)


def test_backtest_leverage_cap_and_tx_costs():
    dates = pd.bdate_range("2025-01-01", periods=3)
    simple_ret = pd.Series([0.01, -0.02, 0.01], index=dates)
    # Very low forecast vol -> raw weight exceeds 2.0x cap; zero vol guarded
    forecast_vol = pd.Series([0.0, 0.002, 0.01], index=dates)

    bt = compute_strategy_series(
        simple_ret,
        forecast_vol,
        target_annual_vol=0.12,
        max_leverage=2.0,
        tx_cost_bps=5,
    )

    assert (bt["weight"] <= 2.0).all()
    assert bt["weight"].iloc[0] == 2.0
    # Day 0 turnover from cash (0 -> 2.0) = 2.0; cost = 2.0 * 0.0005 = 0.001
    assert np.isclose(bt["turnover"].iloc[0], 2.0)
    assert np.isclose(bt["tx_cost"].iloc[0], 0.001)
    assert np.isclose(bt["net_return"].iloc[0], 2.0 * 0.01 - 0.001)

    metrics = summarize_performance(bt, "TestStrat")
    assert metrics["Max_Drawdown"] <= 0.0
    assert metrics["Annualized_Turnover"] > 0.0
