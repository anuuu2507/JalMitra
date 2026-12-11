"""
Volatility-targeting strategy backtester with transaction costs and performance metrics.

Strategy logic (strictly causal / no look-ahead):
- On day t, we use the 1-step-ahead volatility forecast computed at the end of day t-1.
- Position size (weight):
      w_t = min(TARGET_ANNUAL_VOL / forecasted_annual_vol_t, MAX_LEVERAGE)
- Gross return on day t = w_t * simple_return_t
- Transaction cost on day t = |w_t - w_{t-1}| * (TRANSACTION_COST_BPS / 10,000)
- Net return on day t = gross_return_t - transaction_cost_t
"""

from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import config


def compute_strategy_series(
    simple_returns: pd.Series,
    forecast_daily_vol: pd.Series | None,
    target_annual_vol: float = config.TARGET_ANNUAL_VOL,
    max_leverage: float = config.MAX_LEVERAGE,
    tx_cost_bps: float = config.TRANSACTION_COST_BPS,
) -> pd.DataFrame:
    """
    Simulate daily weights, turnover, net returns, equity curve, and drawdown.
    If `forecast_daily_vol` is None, simulates Buy-and-Hold (weight = 1.0 every day).
    """
    ret = simple_returns.copy()

    if forecast_daily_vol is None:
        weights = pd.Series(1.0, index=ret.index, name="weight")
    else:
        ann_forecast = (
            forecast_daily_vol.reindex(ret.index) * np.sqrt(config.TRADING_DAYS_PER_YEAR)
        ).clip(lower=1e-8)
        raw_weights = target_annual_vol / ann_forecast
        weights = raw_weights.clip(lower=0.0, upper=max_leverage)
        weights.name = "weight"

    # Daily traded notional |w_t - w_{t-1}|; assume starting from cash (w_{-1} = 0)
    prev_weights = weights.shift(1).fillna(0.0)
    turnover = (weights - prev_weights).abs()

    cost_rate = tx_cost_bps / 10_000.0
    tx_costs = turnover * cost_rate

    gross_ret = weights * ret
    net_ret = gross_ret - tx_costs

    equity = (1.0 + net_ret).cumprod()
    running_peak = equity.cummax()
    drawdown = (equity / running_peak) - 1.0

    return pd.DataFrame(
        {
            "weight": weights,
            "turnover": turnover,
            "gross_return": gross_ret,
            "tx_cost": tx_costs,
            "net_return": net_ret,
            "equity": equity,
            "drawdown": drawdown,
        },
        index=ret.index,
    )


def summarize_performance(
    bt_df: pd.DataFrame,
    strategy_name: str,
    risk_free_rate: float = config.RISK_FREE_RATE,
) -> dict:
    """Compute standard portfolio metrics from a backtest time-series DataFrame."""
    net_ret = bt_df["net_return"]
    n_days = len(net_ret)
    ann_factor = config.TRADING_DAYS_PER_YEAR

    final_equity = float(bt_df["equity"].iloc[-1])
    ann_return = float(final_equity ** (ann_factor / n_days) - 1.0)
    ann_vol = float(net_ret.std(ddof=1) * np.sqrt(ann_factor))

    # Annualized arithmetic excess return divided by annualized volatility
    mean_ann_ret = float(net_ret.mean() * ann_factor)
    sharpe = (mean_ann_ret - risk_free_rate) / ann_vol if ann_vol > 0 else 0.0

    max_dd = float(bt_df["drawdown"].min())
    ann_turnover = float(bt_df["turnover"].mean() * ann_factor)
    avg_leverage = float(bt_df["weight"].mean())

    return {
        "Strategy": strategy_name,
        "Annualized_Return": ann_return,
        "Annualized_Vol": ann_vol,
        "Sharpe_Ratio": sharpe,
        "Max_Drawdown": max_dd,
        "Annualized_Turnover": ann_turnover,
        "Avg_Leverage": avg_leverage,
    }


