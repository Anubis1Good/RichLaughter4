"""rl.state — пространство действий и сборка вектора состояния DQN-агента.

Замена дискретизации старого QEnv1 (булевы флаги GLTA -> 2^n состояний через
itertools.product): состояние непрерывное и строго каузальное.

Состав вектора (порядок фиксирован, одинаков в обучении и в бою):
    1. признаки evolution.features.FEATURES_BASE (rolling-индикаторы, округлены до 6 знаков);
    2. pos — текущая позиция агента sign(pos) из {-1, 0, +1} (если use_pos);
    3. delta_scaled — нереализованный результат в шагах цены (как его отдаёт
       CheckTETrader/CSTrader), нормированный clip(delta/delta_scale, -3, +3)
       (если use_delta). Каузально: open_price — из прошлого, цена — текущего бара.

Никакой дискретизации в бакеты — сеть получает непрерывный вектор.
"""

import numpy as np

from evolution.features import FEATURES_BASE, FEATURE_ROUND_DECIMALS, FeatureConfig

RL_ACTIONS = (None, 'open_long', 'open_short', 'close_all')
"""Индекс выхода сети -> действие BaseTE (порт 5 действий QEnv1, close_long/close_short
объединены в close_all: позиция в этой среде всегда {-1, 0, +1})."""

DELTA_SCALE_DEFAULT = 50.0
"""Масштаб нормировки нереализованной дельты (в шагах цены): 50 шагов -> ~1.0."""

DELTA_CLIP = 3.0


def rl_state_dim(cfg: FeatureConfig, use_pos: bool = True, use_delta: bool = True) -> int:
    return len(FEATURES_BASE) + int(use_pos) + int(use_delta)


def build_rl_state(base_features: np.ndarray, cfg: FeatureConfig, pos: float = 0.0,
                   delta: float = 0.0, use_pos: bool = True, use_delta: bool = True,
                   delta_scale: float = DELTA_SCALE_DEFAULT) -> np.ndarray:
    """Вектор состояния сети из базовых признаков строки/массива.

    base_features — значения колонок FEATURES_BASE (уже отмасштабированные константами,
    как их даёт evolution.features.build_features). pos — позиция агента (юниты),
    delta — нереализованный результат в шагах цены (None -> 0).
    """
    state = np.asarray(base_features, dtype=np.float64).flatten().copy()
    if use_pos:
        state = np.append(state, np.sign(pos) if pos else 0.0)
    if use_delta:
        d = 0.0 if delta is None else float(delta)
        state = np.append(state, np.clip(d / delta_scale, -DELTA_CLIP, DELTA_CLIP))
    return np.round(state, FEATURE_ROUND_DECIMALS).astype(np.float32)


def get_rl_state_from_row(row, cfg: FeatureConfig, pos: float = 0.0, delta: float = 0.0,
                          use_pos: bool = True, use_delta: bool = True,
                          delta_scale: float = DELTA_SCALE_DEFAULT) -> np.ndarray:
    """Вектор состояния из строки предобработанного df (путь стратегии в бою)."""
    base = row[list(FEATURES_BASE)].to_numpy(dtype=np.float64)
    return build_rl_state(base, cfg, pos=pos, delta=delta, use_pos=use_pos,
                          use_delta=use_delta, delta_scale=delta_scale)
