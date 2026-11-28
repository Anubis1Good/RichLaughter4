"""evolution.features — строго каузальный признаковый конвейер для нейроэволюции.

Требование (задача): значение любого признака на баре i зависит ИСКЛЮЧИТЕЛЬНО от баров 0..i.
Запрещены shift(-k), center=True, bfill() и нормировки по min/max всего датафрейма —
только конечные скользящие окна (.rolling) и векторные window-расчёты (sliding_window_view).

Используемые индикаторы (все каузальны, см. PROJECT_CONTEXT.md §7):
    for_strategies.classic_indicators.add_rsi            — 'rsi' (rolling mean)
    for_strategies.zai_classic_indicators.add_aroon      — 'aroon_up/down/diff' (argmax окна)
    for_strategies.zai_classic_indicators.add_vortex     — 'vtx_plus/minus/diff' (TR по close.shift(1))
    for_strategies.zai_classic_indicators.add_chaikin_money_flow — 'cmf_value'
    for_strategies.zai_ml_indicators.add_trend_r2        — 'tr2_r2', 'tr2_slope_pct'
    for_strategies.zai_ml_indicators.add_return_zscore   — 'rz_value' (фон shift(1))
    for_strategies.zai_volume_indicators.add_relative_volume — 'rvol_ratio/z' (фон shift(1))

Дневные (day-anchored) и ewm/рекурсивные/кумулятивные индикаторы не используются —
это требование детерминизма оконного теста (см. PROJECT_CONTEXT.md §11.1 п.9).

Конвенции: build_features(df, cfg) мутирует df и возвращает df; масштабирование признаков —
константами из конфига (никакой зависимости от данных), признаки округляются до 6 знаков,
чтобы расчёт на полном df и на окне совпадал (шум rolling ~1e-13 не влияет на вход сети).
"""

from dataclasses import asdict, dataclass, fields, replace

import numpy as np
import pandas as pd

from for_strategies.classic_indicators import add_rsi
from for_strategies.zai_classic_indicators import add_aroon, add_chaikin_money_flow, add_vortex
from for_strategies.zai_ml_indicators import add_return_zscore, add_trend_r2
from for_strategies.zai_volume_indicators import add_relative_volume

EVOLUTION_ACTIONS = (None, 'open_long', 'open_short', 'close_long', 'close_short')
"""Индекс выхода сети -> действие BaseTE (порт get_action5 из старого проекта)."""

FEATURES_BASE = (
    'ev_ret',        # доходность бара, % (клип ±5)
    'ev_body',       # (close-open)/(high-low) — тело свечи в диапазоне
    'ev_close_pos',  # (close-low)/(high-low)*2-1 — где закрылся бар
    'ev_dc_pos',     # положение close внутри канала Дончиана (period_dc)*2-1
    'ev_vol_z',      # z-score объёма по фону shift(1) (add_relative_volume), /5
    'ev_rsi',        # RSI/50-1
    'ev_aroon_up',   # aroon_up/50-1
    'ev_aroon_dn',   # aroon_down/50-1
    'ev_aroon_diff', # aroon_diff/50
    'ev_vtx',        # vtx_diff (≈[-1, 1])
    'ev_cmf',        # cmf_value (≈[-1, 1])
    'ev_tr2',        # tr2_r2*2-1
    'ev_slope',      # tr2_slope_pct/0.3 (клип ±4) — наклон тренда, %/бар
    'ev_rz',         # rz_value/2 (клип ±3) — аномальность последнего шага цены
)

FEATURE_ROUND_DECIMALS = 6


@dataclass(frozen=True)
class FeatureConfig:
    """Конфиг признаков. Сохраняется в чекпоинт модели, чтобы STENN_EVOLUTION
    мог точно воспроизвести вход нейросети."""

    period_rsi: int = 14
    period_vol: int = 20     # фон объёма (shift(1) + rolling)
    period_aroon: int = 25
    period_vortex: int = 14
    period_cmf: int = 20
    period_tr2: int = 50
    period_rz: int = 50      # фон z-score доходностей (shift(1) + rolling)
    period_dc: int = 20      # канал Дончиана для ev_dc_pos
    use_pos: bool = False    # включать ли текущую позицию (-1/0/+1) во вход сети
    normalize_seq: bool = True  # пооконная нормировка последовательности для LSTM (как в старом NLSTA1_UNION_LSTM)

    @property
    def features(self) -> tuple:
        """Полный порядок признаков входа сети."""
        if self.use_pos:
            return FEATURES_BASE + ('ev_pos',)
        return FEATURES_BASE

    @property
    def warmup(self) -> int:
        """Длина прогрева признаков (строк, отсекаемых add_slice_df).

        rvol/rz строятся по фону shift(1) + rolling(period) -> нужно period+1 баров;
        +1 запас. Влияет только на отсечение, значения признаков от него не зависят.
        """
        p = max(self.period_rsi, self.period_vol, self.period_aroon, self.period_vortex,
                self.period_cmf, self.period_tr2, self.period_rz, self.period_dc)
        return p + 2

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> 'FeatureConfig':
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in known})

    def with_pos(self, use_pos: bool) -> 'FeatureConfig':
        return replace(self, use_pos=use_pos)


