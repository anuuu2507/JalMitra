"""
Central configuration file for the Volatility Forecasting & Signal Backtesting Framework.
All key parameters (ticker, dates, model hyperparameters, and backtest settings) live here
so experiments can be reproduced or modified from one place.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Project Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUTS_DIR = BASE_DIR / "outputs"

# ---------------------------------------------------------------------------
# Data Configuration
# ---------------------------------------------------------------------------
# Default ticker: NIFTY 50 ("^NSEI"). Optional second ticker: S&P 500 ("^GSPC").
TICKER = "^NSEI"
ALT_TICKER = "^GSPC"

# 10+ years of daily data
START_DATE = "2014-01-01"
END_DATE = "2026-12-10"  # Pinned for reproducible results; set to None to fetch latest available data

# Outlier threshold (in standard deviations) for diagnostic logging only
OUTLIER_Z_THRESHOLD = 5.0
# Calendar day gap threshold for missing-day diagnostic logging
GAP_DAYS_THRESHOLD = 5

# ---------------------------------------------------------------------------
# Train / Test Split
# ---------------------------------------------------------------------------
# Number of years at the end of the dataset reserved strictly for out-of-sample testing
TEST_YEARS = 2
TRADING_DAYS_PER_YEAR = 252

# ---------------------------------------------------------------------------
# Volatility Model Parameters
# ---------------------------------------------------------------------------
ROLLING_WINDOW = 21       # ~1 trading month of daily returns
EWMA_LAMBDA = 0.94        # Standard RiskMetrics daily decay factor
GARCH_P = 1
GARCH_Q = 1
# Re-fit GARCH(1,1) every N trading days during the test period (1 = daily, 21 = monthly).
# Set to 5 (weekly) or 1 (daily) for strict expanding-window out-of-sample forecasts.
GARCH_REFIT_FREQ = 5

# Small floor to prevent division by zero or log(0) in QLIKE when r_t == 0
VARIANCE_EPSILON = 1e-12

# ---------------------------------------------------------------------------
# Backtest Configuration
# ---------------------------------------------------------------------------
TARGET_ANNUAL_VOL = 0.12  # 12% annualized target portfolio volatility
MAX_LEVERAGE = 2.0        # Cap position weight at 2x
TRANSACTION_COST_BPS = 5  # 5 basis points (0.05%) per unit of turnover
RISK_FREE_RATE = 0.0      # Annualized risk-free rate used in Sharpe ratio
