"""strategies/STEs/STE_RL.py — RL-стратегия STERL_DQN (DQN-агент из rl/).

Заменяет старую связку GLTA2_* + Q-таблица (порт _old_ai_ref): табличная политика по
дискретным флагам -> greedy-инференс нейросети DQN на непрерывном строго каузальном
векторе состояния (признаки evolution/features.py + pos + нереализованная дельта).

Контракт (PROJECT_CONTEXT.md §3, §11.1):
- needs_info = {'chart': self.symbol};
- preprocessing(tdata) строит те же каузальные признаки (rolling/zai_*, без заглядывания
  в будущее) и вызывает self.add_slice_df(df);
- _get_action_from_row(row) — greedy-политика БЕЗ exploration-шума (epsilon=0,
  без форс-исследования входов) -> 'open_long' / 'open_short' / 'close_all' / None;
  повтор уже активного действия подавляется (без дребезга на каждом баре);
- совместимость с CheckTETrader.check_strategy_faster / check_strategy_window и CSTrader.

pos и delta приходят в __call__ от тестера/трейдера (preprocessing чист относительно
позиции) и входят в состояние в том же виде, в котором агент видел их при обучении
(rl/state.build_rl_state — единая сборка для env, агента и стратегии).
"""

import numpy as np

from strategies.BaseTE import BaseTE

try:  # torch опционален, чтобы all_tes.py импортировался и без него
    import torch
    from evolution.features import FeatureConfig, build_features
    from evolution.save_load import load_neural_weights
    from rl.state import DELTA_SCALE_DEFAULT, RL_ACTIONS, get_rl_state_from_row, rl_state_dim

    _RL_AVAILABLE = True
    _RL_IMPORT_ERROR = None
except ImportError as _e:  # pragma: no cover
    _RL_AVAILABLE = False
    _RL_IMPORT_ERROR = _e


class STERL_DQN(BaseTE):
    """stop=None, take=None, model_path='', delta_scale=50

    model_path — чекпоинт из rl/saved_models/ (обучается rl/train_rl.py). Пустой/None +
    policy_model=None -> особь без сети (не торгует). delta_scale — нормировка
    нереализованной дельты (должна совпадать с обучением; хранится в metadata чекпоинта).
    """

    # Конфиг признаков по умолчанию (единый с STENN_EVOLUTION / rl.env)
    feature_cfg = FeatureConfig()

    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None,
                 model_path=None, policy_model=None, feature_cfg=None,
                 use_pos=None, use_delta=None, delta_scale=None):
        if not _RL_AVAILABLE:
            raise ImportError(f'Для STERL_DQN требуется torch (rl/): {_RL_IMPORT_ERROR}')
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}

        self.model_path = model_path
        self.cfg = feature_cfg if feature_cfg is not None else type(self).feature_cfg
        self.use_pos = bool(use_pos) if use_pos is not None else True
        self.use_delta = bool(use_delta) if use_delta is not None else True
        self.delta_scale = float(delta_scale) if delta_scale is not None else DELTA_SCALE_DEFAULT
        self.model = None

        self._current_pos = 0.0
        self._current_delta = 0.0
        self._last_pdata = None
        self._rl_last_action = None

        if model_path:
            # конфиг признаков и параметры состояния едут вместе с весами
            self.model, meta = load_neural_weights(model_path)
            if meta:
                saved_cfg = meta.get('feature_cfg')
                if saved_cfg is not None and feature_cfg is None:
                    self.cfg = FeatureConfig.from_dict(saved_cfg)
                self.use_pos = bool(meta['use_pos']) if 'use_pos' in meta else self.use_pos
                self.use_delta = bool(meta['use_delta']) if 'use_delta' in meta else self.use_delta
                self.delta_scale = float(meta['delta_scale']) if 'delta_scale' in meta else self.delta_scale
        elif policy_model is not None:
            self.model = policy_model

        if self.model is not None:
            self.model.eval()

        self.period = self.cfg.warmup  # прогрев для add_slice_df
        self.n_features = rl_state_dim(self.cfg, self.use_pos, self.use_delta)

    # ------------------------------ жизненный цикл ------------------------------

    def __call__(self, pdata, pos=0, delta=None, *args, **kwds):
        # позиция и нереализованная дельта — только здесь (preprocessing чист относительно них)
        self._current_pos = float(np.sign(pos)) if pos else 0.0
        self._current_delta = 0.0 if delta is None else float(delta)
        self._last_pdata = pdata if isinstance(pdata, dict) else None
        return super().__call__(pdata, pos, delta, *args, **kwds)

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = self._build_features(df)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata

    def _build_features(self, df):
        """Единый каузальный конвейер признаков (evolution.features.build_features)."""
        return build_features(df, self.cfg)

    # ------------------------------ политика ------------------------------

    def _get_action_from_row(self, row):
        """Greedy-инференс DQN (без exploration): argmax Q -> действие BaseTE."""
        if self.model is None:
            return None
        try:
            state = get_rl_state_from_row(row, self.cfg, pos=self._current_pos,
                                          delta=self._current_delta,
                                          use_pos=self.use_pos, use_delta=self.use_delta,
                                          delta_scale=self.delta_scale)
            x = torch.tensor(state, dtype=torch.float32).unsqueeze(0)
            with torch.no_grad():
                q = self.model(x)
            a_idx = int(torch.argmax(q, dim=-1).item())
        except Exception:
            return None

        action = RL_ACTIONS[a_idx]
        if action is None:
            return None

        # Гистерезис по состоянию: не повторяем бесполезное действие (без дребезга)
        pos = self._current_pos
        if action == 'open_long' and pos > 0:
            return None
        if action == 'open_short' and pos < 0:
            return None
        if action == 'close_all' and pos == 0:
            return None

        self._rl_last_action = action
        return action
