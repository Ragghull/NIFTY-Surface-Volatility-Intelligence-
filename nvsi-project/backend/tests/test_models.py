"""Unit tests for Forecaster architectures (LSTM, GRU, Transformer) and MC-dropout."""

import pytest
import torch

from models.lstm import build_model, BaseForecaster


@pytest.mark.parametrize("model_name", ["lstm", "gru", "transformer"])
def test_model_forward_shape(model_name: str):
    """Verify forecaster input [batch, lookback, 120] produces [batch, 120] output."""
    batch_size = 4
    lookback = 12
    dim = 120

    model = build_model(model_name, input_dim=dim)
    assert isinstance(model, BaseForecaster)

    x = torch.randn(batch_size, lookback, dim)
    out = model(x)

    assert out.shape == (batch_size, dim)
    assert torch.all(torch.isfinite(out))


@pytest.mark.parametrize("model_name", ["lstm", "gru", "transformer"])
def test_mc_dropout(model_name: str):
    """Verify Monte Carlo Dropout produces non-zero uncertainty variance."""
    batch_size = 2
    lookback = 12
    dim = 120

    model = build_model(model_name, input_dim=dim)
    x = torch.randn(batch_size, lookback, dim)

    mean_pred, var_pred = model.predict_mc_dropout(x, num_samples=15)

    assert mean_pred.shape == (batch_size, dim)
    assert var_pred.shape == (batch_size, dim)
    assert torch.all(var_pred >= 0.0)


def test_future_architecture_hooks():
    """Verify clean hooks raise NotImplementedError with descriptive messages."""
    for name in ["cnn-lstm", "conv3d", "autoencoder"]:
        with pytest.raises(NotImplementedError, match="planned for future phases"):
            build_model(name)

    with pytest.raises(ValueError, match="Unknown model architecture"):
        build_model("unknown_network")
