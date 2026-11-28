"""evolution.nn_models — порт нейросетей из старого проекта.

Источники: `_old_ai_ref/linear_models.py` (NLSNN1) и `_old_ai_ref/lstm_models.py` (NLSNN1_LSTM).
Выход сети — логиты по 5 действиям (evolution.features.EVOLUTION_ACTIONS):
    0 -> None, 1 -> 'open_long', 2 -> 'open_short', 3 -> 'close_long', 4 -> 'close_short'
"""

from typing import List, Tuple, Union

import torch
import torch.nn as nn
import torch.nn.functional as F


class NLSNN1(nn.Module):
    """MLP с настраиваемой архитектурой (порт NLSNN1 из _old_ai_ref/linear_models.py).

    Вход: [batch_size, input_dim], выход: [batch_size, output_dim].
    """

    def __init__(self, input_dim: int, hidden_layers: List[int] = (64, 32), output_dim: int = 5):
        super().__init__()
        self.input_dim = int(input_dim)
        self.hidden_layers = [int(h) for h in hidden_layers]
        self.output_dim = int(output_dim)

        layers = []
        prev_dim = self.input_dim
        for hidden_dim in self.hidden_layers:
            layers.append(nn.Linear(prev_dim, hidden_dim))
            layers.append(nn.ReLU())
            prev_dim = hidden_dim
        layers.append(nn.Linear(prev_dim, self.output_dim))
        self.network = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.network(x)

    @torch.no_grad()
    def predict_probs(self, x: torch.Tensor, use_softmax: bool = True) -> torch.Tensor:
        """Вероятности действий. Вход [batch, input_dim] или [input_dim]."""
        logits = self.forward(x)
        if logits.dim() == 1:
            logits = logits.unsqueeze(0)
        return F.softmax(logits, dim=-1) if use_softmax else logits

    @torch.no_grad()
    def predict_action(self, x: torch.Tensor, use_softmax: bool = True) -> Tuple[int, torch.Tensor]:
        """Индекс действия и вероятности (порт predict_action из старого проекта)."""
        probs = self.predict_probs(x, use_softmax)
        action = int(torch.argmax(probs, dim=-1).item())
        return action, probs.squeeze(0)


class NLSNN1_LSTM(nn.Module):
    """LSTM для последовательности баров (порт NLSNN1_LSTM из _old_ai_ref/lstm_models.py).

    Вход: [batch_size, sequence_length, input_dim]. hidden_layers оставлен для совместимости
    со старым кодом: если он задан, то hidden_dim = hidden_layers[0], num_layers = len(hidden_layers).
    """

    def __init__(self, input_dim: int = 5, hidden_layers: List[int] = None,
                 hidden_dim: int = 64, num_layers: int = 2, sequence_length: int = 20,
                 output_dim: int = 5, dropout: float = 0.2, use_attention: bool = True,
                 bidirectional: bool = False):
        super().__init__()

        if hidden_layers is not None and len(hidden_layers) > 0:
            hidden_dim = hidden_layers[0]
            num_layers = max(1, len(hidden_layers))

        self.input_dim = int(input_dim)
        self.hidden_dim = int(hidden_dim)
        self.num_layers = int(num_layers)
        self.sequence_length = int(sequence_length)
        self.output_dim = int(output_dim)
        self.use_attention = bool(use_attention)
        self.bidirectional = bool(bidirectional)

        self.lstm = nn.LSTM(
            input_size=self.input_dim,
            hidden_size=self.hidden_dim,
            num_layers=self.num_layers,
            batch_first=True,
            dropout=dropout if self.num_layers > 1 else 0,
            bidirectional=self.bidirectional,
        )

        if self.use_attention:
            self.attention = nn.MultiheadAttention(
                embed_dim=self.hidden_dim * (2 if self.bidirectional else 1),
                num_heads=max(1, min(4, self.hidden_dim)),
                batch_first=True,
                dropout=dropout,
            )

        lstm_output_dim = self.hidden_dim * (2 if self.bidirectional else 1)
        self.fc_layers = nn.Sequential(
            nn.Linear(lstm_output_dim, self.hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(self.hidden_dim, self.hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(self.hidden_dim // 2, self.output_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Вход: [batch_size, sequence_length, input_dim], выход: [batch_size, output_dim]."""
        lstm_out, (hidden, cell) = self.lstm(x)

        if self.use_attention:
            attn_out, _ = self.attention(lstm_out, lstm_out, lstm_out)
            last_output = attn_out[:, -1, :]
        elif self.bidirectional:
            last_output = torch.cat([hidden[-2], hidden[-1]], dim=1)
        else:
            last_output = hidden[-1]

        return self.fc_layers(last_output)

    @torch.no_grad()
    def predict_probs(self, x: torch.Tensor, use_softmax: bool = True) -> torch.Tensor:
        logits = self.forward(x)
        if logits.dim() == 1:
            logits = logits.unsqueeze(0)
        return F.softmax(logits, dim=-1) if use_softmax else logits

    @torch.no_grad()
    def predict_action(self, x: torch.Tensor, use_softmax: bool = True) -> Tuple[int, torch.Tensor]:
        probs = self.predict_probs(x, use_softmax)
        action = int(torch.argmax(probs, dim=-1).item())
        return action, probs.squeeze(0)


NN_CLASSES = {
    'NLSNN1': NLSNN1,
    'NLSNN1_LSTM': NLSNN1_LSTM,
}

LSTM_MODEL_KWARGS = ('hidden_dim', 'num_layers', 'sequence_length', 'use_attention', 'bidirectional')


def is_lstm_model(model_or_class) -> bool:
    """Проверка класса модели на LSTM/GRU (порт _is_lstm_model из Evolutionist4)."""
    cls = model_or_class if isinstance(model_or_class, type) else type(model_or_class)
    return 'LSTM' in cls.__name__ or 'GRU' in cls.__name__


def build_model(nn_class: Union[str, type], input_dim: int, hidden_layers=(64, 32),
                output_dim: int = 5, hidden_dim: int = 64, num_layers: int = 2,
                sequence_length: int = 20, use_attention: bool = True,
                bidirectional: bool = False) -> nn.Module:
    """Создание модели по имени/классу. Для LSTM параметры последовательности берутся из аргументов."""
    if isinstance(nn_class, str):
        nn_class = NN_CLASSES[nn_class]
    if is_lstm_model(nn_class):
        return nn_class(
            input_dim=input_dim,
            hidden_layers=None,  # чтобы не перебивать hidden_dim/num_layers (совместимость со старым кодом)
            hidden_dim=hidden_dim,
            num_layers=num_layers,
            sequence_length=sequence_length,
            output_dim=output_dim,
            use_attention=use_attention,
            bidirectional=bidirectional,
        )
    return nn_class(input_dim=input_dim, hidden_layers=list(hidden_layers), output_dim=output_dim)


@torch.no_grad()
def transfer_weights(src: nn.Module, dst: nn.Module):
    """Перенос весов src -> dst (для мутации структуры).

    Тензоры одинаковой формы копируются целиком; при разной форме переносится
    перекрывающаяся часть (первые n элементов), сохраняя часть выученной структуры.
    """
    for p_src, p_dst in zip(src.parameters(), dst.parameters()):
        if p_src.shape == p_dst.shape:
            p_dst.data.copy_(p_src.data)
        else:
            n = min(p_src.numel(), p_dst.numel())
            p_dst.data.flatten()[:n] = p_src.data.flatten()[:n]
