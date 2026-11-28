"""rl.env — торговая среда для RL (порт _old_ai_ref/QEnv1.py).

Отличия от QEnv1 (все — под контракт RL4):
1. Состояние: вместо дискретных булевых флагов (GLTA 2^n) — непрерывный строго
   каузальный вектор: признаки evolution.features.build_features (rolling-окна,
   zai_*-индикаторы) + pos + нереализованная дельта (rl/state.py). Без бакетов.
2. Пространство действий: 4 действия (None, 'open_long', 'open_short', 'close_all')
   — close_long/close_short старого кода объединены, т.к. позиция всегда {-1, 0, +1}.
3. Комиссия: fee*100 % за сторону — как в testing/CheckTETrader (fee_one_p), чтобы
   распределение наград совпадало с тестером, которым стратегия будет оцениваться.
   В старом коде было fee/2 под конвенцию его тестера.
4. Данные: parquet/df MOEX (loaders/ApiMoexLoader-формат), цена исполнения — close
   бара решения (как в CheckTETrader и в QEnv1).

Авторские идеи награждения QEnv1 сохранены дословно (4-_action-версия):
- открытие из флэта: reward = -fee (штраф комиссии);
- переворот: реализованный PnL% прошлой позиции - fee*2;
- закрытие: реализованный PnL% - fee;
- r_for_action: бонус за сигнал открытия, совпадающий с текущей позицией
  (в QEnv1 этот бонус «доживает» только в ветке no-op — семантика удержания позиции);
- нереализованный PnL в терминальной награде не учитывается (как в QEnv1).
"""

from typing import Optional, Union

import numpy as np
import pandas as pd

from evolution.features import FEATURES_BASE, FeatureConfig, build_features
from rl.state import RL_ACTIONS, build_rl_state, rl_state_dim
from utils.work_dfs.load_df import simple_load_df
from utils.work_dfs.other import get_price_step


class EnvBase:
    """Абстрактная среда (порт EnvBase из QEnv1.py)."""

    n_actions: int = 0

    def reset(self, start=None):
        raise NotImplementedError

    def print_info(self, e, add_info=''):
        raise NotImplementedError

    def work_action(self, action):
        raise NotImplementedError

    def step(self, action_agent):
        raise NotImplementedError


