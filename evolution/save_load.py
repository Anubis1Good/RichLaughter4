"""evolution.save_load — сохранение и загрузка нейросетей (порт _old_ai_ref/utils.py).

Чекпоинт .pth содержит: state_dict, архитектуру (input_dim/hidden_layers/output_dim +
LSTM-параметры), имя класса модели и metadata (в т.ч. конфиг признаков FeatureConfig).
Рядом пишется <имя>_info.json с человекочитаемым описанием — конфиг уезжает вместе с весами.
"""

import json
import os
from time import time
from typing import Optional

import torch

from evolution.nn_models import LSTM_MODEL_KWARGS, NN_CLASSES


def _model_kwargs(model) -> dict:
    """Архитектурные kwargs модели для чекпоинта (для LSTM — параметры последовательности)."""
    if model.__class__.__name__ in ('NLSNN1_LSTM',):
        return {k: getattr(model, k) for k in LSTM_MODEL_KWARGS if hasattr(model, k)}
    return {}


def save_neural_weights(model, filepath: str, metadata: Optional[dict] = None) -> str:
    """Сохраняет веса нейросети с архитектурой и metadata (порт save_neural_weights)."""
    dirpath = os.path.dirname(filepath)
    if dirpath:
        os.makedirs(dirpath, exist_ok=True)

    payload = {
        'state_dict': model.state_dict(),
        'input_dim': model.input_dim,
        'hidden_layers': model.hidden_layers,
        'output_dim': model.output_dim,
        'model_class': model.__class__.__name__,
        'model_kwargs': _model_kwargs(model),
        'metadata': metadata or {},
    }
    torch.save(payload, filepath)

    info = {
        'filepath': filepath,
        'architecture': {
            'model_class': model.__class__.__name__,
            'input_dim': model.input_dim,
            'hidden_layers': model.hidden_layers,
            'output_dim': model.output_dim,
            'model_kwargs': payload['model_kwargs'],
            'total_params': sum(p.numel() for p in model.parameters()),
        },
        'metadata': metadata or {},
        'timestamp': str(int(time())),
    }
    info_filepath = filepath.replace('.pth', '_info.json')
    with open(info_filepath, 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=2, ensure_ascii=False, default=str)

    return filepath


def load_neural_weights(filepath: str, ModelCls=None, device: str = 'cpu'):
    """Загружает нейросеть из чекпоинта (порт load_neural_weights).

    ModelCls можно не передавать — класс берётся из чекпоинта ('model_class').
    Возвращает (model, metadata). Модель переводится в eval() — детерминированный инференс.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f'Файл не найден: {filepath}')

    checkpoint = torch.load(filepath, map_location=device, weights_only=False)

    if ModelCls is None:
        ModelCls = NN_CLASSES[checkpoint['model_class']]

    kwargs = checkpoint.get('model_kwargs', {}) or {}
    model = ModelCls(
        input_dim=checkpoint['input_dim'],
        hidden_layers=checkpoint['hidden_layers'],
        output_dim=checkpoint['output_dim'],
        **kwargs,
    )
    model.load_state_dict(checkpoint['state_dict'])
    model.to(device)
    model.eval()

    return model, checkpoint.get('metadata', {})


def generate_neural_filename(model, hidden_layers, base_path: str = 'evolution/saved_models',
                             prefix: str = 'evo') -> str:
    """Имя файла с классом модели и архитектурой (порт generate_neural_filename).

    Пример: evolution/saved_models/evo_NLSNN1_64-32_1736251234.pth
    """
    layers_str = '-'.join(str(h) for h in hidden_layers)
    timestamp = str(int(time()))
    os.makedirs(base_path, exist_ok=True)
    return os.path.join(base_path, f'{prefix}_{model.__class__.__name__}_{layers_str}_{timestamp}.pth')