def build_features(df: pd.DataFrame, cfg: FeatureConfig) -> pd.DataFrame:
    """Добавляет к df признаки cfg.features (уже отмасштабированные константами).

    Мутирует df на месте и возвращает его. Только каузальные операции.
    """
    eps_range = (df['high'] - df['low']).replace(0, np.nan)
    df['ev_body'] = ((df['close'] - df['open']) / eps_range).fillna(0.0)
    df['ev_close_pos'] = (((df['close'] - df['low']) / eps_range).fillna(0.5) * 2.0 - 1.0)
    df['ev_ret'] = (df['close'].pct_change(fill_method=None).fillna(0.0) * 100.0).clip(-5.0, 5.0)

    dc_h = df['high'].rolling(cfg.period_dc).max()
    dc_l = df['low'].rolling(cfg.period_dc).min()
    df['ev_dc_pos'] = (((df['close'] - dc_l) / (dc_h - dc_l).replace(0, np.nan)).fillna(0.5) * 2.0 - 1.0)

    df = add_rsi(df, period=cfg.period_rsi)
    df = add_relative_volume(df, period=cfg.period_vol)
    df = add_aroon(df, period=cfg.period_aroon)
    df = add_vortex(df, period=cfg.period_vortex)
    df = add_chaikin_money_flow(df, period=cfg.period_cmf)
    df = add_trend_r2(df, period=cfg.period_tr2)
    df = add_return_zscore(df, period=cfg.period_rz)

    df['ev_vol_z'] = df['rvol_z'].clip(-5.0, 5.0) / 5.0
    df['ev_rsi'] = df['rsi'] / 50.0 - 1.0
    df['ev_aroon_up'] = df['aroon_up'] / 50.0 - 1.0
    df['ev_aroon_dn'] = df['aroon_down'] / 50.0 - 1.0
    df['ev_aroon_diff'] = df['aroon_diff'] / 50.0
    df['ev_vtx'] = df['vtx_diff'].fillna(0.0)
    df['ev_cmf'] = df['cmf_value'].fillna(0.0)
    df['ev_tr2'] = df['tr2_r2'] * 2.0 - 1.0
    df['ev_slope'] = (df['tr2_slope_pct'] / 0.3).clip(-4.0, 4.0)
    df['ev_rz'] = (df['rz_value'] / 2.0).clip(-3.0, 3.0)

    # Остаточные NaN (прогрев до окна, нулевое std фона) -> нейтральный 0.
    # После add_slice_df прогрев отсекается, на торговых барах признаки валидны.
    for c in FEATURES_BASE:
        df[c] = df[c].fillna(0.0)
    return df


def get_feature_vector(row: pd.Series, cfg: FeatureConfig, pos: float = 0.0) -> np.ndarray:
    """Вход нейросети (MLP) из одной строки предобработанного df.

    pos — текущая позиция (юниты); включается как sign(pos) из {−1, 0, +1}, если cfg.use_pos.
    Округление до 6 знаков гасит float-шум rolling (см. PROJECT_CONTEXT.md §11.1 п.9).
    """
    vec = row[list(FEATURES_BASE)].to_numpy(dtype=np.float64)
    if cfg.use_pos:
        vec = np.append(vec, np.sign(pos) if pos else 0.0)
    return np.round(vec, FEATURE_ROUND_DECIMALS).astype(np.float32)


def get_feature_sequence(chart: pd.DataFrame, idx: int, cfg: FeatureConfig,
                         sequence_length: int, pos: float = 0.0) -> np.ndarray:
    """Последовательность [sequence_length, n_base_features] последних баров (для LSTM).

    idx — позиция текущего бара в chart (fast_mode: pdata['idx'], оконный режим: последняя строка).
    Бары только 0..idx (каузально). Недостающая история в начале дополняется нулями
    (как в старом NLSTA1_UNION_LSTM._get_sequence_from_df).
    """
    start = max(0, idx - sequence_length + 1)
    cols = list(FEATURES_BASE)
    seq = chart.iloc[start:idx + 1][cols].to_numpy(dtype=np.float64)

    if len(seq) < sequence_length:
        pad = np.zeros((sequence_length - len(seq), len(cols)), dtype=np.float64)
        seq = np.concatenate([pad, seq], axis=0)

    if cfg.use_pos:
        # позиция одна на всю последовательность — это состояние держателя, а не рынка
        pos_col = np.full((sequence_length, 1), np.sign(pos) if pos else 0.0, dtype=np.float64)
        seq = np.concatenate([seq, pos_col], axis=1)

    return np.round(seq, FEATURE_ROUND_DECIMALS).astype(np.float32)


def normalize_sequence(seq: np.ndarray, cfg: FeatureConfig) -> np.ndarray:
    """Пооконная нормировка последовательности mean/std (порт _normalize_sequence
    из старого NLSTA1_UNION_LSTM). Нормируются только бары окна -> каузально.
    Колонка позиции (последняя, если use_pos) не нормируется."""
    if not cfg.normalize_seq:
        return seq
    out = np.array(seq, dtype=np.float32, copy=True)
    n_norm = out.shape[1] - 1 if cfg.use_pos else out.shape[1]
    for i in range(n_norm):
        col = out[:, i]
        mean = float(np.mean(col))
        std = float(np.std(col)) + 1e-8
        out[:, i] = (col - mean) / std
    return out