class TradeEnvDQN(EnvBase):
    """Торговая среда DQN: порт QEnv1 на непрерывном каузальном состоянии.

    Один шаг = один бар: агент решает на баре i, сделка исполняется по close бара i,
    следующее состояние — бар i+1 (только бары 0..i+1, заглядывания в будущее нет).
    """

    def __init__(self,
                 raw_file: Union[str, pd.DataFrame],
                 feature_cfg: Optional[FeatureConfig] = None,
                 fee: float = 0.0002,
                 r_for_action: float = 0.01,
                 use_pos: bool = True,
                 use_delta: bool = True,
                 delta_scale: float = None,
                 symbol: str = 'Test'):
        self.feature_cfg = feature_cfg if feature_cfg is not None else FeatureConfig()
        self.use_pos = bool(use_pos)
        self.use_delta = bool(use_delta)
        self.delta_scale = float(delta_scale) if delta_scale is not None else 50.0

        # Данные и каузальные признаки (считаются 1 раз на полном df)
        if isinstance(raw_file, pd.DataFrame):
            self.df = raw_file.copy()
        else:
            self.df = simple_load_df(raw_file)
        self.df = build_features(self.df, self.feature_cfg)
        self.price_step = get_price_step(self.df)
        self.prices = self.df['close'].to_numpy(dtype=float)
        self.feat_matrix = np.round(
            self.df[list(FEATURES_BASE)].to_numpy(dtype=float), 6)

        # Действия (порт QEnv1: actions = (None,'long','short','close_long','close_short'))
        self.actions = RL_ACTIONS
        self.n_actions = len(self.actions)
        self.state_dim = rl_state_dim(self.feature_cfg, self.use_pos, self.use_delta)

        # Комиссия за сторону, % (порт self.fee = fee/2 -> fee*100; здесь fee*100 = fee_one_p тестера)
        self.fee_pct = fee * 100.0
        self.r_for_action = r_for_action

        # Первый бар эпизода: после прогрева признаков
        self.start_i = self.feature_cfg.warmup + 1
        self.symbol = symbol
        self.test_result: dict = {}
        self.reset()

    # --------------------------------- базовый цикл ---------------------------------

    def reset(self, start: Optional[int] = None):
        """Порт QEnv1.reset: сброс позиции/счётчиков, возврат начального состояния."""
        self.i = self.start_i if start is None else int(start)
        self.pos = 0.0
        self.open_price = 0.0
        self.count = 0
        self.total = 0.0
        self.total_per_fee = 0.0
        return self._state_at(self.i)

    def _state_at(self, i: int) -> np.ndarray:
        delta = self._delta_steps() if self.pos else 0.0
        return build_rl_state(self.feat_matrix[i], self.feature_cfg, pos=self.pos,
                              delta=delta, use_pos=self.use_pos, use_delta=self.use_delta,
                              delta_scale=self.delta_scale)

    def _delta_steps(self) -> float:
        """Нереализованный результат в шагах цены — формула CheckTETrader (§6.1)."""
        price = self.prices[self.i]
        if self.pos > 0:
            return (price - self.open_price) // self.price_step
        if self.pos < 0:
            return (self.open_price - price) // self.price_step
        return 0.0

    def print_info(self, e, add_info=''):
        print(f'E: {e} Total: {self.total:.4f} Count: {self.count} '
              f'Total_per_fee: {self.total_per_fee:.2f} {add_info}')

    # --------------------------------- награда (порт QEnv1.work_action) ---------------------------------

    def work_action(self, action_agent: int) -> float:
        """Исполнение действия по close бара решения; возвращает reward (в % с комиссией)."""
        reward = 0.0
        cur_price = self.prices[self.i]
        fee = self.fee_pct
        r_for_action = self.r_for_action

        if action_agent == 1:  # open_long
            reward += r_for_action
            if self.pos != 1:
                if self.pos == 0:
                    self.open_price = cur_price
                    reward = -fee          # комиссия за открытие
                else:  # был шорт: закрываем его и открываем лонг
                    delta = self.open_price - cur_price  # прибыль по шорту (как action close_short)
                    self.total += delta
                    reward = (delta / cur_price) * 100 - fee * 2  # закрытие + открытие
                    self.open_price = cur_price
                self.pos = 1.0
                self.count += 1

        elif action_agent == 2:  # open_short
            reward += r_for_action
            if self.pos != -1:
                if self.pos == 0:
                    self.open_price = cur_price
                    reward = -fee
                else:  # был лонг: закрываем его и открываем шорт
                    delta = cur_price - self.open_price  # прибыль по лонгу
                    self.total += delta
                    reward = (delta / cur_price) * 100 - fee * 2
                    self.open_price = cur_price
                self.pos = -1.0
                self.count += 1

        elif action_agent == 3:  # close_all (объединяет close_long/close_short старого кода)
            if self.pos > 0:
                delta = cur_price - self.open_price
                self.total += delta
                reward = (delta / cur_price) * 100 - fee
                self.pos = 0.0
            elif self.pos < 0:
                delta = self.open_price - cur_price
                self.total += delta
                reward = (delta / cur_price) * 100 - fee
                self.pos = 0.0

        # action 0 (None) — reward 0

        self.total_per_fee += reward
        return reward

    # --------------------------------- шаг среды ---------------------------------

    def step(self, action_agent: int):
        """Порт QEnv1.step: reward за действие на баре i -> следующее состояние (бар i+1)."""
        reward = self.work_action(action_agent)
        self.i += 1
        done = not (self.i < len(self.prices) - 1)
        next_state = self._state_at(self.i)

        if done:
            # Порт финального test_result QEnv1 (теоретические комиссии по факту сделок)
            cur_price = self.prices[self.i]
            fee_abs = self.fee_pct / 100.0 * cur_price
            self.test_result = {
                'Total': self.total,
                'Count': self.count,
                'Total_fee_per': self.total_per_fee,
                'FeeBase': self.fee_pct / 100.0,
                'Fee': fee_abs,
                'TheoryFee': self.count * fee_abs,
                'TheoryTotalFee': self.total - fee_abs,
                'TheoryTotalPer': ((self.total - fee_abs) / cur_price) * 100,
            }
        return next_state, reward, done
