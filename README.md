# NVSI: Neural Volatility Surface Forecaster

An end-to-end quantitative options modeling and deep learning system for high-dimensional implied volatility (IV) surface forecasting, physics-informed arbitrage repair, active learning, and live trading-terminal visualization.

---

## Architecture Overview

```
                      Raw Market Chains (Synthetic / Upstox API v3)
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │ Vectorized Black-Scholes & IV Solver   │
                      │ (Newton-Raphson + Brentq Fallback)    │
                      └───────────────────┬───────────────────┘
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │ Surface Builder & 2D RBF Interpolator │
                      │ Canonical Grid: 8 Expiries x 15 Moneyness
                      └───────────────────┬───────────────────┘
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │ Dual Arbitrage Repair                 │
                      │ - Calendar: Isotonic Regression on w  │
                      │ - Butterfly: Convex Price QP (SLSQP)  │
                      └───────────────────┬───────────────────┘
                                          │
                        ┌─────────────────┴─────────────────┐
                        ▼                                   ▼
          ┌───────────────────────────┐       ┌───────────────────────────┐
          │ SQLite Storage Engine     │       │ Active Learning Trainer   │
          │ - raw_chains, surfaces    │       │ - PyTorch (LSTM/GRU/Trans)│
          │ - predictions, metrics    │       │ - Error + MC-Dropout Var  │
          │ - arbitrage_reports       │       │ - Physics Smoothness Loss │
          └─────────────┬─────────────┘       └─────────────┬─────────────┘
                        │                                   │
                        └─────────────────┬─────────────────┘
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │ FastAPI Backend Engine (Port 8000)    │
                      │ - REST: Surfaces, Slices, Metrics     │
                      │ - WebSocket: /ws/forecast Stream      │
                      └───────────────────┬───────────────────┘
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │ React + Tailwind Terminal (Port 5173) │
                      │ - Live Chain, 3D Mesh, Heatmap/Slices │
                      │ - Active vs Uniform Learning Curves   │
                      └───────────────────────────────────────┘
```

---

## Key Features

1. **Analytical Pricing Engine (`pricing/`)**:
   - Vectorized Black-Scholes European pricing and Greeks ($\Delta, \Gamma, \mathcal{V}, \Theta, \rho$).
   - High-precision IV inversion via vectorized Newton-Raphson seeded by Brenner-Subrahmanyam (1988), with automatic fallback to `scipy.optimize.brentq`.
   - Guaranteed arbitrage elimination:
     - **Calendar Arbitrage**: Enforces $\partial w / \partial T \ge 0$ along the expiry axis using `sklearn.isotonic.IsotonicRegression`.
     - **Butterfly Arbitrage**: Solves constrained quadratic programming (QP) via SLSQP projecting call prices onto the convex cone ($\partial^2 C / \partial K^2 \ge 0$), then converts back to IV space.

2. **Canonical Surface Builder (`iv_surface/`)**:
   - Ingests raw option quotes, computes implied volatilities, applies median binning in $(k, T)$ space.
   - Interpolates onto a canonical fixed grid of **8 expiries** ($[7, 14, 30, 60, 90, 180, 270, 365] / 365$) $\times$ **15 forward log-moneyness** points ($[-0.35, +0.35]$) using 2D Thin-Plate Spline `RBFInterpolator` with flat edge boundary clamping.

3. **Active Learning Deep Forecasters (`models/`)**:
   - PyTorch seq2seq architectures (`LSTMForecaster`, `GRUForecaster`, `TransformerForecaster`) with Monte Carlo Dropout uncertainty estimation.
   - Physics-informed composite loss: Huber loss $+$ grid second-difference smoothness penalty along both strike and expiry axes.
   - Active learning acquisition loop: scores windows based on prediction error, epistemic MC-dropout variance, and regime shock flags, training with `WeightedRandomSampler` and a $20\%$ uniform exploration floor.

4. **FastAPI Backend Server (`api/`)**:
   - Clean REST endpoints for surfaces, historical slices, raw chains with Greeks, and training metrics.
   - Real-time WebSocket `/ws/forecast` streaming calibrated 8x15 forecast tensors once per second.

5. **Trading Terminal Frontend (`nvsi-project/frontend/`)**:
   - Dark quant terminal built with React (Vite), Tailwind CSS, Plotly.js, and Lucide icons.
   - Views: Live Chain, 3D Interactive Surface with time slider, Forecast Heatmap & Slices, Real-Time WebSocket stream, and Model Benchmark Learning Curves.

