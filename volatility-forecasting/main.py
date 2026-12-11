"""
Main entry point for the Volatility Forecasting & Signal Backtesting Framework.

Usage:
    python main.py              # Runs default ticker from config.py (^NSEI)
    python main.py --alt        # Runs alternate ticker from config.py (^GSPC)
    python main.py --ticker ^GSPC
"""

import argparse

import config
from src.backtest import plot_backtest_curves, run_backtests
from src.data import load_or_download_clean_data, split_train_test
from src.evaluate import (
    evaluate_forecasts,
    plot_forecast_vs_realized,
    plot_model_comparison,
    plot_returns,
)
from src.models import check_volatility_clustering, generate_all_forecasts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Volatility Forecasting & Signal Backtesting pipeline."
    )
    parser.add_argument(
        "--ticker",
        type=str,
        default=None,
        help=f"Yahoo Finance ticker symbol (default: {config.TICKER}).",
    )
    parser.add_argument(
        "--alt",
        action="store_true",
        help=f"Run with alternate ticker ({config.ALT_TICKER}) from config.py.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ticker = args.ticker if args.ticker else (config.ALT_TICKER if args.alt else config.TICKER)

    print("=" * 72)
    print(f"Volatility Forecasting & Signal Backtesting Framework | Ticker: {ticker}")
    print("=" * 72)

    # 1. Data ingestion & cleaning
    df = load_or_download_clean_data(ticker=ticker)
    train_df, test_df, cutoff_date = split_train_test(df, test_years=config.TEST_YEARS)

    # 2. Diagnostics on training returns (ARCH effects)
    check_volatility_clustering(train_df["log_return"], lags=10)

    # 3. Strictly out-of-sample 1-step-ahead volatility forecasts
    test_start_date = test_df.index.min()
    forecasts_df, _ = generate_all_forecasts(df, test_start_date=test_start_date)

    # Save raw test forecasts for inspection
    forecasts_path = config.OUTPUTS_DIR / "test_volatility_forecasts.csv"
    config.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    forecasts_df.to_csv(forecasts_path)
    print(f"[Pipeline] Saved daily test volatility forecasts -> {forecasts_path}")

    # 4. Evaluate forecast accuracy (RMSE and QLIKE)
    eval_df = evaluate_forecasts(test_df["log_return"], forecasts_df)
    print("\n--- Out-of-Sample Volatility Forecast Evaluation ---")
    print(eval_df.to_string(index=False))

    # 5. Forecast plots
    plot_returns(df, cutoff_date=cutoff_date, ticker=ticker)
    plot_forecast_vs_realized(test_df["log_return"], forecasts_df, ticker=ticker)
    plot_model_comparison(eval_df, ticker=ticker)

    # 6. Volatility-targeting strategy backtest
    backtest_df, curves = run_backtests(test_df["simple_return"], forecasts_df)
    print(f"\n--- Volatility-Targeting Strategy Backtest (Net of {config.TRANSACTION_COST_BPS} bps Costs) ---")
    formatted_bt = backtest_df.copy()
    for col in ["Annualized_Return", "Annualized_Vol", "Max_Drawdown"]:
        formatted_bt[col] = formatted_bt[col].map(lambda x: f"{x:.2%}")
    formatted_bt["Sharpe_Ratio"] = formatted_bt["Sharpe_Ratio"].map(lambda x: f"{x:.3f}")
    formatted_bt["Annualized_Turnover"] = formatted_bt["Annualized_Turnover"].map(lambda x: f"{x:.2f}x")
    formatted_bt["Avg_Leverage"] = formatted_bt["Avg_Leverage"].map(lambda x: f"{x:.2f}x")
    print(formatted_bt.to_string(index=False))

    # 7. Backtest plots
    plot_backtest_curves(curves, ticker=ticker)

    print("\nPipeline complete! Artifacts saved to data/ and outputs/.")


if __name__ == "__main__":
    main()
