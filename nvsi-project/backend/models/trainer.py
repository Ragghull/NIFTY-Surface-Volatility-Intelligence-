"""Active Learning Trainer and Surface Sequence Dataset.

Features:
- Time-ordered sliding window dataset with strict zero-leakage split
- Physics-informed loss: Huber + grid smoothness penalty along expiry & strike axes
- Active learning loop: warmup -> score windows (error + MC dropout + shock) ->
  WeightedRandomSampler training with 20% uniform floor -> re-score
- Identical compute budget uniform training baseline
- Performance logging: RMSE, MAE, shock-period RMSE, DB metric & prediction storage
"""

from dataclasses import dataclass, asdict
from datetime import datetime
import json
import os
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler

from config import DEFAULT_DB_URL, CANONICAL_SURFACE_SHAPE
from database.session import get_session
from database.models import SurfaceModel, PredictionModel, MetricModel
from models.lstm import BaseForecaster, build_model


class SurfaceSmoothnessLoss(nn.Module):
    """Huber loss combined with grid smoothness regularization on the (8 x 15) surface."""

    def __init__(
        self,
        huber_delta: float = 0.01,
        lambda_smooth: float = 0.05,
        grid_shape: Tuple[int, int] = CANONICAL_SURFACE_SHAPE,
    ):
        super().__init__()
        self.huber_delta = huber_delta
        self.lambda_smooth = lambda_smooth
        self.grid_shape = grid_shape  # (8, 15)

    def forward(self, pred: torch.Tensor, target: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Compute composite loss.

        pred: [B, 120]
        target: [B, 120]
        """
        # 1. Huber loss
        huber = F.huber_loss(pred, target, delta=self.huber_delta)

        # 2. Reshape to [B, num_expiries, num_moneyness]
        b = pred.size(0)
        grid = pred.view(b, self.grid_shape[0], self.grid_shape[1])

        # Second difference along expiry axis (T axis, dimension 1)
        # d^2 / dT^2
        d2_t = grid[:, 2:, :] - 2.0 * grid[:, 1:-1, :] + grid[:, :-2, :]
        smooth_t = torch.mean(d2_t ** 2)

        # Second difference along log-moneyness axis (k axis, dimension 2)
        # d^2 / dk^2
        d2_k = grid[:, :, 2:] - 2.0 * grid[:, :, 1:-1] + grid[:, :, :-2]
        smooth_k = torch.mean(d2_k ** 2)

        smoothness_penalty = smooth_t + smooth_k
        total_loss = huber + self.lambda_smooth * smoothness_penalty

        return total_loss, huber, smoothness_penalty


class SurfaceSequenceDataset(Dataset):
    """Sliding-window sequence dataset for surface forecasting."""

    def __init__(
        self,
        surfaces: np.ndarray,
        shock_flags: np.ndarray,
        timestamps: List[datetime],
        lookback: int = 12,
        mean: Optional[float] = None,
        std: Optional[float] = None,
    ):
        self.lookback = lookback
        self.num_samples = len(surfaces) - lookback
        self.timestamps = timestamps[lookback:]

        # Normalization
        if mean is None:
            self.mean = float(np.mean(surfaces))
            self.std = float(np.std(surfaces)) if float(np.std(surfaces)) > 1e-6 else 1.0
        else:
            self.mean = mean
            self.std = std

        norm_surfaces = (surfaces - self.mean) / self.std

        # Construct windows
        self.x_list = []
        self.y_list = []
        self.shock_list = []
        self.vol_change_list = []

        for i in range(self.num_samples):
            # Input sequence [lookback, 120]
            x_win = norm_surfaces[i : i + lookback]
            # Next surface target [120]
            y_win = norm_surfaces[i + lookback]
            shock = bool(shock_flags[i + lookback])

            # Absolute ATM vol change from last input surface to target
            last_atm = surfaces[i + lookback - 1].reshape(8, 15)[:, 7].mean()
            target_atm = surfaces[i + lookback].reshape(8, 15)[:, 7].mean()
            vol_change = abs(target_atm - last_atm)

            self.x_list.append(x_win)
            self.y_list.append(y_win)
            self.shock_list.append(shock)
            self.vol_change_list.append(vol_change)

        self.x = torch.tensor(np.array(self.x_list), dtype=torch.float32)
        self.y = torch.tensor(np.array(self.y_list), dtype=torch.float32)
        self.shocks = np.array(self.shock_list, dtype=bool)
        self.vol_changes = np.array(self.vol_change_list, dtype=np.float32)

    def __len__(self) -> int:
        return self.num_samples

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, torch.Tensor, int]:
        return self.x[idx], self.y[idx], idx


@dataclass
class RoundMetrics:
    """Metrics recorded for each training round/epoch."""

    round_idx: int
    train_loss: float
    val_rmse: float
    val_mae: float
    shock_rmse: float
    mean_active_score: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SurfaceTrainer:
    """Trainer orchestrating active learning and uniform training of surface forecasters."""

    def __init__(
        self,
        model_name: str = "lstm",
        symbol: str = "NIFTY",
        lookback: int = 12,
        val_split: float = 0.20,
        db_url: str = DEFAULT_DB_URL,
        device: Optional[str] = None,
        source: Optional[str] = "synthetic",
    ):
        self.model_name = model_name
        self.symbol = symbol
        self.lookback = lookback
        self.val_split = val_split
        self.db_url = db_url
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.source = source

        # Load DB surfaces
        self.train_dataset, self.val_dataset = self._load_data()
        self.criterion = SurfaceSmoothnessLoss().to(self.device)

    def _load_data(self) -> Tuple[SurfaceSequenceDataset, SurfaceSequenceDataset]:
        """Load surfaces from DB and perform strict chronological train/val split."""
        with get_session(self.db_url) as session:
            query = session.query(SurfaceModel).filter(SurfaceModel.symbol == self.symbol)
            if self.source:
                query = query.filter(SurfaceModel.source == self.source)
            records = query.order_by(SurfaceModel.timestamp.asc()).all()
            if len(records) <= self.lookback + 5:
                raise ValueError(
                    f"Insufficient surface records in DB ({len(records)}) for symbol {self.symbol} (source='{self.source}'). "
                    f"Need at least {self.lookback + 6} records."
                )
            surfaces = np.array([np.array(r.get_grid(), dtype=np.float32).ravel() for r in records])
            shock_flags = np.array([bool(r.shock_flag) for r in records], dtype=bool)
            timestamps = [r.timestamp for r in records]

        # Chronological split index (no leakage)
        total_windows = len(surfaces) - self.lookback
        train_len = int((1.0 - self.val_split) * total_windows)
        split_idx = train_len + self.lookback

        train_surfaces = surfaces[:split_idx]
        train_shocks = shock_flags[:split_idx]
        train_timestamps = timestamps[:split_idx]

        val_surfaces = surfaces[train_len:]
        val_shocks = shock_flags[train_len:]
        val_timestamps = timestamps[train_len:]

        # Fit normalizer on training set only!
        train_dataset = SurfaceSequenceDataset(
            train_surfaces, train_shocks, train_timestamps, lookback=self.lookback
        )
        val_dataset = SurfaceSequenceDataset(
            val_surfaces,
            val_shocks,
            val_timestamps,
            lookback=self.lookback,
            mean=train_dataset.mean,
            std=train_dataset.std,
        )

        return train_dataset, val_dataset

    def _score_windows(self, model: BaseForecaster) -> np.ndarray:
        """Compute active learning acquisition scores for all training windows."""
        model.eval()
        loader = DataLoader(self.train_dataset, batch_size=32, shuffle=False)

        pred_errors = []
        mc_variances = []

        with torch.no_grad():
            for x_batch, y_batch, _ in loader:
                x_b = x_batch.to(self.device)
                y_b = y_batch.to(self.device)

                # MC-dropout predictions
                mean_p, var_p = model.predict_mc_dropout(x_b, num_samples=10)

                err = torch.mean((mean_p - y_b) ** 2, dim=-1).cpu().numpy()
                var_mean = torch.mean(var_p, dim=-1).cpu().numpy()

                pred_errors.extend(err)
                mc_variances.extend(var_mean)

        err_arr = np.array(pred_errors, dtype=np.float32)
        var_arr = np.array(mc_variances, dtype=np.float32)
        shocks = self.train_dataset.shocks.astype(np.float32)
        vol_changes = self.train_dataset.vol_changes

        # Normalize components into [0, 1]
        norm_err = (err_arr - err_arr.min()) / (err_arr.max() - err_arr.min() + 1e-8)
        norm_var = (var_arr - var_arr.min()) / (var_arr.max() - var_arr.min() + 1e-8)
        norm_vc = (vol_changes - vol_changes.min()) / (vol_changes.max() - vol_changes.min() + 1e-8)

        # Composite score: Prediction Error (40%) + MC Uncertainty (35%) + Shock/Vol Event (25%)
        scores = 0.40 * norm_err + 0.35 * norm_var + 0.25 * (1.5 * shocks + 0.5 * norm_vc) + 1e-4
        return scores

    def _compute_sampling_weights(self, scores: np.ndarray, alpha: float = 1.0) -> np.ndarray:
        """Calculate sampling probabilities with power alpha and 20% uniform floor."""
        weights = scores ** alpha
        prob_active = weights / np.sum(weights)
        n = len(scores)
        # Mix with 20% uniform floor
        final_probs = 0.80 * prob_active + 0.20 * (1.0 / n)
        return final_probs

    def evaluate(self, model: BaseForecaster) -> Tuple[float, float, float]:
        """Evaluate model on validation set: val_rmse, val_mae, shock_rmse."""
        model.eval()
        loader = DataLoader(self.val_dataset, batch_size=32, shuffle=False)

        all_preds = []
        all_targets = []

        with torch.no_grad():
            for x_b, y_b, _ in loader:
                x_b = x_b.to(self.device)
                p = model(x_b).cpu().numpy()
                all_preds.append(p)
                all_targets.append(y_b.numpy())

        preds = np.concatenate(all_preds, axis=0) * self.train_dataset.std + self.train_dataset.mean
        targets = np.concatenate(all_targets, axis=0) * self.train_dataset.std + self.train_dataset.mean

        diff = preds - targets
        val_rmse = float(np.sqrt(np.mean(diff ** 2)))
        val_mae = float(np.mean(np.abs(diff)))

        # Shock periods evaluation
        val_shocks = self.val_dataset.shocks
        if np.any(val_shocks):
            shock_diff = diff[val_shocks]
            shock_rmse = float(np.sqrt(np.mean(shock_diff ** 2)))
        else:
            # Fallback to top 20% largest volatility change windows
            top_threshold = np.percentile(self.val_dataset.vol_changes, 80)
            high_vol_mask = self.val_dataset.vol_changes >= top_threshold
            shock_diff = diff[high_vol_mask]
            shock_rmse = float(np.sqrt(np.mean(shock_diff ** 2)))

        return val_rmse, val_mae, shock_rmse

    def train(
        self,
        mode: str = "active",
        warmup_epochs: int = 4,
        rounds: int = 4,
        epochs_per_round: int = 3,
        batch_size: int = 16,
        lr: float = 1e-3,
    ) -> List[RoundMetrics]:
        """Train model in active or uniform mode.

        Active: warmup -> score -> WeightedRandomSampler rounds -> rescore.
        Uniform: same total gradient steps using uniform sampling.
        """
        model = build_model(self.model_name).to(self.device)
        optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)

        metrics_history: List[RoundMetrics] = []
        total_rounds = rounds
        mode = mode.lower()

        print(f"\n[Trainer] Starting {mode.upper()} training for {self.model_name.upper()} on {self.symbol}...")
        print(f"  Train windows: {len(self.train_dataset)}, Val windows: {len(self.val_dataset)}")

        # 1. Warm-up Phase
        model.train()
        uniform_loader = DataLoader(self.train_dataset, batch_size=batch_size, shuffle=True)
        warmup_loss = 0.0

        for epoch in range(warmup_epochs):
            running_loss = 0.0
            for x_b, y_b, _ in uniform_loader:
                x_b, y_b = x_b.to(self.device), y_b.to(self.device)
                optimizer.zero_grad()
                pred = model(x_b)
                loss, _, _ = self.criterion(pred, y_b)
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
                running_loss += loss.item()
            warmup_loss = running_loss / max(len(uniform_loader), 1)

        val_rmse, val_mae, shock_rmse = self.evaluate(model)
        warmup_metric = RoundMetrics(
            round_idx=0,
            train_loss=warmup_loss,
            val_rmse=val_rmse,
            val_mae=val_mae,
            shock_rmse=shock_rmse,
            mean_active_score=0.5,
        )
        metrics_history.append(warmup_metric)
        print(
            f"  [Warmup] Loss: {warmup_loss:.4f} | Val RMSE: {val_rmse:.5f} | "
            f"Val MAE: {val_mae:.5f} | Shock RMSE: {shock_rmse:.5f}"
        )

        # 2. Main Training Loop (Rounds)
        for r_idx in range(1, total_rounds + 1):
            if mode == "active":
                # Compute active learning window scores
                scores = self._score_windows(model)
                weights = self._compute_sampling_weights(scores)
                sampler = WeightedRandomSampler(
                    weights=weights,
                    num_samples=len(self.train_dataset),
                    replacement=True,
                )
                round_loader = DataLoader(self.train_dataset, batch_size=batch_size, sampler=sampler)
                mean_score = float(np.mean(scores))
            else:
                # Uniform baseline
                round_loader = DataLoader(self.train_dataset, batch_size=batch_size, shuffle=True)
                mean_score = 0.0

            model.train()
            round_loss = 0.0
            for _ in range(epochs_per_round):
                for x_b, y_b, _ in round_loader:
                    x_b, y_b = x_b.to(self.device), y_b.to(self.device)
                    optimizer.zero_grad()
                    pred = model(x_b)
                    loss, _, _ = self.criterion(pred, y_b)
                    loss.backward()
                    nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                    optimizer.step()
                    round_loss += loss.item()

            avg_round_loss = round_loss / (epochs_per_round * len(round_loader))
            val_rmse, val_mae, shock_rmse = self.evaluate(model)

            rm = RoundMetrics(
                round_idx=r_idx,
                train_loss=avg_round_loss,
                val_rmse=val_rmse,
                val_mae=val_mae,
                shock_rmse=shock_rmse,
                mean_active_score=mean_score,
            )
            metrics_history.append(rm)
            print(
                f"  [Round {r_idx}/{total_rounds}] Loss: {avg_round_loss:.4f} | Val RMSE: {val_rmse:.5f} | "
                f"Val MAE: {val_mae:.5f} | Shock RMSE: {shock_rmse:.5f}"
            )

        # 3. Persistence: Checkpoint & DB Logs
        os.makedirs("checkpoints", exist_ok=True)
        ckpt_path = os.path.join("checkpoints", f"{self.symbol}_{self.model_name}_{mode}.pt")
        torch.save(
            {
                "model_state": model.state_dict(),
                "model_name": self.model_name,
                "symbol": self.symbol,
                "lookback": self.lookback,
                "mean": self.train_dataset.mean,
                "std": self.train_dataset.std,
                "final_val_rmse": val_rmse,
                "metrics_history": [m.to_dict() for m in metrics_history],
            },
            ckpt_path,
        )

        self._save_to_db(model, mode, metrics_history)
        print(f"  Checkpoint saved to {ckpt_path}")
        return metrics_history

    def _save_to_db(
        self, model: BaseForecaster, mode: str, metrics_history: List[RoundMetrics]
    ) -> None:
        """Save model metrics and test predictions to SQLite DB."""
        final_metric = metrics_history[-1]
        with get_session(self.db_url) as session:
            # 1. Log metrics record
            db_metric = MetricModel(
                timestamp=datetime.now(),
                metric_name=f"{self.symbol}_{self.model_name}_{mode}_metrics",
                metric_value=final_metric.val_rmse,
                source=self.source,
                metadata_json=json.dumps([m.to_dict() for m in metrics_history]),
            )
            session.add(db_metric)

            # 2. Store sample validation predictions
            model.eval()
            x_val, y_val, _ = self.val_dataset[-1]
            with torch.no_grad():
                pred_norm = model(x_val.unsqueeze(0).to(self.device)).cpu().numpy()[0]
                pred_real = pred_norm * self.train_dataset.std + self.train_dataset.mean
                pred_grid = pred_real.reshape(8, 15).tolist()

            prediction_record = PredictionModel(
                surface_id=None,
                timestamp=datetime.now(),
                symbol=self.symbol,
                horizon="1h",
                predicted_grid=json.dumps(pred_grid),
                model_name=f"{self.model_name}_{mode}",
            )
            session.add(prediction_record)
