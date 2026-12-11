# Volatility Forecasting & Signal Backtesting Framework

A modular, beginner-friendly quantitative finance project that forecasts daily equity-index volatility strictly out-of-sample and tests a causal volatility-targeting portfolio overlay against Buy & Hold.

---

## Project Overview

Financial volatility is time-varying and clusters in regimes: turbulent days tend to follow turbulent days, and calm days tend to follow calm days. This project builds an end-to-end pipeline to:

1. Download and clean 10+ years of daily index prices (`^NSEI` NIFTY 50 by default, or `^GSPC` S&P 500 via config/CLI).
2. Verify volatility clustering statistically using a Ljung-Box test on squared returns.
3. Generate strictly out-of-sample 1-step-ahead volatility forecasts using **Rolling 21-day Realized Volatility**, **EWMA ($\lambda = 0.94$)**, and **Expanding-Window GARCH(1,1)**.
4. Evaluate forecast accuracy on a 2-year held-out test set using **RMSE** and **QLIKE**.
5. Backtest a **volatility-targeting strategy** (`position_size = target_vol / forecast_vol`, capped at 2.0x leverage, with 5 bps transaction costs) against **Buy & Hold**.

---

## Project Structure

```text
volatility-forecasting/
├── config.py               # Central hyperparameters, paths, and ticker settings
├── main.py                 # End-to-end CLI pipeline runner
├── walkthrough.ipynb       # Step-by-step interactive Jupyter notebook
├── requirements.txt        # Python dependencies
├── .gitignore
├── data/                   # Saved raw and cleaned CSV datasets
├── outputs/                # Evaluation CSVs and diagnostic plots
├── tests/
│   └── test_pipeline.py    # Unit tests (no look-ahead bias, metrics, backtest math)
└── src/
    ├── __init__.py
    ├── data.py             # yfinance download, cleaning, gap/outlier checks, split
    ├── models.py           # Rolling 21d, EWMA, expanding GARCH(1,1), Ljung-Box test
    ├── evaluate.py         # RMSE, QLIKE, evaluation CSV, forecast plots
    └── backtest.py         # Volatility-targeting backtest, metrics, equity/DD plots
```

---

## Data Source

- **Source:** Yahoo Finance via `yfinance` (`auto_adjust=False`, using `Adj Close`).
- **Default Ticker:** `^NSEI` (NIFTY 50 Index). Optional second ticker `^GSPC` (S&P 500) configured in `config.py`.
- **Sample Range (pinned reproducible run):** `2014-01-01` to `2026-12-10` (exclusive; last trading bar `2026-12-09`, 3,178 raw trading days; 3,177 daily return observations). Set `END_DATE = None` in `config.py` to fetch up to the latest trading day.
- **Cleaning & Diagnostics:**
  - Dropped 0 missing/duplicate/non-positive price rows.
  - Checked for calendar gaps $> 5$ days: 1 gap found (max gap = 6 calendar days).
  - Checked for extreme outliers ($|z| > 5.0$): 12 extreme return days detected (largest move: `2020-03-23`, log return `-0.1390`). Extreme market days are **intentionally retained** so volatility models see real crisis dynamics.
- **Train / Test Split:** Chronological split at `2024-12-09` reserving the final 2 years strictly out-of-sample:
  - **Train:** 2,682 days (`2014-01-03` to `2024-12-06`)
  - **Test:** 495 days (`2024-12-09` to `2026-12-09`)

---

## Methodology

### 1. Diagnostics
A Ljung-Box test (`statsmodels`) on squared training log returns ($r_t^2$, lag = 10) produced $\text{stat} = 1637.30$ ($p \approx 0.0$), confirming strong volatility clustering (ARCH effects).

### 2. Strictly Out-of-Sample Volatility Models (Zero Look-Ahead Bias)
Every forecast $\hat{\sigma}_{t|t-1}$ for day $t$ uses **only** returns up to day $t - 1$:

- **Baseline — Rolling 21-Day Realized Volatility:** Sample standard deviation of the previous 21 daily log returns, explicitly shifted by 1 day (`.shift(1)`).
- **EWMA ($\lambda = 0.94$):** RiskMetrics recursive variance update:
  $$h_t = \lambda h_{t-1} + (1 - \lambda) r_{t-1}^2$$
- **Expanding GARCH(1,1):** Estimated via `arch` on percentage-scaled log returns (`* 100`) using strictly past returns `returns[:t]`. Parameters $(\mu, \omega, \alpha, \beta)$ are re-estimated every 5 trading days on the expanding history, and the conditional variance filter is updated daily via `model.fix(params)` on intermediate days.

### 3. Forecast Evaluation
Because true daily latent variance is unobserved, squared daily log returns ($r_t^2$) serve as the variance proxy. Models are scored on forecasted variance $h_t = \hat{\sigma}_t^2$ vs. $v_t = r_t^2$:

- **RMSE:** $\sqrt{\frac{1}{N}\sum_{t=1}^N (h_t - v_t)^2}$
- **QLIKE:** $\frac{1}{N}\sum_{t=1}^N \left(\frac{v_t}{h_t} - \ln\frac{v_t}{h_t} - 1\right)$ (lower is better; asymmetric loss that penalizes under-predicting volatility spikes).

