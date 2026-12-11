"""
Data downloading, cleaning, diagnostic checks, and train/test splitting.
"""

from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

import config


def sanitize_ticker(ticker: str) -> str:
    """Convert a Yahoo Finance ticker like '^NSEI' into a safe filename token 'NSEI'."""
    return ticker.replace("^", "").replace("/", "_").strip()


def _extract_price_series(raw_df: pd.DataFrame, ticker: str) -> pd.Series:
    """
    Extract the Adjusted Close series cleanly, handling both flat and MultiIndex
    columns returned by newer versions of yfinance.
    """
    df = raw_df.copy()

    # yfinance >= 0.2.40 may return MultiIndex columns like ('Adj Close', '^NSEI')
    if isinstance(df.columns, pd.MultiIndex):
        if ticker in df.columns.get_level_values(-1):
            df = df.xs(ticker, axis=1, level=-1)
        else:
            df.columns = df.columns.get_level_values(0)

    if "Adj Close" in df.columns:
        price = df["Adj Close"]
    elif "Close" in df.columns:
        price = df["Close"]
    else:
        raise KeyError(f"Neither 'Adj Close' nor 'Close' found in columns: {list(df.columns)}")

    return pd.to_numeric(price, errors="coerce")


def download_data(
    ticker: str = config.TICKER,
    start_date: str = config.START_DATE,
    end_date: str | None = config.END_DATE,
    data_dir: Path = config.DATA_DIR,
) -> pd.DataFrame:
    """
    Download daily OHLCV data from Yahoo Finance and save the raw CSV to /data.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    token = sanitize_ticker(ticker)
    raw_path = data_dir / f"raw_{token}.csv"

    print(f"[Data] Downloading {ticker} from {start_date} to {end_date or 'latest'}...")
    raw_df = yf.download(
        ticker,
        start=start_date,
        end=end_date,
        auto_adjust=False,
        progress=False,
    )

    if raw_df.empty:
        raise ValueError(f"No data returned by yfinance for ticker '{ticker}'.")

    raw_df.index = pd.to_datetime(raw_df.index)
    raw_df.index.name = "Date"
    raw_df.to_csv(raw_path)
    print(f"[Data] Saved raw data ({len(raw_df)} rows) -> {raw_path}")
    return raw_df


def clean_and_prepare_data(
    raw_df: pd.DataFrame,
    ticker: str = config.TICKER,
    data_dir: Path = config.DATA_DIR,
) -> pd.DataFrame:
    """
    Clean raw price data, run gap/outlier diagnostics, compute log & simple returns,
    and save the cleaned dataset to /data.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    token = sanitize_ticker(ticker)
    clean_path = data_dir / f"clean_{token}.csv"

    price = _extract_price_series(raw_df, ticker)
    df = pd.DataFrame({"adj_close": price})
    df.index = pd.to_datetime(df.index)
    df.index.name = "Date"

    # Sort chronologically and drop duplicate dates or missing/invalid prices
    initial_rows = len(df)
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="first")]
    df = df.dropna(subset=["adj_close"])
    df = df[df["adj_close"] > 0]
    dropped = initial_rows - len(df)
    print(f"[Data] Dropped {dropped} missing/duplicate/non-positive rows. Remaining: {len(df)} rows.")

    # Check for unusually large calendar gaps (e.g., > 5 calendar days)
    date_diffs = df.index.to_series().diff().dt.days
    large_gaps = date_diffs[date_diffs > config.GAP_DAYS_THRESHOLD]
    print(
        f"[Data] Calendar gap check (> {config.GAP_DAYS_THRESHOLD} days): "
        f"{len(large_gaps)} gaps found (max gap = {int(date_diffs.max()) if not date_diffs.dropna().empty else 0} days)."
    )

    # Compute daily log returns (for modeling) and simple returns (for portfolio P&L)
    df["log_return"] = np.log(df["adj_close"] / df["adj_close"].shift(1))
    df["simple_return"] = df["adj_close"].pct_change()
    df = df.dropna(subset=["log_return", "simple_return"]).copy()
    df["squared_return"] = df["log_return"] ** 2

    # Outlier diagnostic: flag |z-score| > threshold, but KEEP real market crashes
    ret_mean = df["log_return"].mean()
    ret_std = df["log_return"].std()
    z_scores = (df["log_return"] - ret_mean) / ret_std
    outliers = df[z_scores.abs() > config.OUTLIER_Z_THRESHOLD]
    print(
        f"[Data] Outlier check (|z| > {config.OUTLIER_Z_THRESHOLD}): "
        f"{len(outliers)} extreme return days detected (kept intentionally for honest volatility modeling)."
    )
    if not outliers.empty:
        worst_day = outliers["log_return"].abs().idxmax()
        print(
            f"       Largest move: {worst_day.strftime('%Y-%m-%d')} "
            f"(log return = {outliers.loc[worst_day, 'log_return']:.4f})"
        )

    df.to_csv(clean_path)
    print(f"[Data] Saved cleaned data ({len(df)} rows) -> {clean_path}")
    return df


def split_train_test(
    df: pd.DataFrame,
    test_years: int = config.TEST_YEARS,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    """
    Split the cleaned dataset chronologically into train and test periods.
    The last `test_years` of data form the strictly out-of-sample test set.
    """
    end_date = df.index.max()
    cutoff_date = end_date - pd.DateOffset(years=test_years)

    train_df = df[df.index < cutoff_date].copy()
    test_df = df[df.index >= cutoff_date].copy()

    if train_df.empty or test_df.empty:
        raise ValueError("Train or test split is empty. Check date range and TEST_YEARS.")

    print(
        f"[Data] Train/Test split at {cutoff_date.strftime('%Y-%m-%d')}: "
        f"Train = {len(train_df)} days ({train_df.index.min().date()} to {train_df.index.max().date()}), "
        f"Test = {len(test_df)} days ({test_df.index.min().date()} to {test_df.index.max().date()})"
    )
    return train_df, test_df, cutoff_date


def load_or_download_clean_data(
    ticker: str = config.TICKER,
    start_date: str = config.START_DATE,
    end_date: str | None = config.END_DATE,
    data_dir: Path = config.DATA_DIR,
) -> pd.DataFrame:
    """Convenience wrapper to download raw data and return the cleaned DataFrame."""
    raw_df = download_data(ticker=ticker, start_date=start_date, end_date=end_date, data_dir=data_dir)
    return clean_and_prepare_data(raw_df=raw_df, ticker=ticker, data_dir=data_dir)
