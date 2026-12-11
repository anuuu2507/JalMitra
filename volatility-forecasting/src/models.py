"""
Volatility forecasting models:
1. Rolling-window realized volatility (baseline)
2. EWMA (Exponentially Weighted Moving Average, RiskMetrics lambda = 0.94)
3. Expanding-window GARCH(1,1) with strictly out-of-sample re-fitting
Plus a Ljung-Box diagnostic test for volatility clustering using statsmodels.
"""

import numpy as np
import pandas as pd
from arch import arch_model
from statsmodels.stats.diagnostic import acorr_ljungbox

import config


def check_volatility_clustering(train_returns: pd.Series, lags: int = 10) -> pd.DataFrame:
    """
    Run a Ljung-Box test on squared training returns to test for ARCH effects
    (volatility clustering). A very small p-value (< 0.05) confirms that large
    moves tend to be followed by large moves, motivating EWMA and GARCH.
    """
    lb_result = acorr_ljungbox(train_returns ** 2, lags=[lags], return_df=True)
    stat = float(lb_result["lb_stat"].iloc[0])
    pval = float(lb_result["lb_pvalue"].iloc[0])
    print(
        f"[Diagnostics] Ljung-Box test on squared train returns (lag={lags}): "
        f"stat={stat:.2f}, p-value={pval:.4e}"
    )
    return lb_result


def forecast_rolling_vol(
    returns: pd.Series,
    window: int = config.ROLLING_WINDOW,
) -> pd.Series:
    """
    Baseline 1-step-ahead daily volatility forecast using a rolling standard deviation.
    `.shift(1)` is mandatory so day t's forecast uses only returns up to day t-1.
    """
    vol = returns.rolling(window=window).std().shift(1)
    vol.name = f"Rolling_{window}d"
    return vol


def forecast_ewma_vol(
    returns: pd.Series,
    lam: float = config.EWMA_LAMBDA,
    init_window: int = config.ROLLING_WINDOW,
) -> pd.Series:
    """
    1-step-ahead daily volatility forecast using RiskMetrics EWMA:
        h_t = lambda * h_{t-1} + (1 - lambda) * r_{t-1}^2
    Initialized on the first `init_window` days of the training set.
    """
    ret_vals = returns.to_numpy(dtype=float)
    n = len(ret_vals)
    variances = np.full(n, np.nan, dtype=float)

    if n <= init_window:
        raise ValueError("Return series is shorter than init_window for EWMA.")

    # Seed variance at index `init_window` using the prior `init_window` training days
    variances[init_window] = np.var(ret_vals[:init_window], ddof=1)

    for t in range(init_window + 1, n):
        variances[t] = lam * variances[t - 1] + (1.0 - lam) * (ret_vals[t - 1] ** 2)

    vol = pd.Series(np.sqrt(variances), index=returns.index, name=f"EWMA_{lam:.2f}")
    return vol


def forecast_garch_expanding(
    returns: pd.Series,
    test_start_date: pd.Timestamp,
    p: int = config.GARCH_P,
    q: int = config.GARCH_Q,
    refit_freq: int = config.GARCH_REFIT_FREQ,
) -> tuple[pd.Series, pd.Series]:
    """
    Strictly out-of-sample 1-step-ahead GARCH(p,q) volatility forecasts on the test set.

    How look-ahead bias is avoided:
    - For test day at index `i`, the model only ever sees `returns.iloc[:i]` (up to i-1).
    - Every `refit_freq` days, we re-estimate (mu, omega, alpha, beta) on the expanding
      history up to i-1. On intermediate days, we keep those fitted parameters fixed and
      update the conditional variance filter using the latest observed return.
    - Returns are scaled by 100 during fitting for numerical stability, then divided by 100.
    """
    test_positions = np.where(returns.index >= test_start_date)[0]
    if len(test_positions) == 0:
        raise ValueError("No observations found on or after test_start_date.")

    # Scale to percentage returns (e.g., 1.25 instead of 0.0125) for arch optimizer stability
    scaled_returns = returns * 100.0
    forecasts = pd.Series(index=returns.index[test_positions], dtype=float, name=f"GARCH({p},{q})")

    last_params = None
    last_fit_result = None

    print(
        f"[Model] Running expanding GARCH({p},{q}) over {len(test_positions)} test days "
        f"(refit every {refit_freq} trading days)..."
    )

    for step, pos in enumerate(test_positions):
        # Strictly past data: indices 0 .. pos-1
        history = scaled_returns.iloc[:pos]

        if step % refit_freq == 0 or last_params is None:
            model = arch_model(
                history,
                vol="Garch",
                p=p,
                q=q,
                mean="Constant",
                dist="normal",
                rescale=False,
            )
            fit_res = model.fit(disp="off", show_warning=False)
            last_params = fit_res.params
            last_fit_result = fit_res
        else:
            # Filter new returns up to pos-1 with the most recent fitted parameters
            model = arch_model(
                history,
                vol="Garch",
                p=p,
                q=q,
                mean="Constant",
                dist="normal",
                rescale=False,
            )
            fit_res = model.fix(last_params)

        # 1-step-ahead conditional variance forecast for day `pos`
        one_step_var_pct2 = float(fit_res.forecast(horizon=1, reindex=False).variance.iloc[-1, 0])
        # Convert from (% return) back to decimal daily volatility
        forecasts.iloc[step] = np.sqrt(max(one_step_var_pct2, 0.0)) / 100.0

    final_params = last_fit_result.params
    persistence = float(final_params.get("alpha[1]", 0.0) + final_params.get("beta[1]", 0.0))
    print(
        "[Model] Final GARCH(1,1) params: "
        f"omega={final_params['omega']:.4f}, "
        f"alpha[1]={final_params['alpha[1]']:.4f}, "
        f"beta[1]={final_params['beta[1]']:.4f}, "
        f"persistence(alpha+beta)={persistence:.4f}"
    )

    return forecasts, final_params


def generate_all_forecasts(
    df: pd.DataFrame,
    test_start_date: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.Series]:
    """
    Generate aligned out-of-sample daily volatility forecasts for all three models
    over the test period.
    """
    returns = df["log_return"]

    rolling_vol = forecast_rolling_vol(returns, window=config.ROLLING_WINDOW)
    ewma_vol = forecast_ewma_vol(returns, lam=config.EWMA_LAMBDA, init_window=config.ROLLING_WINDOW)
    garch_vol, garch_params = forecast_garch_expanding(
        returns,
        test_start_date=test_start_date,
        p=config.GARCH_P,
        q=config.GARCH_Q,
        refit_freq=config.GARCH_REFIT_FREQ,
    )

    test_index = garch_vol.index
    forecasts_df = pd.DataFrame(
        {
            "Rolling_21d": rolling_vol.reindex(test_index),
            "EWMA_0.94": ewma_vol.reindex(test_index),
            "GARCH(1,1)": garch_vol,
        },
        index=test_index,
    )

    if forecasts_df.isna().any().any():
        raise ValueError("NaN values found in test volatility forecasts.")

    return forecasts_df, garch_params
