"""PyTorch Surface Forecaster Architectures (LSTM, GRU, Transformer).

All forecasters implement a standardized interface:
Input shape:  [batch_size, lookback, 8 * 15] (where 8*15 = 120)
Output shape: [batch_size, 8 * 15] (predicted next surface)
"""

import math
from abc import ABC, abstractmethod
from typing import Tuple
import torch
import torch.nn as nn

DEFAULT_INPUT_DIM = 8 * 15  # 120 points on canonical grid (8 expiries x 15 log-moneyness)


class BaseForecaster(nn.Module, ABC):
    """Abstract base class for volatility surface sequence forecasters."""

    def __init__(self, input_dim: int = DEFAULT_INPUT_DIM, output_dim: int = DEFAULT_INPUT_DIM):
        super().__init__()
        self.input_dim = input_dim
        self.output_dim = output_dim

    @abstractmethod
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass.

        Parameters
        ----------
        x : torch.Tensor
            Tensor of shape [batch, lookback, input_dim].

        Returns
        -------
        torch.Tensor
            Forecast surface of shape [batch, output_dim].
        """
        pass

    def predict_mc_dropout(
        self, x: torch.Tensor, num_samples: int = 20
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """Generate predictions using Monte Carlo Dropout to quantify epistemic uncertainty.

        Forces dropout layers into training mode while keeping the rest of the model in eval mode.

        Parameters
        ----------
        x : torch.Tensor
            Input tensor [batch, lookback, input_dim].
        num_samples : int, default=20
            Number of forward passes with active dropout.

        Returns
        -------
        Tuple[torch.Tensor, torch.Tensor]
            mean_prediction: [batch, output_dim]
            variance_prediction: [batch, output_dim]
        """
        was_training = self.training
        self.eval()

        # Enable dropout layers specifically
        for m in self.modules():
            if isinstance(m, (nn.Dropout, nn.Dropout1d, nn.Dropout2d)):
                m.train()

        samples = []
        with torch.no_grad():
            for _ in range(num_samples):
                out = self.forward(x)
                samples.append(out.unsqueeze(0))

        # Stack into [num_samples, batch, output_dim]
        stacked = torch.cat(samples, dim=0)
        mean_pred = torch.mean(stacked, dim=0)
        var_pred = torch.var(stacked, dim=0, unbiased=True)

        if was_training:
            self.train()
        else:
            self.eval()

        return mean_pred, var_pred


class LSTMForecaster(BaseForecaster):
    """2-Layer LSTM Forecaster with residual connection and dropout."""

    def __init__(
        self,
        input_dim: int = DEFAULT_INPUT_DIM,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
    ):
        super().__init__(input_dim=input_dim, output_dim=input_dim)
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.dropout = nn.Dropout(dropout)
        self.fc = nn.Linear(hidden_dim, self.output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [batch, lookback, input_dim]
        lstm_out, _ = self.lstm(x)  # [batch, lookback, hidden_dim]
        last_hidden = lstm_out[:, -1, :]  # [batch, hidden_dim]
        out = self.fc(self.dropout(last_hidden))
        return out


class GRUForecaster(BaseForecaster):
    """2-Layer GRU Forecaster with dropout."""

    def __init__(
        self,
        input_dim: int = DEFAULT_INPUT_DIM,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
    ):
        super().__init__(input_dim=input_dim, output_dim=input_dim)
        self.gru = nn.GRU(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.dropout = nn.Dropout(dropout)
        self.fc = nn.Linear(hidden_dim, self.output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        gru_out, _ = self.gru(x)
        last_hidden = gru_out[:, -1, :]
        out = self.fc(self.dropout(last_hidden))
        return out


class PositionalEncoding(nn.Module):
    """Sinusoidal Positional Encoding for sequence representations."""

    def __init__(self, d_model: int, max_len: int = 100, dropout: float = 0.1):
        super().__init__()
        self.dropout = nn.Dropout(p=dropout)

        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(
            torch.arange(0, d_model, 2).float() * (-math.log(10000.0) / d_model)
        )
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0)  # [1, max_len, d_model]
        self.register_buffer("pe", pe)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [batch, seq_len, d_model]
        seq_len = x.size(1)
        x = x + self.pe[:, :seq_len]
        return self.dropout(x)


class TransformerForecaster(BaseForecaster):
    """2-Layer Transformer Encoder Forecaster with positional encoding."""

    def __init__(
        self,
        input_dim: int = DEFAULT_INPUT_DIM,
        d_model: int = 64,
        nhead: int = 4,
        num_layers: int = 2,
        dim_feedforward: int = 128,
        dropout: float = 0.15,
    ):
        super().__init__(input_dim=input_dim, output_dim=input_dim)
        self.in_proj = nn.Linear(input_dim, d_model)
        self.pos_encoder = PositionalEncoding(d_model=d_model, dropout=dropout)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            dropout=dropout,
            batch_first=True,
            activation="gelu",
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.dropout = nn.Dropout(dropout)
        self.out_proj = nn.Linear(d_model, self.output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [batch, lookback, input_dim]
        h = self.in_proj(x)
        h = self.pos_encoder(h)
        enc_out = self.transformer(h)  # [batch, lookback, d_model]
        last_token = enc_out[:, -1, :]
        out = self.out_proj(self.dropout(last_token))
        return out


def build_model(name: str, **kwargs) -> BaseForecaster:
    """Factory creating surface forecaster by architecture name.

    Parameters
    ----------
    name : str
        Model architecture: 'lstm', 'gru', 'transformer'.
        Hooks provided for 'cnn-lstm', 'conv3d', 'autoencoder'.

    Returns
    -------
    BaseForecaster
        Initialized neural forecaster model.
    """
    model_name = name.lower().replace("-", "_")
    if model_name == "lstm":
        return LSTMForecaster(**kwargs)
    elif model_name == "gru":
        return GRUForecaster(**kwargs)
    elif model_name == "transformer":
        return TransformerForecaster(**kwargs)
    elif model_name in ("cnn_lstm", "cnnlstm"):
        raise NotImplementedError(
            "CNN-LSTM forecaster architecture is planned for future phases and not yet implemented."
        )
    elif model_name in ("conv3d", "conv_3d"):
        raise NotImplementedError(
            "Conv3D forecaster architecture is planned for future phases and not yet implemented."
        )
    elif model_name in ("autoencoder", "ae"):
        raise NotImplementedError(
            "Autoencoder forecaster architecture is planned for future phases and not yet implemented."
        )
    else:
        raise ValueError(
            f"Unknown model architecture '{name}'. Supported architectures: ['lstm', 'gru', 'transformer']."
        )
