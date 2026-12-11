"""
Out-of-sample volatility forecast evaluation and diagnostic plotting.
Metrics:
- RMSE (Root Mean Squared Error) comparing forecasted daily variance against r_t^2.
- QLIKE (Quasi-Likelihood Loss), an asymmetric loss function standard in volatility
  forecasting (Patton, 2011) that penalizes under-predicting variance during spikes.
"""

from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import config


def compute_rmse(true_var: pd.Series, pred_var: pd.Series) -> float:
    """Compute Root Mean Squared Error between realized variance proxy and forecasted variance."""
    return float(np.sqrt(np.mean((pred_var - true_var) ** 2)))


def compute_qlike(
    true_var: pd.Series,
    pred_var: pd.Series,
    eps: float = config.VARIANCE_EPSILON,
) -> float:
    """
    Compute mean QLIKE loss:
        QLIKE(v, h) = (v / h) - ln(v / h) - 1
    A tiny epsilon floor prevents division by zero or log(0) on zero-return days.
    Lower values indicate better variance forecasts; QLIKE = 0 when h == v.
    """
    v = np.clip(true_var.to_numpy(dtype=float), eps, None)
    h = np.clip(pred_var.to_numpy(dtype=float), eps, None)
    loss = (v / h) - np.log(v / h) - 1.0
    return float(np.mean(loss))


def evaluate_forecasts(
    test_returns: pd.Series,
    forecasts_df: pd.DataFrame,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> pd.DataFrame:
    """
    Evaluate all volatility models on the test period using RMSE and QLIKE,
    save the results table to CSV, and return the summary DataFrame.
    """
    outputs_dir.mkdir(parents=True, exist_ok=True)
    true_var = (test_returns.reindex(forecasts_df.index)) ** 2

    rows = []
    for model_name in forecasts_df.columns:
        pred_vol = forecasts_df[model_name]
        pred_var = pred_vol ** 2
        rows.append(
            {
                "Model": model_name,
                "RMSE": compute_rmse(true_var, pred_var),
                "QLIKE": compute_qlike(true_var, pred_var),
                "Mean_Forecast_Ann_Vol": float(pred_vol.mean() * np.sqrt(config.TRADING_DAYS_PER_YEAR)),
            }
        )

    results_df = pd.DataFrame(rows).sort_values("QLIKE").reset_index(drop=True)
    csv_path = outputs_dir / "model_evaluation.csv"
    results_df.to_csv(csv_path, index=False)
    print(f"[Evaluate] Saved model evaluation CSV -> {csv_path}")
    return results_df


def plot_returns(
    df: pd.DataFrame,
    cutoff_date: pd.Timestamp,
    ticker: str = config.TICKER,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> Path:
    """Plot daily log returns over the full dataset, highlighting the test period."""
    outputs_dir.mkdir(parents=True, exist_ok=True)
    out_path = outputs_dir / "returns.png"

    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.plot(df.index, df["log_return"] * 100.0, linewidth=0.7, color="#1f77b4", label="Daily Log Return (%)")
    ax.axvline(cutoff_date, color="crimson", linestyle="--", linewidth=1.4, label=f"Test Start ({cutoff_date.strftime('%Y-%m-%d')})")
    ax.axvspan(cutoff_date, df.index.max(), color="crimson", alpha=0.06)
    ax.axhline(0.0, color="black", linewidth=0.6, alpha=0.5)

    ax.set_title(f"{ticker} Daily Log Returns (Train vs. Out-of-Sample Test)")
    ax.set_xlabel("Date")
    ax.set_ylabel("Log Return (%)")
    ax.legend(loc="upper right")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[Evaluate] Saved returns plot -> {out_path}")
    return out_path


def plot_forecast_vs_realized(
    test_returns: pd.Series,
    forecasts_df: pd.DataFrame,
    ticker: str = config.TICKER,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> Path:
    """
    Plot annualized 1-step-ahead volatility forecasts against the daily annualized
    absolute-return proxy |r_t| * sqrt(252) on the out-of-sample test period.
    """
    outputs_dir.mkdir(parents=True, exist_ok=True)
    out_path = outputs_dir / "forecast_vs_realized_vol.png"

    ann_factor = np.sqrt(config.TRADING_DAYS_PER_YEAR) * 100.0  # annualized %
    realized_proxy = test_returns.reindex(forecasts_df.index).abs() * ann_factor

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(
        realized_proxy.index,
        realized_proxy,
        color="lightgray",
        linewidth=0.8,
        label="Realized Proxy |r_t| * sqrt(252)",
    )

    colors = {"Rolling_21d": "#2ca02c", "EWMA_0.94": "#ff7f0e", "GARCH(1,1)": "#1f77b4"}
    for col in forecasts_df.columns:
        ax.plot(
            forecasts_df.index,
            forecasts_df[col] * ann_factor,
            linewidth=1.5,
            color=colors.get(col, None),
            label=col,
        )

    ax.set_title(f"{ticker} Out-of-Sample Volatility Forecasts vs. Daily Realized Proxy")
    ax.set_xlabel("Date")
    ax.set_ylabel("Annualized Volatility (%)")
    ax.legend(loc="upper right")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[Evaluate] Saved forecast vs. realized plot -> {out_path}")
    return out_path


def plot_model_comparison(
    results_df: pd.DataFrame,
    ticker: str = config.TICKER,
    outputs_dir: Path = config.OUTPUTS_DIR,
) -> Path:
    """Plot side-by-side bar charts comparing RMSE and QLIKE across models."""
    outputs_dir.mkdir(parents=True, exist_ok=True)
    out_path = outputs_dir / "model_comparison.png"

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    bar_colors = ["#1f77b4", "#ff7f0e", "#2ca02c"][: len(results_df)]

    # Left: RMSE (scaled by 1e4 for readable axis labels)
    rmse_scaled = results_df["RMSE"] * 1e4
    bars1 = axes[0].bar(results_df["Model"], rmse_scaled, color=bar_colors)
    axes[0].set_title("Variance RMSE (x 1e-4) — Lower is Better")
    axes[0].set_ylabel("RMSE (x 1e-4)")
    axes[0].grid(axis="y", alpha=0.25)
    for bar, val in zip(bars1, rmse_scaled):
        axes[0].text(bar.get_x() + bar.get_width() / 2, val, f"{val:.3f}", ha="center", va="bottom", fontsize=9)

    # Right: QLIKE
    bars2 = axes[1].bar(results_df["Model"], results_df["QLIKE"], color=bar_colors)
    axes[1].set_title("QLIKE Loss — Lower is Better")
    axes[1].set_ylabel("Mean QLIKE")
    axes[1].grid(axis="y", alpha=0.25)
    for bar, val in zip(bars2, results_df["QLIKE"]):
        axes[1].text(bar.get_x() + bar.get_width() / 2, val, f"{val:.4f}", ha="center", va="bottom", fontsize=9)

    fig.suptitle(f"{ticker} Out-of-Sample Volatility Model Comparison", fontsize=12, y=1.02)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"[Evaluate] Saved model comparison bar chart -> {out_path}")
    return out_path