def run_backtests(
    test_simple_returns: pd.Series,
    forecasts_df: pd.DataFrame,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """
    Backtest Buy-and-Hold and volatility-targeting strategies for each model,
    save summary metrics to CSV, and return both the summary table and daily curves.
    """
    outputs_dir.mkdir(parents=True, exist_ok=True)
    aligned_ret = test_simple_returns.reindex(forecasts_df.index)

    curves: dict[str, pd.DataFrame] = {}
    metrics_rows = []

    # 1. Benchmark: Buy & Hold
    bh_df = compute_strategy_series(aligned_ret, forecast_daily_vol=None)
    curves["Buy & Hold"] = bh_df
    metrics_rows.append(summarize_performance(bh_df, "Buy & Hold"))

    # 2. Volatility-Targeting strategies (one per forecasting model)
    for model_name in forecasts_df.columns:
        strat_name = f"VolTarget ({model_name})"
        bt_df = compute_strategy_series(aligned_ret, forecast_daily_vol=forecasts_df[model_name])
        curves[strat_name] = bt_df
        metrics_rows.append(summarize_performance(bt_df, strat_name))

    summary_df = pd.DataFrame(metrics_rows)
    csv_path = outputs_dir / "backtest_results.csv"
    summary_df.to_csv(csv_path, index=False)
    print(f"[Backtest] Saved backtest results CSV -> {csv_path}")

    return summary_df, curves


def plot_backtest_curves(
    curves: dict[str, pd.DataFrame],
    ticker: str = config.TICKER,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> tuple[Path, Path]:
    """Plot cumulative equity curves and drawdown curves for all strategies."""
    outputs_dir.mkdir(parents=True, exist_ok=True)

    colors = {
        "Buy & Hold": "#444444",
        "VolTarget (Rolling_21d)": "#2ca02c",
        "VolTarget (EWMA_0.94)": "#ff7f0e",
        "VolTarget (GARCH(1,1))": "#1f77b4",
    }

    # 1. Cumulative Returns
    cum_path = outputs_dir / "cumulative_returns.png"
    fig, ax = plt.subplots(figsize=(12, 5))
    for name, df in curves.items():
        linestyle = "--" if name == "Buy & Hold" else "-"
        ax.plot(
            df.index,
            (df["equity"] - 1.0) * 100.0,
            label=name,
            linewidth=1.7,
            linestyle=linestyle,
            color=colors.get(name, None),
        )
    ax.axhline(0.0, color="black", linewidth=0.6, alpha=0.5)
    ax.set_title(
        f"{ticker} Out-of-Sample Cumulative Returns "
        f"(Target Vol = {config.TARGET_ANNUAL_VOL:.0%}, Max Lev = {config.MAX_LEVERAGE:.1f}x, "
        f"Cost = {config.TRANSACTION_COST_BPS} bps)"
    )
    ax.set_xlabel("Date")
    ax.set_ylabel("Cumulative Return (%)")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(cum_path, dpi=150)
    plt.close(fig)
    print(f"[Backtest] Saved cumulative returns plot -> {cum_path}")

    # 2. Drawdowns
    dd_path = outputs_dir / "drawdowns.png"
    fig, ax = plt.subplots(figsize=(12, 4.5))
    for name, df in curves.items():
        linestyle = "--" if name == "Buy & Hold" else "-"
        ax.plot(
            df.index,
            df["drawdown"] * 100.0,
            label=name,
            linewidth=1.5,
            linestyle=linestyle,
            color=colors.get(name, None),
        )
    ax.axhline(0.0, color="black", linewidth=0.6, alpha=0.5)
    ax.set_title(f"{ticker} Out-of-Sample Strategy Drawdowns")
    ax.set_xlabel("Date")
    ax.set_ylabel("Drawdown (%)")
    ax.legend(loc="lower left")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(dd_path, dpi=150)
    plt.close(fig)
    print(f"[Backtest] Saved drawdowns plot -> {dd_path}")

    return cum_path, dd_path
