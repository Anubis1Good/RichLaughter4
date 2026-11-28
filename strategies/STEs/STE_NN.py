"""strategies/STEs/STE_NN.py — нейросетевые стратегии на базе нейроэволюции (evolution/).

STENN_EVOLUTION загружает нейросеть, обученную движком evolution/evolutionist.py
(порт Evolutionist4 из _old_ai_ref), из evolution/saved_models/ и торгует по её сигналам.

Контракт (PROJECT_CONTEXT.md §3, §11.1):
- needs_info = {'chart': self.symbol};
- preprocessing(tdata) считает строго каузальные признаки (evolution/features.py:
  rolling-окна + индикаторы zai_*, никаких shift(-k)/bfill/глобальных нормировок)
  и вызывает self.add_slice_df(df);
- _get_action_from_row(row) прогоняет признаки через сеть и возвращает 'open_long'/
  'open_short'/'close_long'/'close_short'/None с гистерезисом (порог уверенности +
  подавление повторов уже активного действия — нет дребезга на каждом баре);
- вход сети может включать текущую позицию pos из {-1, 0, +1}: позиция приходит
  в __call__ (не в preprocessing — тот чист относительно позиции, §11.1 п.3);
- совместимость с CheckTETrader.check_strategy_faster / check_strategy_window и CSTrader.

Признаки и пороги уверенности детерминированы: признаки округляются до 6 знаков,
поэтому расчёт на полном df (fast-режим) и на скользящем окне совпадает.
"""

import numpy as np

from strategies.BaseTE import BaseTE

try:  # torch опционален, чтобы all_tes.py импортировался и без него
    import torch
    from evolution.features import (
        EVOLUTION_ACTIONS,
        FeatureConfig,
        build_features,
        get_feature_sequence,
        get_feature_vector,
        normalize_sequence,
    )
    from evolution.nn_models import NLSNN1_LSTM
    from evolution.save_load import load_neural_weights

    _NN_AVAILABLE = True
    _NN_IMPORT_ERROR = None
except ImportError as _e:  # pragma: no cover
    _NN_AVAILABLE = False
    _NN_IMPORT_ERROR = _e


class STENN_EVOLUTION(BaseTE):
    """stop=None, take=None, model_path='', enter_thr=0.25, exit_thr=0.25, min_margin=0.0

    model_path — путь к чекпоинту нейросети из evolution/saved_models/ (обучается
    evolution/run_evolution.py). Пустой/None + policy_model=None -> особь без сети
    (не торгует) — так движок эволюции подставляет случайные модели.
    enter_thr / exit_thr — пороги вероятности softmax для входов/выходов. Дефолт 0.25 —
    чуть выше равномерного softmax (0.2 для 5 классов): случайные сети стартовой
    популяции уже торгуют, эволюция поднимает уверенность выше порога. Для боя порог
    можно поднять (тюнинг как обычного параметра стратегии).
    min_margin — минимальный отрыв вероятности входа от конкурентов (0 = выключен).
    Повтор уже активного действия подавляется (гистерезис по состоянию позиции).
    """

    # Конфиг признаков по умолчанию (движок эволюции копирует его через with_pos)
    feature_cfg = FeatureConfig()

    def __init__(self, symbol='Test', price_step=None, mode=None, stop=None, take=None,
                 model_path=None, enter_thr=0.25, exit_thr=0.25, min_margin=0.0,
                 policy_model=None, feature_cfg=None):
        if not _NN_AVAILABLE:
            raise ImportError(
                f'Для STENN_EVOLUTION требуется torch (evolution/): {_NN_IMPORT_ERROR}')
        super().__init__(symbol, price_step, mode, stop, take)
        self.needs_info = {'chart': self.symbol}

        self.model_path = model_path
        self.enter_thr = float(enter_thr)
        self.exit_thr = float(exit_thr)
        self.min_margin = float(min_margin)

        self.cfg = feature_cfg if feature_cfg is not None else type(self).feature_cfg
        self.model = None
        self._current_pos = 0.0
        self._last_pdata = None
        self._nn_last_action = None

        if model_path:
            # конфиг признаков едет вместе с весами (feature_cfg-аргумент имеет приоритет)
            self.model, meta = load_neural_weights(model_path)
            saved_cfg = (meta or {}).get('feature_cfg')
            if saved_cfg is not None and feature_cfg is None:
                self.cfg = FeatureConfig.from_dict(saved_cfg)
        elif policy_model is not None:
            self.model = policy_model

        if self.model is not None:
            self.model.eval()

        self.period = self.cfg.warmup  # прогрев для add_slice_df
        self.n_features = len(self.cfg.features)

    # ------------------------------ жизненный цикл ------------------------------

    def __call__(self, pdata, pos=0, delta=None, *args, **kwds):
        # позиция доступна только здесь (preprocessing чист относительно позиции)
        self._current_pos = float(np.sign(pos)) if pos else 0.0
        self._last_pdata = pdata if isinstance(pdata, dict) else None
        return super().__call__(pdata, pos, delta, *args, **kwds)

    def preprocessing(self, tdata):
        pdata = {}
        df = tdata['chart']
        df = build_features(df, self.cfg)
        df = self.add_slice_df(df)
        pdata['chart'] = df
        return pdata

    # ------------------------------ нейросеть ------------------------------

    def _nn_probs(self, row):
        """Вероятности действий (len=5, порядок EVOLUTION_ACTIONS) по текущему бару."""
        if isinstance(self.model, NLSNN1_LSTM):
            pdata = self._last_pdata
            if not pdata:
                return None
            chart = pdata.get('chart')
            if chart is None or chart.empty:
                return None
            if pdata.get('fast_mode') and 'idx' in pdata:
                idx = int(pdata['idx'])
            else:
                idx = len(chart) - 1
            seq = get_feature_sequence(chart, idx, self.cfg, self.model.sequence_length,
                                       pos=self._current_pos)
            if self.cfg.normalize_seq:
                seq = normalize_sequence(seq, self.cfg)
            x = torch.tensor(seq, dtype=torch.float32).unsqueeze(0)
        else:
            vec = get_feature_vector(row, self.cfg, pos=self._current_pos)
            x = torch.tensor(vec, dtype=torch.float32).unsqueeze(0)

        with torch.no_grad():
            probs = self.model.predict_probs(x)
        return probs.squeeze(0).cpu().numpy()

    def _get_action_from_row(self, row):
        """Основная логика: сеть -> действие с гистерезисом (без дребезга на каждом баре)."""
        if self.model is None:
            return None
        try:
            probs = self._nn_probs(row)
        except Exception:
            return None
        if probs is None or len(probs) < len(EVOLUTION_ACTIONS):
            return None

        a_idx = int(np.argmax(probs))
        p = float(probs[a_idx])
        action = EVOLUTION_ACTIONS[a_idx]
        if action is None:
            return None

        # Порог уверенности (гистерезис по вероятности)
        if action.startswith('open'):
            if p < self.enter_thr:
                return None
            # вход только при явном отрыве от остальных классов
            if self.min_margin > 0:
                srt = np.sort(probs)
                if srt[-1] - srt[-2] < self.min_margin:
                    return None
        elif action.startswith('close'):
            if p < self.exit_thr:
                return None

        # Гистерезис по состоянию: не повторяем уже активное/бесполезное действие
        pos = self._current_pos
        if action == 'open_long' and pos > 0:
            return None
        if action == 'open_short' and pos < 0:
            return None
        if action == 'close_long' and pos <= 0:
            return None
        if action == 'close_short' and pos >= 0:
            return None

        self._nn_last_action = action
        return action
