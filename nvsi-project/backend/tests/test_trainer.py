"""Unit tests for dataset no-leakage, custom physics-loss gradients, and active sampling."""

from datetime import datetime, timedelta
import numpy as np
import pytest
import torch
from torch.utils.data import WeightedRandomSampler

from models.trainer import SurfaceSequenceDataset, SurfaceSmoothnessLoss, SurfaceTrainer


def test_dataset_no_leakage():
    """Verify chronological sliding windows guarantee zero leakage between train and val."""
    n_surfaces = 50
    lookback = 12
    dim = 120

    base_time = datetime(2025, 1, 1, 9, 30)
    timestamps = [base_time + timedelta(hours=i) for i in range(n_surfaces)]
    surfaces = np.arange(n_surfaces * dim, dtype=np.float32).reshape(n_surfaces, dim)
    shock_flags = np.array([i % 15 == 0 for i in range(n_surfaces)], dtype=bool)

    val_split = 0.20
    total_windows = n_surfaces - lookback
    train_len = int((1.0 - val_split) * total_windows)
    split_idx = train_len + lookback

    train_ds = SurfaceSequenceDataset(
        surfaces[:split_idx],
        shock_flags[:split_idx],
        timestamps[:split_idx],
        lookback=lookback,
    )
    val_ds = SurfaceSequenceDataset(
        surfaces[train_len:],
        shock_flags[train_len:],
        timestamps[train_len:],
        lookback=lookback,
        mean=train_ds.mean,
        std=train_ds.std,
    )

    # 1. Timestamps ordering check
    last_train_target_ts = train_ds.timestamps[-1]
    first_val_target_ts = val_ds.timestamps[0]
    assert last_train_target_ts <= first_val_target_ts

    # 2. Normalization check: val_ds MUST use train_ds mean and std
    assert val_ds.mean == train_ds.mean
    assert val_ds.std == train_ds.std

    # 3. Shape check
    assert len(train_ds) == train_len
    x_samp, y_samp, _ = train_ds[0]
    assert x_samp.shape == (lookback, dim)
    assert y_samp.shape == (dim,)


def test_loss_shape_and_gradients():
    """Verify SurfaceSmoothnessLoss computes scalar loss and backward gradients."""
    criterion = SurfaceSmoothnessLoss(huber_delta=0.01, lambda_smooth=0.05)
    batch_size = 4
    dim = 120

    pred = torch.randn(batch_size, dim, requires_grad=True)
    target = torch.randn(batch_size, dim)

    total_loss, huber, smoothness = criterion(pred, target)

    assert total_loss.dim() == 0  # scalar
    assert total_loss.item() > 0.0
    assert huber.item() > 0.0
    assert smoothness.item() > 0.0

    # Backpropagation gradient test
    total_loss.backward()
    assert pred.grad is not None
    assert pred.grad.shape == pred.shape
    assert torch.all(torch.isfinite(pred.grad))


def test_active_sampler_favors_high_score_windows():
    """Verify that WeightedRandomSampler with 20% uniform floor statistically
    favors high-scoring shock/error windows over low-scoring windows.
    """
    n_windows = 20
    # Window 0..14 low score, Window 15..19 high score (e.g., shocks)
    scores = np.full(n_windows, 0.1, dtype=np.float32)
    scores[15:] = 1.0  # High score windows

    weights = scores ** 1.5
    prob_active = weights / np.sum(weights)
    # 20% uniform floor mixture
    final_probs = 0.80 * prob_active + 0.20 * (1.0 / n_windows)

    sampler = WeightedRandomSampler(
        weights=final_probs, num_samples=10000, replacement=True
    )
    sampled_indices = list(sampler)

    # Count samples in high-score group vs low-score group
    high_score_samples = sum(1 for idx in sampled_indices if idx >= 15)
    low_score_samples = sum(1 for idx in sampled_indices if idx < 15)

    freq_high = high_score_samples / 5  # per high-score window
    freq_low = low_score_samples / 15   # per low-score window

    # High score windows must be sampled significantly more often
    assert freq_high > 3.0 * freq_low, (
        f"Active sampler did not properly favor high score windows: {freq_high} vs {freq_low}"
    )