### 4. Volatility-Targeting Backtest
Using simple daily returns $R_t = P_t / P_{t-1} - 1$ and the previous day's annualized volatility forecast $\hat{\sigma}_{\text{ann}, t} = \hat{\sigma}_{t|t-1}\sqrt{252}$:
$$w_t = \min\left(\frac{0.12}{\hat{\sigma}_{\text{ann}, t}},\ 2.0\right)$$
Daily transaction costs of **5 bps** (`0.0005`) are deducted on daily turnover $|w_t - w_{t-1}|$.

---

## How to Run

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Run the full pipeline (default ticker `^NSEI`):**
   ```bash
   python main.py
   ```
   To run with the optional second ticker (`^GSPC`) or any custom Yahoo Finance symbol:
   ```bash
   python main.py --alt
   python main.py --ticker ^GSPC
   ```
3. **Explore interactively:**
   ```bash
   jupyter notebook walkthrough.ipynb
   ```
4. **Run unit tests (no-lookahead & metric verification):**
   ```bash
   pytest -v
   ```

---

## Actual Results (`^NSEI`, Out-of-Sample `2024-12-09` to `2026-12-09`)

Final expanding GARCH(1,1) parameters on percentage returns: $\omega = 0.0260$, $\alpha_1 = 0.0994$, $\beta_1 = 0.8740$ ($\alpha_1 + \beta_1 = 0.9734$).

### Volatility Forecast Evaluation (`outputs/model_evaluation.csv`)

| Model | Variance RMSE | QLIKE | Mean Forecast Ann. Vol |
| :--- | :---: | :---: | :---: |
| **GARCH(1,1)** | **0.000139** | **1.4210** | 13.49% |
| **EWMA_0.94** | 0.000141 | 1.4392 | 12.70% |
| **Rolling_21d** | 0.000142 | 1.4551 | 12.52% |

### Volatility-Targeting Strategy Backtest (`outputs/backtest_results.csv`)

Settings: Target Annualized Vol = `12%`, Max Leverage = `2.0x`, Transaction Cost = `5 bps`, Risk-Free Rate = `0%`.

| Strategy | Annualized Return | Annualized Vol | Sharpe Ratio | Max Drawdown | Annualized Turnover | Avg Leverage |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Buy & Hold** | **2.59%** | 13.48% | **0.257** | **-15.56%** | 0.51x | 1.00x |
| **VolTarget (GARCH(1,1))** | -2.17% | **11.51%** | -0.133 | -17.88% | 10.27x | 0.95x |
| **VolTarget (EWMA_0.94)** | -2.57% | 12.56% | -0.145 | -20.51% | 8.40x | 1.04x |
| **VolTarget (Rolling_21d)** | -3.86% | 12.93% | -0.240 | -21.56% | 10.14x | 1.08x |

---

## Key Findings

1. **GARCH(1,1) outperforms EWMA and Rolling 21-day out-of-sample:** GARCH(1,1) achieved the lowest Variance RMSE (`0.000139`) and lowest QLIKE (`1.4210`), followed by EWMA (`0.000141` / `1.4392`) and the 21-day rolling baseline (`0.000142` / `1.4551`).
2. **Why GARCH beats Rolling & EWMA visually:** In `outputs/forecast_vs_realized_vol.png`, the 21-day rolling window exhibits a "ghosting" plateau effect for 21 days after a spike and drops too low in calm regimes. GARCH(1,1) captures mean reversion toward long-run variance ($\alpha_1 + \beta_1 = 0.9734$), preventing over-leveraging during brief quiet spells.
3. **Volatility targeting hit its risk goal, not higher returns:** `VolTarget (GARCH(1,1))` held realized portfolio volatility to `11.51%` (closest to the `12%` target and below Buy & Hold's `13.48%`). However, over this choppy, low-drift 2-year window (`Buy & Hold` returned only `2.59%` annualized), daily rebalancing generated ~`8.4x–10.3x` annualized turnover and did not improve Sharpe ratio or drawdown. Volatility targeting is a **risk-normalization overlay**, not an alpha generator—when volatility spikes and then rapidly mean-reverts, de-leveraging after a drop can reduce exposure during the rebound.

---

## Honest Limitations

- **Noisy squared-returns proxy:** Daily $r_t^2$ is an unbiased but very noisy estimator of true daily variance (for example, a large intraday swing that closes flat produces $r_t^2 \approx 0$). Ranking models with QLIKE helps because QLIKE is robust to conditionally unbiased variance noise, but absolute RMSE values remain dominated by proxy noise.
- **No intraday data:** Using 5-minute intraday returns to construct Realized Variance (RV) would provide a far cleaner ground-truth benchmark than daily close-to-close squared returns.
- **Simplified transaction cost & execution model:** We assume constant 5 bps one-way costs on daily close-to-close rebalancing, ignoring bid-ask spread widening during stress regimes, market impact, financing/margin costs when leverage $> 1.0\text{x}$, and cash yield when leverage $< 1.0\text{x}$. Additionally, daily rebalancing without a rebalance buffer (deadband) creates avoidable turnover (`~8–10x/yr`).
- **Regime dependence & symmetric GARCH:** Standard GARCH(1,1) treats positive and negative shocks identically ($\alpha_1 r_{t-1}^2$), ignoring the equity "leverage effect" (negative returns typically raise volatility more than positive returns of the same magnitude, as modeled by EGARCH or GJR-GARCH). Backtest outcomes also depend heavily on the specific 2-year market regime tested.
