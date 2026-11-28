"""Walk-Forward Evaluation Script on Real Bhavcopy Surfaces.

Implements:
- 3 expanding-window folds, strictly time-ordered, zero leakage.
- Baselines: (1) Naive Persistence (t-1), (2) Rolling Mean (last 5 surfaces).
- Forecasters: LSTM, GRU, Transformer (lookbacks 10 and 5, hidden=64, dropout=0.2).
- Training modes: Uniform vs Active Learning (with identical gradient-step budgets).
- Part C: Synthetic Pretraining + Fine-tuning.
- Test evaluation: Overall RMSE, std across folds, and Shock-day RMSE (if >= 5 shock days).
- Persists all results to DB metrics table with source='bhavcopy'.
"""

from datetime import datetime
import json
import sqlite3
from typing import Dict, List, Tuple
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, WeightedRandomSampler

from config import DEFAULT_DB_URL, CANONICAL_SURFACE_SHAPE
from database.session import get_session
from database.models import MetricModel, SurfaceModel
from models.lstm import build_model, BaseForecaster
from models.trainer import SurfaceSmoothnessLoss, SurfaceSequenceDataset


def create_sliding_windows(
    surfaces: np.ndarray,
    shocks: np.ndarray,
    lookback: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Create (X, y, shock) sliding windows.
    X: [N - lookback, lookback, 120]
    y: [N - lookback, 120]
    shocks: [N - lookback]
    """
    n = len(surfaces)
    num_samples = n - lookback
    x_list = [surfaces[i : i + lookback] for i in range(num_samples)]
    y_list = [surfaces[i + lookback] for i in range(num_samples)]
    shock_list = [shocks[i + lookback] for i in range(num_samples)]
    return np.array(x_list, dtype=np.float32), np.array(y_list, dtype=np.float32), np.array(shock_list, dtype=bool)


def train_single_model(
    model: BaseForecaster,
    train_x: np.ndarray,
    train_y: np.ndarray,
    train_shocks: np.ndarray,
    mode: str = "uniform",
    epochs: int = 15,
    batch_size: int = 16,
    lr: float = 1e-3,
    device: str = "cpu",
) -> BaseForecaster:
    """Train a model with uniform or active learning under identical step budgets."""
    dev = torch.device(device)
    model = model.to(dev)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    criterion = SurfaceSmoothnessLoss().to(dev)

    num_samples = len(train_x)
    tx = torch.tensor(train_x, dtype=torch.float32)
    ty = torch.tensor(train_y, dtype=torch.float32)

    total_steps = (num_samples // batch_size + 1) * epochs

    if mode == "uniform":
        ds = torch.utils.data.TensorDataset(tx, ty)
        loader = DataLoader(ds, batch_size=batch_size, shuffle=True)
        model.train()
        step = 0
        while step < total_steps:
            for bx, by in loader:
                bx, by = bx.to(dev), by.to(dev)
                optimizer.zero_grad()
                pred = model(bx)
                loss, _, _ = criterion(pred, by)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                step += 1
                if step >= total_steps:
                    break
    elif mode == "active":
        # Active learning loop: score windows by error + uncertainty + shock
        rounds = 3
        steps_per_round = total_steps // rounds
        step = 0

        for r in range(rounds):
            model.eval()
            with torch.no_grad():
                preds = model(tx.to(dev)).cpu().numpy()
                errs = np.mean((preds - train_y) ** 2, axis=1)
                # Normalized error score [0, 1]
                e_norm = (errs - errs.min()) / (errs.max() - errs.min() + 1e-6)
                # Shock bonus: 0.5 if shock
                s_bonus = train_shocks.astype(np.float32) * 0.5
                scores = e_norm + s_bonus + 0.2  # 0.2 uniform floor
                weights = scores / np.sum(scores)

            sampler = WeightedRandomSampler(weights, num_samples=num_samples, replacement=True)
            ds = torch.utils.data.TensorDataset(tx, ty)
            loader = DataLoader(ds, batch_size=batch_size, sampler=sampler)

            model.train()
            round_steps = 0
            while round_steps < steps_per_round:
                for bx, by in loader:
                    bx, by = bx.to(dev), by.to(dev)
                    optimizer.zero_grad()
                    pred = model(bx)
                    loss, _, _ = criterion(pred, by)
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
                    step += 1
                    round_steps += 1
                    if round_steps >= steps_per_round or step >= total_steps:
                        break

    return model


def evaluate_predictions(
    preds: np.ndarray,
    targets: np.ndarray,
    shocks: np.ndarray,
) -> Tuple[float, float, float]:
    """Compute overall RMSE, MAE, and shock RMSE."""
    rmse = float(np.sqrt(np.mean((preds - targets) ** 2)))
    mae = float(np.mean(np.abs(preds - targets)))
    if np.sum(shocks) >= 5:
        shock_rmse = float(np.sqrt(np.mean((preds[shocks] - targets[shocks]) ** 2)))
    else:
        shock_rmse = float("nan")
    return rmse, mae, shock_rmse


def run_walk_forward(lookback: int = 10, db_url: str = DEFAULT_DB_URL):
    """Execute complete walk-forward evaluation across folds."""
    with get_session(db_url) as session:
        records = (
            session.query(SurfaceModel)
            .filter(SurfaceModel.symbol == "NIFTY", SurfaceModel.source == "bhavcopy")
            .order_by(SurfaceModel.timestamp.asc())
            .all()
        )
        bhav_surfaces = np.array([np.array(r.get_grid(), dtype=np.float32).ravel() for r in records])
        bhav_shocks = np.array([bool(r.shock_flag) for r in records], dtype=bool)

        synth_records = (
            session.query(SurfaceModel)
            .filter(SurfaceModel.symbol == "NIFTY", SurfaceModel.source == "synthetic")
            .order_by(SurfaceModel.timestamp.asc())
            .all()
        )
        synth_surfaces = np.array([np.array(r.get_grid(), dtype=np.float32).ravel() for r in synth_records])
        synth_shocks = np.array([bool(r.shock_flag) for r in synth_records], dtype=bool)

    # 3 expanding window folds
    folds = [
        (0, 120, 120, 160),
        (0, 160, 160, 200),
        (0, 200, 200, 240),
    ]

    models_to_test = ["lstm", "gru", "transformer"]
    modes_to_test = ["uniform", "active"]

    # Storage for results across folds
    results: Dict[str, Dict[str, List[float]]] = {}

    def get_key(m_name: str, mode_name: str) -> str:
        return f"{m_name}_{mode_name}"

    # Initialize baselines and neural trackers
    results["Baseline_Persistence"] = {"rmse": [], "shock_rmse": []}
    results["Baseline_Rolling5"] = {"rmse": [], "shock_rmse": []}

    for m in models_to_test:
        for mode in modes_to_test:
            results[get_key(m, mode)] = {"rmse": [], "shock_rmse": []}
        results[get_key(m, "pretrain_finetune")] = {"rmse": [], "shock_rmse": []}

    # Pretrain on synthetic data if available
    synth_x, synth_y, synth_sh = create_sliding_windows(synth_surfaces, synth_shocks, lookback)
    synth_mean = float(np.mean(synth_x))
    synth_std = float(np.std(synth_x)) if float(np.std(synth_x)) > 1e-5 else 1.0
    synth_x_norm = (synth_x - synth_mean) / synth_std
    synth_y_norm = (synth_y - synth_mean) / synth_std

    for fold_idx, (tr_s, tr_e, te_s, te_e) in enumerate(folds):
        train_raw = bhav_surfaces[tr_s:tr_e]
        train_sh = bhav_shocks[tr_s:tr_e]

        # Normalization fit strictly on train fold
        mean = float(np.mean(train_raw))
        std = float(np.std(train_raw)) if float(np.std(train_raw)) > 1e-5 else 1.0

        tr_x, tr_y, tr_s_win = create_sliding_windows(train_raw, train_sh, lookback)
        tr_x_norm = (tr_x - mean) / std
        tr_y_norm = (tr_y - mean) / std

        # Test windows: to predict at t in [te_s, te_e), lookback comes from bhav_surfaces[t - lookback : t]
        te_x_list = [bhav_surfaces[t - lookback : t] for t in range(te_s, te_e)]
        te_y_list = [bhav_surfaces[t] for t in range(te_s, te_e)]
        te_sh_list = [bhav_shocks[t] for t in range(te_s, te_e)]

        te_x = np.array(te_x_list, dtype=np.float32)
        te_y = np.array(te_y_list, dtype=np.float32)
        te_sh = np.array(te_sh_list, dtype=bool)

        te_x_norm = (te_x - mean) / std

        # 1. Baseline 1: Naive Persistence (last day = te_x[:, -1, :])
        pred_persist = te_x[:, -1, :]
        p_rmse, _, p_shock = evaluate_predictions(pred_persist, te_y, te_sh)
        results["Baseline_Persistence"]["rmse"].append(p_rmse)
        results["Baseline_Persistence"]["shock_rmse"].append(p_shock)

        # 2. Baseline 2: Rolling 5 mean
        pred_roll5 = np.mean(te_x[:, -5:, :], axis=1)
        r_rmse, _, r_shock = evaluate_predictions(pred_roll5, te_y, te_sh)
        results["Baseline_Rolling5"]["rmse"].append(r_rmse)
        results["Baseline_Rolling5"]["shock_rmse"].append(r_shock)

        # 3. Train Neural Forecasters
        for m_name in models_to_test:
            for mode in modes_to_test:
                torch.manual_seed(42 + fold_idx)
                if m_name in ("lstm", "gru"):
                    net = build_model(m_name, hidden_dim=64, num_layers=2, dropout=0.2)
                else:
                    net = build_model(m_name, d_model=64, nhead=4, num_layers=2, dropout=0.2)

                trained_net = train_single_model(
                    net,
                    tr_x_norm,
                    tr_y_norm,
                    tr_s_win,
                    mode=mode,
                    epochs=20,
                    batch_size=16,
                    lr=1e-3,
                )

                trained_net.eval()
                with torch.no_grad():
                    pred_norm = trained_net(torch.tensor(te_x_norm, dtype=torch.float32)).numpy()
                    pred_real = pred_norm * std + mean

                rmse_val, _, shock_val = evaluate_predictions(pred_real, te_y, te_sh)
                results[get_key(m_name, mode)]["rmse"].append(rmse_val)
                results[get_key(m_name, mode)]["shock_rmse"].append(shock_val)

            # Part C: Pretrained on synthetic + fine-tuned
            torch.manual_seed(42 + fold_idx)
            if m_name in ("lstm", "gru"):
                pre_net = build_model(m_name, hidden_dim=64, num_layers=2, dropout=0.2)
            else:
                pre_net = build_model(m_name, d_model=64, nhead=4, num_layers=2, dropout=0.2)

            # Pretrain on synthetic
            pre_net = train_single_model(
                pre_net,
                synth_x_norm,
                synth_y_norm,
                synth_sh,
                mode="uniform",
                epochs=15,
                batch_size=16,
                lr=1e-3,
            )
            # Fine-tune on bhavcopy fold with lower LR
            pre_net = train_single_model(
                pre_net,
                tr_x_norm,
                tr_y_norm,
                tr_s_win,
                mode="uniform",
                epochs=10,
                batch_size=16,
                lr=3e-4,
            )
            pre_net.eval()
            with torch.no_grad():
                pred_norm = pre_net(torch.tensor(te_x_norm, dtype=torch.float32)).numpy()
                pred_real = pred_norm * std + mean

            c_rmse, _, c_shock = evaluate_predictions(pred_real, te_y, te_sh)
            results[get_key(m_name, "pretrain_finetune")]["rmse"].append(c_rmse)
            results[get_key(m_name, "pretrain_finetune")]["shock_rmse"].append(c_shock)

    # Save summary to DB metrics table
    with get_session(db_url) as session:
        for key, res in results.items():
            mean_rmse = float(np.mean(res["rmse"]))
            std_rmse = float(np.std(res["rmse"]))
            mean_shock = float(np.nanmean(res["shock_rmse"]))

            metric_entry = MetricModel(
                timestamp=datetime.now(),
                metric_name=f"NIFTY_wf_{key}_lb{lookback}",
                metric_value=mean_rmse,
                source="bhavcopy",
                metadata_json=json.dumps({
                    "lookback": lookback,
                    "mean_rmse": mean_rmse,
                    "std_rmse": std_rmse,
                    "fold_rmses": res["rmse"],
                    "shock_rmse": mean_shock,
                    "fold_shock_rmses": [float(x) for x in res["shock_rmse"]],
                }),
            )
            session.add(metric_entry)

    return results


if __name__ == "__main__":
    print("Running Walk-Forward Evaluation with Lookback=10...")
    res10 = run_walk_forward(lookback=10)
    print("\nRunning Walk-Forward Evaluation with Lookback=5...")
    res5 = run_walk_forward(lookback=5)

    print("\n================== RESULTS SUMMARY (LOOKBACK 10) ==================")
    print(f"{'Model / Baseline':<32} {'Mode':<22} {'Mean RMSE':<12} {'Std RMSE':<12} {'Shock RMSE':<12}")
    print("-" * 92)
    for k, v in res10.items():
        parts = k.split("_", 1)
        m_name = parts[0]
        mode = parts[1] if len(parts) > 1 else "-"
        m_rmse = np.mean(v["rmse"])
        s_rmse = np.std(v["rmse"])
        sh_rmse = np.nanmean(v["shock_rmse"])
        print(f"{m_name:<32} {mode:<22} {m_rmse:<12.5f} {s_rmse:<12.5f} {sh_rmse:<12.5f}")

    print("\n================== RESULTS SUMMARY (LOOKBACK 5) ==================")
    print(f"{'Model / Baseline':<32} {'Mode':<22} {'Mean RMSE':<12} {'Std RMSE':<12} {'Shock RMSE':<12}")
    print("-" * 92)
    for k, v in res5.items():
        parts = k.split("_", 1)
        m_name = parts[0]
        mode = parts[1] if len(parts) > 1 else "-"
        m_rmse = np.mean(v["rmse"])
        s_rmse = np.std(v["rmse"])
        sh_rmse = np.nanmean(v["shock_rmse"])
        print(f"{m_name:<32} {mode:<22} {m_rmse:<12.5f} {s_rmse:<12.5f} {sh_rmse:<12.5f}")