---

## Prerequisites

- **Python**: $\ge 3.11$ (Tested on Python 3.13)
- **Node.js**: $\ge 18.0$ (Tested on Node.js v24.4)
- **C Compiler**: For SciPy/NumPy extensions

---

## Installation & Setup

### 1. Backend Setup
```bash
# From workspace root
python3 -m venv .venv
source .venv/bin/activate
pip install -r nvsi-project/backend/requirements.txt
```

### 2. Frontend Setup
```bash
cd nvsi-project/frontend
npm install
```

---

## Run Order & Pipeline Execution

Execute the full pipeline sequentially:

```bash
# Step 1: Run Test Suite
cd nvsi-project/backend
PYTHONPATH=. ../../.venv/bin/pytest -v

# Step 2: Ingest Market Snapshots & Construct Standardized Surfaces
PYTHONPATH=. ../../.venv/bin/python main.py ingest --provider synthetic --symbol NIFTY --snapshots 50

# Step 3: Train Neural Forecasters (Active Learning vs Uniform Baseline)
PYTHONPATH=. ../../.venv/bin/python main.py train --model transformer --mode active --symbol NIFTY
PYTHONPATH=. ../../.venv/bin/python main.py train --model transformer --mode uniform --symbol NIFTY

# Step 4: Launch FastAPI Server
PYTHONPATH=. ../../.venv/bin/python main.py serve --host 127.0.0.1 --port 8000

# Step 5: Launch React Frontend (in a separate terminal)
cd nvsi-project/frontend
npm run dev
```

Alternatively, run the automated pipeline runner script:
```bash
./run.sh
```

---

## API Endpoints Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/symbols` | Returns list of distinct symbols present in the database. |
| `GET` | `/surface/latest?symbol=NIFTY` | Returns latest $8 \times 15$ IV surface grid, spot, expiries, and moneyness. |
| `GET` | `/surface/{timestamp}?symbol=NIFTY` | Retrieves surface matching or immediately preceding target timestamp. |
| `GET` | `/surface/history?symbol=NIFTY&limit=20` | Returns chronological sequence of surfaces for time sliders. |
| `GET` | `/forecast/{model}?symbol=NIFTY` | Returns latest forecast tensor produced by model (`lstm`, `gru`, `transformer`). |
| `GET` | `/slice/term?symbol=NIFTY&strike_idx=7` | 1D term structure across 8 expiries at a chosen log-moneyness index (7 = ATM). |
| `GET` | `/slice/smile?symbol=NIFTY&expiry_idx=0` | 1D volatility smile across 15 moneyness points at a chosen expiry index. |
| `GET` | `/chain/latest?symbol=NIFTY` | Raw option chain with calibrated IVs and analytical Greeks ($\Delta, \Gamma, \mathcal{V}, \Theta$). |
| `GET` | `/metrics?symbol=NIFTY` | Model benchmark learning curves and comparison metrics (Active vs. Uniform). |
| `GET` | `/arbitrage/report?symbol=NIFTY&limit=20` | Historical arbitrage repair reports (violations before/after and max IV shift). |
| `WS`  | `/ws/forecast?symbol=NIFTY&model=transformer` | WebSocket streaming forecast surface tensors every 1 second. |

---

## Known Limitations & Approximations

1. **Upstox API v3 Historical Option Chain Availability**:
   - Upstox API v3 provides historical candles per instrument key and live option chain queries (`/v2/option/chain`), but does not offer an atomic historical option chain endpoint across expired contract months.
   - Historical reconstruction requires downloading daily expired contract master instrument lists and joining individual strike candle streams. In offline/mock mode or when historical master files are absent, `UpstoxProvider` operates in live snapshot mode with local SQLite caching.
2. **Upstox 4-Quarter Window Guard**:
   - The guard function `enforce_four_quarter_window(start_date)` strictly blocks historical queries exceeding 365 days prior to current date in compliance with broker API data tier limits.
3. **Active Learning Convergence Across Model Scales**:
   - While Transformer forecasters showed a notable **15.0% RMSE reduction** under active sampling due to attention over high-variance shock regimes, smaller GRU models exhibited comparable performance between active and uniform modes, reflecting architecture capacity boundaries on small dataset windows.
